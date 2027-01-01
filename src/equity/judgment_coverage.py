"""Judgment coverage: where the lake holds judgments, how far back, and how fresh.

    uv run python -m equity.judgment_coverage --counts-only  # today's row counts: seconds
    uv run python -m equity.judgment_coverage             # pull what is needed, write the report
    uv run python -m equity.judgment_coverage --offline   # use data/lake as it is, no storage

The page is built, never committed: every branch that adds a judgment source changes its counts, so
a committed copy put each open pull request in conflict with the next. What it costs a download to
measure (endings, and the per-court and per-county tables) is kept in
docs/judgment_coverage_measured.txt, which only a full run or --endings changes (not with another
--report, unless --measured names the file).

Sources: every source in config/debt_kinds.yaml whose kind is a judgment kind (court,
recorded, administrative judgments and tax warrants), plus the federal court sources. For each
source the needed tables (judgments, their events and cases, or instruments and their refs) and
the state bundle (_state.json: _counts.json, _refreshed.json) are downloaded from the "lake"
bucket into data/lake, then measured with DuckDB per court and county.

Outputs:
  docs/judgment_coverage.md      counts and dates only: the repo is public, so no party table
                                 is ever read and no name can reach the report (git-ignored)
  docs/judgment_coverage_measured.txt  the measured sections, committed
  data/judgment_coverage.duckdb  record_coverage rows (V0023), classes judgment, satisfaction
                                 and judgment_renewal, loaded with supersession, so each run is
                                 kept as history; also exported as Parquet to
                                 data/derived/judgment_coverage/record_coverage.parquet

A county is the row's 5-digit FIPS jurisdiction. A row with only a state FIPS (a statewide list
whose row names no county) is counted under county code SS000 ("statewide"). Federal courts are
reported by district, with the states their judgments' counties lie in.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity.config import CONFIG_DIR
from equity.coverage import STATES
from equity.geo import counties
from equity.lake_sync import BUNDLE, DEFAULT_URL, Store, pull_parts
from equity.schema.clock import fixed_clock
from equity.schema.ids import sha256_hex, stable_id
from equity.schema.load import load_rows
from equity.schema.migrate import connect, migrate

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "docs" / "judgment_coverage.md"
MEASURED = ROOT / "docs" / "judgment_coverage_measured.txt"
ENDINGS = "## Endings measured"
DETAIL = "# Detail from the full run of "
DEBT_KINDS = CONFIG_DIR / "debt_kinds.yaml"
SOURCE_CONFIG_DIRS = ("liens", "courts_state", "courts_federal", "deeds")
JUDGMENT_KINDS = (
    "court_judgment",
    "recorded_judgment_or_lien",
    "administrative_judgment",
    "tax_warrant",
)
FEDERAL = ("us.fjc.idb.", "us.epa.echo.judicial_cases")
# Never a party, address or name table: the report must not be able to carry a name.
TABLES = ("judgment", "judgment_event", "court_case", "instrument", "instrument_ref")
# In a mixed recorder index, only these instruments are judgments.
JUDGMENT_DOC_TYPES = ("JUDGMENT_LIEN", "ABSTRACT_OF_JUDGMENT")
RELEASE_DOC_TYPES = ("RELEASE", "PARTIAL_RELEASE")
SATISFIED_EVENTS = ("satisfied", "partial_satisfaction")
RENEWAL_EVENTS = ("renewed", "revived")
RENEWAL_TEXT = "(?i)renew|reviv|continuation of judg"
# A row dated after the day it was retrieved (a day of slack for time zones) is not a judgment
# yet, e.g. a hearing still scheduled.
NOT_FUTURE = "%s <= CAST(retrieved_at AS DATE) + 1"


@dataclass(frozen=True)
class Cell:
    """One source's judgments in one court (or office) and one county."""

    source_id: str
    kind: str
    legal_form: str  # config/debt_kinds.yaml attributes (docs/definitions.md "Debt kinds")
    court: str
    county_fips: str  # 5 digits; SS000 = statewide, 00000 = no place given
    judgments: int
    earliest: date | None
    latest: date | None
    with_amount: int
    satisfied: int
    satisfied_from: date | None
    satisfied_to: date | None
    renewals: int
    renewed_from: date | None
    renewed_to: date | None
    refreshed: date | None
    history: str  # "from YYYY", "current list" or "start not stated"
    complete: bool

    @property
    def state(self) -> str:
        """The district's own state for a federal court (us.flmd -> FL); otherwise the
        county's. A federal court not named by district (us.district) uses the county."""
        if self.federal:
            st = district_state(self.court)
            if st:
                return st
        return STATE_BY_FIPS.get(self.county_fips[:2], "??")

    @property
    def federal(self) -> bool:
        return self.source_id.startswith(FEDERAL)


@dataclass
class Report:
    cells: list[Cell] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)  # judgment sources with no data in the lake
    # Loaded, but no row is a judgment: source -> its most common doc types (codes, no names).
    no_judgments: dict[str, str] = field(default_factory=dict)
    # Rows dated after their own retrieval (e.g. hearings still scheduled): left out.
    future: dict[str, int] = field(default_factory=dict)
    as_of: date | None = None


