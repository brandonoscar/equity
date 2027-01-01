"""Title report on one parcel from the search index: what the loaded records show, cited by
ref, with what they cannot show listed as gaps. Exact rules, no AI, no opinion words.

    uv run python -m equity.title_report 39049-010-1                 # as of today
    uv run python -m equity.title_report 39049-010-1 --as-of 2024-03-01   # e.g. a petition date

Sections (each from an existing deterministic query):
  parcel       each source's record: situs, latest value (appraised or assessed, tax year),
               homestead (equity.search.show_parcel)
  vesting      owners of record now, and on --as-of: the snapshot owners in force then and
               the grantees of the last deed recorded by then (search.owners_as_of); by each
               source's deed chain (equity.chain_of_title): the holders on --as-of, the
               holders with an open period, and the sole-owner windows
  chain        every DEED recorded against the parcel, oldest first, grantors and grantees
               as printed, the deed subtype its recorder's code table names; each grantee's
               holding runs from its deed to the next deed; and the chain facts (gap, repeat
               conveyance, co-owner change, owner unknown, no deed loaded)
  encumbrances the lien stack (equity.forensic.priority_stack): mortgages, debts and land
               contracts (vendor and vendee named) recorded against the parcel, whether a
               recorded release points at each, its assignments, and who the deed chain vests
               the parcel in on its recording date
  judgments    per holder in the chain (and owner of record): judgments against a record with
               the holder's exact name_key in the parcel's state, dated during, before or after
               the holding. Name only: a lead, never a finding that the holder is the debtor
  tax          tax delinquency listings
  gaps         what the loaded data cannot show for this parcel (no deed source, no value,
               documents past the last load, ...)

With --as-of (docs/search.md "Title report and claim package as of a date", AS_OF_RULE): the
encumbrances are the stack on that date (recorded on or before it, released only by a release
recorded on or before it), tax listings observed by then, and three more sections:
  stack_on_as_of   value of the latest tax year up to the date, owners and mortgages open then
  suits_pending    lis pendens on the parcel open then; court cases filed by then and not
                   disposed by then naming a holder on the date (exact name_key, lead only)
  preserved_funds  surplus/excess-funds list rows on the parcel dated by then, garnishment
                   answers docketed by then in those cases, and what is not loaded
Valid time is the recording date; the index has no transaction-time history.

A document recorded outside the loaded sources and periods does not appear: the report is
of the index, not of the county's records. Output: data/derived/title_reports/<parcel>.json
and .md (git-ignored: a report names real owners).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, date, datetime
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

import duckdb

from equity import chain_of_title, docket_events, freshness, opportunities
from equity.forensic import AS_OF_RULE, _judgments, _same_name, priority_stack
from equity.search import (
    _doc_table,
    _in,
    _rows,
    case_links,
    names_by_party,
    owners_as_of,
    show_parcel,
)
from equity.search_index import DEFAULT_DB, connect

OUT = Path("data/derived/title_reports")


def _today() -> date:
    return datetime.now(UTC).date()


def _chain(con: duckdb.DuckDBPyConnection, uid: str) -> list[dict[str, Any]]:
    deeds = _rows(con, """
        SELECT i.source_id, i.instrument_uid, i.doc_type_raw, i.recorded_on, i.consideration
        FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
        WHERE x.parcel_uid = ? AND i.doc_type = 'DEED'
        ORDER BY i.recorded_on NULLS LAST, i.instrument_uid""", [uid])  # fmt: skip
    if not deeds:
        return []
    roles = _rows(con, f"""
        SELECT source_id, instrument_uid, party_id, role FROM {_doc_table(con)}
        WHERE role IN ('grantor', 'grantee')
          AND instrument_uid IN {_in(d["instrument_uid"] for d in deeds)}""", [])  # noqa: S608  # fmt: skip
    who = names_by_party(con, {(r["source_id"], r["party_id"]) for r in roles})
    for n, d in enumerate(deeds):
        key = (d["source_id"], d["instrument_uid"])
        for role in ("grantor", "grantee"):
            d[role + "s"] = sorted({who[(r["source_id"], r["party_id"])] for r in roles
                                    if (r["source_id"], r["instrument_uid"]) == key
                                    and r["role"] == role
                                    and (r["source_id"], r["party_id"]) in who})  # fmt: skip
        d["ref"] = f"{d['source_id']}:{d['instrument_uid']}"
        d["held_from"] = d["recorded_on"]
        d["held_to"] = deeds[n + 1]["recorded_on"] if n + 1 < len(deeds) else None
    return deeds


def _period(on: date, start: date | None, end: date | None) -> str:
    """Where a date falls against a holding: before, during, after; when the holding's start
    (or both ends) is not in the records, says so instead of guessing."""
    if start is None and end is None:
        return "holding dates unknown"
    if end is not None and on >= end:
        return "after"
    if start is None:
        return "before the holding ended (start unknown)"
    return "before" if on < start else "during"


def _holder_judgments(
    con: duckdb.DuckDBPyConnection, holders: list[dict[str, Any]], state: str | None
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not state:
        return out
    for h in holders:
        row = con.execute("SELECT name_key(?)", [h["name"]]).fetchone()
        key = str(row[0]) if row and row[0] else ""
        if len(key.split()) < 2:  # a one-word name says nothing (matcher: surname only)
            continue
        for ref, on in _judgments(con, _same_name(con, key, state, str(h["name"]))):
            out.append({"holder": h["name"], "via": h["via"], "judgment_ref": ref,
                        "dated": on, "period": _period(on, h["from"], h["to"]),
                        "basis": "same name_key in the state (lead, not identity)"})  # fmt: skip
    return sorted(out, key=lambda r: (r["holder"], r["dated"], r["judgment_ref"]))


SUIT_ROLES = ("debtor", "defendant")  # the roles forensic._judgments reads as the obligor's
GARNISHMENT_ANSWERS = ("garnishment_answer", "garnishment_answer_nothing_held")
PENDING_RULE = (
    "a court case is pending on the date when it was filed on or before it and no disposition "
    "(closed_on) is dated on or before it; a lis pendens when it was recorded on or before it "
    "and no release pointing at it was recorded on or before it (an event dated on the day "
    "itself has happened: the index has no time of day)"
)
ORDER_DOUBTS = {  # equity.forensic._order_doubts
    "loan_not_held": "the lien order is not settled: these papers point to a loan that is not "
                     "loaded, which may be open and ahead",
    "judgment_lapsed": "the lien order is not settled: this judgment is past the state's lien "
                       "term, with no renewal tied to it here",
    "date_unknown": "can't tell whether this judgment lien lapsed: a recording date is missing",
    "term_unknown": "can't tell whether these judgment liens lapsed: the state's lien term is "
                    "not confirmed (config/sol.yaml)",
}  # fmt: skip
NOT_LOADED = (
    "registry-of-court deposits: no loaded source lists funds paid into a court registry",
    "surplus claims and their status (lake tables forced_sale and surplus_claim) are not in "
    "the search index: whether a listed surplus was claimed, paid or escheated by the date "
    "is not shown",
    "garnishment rows (lake judgment_event) are not in the search index: garnishment answers "
    "are read only from the docket entries of courts with a docket_events table "
    "(config/courts_state/)",
    "a recorded document is tied to its court case only where its recorder's index prints the "
    "case number (instrument_case, for the recorders config/case_links.yaml lists) or the "
    "court names it as its judgment's lien instrument; any other court case is tied to the "
    "parcel only by a holder's exact name in the parcel's state (a lead, not identity)",
)


def _holders_on(vesting: dict[str, Any]) -> list[dict[str, Any]]:
    """The names the records show holding the parcel on the as-of date: snapshot owners in
    force, grantees of the last deed recorded by then, and holders by the deed chain."""
    on = vesting["on_as_of"]
    out = [(o["raw_name"], o["ref"]) for o in on.get("snapshot_owners", [])]
    last = on.get("last_deed")
    if last:
        out += [(n, last["instrument_uid"]) for n in last.get("grantees") or []]
    out += [(h["raw_name"], h["ref"]) for h in vesting.get("chain_on_as_of", [])]
    seen: set[str] = set()
    holders = []
    for name, via in out:
        if name and name not in seen:
            seen.add(name)
            holders.append({"name": name, "via": via})
    return holders


def _cases_by_holder(
    con: duckdb.DuckDBPyConnection, holders: list[dict[str, Any]], state: str | None, on: date
) -> list[dict[str, Any]]:
    """Court cases filed on or before the date naming a holder's exact name_key in the
    parcel's state in an obligor role (SUIT_ROLES), with the pending rule applied."""
    out: list[dict[str, Any]] = []
    if not state:
        return out
    for h in holders:
        row = con.execute("SELECT name_key(?)", [h["name"]]).fetchone()
        key = str(row[0]) if row and row[0] else ""
        if len(key.split()) < 2:  # a one-word name says nothing (matcher: surname only)
            continue
        records = set(_same_name(con, key, state, str(h["name"])))
        ids = {p for _s, p in records}
        if not ids:
            continue
        rows = _rows(con, f"""
            SELECT c.source_id, c.case_uid, c.court_id, c.case_number, c.case_type,
                   c.nature_of_suit, c.filed_on, c.closed_on, c.status, cp.party_id, cp.role
            FROM case_parties cp JOIN cases c USING (source_id, case_uid)
            WHERE cp.party_id IN {_in(ids)} AND cp.role IN {_in(SUIT_ROLES)}
              AND c.filed_on <= ?
            ORDER BY c.filed_on, c.source_id, c.case_uid""", [on])  # noqa: S608  # fmt: skip
        for r in rows:
            if (r["source_id"], r.pop("party_id")) not in records:
                continue
            r["ref"] = f"{r['source_id']}:{r['case_uid']}"
            r["holder"], r["via"] = h["name"], h["via"]
            r["pending"] = r["closed_on"] is None or r["closed_on"] > on
            r["basis"] = "same name_key in the state (lead, not identity)"
            out.append(r)
    return sorted(out, key=lambda r: (str(r["filed_on"]), r["ref"], r["holder"]))


