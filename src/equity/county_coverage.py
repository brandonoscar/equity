"""Generate docs/coverage_by_county.md: for every county (5-digit FIPS), the registered sources
that load there, by group, with each source's access route, cost model and refresh schedule.

    uv run python -m equity.county_coverage > docs/coverage_by_county.md
    uv run python -m equity.county_coverage --lake data/lake > data/derived/coverage_by_county.md

The page is built from config alone (the adapter registry's `source` rows,
config/debt_kinds.yaml, config/judgment_filings.yaml and config/refresh.yaml), after each merge
(equity.coverage_pages), and is not committed. With --lake, the first and last record date, last
fetch and last refresh of every source found in a local lake are filled in, and a section lists
the record dates per county; that copy goes under data/derived/, not docs/.

A source's place is its `source` row's jurisdiction: a 5-digit FIPS is a county; a 2-digit FIPS
(or the state's USPS code) is the state, placed in a county when the id's second part names one
(`ak.anchorage.parcels` -> Anchorage Municipality, as equity.lake_gaps reads county layers) and
otherwise shown as "(state)": the whole state, or a city, town or region the row does not place
(`ny.nyc.parcels`); anything else (US, a federal court id) is federal.

Groups (the first rule that applies):
  business  id ends with .business (a Secretary of State registry)
  sales     the id's last part names a sale or transfer file (SALES_SUFFIX)
  recorder  a recorder or clerk index: a deed / mortgage source equity.gaps counts
            (INSTRUMENT_SOURCES), a source in config/judgment_filings.yaml, or an id ending
            .recorder_index, .clerk_index or .recorder_daily_notebook
  parcels   source kind parcel_statewide or assessor (assessment-ratio tables excepted)
  court     debt kind court_judgment, foreclosure, eviction or housing_court_case, or source
            kind court or bankruptcy
  tax       debt kind tax_delinquency, tax_lien, tax_warrant or special_assessment, or an id
            whose last part names a tax or delinquency list
  liens     any other debt kind in config/debt_kinds.yaml
  other     everything else (permits, licences, zoning, area facts...)

Whether a county's coverage is complete is the owner's call (G7): nothing here computes or
stores such a flag.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity import refresh
from equity.config import CONFIG_DIR
from equity.gaps import ENTITY_SUFFIX, INSTRUMENT_SOURCES
from equity.geo import counties

GROUPS = (
    ("parcels", "Parcels / owners"),
    ("recorder", "Recorder index"),
    ("sales", "Sales / transfers"),
    ("court", "Court cases"),
    ("tax", "Tax"),
    ("liens", "Liens / other debts"),
    ("business", "Business registry"),
    ("other", "Other"),
)
SALES_SUFFIX = re.compile(
    r"^(last_sale|last_deed|last_transfer|latest_sales|sales|sales_history|sales_disclosures|sdf|sr1a"
    r"|(property|parcel)_sales(_\d.*)?|(property_)?transfers(_\d.*)?)$"
)
RECORDER_SUFFIXES = (".recorder_index", ".clerk_index", ".recorder_daily_notebook")
PARCEL_KINDS = ("parcel_statewide", "assessor")
RATIO_SUFFIXES = ("assessment_ratios", "equalization_rates", "equalized_grand_list")
COURT_DEBTS = ("court_judgment", "foreclosure", "eviction", "housing_court_case")
COURT_KINDS = ("court", "bankruptcy")
TAX_DEBTS = ("tax_delinquency", "tax_lien", "tax_warrant", "special_assessment")
TAX_WORDS = re.compile(r"(^|_)(tax|taxes|delinquent|delinquency)(_|$)")
JUDGMENT_FILINGS = CONFIG_DIR / "judgment_filings.yaml"
COUNTY_WORDS = (" city and borough", " county", " parish", " borough", " municipality",
                " census area", " city")  # fmt: skip
# The record date read from each table (the first table a source has, in this order).
RECORD_DATES = (
    ("instrument", "recorded_on"),
    ("judgment", "entered_on"),
    ("court_case", "filed_on"),
    ("judgment_lien_filing", "filed_on"),
    ("bankruptcy", "petition_on"),
    ("docket_entry", "entry_date"),
    ("forced_sale", "scheduled_on"),
    ("tax_sale_event", "event_date"),
    ("surplus_claim", "filed_on"),
    ("tax_delinquency_snapshot", "observed_on"),
    ("owner_snapshot", "observed_on"),
    ("business", "formed_on"),
)


@dataclass(frozen=True)
class SourceInfo:
    source_id: str
    group: str
    scope: str  # county | state | federal
    state: str  # USPS code, "US" for federal
    fips: str  # 5 digits (county), 2 digits (state) or "" (federal)
    access_method: str
    cost_model: str
    refresh: str  # the refresh.yaml rule, "by hand" when none matches
    publisher: str  # refresh.yaml publisher_updates, "" when not listed


@dataclass(frozen=True)
class Dates:
    """One source's records in one jurisdiction, as a local lake holds them."""

    source_id: str
    jurisdiction: str
    table: str
    rows: int
    first: date | None
    last: date | None
    fetched: date | None