STATE_BY_FIPS = {c.state_fips: c.state for c in counties()}
# District codes whose first two letters are not their state or territory.
DISTRICT_STATES = {"nmid": "MP", "vid": "VI", "gud": "GU", "prd": "PR"}


def district_state(court_id: str) -> str | None:
    """'us.flmd' -> 'FL'; None when the court id names no district."""
    code = court_id.removeprefix("us.")
    if code == court_id or not code.isalpha():
        return None
    if code in DISTRICT_STATES:
        return DISTRICT_STATES[code]
    st = code[:2].upper()
    return st if st in set(STATE_BY_FIPS.values()) else None


COUNTY_NAMES = {c.fips5: c.name for c in counties()}


def load_kinds(path: Path = DEBT_KINDS) -> tuple[dict[str, str], dict[str, str]]:
    """(source -> kind, kind -> legal form) from config/debt_kinds.yaml (its `attributes`)."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    forms = {
        str(k): str((v or {}).get("legal_form", ""))
        for k, v in (data.get("attributes") or {}).items()
    }
    return dict(data["sources"]), forms


def judgment_sources(kinds: Mapping[str, str]) -> list[str]:
    return sorted(s for s, k in kinds.items() if k in JUDGMENT_KINDS or s.startswith(FEDERAL))


def source_config(source_id: str, config_dir: Path = CONFIG_DIR) -> dict[str, Any]:
    """The source's own YAML (config/liens, courts_state, ...), or {} when it has none."""
    for sub in SOURCE_CONFIG_DIRS:
        for path in sorted((config_dir / sub).glob("*.yaml")):
            text = path.read_text(encoding="utf-8")
            if f"source_id: {source_id}\n" in text or path.stem == source_id:
                data = yaml.safe_load(text)
                if isinstance(data, dict) and data.get("source_id", source_id) == source_id:
                    return data
    return {}


def history_of(cfg: Mapping[str, Any], finished: bool) -> tuple[str, bool]:
    """How much of the source's history is loaded: a current list (only what is listed or
    outstanding today) is a rolling window; a dataset read from a stated first year is complete
    once its build finished."""
    if cfg.get("listed_on") or cfg.get("as_of"):
        return "current list", False
    if cfg.get("first_year"):
        return f"from {cfg['first_year']}", finished
    return "start not stated", False


def _date(text: str | None) -> date | None:
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def refreshed_on(state: Mapping[str, str]) -> date | None:
    """The last refresh in the state bundle (_refreshed.json), if the source has one."""
    raw = state.get("_refreshed.json")
    if not raw:
        return None
    try:
        at = json.loads(raw).get("at")
    except (ValueError, AttributeError):
        return None
    return _date(at) if isinstance(at, str) else None


def local_state(src: Path) -> dict[str, str]:
    """The state files of a local source folder, as the bundle would hold them."""
    if (src / BUNDLE).exists():
        bundle: dict[str, str] = json.loads((src / BUNDLE).read_text(encoding="utf-8"))
        return bundle
    names = ("_counts.json", "_refreshed.json", "_plan.json")
    return {n: (src / n).read_text(encoding="utf-8") for n in names if (src / n).exists()}


def _files(src: Path, table: str) -> list[str]:
    return [p.as_posix() for p in sorted((src / table).glob("*.parquet"))]


def _read(files: list[str]) -> str:
    paths = ", ".join(f"'{f}'" for f in files)
    return f"read_parquet([{paths}], union_by_name = true)"


def _county(jurisdiction: str | None) -> str:
    j = (jurisdiction or "").strip()
    if len(j) == 5 and j.isdigit():
        return j
    if len(j) == 2 and j.isdigit():
        return j + "000"
    return "00000"


def measure(
    con: duckdb.DuckDBPyConnection, src: Path, kind: str
) -> list[dict[str, Any]]:  # one dict per (court, jurisdiction)
    """Counts and dates per court and jurisdiction for one source folder."""
    judgments = _files(src, "judgment")
    if judgments:
        return _measure_court(con, src, judgments)
    instruments = _files(src, "instrument")
    if instruments:
        return _measure_instruments(con, src, instruments, kind)
    return []


def future_dated(con: duckdb.DuckDBPyConnection, src: Path, kind: str) -> int:
    """Rows of the source's judgments dated after their own retrieval (left out)."""
    if files := _files(src, "judgment"):
        uid, col, where = "judgment_uid", "entered_on", "true"
    elif files := _files(src, "instrument"):
        uid, col, where = "instrument_uid", "recorded_on", _is_judgment(kind)
    else:
        return 0
    got = con.execute(
        f"SELECT count(DISTINCT {uid}) FROM {_read(files)} WHERE superseded_at IS NULL "  # noqa: S608
        f"AND {where} AND NOT ({NOT_FUTURE % col})"
    ).fetchone()
    return int(got[0]) if got else 0


