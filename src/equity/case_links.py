"""Recorded judgments, lis pendens, satisfactions, assignments and renewals linked to their
court case by the case number the recorder's index prints: instrument_case rows (V0042),
written beside each recorder source's instruments.

    uv run python -m equity.case_links run                         # every source configured
    uv run python -m equity.case_links run --source fl.hillsborough.or
    uv run python -m equity.case_links counts
    uv run python -m equity.case_links numbers --source fl.hernando.or  # read, linked or not

Rule case_link.exact_case_number, version 3 (config/case_links.yaml):
  * Read: the source's recorded judgments and the renewals, revivals and assignments of
    judgments (an instrument whose doc_type_raw config/judgment_filings.yaml lists for the
    source), its lis pendens (doc_type LIS_PENDENS, version 2) and its releases,
    satisfactions, partial releases, assignments and extensions (doc_type RELEASE,
    PARTIAL_RELEASE, ASSIGNMENT, EXTENSION, version 3), current rows only, with a 5-digit
    jurisdiction (the county), a recording date and index text (legal_desc_raw).
  * The index text, upper-cased with runs of spaces as one, must match the source's
    `pattern` whole, or one of its ' | '-separated lines must (version 3: an index that
    joins several legal lines); the groups give the court's form of the number (`format`).
    Text that does not match: no link.
  * A link is written for each current court_case of one of the source's `court_ids` whose
    case_number_norm equals that number character for character and whose filed_on is on or
    before the recording date (or unknown). Where the court's numbers end in a division code
    the index never prints (`court_suffix`, a regex, version 3: Hernando's AXMX), that
    trailing code is removed from case_number_norm before the comparison, so only the
    printed parts are compared. Several sources holding the same case each get a row;
    nothing is chosen between them.
  * Both rows are cited (instrument_row_id, case_row_id). No name, amount or party is
    compared, and nothing is inferred about the judgment beyond the link.

Output: data/lake/<recorder source>/instrument_case/<part>.parquet, one per instrument part
(rewritten each run; a part with no link keeps no file), so the lake catalog shows the
instrument_case view.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import cache
from pathlib import Path
from typing import Any

import duckdb

from equity import judgment_filings
from equity.config import _load
from equity.schema.ids import stable_id

CONFIG = "case_links.yaml"
LAKE = Path("data/lake")
TABLE = "instrument_case"
RULE_ID = "case_link.exact_case_number"
RULE_VERSION = "3"
# Recorded documents read beside the listed judgment kinds: notices of the suit, and the
# documents that end, transfer or extend what they cite.
DOC_TYPES = frozenset({"LIS_PENDENS", "RELEASE", "PARTIAL_RELEASE", "ASSIGNMENT", "EXTENSION"})
INSTRUMENT_COLS = ("row_id", "instrument_uid", "doc_type", "doc_type_raw", "recorded_on",
                   "legal_desc_raw", "source_id", "jurisdiction")  # fmt: skip
CASE_COLS = ("row_id", "case_uid", "court_id", "case_number_norm", "filed_on", "source_id")
_FIPS = re.compile(r"\d{5}")


@dataclass(frozen=True)
class Spec:
    pattern: re.Pattern[str]
    format: str
    court_ids: tuple[str, ...]
    court_suffix: re.Pattern[str] | None = None


def parse(data: Mapping[str, Any]) -> dict[str, Spec]:
    sources = data.get("sources")
    if not isinstance(sources, dict) or not sources:
        raise ValueError(f"{CONFIG}: sources must be a non-empty mapping")
    out: dict[str, Spec] = {}
    for source_id, d in sources.items():
        if not isinstance(d, dict):
            raise ValueError(f"{CONFIG}: {source_id} must be a mapping")
        try:
            pattern = re.compile(str(d["pattern"]))
        except (KeyError, re.error) as e:
            raise ValueError(f"{CONFIG}: {source_id}: pattern: {e}") from e
        missing = {"year", "num"} - set(pattern.groupindex)
        if missing:
            raise ValueError(f"{CONFIG}: {source_id}: pattern needs groups {sorted(missing)}")
        courts = d.get("court_ids")
        if not isinstance(courts, list) or not courts:
            raise ValueError(f"{CONFIG}: {source_id}: court_ids must be a non-empty list")
        suffix = d.get("court_suffix")
        try:
            tail = None if suffix is None else re.compile(f"(?:{suffix})$")
        except re.error as e:
            raise ValueError(f"{CONFIG}: {source_id}: court_suffix: {e}") from e
        spec = Spec(pattern, str(d.get("format") or ""), tuple(str(c) for c in courts), tail)
        try:
            _format(spec, {g: "1" for g in pattern.groupindex} | {"year": "26"})
        except (KeyError, ValueError, IndexError) as e:
            raise ValueError(f"{CONFIG}: {source_id}: format: {e!r}") from e
        out[str(source_id)] = spec
    return out


@cache
def load(config_dir: Path | None = None) -> dict[str, Spec]:
    return parse(_load(CONFIG, config_dir))


def _format(spec: Spec, groups: Mapping[str, str]) -> str:
    values: dict[str, Any] = dict(groups)
    values["yy"] = groups["year"][-2:]
    values["num"] = int(groups["num"])
    return spec.format.format(**values)


def case_number(text: str | None, spec: Spec) -> str | None:
    """The court's form of the case number the index text prints, or None."""
    if not text:
        return None
    whole = " ".join(text.upper().split())
    for line in (whole, *(p.strip() for p in whole.split(" | ") if " | " in whole)):
        m = spec.pattern.fullmatch(line)
        if m is not None:
            return _format(spec, {k: v for k, v in m.groupdict().items() if v is not None})
    return None