@dataclass(frozen=True)
class LakeState:
    dates: tuple[Dates, ...] = ()
    refreshed: Mapping[str, date] = field(default_factory=dict)

    def of(self, source_id: str) -> tuple[date | None, date | None, date | None, date | None]:
        mine = [d for d in self.dates if d.source_id == source_id]
        firsts = [d.first for d in mine if d.first]
        lasts = [d.last for d in mine if d.last]
        fetched = [d.fetched for d in mine if d.fetched]
        return (min(firsts) if firsts else None, max(lasts) if lasts else None,
                max(fetched) if fetched else None, self.refreshed.get(source_id))  # fmt: skip


def recorder_ids(source_ids: Iterable[str], filings: Path = JUDGMENT_FILINGS) -> set[str]:
    listed = set((yaml.safe_load(filings.read_text()) or {}).get("sources") or {})
    return {
        s
        for s in source_ids
        if s.startswith(INSTRUMENT_SOURCES) or s in listed or s.endswith(RECORDER_SUFFIXES)
    }


def group_of(source_id: str, kind: str, debt_kind: str | None, recorders: set[str]) -> str:
    last = source_id.rsplit(".", 1)[-1]
    if source_id.endswith(ENTITY_SUFFIX):
        return "business"
    if SALES_SUFFIX.match(last):
        return "sales"
    if source_id in recorders:
        return "recorder"
    if kind in PARCEL_KINDS and last not in RATIO_SUFFIXES:
        return "parcels"
    if debt_kind in COURT_DEBTS or kind in COURT_KINDS:
        return "court"
    if debt_kind in TAX_DEBTS or TAX_WORDS.search(last):
        return "tax"
    if debt_kind:
        return "liens"
    return "other"


@cache
def _states() -> tuple[dict[str, str], dict[str, str]]:
    by_fips = {c.state_fips: c.state for c in counties()}
    return by_fips, {st: f for f, st in by_fips.items()}