def doc_types_of(con: duckdb.DuckDBPyConnection, src: Path, top: int = 4) -> str:
    """The source's most common doc types, e.g. 'MORTGAGE (MTGE), DEED (DEED)'."""
    files = _files(src, "instrument")
    if not files:
        return ""
    rows = con.execute(
        f"SELECT doc_type, doc_type_raw FROM {_read(files)} "  # noqa: S608
        f"GROUP BY ALL ORDER BY count(*) DESC, doc_type, doc_type_raw LIMIT {int(top)}"
    ).fetchall()
    return ", ".join(f"{t} ({raw})" for t, raw in rows)


def _is_judgment(kind: str) -> str:
    if kind == "recorded_judgment_or_lien":
        return f"doc_type IN {JUDGMENT_DOC_TYPES}"
    return f"doc_type NOT IN {RELEASE_DOC_TYPES}"


def _rows(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict[str, Any]]:
    cur = con.execute(sql)
    names = [d[0] for d in cur.description or []]
    return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]


def _measure_court(
    con: duckdb.DuckDBPyConnection, src: Path, judgments: list[str]
) -> list[dict[str, Any]]:
    cases, events = _files(src, "court_case"), _files(src, "judgment_event")
    court = (
        f"(SELECT case_uid, min(court_id) AS court_id FROM {_read(cases)} "  # noqa: S608
        "WHERE superseded_at IS NULL GROUP BY case_uid)"
        if cases
        else "(SELECT NULL::VARCHAR AS case_uid, NULL::VARCHAR AS court_id WHERE false)"
    )
    ev = (
        f"(SELECT judgment_uid, event, event_date FROM {_read(events)} "  # noqa: S608
        "WHERE superseded_at IS NULL)"
        if events
        else "(SELECT NULL::VARCHAR AS judgment_uid, NULL::VARCHAR AS event, "
        "NULL::DATE AS event_date WHERE false)"
    )
    sql = f"""
        WITH j AS (
            SELECT judgment_uid, any_value(case_uid) AS case_uid, min(entered_on) AS entered_on,
                   bool_or(coalesce(principal, 0) > 0) AS has_amount,
                   any_value(jurisdiction) AS jurisdiction, max(retrieved_at) AS retrieved_at
            FROM {_read(judgments)} WHERE superseded_at IS NULL AND {NOT_FUTURE % "entered_on"}
            GROUP BY judgment_uid
        ), e AS (
            SELECT judgment_uid,
                   min(event_date) FILTER (WHERE event IN {SATISFIED_EVENTS}) AS sat_on,
                   min(event_date) FILTER (WHERE event IN {RENEWAL_EVENTS}) AS ren_on
            FROM {ev} GROUP BY judgment_uid
        )
        SELECT coalesce(c.court_id, '') AS court, j.jurisdiction,
               count(*) AS judgments, min(j.entered_on) AS earliest,
               max(j.entered_on) AS latest,
               count(*) FILTER (WHERE j.has_amount) AS with_amount,
               count(e.sat_on) AS satisfied, min(e.sat_on) AS satisfied_from,
               max(e.sat_on) AS satisfied_to,
               count(e.ren_on) AS renewals, min(e.ren_on) AS renewed_from,
               max(e.ren_on) AS renewed_to, max(j.retrieved_at) AS retrieved_at
        FROM j LEFT JOIN {court} c USING (case_uid) LEFT JOIN e USING (judgment_uid)
        GROUP BY ALL ORDER BY ALL
    """  # noqa: S608
    return _rows(con, sql)


def _measure_instruments(
    con: duckdb.DuckDBPyConnection, src: Path, instruments: list[str], kind: str
) -> list[dict[str, Any]]:
    refs = _files(src, "instrument_ref")
    is_judgment = _is_judgment(kind)
    ref = (
        f"(SELECT from_uid, to_uid FROM {_read(refs)} WHERE superseded_at IS NULL "  # noqa: S608
        "AND ref_type IN ('releases', 'satisfies_judgment'))"
        if refs
        else "(SELECT NULL::VARCHAR AS from_uid, NULL::VARCHAR AS to_uid WHERE false)"
    )
    sql = f"""
        WITH i AS (
            SELECT instrument_uid, any_value(doc_type) AS doc_type,
                   any_value(doc_type_raw) AS doc_type_raw, min(recorded_on) AS recorded_on,
                   bool_or(coalesce(principal_amount, 0) > 0) AS has_amount,
                   any_value(jurisdiction) AS jurisdiction, max(retrieved_at) AS retrieved_at
            FROM {_read(instruments)} WHERE superseded_at IS NULL AND {NOT_FUTURE % "recorded_on"}
            GROUP BY instrument_uid
        ), sat AS (
            SELECT r.to_uid AS instrument_uid, min(i.recorded_on) AS sat_on
            FROM {ref} r JOIN i ON i.instrument_uid = r.from_uid GROUP BY r.to_uid
        ), j AS (
            SELECT i.*, coalesce(sat.sat_on,
                       CASE WHEN i.doc_type_raw ILIKE '%(satisfied)%' THEN DATE '0001-01-01' END)
                       AS sat_on
            FROM i LEFT JOIN sat USING (instrument_uid) WHERE {is_judgment}
        ), ren AS (
            SELECT jurisdiction, count(*) AS renewals, min(recorded_on) AS renewed_from,
                   max(recorded_on) AS renewed_to
            FROM i WHERE NOT ({is_judgment}) AND regexp_matches(doc_type_raw, '{RENEWAL_TEXT}')
            GROUP BY jurisdiction
        )
        SELECT '' AS court, j.jurisdiction, count(*) AS judgments,
               min(j.recorded_on) AS earliest, max(j.recorded_on) AS latest,
               count(*) FILTER (WHERE j.has_amount) AS with_amount,
               count(j.sat_on) AS satisfied,
               min(j.sat_on) FILTER (WHERE j.sat_on > DATE '0001-01-01') AS satisfied_from,
               max(j.sat_on) FILTER (WHERE j.sat_on > DATE '0001-01-01') AS satisfied_to,
               coalesce(any_value(ren.renewals), 0) AS renewals,
               any_value(ren.renewed_from) AS renewed_from,
               any_value(ren.renewed_to) AS renewed_to, max(j.retrieved_at) AS retrieved_at
        FROM j LEFT JOIN ren USING (jurisdiction)
        GROUP BY ALL ORDER BY ALL
    """  # noqa: S608
    return _rows(con, sql)


