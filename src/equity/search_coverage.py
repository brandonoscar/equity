"""What a search covered and how old it is, so an empty answer is never read as "it does not
exist".

    uv run python -m equity.search_coverage --state OH            # the coverage list
    uv run python -m equity.search_coverage --state OH --county Trumbull --json

The coverage list has one row per indexed source and kind of record: the source, its county,
the kind (owners, documents, cases, companies, parcels when a parcel list prints no owner names,
or names when a source holds only names), how many records, their first and last date, and when
the source was last read. It is worked out from the index, or read from its
`source_coverage` table when a build stored one (`store`).

`report` gives one of three answers about any tool call of equity.mcp_server:

    found          records came back
    nothing_found  no match in N loaded sources, whose records run through a date
    not_covered    the index holds nothing that could have answered, and why: no source is
                   registered there, one is registered but not in this index, its kind is kept
                   out of searches, or the table the tool reads was never built

"No match" means not collected here, not "does not exist" (the wording of docs/mentions.md).
What is registered comes from the adapter registry, as equity.county_coverage places it. Loading
that takes about 10 seconds, so the list is kept in data/derived/ (git-ignored) and built again
when a file it is read from has changed.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import asdict, astuple, dataclass, field
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

import duckdb

from equity import county_coverage
from equity.config import CONFIG_DIR
from equity.geo import counties
from equity.matching.resolve import debt_kinds
from equity.search import _has, _in, _rows
from equity.search_index import DEFAULT_DB, connect, restricted_sources

REGISTERED = Path(__file__).resolve().parents[2] / "data" / "derived" / "registered_sources.json"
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
ALL_KINDS = (*KINDS, "parcels", "names")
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


def _registry_key() -> str:
    """A digest that changes when a file the registered list is read from does (its name, size
    or time): the code and the configs."""
    root = Path(__file__).resolve().parent
    h = hashlib.sha256()
    for top in (root, CONFIG_DIR):
        for f in sorted(
            f for f in top.rglob("*") if f.suffix in (".py", ".yaml", ".toml", ".json")
        ):
            st = f.stat()
            h.update(f"{f.relative_to(top)} {st.st_size} {st.st_mtime_ns}\n".encode())
    return h.hexdigest()


def _from_registry() -> dict[str, Registered]:
    """Every registered source, from the adapter registry itself (about 10 seconds)."""
    rows = county_coverage.registry_rows()
    infos = county_coverage.build(rows, debt_kinds(),
                                  county_coverage.recorder_ids(str(r["source_id"]) for r in rows),
                                  [], {})  # fmt: skip
    return {i.source_id: Registered(i.source_id, i.state, i.fips if len(i.fips) == 5 else "",
                                    i.group) for i in infos}  # fmt: skip


@cache
def registered(path: Path | None = None) -> dict[str, Registered]:
    """Every registered source with its place and group: the copy at `path` when it is of
    today's code and configs, else read from the registry and kept there."""
    path = path or REGISTERED
    key = _registry_key()
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
        if kept["key"] == key:
            return {r[0]: Registered(*r) for r in kept["sources"]}
    except (OSError, ValueError, KeyError, TypeError):  # none yet, or not a whole one
        pass
    out = _from_registry()
    with contextlib.suppress(OSError):  # a disk that is full or read-only: read it again next time
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(f"{path.name}.{os.getpid()}")
        part.write_text(json.dumps({"key": key, "sources": [astuple(r) for r in out.values()]}),
                        encoding="utf-8")  # fmt: skip
        part.replace(path)
    return out


def _letters(county: str) -> str:
    """A county's name as source ids write it: "St. Landry Parish" is stlandry."""
    name = re.sub(r" (county|parish|borough|census area|municipality|planning region|city)$", "",
                  county.lower())  # fmt: skip
    return re.sub(r"[^a-z]", "", name)


