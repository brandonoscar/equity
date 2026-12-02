"""Find people and companies by name and address across a run's sources. Exact rules, no AI.

(Per-run lookup for a person reviewing a match. The search index over the whole lake,
graded hits, leads and judgments, is equity.search / equity.search_index.)

    uv run python -m equity.run_search build --state NY          # index the NY run's sources
    uv run python -m equity.run_search find --state NY "JOHN SMITH" [--zip 10001]
        [--address "12 MAIN"]

`build` reads every party (and its address) in the sources a match run reads
(resolve.state_sources) and writes a DuckDB file, data/derived/<run>/search.duckdb
(git-ignored: it names people), with three tables:

  party_index   party_id, source_id, raw_name, name_norm, line1, city, state, zip5
  name_token    token, party_id        (each word of the name, upper case, letters and digits)
  addr_token    token, party_id        (each word of the street line, spelled one way by
                                        review.street_norm: 12 MAIN STREET = 12 MAIN ST)

DuckDB's full-text extension (fts) is not bundled with DuckDB and is downloaded at run time,
so the index is plain tables instead: no download, the same results on every machine.

`find` ranks parties that share at least one name word with the query: more shared name words
first, then more shared street words, then the Jaro-Winkler similarity of the whole names
(so JON SMITH still finds JOHN SMITH through SMITH, ranked below exact spellings), then
party_id, so ties always come out in one order. --zip keeps only parties at that ZIP. It is a
lookup for a person reviewing a match, never a match rule: nothing reads its results.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import duckdb

from equity.matching.review import street_macro

TOKENS_SQL = """
CREATE OR REPLACE MACRO name_norm(s) AS
    trim(regexp_replace(regexp_replace(upper(coalesce(s, '')), '[^A-Z0-9 ]+', ' ', 'g'),
                        '\\s+', ' ', 'g'));
CREATE OR REPLACE MACRO words(s) AS
    list_filter(string_split(s, ' '), lambda w: length(w) >= 2);
"""

BUILD_SQL = """
CREATE OR REPLACE TABLE party_index AS
SELECT DISTINCT p.party_id, p.source_id, p.raw_name, name_norm(p.raw_name) AS name_norm,
       a.line1, a.city, upper(trim(a.state)) AS state, a.zip5
FROM s_party p LEFT JOIN s_addr a ON a.address_id = p.address_id
WHERE name_norm(p.raw_name) <> '';
CREATE OR REPLACE TABLE name_token AS
SELECT DISTINCT unnest(words(name_norm)) AS token, party_id FROM party_index;
CREATE OR REPLACE TABLE addr_token AS
SELECT DISTINCT unnest(words(street_norm(line1))) AS token, party_id
FROM party_index WHERE line1 IS NOT NULL;
"""

FIND_SQL = """
WITH q AS (SELECT unnest(words(name_norm(?))) AS token),
qa AS (SELECT unnest(words(street_norm(?))) AS token),
hits AS (
    SELECT n.party_id, count(*) AS name_hits FROM s.name_token n JOIN q USING (token)
    GROUP BY n.party_id),
ahits AS (
    SELECT a.party_id, count(*) AS addr_hits FROM s.addr_token a JOIN qa USING (token)
    GROUP BY a.party_id)
SELECT p.party_id, p.source_id, p.raw_name, p.line1, p.city, p.state, p.zip5,
       h.name_hits, coalesce(ah.addr_hits, 0) AS addr_hits,
       round(jaro_winkler_similarity(p.name_norm, name_norm(?)), 4) AS similarity
FROM hits h JOIN s.party_index p USING (party_id)
LEFT JOIN ahits ah USING (party_id)
WHERE ? IS NULL OR p.zip5 = ?
ORDER BY h.name_hits DESC, addr_hits DESC, similarity DESC, p.party_id
LIMIT ?
"""


def _views(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str]) -> None:
    from equity.matching.resolve import _glob, _view

    _view(con, "s_addr", lake, sources, "address")
    files = _glob(lake, sources, "party")
    if files is None:
        con.execute("CREATE TEMP VIEW s_party AS SELECT NULL::VARCHAR AS party_id, "
                    "NULL::VARCHAR AS raw_name, NULL::VARCHAR AS address_id, "
                    "NULL::VARCHAR AS source_id WHERE false")  # fmt: skip
        return
    # The source of each party row: its lake folder (data/lake/<source>/party/...).
    con.execute(
        "CREATE TEMP VIEW s_party AS SELECT TRY_CAST(party_id AS VARCHAR) AS party_id, "  # noqa: S608
        "TRY_CAST(raw_name AS VARCHAR) AS raw_name, "
        "TRY_CAST(address_id AS VARCHAR) AS address_id, "
        "regexp_extract(filename, '([^/\\\\]+)[/\\\\]party[/\\\\]', 1) AS source_id "
        f"FROM read_parquet({files}, union_by_name=true, filename=true)"
    )


def build(lake: Path, sources: list[str], out: Path) -> dict[str, int]:
    """Write the search index for `sources` to `out`; returns row counts (no names)."""
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    con = duckdb.connect(str(out))
    street_macro(con)
    con.execute(TOKENS_SQL)
    _views(con, lake, sources)
    con.execute(BUILD_SQL)
    counts = {t: int(con.execute(f"SELECT count(*) FROM {t}").fetchone()[0])  # type: ignore[index]  # noqa: S608
              for t in ("party_index", "name_token", "addr_token")}  # fmt: skip
    con.close()
    return counts


def find(index: Path, name: str, address: str | None = None, zip5: str | None = None,
         limit: int = 20) -> list[dict[str, Any]]:  # fmt: skip
    """The best-ranked parties for a name (and optionally a street line and ZIP)."""
    con = duckdb.connect()
    con.execute("ATTACH ? AS s (READ_ONLY)", [str(index)])
    street_macro(con)
    con.execute(TOKENS_SQL)
    cur = con.execute(FIND_SQL, [name, address or "", name, zip5, zip5, int(limit)])
    cols = [c[0] for c in cur.description]
    rows = [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]
    con.close()
    return rows


def index_path(run: str, derived: Path | None = None) -> Path:
    from equity.matching.resolve import DERIVED

    return (derived or DERIVED) / run.lower() / "search.duckdb"


def main(argv: list[str] | None = None) -> int:
    from equity.matching.resolve import LAKE, STATES, state_sources

    ap = argparse.ArgumentParser(prog="equity.run_search")
    sub = ap.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build", help="index a run's parties")
    b.add_argument("--state", required=True, help="a run name (resolve.STATES), e.g. NY")
    b.add_argument("--lake", type=Path, default=LAKE)
    f = sub.add_parser("find", help="look up a name")
    f.add_argument("name")
    f.add_argument("--state", required=True)
    f.add_argument("--address")
    f.add_argument("--zip", dest="zip5")
    f.add_argument("--limit", type=int, default=20)
    args = ap.parse_args(argv)
    run = args.state.upper()
    if run not in STATES:
        ap.error(f"unknown run {run!r}")
    if args.command == "build":
        counts = build(args.lake, state_sources(run), index_path(run))
        print(json.dumps(counts))
        return 0
    rows = find(index_path(run), args.name, args.address, args.zip5, args.limit)
    json.dump(rows, sys.stdout, indent=2, default=str)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