def _as_date(value: Any) -> date | None:
    if isinstance(value, datetime):  # a retrieval time: its UTC date, as the bundle dates are
        return value.astimezone(UTC).date() if value.tzinfo else value.date()
    return value if isinstance(value, date) else None


def build(
    lake: Path,
    sources: Iterable[str],
    kinds: Mapping[str, str],
    classes: Mapping[str, str],
    states: Mapping[str, Mapping[str, str]] | None = None,
    config_dir: Path = CONFIG_DIR,
) -> Report:
    """Measure every judgment source found in `lake`. `states` holds each source's state
    bundle (from storage); a source without one is read from its local state files."""
    report = Report()
    con = duckdb.connect()
    for sid in sources:
        src = lake / sid
        kind = kinds.get(sid, "court_judgment")
        rows = measure(con, src, kind) if src.is_dir() else []
        rows = [r for r in rows if r["judgments"]]
        if src.is_dir() and (n := future_dated(con, src, kind)):
            report.future[sid] = n
        if not rows:
            loaded = src.is_dir() and any(_files(src, t) for t in ("judgment", "instrument"))
            if loaded:
                report.no_judgments[sid] = doc_types_of(con, src) or "no instruments"
            else:
                report.missing.append(sid)
            continue
        state = (states or {}).get(sid) or local_state(src)
        finished = "_counts.json" in state
        history, complete = history_of(source_config(sid, config_dir), finished)
        fetched = max(d for r in rows if (d := _as_date(r["retrieved_at"])))
        refreshed = refreshed_on(state) or fetched
        merged: dict[tuple[str, str], dict[str, Any]] = {}
        for r in rows:
            key = (r["court"] or sid, _county(r["jurisdiction"]))
            if key in merged:  # e.g. '12' and '12000' both mean statewide
                merged[key] = _merge(merged[key], r)
            else:
                merged[key] = dict(r)
        for (court, county), r in sorted(merged.items()):
            report.cells.append(
                Cell(
                    source_id=sid,
                    kind=kind,
                    legal_form=classes.get(kind, ""),
                    court=court,
                    county_fips=county,
                    judgments=r["judgments"],
                    earliest=_as_date(r["earliest"]),
                    latest=_as_date(r["latest"]),
                    with_amount=r["with_amount"],
                    satisfied=r["satisfied"],
                    satisfied_from=_as_date(r["satisfied_from"]),
                    satisfied_to=_as_date(r["satisfied_to"]),
                    renewals=r["renewals"],
                    renewed_from=_as_date(r["renewed_from"]),
                    renewed_to=_as_date(r["renewed_to"]),
                    refreshed=refreshed,
                    history=history,
                    complete=complete,
                )
            )
        report.as_of = max(filter(None, (report.as_of, refreshed)))
    con.close()
    return report