def _alnum(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return "".join(ch for ch in ascii_text.lower() if ch.isalnum())


@cache
def _county_slugs(state: str) -> dict[str, str]:
    """County names in a state as source-id slugs ('anchorage', 'stlouiscounty',
    'virginiabeach') -> 5-digit FIPS. A name and its bare form (no County, Parish, city...)
    both count; a bare form two counties share (St. Louis County and city) is left out."""
    full: dict[str, str] = {}
    bare: dict[str, list[str]] = defaultdict(list)
    for c in counties():
        if c.state != state:
            continue
        full[_alnum(c.name)] = c.fips5
        n = c.name.lower()
        suffix = next((w for w in COUNTY_WORDS if n.endswith(w)), "")
        bare[_alnum(n.removesuffix(suffix))].append(c.fips5)
    return {**{k: v[0] for k, v in bare.items() if len(v) == 1}, **full}


def _place(source_id: str, jurisdiction: str) -> tuple[str, str, str]:
    """(scope, state, fips) from the source row's jurisdiction; a row naming only its state
    is placed in the county its id names (`ak.anchorage.parcels` -> Anchorage)."""
    by_fips, fips_of = _states()
    j = str(jurisdiction).strip()
    if len(j) == 5 and j.isdigit() and j[:2] in by_fips:
        return "county", by_fips[j[:2]], j
    if len(j) == 2 and j.isdigit() and j in by_fips:
        state = by_fips[j]
    elif j.upper() in fips_of and source_id.split(".")[0] == j.lower():
        state = j.upper()
    else:
        return "federal", "US", ""
    parts = source_id.split(".")
    county = _county_slugs(state).get(_alnum(parts[1])) if len(parts) > 2 else None
    if county:
        return "county", state, county
    return "state", state, fips_of[state]


def _hours(h: float) -> str:
    return f"every {h:g} h"


def refresh_text(source_id: str, rule_list: list[refresh.Rule]) -> str:
    rule = refresh.rule_for(source_id, rule_list)
    if rule is None:
        return "by hand"
    return f"{_hours(rule.every.total_seconds() / 3600)}, {rule.mode}"


def publisher_text(value: float | str | None, listed: bool) -> str:
    if not listed:
        return ""
    if value is None:
        return "not stated"
    if value == refresh.FIXED:
        return "fixed extract"
    return _hours(float(value))


def build(
    source_rows: Iterable[Mapping[str, Any]],
    debt_kinds: Mapping[str, str],
    recorders: set[str],
    rule_list: list[refresh.Rule],
    publisher: Mapping[str, float | str | None],
) -> list[SourceInfo]:
    """One SourceInfo per source row (each row a `source` table row with its source_id)."""
    out = []
    for row in sorted(source_rows, key=lambda r: str(r["source_id"])):
        sid = str(row["source_id"])
        scope, state, fips = _place(sid, str(row.get("jurisdiction") or ""))
        out.append(SourceInfo(
            source_id=sid,
            group=group_of(sid, str(row.get("kind") or ""), debt_kinds.get(sid), recorders),
            scope=scope, state=state, fips=fips,
            access_method=str(row.get("access_method") or ""),
            cost_model=str(row.get("cost_model") or ""),
            refresh=refresh_text(sid, rule_list),
            publisher=publisher_text(publisher.get(sid), sid in publisher),
        ))  # fmt: skip
    return out


# -- lake (optional) ------------------------------------------------------------------------------


def _files(src: Path, table: str) -> list[str]:
    return [p.as_posix() for p in sorted((src / table).glob("*.parquet"))]


def _as_date(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def measure_source(con: duckdb.DuckDBPyConnection, src: Path) -> list[Dates]:
    """Record dates per jurisdiction of one lake source folder, from the first RECORD_DATES
    table it holds (current rows only). No name or address table is read."""
    for table, column in RECORD_DATES:
        files = _files(src, table)
        if not files:
            continue
        paths = ", ".join(f"'{f}'" for f in files)
        try:
            rows = con.execute(
                f"SELECT jurisdiction, count(*), min({column}), max({column}), "  # noqa: S608
                f"max(retrieved_at) FROM read_parquet([{paths}], union_by_name = true) "
                "WHERE superseded_at IS NULL GROUP BY jurisdiction ORDER BY jurisdiction"
            ).fetchall()
        except duckdb.Error:
            continue  # a table without the column: try the next
        return [Dates(src.name, str(j), table, int(n), _as_date(lo), _as_date(hi), _as_date(at))
                for j, n, lo, hi, at in rows]  # fmt: skip
    return []


def last_refresh(src: Path) -> date | None:
    """The source's last refresh (equity.refresh `_refreshed.json`, or the same file in the
    `_state.json` bundle)."""
    text = None
    if (src / refresh.REFRESHED).exists():
        text = (src / refresh.REFRESHED).read_text(encoding="utf-8")
    elif (src / "_state.json").exists():
        text = json.loads((src / "_state.json").read_text(encoding="utf-8")).get(refresh.REFRESHED)
    if not text:
        return None
    at = json.loads(text).get("at")
    return _as_date(at) if isinstance(at, str) else None


def read_lake(lake: Path, source_ids: Iterable[str]) -> LakeState:
    con = duckdb.connect()
    dates: list[Dates] = []
    refreshed: dict[str, date] = {}
    for sid in sorted(set(source_ids)):
        src = lake / sid
        if not src.is_dir():
            continue
        dates += measure_source(con, src)
        if (at := last_refresh(src)) is not None:
            refreshed[sid] = at
    return LakeState(tuple(dates), refreshed)


# -- page -----------------------------------------------------------------------------------------


def _d(value: date | None) -> str:
    return value.isoformat() if value else ""


def render(infos: list[SourceInfo], lake: LakeState | None = None) -> str:
    names = {c.fips5: c.name for c in counties()}
    all_counties: dict[str, list[str]] = defaultdict(list)
    for c in counties():
        all_counties[c.state].append(c.fips5)
    label = dict(GROUPS)
    order = {g: i for i, (g, _) in enumerate(GROUPS)}
    costs = Counter(i.cost_model for i in infos)
    by_state: dict[str, list[SourceInfo]] = defaultdict(list)
    for i in infos:
        by_state[i.state].append(i)
    lines = [
        "# Coverage by county",
        "",
        "Generated by `uv run python -m equity.county_coverage` from the adapter registry (each "
        "source's `source` row: jurisdiction, access method, cost model), "
        "`config/debt_kinds.yaml`, `config/judgment_filings.yaml` and `config/refresh.yaml` "
        "(rebuilt after each merge). Do not edit by hand. It states what is registered for each "
        "county; whether that is complete is the owner's call (G7).",
        "",
        "A source's county is its `source` row's jurisdiction (5-digit FIPS). A row that names "
        "only its state (2-digit FIPS) is placed in the county its id names "
        "(`ak.anchorage.parcels`); otherwise it is shown as `(state)`: the whole state, or a "
        "city, town or region the row does not place (`ny.nyc.parcels`, `ri.warwick.parcels`). "
        "Groups, first rule that applies: business "
        "registry (`*.business`); sales / transfers (a sale or transfer file); recorder index "
        "(a deed or mortgage index counted in docs/gaps.md, a source in "
        "`config/judgment_filings.yaml`, or `*.recorder_index` / `*.clerk_index`); parcels / "
        "owners (source kind parcel_statewide or assessor); court cases (debt kind "
        "court_judgment, foreclosure, eviction or housing_court_case, or a court or bankruptcy "
        "source); tax (a tax debt kind or a tax or delinquency list); liens / other debts (any "
        "other debt kind); other.",
        "",
        "Refresh: the `config/refresh.yaml` rule (every N hours, mode), or `by hand` when no "
        "rule matches. Publisher: how often the publisher adds to the source "
        "(`publisher_updates` in the same file: every N hours, a fixed extract, or not stated), "
        "blank when not listed. First / last record, last fetch and last refresh come from a "
        "local lake (`--lake data/lake`) and are blank in this copy, which is built "
        "from config alone.",
        "",
        "Cost model as the source rows state it: "
        + ", ".join(f"{k} ({n})" for k, n in sorted(costs.items()))
        + ". Adapters never log in or pay (src/equity/adapters/base.py); paid and login routes "
        "are researched in `docs/sources/`, not registered.",
        "",
        "## Summary by state",
        "",
        "| State | Counties | Counties with a county source | County sources | (state) "
        "sources | County sources by group | (state) sources by group |",
        "|---|---|---|---|---|---|---|",
    ]

    def by_group(items: list[SourceInfo]) -> str:
        n = Counter(i.group for i in items)
        return ", ".join(f"{g} ({n[g]})" for g, _ in GROUPS if n[g]) or "—"

    states = sorted(s for s in by_state if s != "US")
    for st in states:
        mine = by_state[st]
        local = [i for i in mine if i.scope == "county"]
        wide = [i for i in mine if i.scope == "state"]
        lines.append(
            f"| {st} | {len(all_counties[st])} | {len({i.fips for i in local})} | {len(local)} | "
            f"{len(wide)} | {by_group(local)} | {by_group(wide)} |"
        )
    federal = by_state.get("US", [])
    lines += ["", "## Federal and national sources", "",
              f"{len(federal)} sources whose jurisdiction is national or a federal court "
              "district; they are not tied to one county.", ""]  # fmt: skip
    for g, title in GROUPS:
        ids = [i.source_id for i in federal if i.group == g]
        if ids:
            lines.append(f"- {title} ({len(ids)}): " + ", ".join(f"`{s}`" for s in ids))
    head = ("| County | FIPS | Group | Source | Access | Cost | Refresh | Publisher | "
            "First record | Last record | Last fetch | Last refresh |")  # fmt: skip
    for st in states:
        rows = sorted(by_state[st], key=lambda i: (i.scope != "state",
                      names.get(i.fips, ""), i.fips, order[i.group], i.source_id))  # fmt: skip
        lines += ["", f"## {st}", "", head, "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for i in rows:
            county = "(state)" if i.scope == "state" else names.get(i.fips, i.fips)
            first, last, fetched, refreshed = lake.of(i.source_id) if lake else (None,) * 4
            lines.append(
                f"| {county} | {i.fips} | {label[i.group]} | `{i.source_id}` | "
                f"{i.access_method} | {i.cost_model} | {i.refresh} | {i.publisher} | "
                f"{_d(first)} | {_d(last)} | {_d(fetched)} | {_d(refreshed)} |"
            )
    if lake is not None:
        lines += ["", "## Record dates by county (lake)", "",
                  "Current rows per source and row jurisdiction, from the first table the "
                  "source holds of: " + ", ".join(f"{t}.{c}" for t, c in RECORD_DATES) + ".",
                  "", "| FIPS | County | Source | Table | Rows | First record | Last record | "
                  "Last fetch |", "|---|---|---|---|---|---|---|---|"]  # fmt: skip
        for d in sorted(lake.dates, key=lambda d: (d.jurisdiction, d.source_id)):
            lines.append(
                f"| {d.jurisdiction} | {names.get(d.jurisdiction, '')} | `{d.source_id}` | "
                f"{d.table} | {d.rows:,} | {_d(d.first)} | {_d(d.last)} | {_d(d.fetched)} |"
            )
    return "\n".join(lines) + "\n"


def registry_rows() -> list[dict[str, Any]]:
    from equity.adapters.registry import REGISTRY

    return [{**cls().source_row(), "source_id": cls.source_id} for cls in REGISTRY]


def main(argv: list[str] | None = None) -> int:
    from equity.matching.resolve import debt_kinds

    ap = argparse.ArgumentParser(prog="equity.county_coverage")
    ap.add_argument("--lake", type=Path, help="local lake to read record dates from")
    args = ap.parse_args(argv)
    rows = registry_rows()
    ids = [str(r["source_id"]) for r in rows]
    infos = build(rows, debt_kinds(), recorder_ids(ids), refresh.rules(),
                  refresh.publisher_updates())  # fmt: skip
    lake = read_lake(args.lake, ids) if args.lake else None
    sys.stdout.write(render(infos, lake))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