def suits_pending(
    con: duckdb.DuckDBPyConnection,
    stack: dict[str, Any],
    cases: list[dict[str, Any]],
    on: date,
) -> dict[str, Any]:
    """The suits pending on the date (PENDING_RULE): lis pendens on the parcel from the
    as-of stack, and the holder-name court cases still open then."""
    lis = [{"ref": f"{e['source_id']}:{e['instrument_uid']}", "recorded_on": e["recorded_on"],
            "doc_type_raw": e.get("doc_type_raw"), "parties": e.get("parties", []),
            "release_recorded_on": e.get("release_recorded_on")}
           for e in stack.get("encumbrances", [])
           if e["doc_type"] == "LIS_PENDENS" and not e["released"]]  # fmt: skip
    return {
        "as_of": on.isoformat(),
        "rule": PENDING_RULE,
        "lis_pendens": lis,
        "court_cases_by_holder_name": [c for c in cases if c["pending"]],
    }


def preserved_funds(
    con: duckdb.DuckDBPyConnection, uid: str, cases: list[dict[str, Any]], on: date
) -> dict[str, Any]:
    """Funds the loaded records show held by the date: rows of the surplus/excess-funds lists
    (config/opportunity_categories.yaml surplus_funds sources) recorded against the parcel on
    or before it, and garnishment answers docketed by then in the holder-name court cases;
    with what is not loaded named."""
    cat = opportunities.load().category("surplus_funds")
    globs = [str(g) for sel in cat.selectors if sel.kind == "source_records"
             for g in sel.get("sources") or []]  # fmt: skip
    ids = [str(r[0]) for r in con.execute("SELECT source_id FROM sources").fetchall()
           if any(fnmatchcase(str(r[0]), g) for g in globs)]  # fmt: skip
    surplus = _rows(con, f"""
        SELECT i.source_id || ':' || i.instrument_uid AS ref, i.doc_type_raw,
               i.recorded_on, i.amount
        FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
        WHERE x.parcel_uid = ? AND i.source_id IN {_in(ids)} AND i.recorded_on <= ?
        ORDER BY i.recorded_on, ref""", [uid, on]) if ids else []  # noqa: S608  # fmt: skip
    events = docket_events.events_for(con, {c["case_uid"] for c in cases})
    keys = {(c["source_id"], c["case_uid"]): c for c in cases}
    answers = [{"case_ref": f"{e['source_id']}:{e['case_uid']}", "entry_no": e["entry_no"],
                "entry_date": e["entry_date"], "event": e["event"], "text": e["text"],
                "holder": keys[(e["source_id"], e["case_uid"])]["holder"]}
               for e in events or []
               if (e["source_id"], e["case_uid"]) in keys and e["event"] in GARNISHMENT_ANSWERS
               and e["entry_date"] is not None and e["entry_date"] <= on]  # fmt: skip
    not_loaded = list(NOT_LOADED)
    if events is None:
        not_loaded.append("the index has no docket_events table (built by compact): no "
                          "garnishment answer is read")  # fmt: skip
    return {
        "as_of": on.isoformat(),
        "surplus_lists": surplus,
        "surplus_sources": globs,
        "garnishment_answers": answers,
        "not_loaded": not_loaded,
    }