def _merge(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    out = dict(a)
    for k in ("judgments", "with_amount", "satisfied", "renewals"):
        out[k] = a[k] + b[k]
    for k in ("earliest", "satisfied_from", "renewed_from"):
        out[k] = min(filter(None, (a[k], b[k])), default=None)
    for k in ("latest", "satisfied_to", "renewed_to", "retrieved_at"):
        out[k] = max(filter(None, (a[k], b[k])), default=None)
    return out


# ---------------------------------------------------------------------------- record_coverage


def coverage_rows(report: Report, at: datetime) -> list[dict[str, Any]]:
    """record_coverage rows: per source, county and class (judgment, satisfaction,
    judgment_renewal). Federal and state rows of the same county stay separate rows, since
    source_id is part of the table's key."""
    out: list[dict[str, Any]] = []
    grouped: dict[tuple[str, str], list[Cell]] = defaultdict(list)
    for c in report.cells:
        grouped[(c.source_id, c.county_fips)].append(c)
    for (sid, county), cells in sorted(grouped.items()):
        first = cells[0]
        n = sum(c.judgments for c in cells)
        courts = ", ".join(sorted({c.court for c in cells}))
        per_class: list[tuple[str, date | None, date | None, int, str]] = [
            ("judgment", _min(c.earliest for c in cells), _max(c.latest for c in cells), n,
             f"{n} judgments ({first.kind}); {_pct(sum(c.with_amount for c in cells), n)} "
             f"with an amount; {first.history}; {courts}"),
        ]  # fmt: skip
        sat = sum(c.satisfied for c in cells)
        if sat:
            per_class.append(("satisfaction", _min(c.satisfied_from for c in cells),
                              _max(c.satisfied_to for c in cells), sat,
                              f"{sat} of {n} judgments satisfied or released"))  # fmt: skip
        ren = sum(c.renewals for c in cells)
        if ren:
            per_class.append(("judgment_renewal", _min(c.renewed_from for c in cells),
                              _max(c.renewed_to for c in cells), ren,
                              f"{ren} renewals or revivals"))  # fmt: skip
        for record_class, start, end, count, note in per_class:
            facts = {"source_id": sid, "county_fips": county, "record_class": record_class,
                     "covered_from": str(start), "covered_to": str(end), "count": count,
                     "complete": first.complete, "refreshed_on": str(first.refreshed)}  # fmt: skip
            out.append({
                "county_fips": county, "record_class": record_class,
                "covered_from": start, "covered_to": end,
                # Only a judgment class can be complete: satisfactions and renewals are kept
                # only where the source publishes them, never known to be all of them.
                "complete": first.complete and record_class == "judgment",
                "refreshed_on": min(first.refreshed or at.date(), at.date()), "note": note,
                "source_record_id": stable_id("record_coverage", sid, county, record_class),
                "source_id": sid, "jurisdiction": county,
                "record_key": f"{county}:{record_class}",
                "source_uri": f"{DEFAULT_URL}/object/lake/{sid}/",
                "retrieved_at": at,
                "content_sha256": sha256_hex(json.dumps(facts, sort_keys=True).encode()),
            })  # fmt: skip
    return out


def _min(values: Iterable[date | None]) -> date | None:
    return min((v for v in values if v), default=None)


def _max(values: Iterable[date | None]) -> date | None:
    return max((v for v in values if v), default=None)


def write_coverage(rows: list[dict[str, Any]], db: Path, parquet: Path, at: datetime) -> int:
    """Load rows into db's record_coverage (supersession keeps earlier runs as history) and
    export the current rows to `parquet`. Returns the number of current rows."""
    db.parent.mkdir(parents=True, exist_ok=True)
    con = connect(str(db))
    migrate(con, fixed_clock(at))
    load_rows(con, "record_coverage", rows, fixed_clock(at))
    parquet.parent.mkdir(parents=True, exist_ok=True)
    con.execute(
        "COPY (SELECT * FROM record_coverage WHERE superseded_at IS NULL "  # noqa: S608
        f"ORDER BY source_id, county_fips, record_class) TO '{parquet.as_posix()}' "
        "(FORMAT parquet)"
    )
    got = con.execute("SELECT count(*) FROM record_coverage WHERE superseded_at IS NULL")
    n = got.fetchone()
    con.close()
    return int(n[0]) if n else 0


# ---------------------------------------------------------------------------------- report


def _pct(part: int, whole: int) -> str:
    return f"{round(100 * part / whole)}%" if whole else "-"


def _d(value: date | None) -> str:
    return value.isoformat() if value else "-"


def _county_name(fips: str) -> str:
    if fips.endswith("000"):
        return "statewide"
    if fips == "00000":
        return "no place given"
    return COUNTY_NAMES.get(fips, "?")


def _district_states(cells: list[Cell]) -> str:
    return ", ".join(sorted({c.state for c in cells if c.state != "??"})) or "-"


def render(report: Report, sources: list[str]) -> str:
    state_cells = [c for c in report.cells if not c.federal]
    fed_cells = [c for c in report.cells if c.federal]
    by_state: dict[str, list[Cell]] = defaultdict(list)
    for c in state_cells:
        by_state[c.state].append(c)
    fed_by_state: dict[str, int] = defaultdict(int)
    for c in fed_cells:
        fed_by_state[c.state] += c.judgments
    out = [
        "# Judgment coverage",
        "",
        "Generated by `uv run python -m equity.judgment_coverage` from the lake in object",
        f"storage (latest refresh {_d(report.as_of)}). Counts and dates only: no party name is",
        "read. A county is the record's FIPS jurisdiction; *statewide* means the record names",
        "no county. History: *from YYYY* is a dataset read from that year (complete once its",
        "build finished), *current list* holds only what is listed or owed today (a rolling",
        "window), *start not stated* means the source's config does not say how far back it",
        "goes. Federal judgments are counted separately, under the district's state (a court",
        "named only us.district, under the state of the county given).",
        "",
        "## By state",
        "",
        "| State | Sources | Judgments | Earliest year | Federal judgments |",
        "|---|---:|---:|---:|---:|",
    ]
    for st in sorted(by_state):
        cells = by_state[st]
        first = _min(c.earliest for c in cells)
        out.append(
            f"| {st} | {len({c.source_id for c in cells})} | "
            f"{sum(c.judgments for c in cells):,} | {first.year if first else '-'} | "
            f"{fed_by_state.get(st, 0):,} |"
        )
    none = [s for s in STATES if s not in by_state]
    out += [
        "",
        f"## States with no state or local judgment source ({len(none)})",
        "",
        "Federal district courts cover these states only through the federal sources below.",
        "",
        ", ".join(none) if none else "None.",
        "",
        "## Federal courts by district",
        "",
        "| Source | District | States | Judgments | Earliest | Latest | With amount "
        "| Satisfied | Refreshed |",
        "|---|---|---|---:|---|---|---:|---:|---|",
    ]
    fed: dict[tuple[str, str], list[Cell]] = defaultdict(list)
    for c in fed_cells:
        fed[(c.source_id, c.court)].append(c)
    for (sid, court), cells in sorted(fed.items()):
        n = sum(c.judgments for c in cells)
        out.append(
            f"| {sid} | {court} | {_district_states(cells)} | {n:,} | "
            f"{_d(_min(c.earliest for c in cells))} | {_d(_max(c.latest for c in cells))} | "
            f"{_pct(sum(c.with_amount for c in cells), n)} | "
            f"{_pct(sum(c.satisfied for c in cells), n)} | {_d(cells[0].refreshed)} |"
        )
    out += [
        "",
        "## State and local sources by county",
        "",
        "| State | County | FIPS | Source | Court or office | Kind | Legal form | Judgments "
        "| Earliest | Latest | With amount | Satisfied | Refreshed | History |",
        "|---|---|---|---|---|---|---|---:|---|---|---:|---:|---|---|",
    ]
    for c in sorted(state_cells, key=lambda c: (c.state, c.county_fips, c.source_id, c.court)):
        hist = c.history + ("" if c.complete or c.history == "current list" else " (partial)")
        out.append(
            f"| {c.state} | {_county_name(c.county_fips)} | {c.county_fips} | {c.source_id} | "
            f"{c.court} | {c.kind} | {c.legal_form} | {c.judgments:,} | {_d(c.earliest)} | "
            f"{_d(c.latest)} | {_pct(c.with_amount, c.judgments)} | "
            f"{_pct(c.satisfied, c.judgments)} | {_d(c.refreshed)} | {hist} |"
        )
    out += [
        "",
        "## Loaded, but holding no judgments",
        "",
        "Listed with a judgment kind and loaded, but no row is a judgment (in a mixed recorder",
        "index only JUDGMENT_LIEN and ABSTRACT_OF_JUDGMENT count). Most common doc types:",
        "",
    ]
    out += [f"- {s}: {t}" for s, t in sorted(report.no_judgments.items())] or ["None."]
    out += [
        "",
        "## Judgment sources with nothing in the lake",
        "",
        "Listed in config/debt_kinds.yaml with a judgment kind, but no judgment or instrument",
        "rows were found in storage (not built yet, or built under another name).",
        "",
    ]
    out += [f"- {s}" for s in report.missing] or ["None."]
    out += [
        "",
        "## Left out: dated after retrieval",
        "",
        "Rows whose judgment date is later than the day they were fetched (hearings still",
        "scheduled, or a bad date). They are not counted above.",
        "",
    ]
    out += [f"- {s}: {n:,}" for s, n in sorted(report.future.items())] or ["None."]
    out += [
        "",
        "## Every judgment source",
        "",
        ", ".join(sources),
        "",
    ]
    return "\n".join(out)


# ------------------------------------------------------------------------------------- main


def fetch(store: Store, lake: Path, sources: list[str]) -> dict[str, dict[str, str]]:
    """Download each source's judgment tables (only those) and its state bundle."""
    states: dict[str, dict[str, str]] = {}
    for sid in sources:
        top, folders = store.list_dir(f"{sid}/")
        if BUNDLE in top:
            states[sid] = json.loads(store.download(f"{sid}/{BUNDLE}"))
        wanted = [t for t in TABLES if t in folders]
        # Where a source has judgment rows, its instruments are not needed (and can be large).
        if "judgment" in wanted:
            wanted = [t for t in wanted if not t.startswith("instrument")]
        if wanted:
            n = pull_parts(store, lake, [sid], wanted)
            print(f"{sid}: {', '.join(wanted)} ({n} new files)", flush=True)
    return states


# Tables whose row counts the counts-only page shows (from each source's _counts.json).
COUNT_TABLES = ("judgment", "judgment_event", "judgment_lien_filing", "instrument", "court_case")


def fetch_counts(store: Store, sources: list[str]) -> dict[str, dict[str, int] | None]:
    """Each source's _counts.json (rows per table, a few hundred bytes), or None when the lake
    holds nothing for it. Nothing else is downloaded."""
    from concurrent.futures import ThreadPoolExecutor

    def one(sid: str) -> dict[str, int] | None:
        top, _folders = store.list_dir(f"{sid}/")
        if "_counts.json" not in top:
            return None
        raw = json.loads(store.download(f"{sid}/_counts.json"))
        return {str(k): int(v) for k, v in raw.items() if isinstance(v, int)}

    with ThreadPoolExecutor(8) as pool:
        return dict(zip(sources, pool.map(one, sources), strict=True))


def source_state(source_id: str) -> str:
    """'pa.lackawanna.civil_judgments' -> 'PA'; 'US' for a federal source."""
    return source_id.split(".", 1)[0].upper()


def render_counts(
    counts: Mapping[str, Mapping[str, int] | None],
    kinds: Mapping[str, str],
    on: date,
    endings: str = "",
    detail: str = "",
) -> str:
    """The page from row counts alone: which states hold a judgment source now, and each
    source's rows. A recorder index's instruments are every recorded document, not only its
    judgments: their judgment count needs the full run."""
    loaded = {s: c for s, c in counts.items() if c}
    court = {s for s, c in loaded.items() if c.get("judgment")}
    listed = {s for s, c in loaded.items() if s not in court and c.get("instrument")}
    by_state: dict[str, list[str]] = defaultdict(list)
    for s in sorted(court | listed):
        if not s.startswith(FEDERAL):
            by_state[source_state(s)].append(s)
    states = sorted(set(STATES) - {"US"})
    none = [st for st in states if st not in by_state]
    out = [
        "# Judgment coverage",
        "",
        f"Rebuilt on {on.isoformat()} by `uv run python -m equity.judgment_coverage "
        "--counts-only` from each judgment source's row counts in the lake (`_counts.json`):",
        "counts only, no party name is read. A *court* source holds judgment rows; a *list or",
        "index* source holds recorded documents (a lien list, or a recorder index whose",
        "instruments include deeds and mortgages, so its instrument count is not a count of",
        "judgments). *Endings* rows are the events and filings that can end a judgment",
        "(`judgment_event`, `judgment_lien_filing`), not endings themselves: the measured",
        "endings are below.",
        "",
        "## By state",
        "",
        "| State | Court sources | Judgments | Event rows | Filing rows | List or index sources "
        "| Their instruments |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for st, srcs in sorted(by_state.items()):
        c = [loaded[s] for s in srcs if s in court]
        lst = [loaded[s] for s in srcs if s in listed]
        out.append(
            f"| {st} | {len(c)} | {sum(x.get('judgment', 0) for x in c):,} | "
            f"{sum(x.get('judgment_event', 0) for x in c):,} | "
            f"{sum(x.get('judgment_lien_filing', 0) for x in c + lst):,} | {len(lst)} | "
            f"{sum(x.get('instrument', 0) for x in lst):,} |"
        )
    out += [
        "",
        f"## States with no state or local judgment source loaded ({len(none)})",
        "",
        "Federal district courts cover these states only through the federal sources.",
        "",
        ", ".join(none) or "None.",
        "",
        "## Every judgment source loaded",
        "",
        "| Source | State | Kind | " + " | ".join(COUNT_TABLES) + " |",
        "|---|---|---|" + "---:|" * len(COUNT_TABLES),
    ]
    for s in sorted(court | listed):
        row = loaded[s]
        out.append(f"| {s} | {source_state(s)} | {kinds.get(s, '')} | "
                   + " | ".join(f"{row.get(t, 0):,}" for t in COUNT_TABLES) + " |")  # fmt: skip
    missing = sorted(s for s in counts if s not in court | listed)
    out += [
        "",
        f"## Judgment sources with nothing in the lake ({len(missing)})",
        "",
        "Listed in config/debt_kinds.yaml with a judgment kind, but the lake holds no judgment",
        "or instrument rows for them (not built yet, or built under another name).",
        "",
        ", ".join(missing) or "None.",
        "",
    ]
    if endings:
        out += [endings.rstrip(), ""]
    if detail:
        out += [detail.rstrip(), ""]
    out += ["## Every judgment source", "", ", ".join(sorted(counts)), ""]
    return "\n".join(out)


def older_detail(page: str) -> str:
    """The per-district and per-county sections of a page the full run wrote, under a heading
    that dates them, so a counts-only rebuild keeps them."""
    at = page.find("## Federal courts by district")
    if at < 0:
        return ""
    import re

    m = re.search(r"latest refresh (\d{4}-\d{2}-\d{2})", page)
    when = m.group(1) if m else "an earlier run"
    body = page[at:]
    cut = body.find("## Judgment sources with nothing in the lake")
    body = body[:cut] if cut >= 0 else body
    return (f"# Detail from the full run of {when}\n\nNot rebuilt here: these sections need "
            "every source's judgment tables (about 14.6 GB to download). Counts as of that run."
            "\n\n### " + body.removeprefix("## ").replace("\n## ", "\n### "))  # fmt: skip


def pack(section: str) -> str:
    """Table rows with tabs between their cells, for the kept file. Written as in the page, git
    takes the kept file for the old page renamed, and a branch that changed the page would merge
    its changes into the measured counts."""
    return "\n".join(
        "\t".join(line[2:-2].split(" | ")) if line.startswith("| ") and " | " in line else line
        for line in section.split("\n")
    )


def unpack(section: str) -> str:
    """The table rows of `pack` as the page shows them."""
    return "\n".join("| " + " | ".join(line.split("\t")) + " |" if "\t" in line else line
                     for line in section.split("\n"))  # fmt: skip


def measured(text: str) -> tuple[str, str, str]:
    """The kept file as (its opening, the endings, the full run's detail)."""
    at = text.find(DETAIL)
    head, detail = (text, "") if at < 0 else (text[:at], text[at:])
    at = head.find(ENDINGS)
    head, endings = (head, "") if at < 0 else (head[:at], head[at:])
    return head.rstrip(), unpack(endings.rstrip()), unpack(detail.rstrip())


def keep_measured(
    path: Path, *, endings: str = "", detail: str = "", save: bool = True
) -> tuple[str, str]:
    """Put newly measured sections in the kept file (unless not `save`); one not given stays as
    it is. Returns (endings, detail) as they are now."""
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    head, old_endings, old_detail = measured(old)
    now = (endings.rstrip() or old_endings, detail.rstrip() or old_detail)
    if save and now != (old_endings, old_detail):
        parts = [head or "# Judgment coverage: measured sections", *map(pack, now)]
        text = "\n\n".join(p for p in parts if p) + "\n"
        path.write_text(text, encoding="utf-8", newline="\n")
    return now


def read_endings(path: Path) -> str:
    """The --endings file: one section under the ENDINGS heading."""
    text = path.read_text(encoding="utf-8-sig").strip()
    if not text.startswith(ENDINGS) or DETAIL in text:
        raise ValueError(f"{path}: wants one section that starts with '{ENDINGS} (...)'")
    return text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.judgment_coverage")
    ap.add_argument("--lake", default="data/lake")
    ap.add_argument("--offline", action="store_true", help="read data/lake as it is")
    ap.add_argument("--report", default=str(REPORT))
    ap.add_argument("--measured", type=Path,
                    help="the file of measured sections (default: the committed one)")  # fmt: skip
    ap.add_argument("--db", default="data/judgment_coverage.duckdb")
    ap.add_argument("--parquet", default="data/derived/judgment_coverage/record_coverage.parquet")
    ap.add_argument("--counts-only", action="store_true",
                    help="rebuild the page from each source's _counts.json alone (no tables "
                    "downloaded), with the kept measured sections at its end")  # fmt: skip
    ap.add_argument("--endings", help="a markdown file of measured endings to keep "
                    "(equity.quality.endings measure)")  # fmt: skip
    args = ap.parse_args(argv)
    # A page written elsewhere is a trial: it leaves the committed sections alone.
    save = args.measured is not None or Path(args.report) == REPORT
    kept: Path = args.measured or MEASURED
    new = read_endings(Path(args.endings)) if args.endings else ""
    kinds, classes = load_kinds()
    sources = judgment_sources(kinds)
    if args.counts_only:
        store = Store(base_url=os.environ.get("SUPABASE_STORAGE_URL", DEFAULT_URL),
                      key=os.environ.get("SUPABASE_SECRET_KEY") or None)  # fmt: skip
        counts = fetch_counts(store, sources)
        page = Path(args.report)
        endings, detail = keep_measured(kept, endings=new, save=save)
        page.write_text(render_counts(counts, kinds, datetime.now(UTC).date(), endings, detail),
                        encoding="utf-8", newline="\n")  # fmt: skip
        print(f"wrote {page}: {sum(1 for c in counts.values() if c)} of {len(counts)} "
              "judgment sources have row counts in the lake")  # fmt: skip
        return 0
    lake = Path(args.lake)
    states: dict[str, dict[str, str]] = {}
    if not args.offline:
        store = Store(base_url=os.environ.get("SUPABASE_STORAGE_URL", DEFAULT_URL),
                      key=os.environ.get("SUPABASE_SECRET_KEY") or None)  # fmt: skip
        states = fetch(store, lake, sources)
    report = build(lake, sources, kinds, classes, states)
    if not args.offline and not report.cells:
        print("no judgment in what was downloaded: nothing written", file=sys.stderr)
        return 1
    page_text = render(report, sources)
    Path(args.report).write_text(page_text, encoding="utf-8", newline="\n")
    if not args.offline:  # a full run measured every county again
        keep_measured(kept, endings=new, detail=older_detail(page_text), save=save)
    at = datetime.now(UTC)
    n = write_coverage(coverage_rows(report, at), Path(args.db), Path(args.parquet), at)
    print(f"wrote {args.report}: {len(report.cells)} source-county cells, "
          f"{len(report.missing)} sources missing; record_coverage: {n} current rows")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