def court_number(norm: str, spec: Spec) -> str:
    """A court case_number_norm as compared: without the spec's court_suffix, if any."""
    return norm if spec.court_suffix is None else spec.court_suffix.sub("", norm)


def numbered(
    instruments: Iterable[Mapping[str, Any]], spec: Spec, codes: Mapping[str, str]
) -> Iterator[tuple[Mapping[str, Any], str]]:
    """(instrument, case number in the court's form) for each instrument the rule reads whose
    index text gives a number: what is compared, whether or not a court case is loaded."""
    for i in instruments:
        if (judgment_filings.kind_for(i.get("doc_type_raw"), codes) is None
                and i.get("doc_type") not in DOC_TYPES):  # fmt: skip
            continue
        county, on = str(i.get("jurisdiction") or ""), i.get("recorded_on")
        number = case_number(i.get("legal_desc_raw"), spec)
        if number is None or on is None or not _FIPS.fullmatch(county):
            continue
        yield i, number


def links(
    instruments: Iterable[Mapping[str, Any]],
    cases: Iterable[Mapping[str, Any]],
    spec: Spec,
    codes: Mapping[str, str],
    computed_on: date,
) -> Iterator[dict[str, Any]]:
    by_number: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for c in cases:
        if c.get("court_id") in spec.court_ids and c.get("case_number_norm"):
            by_number[court_number(str(c["case_number_norm"]), spec)].append(c)
    for i, number in numbered(instruments, spec, codes):
        county, on = str(i["jurisdiction"]), i["recorded_on"]
        for c in sorted(by_number.get(number, ()), key=lambda c: str(c["row_id"])):
            filed = c.get("filed_on")
            if filed is not None and filed > on:
                continue
            yield {"row_id": stable_id(RULE_ID, RULE_VERSION, str(i["row_id"]), str(c["row_id"])),
                   "rule_id": RULE_ID, "rule_version": RULE_VERSION, "computed_on": computed_on,
                   "instrument_uid": i["instrument_uid"], "instrument_source_id": i["source_id"],
                   "instrument_row_id": i["row_id"], "county_fips": county, "recorded_on": on,
                   "case_number_text": " ".join(str(i["legal_desc_raw"]).split()),
                   "case_number_norm": number, "case_uid": c["case_uid"],
                   "case_source_id": c["source_id"], "case_row_id": c["row_id"],
                   "court_id": c["court_id"], "case_filed_on": filed}  # fmt: skip


def _rows(con: duckdb.DuckDBPyConnection, files: list[str], cols: tuple[str, ...],
          where: str = "", params: list[Any] | None = None) -> list[dict[str, Any]]:  # fmt: skip
    src = "read_parquet(?, union_by_name=true)"
    have = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {src}", [files]).fetchall()}  # noqa: S608
    sel = ", ".join(c if c in have else f"NULL AS {c}" for c in cols)
    cond = ["superseded_at IS NULL"] if "superseded_at" in have else []
    if where:
        cond.append(where)
    q = f"SELECT {sel} FROM {src}" + (" WHERE " + " AND ".join(cond) if cond else "")  # noqa: S608
    cur = con.execute(q, [files, *(params or [])])
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]


def court_cases(con: duckdb.DuckDBPyConnection, lake: Path,
                court_ids: Iterable[str]) -> list[dict[str, Any]]:  # fmt: skip
    files = sorted(str(p) for p in lake.glob("*/court_case/*.parquet"))
    if not files:
        return []
    ids = sorted(set(court_ids))
    return _rows(con, files, CASE_COLS, "court_id IN (SELECT unnest(?))", [ids])