def report(
    con: duckdb.DuckDBPyConnection,
    parcel: str,
    as_of: date | None = None,
    lake: Path = freshness.LAKE,
    cache: Path = freshness.CACHE,
) -> dict[str, Any] | None:
    """The title report of a parcel (module docstring), or None when the index has no such
    parcel. lake and cache are where the sources' read dates are looked up
    (equity.freshness)."""
    records = show_parcel(con, parcel, as_of)
    if not records:
        return None
    uid = str(records[0]["parcel_uid"])
    st = con.execute("SELECT state FROM sources WHERE source_id = ?",
                     [records[0]["source_id"]]).fetchone()  # fmt: skip
    state = str(st[0]) if st and st[0] else None
    today = as_of or _today()
    chain = _chain(con, uid)
    periods = chain_of_title.periods(con, [uid])
    subtype = {p["opened_by"]: p["deed_subtype"] for p in periods or []}
    for d in chain:
        d["deed_subtype"] = subtype.get(d["instrument_uid"])
    owners = [o for r in records for o in r.get("owners", [])]
    holders = [{"name": n, "via": d["ref"], "from": d["held_from"], "to": d["held_to"]}
               for d in chain for n in d["grantees"]]  # fmt: skip
    # The first deed's grantors held until it (their own deed in is not loaded).
    if chain:
        holders += [{"name": n, "via": chain[0]["ref"], "from": None,
                     "to": chain[0]["recorded_on"]} for n in chain[0]["grantors"]]  # fmt: skip
    holders += [{"name": o["raw_name"], "via": o["ref"], "from": None, "to": None}
                for o in owners if o.get("raw_name")]  # fmt: skip
    summary = chain_of_title.summary(periods, chain_of_title.chain_facts(con, [uid]))
    # each encumbrance carries vesting_at_recording: who the deed chain vests the parcel in
    # on its recording date (equity.forensic.priority_stack)
    stack = priority_stack(con, uid, as_of=as_of)
    links = case_links(con, [(e["source_id"], e["instrument_uid"])
                             for e in stack.get("encumbrances", [])])  # fmt: skip
    for e in stack.get("encumbrances", []):
        e["linked_cases"] = links.get((e["source_id"], e["instrument_uid"]), [])
    tax = [t for r in records for t in r.get("tax_delinquency", [])
           if as_of is None or (t.get("observed_on") or date.max) <= as_of]  # fmt: skip
    gaps = []
    if periods is None:
        gaps.append("the index has no deed chain (ownership_periods, built by compact): "
                    "vesting by deed and the chain facts are not shown")  # fmt: skip
    elif chain and not periods:
        gaps.append("the loaded deeds name no grantee: the chain names no holder")
    if not chain:
        gaps.append("no deed recorded against this parcel is loaded: the chain is empty and "
                    "earlier owners are unknown")  # fmt: skip
    if not any(r.get("appraised_total") or r.get("assessed_value") for r in records):
        gaps.append("no parcel value is loaded")
    if not stack.get("encumbrances"):
        gaps.append("no mortgage or debt recorded against this parcel is loaded (a lien "
                    "indexed by name only, without a parcel id, is not tied to it)")  # fmt: skip
    if not state:
        gaps.append("the parcel's source has no state: judgments by name were not searched")
    if on := [f for f in stack.get("fixture_filings") or [] if f["status"] != "ended"]:
        gaps.append("financing statements on the parcel, at no stated amount and in no total: "
                    + ", ".join(f"{f['ref']} ({f['status']})" for f in on))  # fmt: skip
    for x in stack.get("unjoined_recorders") or []:
        gaps.append(f"{x['source_id']} numbers parcels differently from the county's roll "
                    f"({x['on_roll']:,} of {x['lots']:,} parcel numbers on its mortgages are on "
                    "the roll), so its mortgages on this property can't be found here")  # fmt: skip
    for x in stack.get("other_interest_loans") or []:
        if not x["released"]:
            gaps.append(f"{x['ref']} is not counted as owed on this property: it is on "
                        f"{x['lots']:,} lots, and nearly all of those with a known owner belong to "
                        "someone other than its borrower (most often a company's loan on leases, "
                        "mineral rights or easements)"
                        + ("" if x["holder_known"] else ". No paper loaded names this lot's owner, "
                           "so whether it is the borrower can't be told"))  # fmt: skip
    if (lost := stack.get("loans_not_held")) and not stack["lien_order"]["doubts"]:
        gaps.append("these papers point to a loan that is not loaded, which may be open: "
                    + ", ".join(x["ref"] for x in lost))  # fmt: skip
    for x in (stack.get("lien_order") or {}).get("doubts") or []:
        gaps.append(f"{ORDER_DOUBTS[x['why']]}: {', '.join(x['refs'])}")
    if stack.get("undated_left_out"):
        gaps.append(f"{stack['undated_left_out']} encumbrance(s) on the parcel have no recording "
                    "date loaded: left out of the stack on the date")  # fmt: skip
    gaps.append("documents recorded after each source's last load, and in sources not "
                "loaded, are not in this report")  # fmt: skip
    out: dict[str, Any] = {
        "parcel_uid": uid,
        "as_of": today.isoformat(),
        "parcel": [
            {
                k: r.get(k)
                for k in (
                    "source_id",
                    "parid_raw",
                    "situs_line1",
                    "situs_city",
                    "situs_zip",
                    "land_use_desc",
                    "tax_year",
                    "appraised_total",
                    "assessed_value",
                    "homestead",
                )
            }
            for r in records
        ],
        "vesting": {
            "owners_of_record": owners,
            "on_as_of": owners_as_of(con, {uid}, today).get(uid, {}),
            "chain_on_as_of": [] if periods is None else chain_of_title.owners_on(periods, today),
            "chain_open": summary["open"],
            "sole_owner_windows": summary["sole_owner_windows"],
        },
        "chain": chain,
        "chain_facts": summary["facts"],
        "encumbrances": stack.get("encumbrances", []),
        "judgments_by_holder": _holder_judgments(con, holders, state),
        "tax_delinquency": tax,
        "gaps": gaps,
    }
    if as_of is not None:
        cases = _cases_by_holder(con, _holders_on(out["vesting"]), state, as_of)
        out["as_of_rule"] = AS_OF_RULE
        out["stack_on_as_of"] = {k: stack.get(k) for k in (
            "value", "value_tax_year", "value_basis", "value_source_id", "owners_of_record",
            "owners_basis", "owner_share", "undated_left_out", "mortgages_open",
            "tax_delinquencies", "positions")}  # fmt: skip
        out["suits_pending"] = suits_pending(con, stack, cases, as_of)
        out["preserved_funds"] = preserved_funds(con, uid, cases, as_of)
    return _add_dates(con, out, today, lake, cache)


