"""A court judgment's satisfactions and renewals as its court shows them beside the documents
recorded in the land records for it: rule_output rows (V0007), written beside each court
source's judgments. Exact rules, no AI, no labels: the dates of each side are stored and a
saved search decides what a gap means.

    uv run python -m equity.court_land run          # every court source in the lake
    uv run python -m equity.court_land counts

Which recorded documents are a court judgment's (both rules):
  recorded judgment  an instrument the land records hold as the judgment itself: the
                     judgment row's lien_instrument_uid; a land_records judgment_lien_filing
                     of the judgment that records it (docketed, certified_copy, abstract,
                     certificate, transcript, renewal, revival, foreign_registration) with an
                     instrument_uid; or, when the judgment is the only one of its case, a
                     recorded judgment whose printed case number links it to that case
                     (instrument_case, equity.case_links) and that is a recording filing of
                     its recorder (equity.judgment_filings: judgment_uid = the instrument).
  recorded satisfaction  a recorded document that releases, satisfies or vacates a recorded
                     judgment of it (equity.matching.claim_events, basis recorded, dated, with
                     the citing document: instrument_ref releases, a citation in the index
                     text, or a land_records satisfaction / release / vacated filing); a land
                     satisfaction or release filing of the judgment itself with an
                     instrument_uid; or, when the judgment is the only one of its case, a
                     RELEASE whose printed case number links it to the case (instrument_case).
  recorded renewal   a land_records renewal or revival filing of the judgment or of one of
                     its recorded judgments (instrument_uid = the renewal document), or, when
                     the judgment is the only one of its case, an EXTENSION whose printed
                     case number links it to the case (instrument_case).
  court satisfaction a judgment_event 'satisfied', or a court judgment_lien_filing
                     'satisfaction', of the judgment, dated.
  court renewal      a judgment_event 'renewed' or 'revived', a clock_event 'renewal_granted'
                     or 'revived', or a court judgment_lien_filing 'renewal' or 'revival', of
                     the judgment, dated.

Rule court_land.satisfaction_dates, version 1 (subject: the court judgment): written when the
judgment has a recorded satisfaction, or has a court satisfaction and at least one recorded
judgment (so a recorded release could have been tied to it). result: court_satisfied_on and
land_satisfied_on (the earliest of each side, null when that side has none loaded),
land_minus_court_days (when both), court_satisfactions and land_satisfactions (counts),
land_instrument_uids, recorded_judgment_uids, and court_source_satisfied_events (how many
'satisfied' judgment_events the judgment's source holds in all: 0 says the court source
loads none, so a null court date there says nothing about the court).

Rule court_land.renewal_pair, version 1 (subject: the court judgment): one row per court
renewal and recorded renewal of the same judgment. result: court_event, court_on,
land_instrument_uid, land_on, land_minus_court_days, land_link (how the document is the
judgment's: judgment_lien_filing or instrument_case).

Rule court_land.renewal_dates, version 1 (subject: the court judgment): each side's renewals
of one judgment, whether or not the other side has any (renewal_pair holds only pairs).
Written when the judgment has a recorded renewal, or has a court renewal and at least one
recorded judgment. result: court_renewal_dates and land_renewal_dates (distinct dates,
ascending; empty when that side has none loaded), court_renewals and land_renewals (counts),
court_events (the event or filing kinds), land_instrument_uids, land_links,
recorded_judgment_uids, and court_source_renewal_events (how many court renewals the
judgment's source holds in all, of any judgment: 0 says the court source loads none, so an
empty court side there says nothing about the court).

Rows cite 'table:id' refs (judgment, judgment_event, clock_event, judgment_lien_filing,
instrument_case, instrument). Output: data/lake/<court source>/rule_output/court_land.parquet
(rewritten each run; a source with no rows keeps no file), so the lake catalog's rule_output
view shows them. A judgment with no row has nothing on either side loaded, not "nothing
happened".
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb

from equity.matching import claim_events
from equity.schema.ids import stable_id

LAKE = Path("data/lake")
TABLE = "rule_output"
FILE = "court_land.parquet"
SATISFACTION_RULE = "court_land.satisfaction_dates"
RENEWAL_RULE = "court_land.renewal_pair"
RENEWAL_DATES_RULE = "court_land.renewal_dates"
RULE_VERSION = "1"
RECORDING_KINDS = ("docketed", "certified_copy", "abstract", "certificate", "transcript",
                   "renewal", "revival", "foreign_registration")  # fmt: skip
V = "VARCHAR"
COLS: dict[str, dict[str, str]] = {
    "judgment": {"row_id": V, "judgment_uid": V, "case_uid": V, "source_id": V,
                 "lien_instrument_uid": V},
    "judgment_event": {"row_id": V, "judgment_uid": V, "event": V, "event_date": "DATE",
                       "source_id": V},
    "clock_event": {"row_id": V, "judgment_uid": V, "event": V, "event_date": "DATE"},
    "judgment_lien_filing": {"row_id": V, "judgment_uid": V, "venue": V, "filing_kind": V,
                             "filed_on": "DATE", "instrument_uid": V, "source_id": V},
    "instrument_case": {"row_id": V, "instrument_uid": V, "instrument_source_id": V,
                        "case_uid": V, "recorded_on": "DATE"},
    "instrument": {"instrument_uid": V, "doc_type": V, "recorded_on": "DATE"},
}  # fmt: skip


def _files(lake: Path, table: str, sources: Iterable[str] | None = None) -> list[str]:
    if sources is None:
        return sorted(str(p) for p in lake.glob(f"*/{table}/*.parquet"))
    return sorted(str(p) for s in sorted(set(sources))
                  for p in (lake / s / table).glob("*.parquet"))  # fmt: skip


def _view(con: duckdb.DuckDBPyConnection, name: str, files: list[str], table: str) -> None:
    """A temp view with exactly COLS[table] (NULL where a file lacks one), current rows."""
    cols = COLS[table]
    if not files:
        sel = ", ".join(f"NULL::{t} AS {c}" for c, t in cols.items())
        con.execute(f"CREATE OR REPLACE TEMP VIEW {name} AS SELECT {sel} WHERE false")
        return
    paths = "[" + ", ".join("'" + f.replace("'", "''") + "'" for f in files) + "]"
    src = f"read_parquet({paths}, union_by_name=true)"
    have = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {src}").fetchall()}  # noqa: S608
    sel = ", ".join(f"TRY_CAST({c} AS {t}) AS {c}" if c in have else f"NULL::{t} AS {c}"
                    for c, t in cols.items())  # fmt: skip
    where = " WHERE superseded_at IS NULL" if "superseded_at" in have else ""
    con.execute(f"CREATE OR REPLACE TEMP VIEW {name} AS SELECT {sel} FROM {src}{where}")  # noqa: S608


def _kinds(values: Iterable[str]) -> str:
    return ", ".join("'" + v + "'" for v in values)


SQL = """
-- Court judgments that any rule could concern: those with events, filings or a linked case.
CREATE OR REPLACE TEMP TABLE cl_j AS
SELECT DISTINCT row_id, judgment_uid, case_uid, source_id, lien_instrument_uid FROM cl_judgment
WHERE judgment_uid IN (SELECT judgment_uid FROM cl_judgment_event
                       UNION SELECT judgment_uid FROM cl_clock_event
                       UNION SELECT judgment_uid FROM cl_judgment_lien_filing)
   OR case_uid IN (SELECT case_uid FROM cl_instrument_case)
   OR lien_instrument_uid IS NOT NULL;
