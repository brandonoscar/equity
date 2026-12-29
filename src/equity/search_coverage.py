"""What a search covered and how old it is, so an empty answer is never read as "it does not
exist".

    uv run python -m equity.search_coverage --state OH            # the coverage list
    uv run python -m equity.search_coverage --state OH --county Trumbull --json

The coverage list has one row per indexed source and kind of record: the source, its county,
the kind (owners, documents, cases, companies, or names when a source holds only names), how
many records, their first and last date, and when the source was last read. It is worked out
from the index, or read from its `source_coverage` table when a build stored one (`store`).

`report` gives one of three answers about any tool call of equity.mcp_server:

    found          records came back
    nothing_found  no match in N loaded sources, whose records run through a date
    not_covered    the index holds nothing that could have answered, and why: no source is
                   registered there, one is registered but not in this index, its kind is kept
                   out of searches, or the table the tool reads was never built

"No match" means not collected here, not "does not exist" (the wording of docs/mentions.md).
What is registered comes from the adapter registry. Loading that takes about 10 seconds, so the
list is kept in data/derived/registered_sources.json until a config or a source file changes.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

import duckdb

from equity import county_coverage, refresh
from equity.geo import counties
from equity.search import _has, _in, _rows
from equity.search_index import DEFAULT_DB, connect, restricted_sources

ROOT = Path(__file__).resolve().parents[2]
KEPT = ROOT / "data" / "derived" / "registered_sources.json"
NOTE = "No match here means not collected here, not that it does not exist."
# kind of record -> (index table, its date)
KINDS: dict[str, tuple[str, str]] = {
    "owners": ("owners", "observed_on"),
    "documents": ("instruments", "recorded_on"),
    "cases": ("cases", "filed_on"),
    "companies": ("businesses", "formed_on"),
    "tax lists": ("tax_delinquencies", "observed_on"),
    "sales": ("forced_sales", "coalesce(held_on, scheduled_on)"),
}
FIRST_YEAR = 1700  # a county typo (year 0205, 9926) is not a coverage date
READ_FILES = 20  # newest fetch logs read for a source's read date
COLUMNS = {
    "source_id": "VARCHAR", "state": "VARCHAR", "fips": "VARCHAR", "county": "VARCHAR",
    "kind": "VARCHAR", "records": "BIGINT", "first_on": "DATE", "last_on": "DATE",
    "read_on": "DATE", "indexed_on": "DATE",
}  # fmt: skip


@dataclass(frozen=True)
class Cover:
    """One source and kind of record in the index."""

    source_id: str
    state: str
    fips: str  # 5 digits when the source is one county's, else ""
    county: str
    kind: str
    records: int
    first_on: date | None
    last_on: date | None
    read_on: date | None  # when the source was last read, if the build stored it
    indexed_on: date


@dataclass(frozen=True)
class Registered:
    source_id: str
    state: str
    fips: str
    group: str  # equity.county_coverage.GROUPS


@cache
def _county_names() -> dict[str, str]:
    return {c.fips5: c.name for c in counties()}


def _inputs() -> str:
    """A key of the files the registry is built from: it changes when one of them does."""
    files = [*(ROOT / "config").rglob("*"), *(ROOT / "src" / "equity").rglob("*.py")]
    at = sorted((str(f.relative_to(ROOT)), s.st_size, s.st_mtime_ns)
                for f in files if f.is_file() for s in (f.stat(),))  # fmt: skip
    return hashlib.sha256(json.dumps(at).encode()).hexdigest()


def _from_registry() -> list[Registered]:
    from equity.matching.resolve import debt_kinds

    rows = county_coverage.registry_rows()
    infos = county_coverage.build(
        rows, debt_kinds(),
        county_coverage.recorder_ids([str(r["source_id"]) for r in rows]),
        refresh.rules(), refresh.publisher_updates())  # fmt: skip
    return [Registered(i.source_id, i.state, i.fips if i.scope == "county" else "", i.group)
            for i in infos]  # fmt: skip


@cache
def registered(kept: Path = KEPT) -> dict[str, Registered]:
    """Every registered source with its place and group: the kept list when it is of today's
    configs and code, else the adapter registry's, which is then kept."""
    key = _inputs()
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
        stored = json.loads(kept.read_text(encoding="utf-8"))
        if stored["key"] == key:
            return {r[0]: Registered(*r) for r in stored["sources"]}
    found = _from_registry()
    text = json.dumps({"key": key, "sources": [[r.source_id, r.state, r.fips, r.group]
                                               for r in found]})  # fmt: skip
    with contextlib.suppress(OSError):  # a read-only checkout: read the registry each time
        kept.parent.mkdir(parents=True, exist_ok=True)
        tmp = kept.with_name(f"{kept.name}.{os.getpid()}.tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(kept)
    return {r.source_id: r for r in found}


# -- the coverage list ---------------------------------------------------------------------------


def _measure(con: duckdb.DuckDBPyConnection) -> list[Cover]:
    """The coverage list from the index's own rows."""
    src = {
        str(r[0]): (str(r[1]), r[2], json.loads(r[3] or "{}"))
        for r in con.execute(
            "SELECT source_id, state, CAST(indexed_at AS DATE), rows FROM sources"
        ).fetchall()
    }
    read: dict[str, date] = {}
    if _has(con, "source_reads"):
        read = dict(con.execute("SELECT source_id, read_on FROM source_reads").fetchall())
    known, names = registered(), _county_names()
    out: list[Cover] = []

    def add(sid: str, kind: str, n: int, first: date | None, last: date | None) -> None:
        state, on, _ = src[sid]
        fips = known[sid].fips if sid in known else ""
        out.append(Cover(sid, state, fips, names.get(fips, ""), kind, n, first, last,
                         read.get(sid), on))  # fmt: skip

    for kind, (table, col) in KINDS.items():
        if not _has(con, table):
            continue
        # a date after the build is a typo in the record, like a year before FIRST_YEAR
        for sid, n, first, last in con.execute(f"""
            SELECT t.source_id, count(*),
                   min({col}) FILTER ({col} >= DATE '{FIRST_YEAR}-01-01'
                                      AND {col} <= CAST(s.indexed_at AS DATE)),
                   max({col}) FILTER ({col} >= DATE '{FIRST_YEAR}-01-01'
                                      AND {col} <= CAST(s.indexed_at AS DATE))
            FROM {table} t JOIN sources s USING (source_id)
            GROUP BY t.source_id""").fetchall():  # noqa: S608
            add(str(sid), kind, int(n), first, last)
    dated = {c.source_id for c in out}
    for sid, (_state, _on, rows) in src.items():
        if sid not in dated and rows.get("names"):
            add(sid, "names", int(rows["names"]), None, None)
    return sorted(out, key=lambda c: (c.state, c.fips, c.source_id, c.kind))


_CACHE: dict[tuple[Any, ...], list[Cover]] = {}


def _build_of(con: duckdb.DuckDBPyConnection) -> tuple[Any, ...]:
    """Which build of the index this is: its number of sources and the newest one's time."""
    return tuple(con.execute("SELECT count(*), max(indexed_at) FROM sources").fetchall()[0])


def covered(con: duckdb.DuckDBPyConnection) -> list[Cover]:
    """The coverage list: the stored table when it was written for this build of the index,
    else measured, once per build in a process."""
    path = con.execute("SELECT path FROM duckdb_databases() WHERE database_name = "
                       "current_database()").fetchall()[0][0]  # fmt: skip
    key = (path, *_build_of(con))
    if path and key in _CACHE:
        return _CACHE[key]
    if _has(con, "source_coverage") and con.execute(
        "SELECT * FROM source_coverage_of").fetchall() == [key[1:]]:  # fmt: skip
        rows = [Cover(**r) for r in _rows(
            con, f"SELECT {', '.join(COLUMNS)} FROM source_coverage", [])]  # noqa: S608  # fmt: skip
    else:
        rows = _measure(con)
    _CACHE.clear()  # one index at a time
    _CACHE[key] = rows
    return rows


def store(con: duckdb.DuckDBPyConnection) -> int:
    """Write the coverage list into the index (source_coverage), so a search does not measure
    it. For compact and pull, after the sources are in. Returns its rows."""
    rows = _measure(con)
    cols = ", ".join(f"{c} {t}" for c, t in COLUMNS.items())
    con.execute(f"CREATE OR REPLACE TABLE source_coverage ({cols})")
    if rows:
        marks = ", ".join("?" for _ in COLUMNS)
        con.executemany(f"INSERT INTO source_coverage VALUES ({marks})",  # noqa: S608
                        [[getattr(r, c) for c in COLUMNS] for r in rows])  # fmt: skip
    con.execute(
        "CREATE OR REPLACE TABLE source_coverage_of AS "
        "SELECT count(*) AS sources, max(indexed_at) AS indexed_at FROM sources"
    )
    return len(rows)


def note_read(con: duckdb.DuckDBPyConnection, source: Any, source_id: str) -> date | None:
    """Keep the day a source was last read (its lake fetch_log) in the index's source_reads.
    For search_index.build, which has the lake at hand. Reads the newest READ_FILES parts."""
    con.execute("CREATE TABLE IF NOT EXISTS source_reads (source_id VARCHAR, read_on DATE)")
    con.execute("DELETE FROM source_reads WHERE source_id = ?", [source_id])
    files = source.files(source_id, "fetch_log")[-READ_FILES:]
    if not files:
        return None
    on = con.execute("SELECT CAST(max(retrieved_at) AS DATE) FROM "
                     "read_parquet(?, union_by_name = true)", [files]).fetchall()[0][0]  # fmt: skip
    if on is None:
        return None
    con.execute("INSERT INTO source_reads VALUES (?, ?)", [source_id, on])
    return date.fromisoformat(str(on))


def coverage_list(
    con: duckdb.DuckDBPyConnection,
    state: str | None = None,
    county: str | None = None,
    kind: str | None = None,
) -> dict[str, Any]:
    """The coverage list for a state or a county (its name or 5-digit FIPS): what is loaded,
    and what is registered there and not in this index."""
    st = state.upper() if state else None
    fips = _fips(county, st) if county else None
    hidden = restricted_sources()
    loaded = [c for c in covered(con)
              if (st is None or c.state == st) and (fips is None or c.fips in (fips, ""))
              and (kind is None or c.kind == kind) and c.source_id not in hidden]  # fmt: skip
    if fips:  # a statewide source counts for a county; another state's does not
        home = next(c.state for c in counties() if c.fips5 == fips)
        loaded = [c for c in loaded if c.state == home]
        st = st or home
    return {"state": st, "county": fips and f"{_county_names()[fips]} ({fips})",
            "sources": [asdict(c) for c in loaded],
            "registered_not_in_index": [asdict(r) for r in _not_loaded(con, st, fips)],
            "note": NOTE}  # fmt: skip


def _fips(county: str, state: str | None) -> str:
    if county in _county_names():
        home = next(c.state for c in counties() if c.fips5 == county)
        if state not in (None, home):
            raise LookupError(f"{county} is {_county_names()[county]}, {home}, not in {state}")
        return county
    want = re.sub(r"[^a-z]", "", county.lower())
    hits = [c.fips5 for c in counties() if (state is None or c.state == state)
            and re.sub(r"[^a-z]", "", c.name.lower()).startswith(want)]  # fmt: skip
    if len(hits) != 1:
        raise LookupError(f"{len(hits)} counties match {county!r}: give a state, the full name "
                          "or the 5-digit FIPS")  # fmt: skip
    return hits[0]


def _not_loaded(con: duckdb.DuckDBPyConnection, state: str | None,
                fips: str | None = None) -> list[Registered]:  # fmt: skip
    have = {str(r[0]) for r in con.execute("SELECT source_id FROM sources").fetchall()}
    return [r for s, r in sorted(registered().items())
            if s not in have and s not in restricted_sources()
            and (state is None or r.state == state)
            and (fips is None or r.fips in (fips, ""))]  # fmt: skip


# -- what one tool call covered ------------------------------------------------------------------


@dataclass
class Scope:
    """Where a tool call looked. `needs` is what it cannot answer without: each entry is a set
    of kinds of record, any one of which will do."""

    state: str | None = None
    fips: str | None = None
    sources: tuple[str, ...] = ()  # the call names these sources and looks nowhere else
    needs: tuple[tuple[str, frozenset[str]], ...] = ()
    table: str | None = None  # a table a build stores, which the tool reads
    lacks: tuple[str, ...] = ()  # more it could not look in, in words
    blocked: str | None = None  # nothing could be looked up, in words
    reason: str = "category_not_loaded"  # and in one fixed word, for equity.search_counts


ANYWHERE = "in any state"
OWNERS = ("property owners", frozenset({"owners"}))
DEBTS = ("recorded documents or court cases", frozenset({"documents", "cases"}))
CASES = ("court cases", frozenset({"cases"}))
DOCUMENTS = ("recorded documents", frozenset({"documents"}))
COMPANIES = ("company registry records", frozenset({"companies"}))
CATEGORY_NEEDS = {  # what a category rule of this kind reads (equity.opportunities.KINDS)
    "doc_type": DOCUMENTS, "open_mortgage_age": DOCUMENTS, "judgment": CASES,
    "docket_text": CASES, "bankruptcy": CASES, "land_use": OWNERS, "owner_type": OWNERS,
    "owner_name": OWNERS, "assessment_ratio": OWNERS, "tax_delinquency_listed": OWNERS,
}  # fmt: skip
MATCHER_KINDS = ("gate_block", "death_flag", "transfer_flag")  # rows a match run wrote
NEEDS = {
    # leads start from recorded debts; a court judgment alone is found by `judgments`
    "leads": (OWNERS, DOCUMENTS), "creditor_portfolios": (OWNERS, DOCUMENTS),
    "judgments": (OWNERS, DEBTS),
    "entity_ring": (COMPANIES,), "transfer_badges": (DOCUMENTS,), "household": (OWNERS,),
    "parcel": (OWNERS,), "lien_stack": (OWNERS, DOCUMENTS),
}  # fmt: skip
# more kinds a tool reads and shows where they are loaded, and answers without
READS = {
    "parcel": frozenset({"documents", "tax lists", "sales"}),
    "lien_stack": frozenset({"tax lists"}),
    "entity_ring": frozenset({"owners", "documents"}),
}  # fmt: skip
TABLES = {"leads": "leads", "facts": "leads", "creditor_portfolios": "leads",
          "judgments": "judgments_ranked", "judgment": "judgments_ranked"}  # fmt: skip
ABOUT_ONE = ("show", "network", "connections", "transfer_badges", "entity_ring", "timeline",
             "household", "judgment", "grade")  # fmt: skip
# tools that start at one record and read on through the rest of its state
WIDE = ("network", "connections", "transfer_badges", "entity_ring", "timeline", "household")
# tools whose state is the court's or the record's own, so a national source can answer too
FEDERAL = ("judgments", "category")
# arguments that say where to look or how to answer, not what to leave out
NOT_FILTERS = {"state", "limit", "name", "address", "zip", "parcel", "category", "with_totals",
               "include_satisfied", "nearest"}  # fmt: skip


def scope(con: duckdb.DuckDBPyConnection, tool: str, a: Mapping[str, Any]) -> Scope:
    state = str(a["state"]).upper() if a.get("state") else None
    needs = NEEDS.get(tool, ())
    if tool == "judgments" and a.get("court_only"):
        needs = (OWNERS, CASES)
    if tool == "search" and a.get("kind") == "business":
        needs = (COMPANIES,)
    if tool in ("parcel", "lien_stack"):
        return _parcel_scope(con, str(a["parcel"]), needs)
    if tool in ABOUT_ONE:
        return _record_scope(con, tool, a, needs)
    s = Scope(state, needs=needs, table=TABLES.get(tool))
    if tool == "address" and a.get("zip"):
        n = con.execute("SELECT count(*) FROM (SELECT 1 FROM addresses WHERE zip5 = ? LIMIT 1)",
                        [str(a["zip"])]).fetchall()[0][0]  # fmt: skip
        if not n:
            s.blocked = f"no record in this index has an address in ZIP {a['zip']}"
            s.reason = "zip_not_loaded"
    if tool == "category" and a.get("category"):
        s.blocked, s.lacks = _category_gaps(con, str(a["category"]), state)
    return s


def _parcel_scope(con: duckdb.DuckDBPyConnection, parcel: str,
                  needs: tuple[tuple[str, frozenset[str]], ...]) -> Scope:  # fmt: skip
    """A parcel_uid starts with its county's FIPS; a county's own printed id names no county."""
    fips = parcel[:5] if parcel[5:6] == "-" and parcel[:5] in _county_names() else None
    if fips is None:
        return Scope(needs=needs)
    state = next(c.state for c in counties() if c.fips5 == fips)
    s = Scope(state, fips, needs=needs)
    any_here = con.execute(
        "SELECT count(*) FROM (SELECT 1 FROM parcels WHERE parcel_uid >= ? AND parcel_uid < ? "
        "LIMIT 1)", [f"{fips}-", f"{fips}."]).fetchall()[0][0]  # fmt: skip
    place = f"{_county_names()[fips]}, {state}"
    if not any_here:  # a statewide list can leave a county out
        s.blocked, s.reason = f"no parcel of {place} is in this index", "county_not_loaded"
    elif _has(con, "recorder_counties") and not con.execute(
        "SELECT 1 FROM recorder_counties WHERE fips = ?", [fips]).fetchall():  # fmt: skip
        s.lacks = (f"mortgages and releases recorded in {place}",)
    return s


def _record_scope(con: duckdb.DuckDBPyConnection, tool: str, a: Mapping[str, Any],
                  needs: tuple[tuple[str, frozenset[str]], ...]) -> Scope:  # fmt: skip
    refs = [str(a[k]) for k in ("ref", "debtor_ref", "owner_ref") if a.get(k)]
    refs = [re.sub(r"^(party|doc|case|business):", "", r) for r in refs]
    if len(refs) == 1 and (refs[0].startswith("parcel:") or ":" not in refs[0]):
        return _parcel_scope(con, refs[0].removeprefix("parcel:"), (OWNERS,))
    ids = tuple(dict.fromkeys(r.partition(":")[0] for r in refs))
    have = {str(r[0]): str(r[1]) for r in con.execute(
        f"SELECT source_id, state FROM sources WHERE source_id IN {_in(ids)}").fetchall()}  # noqa: S608  # fmt: skip
    s = Scope(sources=ids, table=TABLES.get(tool))
    out = [_why_not(i) for i in ids if i in restricted_sources() or i not in have]
    if out:
        s.blocked = "; ".join(out)
        s.reason = ("kept_out_of_searches" if set(ids) & restricted_sources()
                    else "source_not_loaded" if set(ids) & set(registered())
                    else "source_not_registered")  # fmt: skip
    if out or tool not in WIDE or not _exists(con, refs[0]):
        return s
    state = have[ids[0]]
    s = Scope(None if state == "US" else state, needs=needs)
    if tool == "household" and not con.execute("""
        SELECT 1 FROM names n JOIN addresses a USING (address_id)
        WHERE n.source_id = ? AND n.party_id = ? AND a.zip5 IS NOT NULL""",
                                               list(refs[0].split(":", 1))).fetchall():  # fmt: skip
        s.blocked = "the record has no address with a ZIP to look around"
        s.reason = "record_has_no_zip"
    return s


def _exists(con: duckdb.DuckDBPyConnection, ref: str) -> bool:
    """Whether the ref is a party, a company, a document or a case of the index."""
    sid, _, rid = ref.partition(":")
    args = [sid, rid.removeprefix("business:")]
    ids = {"names": "party_id", "businesses": "sos_id", "instruments": "instrument_uid",
           "cases": "case_uid"}  # fmt: skip
    return any(
        con.execute(f"SELECT 1 FROM {t} WHERE source_id = ? AND {c} = ? LIMIT 1", args).fetchall()  # noqa: S608
        for t, c in ids.items()
    )


def _why_not(source_id: str) -> str:
    if source_id in restricted_sources():
        return f"{source_id} is a kind of debt kept out of searches (config/debt_kinds.yaml)"
    if source_id in registered():
        return f"{source_id} is registered but not in this index"
    return f"no source is registered as {source_id}"


def _category_gaps(con: duckdb.DuckDBPyConnection, category: str, state: str | None
                   ) -> tuple[str | None, tuple[str, ...]]:  # fmt: skip
    """Rules of a category that had nothing to read: (why the whole category could not be
    looked up or None, the rules that could not)."""
    from equity import opportunities as opp

    cfg = opp.load()
    ctx = opp._prepare(con, cfg, None)
    rules = cfg.category(category).selectors
    loaded = {c.kind for c in covered(con) if state is None or c.state in (state, "US")}
    ran = {str(r[0]) for r in con.execute("SELECT state FROM matcher_runs").fetchall()}
    here = f" for {state}" if state else ""
    gaps = []
    for sel in rules:
        why = opp._skip_reason(sel, cfg)
        if why is None and sel.kind == "source_records":
            ids = [i for i in opp.selector_ids(sel, ctx)
                   if state is None or opp.state_of(i) in (state, "US")]  # fmt: skip
            why = None if ids else f"no source it reads is loaded{here}"
        elif why is None and opp.build_sql(sel, ctx) is None:
            why = opp._absent(sel)
        elif why is None and sel.kind in MATCHER_KINDS:
            why = None if (state in ran if state else ran) else f"no match run is loaded{here}"
        elif why is None and (need := CATEGORY_NEEDS.get(sel.kind)) and not need[1] & loaded:
            why = f"no source of {need[0]} is loaded{here}"
        if why:
            gaps.append(f"rule {sel.rule}: {why}")
    if len(gaps) == len(rules):
        return "; ".join(gaps), ()
    return None, tuple(gaps)


def hits(tool: str, answer: Any) -> int:
    """How many records an answer holds."""
    if answer is None or (isinstance(answer, dict) and "error" in answer):
        return 0
    if isinstance(answer, list):
        return len(answer)
    if tool == "grade":
        return 0 if answer["rule"] in ("not_found", "restricted_record") else 1
    if tool == "address":
        return len(answer["parcels"]) + len(answer["parties"])
    keys = (("lien_stack", "encumbrances"), ("transfer_badges", "deeds"),
            ("entity_ring", "businesses"), ("household", "leads"), ("timeline", "events"),
            ("connections", "people"), ("category", "rows"), ("judgments", "rows"))  # fmt: skip
    if key := dict(keys).get(tool):
        return len(answer[key])
    if tool == "network":  # the record itself is always a node
        return len(answer["edges"])
    return 1


@dataclass
class Report:
    """What one tool call covered (module doc)."""

    answer: str  # found | nothing_found | not_covered
    found: int
    sources: int  # loaded sources that could have answered
    # kind of record -> its sources, first date, last date, and the date the source that
    # stops soonest stops
    kinds: dict[str, tuple[int, date | None, date | None, date | None]] = field(
        default_factory=dict)  # fmt: skip
    through: date | None = None  # the kind of record that stops soonest stops here
    read_on: date | None = None  # the oldest read among them: nothing here is newer than its own
    read_as: str = "read"  # "indexed" when the build stored no read date
    where: str = ""
    lacks: list[str] = field(default_factory=list)
    not_in_index: int = 0  # sources registered there and not in this index
    examples: list[str] = field(default_factory=list)
    filters: list[str] = field(default_factory=list)
    why: str | None = None
    reason: str = ""  # why in one fixed word


def report(con: duckdb.DuckDBPyConnection, tool: str, a: Mapping[str, Any],
           answer: Any) -> Report | None:  # fmt: skip
    """What `tool` called with `a` covered, given its answer (None when it raised a lookup
    error); None for a call that searches nothing (the list of categories)."""
    if tool == "coverage" or (tool == "category" and not a.get("category")):
        return None
    s, n = scope(con, tool, a), hits(tool, answer)
    hidden = restricted_sources()
    wanted = (frozenset().union(READS.get(tool, ()), *(k for _w, k in s.needs))
              if s.needs else None)  # fmt: skip
    if tool in ("search", "address"):  # neither reads a tax list or a sale list
        wanted = wanted or frozenset(KINDS) - {"tax lists", "sales"} | {"names"}
    mine = [c for c in covered(con)
            if c.source_id not in hidden
            and (c.source_id in s.sources if s.sources else
                 (s.state is None or c.state == s.state or (c.state == "US" and tool in FEDERAL))
                 and (s.fips is None or c.fips in (s.fips, "")))
            and (wanted is None or c.kind in wanted)]  # fmt: skip
    have = {c.kind for c in mine}
    missing = [what for what, kinds in s.needs if not kinds & have]
    where = _where(s)
    gone = _not_loaded(con, s.state, s.fips) if not s.sources else []
    r = Report("found" if n else "nothing_found", n, len({c.source_id for c in mine}),
               {k: _span([c for c in mine if c.kind == k]) for k in sorted(have)}, where=where,
               lacks=[*(f"{m} {where}".strip() for m in missing), *s.lacks],
               not_in_index=len(gone), examples=[g.source_id for g in gone[:5]],
               filters=sorted(k for k in a if tool not in ABOUT_ONE and k not in NOT_FILTERS
                              and a[k] not in (None, False, []))
               if tool in ("leads", "judgments", "category", "creditor_portfolios", "search")
               else [],
               )  # fmt: skip
    # the newest company was formed whenever it was: that is not how far a registry was read
    r.through = min((last for k, (_n, _f, last, _s) in r.kinds.items()
                     if last and k != "companies"), default=None)  # fmt: skip
    if mine:
        r.read_as = "read" if all(c.read_on for c in mine) else "indexed"
        r.read_on = min((c.read_on if r.read_as == "read" and c.read_on else c.indexed_on)
                        for c in mine)  # fmt: skip
    if n:
        return r
    if s.table and not _has(con, s.table):
        r.why = f"this index has no {s.table} table (equity.search_index compact builds it)"
        r.reason = "table_not_built"
    elif s.blocked:
        r.why, r.reason = s.blocked, s.reason
    elif not mine or missing:
        what = " or ".join(missing) or "records"
        r.why = f"no source of {what} {where} is in this index".replace("  ", " ")
        r.reason = "nothing_loaded_there"
        if not gone:
            r.why += ", and none is registered"
            r.reason = "nothing_registered_there"
    if r.why:
        r.answer = "not_covered"
    elif not s.sources and (n_hidden := _hidden(s.state)):
        r.lacks.append(f"{n_hidden} source{'' if n_hidden == 1 else 's'} {where} of kinds of "
                       "debt kept out of searches (config/debt_kinds.yaml)")  # fmt: skip
    return r


def _span(rows: list[Cover]) -> tuple[int, date | None, date | None, date | None]:
    first = min((c.first_on for c in rows if c.first_on), default=None)
    ends = [c.last_on for c in rows if c.last_on]
    return len(rows), first, max(ends, default=None), min(ends, default=None)


def _hidden(state: str | None) -> int:
    from equity.gaps import _state_of

    return sum(state is None or _state_of(i) == state for i in restricted_sources())


def _where(s: Scope) -> str:
    if s.sources:
        return "in " + " and ".join(s.sources)
    if s.fips:
        return f"for {_county_names()[s.fips]}, {s.state}"
    return f"for {s.state}" if s.state else ANYWHERE


def text(r: Report) -> str:
    """The report in a few plain lines, the first of them the answer."""
    n = f"{r.sources} source{'' if r.sources == 1 else 's'} {r.where}"
    if r.answer == "found":
        out = [f"Coverage: found {r.found} in {n}."]
    elif r.answer == "nothing_found":
        through = f" through {r.through}" if r.through else ""
        out = [f"Coverage: nothing found in {n}{through}. {NOTE}"]
    else:
        out = [f"Coverage: not covered: {r.why}. {NOTE}"]
    if r.kinds and r.answer != "not_covered":
        spans = []
        for kind, (count, first, last, soonest) in r.kinds.items():
            days = f", {first} to {last}" if first else ", no dates"
            stops = f", one stops {soonest}" if soonest != last else ""
            spans.append(f"{kind} ({count}{days}{stops})")
        age = f"; oldest {r.read_as} {r.read_on}" if r.read_on else ""
        out.append(f"Looked in: {'; '.join(spans)}{age}.")
    if r.answer == "nothing_found" and r.filters:
        out.append(f"Filters used: {', '.join(r.filters)}. Without them there may be more.")
    if r.lacks and r.answer != "not_covered":
        out.append(f"Not in this index: {'; '.join(r.lacks)}.")
    if r.not_in_index and r.answer != "found" and r.where != ANYWHERE:
        more = "" if r.not_in_index <= len(r.examples) else ", ..."
        out.append(f"Registered {r.where} and not in this index: {r.not_in_index:,} "
                   f"({', '.join(r.examples)}{more}).")  # fmt: skip
    return "\n".join(out)


def print_list(out: Mapping[str, Any]) -> None:
    print(f"{len(out['sources'])} rows, {out['county'] or out['state'] or 'every state'}")
    for c in out["sources"]:
        span = f"{c['first_on']} to {c['last_on']}" if c["first_on"] else "no dates"
        when = f"read {c['read_on']}" if c["read_on"] else f"indexed {c['indexed_on']}"
        print(f"{c['source_id']:45} {c['county'] or c['state']:24} {c['kind']:10} "
              f"{c['records']:>12,}  {span}  {when}")  # fmt: skip
    print(f"registered and not in this index: {len(out['registered_not_in_index'])}")
    print(NOTE)


def main(argv: Iterable[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.search_coverage")
    ap.add_argument("--state")
    ap.add_argument("--county", help="a county's name or 5-digit FIPS")
    ap.add_argument("--kind", choices=[*KINDS, "names"])
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(list(argv) if argv is not None else None)
    con = connect(a.db, read_only=True)
    try:
        out = coverage_list(con, a.state, a.county, a.kind)
    except LookupError as exc:
        print(exc)
        return 1
    finally:
        con.close()
    if a.json:
        print(json.dumps(out, indent=1, default=str))
    else:
        print_list(out)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