def _add_dates(con: duckdb.DuckDBPyConnection, out: dict[str, Any], on: date, lake: Path,
               cache: Path) -> dict[str, Any]:  # fmt: skip
    """The date each source the report cites was last read (equity.freshness), and a warning
    when a recorder source of the deeds or encumbrances is stale: a release or deed recorded
    since its last read would not show."""
    refs = freshness.cited(markdown(out)) | {out["parcel_uid"]}
    out["data_dates"] = freshness.ref_dates(refs, con, lake, cache)
    out["parcel_source_dates"] = {sid: r.as_dict() for sid, r in freshness.last_read(
        [p["source_id"] for p in out["parcel"]], con, lake, cache).items()}  # fmt: skip
    record_sources = {d["source_id"] for d in out["encumbrances"]} | {
        s for d in out["chain"] if (s := freshness.source_of(d["ref"]))
    }
    out["freshness_warnings"] = freshness.warnings(record_sources, on, con, lake, cache,
                                                   kind="recorder source")  # fmt: skip
    return out


def _money(v: Any) -> str:
    return "" if v is None else f"${float(v):,.0f}"


def _held(h: dict[str, Any]) -> str:
    """One holding by the deed chain: name, dates, the opening deed and its subtype."""
    extra = ", ".join(x for x in (h.get("deed_subtype"), h.get("tenancy")) if x)
    return (
        f"{h['raw_name']} (`{h['ref']}`) from {h['valid_from']} to "
        f"{h['valid_to'] or 'no later deed loaded'}, by `{h['opened_by']}`"
        + (f" ({extra})" if extra else "")
    )