CREATE OR REPLACE TEMP TABLE cl_jcase AS
SELECT case_uid, min(judgment_uid) AS judgment_uid FROM cl_j
GROUP BY case_uid HAVING count(DISTINCT judgment_uid) = 1;
-- The case's linked documents, with their doc type.
CREATE OR REPLACE TEMP TABLE cl_ic AS
SELECT c.judgment_uid, ic.row_id, ic.instrument_uid, ic.recorded_on, i.doc_type
FROM cl_instrument_case ic JOIN cl_jcase c ON c.case_uid = ic.case_uid
LEFT JOIN (SELECT instrument_uid, min(doc_type) AS doc_type FROM cl_instrument
           WHERE instrument_uid IN (SELECT instrument_uid FROM cl_instrument_case)
           GROUP BY instrument_uid) i ON i.instrument_uid = ic.instrument_uid;
-- Recorded judgments of each court judgment.
CREATE OR REPLACE TEMP TABLE cl_rj AS
SELECT DISTINCT judgment_uid, instrument_uid, cite FROM (
    SELECT judgment_uid, lien_instrument_uid AS instrument_uid,
           'judgment:' || judgment_uid AS cite
    FROM cl_j WHERE lien_instrument_uid IS NOT NULL
    UNION ALL
    SELECT f.judgment_uid, f.instrument_uid, 'judgment_lien_filing:' || f.row_id
    FROM cl_judgment_lien_filing f JOIN cl_j j ON j.judgment_uid = f.judgment_uid
    WHERE f.venue = 'land_records' AND f.filing_kind IN ({recording})
      AND f.instrument_uid IS NOT NULL
    UNION ALL
    SELECT ic.judgment_uid, ic.instrument_uid, 'instrument_case:' || ic.row_id
    FROM cl_ic ic JOIN cl_judgment_lien_filing r
      ON r.judgment_uid = ic.instrument_uid AND r.instrument_uid = ic.instrument_uid
    WHERE r.venue = 'land_records' AND r.filing_kind IN ({recording})
);
-- Recorded satisfactions.
CREATE OR REPLACE TEMP TABLE cl_ls AS
SELECT DISTINCT judgment_uid, instrument_uid, on_date, cite FROM (
    SELECT rj.judgment_uid, e.from_uid AS instrument_uid, e.event_on AS on_date,
           'instrument:' || e.from_uid AS cite
    FROM cl_rj rj JOIN cl_event e ON e.uid = rj.instrument_uid
    WHERE e.kind = 'released' AND e.basis = 'recorded' AND e.from_uid IS NOT NULL
      AND e.event_on IS NOT NULL
    UNION ALL
    SELECT f.judgment_uid, f.instrument_uid, f.filed_on, 'judgment_lien_filing:' || f.row_id
    FROM cl_judgment_lien_filing f JOIN cl_j j ON j.judgment_uid = f.judgment_uid
    WHERE f.venue = 'land_records' AND f.filing_kind IN ('satisfaction', 'release', 'vacated')
      AND f.instrument_uid IS NOT NULL AND f.filed_on IS NOT NULL
    UNION ALL
    SELECT judgment_uid, instrument_uid, recorded_on, 'instrument_case:' || row_id
    FROM cl_ic WHERE doc_type = 'RELEASE' AND recorded_on IS NOT NULL
);
-- Court satisfactions.
CREATE OR REPLACE TEMP TABLE cl_cs AS
SELECT DISTINCT judgment_uid, on_date, cite FROM (
    SELECT e.judgment_uid, e.event_date AS on_date, 'judgment_event:' || e.row_id AS cite
    FROM cl_judgment_event e JOIN cl_j j ON j.judgment_uid = e.judgment_uid
    WHERE e.event = 'satisfied' AND e.event_date IS NOT NULL
    UNION ALL
    SELECT f.judgment_uid, f.filed_on, 'judgment_lien_filing:' || f.row_id
    FROM cl_judgment_lien_filing f JOIN cl_j j ON j.judgment_uid = f.judgment_uid
    WHERE f.venue = 'court' AND f.filing_kind = 'satisfaction' AND f.filed_on IS NOT NULL
);
CREATE OR REPLACE TEMP TABLE cl_src_sat AS
SELECT source_id, count(*) AS n FROM cl_judgment_event WHERE event = 'satisfied'
GROUP BY source_id;
-- Court renewals and recorded renewals.
CREATE OR REPLACE TEMP TABLE cl_cr AS
SELECT DISTINCT judgment_uid, event, on_date, cite FROM (
    SELECT e.judgment_uid, e.event, e.event_date AS on_date, 'judgment_event:' || e.row_id AS cite
    FROM cl_judgment_event e JOIN cl_j j ON j.judgment_uid = e.judgment_uid
    WHERE e.event IN ('renewed', 'revived') AND e.event_date IS NOT NULL
    UNION ALL
    SELECT c.judgment_uid, c.event, c.event_date, 'clock_event:' || c.row_id
    FROM cl_clock_event c JOIN cl_j j ON j.judgment_uid = c.judgment_uid
    WHERE c.event IN ('renewal_granted', 'revived') AND c.event_date IS NOT NULL
    UNION ALL
    SELECT f.judgment_uid, f.filing_kind, f.filed_on, 'judgment_lien_filing:' || f.row_id
    FROM cl_judgment_lien_filing f JOIN cl_j j ON j.judgment_uid = f.judgment_uid
    WHERE f.venue = 'court' AND f.filing_kind IN ('renewal', 'revival') AND f.filed_on IS NOT NULL
);
-- Every court renewal a court source holds, of any judgment (court_source_renewal_events).
CREATE OR REPLACE TEMP TABLE cl_src_ren AS
SELECT source_id, count(*) AS n FROM (
    SELECT source_id FROM cl_judgment_event WHERE event IN ('renewed', 'revived')
      AND event_date IS NOT NULL
    UNION ALL
    SELECT j.source_id FROM cl_clock_event c
    JOIN (SELECT DISTINCT judgment_uid, source_id FROM cl_judgment) j
      ON j.judgment_uid = c.judgment_uid
    WHERE c.event IN ('renewal_granted', 'revived') AND c.event_date IS NOT NULL
    UNION ALL
    SELECT source_id FROM cl_judgment_lien_filing
    WHERE venue = 'court' AND filing_kind IN ('renewal', 'revival') AND filed_on IS NOT NULL
) GROUP BY source_id;
CREATE OR REPLACE TEMP TABLE cl_lr AS
SELECT DISTINCT judgment_uid, instrument_uid, on_date, link, cite FROM (
    SELECT j.judgment_uid, f.instrument_uid, f.filed_on AS on_date,
           'judgment_lien_filing' AS link, 'judgment_lien_filing:' || f.row_id AS cite
    FROM cl_judgment_lien_filing f
    JOIN (SELECT judgment_uid, judgment_uid AS target FROM cl_j
          UNION SELECT judgment_uid, instrument_uid FROM cl_rj) j ON j.target = f.judgment_uid
    WHERE f.venue = 'land_records' AND f.filing_kind IN ('renewal', 'revival')
      AND f.instrument_uid IS NOT NULL AND f.filed_on IS NOT NULL
    UNION ALL
    SELECT judgment_uid, instrument_uid, recorded_on, 'instrument_case',
           'instrument_case:' || row_id
    FROM cl_ic WHERE doc_type = 'EXTENSION' AND recorded_on IS NOT NULL
);
"""


def _date(v: Any) -> str | None:
    return None if v is None else v.isoformat()


def _row(rule: str, judgment: str, source: str, key: str, result: Mapping[str, Any],
         cites: Iterable[str], computed_on: date) -> dict[str, Any]:  # fmt: skip
    return {"row_id": stable_id(rule, RULE_VERSION, judgment, key),
            "run_id": f"{rule}@{RULE_VERSION}:{computed_on.isoformat()}",
            "rule_id": rule, "rule_version": RULE_VERSION, "subject_kind": "judgment",
            "subject_id": judgment, "source_id": source,
            "result": json.dumps(dict(result), sort_keys=True),
            "citations": json.dumps(sorted(set(cites)))}  # fmt: skip


def build(con: duckdb.DuckDBPyConnection, lake: Path) -> None:
    """Temp tables cl_* from the lake (module docstring)."""
    for table in ("judgment", "judgment_event", "clock_event", "judgment_lien_filing",
                  "instrument_case"):  # fmt: skip
        _view(con, f"cl_{table}", _files(lake, table), table)
    recorders = sorted({p.parent.parent.name for p in lake.glob("*/instrument_case/*.parquet")}
                       | {p.parent.parent.name
                          for p in lake.glob("*/judgment_lien_filing/*.parquet")
                          if (p.parent.parent / "instrument").is_dir()})  # fmt: skip
    linked = {p.parent.parent.name for p in lake.glob("*/instrument_case/*.parquet")}
    _view(con, "cl_instrument", _files(lake, "instrument", linked), "instrument")
    claim_events.build(con, lake, recorders, out="cl_event")
    con.execute(SQL.format(recording=_kinds(RECORDING_KINDS)))


def rows(con: duckdb.DuckDBPyConnection, computed_on: date) -> list[dict[str, Any]]:
    """The rule_output rows of both rules (with the court source as source_id, for writing)."""
    q = "SELECT judgment_uid, min(source_id), min(row_id) FROM cl_j GROUP BY 1"
    jud = {r[0]: (r[1], r[2]) for r in con.execute(q).fetchall()}
    src_sat = dict(con.execute("SELECT source_id, n FROM cl_src_sat").fetchall())
    rj: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for j, inst, cite in con.execute("SELECT * FROM cl_rj ORDER BY ALL").fetchall():
        rj[j].append((inst, cite))
    ls: dict[str, list[tuple[str, date, str]]] = defaultdict(list)
    for j, inst, on, cite in con.execute("SELECT * FROM cl_ls ORDER BY ALL").fetchall():
        ls[j].append((inst, on, cite))
    cs: dict[str, list[tuple[date, str]]] = defaultdict(list)
    for j, on, cite in con.execute("SELECT * FROM cl_cs ORDER BY ALL").fetchall():
        cs[j].append((on, cite))
    out: list[dict[str, Any]] = []
    for j in sorted(set(ls) | {j for j in cs if j in rj}):
        source, jrow = jud[j]
        court_on = min((on for on, _ in cs.get(j, ())), default=None)
        land_on = min((on for _, on, _ in ls.get(j, ())), default=None)
        result = {
            "court_satisfied_on": _date(court_on), "land_satisfied_on": _date(land_on),
            "land_minus_court_days": None if court_on is None or land_on is None
            else (land_on - court_on).days,
            "court_satisfactions": len(cs.get(j, ())), "land_satisfactions": len(ls.get(j, ())),
            "land_instrument_uids": sorted({i for i, _, _ in ls.get(j, ())}),
            "recorded_judgment_uids": sorted({i for i, _ in rj.get(j, ())}),
            "court_source_satisfied_events": int(src_sat.get(source, 0)),
        }  # fmt: skip
        cites = [f"judgment:{jrow}", *(c for _, c in cs.get(j, ())),
                 *(c for _, _, c in ls.get(j, ())), *(c for _, c in rj.get(j, ())),
                 *(f"instrument:{i}" for i, _, _ in ls.get(j, ()))]  # fmt: skip
        out.append(_row(SATISFACTION_RULE, j, source, "", result, cites, computed_on))
    pairs = con.execute("""
        SELECT c.judgment_uid, c.event, c.on_date, c.cite, l.instrument_uid, l.on_date, l.link,
               l.cite
        FROM cl_cr c JOIN cl_lr l ON l.judgment_uid = c.judgment_uid ORDER BY ALL
    """).fetchall()
    for j, event, c_on, c_cite, inst, l_on, link, l_cite in pairs:
        source, jrow = jud[j]
        result = {"court_event": event, "court_on": _date(c_on), "land_instrument_uid": inst,
                  "land_on": _date(l_on), "land_minus_court_days": (l_on - c_on).days,
                  "land_link": link}  # fmt: skip
        key = f"{event}|{c_on}|{inst}|{link}"
        cites = [f"judgment:{jrow}", c_cite, l_cite, f"instrument:{inst}"]
        out.append(_row(RENEWAL_RULE, j, source, key, result, cites, computed_on))
    out += _renewal_dates(con, jud, rj, computed_on)
    return sorted({r["row_id"]: r for r in out}.values(), key=lambda r: r["row_id"])


def _renewal_dates(con: duckdb.DuckDBPyConnection, jud: Mapping[str, tuple[str, str]],
                   rj: Mapping[str, list[tuple[str, str]]],
                   computed_on: date) -> list[dict[str, Any]]:  # fmt: skip
    """Rule court_land.renewal_dates (module docstring): each side's renewals of a judgment."""
    src_ren = dict(con.execute("SELECT source_id, n FROM cl_src_ren").fetchall())
    cr: dict[str, list[tuple[str, date, str]]] = defaultdict(list)
    for j, event, on, cite in con.execute("SELECT * FROM cl_cr ORDER BY ALL").fetchall():
        cr[j].append((event, on, cite))
    lr: dict[str, list[tuple[str, date, str, str]]] = defaultdict(list)
    for j, inst, on, link, cite in con.execute("SELECT * FROM cl_lr ORDER BY ALL").fetchall():
        lr[j].append((inst, on, link, cite))
    out: list[dict[str, Any]] = []
    for j in sorted(set(lr) | {j for j in cr if j in rj}):
        source, jrow = jud[j]
        court, land = cr.get(j, []), lr.get(j, [])
        result = {
            "court_renewal_dates": sorted({on.isoformat() for _, on, _ in court}),
            "land_renewal_dates": sorted({on.isoformat() for _, on, _, _ in land}),
            "court_renewals": len(court), "land_renewals": len(land),
            "court_events": sorted({e for e, _, _ in court}),
            "land_instrument_uids": sorted({i for i, _, _, _ in land}),
            "land_links": sorted({link for _, _, link, _ in land}),
            "recorded_judgment_uids": sorted({i for i, _ in rj.get(j, ())}),
            "court_source_renewal_events": int(src_ren.get(source, 0)),
        }  # fmt: skip
        cites = [
            f"judgment:{jrow}",
            *(c for _, _, c in court),
            *(c for *_, c in land),
            *(c for _, c in rj.get(j, ())),
            *(f"instrument:{i}" for i, *_ in land),
        ]
        out.append(_row(RENEWAL_DATES_RULE, j, source, "", result, cites, computed_on))
    return out


