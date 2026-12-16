"""Tax-warrant and top-delinquent-taxpayer list rows linked to the recorded instruments of
the same county by debtor name, amount and date: rule_output rows (V0007), written beside
each list source's instruments. Exact comparisons, no AI, no fuzzy names.

    uv run python -m equity.tax_list_links run                    # every list configured
    uv run python -m equity.tax_list_links run --source fl.dor.tax_warrants
    uv run python -m equity.tax_list_links counts

Rule tax_list_link.name_amount_date, version 1 (config/tax_list_links.yaml):
  * A list row is a current instrument of a listed list source with a five-digit
    jurisdiction (the county), a principal_amount above zero and a date (recorded_on, as the
    list adapter stores it), and a debtor party.
  * A recorded instrument is a current instrument of one of the list's recorder sources with
    a doc_type listed for it, the same jurisdiction, a principal_amount above zero, a
    recording date, and a debtor party.
  * They link when a debtor of each has the same name_key (upper-cased, runs of characters
    other than A-Z and 0-9 as one space, the words JR SR II III IV AND OR ETAL ET AL TR
    TRUSTEE TTEE MR MRS MS DR THE OF C/O CO ATTN removed, repeats dropped, sorted) of two or
    more words, the same generational suffixes (JR SR II III IV V 2ND 3RD, sorted; none on
    both counts as the same), principal_amount equal to the cent, and the list's date rule:
    same_day (the recording date equals the list date) or on_or_before (the recording date
    is on or before the list's as-of date).
  * One row per list row and recorded instrument. result: recorder_instrument_uid,
    recorder_source_id, county_fips, name_key, amount, list_date, recorded_on, date_rule,
    candidates (how many recorded instruments link to the list row). Rows cite both
    instruments and both parties ('instrument:<uid>', 'party:<party_id>').
  * Nothing else is compared or inferred: a list row with no link may be recorded under
    another name or amount, or in a county whose index is not loaded.

Output: data/lake/<list source>/rule_output/tax_list_links.parquet (rewritten each run; no
rows, no file), so the lake catalog's rule_output view shows them.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import cache
from pathlib import Path
from typing import Any

import duckdb

from equity.config import _load
from equity.court_land import _files, write
from equity.schema.enums import DOC_TYPES
from equity.schema.ids import stable_id

CONFIG = "tax_list_links.yaml"
LAKE = Path("data/lake")
TABLE = "rule_output"
FILE = "tax_list_links.parquet"
RULE_ID = "tax_list_link.name_amount_date"
RULE_VERSION = "1"
DATE_RULES = ("same_day", "on_or_before")
STOP = ("JR", "SR", "II", "III", "IV", "AND", "OR", "ETAL", "ET", "AL", "TR", "TRUSTEE",
        "TTEE", "MR", "MRS", "MS", "DR", "THE", "OF", "C/O", "CO", "ATTN")  # fmt: skip
SUFFIXES = ("JR", "SR", "II", "III", "IV", "V", "2ND", "3RD")


@dataclass(frozen=True)
class ListSpec:
    date_rule: str
    recorders: Mapping[str, tuple[str, ...]]


def parse(data: Mapping[str, Any]) -> dict[str, ListSpec]:
    lists = data.get("lists")
    if not isinstance(lists, dict) or not lists:
        raise ValueError(f"{CONFIG}: lists must be a non-empty mapping")
    doc_types = set(DOC_TYPES)
    out: dict[str, ListSpec] = {}
    for source_id, d in lists.items():
        if not isinstance(d, dict) or d.get("date") not in DATE_RULES:
            raise ValueError(f"{CONFIG}: {source_id}: date must be one of {DATE_RULES}")
        recs = d.get("recorders")
        if not isinstance(recs, dict) or not recs:
            raise ValueError(f"{CONFIG}: {source_id}: recorders must be a non-empty mapping")
        got: dict[str, tuple[str, ...]] = {}
        for rec, types in recs.items():
            if not isinstance(types, list) or not types or not set(types) <= doc_types:
                raise ValueError(f"{CONFIG}: {source_id}: {rec}: doc types must be a "
                                 "non-empty list of instrument doc_types")  # fmt: skip
            got[str(rec)] = tuple(str(t) for t in types)
        out[str(source_id)] = ListSpec(str(d["date"]), got)
    return out


@cache
def load(config_dir: Path | None = None) -> dict[str, ListSpec]:
    return parse(_load(CONFIG, config_dir))


def _lit(v: str) -> str:
    return "'" + v.replace("'", "''") + "'"


def _paths(files: list[str]) -> str:
    return "[" + ", ".join(_lit(f) for f in files) + "]"


def _macros(con: duckdb.DuckDBPyConnection) -> None:
    stop, suf = ", ".join(_lit(w) for w in STOP), ", ".join(_lit(w) for w in SUFFIXES)
    words = ("string_split(trim(regexp_replace(upper(coalesce(n, '')), '[^A-Z0-9]+', ' ', "
             "'g')), ' ')")  # fmt: skip
    con.execute(f"""
        CREATE OR REPLACE MACRO tl_key(n) AS array_to_string(list_sort(list_distinct(
            list_filter({words}, lambda w: length(w) >= 1 AND w NOT IN ({stop})))), ' ');
        CREATE OR REPLACE MACRO tl_suffix(n) AS array_to_string(list_sort(list_distinct(
            list_filter({words}, lambda w: w IN ({suf})))), ' ');
    """)


def _side(con: duckdb.DuckDBPyConnection, name: str, lake: Path, source: str,
          doc_types: tuple[str, ...] | None, counties: list[str]) -> bool:  # fmt: skip
    """Temp table `name` (uid, source_id, county, amount, on_date, party_id, k, sfx) of a
    source's current debtor-named instruments in the counties; False when a table is missing."""
    inst, ip, party = (_files(lake, t, [source]) for t in ("instrument", "instrument_party",
                                                           "party"))  # fmt: skip
    if not (inst and ip and party):
        return False

    def cur(files: list[str]) -> str:
        src = f"read_parquet({_paths(files)}, union_by_name=true)"
        have = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {src}").fetchall()}  # noqa: S608
        cond = " WHERE superseded_at IS NULL" if "superseded_at" in have else ""
        return f"(SELECT * FROM {src}{cond})"  # noqa: S608

    types = (
        ""
        if doc_types is None
        else (f" AND i.doc_type IN ({', '.join(_lit(t) for t in doc_types)})")
    )
    sql = f"""
        CREATE OR REPLACE TEMP TABLE {name} AS
        SELECT DISTINCT i.instrument_uid AS uid, i.source_id, i.jurisdiction AS county,
               CAST(i.principal_amount AS DECIMAL(18,2)) AS amount, i.recorded_on AS on_date,
               p.party_id, tl_key(p.raw_name) AS k, tl_suffix(p.raw_name) AS sfx
        FROM {cur(inst)} i
        JOIN {cur(ip)} r ON r.instrument_uid = i.instrument_uid AND r.role = 'debtor'
        JOIN {cur(party)} p ON p.party_id = r.party_id
        WHERE i.jurisdiction IN (SELECT unnest(?)) AND i.principal_amount > 0
          AND i.recorded_on IS NOT NULL{types}
    """  # noqa: S608
    con.execute(sql, [counties])
    con.execute(f"DELETE FROM {name} WHERE k = '' OR len(string_split(k, ' ')) < 2")  # noqa: S608
    return True