def markdown(r: dict[str, Any]) -> str:
    """The report as Markdown: one table per section, every row with its ref."""
    lines = [f"# Title report: {r['parcel_uid']}", "", f"As of {r['as_of']}. Records in the "
             "index only; see Gaps.", "", "## Parcel", "",
             "| Source | Situs | Value | Tax year | Homestead |",
             "|---|---|---|---|---|"]  # fmt: skip
    if r.get("as_of_rule"):
        lines[3:3] = ["", f"As-of rule: {r['as_of_rule']}."]
    if "data_dates" in r:
        at = lines.index("## Parcel")
        lines[at:at] = [*freshness.section(r["data_dates"], r.get("freshness_warnings", [])), ""]
    psd = r.get("parcel_source_dates") or {}
    for p in r["parcel"]:
        basis = "appraised" if p.get("appraised_total") else "assessed"
        value = _money(p.get("appraised_total") or p.get("assessed_value"))
        read = f" ({psd[p['source_id']]['label']})" if p["source_id"] in psd else ""
        lines.append(f"| {p['source_id']}{read} | {p.get('situs_line1') or ''} "
                     f"{p.get('situs_city') or ''} | {value} {basis if value else ''} | "
                     f"{p.get('tax_year') or ''} | {p.get('homestead')} |")  # fmt: skip
    lines += ["", "## Vesting", ""]
    for o in r["vesting"]["owners_of_record"]:
        lines.append(f"- {o['raw_name']} (`{o['ref']}`, observed {o['observed_on']})")
    last = r["vesting"]["on_as_of"].get("last_deed")
    if last:
        lines.append(f"- Last deed by {r['as_of']}: `{last['instrument_uid']}` "
                     f"({last['recorded_on']}) to "
                     f"{', '.join(last.get('grantees') or [])}")  # fmt: skip
    for h in r["vesting"].get("chain_on_as_of", []):
        lines.append(f"- By the deed chain on {r['as_of']}: {_held(h)}")
    windows = r["vesting"].get("sole_owner_windows", [])
    if windows:
        lines += ["", "Sole-owner windows (one grantee name on the deed):", ""]
        lines += [f"- {_held(w)}" for w in windows]
    lines += ["", "## Chain of title", "",
              "| Recorded | Deed | Subtype | Grantors | Grantees | Price |",
              "|---|---|---|---|---|---|"]  # fmt: skip
    for d in r["chain"]:
        lines.append(f"| {d['recorded_on']} | `{d['ref']}` {d.get('doc_type_raw') or ''} | "
                     f"{d.get('deed_subtype') or ''} | {'; '.join(d['grantors'])} | "
                     f"{'; '.join(d['grantees'])} | "
                     f"{_money(d.get('consideration'))} |")  # fmt: skip
    if r.get("chain_facts"):
        lines += ["", "Chain facts (docs/definitions.md):", ""]
        for f in r["chain_facts"]:
            shown = next((f[k] for k in ("value_bool", "value_num", "value_text")
                          if f[k] is not None), None)  # fmt: skip
            cites = ", ".join(f"`{c}`" for c in f["citations"])
            lines.append(f"- {f['fact']}: {shown} ({cites})")
    lines += ["", "## Encumbrances", "", "| Recorded | Document | Type | Amount | Release | "
              "Assignments | Vested in (deed chain) |",
              "|---|---|---|---|---|---|---|"]  # fmt: skip
    for e in r["encumbrances"]:
        assigned = "; ".join(f"{a['instrument_uid']} to {', '.join(a['assignees']) or 'none'}"
                             for a in e.get("assignments", []))  # fmt: skip
        vested = e.get("vesting_at_recording")
        held = (
            "not shown"
            if vested is None
            else (
                "; ".join(f"{h['raw_name']} (`{h['opened_by']}`)" for h in vested)
                or "none in the loaded deeds"
            )
        )
        kind = e["doc_type"]
        if e.get("kind") == "land_contract":  # vendor and vendee as the index names them
            kind += (
                f" (vendor: {'; '.join(e.get('secured_party') or []) or 'not named'}; "
                f"vendee: {'; '.join(e.get('debtor_side') or []) or 'not named'})"
            )
        release = (_release(e, r) if "as_of_rule" in r
                   else "found" if e["released"] else "none found")  # fmt: skip
        release += _payoff_note(e)
        lines.append(f"| {e['recorded_on']} | `{e['source_id']}:{e['instrument_uid']}` | "
                     f"{kind} | {_money(e.get('amount'))} | {release} | {assigned} | "
                     f"{held} |")  # fmt: skip
    linked = [(e, c) for e in r["encumbrances"] for c in e.get("linked_cases") or []]
    if linked:
        lines += ["", "Court cases tied to these documents (by the case number the index "
                  "prints, or named by the court as its lien instrument):", ""]  # fmt: skip
        lines += [f"- `{e['source_id']}:{e['instrument_uid']}`: case `{c['case_ref']}` "
                  f"{c.get('case_number') or ''} ({c['link']}, `{c['link_ref']}`)"
                  + "".join(_court_land_text(f) for f in c.get("court_land") or [])
                  for e, c in linked]  # fmt: skip
    on = r.get("stack_on_as_of")
    if on:
        m = on["mortgages_open"]
        lines += ["", f"On {r['as_of']}: value {_money(on['value'])} "
                  f"{on['value_basis'] or ''} (tax year {on['value_tax_year'] or 'none loaded'}); "
                  f"{len(m['refs'])} mortgages open "
                  f"({', '.join(f'`{x}`' for x in m['refs']) or 'none'}), "
                  f"{_money(m['principal_known'])} principal stated, "
                  f"{m['without_amount']} without an amount; owners by name "
                  f"{on['owners_of_record']} ({on['owners_basis'] or 'none loaded'}). The "
                  "Parcel table shows the latest value loaded."]  # fmt: skip
    lines += ["", "## Judgments against holders' names (leads)", "",
              "| Holder | Judgment | Dated | Period of holding |", "|---|---|---|---|"]  # fmt: skip
    for j in r["judgments_by_holder"]:
        lines.append(f"| {j['holder']} | `{j['judgment_ref']}` | {j['dated']} | {j['period']} |")
    lines += ["", "## Tax delinquency", ""]
    lines += [f"- {t.get('source_id')}: {t.get('certificate_no') or ''} "
              f"{t.get('status_raw') or ''} (observed {t.get('observed_on')})"
              for t in r["tax_delinquency"]] or ["- none listed"]  # fmt: skip
    if "suits_pending" in r:
        lines += _as_of_sections(r)
    lines += ["", "## Gaps", ""] + [f"- {g}" for g in r["gaps"]]
    dates = r.get("data_dates") or {}
    return "\n".join(freshness.annotate(x, dates) for x in lines) + "\n"