@cache
def _home_county(source_id: str) -> str:
    """The FIPS of the one county a source is about, or "": from the registered list, else from
    its id (nc.buncombe.unpaid_taxes) when one county of the state has that name."""
    if source_id in registered():
        return registered()[source_id].fips
    state, _, rest = source_id.partition(".")
    named = _letters(rest.partition(".")[0])
    hits = [c.fips5 for c in counties() if c.state == state.upper() and _letters(c.name) == named]
    return hits[0] if len(hits) == 1 else ""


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
    names = _county_names()
    out: list[Cover] = []

    def add(sid: str, kind: str, n: int, first: date | None, last: date | None) -> None:
        state, on, _ = src[sid]
        fips = _home_county(sid)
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
    owners = {c.source_id for c in out if c.kind == "owners"}
    for sid, (_state, _on, rows) in src.items():
        if sid not in owners and rows.get("parcels"):
            add(sid, "parcels", int(rows["parcels"]), None, None)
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
    fixed: bool = False  # what is wrong is the call, whatever is loaded


ANYWHERE = "in any state"
NATIONAL = "in national lists"
OWNERS = ("property owners", frozenset({"owners"}))
PARCELS = ("parcel records", frozenset({"owners", "parcels"}))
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
    "parcel": (PARCELS,), "lien_stack": (PARCELS, DOCUMENTS),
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
# of those, the ones that read only sources of the record's own state (equity.forensic)
OWN_STATE = ("transfer_badges", "entity_ring", "timeline")
# what each tool that starts at one record takes; the others take a party
TAKES = {"show": ("party", "company"), "judgment": ("document", "case"),
         "connections": ("party", "company", "document", "case")}  # fmt: skip
STATE_NEEDED = ("leads", "creditor_portfolios")
# tools whose state is the court's or the record's own, so a national source can answer too
FEDERAL = ("judgments", "category")
# arguments that say where to look or how to answer, not what to leave out
NOT_FILTERS = {"state", "limit", "name", "address", "zip", "parcel", "category", "with_totals",
               "include_satisfied", "nearest"}  # fmt: skip


def scope(con: duckdb.DuckDBPyConnection, tool: str, a: Mapping[str, Any],
          answer: Any = None) -> Scope:  # fmt: skip
    if wrong := _wrong_call(con, tool, a):
        return Scope(blocked=wrong, fixed=True, reason="wrong_argument")
    state = str(a["state"]).upper() if a.get("state") else None
    needs = NEEDS.get(tool, ())
    if tool == "judgments" and a.get("court_only"):
        needs = (OWNERS, CASES)
    if tool == "search" and a.get("kind") == "business":
        needs = (COMPANIES,)
    if tool in ("parcel", "lien_stack"):
        return _parcel_scope(con, str(a["parcel"]), needs, answer if tool == "parcel" else None,
                             tool)  # fmt: skip
    if tool in ABOUT_ONE:
        return _record_scope(con, tool, a, needs)
    s = Scope(state, needs=needs, table=TABLES.get(tool))
    if tool == "address" and a.get("zip") and not _zip_known(con, str(a["zip"]).strip()[:5]):
        s.blocked = f"no record in this index has an address in ZIP {str(a['zip']).strip()[:5]}"
        s.reason = "zip_not_loaded"
    if tool == "category" and a.get("category"):
        s.blocked, s.lacks = _category_gaps(con, str(a["category"]), state)
    return s


def _wrong_call(con: duckdb.DuckDBPyConnection, tool: str, a: Mapping[str, Any]) -> str | None:
    """Why the call itself could match nothing, whatever is loaded, in words; else None."""
    state = a.get("state")
    if state is not None and (state or tool in STATE_NEEDED) and not re.fullmatch(
        r"[A-Za-z]{2}", str(state)):  # fmt: skip
        return f"state is a two-letter code such as OH, not {str(state)!r}"
    for arg, macro in (("name", "name_key"), ("address", "street_norm")):
        if a.get(arg) and tool in ("search", "category", "address") and not con.execute(
            f"SELECT {macro}(?)", [str(a[arg])]).fetchall()[0][0]:  # fmt: skip
            return f"the {arg} given leaves nothing to look for"
    if tool == "address" and a.get("zip") and not re.fullmatch(
        r"\d{5}(-?\d{4})?", str(a["zip"]).strip()):  # fmt: skip
        return f"a ZIP is five digits, not {str(a['zip'])!r}"
    return None