def _counties(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str]) -> list[str]:
    files = [f for s in sources for f in _files(lake, "instrument", [s])]
    if not files:
        return []
    q = (
        f"SELECT DISTINCT jurisdiction FROM read_parquet({_paths(files)}, "  # noqa: S608
        "union_by_name=true) WHERE regexp_full_match(jurisdiction, '[0-9]{5}')"
    )
    return sorted(r[0] for r in con.execute(q).fetchall())


def links(con: duckdb.DuckDBPyConnection, lake: Path, source_id: str, spec: ListSpec,
          computed_on: date) -> list[dict[str, Any]]:  # fmt: skip
    """The rule_output rows of one list source (module docstring)."""
    _macros(con)
    con.execute("CREATE OR REPLACE TEMP TABLE tl_r (uid VARCHAR, source_id VARCHAR, "
                "county VARCHAR, amount DECIMAL(18,2), on_date DATE, party_id VARCHAR, "
                "k VARCHAR, sfx VARCHAR)")  # fmt: skip
    counties = _counties(con, lake, sorted(spec.recorders))
    for rec, types in sorted(spec.recorders.items()):
        if _side(con, "tl_one", lake, rec, types, counties):
            con.execute("INSERT INTO tl_r SELECT * FROM tl_one")
    if not counties or not _side(con, "tl_l", lake, source_id, None, counties):
        return []
    date_cond = ("r.on_date = l.on_date" if spec.date_rule == "same_day"
                 else "r.on_date <= l.on_date")  # fmt: skip
    pairs = con.execute(f"""
        SELECT l.uid, l.party_id, r.uid, r.source_id, r.party_id, l.county, l.k, l.amount,
               l.on_date, r.on_date
        FROM tl_l l JOIN tl_r r ON r.county = l.county AND r.k = l.k AND r.sfx = l.sfx
         AND r.amount = l.amount AND {date_cond}
        ORDER BY ALL
    """).fetchall()  # noqa: S608
    candidates = Counter(lu for lu, ru in {(p[0], p[2]) for p in pairs})
    out: dict[str, dict[str, Any]] = {}
    for luid, lparty, ruid, rsrc, rparty, county, key, amount, l_on, r_on in pairs:
        row_id = stable_id(RULE_ID, RULE_VERSION, luid, ruid)
        cites = {f"instrument:{luid}", f"instrument:{ruid}", f"party:{lparty}",
                 f"party:{rparty}"}  # fmt: skip
        if row_id in out:  # a second pair of parties naming the same two documents
            cites |= set(json.loads(out[row_id]["citations"]))
            out[row_id]["citations"] = json.dumps(sorted(cites))
            continue
        result = {"recorder_instrument_uid": ruid, "recorder_source_id": rsrc,
                  "county_fips": county, "name_key": key, "amount": f"{amount:.2f}",
                  "list_date": l_on.isoformat(), "recorded_on": r_on.isoformat(),
                  "date_rule": spec.date_rule, "candidates": candidates[luid]}  # fmt: skip
        out[row_id] = {"row_id": row_id, "run_id": f"{RULE_ID}@{RULE_VERSION}:{computed_on}",
                       "rule_id": RULE_ID, "rule_version": RULE_VERSION,
                       "subject_kind": "instrument", "subject_id": luid,
                       "result": json.dumps(result, sort_keys=True),
                       "citations": json.dumps(sorted(cites))}  # fmt: skip
    return [out[k] for k in sorted(out)]