def _court_land_text(f: dict[str, Any]) -> str:
    """'; judgment X satisfied in court 2025-01-10, recorded 2025-02-01; renewed in court
    2025-05-01, recorded none loaded' for one court_land entry (search.court_land_facts)."""
    out = f"; judgment `{f['judgment_ref']}`"
    sat, ren = f.get("satisfaction"), f.get("renewals")
    if sat:
        out += (f" satisfied in court {sat.get('court_satisfied_on') or 'none loaded'}, "
                f"recorded {sat.get('land_satisfied_on') or 'none loaded'}")  # fmt: skip
    if ren:
        out += (
            f"{',' if sat else ''} renewed in court "
            f"{', '.join(ren.get('court_renewal_dates') or []) or 'none loaded'}, "
            f"recorded {', '.join(ren.get('land_renewal_dates') or []) or 'none loaded'}"
        )
    return out


PAYOFF_NOTES = {
    "released_parties": "paid, by matching parties",
    "likely_paid": "still counted open; a payoff by the same borrower probably pays it",
    "recent_loan": "still counted open; a payoff soon after it more likely pays an older loan",
    "one_of_n": "still counted open; payoffs pay some of these mortgages, which ones is unknown",
    "date_unknown": "still counted open; paid by one of several payoffs, some recorded later",
}


