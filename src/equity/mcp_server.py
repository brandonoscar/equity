"""The search tools as an MCP server (stdio), so a Claude session calls search, show, parcel,
grade, network, leads, facts and category as tools instead of running the CLI or writing SQL.

    uv run python -m equity.mcp_server        # .mcp.json starts it as "equity-tools"

It speaks the Model Context Protocol's JSON-RPC over stdin/stdout directly (initialize,
tools/list, tools/call, ping), so it needs no MCP library and no new dependency. Every call
opens the index read-only and closes it after, so it holds no lock between calls. It runs
only the deterministic search functions: no model, no writes.

An answer about a party, parcel, judgment or lead carries a second text: the "related names"
block (equity.connections), the names its records tie to it, strongest first. The first text
is one page of the tool's own JSON (equity.answer_pages): whole records, never cut inside one.

Every search answer ends with a "Coverage" text (equity.search_coverage): found, nothing found
in N sources through a date, or not covered and why. Its last line says which records of how
many are shown and how to get the next page. The `coverage` tool lists the sources.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any, TextIO

import duckdb

from equity import answer_pages as pages
from equity import connections as cx
from equity import facts as facts_mod
from equity import forensic as fx
from equity import search as s
from equity import search_coverage as sc
from equity.search_counts import COUNTS
from equity.search_counts import add as count
from equity.search_index import DEFAULT_DB, connect, not_restricted_refs

PROTOCOL = "2025-06-18"
# tool -> records it gives when no limit is asked for, and the most it gives
LIMITS = {"search": (25, 500), "leads": (50, 500), "judgments": (25, 200), "address": (25, 500),
          "category": (25, 500), "creditor_portfolios": (100, 100)}  # fmt: skip
# lists a search function itself stops at a fixed length (equity.search, equity.forensic)
STOPS = {"show": {"same_name": 50, "held_as_creditor": 200, "listings_same_name": 50}}
HOUSEHOLD = 100  # of each kind of lead

_STR = {"type": "string"}
_INT = {"type": "integer"}
TOOLS: list[dict[str, Any]] = [
    {"name": "search", "description": "Name search over parties and businesses: every hit "
     "scored by a named rule, with its links (parcels, debts, cases). Returns refs for show.",
     "inputSchema": {"type": "object", "required": ["name"], "properties": {
         "name": _STR, "state": _STR, "kind": {"enum": ["person", "org", "unknown", "business"]},
         "limit": _INT}}},
    {"name": "show", "description": "Everything on one record (source_id:party_id, or "
     "<source_id>:business:<id>): address, parcels with equity, documents, cases, business "
     "roles, matcher verdicts, same-name records elsewhere.",
     "inputSchema": {"type": "object", "required": ["ref"], "properties": {"ref": _STR}}},
    {"name": "parcel", "description": "A parcel by parcel_uid or county id: each source's "
     "record, value history, owners, recorded documents, net equity, tax delinquency, "
     "house-price estimate, context (rental registry, short-term rental and permit "
     "listings; the nearest parcels and their owners, `nearest` of them); with as_of "
     "(YYYY-MM-DD) who owned it then.",
     "inputSchema": {"type": "object", "required": ["parcel"], "properties": {
         "parcel": _STR, "as_of": _STR, "nearest": _INT}}},
    {"name": "grade", "description": "Identity grade (A/B/C/reject) of a debtor record and an "
     "owner record by the matcher's rules, with the evidence.",
     "inputSchema": {"type": "object", "required": ["debtor_ref", "owner_ref"],
                     "properties": {"debtor_ref": _STR, "owner_ref": _STR}}},
    {"name": "network", "description": "Walk a record's links outward (parcels, documents, "
     "cases, businesses, same address, same name), nearest first. same_address and same_name "
     "are leads. Agents, lenders, shared addresses and anything tied to over 50 records are "
     "shown and not walked through (hubs); showing and cut say when nodes were left out.",
     "inputSchema": {"type": "object", "required": ["ref"], "properties": {
         "ref": _STR, "hops": _INT}}},
    {"name": "connections", "description": "Everyone the records tie to a debt, party, "
     "document, case, parcel or business (ref) within `steps` (default 2): co-debtors, "
     "co-borrowers, co-owners, companies and their officers, who got land near the debt. Each "
     "has its path, documents and one of five fixed strengths: 1 owes (printed on the same "
     "debt), 2 same record (not shown to owe), 3 same identity, 4 review, 5 lead only (a "
     "shared name or address). Never a finding that anyone is liable. links: every link row.",
     "inputSchema": {"type": "object", "required": ["ref"], "properties": {
         "ref": _STR, "steps": _INT, "links": {"type": "boolean"}}}},
    {"name": "coverage", "description": "What this index holds for a state or county: each "
     "source, its county, kind of record (owners, documents, cases, companies, parcels, names), "
     "first and last date and when it was read, and the registered sources not in the index. Every "
     "other answer ends with a Coverage line: found, nothing found, or not covered and why.",
     "inputSchema": {"type": "object", "required": ["state"], "properties": {
         "state": _STR, "county": _STR, "kind": {"enum": [*sc.ALL_KINDS]}}}},
    {"name": "leads", "description": "The ranked leads table for a state: grade, net equity, "
     "homestead, bankruptcy, transfers, debt age. Filters are optional.",
     "inputSchema": {"type": "object", "required": ["state"], "properties": {
         "state": _STR, "grades": {"type": "array", "items": _STR}, "min_debt": {"type": "number"},
         "min_value": {"type": "number"}, "max_parcels": _INT, "exclude_homestead": {
             "type": "boolean"}, "limit": _INT}}},
    {"name": "judgments", "description": "Open judgments backed by the debtor's property, best "
     "recoverable first: creditor and its type, age and years left to enforce, identity grade "
     "and evidence, senior debt itemized, value basis and year, equity behind the lien, "
     "homestead, transfers, bankruptcy, gate, the statute dates (enforce_until, lien_until). "
     "Court money judgments (court_only) come from court cases matched to owners by name. "
     "Grade A by default. Each row has its collect grade (A-F, DRAFT) and checklist: pass, "
     "fail or unknown per check (amount, standing, enforce window, lien recorded, holder, "
     "senior debt, title, homestead, transfers, bankruptcy, deceased, licensing) with the "
     "fact it read. Leads are flagged, never dropped: expired, bankrupt, assigned, homestead "
     "and other failed checks (grade F) are kept; only rows that are not a live money "
     "judgment (satisfied or vacated unless include_satisfied, dismissed, not a money "
     "judgment) are left out. hide_expired and collect_grades narrow it on request. Each row's "
     "amount_label is actual (amount_basis: where the source states it) or unknown; "
     "with_totals returns {totals, rows}, the totals counting each claim once.",
     "inputSchema": {"type": "object", "properties": {
         "state": _STR, "min_amount": {"type": "number"}, "min_value": {"type": "number"},
         "creditor_type": _STR,
         "grades": {"type": "array", "items": _STR}, "on_parcel_only": {"type": "boolean"},
         "court_only": {"type": "boolean"}, "include_satisfied": {"type": "boolean"},
         "hide_expired": {"type": "boolean"},
         "collect_grades": {"type": "array", "items": _STR}, "limit": _INT,
         "with_totals": {"type": "boolean"}}}},
    {"name": "judgment", "description": "One judgment's collectability sheet (judgment_ref from "
     "judgments): the confirmed statute applied to its date (last day to enforce, lien end, "
     "days left), draft state rules with cites, the proposed homestead exemption, each "
     "parcel's county, owners and whether their name matches the debtor, senior debt, "
     "equity, flags, and a list of what is unknown.",
     "inputSchema": {"type": "object", "required": ["ref"], "properties": {
         "ref": _STR, "as_of": _STR}}},
    {"name": "facts", "description": "The deterministic fact sheet for one lead (lead_id from "
     "leads), for scoring with the score-rubric skill.",
     "inputSchema": {"type": "object", "required": ["lead_id"], "properties": {"lead_id": _INT}}},
    {"name": "address", "description": "Parcels at a street address and parties whose address "
     "it is (USPS-standardized street).",
     "inputSchema": {"type": "object", "required": ["address"], "properties": {
         "address": _STR, "zip": _STR, "city": _STR, "limit": _INT}}},
    {"name": "lien_stack", "description": "Every encumbrance on a parcel by recording date, "
     "released or open; each open one's rank, amount ahead and equity behind it "
     "(delinquent property tax ahead at an unknown amount, owner share an equal split "
     "assumed; a land contract as kind land_contract, vendor as secured party, vendee "
     "as debtor side, subtracted only at a stated amount); with lien (an instrument_uid), "
     "its rank, what is senior and junior, and the equity behind it net of only senior "
     "debt. With as_of (YYYY-MM-DD), the stack on that date: documents and releases "
     "recorded on or before it.",
     "inputSchema": {"type": "object", "required": ["parcel"], "properties": {
         "parcel": _STR, "lien": _STR, "as_of": _STR}}},
    {"name": "transfer_badges", "description": "Deeds out by the debtor's name since 180 days "
     "before the first debt, each with the badges the records show (grantee run by the "
     "debtor, no consideration, quitclaim, debtor still listed...). Badges, not findings.",
     "inputSchema": {"type": "object", "required": ["ref"], "properties": {"ref": _STR}}},
    {"name": "entity_ring", "description": "Businesses the debtor's name holds a role in, "
     "their parcels, formation after the debt, deeds from the debtor into them.",
     "inputSchema": {"type": "object", "required": ["ref"], "properties": {"ref": _STR}}},
    {"name": "timeline", "description": "The debtor's dated events: documents, cases, "
     "judgments, bankruptcy, business formations, deeds and mortgages on owned parcels.",
     "inputSchema": {"type": "object", "required": ["ref"], "properties": {"ref": _STR}}},
    {"name": "household", "description": "Leads around the debtor's address: other owners "
     "mailed there, parcels there, the same name owning in other states with the same ZIP.",
     "inputSchema": {"type": "object", "required": ["ref"], "properties": {"ref": _STR}}},
    {"name": "category", "description": "Records in one opportunity category "
     "(config/opportunity_categories.yaml: money_judgments, dormant_mortgages, tax_deeds, "
     "surplus_funds, unclaimed_property, ...), each with the selector rule that put it there "
     "and its refs (source_id:party_id, parcel_uid, instrument_uid, case_uid); up to limit "
     "per rule. Rules whose owner parameter is unset are listed under skipped. Without "
     "category: the list of categories.",
     "inputSchema": {"type": "object", "properties": {
         "category": _STR, "state": _STR, "name": _STR, "limit": _INT}}},
    {"name": "creditor_portfolios", "description": "Creditors holding open judgments "
     "against graded (A/B) leads with equity in a state: portfolio-purchase prospects.",
     "inputSchema": {"type": "object", "required": ["state"], "properties": {
         "state": _STR, "min_leads": _INT}}},
]  # fmt: skip


for _t in TOOLS:  # every tool answers in pages
    _t["inputSchema"]["properties"] |= {"form": {"enum": [*pages.PAGE_CHARS]}, "page": _INT}
    _t["description"] += (" form=short: smaller pages, empty fields left out, lists inside a "
                          "record cut to 3 with their total. page: the next page.")  # fmt: skip


def _limit(name: str, a: dict[str, Any]) -> int:
    default, most = LIMITS[name]
    return min(int(a.get("limit") or default), most)


def leads(con: Any, a: dict[str, Any]) -> list[dict[str, Any]]:
    conds, params = ["state = ?"], [str(a["state"]).upper()]
    grades = [str(g).upper() for g in a.get("grades") or ()]
    # 'REJECT': the debtor and the owner are two people (search_index.LEADS_SQL)
    conds.append(f"upper(grade) IN {s._in(grades)}" if grades else "grade <> 'reject'")
    if "open_debts" in {str(r[0]) for r in con.execute("DESCRIBE leads").fetchall()}:
        conds.append("open_debts > 0")  # a paid debt is no lead; an old index lacks the column
        owed = "open_debt_amount >= ?"
    else:
        owed = "debt_amount >= ?"
    for key, sql in (("min_debt", owed), ("min_value", "parcel_value >= ?"),
                     ("max_parcels", "owned_parcels <= ?")):  # fmt: skip
        if a.get(key) is not None:
            conds.append(sql)
            params.append(a[key])
    if a.get("exclude_homestead"):
        conds.append("NOT homestead_any")
    limit = int(a.get("limit") or LIMITS["leads"][0])
    where = " AND ".join(conds) + not_restricted_refs("debtor_refs")
    keys = s.suppression_keys()  # names on a suppression list never come back as leads
    cur = con.execute(f"SELECT * FROM leads WHERE {where} "  # noqa: S608
                      "ORDER BY grade, net_equity_known DESC NULLS LAST, "
                      "debt_amount DESC NULLS LAST", params)  # fmt: skip
    cols = [d[0] for d in cur.description]
    out: list[dict[str, Any]] = []
    while len(out) < limit and (rows := cur.fetchmany(1000)):
        out += [r for r in (dict(zip(cols, row, strict=True)) for row in rows)
                if not s.suppressed(r["debtor_name"], keys)]  # fmt: skip
    return out[:limit]


def call(name: str, a: dict[str, Any], db: Path = DEFAULT_DB) -> Any:
    """Run one tool against a read-only connection; returns plain data."""
    return answer(name, a, db)[0]


def _bad_args(name: str, a: dict[str, Any]) -> str:
    """What is wrong with a call's arguments, in words to act on, or "". Without this a wrong
    argument reads as "nothing found"."""
    tool = next((t for t in TOOLS if t["name"] == name), None)
    if tool is None:
        return f"unknown tool {name!r}"
    schema = tool["inputSchema"]
    if gone := [k for k in schema.get("required", []) if a.get(k) in (None, "")]:
        return f"{name} needs {' and '.join(gone)}"
    for k, v in a.items():
        kind = schema["properties"].get(k)
        if kind is None:
            return f"{name} has no argument {k!r}; it takes {', '.join(schema['properties'])}"
        if v is None:
            continue
        if kind == _INT and k != "lead_id" and not re.fullmatch(r"0*[1-9][0-9]*(\.0)?", str(v)):
            return f"{k} must be a whole number of at least 1, not {v!r}"
        if k == "state" and not re.fullmatch(r"[A-Za-z]{2}", str(v)):
            return f"state must be a two-letter code such as OH, not {v!r}"
        if k == "as_of" and not _is_day(str(v)):
            return f"as_of must be a day written YYYY-MM-DD, not {v!r}"
        if "enum" in kind and v not in kind["enum"]:
            return f"{k} is {' or '.join(kind['enum'])}, not {v!r}"
    return ""


def _stripped(a: dict[str, Any]) -> dict[str, Any]:
    """The arguments without the blanks a pasted id carries at its ends."""
    return {k: v.strip() if isinstance(v, str) else v for k, v in a.items()}


def _is_day(text: str) -> bool:
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


def answer(name: str, a: dict[str, Any], db: Path = DEFAULT_DB) -> tuple[Any, str]:
    """One tool's answer, and what its limit left out, in words: one record more than the limit
    is asked for, and dropped."""
    a = _stripped(a)
    if bad := _bad_args(name, a):
        raise ValueError(bad)
    if name not in LIMITS:
        out = _run(name, a, db)
        full = [f"{k} stops at {n}: there may be more." for k, n in STOPS.get(name, {}).items()
                if isinstance(out, dict) and len(out.get(k) or []) >= n]  # fmt: skip
        if name == "household":
            full = [f"{k} stops at {HOUSEHOLD}: there are more." for k in out.get("cut", [])]
        return out, " ".join(full)
    limit = _limit(name, a)
    out = _run(name, a | {"limit": limit + 1}, db)
    if name == "category" and not a.get("category"):
        return out, ""  # the list of categories
    cut: Any
    if name == "address":
        # its own note of a cut is about the one record more asked for here: _more says it
        said = [n for n in out.get("notes", []) if "cut" not in n]
        cut = {k: v[:limit] for k, v in out.items() if k != "notes"}
        cut |= {"notes": said} if said else {}
    elif name == "category":  # its limit is per rule
        seen: Counter[str] = Counter()
        rows = []
        for r in out["rows"]:
            seen[r["rule"]] += 1
            if seen[r["rule"]] <= limit:
                rows.append(r)
        over = [r for r in dict.fromkeys([*out.get("cut", []), *seen])
                if seen[r] > limit or r in out.get("cut", [])]  # fmt: skip
        # its own `limit` and `cut` (the rules over it) are for the limit asked for, not one more
        cut = out | {"rows": rows}
        cut |= {k: v for k, v in (("limit", limit), ("cut", over)) if k in out}
    else:
        cut = out[:limit]
    more = sum(map(len, _lists(out))) > sum(map(len, _lists(cut)))
    if name == "judgments" and a.get("with_totals"):
        con = connect(db, read_only=True)
        try:
            cut = {"totals": s.judgment_totals(con, cut), "rows": cut}
        finally:
            con.close()
    return cut, _more(name, limit) if more else ""


def _lists(out: Any) -> list[Any]:
    return [out] if isinstance(out, list) else [v for v in out.values() if isinstance(v, list)]


def _run(name: str, a: dict[str, Any], db: Path) -> Any:
    con = connect(db, read_only=True)
    try:
        if name == "search":
            hits = s.search(con, str(a["name"]), a.get("state"), a.get("kind"),
                            int(a["limit"]))  # fmt: skip
            return [asdict(h) | {"ref": h.ref} for h in hits]
        if name == "show":
            ref = str(a["ref"])
            if ":" not in ref:
                raise LookupError(f"a ref is written source_id:party_id, as `search` prints it, "
                                  f"not {ref!r}")  # fmt: skip
            if ":business:" in ref:
                return s.show_business(con, ref)
            e = s.show(con, ref)
            return None if e is None else asdict(e)
        if name == "parcel":
            as_of = date.fromisoformat(a["as_of"]) if a.get("as_of") else None
            k = int(a["nearest"]) if a.get("nearest") else None
            return s.show_parcel(con, str(a["parcel"]), as_of, k)
        if name == "grade":
            return s.grade_pair(con, str(a["debtor_ref"]), str(a["owner_ref"]))
        if name == "network":
            return cx.network(con, str(a["ref"]), min(int(a.get("hops") or 2), 4))
        if name == "connections":
            out = cx.connections(con, str(a["ref"]), min(int(a.get("steps") or 2), 3))
            return out if a.get("links") else {k: v for k, v in out.items() if k != "links"}
        if name == "coverage":
            return sc.coverage_list(con, str(a["state"]), a.get("county"), a.get("kind"))
        if name == "leads":
            return leads(con, a)
        if name == "judgments":
            return s.judgments(con, a.get("state"), a.get("min_amount"), a.get("creditor_type"),
                               a.get("grades") or ("A",), bool(a.get("on_parcel_only")),
                               int(a["limit"]),
                               ("court_judgment",) if a.get("court_only") else None,
                               bool(a.get("include_satisfied")),
                               bool(a.get("hide_expired")),
                               collect_grades=[str(g).upper() for g in
                                               a.get("collect_grades") or ()] or None,
                               min_value=a.get("min_value"))  # fmt: skip
        if name == "judgment":
            from equity.collect import judgment_sheet, why_no_sheet

            day = date.fromisoformat(a["as_of"]) if a.get("as_of") else None
            sheet = judgment_sheet(con, str(a["ref"]), day)
            if sheet is None and (why := why_no_sheet(con, str(a["ref"]))):
                return {"judgment_ref": str(a["ref"]), "not_listed": why}
            return sheet
        if name == "facts":
            return facts_mod.fact_sheet(con, int(a["lead_id"]))
        if name == "address":
            return s.address_search(con, str(a["address"]), a.get("zip"), a.get("city"),
                                    int(a["limit"]))  # fmt: skip
        if name == "lien_stack":
            day = date.fromisoformat(a["as_of"]) if a.get("as_of") else None
            return fx.priority_stack(con, fx.find_parcel(con, str(a["parcel"])), a.get("lien"), day)
        if name == "transfer_badges":
            return fx.transfer_badges(con, str(a["ref"]))
        if name == "entity_ring":
            return fx.entity_ring(con, str(a["ref"]))
        if name == "timeline":
            return fx.timeline(con, str(a["ref"]))
        if name == "household":
            return fx.household(con, str(a["ref"]), HOUSEHOLD)
        if name == "category":
            from equity import opportunities as opp

            if not a.get("category"):
                return opp.list_categories()
            return opp.category_rows(con, str(a["category"]), a.get("state"), a.get("name"),
                                     int(a["limit"]))  # fmt: skip
        if name == "creditor_portfolios":
            return fx.creditor_portfolios(con, str(a["state"]), int(a.get("min_leads") or 3),
                                           int(a["limit"]))  # fmt: skip
        raise ValueError(f"unknown tool {name!r}")
    finally:
        con.close()


def _about(name: str, a: dict[str, Any], result: Any, con: Any) -> list[str]:
    """The records an answer is about, in its own order: what its related names start from."""
    if name in ("show", "network", "transfer_badges", "entity_ring", "timeline", "household"):
        return [str(a["ref"])]
    if name in ("parcel", "lien_stack"):
        return [f"parcel:{r['parcel_uid']}" for r in s._parcel_records(con, str(a["parcel"]))]
    if name == "search":
        return [str(h["ref"]) for h in result]
    if name == "judgment":
        return [str(a["ref"])]
    if name == "judgments":
        rows = result["rows"] if isinstance(result, dict) else result
        return [str(r["judgment_ref"]) for r in rows]
    if name == "leads":
        return [str(ref) for r in result for ref in r["debtor_refs"]]
    if name == "facts":
        lead = facts_mod.lead_row(con, int(a["lead_id"]))
        return [str(ref) for ref in lead["debtor_refs"]] if lead else []
    if name == "address":
        return [f"party:{p['ref']}" for p in result["parties"]] + [
            f"parcel:{p['parcel_uid']}" for p in result["parcels"]]  # fmt: skip
    return []


def related(name: str, a: dict[str, Any], result: Any, db: Path = DEFAULT_DB) -> str:
    """The "related names" block that goes with an answer (equity.connections), or "" when the
    answer is about no record. A failure here is said and never costs the answer itself."""
    if not result or (isinstance(result, dict) and "error" in result):
        return ""
    if a.get("as_of"):  # the walk reads every loaded record, later ones too
        return (f"Related names: not shown for {a['as_of']}, they are as of today. "
                "Use connections.")  # fmt: skip
    try:
        con = connect(db, read_only=True)
        try:
            return cx.related(con, _about(name, a, result, con))
        finally:
            con.close()
    except Exception as exc:
        return f"Related names: not available for this answer ({type(exc).__name__})"


def coverage(name: str, a: dict[str, Any], result: Any, db: Path = DEFAULT_DB,
             more: bool = False) -> tuple[str, str, str]:  # fmt: skip
    """An answer's Coverage text (equity.search_coverage, "" for a call that searches nothing),
    how it ended and the reason; `more` when a limit left records out. A failure here is said and
    never costs the answer itself."""
    try:
        con = connect(db, read_only=True)
        try:
            r = sc.report(con, name, a, result, more)
            return (sc.text(r), r.answer, r.reason) if r else ("", "found", "")
        finally:
            con.close()
    except Exception as exc:
        kind = type(exc).__name__
        return f"Coverage: not known for this answer ({kind})", "found" if result else "error", kind


def tool_call(name: str, a: dict[str, Any], db: Path = DEFAULT_DB, counts: Path | None = None
              ) -> dict[str, Any]:  # fmt: skip
    """One tool call as MCP content: a page of the answer, the related names, and what was
    covered and shown. How it ended goes to `counts` (equity.search_counts) when given."""
    known = name if name in {t["name"] for t in TOOLS} else "unknown"
    form, page = str(a.get("form") or "full"), 1
    a = _stripped(a)
    asked = {k: v for k, v in a.items() if k not in ("form", "page")}
    try:
        if bad := _bad_args(name, a):
            raise ValueError(bad)
        page = int(a.get("page") or 1)
        result, note = answer(name, asked, db)
        shown = pages.paged(result, form, page, note)
        more = bool(note) and (name in LIMITS or name == "household")
        covered, end, reason = coverage(name, asked, result, db, more)
        texts = [shown.text]
        if page == 1:  # the names and the coverage are the answer's, so they come once
            texts += [t for t in (related(name, asked, result, db),) if t]
        last = "\n".join(t for t in (covered if page == 1 else "", shown.showing) if t)
        texts.append(last)
        failed = False
    except Exception as exc:  # a tool error is a result the caller reads, not a crash
        texts, failed = [f"{type(exc).__name__}: {exc}"], True
        end, reason = "error", type(exc).__name__
        # Only a missing record or table says something about what is covered.
        if isinstance(exc, LookupError | duckdb.CatalogException):
            covered, said, why = coverage(name, asked, None, db)
            if said == "not_covered":
                texts.append(covered)
                end, reason = said, why
    if counts is not None and page == 1:
        count(counts, known, end, reason)
    return {"content": [{"type": "text", "text": t} for t in texts], "isError": failed}


def _more(name: str, limit: int) -> str:
    most = LIMITS[name][1]
    what = " for a rule" if name == "category" else ""
    ask = f"ask for limit up to {most}" if limit < most else "narrow the search: no higher limit"
    return f"More than {limit} match{what}; {ask}."


def handle(msg: dict[str, Any], db: Path = DEFAULT_DB, counts: Path | None = None
           ) -> dict[str, Any] | None:  # fmt: skip
    """One JSON-RPC message in, its response out (None for a notification)."""
    method, mid = msg.get("method"), msg.get("id")
    if mid is None:
        return None  # notifications (notifications/initialized, cancelled): no reply
    if method == "initialize":
        version = (msg.get("params") or {}).get("protocolVersion") or PROTOCOL
        result: Any = {"protocolVersion": version, "capabilities": {"tools": {}},
                       "serverInfo": {"name": "equity-tools", "version": "1"}}  # fmt: skip
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        p = msg.get("params") or {}
        args = p.get("arguments") or {} if isinstance(p, dict) else None
        if not isinstance(args, dict):
            return {"jsonrpc": "2.0", "id": mid,
                    "error": {"code": -32602, "message": "arguments is an object"}}  # fmt: skip
        result = tool_call(str(p.get("name")), args, db, counts)
    else:
        return {"jsonrpc": "2.0", "id": mid,
                "error": {"code": -32601, "message": f"method not found: {method}"}}  # fmt: skip
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve(inp: TextIO = sys.stdin, out: TextIO = sys.stdout, db: Path = DEFAULT_DB,
          counts: Path | None = None) -> None:  # fmt: skip
    """Newline-delimited JSON-RPC over stdio until stdin closes."""
    for line in inp:
        if not line.strip():
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            reply: dict[str, Any] | None = {
                "jsonrpc": "2.0", "id": None,
                "error": {"code": -32700, "message": "parse error"}}  # fmt: skip
        else:
            reply = handle(msg, db, counts) if isinstance(msg, dict) else {
                "jsonrpc": "2.0", "id": None,
                "error": {"code": -32600, "message": "a message is one JSON object"}}  # fmt: skip
        if reply is not None:
            out.write(json.dumps(reply, default=str) + "\n")
            out.flush()


if __name__ == "__main__":  # pragma: no cover
    serve(counts=COUNTS)