def write(rows: list[dict[str, Any]], out: Path) -> int:
    """Check the rows against the schema (an in-memory migrated database) and write one zstd
    Parquet file, replacing an earlier run's; no rows: no file."""
    from equity.schema.bulk import load_bulk
    from equity.schema.clock import system_clock
    from equity.schema.migrate import migrate

    if not rows:
        out.unlink(missing_ok=True)
        return 0
    con = duckdb.connect()
    try:
        migrate(con, system_clock)
        load_bulk(con, TABLE, rows, system_clock)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".parquet.tmp")
        con.execute(f"COPY (SELECT * FROM {TABLE} ORDER BY row_id) TO '{tmp.as_posix()}' "  # noqa: S608
                    "(FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip
        tmp.replace(out)
    finally:
        con.close()
    return len(rows)


def run(lake: Path = LAKE, only: list[str] | None = None, log: Any = print) -> dict[str, int]:
    specs, codes = load(), judgment_filings.load()
    today = datetime.now(UTC).date()
    con = duckdb.connect()
    written: dict[str, int] = {}
    for source_id in sorted(only or specs):
        if source_id not in specs:
            raise SystemExit(f"{source_id}: not in config/{CONFIG}")
        spec = specs[source_id]
        cases = court_cases(con, lake, spec.court_ids)
        n = read = 0
        for part in sorted((lake / source_id / "instrument").glob("*.parquet")):
            insts = _rows(con, [str(part)], INSTRUMENT_COLS)
            read += sum(1 for _ in numbered(insts, spec, codes.get(source_id, {})))
            rows = list(links(insts, cases, spec, codes.get(source_id, {}), today))
            n += write(rows, lake / source_id / TABLE / part.name)
        written[source_id] = n
        log(
            f"{source_id}: {read} documents print a case number; {n} links to {len(cases)} "
            f"cases of {', '.join(spec.court_ids)}"
        )
    return written


def numbers(lake: Path = LAKE, only: list[str] | None = None) -> list[tuple[Any, ...]]:
    """(source_id, instrument_uid, doc_type_raw, recorded_on, index text, case number) for
    every document the rule reads that prints a case number, linked or not."""
    specs, codes = load(), judgment_filings.load()
    con = duckdb.connect()
    out: list[tuple[Any, ...]] = []
    for source_id in sorted(only or specs):
        if source_id not in specs:
            raise SystemExit(f"{source_id}: not in config/{CONFIG}")
        for part in sorted((lake / source_id / "instrument").glob("*.parquet")):
            insts = _rows(con, [str(part)], INSTRUMENT_COLS)
            for i, number in numbered(insts, specs[source_id], codes.get(source_id, {})):
                out.append((source_id, i["instrument_uid"], i["doc_type_raw"], i["recorded_on"],
                             " ".join(str(i["legal_desc_raw"]).split()), number))  # fmt: skip
    return sorted(out, key=lambda r: (r[0], str(r[1])))


def counts(lake: Path = LAKE) -> list[tuple[Any, ...]]:
    """(county_fips, instrument_source_id, court_id, links, documents linked, cases)."""
    files = sorted(str(p) for p in lake.glob(f"*/{TABLE}/*.parquet"))
    if not files:
        return []
    q = ("SELECT county_fips, instrument_source_id, court_id, count(*), "
         "count(DISTINCT instrument_uid), count(DISTINCT case_uid) "
         "FROM read_parquet(?, union_by_name=true) GROUP BY ALL ORDER BY ALL")  # fmt: skip
    return [tuple(r) for r in duckdb.connect().execute(q, [files]).fetchall()]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="equity.case_links")
    ap.add_argument("command", choices=("run", "counts", "numbers"))
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--source", action="append", default=None,
                    help="a source_id from config/case_links.yaml (repeatable)")  # fmt: skip
    args = ap.parse_args(argv)
    if args.command == "run":
        run(args.lake, args.source)
        return 0
    if args.command == "numbers":
        print("source_id\tinstrument_uid\tdoc_type_raw\trecorded_on\tindex_text\tcase_number")
        for row in numbers(args.lake, args.source):
            print("\t".join(str(v) for v in row))
        return 0
    print("county_fips\tsource_id\tcourt_id\tlinks\tinstruments\tcases")
    for row in counts(args.lake):
        print("\t".join(str(v) for v in row))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