def _zip_known(con: duckdb.DuckDBPyConnection, zip5: str) -> bool:
    """Whether any address is in the ZIP: in its own field, or in an address that was kept as
    one unsplit line, which equity.search.address_search reads too."""
    return any(
        con.execute(f"SELECT 1 FROM addresses WHERE {cond} LIMIT 1", [zip5]).fetchall()  # noqa: S608
        for cond in ("zip5 = ?", "zip5 IS NULL AND city IS NULL AND contains(street_key, ?)")
    )


def _county_of(parcel_uid: str) -> str | None:
    """The county FIPS a parcel_uid starts with. Never for a county's own printed number, which
    can look the same: a Connecticut list prints 02060-9, and 02060 is a county of Alaska."""
    return parcel_uid[:5] if parcel_uid[5:6] == "-" and parcel_uid[:5] in _county_names() else None


def _parcel_scope(con: duckdb.DuckDBPyConnection, parcel: str,
                  needs: tuple[tuple[str, frozenset[str]], ...], answer: Any = None,
                  tool: str = "") -> Scope:  # fmt: skip
    """The county of a parcel: that of the parcels the text names, by parcel_uid or by a county's
    printed number. Text that names no parcel is read as a parcel_uid. `parcel` and `lien_stack`
    list what is recorded against it, so they say when no recorder of the county is loaded."""
    uids = {str(r["parcel_uid"]) for r in answer or ()}
    for col in ("parcel_uid", "parid_raw"):
        uids = uids or {str(r[0]) for r in con.execute(
            f"SELECT DISTINCT parcel_uid FROM parcels WHERE {col} = ?", [parcel]).fetchall()}  # noqa: S608  # fmt: skip
    if tool == "lien_stack" and uids and parcel not in uids:
        return Scope(blocked=f"{parcel} is a county's printed number: give the parcel_uid "
                             f"({', '.join(sorted(uids)[:3])})",
                     fixed=True, reason="wrong_argument")  # fmt: skip
    homes = {_county_of(u) for u in uids or {parcel}}
    fips = homes.pop() if len(homes) == 1 else None
    if fips is None:
        return Scope(needs=needs)
    state = next(c.state for c in counties() if c.fips5 == fips)
    s = Scope(state, fips, needs=needs)
    any_here = con.execute(
        "SELECT count(*) FROM (SELECT 1 FROM parcels WHERE parcel_uid >= ? AND parcel_uid < ? "
        "LIMIT 1)", [f"{fips}-", f"{fips}."]).fetchall()[0][0]  # fmt: skip
    place = f"{_county_names()[fips]}, {state}"
    if not any_here:  # a statewide list can leave a county out
        s.blocked = (f"no parcel of {place} is in this index, and no list prints {parcel} as a "
                     "parcel's number")  # fmt: skip
        s.reason = "county_not_loaded"
    elif tool in ("parcel", "lien_stack") and _has(con, "recorder_counties") and not con.execute(
        "SELECT 1 FROM recorder_counties WHERE fips = ?", [fips]).fetchall():  # fmt: skip
        s.lacks = (f"mortgages and releases recorded in {place}",)
    return s


def _record_scope(con: duckdb.DuckDBPyConnection, tool: str, a: Mapping[str, Any],
                  needs: tuple[tuple[str, frozenset[str]], ...]) -> Scope:  # fmt: skip
    refs = [str(a[k]) for k in ("ref", "debtor_ref", "owner_ref") if a.get(k)]
    refs = [re.sub(r"^(party|doc|case|business):", "", r) for r in refs]
    if tool == "connections" and refs and (refs[0].startswith("parcel:") or ":" not in refs[0]):
        return _parcel_scope(con, refs[0].removeprefix("parcel:"), (PARCELS,))
    if not refs or (bad := next((r for r in refs if not re.fullmatch(r"[^:]+:.+", r)), None)):
        said = f"{bad!r} is not a ref" if refs else "no ref was given"
        return Scope(blocked=f"{said}: a ref is source_id:id, as `search` prints it", fixed=True,
                     reason="not_a_ref")  # fmt: skip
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
    takes = TAKES.get(tool, ("party",))
    held = {} if out else {r: _held_as(con, r, takes) for r in refs}
    if other := [r for r, kind in held.items() if kind and kind not in takes]:
        s.blocked = f"{other[0]} is a {held[other[0]]}, and {tool} takes a {' or a '.join(takes)}"
        s.fixed, s.reason = True, "not_this_kind_of_record"
        return s
    if out or tool not in WIDE or not held[refs[0]]:
        return s
    state = have[ids[0]]
    s = Scope(None if state == "US" and tool not in OWN_STATE else state, needs=needs)
    if tool == "household" and not con.execute("""
        SELECT 1 FROM names n JOIN addresses a USING (address_id)
        WHERE n.source_id = ? AND n.party_id = ? AND a.zip5 IS NOT NULL""",
                                               list(refs[0].split(":", 1))).fetchall():  # fmt: skip
        s.blocked = "the record has no address with a ZIP to look around"
        s.reason = "record_has_no_zip"
    return s