def run(lake: Path = LAKE, only: list[str] | None = None, log: Any = print,
        computed_on: date | None = None) -> dict[str, int]:  # fmt: skip
    specs = load()
    on = computed_on or datetime.now(UTC).date()
    written: dict[str, int] = {}
    for source_id in sorted(only or specs):
        if source_id not in specs:
            raise SystemExit(f"{source_id}: not in config/{CONFIG}")
        con = duckdb.connect()
        rows = links(con, lake, source_id, specs[source_id], on)
        written[source_id] = write(rows, lake / source_id / TABLE / FILE)
        n = len({r["subject_id"] for r in rows})
        log(f"{source_id}: {written[source_id]} links for {n} list rows")
    return written


def counts(lake: Path = LAKE) -> list[tuple[Any, ...]]:
    """(list source, recorder source, county, links, list rows linked, list rows with one)."""
    files = sorted(str(p) for p in lake.glob(f"*/{TABLE}/{FILE}"))
    if not files:
        return []
    q = ("SELECT regexp_extract(filename, '([^/]+)/rule_output/', 1), "
         "result->>'recorder_source_id', result->>'county_fips', count(*), "
         "count(DISTINCT subject_id), "
         "count(DISTINCT subject_id) FILTER (WHERE (result->>'candidates')::INT = 1) "
         "FROM read_parquet(?, filename=true) GROUP BY ALL ORDER BY ALL")  # fmt: skip
    return [tuple(r) for r in duckdb.connect().execute(q, [files]).fetchall()]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="equity.tax_list_links")
    ap.add_argument("command", choices=("run", "counts"))
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--source", action="append", default=None,
                    help="a source_id from config/tax_list_links.yaml (repeatable)")  # fmt: skip
    args = ap.parse_args(argv)
    if args.command == "run":
        run(args.lake, args.source)
        return 0
    print("list_source\trecorder_source\tcounty_fips\tlinks\tlist_rows\tone_candidate")
    for row in counts(args.lake):
        print("\t".join(str(v) for v in row))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