def write(rows: list[dict[str, Any]], out: Path) -> int:
    """Check rule_output rows against the schema (an in-memory migrated database) and write
    one zstd Parquet file, replacing an earlier run's; no rows: no file."""
    from equity.schema.bulk import load_bulk
    from equity.schema.clock import system_clock
    from equity.schema.migrate import migrate

    if not rows:
        out.unlink(missing_ok=True)
        return 0
    con = duckdb.connect()
    try:
        migrate(con, system_clock)
        cols = [c[0] for c in con.execute(f"DESCRIBE {TABLE}").fetchall()]
        load_bulk(con, TABLE, ({k: r[k] for k in cols} for r in rows), system_clock)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".parquet.tmp")
        con.execute(f"COPY (SELECT * FROM {TABLE} ORDER BY row_id) TO '{tmp.as_posix()}' "  # noqa: S608
                    "(FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip
        tmp.replace(out)
    finally:
        con.close()
    return len(rows)


def run(lake: Path = LAKE, log: Any = print, computed_on: date | None = None) -> dict[str, int]:
    con = duckdb.connect()
    build(con, lake)
    got = rows(con, computed_on or datetime.now(UTC).date())
    by_source: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in got:
        by_source[r["source_id"]].append(r)
    for old in lake.glob(f"*/{TABLE}/{FILE}"):
        if old.parent.parent.name not in by_source:
            old.unlink()
    written = {s: write(by_source[s], lake / s / TABLE / FILE) for s in sorted(by_source)}
    for s, n in written.items():
        log(f"{s}: {n} court_land rows")
    if not written:
        log("no court judgment has a satisfaction or renewal on both sides' terms")
    return written


def counts(lake: Path = LAKE) -> list[tuple[Any, ...]]:
    """(rule_id, court source folder, rows, judgments)."""
    files = sorted(str(p) for p in lake.glob(f"*/{TABLE}/{FILE}"))
    if not files:
        return []
    q = ("SELECT rule_id, regexp_extract(filename, '([^/]+)/rule_output/', 1), count(*), "
         "count(DISTINCT subject_id) FROM read_parquet(?, filename=true) GROUP BY ALL "
         "ORDER BY ALL")  # fmt: skip
    return [tuple(r) for r in duckdb.connect().execute(q, [files]).fetchall()]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="equity.court_land")
    ap.add_argument("command", choices=("run", "counts"))
    ap.add_argument("--lake", type=Path, default=LAKE)
    args = ap.parse_args(argv)
    if args.command == "run":
        run(args.lake)
        return 0
    print("rule_id\tsource\trows\tjudgments")
    for row in counts(args.lake):
        print("\t".join(str(v) for v in row))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