def _payoff_note(e: dict[str, Any]) -> str:
    """' (paid, by matching parties)' or why a payoff that cites nothing leaves it open."""
    note = PAYOFF_NOTES.get((e.get("release_link") or {}).get("status", ""))
    return f" ({note})" if note else ""


def _release(e: dict[str, Any], r: dict[str, Any]) -> str:
    """The release column of an as-of report: a release counted on the date, one recorded
    after it, one with no recording date (not counted), or none."""
    if e["released"]:
        link = e.get("release_link") or {}
        if link.get("release_uid") is None and link.get("last_on"):  # one of several payoffs
            return f"recorded by {link['last_on']}"
        return f"recorded {e.get('release_recorded_on')}"
    if e.get("release_recorded_on"):
        return f"recorded {e['release_recorded_on']}, after {r['as_of']}"
    if e.get("release_without_date"):
        return "release with no recording date loaded (not counted)"
    return "none found"


def _as_of_sections(r: dict[str, Any]) -> list[str]:
    """Suits pending on the as-of date and funds preserved by it, as Markdown."""
    sp, pf = r["suits_pending"], r["preserved_funds"]
    lines = ["", f"## Suits pending on {r['as_of']}", "", f"Rule: {sp['rule']}.", ""]
    lines += [f"- Lis pendens `{x['ref']}` recorded {x['recorded_on']}"
              + (f" (release recorded {x['release_recorded_on']})"
                 if x.get("release_recorded_on") else "")
              for x in sp["lis_pendens"]] or ["- No lis pendens open on the parcel"]  # fmt: skip
    lines += ["", "Court cases naming a holder's exact name in an obligor role (leads, not "
              "identity):", "", "| Case | Number | Type | Filed | Closed | Status | Holder | "
              "Role |", "|---|---|---|---|---|---|---|---|"]  # fmt: skip
    lines += [f"| `{c['ref']}` | {c.get('case_number') or ''} | {c.get('case_type') or ''} | "
              f"{c['filed_on']} | {c.get('closed_on') or ''} | {c.get('status') or ''} | "
              f"{c['holder']} | {c['role']} |"
              for c in sp["court_cases_by_holder_name"]]  # fmt: skip
    lines += ["", f"## Funds preserved by {r['as_of']}", ""]
    lines += [f"- Surplus list `{x['ref']}` {x.get('doc_type_raw') or ''} dated "
              f"{x['recorded_on']}: {_money(x.get('amount'))}"
              for x in pf["surplus_lists"]] or ["- No surplus list row on the parcel"]  # fmt: skip
    lines += [f"- Garnishment answer in `{g['case_ref']}` entry {g['entry_no']} "
              f"({g['entry_date']}, {g['event']}): {g['text']}"
              for g in pf["garnishment_answers"]]  # fmt: skip
    lines += ["", "Not loaded:", ""] + [f"- {x}" for x in pf["not_loaded"]]
    return lines


def write(r: dict[str, Any], out: Path = OUT) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    stem = r["parcel_uid"] + ("" if r["as_of"] == _today().isoformat() else f"_{r['as_of']}")
    (out / f"{stem}.json").write_text(json.dumps(r, indent=1, default=str))
    md = out / f"{stem}.md"
    md.write_text(markdown(r))
    return md


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("parcel")
    ap.add_argument("--as-of", type=date.fromisoformat, help="YYYY-MM-DD (default today)")
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    r = report(connect(args.db, read_only=True), args.parcel, args.as_of)
    if r is None:
        print(f"{args.parcel}: not in the index", file=sys.stderr)
        return 1
    print(write(r, args.out))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