RECORDS = {  # what a ref can name -> its table and id column
    "party": ("names", "party_id"), "company": ("businesses", "sos_id"),
    "document": ("instruments", "instrument_uid"), "case": ("cases", "case_uid"),
}  # fmt: skip


def _held_as(con: duckdb.DuckDBPyConnection, ref: str, takes: tuple[str, ...]) -> str | None:
    """What the index holds under this ref, the kinds in `takes` looked for first."""
    sid, _, rid = ref.partition(":")
    args = [sid, rid.removeprefix("business:")]
    for kind in sorted(RECORDS, key=lambda k: k not in takes):
        table, col = RECORDS[kind]
        sql = f"SELECT 1 FROM {table} WHERE source_id = ? AND {col} = ? LIMIT 1"  # noqa: S608
        if con.execute(sql, args).fetchall():
            return kind
    return None


def _none_for(con: duckdb.DuckDBPyConnection, s: Scope, tool: str, a: Mapping[str, Any]) -> bool:
    """Whether the stored table a tool reads has no row at all for the state: a build works some
    states out and not others, so an empty answer there is no search."""
    if s.table is None or s.state is None or tool in ABOUT_ONE:
        return False
    tables = [s.table, "court_judgments"] if tool == "judgments" else [s.table]
    if tool == "judgments" and a.get("court_only"):
        tables = ["court_judgments"]
    return not any(
        con.execute(f"SELECT 1 FROM {t} WHERE state = ? LIMIT 1", [s.state]).fetchall()  # noqa: S608
        for t in tables if _has(con, t)
    )  # fmt: skip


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
    more: bool  # the tool's own limit left records out, or may have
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
           answer: Any, more: bool = False) -> Report | None:  # fmt: skip
    """What `tool` called with `a` covered, given its answer (None when it raised a lookup
    error); None for a call that searches nothing (the list of categories). `more` says that
    the answer holds as many records as its limit allows, so its length is not the count."""
    if tool == "coverage" or (tool == "category" and not a.get("category")):
        return None
    s, n = scope(con, tool, a, answer), hits(tool, answer)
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
    r = Report("found" if n else "nothing_found", n, more, len({c.source_id for c in mine}),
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
    if s.fixed:
        r.why, r.reason = s.blocked, s.reason
    elif s.table and not _has(con, s.table):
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
    elif _none_for(con, s, tool, a):
        r.why = (f"no {tool.replace('_', ' ')} are stored {where}: they were not worked out for "
                 "it, or none came out")  # fmt: skip
        r.reason = "not_worked_out"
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
    if s.state == "US":
        return NATIONAL
    return f"for {s.state}" if s.state else ANYWHERE


def text(r: Report) -> str:
    """The report in a few plain lines, the first of them the answer."""
    n = f"{r.sources} source{'' if r.sources == 1 else 's'} {r.where}"
    if r.answer == "found":
        least = "at least " if r.more else ""
        out = [f"Coverage: found {least}{r.found} in {n}."]
    elif r.answer == "nothing_found":
        through = f" through {r.through}" if r.through else ""
        soonest = min((x[3] for x in r.kinds.values() if x[3]), default=None)
        if r.through and soonest and soonest < r.through:  # not every source runs that far
            through += f" (one only through {soonest})"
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
    ap.add_argument("--kind", choices=ALL_KINDS)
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
