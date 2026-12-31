"""The software's side of the accuracy audit (equity.audit): what the index, the title report
and the matcher's grades say about each case, read through the same functions the CLI and the
MCP tools use, and compared field by field with the expected answer worked out from the
public record.

    uv run python -m equity.audit_software run <cases.yaml> [--db data/search_index.duckdb]

Read-only. Every miss gets a tag: missing_data (the record is not loaded or not linked),
wrong_match (the software ties the wrong person or parcel), or wrong_rule (the data is there
and a rule reads it wrongly). A cause names what the comparison found, so equal causes can be
counted into a ranked list of leaks. Where the comparison needs a legal rule no one has
approved, the case carries a `question`.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity import title_report
from equity.audit import load, save, words
from equity.mortgage_search import address_macros
from equity.schema.ids import stable_id
from equity.search import grade_pair
from equity.search_index import DEFAULT_DB, connect

NYC_PARCEL = {"1": ("36061", "620100"), "2": ("36005", "600100"), "3": ("36047", "610100"),
              "4": ("36081", "630100"), "5": ("36085", "640100")}  # fmt: skip


def nyc_parcel_uid(bbl: str) -> str:
    boro, block, lot = bbl.split("-")
    fips, swis = NYC_PARCEL[boro]
    return f"{fips}-{swis}{boro}{int(block):05d}{int(lot):04d}"


def phl_parcel_uid(opa: str) -> str:
    return f"42101-{opa}"


def _doc_id(uid: str | None) -> str:
    """The source's own document number at the end of an instrument_uid."""
    return str(uid or "").rsplit(":", 1)[-1]


def _name_sets(names: list[str]) -> set[str]:
    return {words(n) for n in names if words(n)}


def _encumbrance(e: Mapping[str, Any]) -> dict[str, Any]:
    return {"uid": e.get("instrument_uid"), "source_id": e.get("source_id"),
            "doc_type": e.get("doc_type"), "raw": e.get("doc_type_raw"),
            "recorded_on": str(e.get("recorded_on")), "released": bool(e.get("released")),
            "release_status": e.get("release_status"),
            "holder": e.get("holder_of_record")}  # fmt: skip


def verdict(misses: list[tuple[str, str]], checks: Mapping[str, Any] | None = None,
            unknown: tuple[str, str] | None = None,
            question: str | None = None) -> dict[str, Any]:  # fmt: skip
    """One case's result from every miss found (not only the first): `misses` lists them all,
    and `tag` / `cause` repeat the first. With no miss, `unknown` (outcome, cause) records an
    answer the software does not give: `unknown` when it says so and the data it holds cannot
    tell, `unknown_had_data` when the data it holds would have told. Otherwise a match."""
    out: dict[str, Any] = {"question": question} if question else {}
    if checks is not None:
        out["checks"] = dict(checks)
    if misses:
        out.update(outcome="miss", tag=misses[0][0], cause=misses[0][1],
                   misses=[{"tag": t, "cause": c} for t, c in misses])  # fmt: skip
    elif unknown:
        out.update(outcome=unknown[0], cause=unknown[1])
    else:
        out["outcome"] = "match"
    return out


def software_stack(con: duckdb.DuckDBPyConnection, parcel_uid: str) -> dict[str, Any]:
    """The parcel's encumbrances as the title report lists them (it takes them from
    forensic.priority_stack, as here), without the report's owner and judgment reads."""
    from equity.forensic import priority_stack

    found = con.execute("SELECT 1 FROM parcels WHERE parcel_uid = ? LIMIT 1",
                        [parcel_uid]).fetchone()  # fmt: skip
    if not found:
        return {"parcel_uid": parcel_uid, "parcel_found": False}
    stack = priority_stack(con, parcel_uid)
    docs = con.execute("SELECT DISTINCT instrument_uid FROM instrument_parcels "
                       "WHERE parcel_uid = ?", [parcel_uid]).fetchall()  # fmt: skip
    return {"parcel_uid": parcel_uid, "parcel_found": True,
            "encumbrances": [_encumbrance(e) for e in stack.get("encumbrances") or []],
            "doc_ids": sorted({_doc_id(str(d[0])) for d in docs})}  # fmt: skip


def software_parcel(con: duckdb.DuckDBPyConnection, parcel_uid: str) -> dict[str, Any]:
    rep = title_report.report(con, parcel_uid)
    if rep is None:
        return {"parcel_uid": parcel_uid, "parcel_found": False}
    chain = rep.get("chain") or []
    vest = rep.get("vesting") or {}
    chain_now = vest.get("chain_on_as_of") or []
    on = {_doc_id(str(d.get("ref"))): str(d.get("recorded_on"))[:10] for d in chain}
    gap = "deed_grantor_not_prior_grantee"
    gaps = [f for f in rep.get("chain_facts") or [] if f.get("fact") == gap and f.get("value_bool")]
    return {
        "parcel_uid": parcel_uid,
        "parcel_found": True,
        "roll_owners": sorted({str(o.get("raw_name")) for o in vest.get("owners_of_record", [])
                               if o.get("raw_name")}),
        "chain_owners": sorted({str(n.get("raw_name") if isinstance(n, Mapping) else n)
                                for n in chain_now}),
        "deeds": [{"ref": d.get("ref"), "recorded_on": str(d.get("recorded_on")),
                   "grantees": d.get("grantees"), "doc_type_raw": d.get("doc_type_raw")}
                  for d in chain],
        "encumbrances": [_encumbrance(e) for e in rep.get("encumbrances") or []],
        "tax_delinquency": len(rep.get("tax_delinquency") or []),
        "chain_gap_dates": sorted(on.get(str(f.get("subject_id")), "") for f in gaps),
        "chain_gap_refs": sorted(str(f.get("subject_id")) for f in gaps),
        "values": [{k: (float(v) if k in ("appraised_total", "assessed_value") and v is not None
                        else v) for k, v in r.items()
                    if k in ("source_id", "tax_year", "appraised_total", "assessed_value",
                             "homestead")} for r in rep.get("parcel") or []],
        "gaps": rep.get("gaps") or [],
        "doc_ids": sorted({_doc_id(str(d[0])) for d in con.execute(
            "SELECT DISTINCT instrument_uid FROM instrument_parcels WHERE parcel_uid = ?",
            [parcel_uid]).fetchall()}),
    }  # fmt: skip


def _enc_by_doc(sw: Mapping[str, Any], doc_types: set[str]) -> dict[str, dict[str, Any]]:
    return {_doc_id(e["uid"]): e for e in sw.get("encumbrances", [])
            if e.get("doc_type") in doc_types}  # fmt: skip


def compare_title(exp: Mapping[str, Any], sw: Mapping[str, Any], city: str) -> dict[str, Any]:
    """Owners by the latest deed, open mortgages and open federal liens."""
    if not sw.get("parcel_found"):
        return {
            "outcome": "miss",
            "tag": "missing_data",
            "cause": f"{city}: parcel not in index",
            "checks": {},
        }
    checks: dict[str, Any] = {}
    misses: list[tuple[str, str]] = []
    want = _name_sets(exp.get("owners") or [])
    have = _name_sets(sw.get("chain_owners") or [])
    roll = _name_sets(sw.get("roll_owners") or [])
    last = str(exp.get("last_deed") or "")
    sw_deeds = {_doc_id(d["ref"]) for d in sw.get("deeds", [])}
    if not want:
        checks["owners"] = "unverifiable: no deed in the public record"
    elif want == have:
        checks["owners"] = "match (deed chain)"
    elif last and last not in sw_deeds:
        checks["owners"] = "miss: latest deed not in the software's chain"
        dt = str(exp.get("last_deed_type") or "")
        misses.append(
            (
                "missing_data"
                if not dt
                else "wrong_rule"
                if dt == "DEED LAND BANK"
                else "missing_data",
                f"{city}: latest deed not in chain" + (f" ({dt})" if dt else ""),
            )
        )
    elif not have:
        checks["owners"] = "miss: chain names no current owner"
        misses.append(("wrong_rule", f"{city}: deed loaded but chain names no owner"))
    else:
        checks["owners"] = "miss: chain owners differ from the latest deed's grantees"
        misses.append(("wrong_rule", f"{city}: chain owners differ from latest deed"))
    checks["roll_matches_deed"] = bool(want) and want == roll
    # mortgages
    sw_m = _enc_by_doc(sw, {"MORTGAGE"})
    mism = {
        "shown_open_but_satisfied": 0,
        "shown_released_but_open": 0,
        "not_loaded": 0,
        "match": 0,
        "unverifiable": 0,
        "unknown": 0,
        "unknown_had_data": 0,
    }
    for m in exp.get("mortgages") or []:
        st = m.get("status")
        e = sw_m.get(str(m.get("document_id")))
        if st in ("not_shown", "unclear"):
            mism["unverifiable"] += 1
        elif e is None:
            mism["not_loaded"] += 1
        elif st in ("satisfied", "satisfied_by_name") and not e["released"]:
            if e.get("release_status") == "source_links_no_releases":
                # the software says its source links no release: unknown, not wrong
                held = str(m.get("satisfied_by") or "") in set(sw.get("doc_ids") or [])
                mism["unknown_had_data" if held else "unknown"] += 1
            else:
                mism["shown_open_but_satisfied"] += 1
        elif st == "open" and e["released"]:
            mism["shown_released_but_open"] += 1
        else:
            mism["match"] += 1
    checks["mortgages"] = mism
    if mism["shown_open_but_satisfied"]:
        misses.append(
            (
                "missing_data" if city == "PHL" else "wrong_rule",
                f"{city}: satisfied mortgage shown open",
            )
        )
    if mism["shown_released_but_open"]:
        misses.append(("wrong_rule", f"{city}: open mortgage shown released"))
    if mism["not_loaded"]:
        misses.append(("missing_data", f"{city}: mortgage not loaded on parcel"))
    # federal liens (NYC)
    sw_f = _enc_by_doc(sw, {"TAX_LIEN_FEDERAL", "STATUTORY_LIEN"})
    for f in exp.get("federal_liens") or []:
        e = sw_f.get(str(f.get("document_id")))
        if e is None:
            misses.append(("missing_data", f"{city}: federal lien not on parcel"))
        elif (f["status"] == "open") == e["released"]:
            misses.append(("wrong_rule", f"{city}: federal lien status differs"))
    # sold tax liens (NYC TLS certificates) the records show open
    sw_any = {_doc_id(str(e["uid"])) for e in sw.get("encumbrances", []) if not e["released"]}
    tls_open = [t for t in exp.get("tax_lien_certificates") or [] if t.get("status") == "open"]
    checks["tls_open"] = len(tls_open)
    if any(str(t.get("document_id")) not in sw_any for t in tls_open):
        misses.append(("wrong_rule", f"{city}: open sold tax lien (TLS) not in the report: "
                       "the document code is mapped to OTHER"))  # fmt: skip
    unknown = None
    if mism["unknown_had_data"] or mism["unknown"]:
        unknown = ("unknown_had_data" if mism["unknown_had_data"] else "unknown",
                   f"{city}: satisfied mortgage shown open, the software saying its source "
                   "links no release")  # fmt: skip
    return verdict(misses, checks, unknown)


def _rows(con: duckdb.DuckDBPyConnection, sql: str, params: list[Any]) -> list[dict[str, Any]]:
    cur = con.execute(sql, params)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def software_instrument(con: duckdb.DuckDBPyConnection, uid: str) -> dict[str, Any]:
    """One debt record as the index holds it: found, amount, released, its debtor parties,
    the parcels it is recorded against."""
    rows = _rows(con, "SELECT source_id, instrument_uid, doc_type, doc_type_raw, recorded_on, "
                 "amount FROM instruments WHERE instrument_uid = ?", [uid])  # fmt: skip
    if not rows:
        return {"uid": uid, "found": False}
    r = rows[0]
    rel = _rows(con, "SELECT ref_type FROM instrument_refs WHERE to_uid = ? AND ref_type IN "
                "('releases', 'satisfies_judgment')", [uid])  # fmt: skip
    parties = _rows(con, "SELECT ip.source_id, ip.party_id, ip.role, n.raw_name, n.name_key "
                    "FROM instrument_parties ip JOIN names n USING (source_id, party_id) "
                    "WHERE ip.instrument_uid = ?", [uid])  # fmt: skip
    parcels = [
        x["parcel_uid"]
        for x in _rows(
            con, "SELECT parcel_uid FROM instrument_parcels WHERE instrument_uid = ?", [uid]
        )
    ]
    return {"uid": uid, "found": True, "source_id": r["source_id"], "doc_type": r["doc_type"],
            "raw": r["doc_type_raw"], "recorded_on": str(r["recorded_on"]),
            "amount": None if r["amount"] is None else float(r["amount"]),
            "released": bool(rel) or str(r["doc_type_raw"] or "").endswith("(satisfied)"),
            "debtors": [{"ref": f"{x['source_id']}:{x['party_id']}", "name": x["raw_name"],
                         "name_key": x["name_key"]} for x in parties
                        if x["role"] in ("debtor", "borrower", "grantor")],
            "parcels": parcels}  # fmt: skip


def software_claims(
    con: duckdb.DuckDBPyConnection, debtor_ref: str, name_key: str, state: str
) -> dict[str, Any]:
    """The parcels the software ties to one debtor record: the owner records of the same name
    in the state (the leads table's candidates), each graded by grade_pair."""
    lead = _rows(con, "SELECT lead_id, grade, owner_refs FROM leads WHERE name_key = ? AND "
                 "state = ?", [name_key, state])  # fmt: skip
    if not lead:
        return {"lead": False, "claims": []}
    claims = []
    for ref in list(lead[0]["owner_refs"] or [])[:40]:
        g = grade_pair(con, debtor_ref, ref)
        src, _, pid = ref.partition(":")
        owned = [
            x["parcel_uid"]
            for x in _rows(
                con,
                "SELECT parcel_uid FROM owners WHERE source_id = ? AND party_id = ?",
                [src, pid],
            )
        ]
        claims.append(
            {"owner_ref": ref, "grade": g.get("grade"), "rule": g.get("rule"), "parcels": owned}
        )
    return {"lead": True, "lead_grade": lead[0]["grade"], "claims": claims}


def _claimed_parcels(claims: Mapping[str, Any], grades: tuple[str, ...] = ("A", "B")) -> set[str]:
    return {p for c in claims.get("claims", []) if c["grade"] in grades for p in c["parcels"]}


def compare_judgment(
    exp: Mapping[str, Any], sw: Mapping[str, Any], parcels: set[str], claimed: set[str], what: str
) -> dict[str, Any]:
    if not sw.get("found"):
        return {"outcome": "miss", "tag": "missing_data", "cause": f"{what}: record not loaded"}
    misses: list[tuple[str, str]] = []
    st = exp.get("status")
    if st in ("satisfied", "paid") and not sw["released"] and what != "OATH judgment":
        misses.append(("wrong_rule", f"{what}: satisfied but shown open"))
    if st == "open" and sw["released"]:
        misses.append(("wrong_rule", f"{what}: open but shown released"))
    if st in ("vacated", "expired") and not sw["released"]:
        misses.append(("wrong_rule", f"{what}: {st} but shown open (date not read)"))
    if st in ("paid", "written_off") and what == "OATH judgment" and (sw.get("amount") or 0) > 0:
        # amount is the balance_due of the loaded copy: a balance there means that copy
        # predates the payment (the source gives no payment date)
        misses.append(
            (
                "missing_data",
                f"{what}: {st} now, but the loaded copy still shows a "
                "balance (it predates the payment)",
            )
        )
    if exp.get("owns") is True and not (parcels & claimed):
        misses.append(("missing_data", f"{what}: debtor's own parcel not tied (A/B)"))
    wrong = claimed - parcels if exp.get("owns") is not None else set()
    rules = {p: c.get("rule") for lead in sw.get("claims") or [] for c in lead.get("claims") or []
             for p in c.get("parcels") or []}  # fmt: skip
    question = None
    if wrong and all(rules.get(p) == "lien_names_parcel" for p in wrong):
        misses.append(("wrong_rule", f"{what}: the lot the record names is taken as the "
                       "debtor's parcel (grade A, lien_names_parcel); the records show the "
                       "debtor does not own it"))  # fmt: skip
        if what == "OATH judgment":
            question = (
                "Does an OATH judgment's violation lot count as a debt recorded against "
                "the parcel (grade A) when the respondent is not the lot's owner?"
            )
    elif wrong:
        misses.append(("wrong_match", f"{what}: A/B tie to a parcel the record does not support"))
    checks = {
        "status_expected": st,
        "software_released": sw.get("released"),
        "owns_expected": exp.get("owns"),
        "claimed_ab": sorted(claimed)[:10],
        "expected_parcels": sorted(parcels),
    }
    return verdict(misses, checks, question=question)


def compare_mortgage(exp: Mapping[str, Any], sw: Mapping[str, Any], city: str) -> dict[str, Any]:
    """Status (satisfied or open) and holder after assignments, each checked. A satisfied
    mortgage the software shows open while saying its source links no release to any document
    (release_status source_links_no_releases) is an unknown, not a miss: `unknown_had_data`
    when the satisfying document is on the parcel in the index, else `unknown`."""
    if not sw.get("parcel_found"):
        return verdict([("missing_data", f"{city}: parcel not in index")])
    e = _enc_by_doc(sw, {"MORTGAGE"}).get(str(exp.get("document_id")))
    st = exp.get("status")
    if st in ("unclear", "not_shown"):
        return {"outcome": "unverifiable", "cause": f"{city}: the public record does not show it"}
    if e is None:
        return verdict([("missing_data", f"{city}: mortgage not on parcel")])
    checks = {
        "status_expected": st,
        "software_released": e["released"],
        "release_status": e.get("release_status"),
        "holder_expected": exp.get("holder"),
        "holder_software": e.get("holder"),
    }
    misses: list[tuple[str, str]] = []
    unknown: tuple[str, str] | None = None
    question = None
    if st in ("satisfied", "satisfied_by_name") and not e["released"]:
        if e.get("release_status") == "source_links_no_releases":
            held = str(exp.get("satisfied_by") or "") in set(sw.get("doc_ids") or [])
            unknown = ("unknown_had_data" if held else "unknown",
                       f"{city}: satisfied mortgage shown open, the software saying its source "
                       "links no release" + (" (the satisfaction is on the parcel)" if held
                                             else ""))  # fmt: skip
        else:
            cause = (
                "satisfaction cites no mortgage in the source"
                if city == "PHL"
                else "satisfaction cites it by CRFN / reel-page (not linked)"
                if not exp.get("consolidated_into")
                else "satisfaction cites the consolidation, not this mortgage"
            )
            misses.append(("missing_data" if city == "PHL" else "wrong_rule",
                           f"{city}: satisfied mortgage shown open: {cause}"))  # fmt: skip
        if city == "PHL":
            question = (
                "Philadelphia: may a satisfaction recorded on the parcel by the same lender, "
                "naming no mortgage, be taken as releasing the earlier mortgage?"
            )
    if st == "open" and e["released"]:
        misses.append(("wrong_rule", f"{city}: open mortgage shown released"))
    want = _name_sets(list(exp.get("holder") or []))
    have = _name_sets(
        [str(h.get("name") if isinstance(h, Mapping) else h) for h in (e.get("holder") or [])]
        if isinstance(e.get("holder"), list)
        else [str(e.get("holder") or "")]
    )
    if (
        exp.get("holder_from")
        and str(exp.get("holder_from")) != str(exp.get("document_id"))
        and want
        and want != have
    ):
        cites = exp.get("holder_from_cites") or []
        unlinked = bool(cites) and "doc_id" not in cites
        misses.append((
            "wrong_rule" if have or unlinked else "missing_data",
            f"{city}: holder after assignment differs"
            + (": latest assignment cites it by CRFN / reel-page (not linked)" if unlinked else ""),
        ))  # fmt: skip
    return verdict(misses, checks, unknown, question)


# The recorder whose documents the lien order truth is read from, per city; a lien the stack
# takes from another source (a tax lien sale list, a charges snapshot) is outside that truth.
RECORDERS = {"NYC": ("ny.nyc.acris.real", "ny.nyc.acris.personal"),
             "PHL": ("pa.philadelphia.rtt",)}  # fmt: skip
LIEN_SALE_NOTICES = "ny.nyc.tax_lien_sale"
# The dates of that list's notices on a lot (tax_sale_events): its debt has the first one only.
NOTICE_DAYS = f"{LIEN_SALE_NOTICES}:notices"


def compare_lien_order(exp: Mapping[str, Any], sw: Mapping[str, Any], city: str) -> dict[str, Any]:
    """Every difference: the order of what both list, open sold tax liens left out, other open
    encumbrances missing or shown released, and mortgages still listed that the records show
    satisfied. A mortgage the public record cannot settle (exp.cannot_know: recorded before
    ACRIS cross-references with no satisfaction found, or a payoff that fits several loans) is
    no miss when listed: if it is the only difference, the order cannot be known.

    A lien the stack takes from a source other than the recorder is outside the recorded truth
    and is never called a satisfied mortgage, nor is a recorded sold tax lien (TLS) a DTL
    discharged. More than one open NYC tax lien sale notice of one
    year on the lot is a miss: they are one unpaid tax, listed once per notice. Otherwise such
    liens leave the order unknown when they are the only difference."""
    if not sw.get("parcel_found"):
        return verdict([("missing_data", f"{city}: parcel not in index")])
    want = [str(x["document_id"]) for x in exp.get("order") or []]
    cannot = {str(x) for x in exp.get("cannot_know") or []}
    opn = [e for e in sw.get("encumbrances", []) if not e["released"]]
    have = [_doc_id(e["uid"]) for e in opn]
    unsettled = [d for d in have if d in cannot and d not in want]
    recorded = set(RECORDERS.get(city, ()))
    lien_types = ("MORTGAGE", "TAX_LIEN_FEDERAL", "TAX_LIEN_STATE")
    outside = [e for e in opn if e.get("source_id") and e["source_id"] not in recorded
               and e["doc_type"] in lien_types and _doc_id(e["uid"]) not in want]  # fmt: skip
    outside_ids = {_doc_id(e["uid"]) for e in outside}
    notices = [e for e in outside if e["source_id"] == LIEN_SALE_NOTICES]
    sales = {str(e.get("recorded_on"))[:4] for e in notices}  # a debt a year
    extra = [
        d
        for d in have
        if d not in want
        and d not in cannot
        and d not in outside_ids
        and any(_doc_id(e["uid"]) == d and e["doc_type"] in lien_types for e in opn)
    ]
    # a recorded sold tax lien the truth shows discharged (a DTL on the lot) is not a mortgage
    taxes = {_doc_id(e["uid"]) for e in opn if e["doc_type"] == "TAX_LIEN_STATE"}
    extra_tax = [d for d in extra if d in taxes]
    extra = [d for d in extra if d not in taxes]
    missing = [d for d in want if d not in have]
    common_w = [d for d in want if d in have]
    common_h = [d for d in have if d in want]
    checks = {"expected_open": len(want), "software_open": len(have), "extra_open": len(extra),
              "extra_tax_liens": len(extra_tax),
              "missing": len(missing), "unsettled_listed": len(unsettled),
              "other_source_liens": len(outside), "lien_sale_notices": len(notices),
              "first_expected": want[:1], "first_software": have[:1]}  # fmt: skip
    misses: list[tuple[str, str]] = []
    question = None
    if common_w != common_h:
        misses.append(("wrong_rule", f"{city}: order differs"))
    kinds = {str(x["document_id"]): str(x.get("kind")) for x in exp.get("order") or []}
    tls = [d for d in missing if kinds.get(d) == "TLS"]
    if tls:
        misses.append(("wrong_rule", f"{city}: open sold tax lien (TLS certificate) not in the "
                       "stack: the document code is mapped to OTHER"))  # fmt: skip
        question = (
            "Where does a sold NYC tax lien (TLS certificate) rank against mortgages "
            "recorded before it (rules.yaml priority.property_tax_first is unset)?"
        )
    if len(tls) < len(missing):
        misses.append(("missing_data", f"{city}: open encumbrance missing or shown released"))
    if extra:
        misses.append((
            "wrong_rule",
            f"{city}: a mortgage the records show satisfied is still in the stack "
            + ("(the satisfaction names no mortgage)" if city == "PHL"
               else "(its satisfaction or consolidation is not linked)"),
        ))  # fmt: skip
    if extra_tax:
        misses.append(("wrong_rule", f"{city}: a sold tax lien the records show discharged on "
                       "this lot (a DTL) is still in the stack"))  # fmt: skip
    if len(notices) > len(sales):
        misses.append(("wrong_rule", f"{city}: one unpaid tax is listed as an open lien once per "
                       "tax lien sale notice (90/60/30/10-day, final), and nothing closes "
                       "them"))  # fmt: skip
    if not misses and outside:
        return {
            "outcome": "unverifiable",
            "checks": checks,
            "cause": f"{city}: the stack lists liens from outside the recorded documents (a tax "
            "lien sale notice, a charges snapshot), which the recorded record cannot settle",
        }
    if not misses and unsettled:
        return {
            "outcome": "unverifiable",
            "checks": checks,
            "cause": f"{city}: the stack lists mortgages the public record cannot settle",
        }
    return verdict(misses, checks, question=question)


BK_SOURCES = ("us.courtlistener.bankruptcy_dockets", "us.nysb.rss", "us.nynb.rss", "us.nywb.rss",
              "us.paeb.rss", "us.pawb.rss")  # fmt: skip


def bk_case_uid(court: str, docket_number: str) -> str:
    """The index's case uid: court, office (0 when the number names none), yy-bk-number."""
    parts = docket_number.split("-")
    office, yy, num = parts[-3:] if len(parts) >= 3 else ["0", *parts[-2:]]
    return f"{court}:{office}:{yy}-bk-{num}"


def software_bankruptcy(con: duckdb.DuckDBPyConnection, court: str, docket: str) -> dict[str, Any]:
    """The case as the index holds it (cases), with the outcome dates it states, if any
    (bankruptcies: dismissed_on, discharge_on)."""
    uid = bk_case_uid(court, docket)
    rows = _rows(con, "SELECT * FROM cases WHERE case_uid = ?", [uid])
    if not rows:
        return {"case_uid": uid, "found": False}
    r = rows[0]
    bk = _rows(con, "SELECT dismissed_on, discharge_on FROM bankruptcies WHERE case_uid = ? "
               "ORDER BY ALL LIMIT 1", [uid])  # fmt: skip
    b = bk[0] if bk else {}
    return {
        "case_uid": uid,
        "found": True,
        "source_id": r.get("source_id"),
        "filed_on": str(r.get("filed_on")),
        "closed_on": str(r.get("closed_on")),
        "status": r.get("status"),
        "case_type": r.get("case_type"),
        "dismissed_on": None if b.get("dismissed_on") is None else str(b["dismissed_on"]),
        "discharge_on": None if b.get("discharge_on") is None else str(b["discharge_on"]),
    }


def compare_bankruptcy(exp: Mapping[str, Any], sw: Mapping[str, Any]) -> dict[str, Any]:
    """Filed date, open or closed, and the outcome. A dismissal passes when the software states
    it (a dismissal date, or a status naming it), is a miss when the software states a
    discharge instead, and is an `unknown` when the software states no outcome. A closed case
    whose record gives no dismissal: its discharge cannot be known from the record."""
    if not sw.get("found"):
        return verdict([("missing_data", "bankruptcy case not loaded")])
    misses: list[tuple[str, str]] = []
    unknown: tuple[str, str] | None = None
    if str(exp.get("filed")) != str(sw.get("filed_on"))[:10]:
        misses.append(("wrong_rule", "filed date differs"))
    term = exp.get("terminated")
    if bool(term) != (str(sw.get("closed_on")) not in ("None", "")):
        misses.append(("missing_data", "terminated date differs (open vs closed)"))
    status = str(sw.get("status") or "").lower()
    says_dismissed = bool(sw.get("dismissed_on")) or "dismiss" in status
    says_discharged = bool(sw.get("discharge_on")) or "discharg" in status
    if exp.get("date_debtor_dismissed"):
        if says_discharged and not says_dismissed:
            misses.append(("wrong_rule", "dismissed case shown as discharged"))
        elif not says_dismissed:
            unknown = ("unknown", "dismissed case shown only as closed: the software states no "
                       "outcome")  # fmt: skip
    checks = {
        "expected": {
            k: exp.get(k) for k in ("filed", "terminated", "chapter", "date_debtor_dismissed")
        },
        "software": {k: sw.get(k) for k in ("filed_on", "closed_on", "status", "dismissed_on",
                                            "discharge_on")},
    }  # fmt: skip
    if (not misses and not unknown and exp.get("chapter") and term
            and not exp.get("date_debtor_dismissed")):  # fmt: skip
        return {
            "outcome": "unverifiable",
            "checks": checks,
            "cause": "discharge not knowable: closed case, the record gives no outcome",
        }
    return verdict(misses, checks, unknown)


def _all_words(names: list[str]) -> str:
    return words(" ".join(names))


def _roll_names(text: str | None) -> str:
    """An Ohio roll or transfer owner as printed: owners joined by " J/S " (joint with right of
    survivorship), compared as the words of the names without the joint marker."""
    return _all_words(re.split(r"\s+J/S\s+", str(text or "")))


def compare_county_roll(exp: Mapping[str, Any], sw: Mapping[str, Any]) -> dict[str, Any]:
    """A parcel against its county Auditor's own files (tax roll and transfer history): the
    owner of record, the latest transfer in the chain, the market value and its tax year, the
    homestead flag, and whether taxes are delinquent. A foreclosure step the roll prints is
    shown, not scored (the software holds none: see the foreclosure_stage kind)."""
    if not sw.get("parcel_found"):
        return verdict([("missing_data", "OH: parcel not in index")])
    misses: list[tuple[str, str]] = []
    checks: dict[str, Any] = {}
    roll = _all_words(list(sw.get("roll_owners") or []))
    checks["roll_owner"] = roll == _roll_names(exp.get("roll_owner"))
    if not checks["roll_owner"]:
        misses.append(("wrong_rule", "OH: owner of record differs from the roll"))
    t = exp.get("last_transfer")
    if t:
        dates = {str(d.get("recorded_on"))[:10] for d in sw.get("deeds") or []}
        chain = _all_words(list(sw.get("chain_owners") or []))
        checks["transfer_in_chain"] = t["date"] in dates
        checks["chain_owner"] = chain == _roll_names(t["to"])
        if not checks["transfer_in_chain"]:
            misses.append(("missing_data", "OH: latest transfer not in the chain"))
        elif not checks["chain_owner"]:
            misses.append(("wrong_rule", "OH: chain owner differs from the latest transfer"))
    vals = [v for v in sw.get("values") or [] if v.get("appraised_total") is not None]
    if exp.get("market_value") is not None:
        got = vals[0]["appraised_total"] if vals else None
        checks["value"] = {"expected": exp["market_value"], "software": got}
        if got is None:
            misses.append(("missing_data", "OH: market value not loaded"))
        elif abs(float(got) - float(exp["market_value"])) > 0.5:
            misses.append(("wrong_rule", "OH: market value differs from the roll"))
    hs = str(exp.get("homestead") or "").upper() in ("Y", "YES", "1", "TRUE")
    sw_hs = any(bool(v.get("homestead")) for v in sw.get("values") or [])
    checks["homestead"] = {"expected": hs, "software": sw_hs}
    if hs != sw_hs:
        misses.append(("wrong_rule", "OH: homestead flag differs from the roll"))
    late = float(exp.get("delinquent") or 0) > 0
    # the delinquent list is loaded as an open state tax lien on the parcel (lien stack); a
    # tax-delinquency snapshot source fills the report's tax_delinquency instead
    sw_late = bool(sw.get("tax_delinquency")) or any(
        e.get("doc_type") == "TAX_LIEN_STATE" and not e.get("released")
        for e in sw.get("encumbrances") or []
    )
    checks["delinquent"] = {"expected": late, "software": sw_late}
    if late != sw_late:
        misses.append(("missing_data" if late else "wrong_rule",
                       "OH: delinquent taxes "
                       + ("not shown" if late else "shown, roll has none")))  # fmt: skip
    checks["foreclosure_step"] = exp.get("foreclosure_step")
    question = None
    if sw_late and not late:
        question = ("Trumbull: the delinquent list's total for a parcel can be the year's unpaid "
                    "tax while the roll shows nothing past due. Is a current-year unpaid half a "
                    "delinquent tax lien?")  # fmt: skip
    return verdict(misses, checks, question=question)


def compare_chain_gaps(exp: Mapping[str, Any], sw: Mapping[str, Any]) -> dict[str, Any]:
    """Gaps in the chain of title: transfers whose grantors share no name with the previous
    transfer's grantees, as the county's transfer file shows them, against the software's
    deed_grantor_not_prior_grantee facts. Compared by count, and by date when the software's
    facts carry one."""
    if not sw.get("parcel_found"):
        return verdict([("missing_data", "OH: parcel not in index")])
    want = list(exp.get("gap_dates") or [])
    refs = list(sw.get("chain_gap_refs") or [])
    have = [d for d in sw.get("chain_gap_dates") or [] if d]
    checks = {"expected_gaps": len(want), "software_gaps": len(refs), "deeds": len(sw.get("deeds")
              or []), "transfers": exp.get("transfers")}  # fmt: skip
    if len(refs) == len(want) and (not have or sorted(have) == sorted(want)):
        return verdict([], checks)
    if len(refs) < len(want):
        loaded = len(sw.get("deeds") or []) >= int(exp.get("transfers") or 0)
        return verdict([("wrong_rule" if loaded else "missing_data", "OH: chain gap not shown")],
                       checks)  # fmt: skip
    return verdict([("wrong_rule", "OH: chain gap shown where the transfers connect")], checks)


CURRENT_DAYS = 45  # newest record within this many days of the publisher's last update


def software_currency(con: duckdb.DuckDBPyConnection, source_id: str) -> dict[str, Any]:
    """How current the index is for one source: its newest dated record (recorded_on), and
    when the source was indexed."""
    r = con.execute("SELECT max(recorded_on), count(*) FROM instruments WHERE source_id = ?",
                    [source_id]).fetchone()  # fmt: skip
    ix = con.execute("SELECT indexed_at FROM sources WHERE source_id = ?", [source_id]).fetchone()
    return {"newest_record": None if not r or r[0] is None else str(r[0]),
            "records": int(r[1]) if r else 0,
            "indexed_at": None if not ix else str(ix[0])[:10]}  # fmt: skip


def compare_currency(exp: Mapping[str, Any], sw: Mapping[str, Any]) -> dict[str, Any]:
    """The publisher's last update (its catalog metadata) against the newest record the index
    holds from it: right within CURRENT_DAYS, else behind by the days between."""
    from datetime import date

    pub, new = exp.get("rows_updated"), sw.get("newest_record")
    checks = {"publisher_updated": pub, "newest_record": new, "indexed_at": sw.get("indexed_at")}
    if not pub:
        return {"outcome": "unverifiable", "checks": checks,
                "cause": "the publisher's catalog gives no update time"}  # fmt: skip
    if not new:
        return {"outcome": "unverifiable", "checks": checks,
                "cause": "the index holds no dated record from this source"}  # fmt: skip
    lag = (date.fromisoformat(pub[:10]) - date.fromisoformat(new[:10])).days
    checks["days_behind"] = lag
    if lag <= CURRENT_DAYS:
        return verdict([], checks)
    return verdict([("missing_data", f"more than {CURRENT_DAYS} days behind the publisher")],
                   checks)  # fmt: skip


def software_coverage(con: duckdb.DuckDBPyConnection, fips: str) -> dict[str, Any]:
    """Does the index hold recorded mortgages or releases in this county (recorder_counties:
    where senior debt can be known), and how many parcels."""
    rec = con.execute("SELECT 1 FROM recorder_counties WHERE fips = ?", [fips]).fetchone()
    n = con.execute("SELECT count(DISTINCT parcel_uid) FROM parcels WHERE left(parcel_uid, 5) "
                    "= ?", [fips]).fetchone()  # fmt: skip
    return {"fips": fips, "recorder_data": bool(rec), "parcels": int(n[0]) if n else 0}


def compare_coverage(exp: Mapping[str, Any], sw: Mapping[str, Any]) -> dict[str, Any]:
    """Do we have data here: the software must not claim recorded mortgages (so equity it could
    know) where the public record shows we hold none, nor miss them where we do."""
    want = exp.get("recorder_data")
    if want is None:
        return {"outcome": "unverifiable", "cause": "the record does not say"}
    checks = {"expected": want, "software": sw.get("recorder_data")}
    if bool(want) == bool(sw.get("recorder_data")):
        return verdict([], checks)
    return verdict([("wrong_rule" if sw.get("recorder_data") else "missing_data",
                     "county shown with recorded mortgages it does not have"
                     if sw.get("recorder_data") else
                     "county with recorded mortgages shown as having none")], checks)  # fmt: skip


def software_docs_on_parcel(
    con: duckdb.DuckDBPyConnection, puid: str, source_id: str
) -> list[dict[str, Any]]:
    return _rows(con, "SELECT i.instrument_uid, i.doc_type, i.doc_type_raw, i.recorded_on "
                 "FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid) "
                 "WHERE x.parcel_uid = ? AND x.source_id = ?", [puid, source_id])  # fmt: skip


def notice_days(con: duckdb.DuckDBPyConnection, puid: str, source_id: str) -> list[dict[str, Any]]:
    """The dates of a tax-sale list's notices on a parcel (none from an index without them)."""
    if not _rows(con, "SELECT 1 FROM duckdb_tables() WHERE table_name = 'tax_sale_events'", []):
        return []
    return _rows(con, "SELECT record_key, event_date, status_raw FROM tax_sale_events "
                 "WHERE parcel_uid = ? AND source_id = ? ORDER BY event_date, status_raw",
                 [puid, source_id])  # fmt: skip


def compare_tax_sale(
    case: Mapping[str, Any], sw: Mapping[str, Any], docs: Mapping[str, list[dict[str, Any]]]
) -> dict[str, Any]:
    exp, subj = case["expected"], case["subject"]
    if not sw.get("parcel_found"):
        return {"outcome": "miss", "tag": "missing_data", "cause": "parcel not in index"}
    if subj.get("opa"):  # Philadelphia sheriff's deed
        res = compare_title(exp, sw, "PHL")
        before = [
            m
            for m in exp.get("mortgages", [])
            if m["recorded"] < str(exp.get("last_deed_recorded")) and m["status"] == "open"
        ]
        shown = [
            m
            for m in before
            if (e := _enc_by_doc(sw, {"MORTGAGE"}).get(str(m["document_id"]))) and not e["released"]
        ]
        if shown:
            res["question"] = (
                "Do mortgages recorded before a Philadelphia sheriff's sale survive it? "
                f"{len(shown)} are still shown open after the sheriff's deed."
            )
        res.setdefault("checks", {})["premortgages_open_after_sale"] = len(shown)
        return res
    acris = {_doc_id(d["instrument_uid"]): d for d in docs.get("ny.nyc.acris.real", [])}
    listing = docs.get("ny.nyc.tax_lien_sale", [])
    checks: dict[str, Any] = {"lien_sale_rows_on_parcel": len(listing)}
    if case.get("stratum") == "final_sale_list_2025":
        month = str((subj.get("lien_sale") or {}).get("month"))
        days = [d["recorded_on"] for d in listing]
        days += [n["event_date"] for n in docs.get(NOTICE_DAYS, [])]
        hit = bool(listing) and any(str(d)[:7] == month[:7] for d in days)
        checks["final_sale_listing_found"] = hit
        if not hit:
            return {
                "outcome": "miss",
                "tag": "missing_data",
                "cause": "NYC lien sale listing not on parcel",
                "checks": checks,
            }
    misses: list[tuple[str, str]] = []
    for t in exp.get("tax_lien_certificates", []):
        d = acris.get(str(t["document_id"]))
        if d is None:
            misses.append(("missing_data", "sold tax lien certificate (TLS) not loaded"))
        elif t["status"] == "open" and d["doc_type"] not in ("TAX_LIEN_STATE", "STATUTORY_LIEN"):
            misses.append(
                (
                    "wrong_rule",
                    f"open sold tax lien (TLS) loaded as {d['doc_type']}: not in the lien stack",
                )
            )
    checks["tls_expected"] = len(exp.get("tax_lien_certificates", []))
    if not misses:
        return verdict(
            [],
            checks,
            question="Who is owed and by when after a NYC tax lien sale (the lien trust's "
            "foreclosure, any surplus)? No approved rule.",
        )
    return verdict(misses, checks)


def software_person(
    con: duckdb.DuckDBPyConnection, name: str, puid: str, state: str
) -> dict[str, Any]:
    """The debts the software ties to one owner: their owner record on the parcel (by name_key),
    and every debtor record of the same name in the state graded against it."""
    key_row = con.execute("SELECT name_key(?)", [name]).fetchone()
    key = str(key_row[0]) if key_row and key_row[0] else ""
    owners = _rows(con, "SELECT o.source_id, o.party_id FROM owners o JOIN names n "
                   "USING (source_id, party_id) WHERE o.parcel_uid = ? AND n.name_key = ?",
                   [puid, key])  # fmt: skip
    out: dict[str, Any] = {"name_key": key, "owner_records": len(owners), "debts": []}
    lead = _rows(con, "SELECT debtor_refs, debts, doc_types FROM leads WHERE name_key = ? AND "
                 "state = ?", [key, state])  # fmt: skip
    out["lead"] = bool(lead)
    if not lead:
        return out
    out["same_name_debts"] = lead[0]["debts"]
    for dref in list(lead[0]["debtor_refs"] or [])[:20]:
        best = None
        for o in owners:
            g = grade_pair(con, dref, f"{o['source_id']}:{o['party_id']}")
            if best is None or str(g.get("grade")) < str(best.get("grade")):
                best = g
        out["debts"].append(
            {
                "debtor_ref": dref,
                "grade": (best or {}).get("grade", "no_owner"),
                "rule": (best or {}).get("rule"),
            }
        )
    return out


def compare_clean(exp: Mapping[str, Any], sw: Mapping[str, Any]) -> dict[str, Any]:
    ab = [d for d in sw.get("debts", []) if d["grade"] in ("A", "B")]
    c = [d for d in sw.get("debts", []) if d["grade"] == "C"]
    checks = {
        "audit_found": len(exp.get("found", [])),
        "software_ab": len(ab),
        "software_c_name_only": len(c),
        "owner_records": sw.get("owner_records"),
    }
    if not exp.get("clean"):
        return {
            "outcome": "unverifiable",
            "cause": "the audit found a debt: not a clean case",
            "checks": checks,
        }
    if ab:
        return {
            "outcome": "miss",
            "tag": "wrong_match",
            "cause": "clean person tied to a debt (A/B)",
            "checks": checks,
            "review": "check each A/B debt by hand: a source the audit "
            "did not read may hold a real debt",
        }
    return {"outcome": "match", "checks": checks}


def compare_same_name(exp: Mapping[str, Any], g: Mapping[str, Any]) -> dict[str, Any]:
    """The software's grade for the pair against what the records show (CLAUDE.md: A same
    name and address, the owner's mailing or the parcel's property address; B same name and
    ZIP; C same name only)."""
    v, grade, basis = exp.get("verdict"), g.get("grade"), exp.get("basis")
    checks = {"verdict": v, "basis": basis, "grade": grade, "rule": g.get("rule")}
    ev = str(g.get("evidence"))
    if grade == "A" and g.get("rule") == "name_address" and v != "same_address":
        if "mailing" in ev and v in ("zip_only", "no_link"):
            return {
                "outcome": "unverifiable",
                "checks": checks,
                "cause": "A on the owner's roll mailing address: not in the free records read",
            }
        return {
            "outcome": "miss",
            "tag": "wrong_match",
            "checks": checks,
            "cause": "graded A (same address) where the records show no shared address",
        }
    if grade == "B" and v in ("no_link", "not_grantee") and "zip" in str(g.get("rule")):
        return {
            "outcome": "miss",
            "tag": "wrong_match",
            "checks": checks,
            "cause": "graded B (same ZIP) where the records show no shared ZIP",
        }
    if grade in ("C", "reject") and v == "same_address" and basis == "lot":
        return {
            "outcome": "miss",
            "tag": "wrong_rule",
            "checks": checks,
            "cause": "the debtor's address is the parcel's property address, graded "
            f"{grade}: name_address compares address ids, which differ for the same "
            "street (unit, city or house-number form)",
        }
    if grade in ("C", "reject") and v == "zip_only" and basis == "lot":
        return {
            "outcome": "miss",
            "tag": "wrong_rule",
            "checks": checks,
            "cause": f"the debtor's ZIP is the parcel's ZIP, graded {grade}: name_zip "
            "compares the owner's mailing ZIP only (NYC owner records carry none)",
        }
    if grade in ("C", "reject") and v in ("same_address", "zip_only"):
        return {
            "outcome": "miss",
            "tag": "wrong_rule",
            "checks": checks,
            "cause": f"the debtor's address or ZIP is the owner's own on a deed to the lot, "
            f"graded {grade}: deed party addresses are not compared",
            "question": "May the address an owner gave on their deed to the parcel count "
            "as the owner's mailing address for grades A and B?",
        }
    return {"outcome": "match", "checks": checks}


def software_llc(con: duckdb.DuckDBPyConnection, name: str) -> dict[str, Any]:
    from equity.forensic import org_records

    _parties, firms = org_records(con, name, "NY")
    rows = []
    for src, sos in firms:
        r = _rows(con, "SELECT name, org_form, status FROM businesses WHERE source_id = ? AND "
                  "sos_id = ?", [src, sos])  # fmt: skip
        roles = _rows(con, "SELECT n.raw_name, r.role, r.title FROM business_roles r JOIN names n "
                      "USING (source_id, party_id) WHERE r.source_id = ? AND r.sos_id = ?",
                      [src, sos])  # fmt: skip
        rows.append(
            {
                "source_id": src,
                "sos_id": sos,
                "name": r[0]["name"] if r else None,
                "roles": [x["raw_name"] for x in roles],
            }
        )
    return {"firms": rows}


def compare_llc(exp: Mapping[str, Any], sw: Mapping[str, Any], name: str) -> dict[str, Any]:
    want = set(exp.get("dos_ids") or [])
    ny = [f for f in sw.get("firms", []) if f["source_id"] == "ny.sos.business"]
    have = {str(f["sos_id"]) for f in ny}

    def alnum(x: str) -> str:
        return "".join(ch for ch in x.upper() if ch.isalnum())

    other = [f for f in ny if alnum(str(f["name"] or "")) != alnum(name)]
    checks = {
        "dos_ids_expected": sorted(want),
        "sos_ids_software": sorted(have),
        "other_entities_same_key": len(other),
    }
    if not exp.get("found_active"):
        if other:
            return {
                "outcome": "miss",
                "tag": "wrong_match",
                "checks": checks,
                "cause": "owner tied to a differently named entity (the name key drops the "
                "legal form and numerals like II) when no active entity has its name",
            }
        return {
            "outcome": "unverifiable",
            "checks": checks,
            "cause": "no active entity of that name (inactive ones are not in the free file)",
        }
    if not want <= have:
        spelled = {" ".join(str(x).upper().split()) for x in exp.get("names") or []}
        if spelled and " ".join(name.upper().split()) not in spelled:
            return {"outcome": "miss", "tag": "wrong_rule", "checks": checks,
                    "cause": "the active entity is not tied: its name differs from the "
                    "owner's only in punctuation or spacing, which the name key reads "
                    "differently"}  # fmt: skip
        return {
            "outcome": "miss",
            "tag": "missing_data",
            "checks": checks,
            "cause": "the active entity of that name is not tied",
        }
    if other:
        return {
            "outcome": "miss",
            "tag": "wrong_match",
            "checks": checks,
            "cause": "also tied to a differently named entity (the name key drops the legal "
            "form and numerals like II)",
        }
    want_people = _name_sets(list(exp.get("process_names") or []))
    have_people = _name_sets([r for f in ny if str(f["sos_id"]) in want for r in f["roles"]])
    if want_people and not want_people <= have_people:
        return {
            "outcome": "miss",
            "tag": "missing_data",
            "checks": checks,
            "cause": "the DOS process name is not among the entity's roles",
        }
    return {"outcome": "match", "checks": checks}


def _no_categories(*_a: Any, **_k: Any) -> list[dict[str, Any]]:
    return []


def overlay_refs(con: duckdb.DuckDBPyConnection, files: list[Path]) -> None:
    """Read the index as if its instrument_refs also held these instrument_ref Parquet files
    (a linking step's output not yet loaded, such as equity.ref_links'): a temporary view of
    the same name, so the index file itself is not changed."""
    if not files:
        return
    row = con.execute("SELECT current_database()").fetchone()
    db = row[0] if row else "main"
    paths = "[" + ", ".join("'" + str(f).replace("'", "''") + "'" for f in files) + "]"
    con.execute(f"""CREATE OR REPLACE TEMP TABLE audit_extra_refs AS
        SELECT source_id, from_uid, to_uid, ref_type
        FROM read_parquet({paths}, union_by_name=true) WHERE superseded_at IS NULL""")  # noqa: S608
    con.execute(f"""CREATE OR REPLACE TEMP VIEW instrument_refs AS
        SELECT source_id, from_uid, to_uid, ref_type FROM {db}.main.instrument_refs
        UNION ALL SELECT * FROM audit_extra_refs""")  # noqa: S608


class Reads:
    """The software's answers for parcels, read once per run (several cases share a parcel)."""

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self.con = con
        self.parcels: dict[str, dict[str, Any]] = {}
        self.stacks: dict[str, dict[str, Any]] = {}

    def parcel(self, puid: str) -> dict[str, Any]:
        if puid not in self.parcels:
            self.parcels[puid] = software_parcel(self.con, puid)
        return self.parcels[puid]

    def stack(self, puid: str) -> dict[str, Any]:
        if puid in self.parcels:
            return self.parcels[puid]
        if puid not in self.stacks:
            self.stacks[puid] = software_stack(self.con, puid)
        return self.stacks[puid]


def answer(con: duckdb.DuckDBPyConnection, case: dict[str, Any],
           reads: Reads | None = None) -> bool:  # fmt: skip
    """Fill one case's `software` and `result` (the case file's shape: kind, subject,
    expected); False for a kind it does not answer. run() calls it for each case, and the
    fast accuracy set (tests/accuracy/) for each synthetic case."""
    reads = reads or Reads(con)
    exp = case.get("expected") or {}
    subj = case.get("subject") or {}
    kind = case.get("kind")
    city = "NYC" if subj.get("bbl") else "PHL"
    puid = (
        nyc_parcel_uid(subj["bbl"])
        if subj.get("bbl")
        else phl_parcel_uid(subj["opa"])
        if subj.get("opa")
        else ""
    )
    if kind == "title" and puid:
        case["software"] = reads.parcel(puid)
        case["result"] = compare_title(exp, case["software"], city)
    elif kind == "tax_sale" and puid:
        docs = (
            {
                src: software_docs_on_parcel(con, puid, src)
                for src in ("ny.nyc.acris.real", LIEN_SALE_NOTICES)
            }
            | {NOTICE_DAYS: notice_days(con, puid, LIEN_SALE_NOTICES)}
            if city == "NYC"
            else {}
        )
        case["software"] = {**reads.parcel(puid), "docs": docs}
        case["result"] = compare_tax_sale(case, reads.parcel(puid), docs)
    elif kind == "mortgage":
        case["software"] = {
            "parcel_uid": puid,
            "parcel_found": reads.stack(puid).get("parcel_found"),
        }
        case["result"] = compare_mortgage(exp, reads.stack(puid), city)
        e = _enc_by_doc(reads.stack(puid), {"MORTGAGE"}).get(str(exp.get("document_id")))
        case["software"]["encumbrance"] = e
    elif kind == "lien_order":
        sw = reads.stack(puid)
        case["software"] = {
            "parcel_uid": puid,
            "open": [
                {
                    "doc": _doc_id(e["uid"]),
                    "doc_type": e["doc_type"],
                    "recorded_on": e["recorded_on"],
                }
                for e in sw.get("encumbrances", [])
                if not e["released"]
            ],
        }
        case["result"] = compare_lien_order(exp, sw, city)
    elif kind == "judgment":
        if subj.get("instrument_uid"):
            uid = str(subj["instrument_uid"])
            what = "recorded judgment"
            exp_parcels = {str(p) for p in exp.get("parcels") or []}
        elif subj.get("warrant_id"):
            uid = stable_id("ny.dtf.tax_warrants", "lien", str(subj["warrant_id"]))
            what = "NYS warrant"
            exp_parcels = {nyc_parcel_uid(x["bbl"]) for x in exp.get("lots", []) if x.get("owns")}
        else:
            uid = stable_id("ny.nyc.oath.judgments", "lien", str(subj["oath_ticket"]))
            what = "OATH judgment"
            exp_parcels = {nyc_parcel_uid(exp["lot"])} if exp.get("owns") else set()
        sw = software_instrument(con, uid)
        claimed: set[str] = set()
        sw["claims"] = []
        for d in sw.get("debtors", [])[:4]:
            c = software_claims(con, d["ref"], d["name_key"], "NY")
            sw["claims"].append({"debtor": d["ref"], **c})
            claimed |= _claimed_parcels(c)
        case["software"] = sw
        case["result"] = compare_judgment(exp, sw, exp_parcels, claimed, what)
    elif kind == "identity" and subj.get("llc"):
        sw = software_llc(con, subj["llc"])
        case["software"] = sw
        case["result"] = compare_llc(exp, sw, subj["llc"])
    elif kind == "identity":
        g = grade_pair(con, subj["debtor_ref"], subj["owner_ref"])
        case["software"] = {
            "grade": g.get("grade"),
            "rule": g.get("rule"),
            "evidence": g.get("evidence"),
        }
        case["result"] = compare_same_name(exp, g)
    elif kind == "clean":
        sw = software_person(con, subj["person"], puid, "NY")
        case["software"] = sw
        case["result"] = compare_clean(exp, sw)
    elif kind == "county_roll":
        case["software"] = reads.parcel(str(subj["parcel_uid"]))
        case["result"] = compare_county_roll(exp, case["software"])
    elif kind == "chain_gaps":
        case["software"] = reads.parcel(str(subj["parcel_uid"]))
        case["result"] = compare_chain_gaps(exp, case["software"])
    elif kind == "currency":
        case["software"] = software_currency(con, str(subj["source_id"]))
        case["result"] = compare_currency(exp, case["software"])
    elif kind == "coverage":
        sw = software_coverage(con, str(subj["fips"]))
        case["software"] = sw
        case["result"] = compare_coverage(exp, sw)
    elif kind == "bankruptcy":
        sw = software_bankruptcy(con, subj["court"], subj["docket_number"])
        case["software"] = sw
        case["result"] = compare_bankruptcy(exp, sw)
    else:
        return False
    return True


def run(path: Path, db: Path, again: bool = False, extra_refs: list[Path] | None = None) -> int:
    """Fill each case's `software` and `result` (saved every 10 cases). The opportunity
    categories and the judgments against past holders are not compared, and each takes
    minutes a report (whole-table scans), so the parcel reads here leave them out.
    extra_refs: instrument_ref Parquet read as if loaded (overlay_refs)."""
    import equity.opportunities

    equity.opportunities.parcel_categories = _no_categories
    # judgments against every past holder by name (not compared): one state-wide join per
    # name, minutes on a lot with a long chain of common names
    title_report._holder_judgments = _no_categories
    con = connect(db, read_only=True)
    # several audit runs share the machine's cores
    con.execute(f"SET threads = {int(os.environ.get('EQUITY_AUDIT_THREADS', '2'))}")
    overlay_refs(con, extra_refs or [])
    data = load(path)
    n = 0
    reads = Reads(con)
    for i, case in enumerate(data["cases"]):
        if i and i % 10 == 0:
            save(path, data)
            print(f"{i} of {len(data['cases'])}", flush=True)
        exp = case.get("expected") or {}
        kind = case.get("kind")
        if kind == "lot_source" or (case.get("result") and not again):
            continue
        if not exp or exp.get("unreachable"):
            case["result"] = {
                "outcome": "unverifiable",
                "cause": "public record not reachable: " + str(exp.get("unreachable")),
            }
            continue
        if exp.get("documents", 0) >= 4990:
            case["result"] = {
                "outcome": "unverifiable",
                "cause": "lot has 5,000 or more documents: the audit's read is capped",
            }
            continue
        if answer(con, case, reads):
            n += 1
    save(path, data)
    return n


def case_subjects(case: Mapping[str, Any]) -> dict[str, set[str]]:
    """The keys one case's reads start from: parcels, instruments, party refs, court cases and
    business names (write_slice widens them to every row those reads join to)."""
    subj, exp = case.get("subject") or {}, case.get("expected") or {}
    out: dict[str, set[str]] = {"parcels": set(), "instruments": set(), "refs": set(),
                                "cases": set(), "llcs": set()}  # fmt: skip
    if subj.get("bbl"):
        out["parcels"].add(nyc_parcel_uid(str(subj["bbl"])))
    if subj.get("opa"):
        out["parcels"].add(phl_parcel_uid(str(subj["opa"])))
    if subj.get("parcel_uid"):
        out["parcels"].add(str(subj["parcel_uid"]))
    for x in exp.get("lots") or []:
        if x.get("bbl"):
            out["parcels"].add(nyc_parcel_uid(str(x["bbl"])))
    if exp.get("lot"):
        out["parcels"].add(nyc_parcel_uid(str(exp["lot"])))
    out["parcels"] |= {str(p) for p in exp.get("parcels") or []}
    if subj.get("instrument_uid"):
        out["instruments"].add(str(subj["instrument_uid"]))
    if subj.get("warrant_id"):
        out["instruments"].add(stable_id("ny.dtf.tax_warrants", "lien", str(subj["warrant_id"])))
    if subj.get("oath_ticket"):
        out["instruments"].add(stable_id("ny.nyc.oath.judgments", "lien", str(subj["oath_ticket"])))
    for k in ("debtor_ref", "owner_ref"):
        if subj.get(k):
            out["refs"].add(str(subj[k]))
    if subj.get("court") and subj.get("docket_number"):
        out["cases"].add(bk_case_uid(str(subj["court"]), str(subj["docket_number"])))
    if subj.get("llc"):
        out["llcs"].add(str(subj["llc"]))
    return out


# Tables read whole when no key narrows them (small lookups); any other table with no key the
# slice knows is written empty, and verify_slice shows whether a case needed it.
SLICE_WHOLE_ROWS = 1_000_000


def _create_views(con: duckdb.DuckDBPyConnection, views: list[str]) -> None:
    """Create the views, each after the views it reads: the catalog lists them in no such
    order. A view that fails with nothing else left to create raises its own error."""
    while views:
        waiting: list[str] = []
        error: duckdb.CatalogException | None = None
        for view in views:
            try:
                con.execute(view)
            except duckdb.CatalogException as e:  # reads a view not created yet
                waiting.append(view)
                error = e
        if error is not None and len(waiting) == len(views):
            raise error
        views = waiting


def write_slice(con: duckdb.DuckDBPyConnection, cases: list[dict[str, Any]], out: Path,
                log: Any = print) -> dict[str, int]:  # fmt: skip
    """A private index file holding only the rows the cases' reads touch: their parcels and
    every document on them (and one reference hop out), the parties of those documents, the
    owners, every record under an owner's or debtor's exact name (the title report's same-name
    reads, the leads and their owner parcels), the courts' cases and the business records.
    Its tables and views are the index's own, so the audit runs on it unchanged. Returns the
    rows written per table."""
    keys: dict[str, set[str]] = {"parcels": set(), "instruments": set(), "refs": set(),
                                 "cases": set(), "llcs": set()}  # fmt: skip
    for c in cases:
        for k, v in case_subjects(c).items():
            keys[k] |= v
    con.execute("CREATE OR REPLACE TEMP TABLE sl_p (parcel_uid VARCHAR)")
    con.execute("CREATE OR REPLACE TEMP TABLE sl_i (instrument_uid VARCHAR)")
    con.execute("CREATE OR REPLACE TEMP TABLE sl_party (source_id VARCHAR, party_id VARCHAR)")
    con.execute("CREATE OR REPLACE TEMP TABLE sl_c (case_uid VARCHAR)")
    con.execute("CREATE OR REPLACE TEMP TABLE sl_k (name_key VARCHAR)")
    for sql, params in (
        ("INSERT INTO sl_p VALUES (?)", [[p] for p in keys["parcels"]]),
        ("INSERT INTO sl_i VALUES (?)", [[i] for i in keys["instruments"]]),
        ("INSERT INTO sl_party VALUES (?, ?)",
         [r.split(":", 1) for r in keys["refs"] if ":" in r]),
        ("INSERT INTO sl_c VALUES (?)", [[c] for c in keys["cases"]]),
        ("INSERT INTO sl_k SELECT name_key(?)", [[n] for n in keys["llcs"]]),
    ):  # fmt: skip
        if params:
            con.executemany(sql, params)
    # a company is looked up by org key (software_llc), which drops the legal form and
    # numerals: the name keys of every record and entity it finds that way
    from equity.forensic import org_records

    found: dict[str, set[tuple[str, str]]] = {"parties": set(), "firms": set()}
    for c in cases:
        llc = (c.get("subject") or {}).get("llc")
        if llc:
            parties, firms = org_records(con, str(llc), str(c.get("state") or "NY"))
            found["parties"] |= set(parties)
            found["firms"] |= set(firms)
    con.execute("CREATE OR REPLACE TEMP TABLE sl_org (kind VARCHAR, source_id VARCHAR, id VARCHAR)")
    rows = [[k, a, b] for k, pairs in found.items() for a, b in sorted(pairs)]
    if rows:
        con.executemany("INSERT INTO sl_org VALUES (?, ?, ?)", rows)
    con.execute("""INSERT INTO sl_k SELECT DISTINCT n.name_key FROM names n JOIN sl_org o
                   ON o.kind = 'parties' AND n.source_id = o.source_id AND n.party_id = o.id
                   UNION SELECT DISTINCT b.name_key FROM businesses b JOIN sl_org o
                   ON o.kind = 'firms' AND b.source_id = o.source_id AND b.sos_id = o.id""")
    # the people the reads look up by name: the identity refs (and their own parcels), the
    # parcels' owners, the debtors of the cases' debt records and court cases. Lenders and
    # other parties on the parcels' documents are copied by party, never widened by name.
    con.execute("""INSERT INTO sl_p SELECT DISTINCT o.parcel_uid FROM owners o
                   JOIN sl_party USING (source_id, party_id)""")
    con.execute("""INSERT INTO sl_party SELECT DISTINCT o.source_id, o.party_id FROM owners o
                   JOIN sl_p USING (parcel_uid)""")
    con.execute("""INSERT INTO sl_party SELECT DISTINCT ip.source_id, ip.party_id
                   FROM instrument_parties ip JOIN sl_i USING (instrument_uid)
                   WHERE ip.role IN ('debtor', 'borrower', 'grantor', 'defendant')""")
    con.execute("""INSERT INTO sl_party SELECT DISTINCT cp.source_id, cp.party_id
                   FROM case_parties cp JOIN sl_c USING (case_uid)""")
    con.execute("""INSERT INTO sl_k SELECT DISTINCT n.name_key FROM names n
                   JOIN sl_party USING (source_id, party_id) WHERE n.name_key <> ''""")
    # the leads under those names and the parcels of their owner records (software_claims)
    con.execute("""INSERT INTO sl_party SELECT DISTINCT split_part(r, ':', 1),
                          split_part(r, ':', 2)
                   FROM (SELECT unnest(owner_refs) AS r FROM leads JOIN sl_k USING (name_key))""")
    con.execute("""INSERT INTO sl_p SELECT DISTINCT o.parcel_uid FROM owners o
                   JOIN sl_party USING (source_id, party_id)""")
    # every record under those exact names (title report same-name reads, grade_pair)
    con.execute("""INSERT INTO sl_party SELECT DISTINCT n.source_id, n.party_id FROM names n
                   JOIN sl_k USING (name_key)""")
    # the people holding roles in the businesses under those names (software_llc: officers,
    # agents, the process name): copied by party, not widened by their names
    con.execute("""INSERT INTO sl_party SELECT DISTINCT r.source_id, r.party_id
                   FROM business_roles r JOIN businesses b USING (source_id, sos_id)
                   JOIN sl_k USING (name_key)""")
    con.execute("""INSERT INTO sl_i SELECT DISTINCT ip.instrument_uid FROM instrument_parties ip
                   JOIN sl_party USING (source_id, party_id)""")
    con.execute("""INSERT INTO sl_c SELECT DISTINCT cp.case_uid FROM case_parties cp
                   JOIN sl_party USING (source_id, party_id)""")
    # every document on the parcels, one reference hop out (payoffs, assignments, renewals),
    # and all their parties (copied by party)
    con.execute("""INSERT INTO sl_i SELECT DISTINCT instrument_uid FROM instrument_parcels
                   JOIN sl_p USING (parcel_uid)""")
    con.execute("""INSERT INTO sl_i SELECT r.from_uid FROM instrument_refs r
                   JOIN sl_i i ON r.to_uid = i.instrument_uid
                   UNION SELECT r.to_uid FROM instrument_refs r
                   JOIN sl_i i ON r.from_uid = i.instrument_uid""")
    con.execute("""INSERT INTO sl_party SELECT DISTINCT ip.source_id, ip.party_id
                   FROM instrument_parties ip JOIN sl_i USING (instrument_uid)""")
    for t, col in (("sl_p", "parcel_uid"), ("sl_i", "instrument_uid"), ("sl_c", "case_uid"),
                   ("sl_k", "name_key")):  # fmt: skip
        con.execute(f"CREATE OR REPLACE TEMP TABLE {t} AS SELECT DISTINCT {col} FROM {t}")  # noqa: S608
    con.execute("CREATE OR REPLACE TEMP TABLE sl_party AS SELECT DISTINCT * FROM sl_party")
    con.execute("""CREATE OR REPLACE TEMP TABLE sl_a AS
                   SELECT address_id FROM names JOIN sl_party USING (source_id, party_id)
                   UNION SELECT situs_address_id FROM parcels JOIN sl_p USING (parcel_uid)""")
    filters = {
        "parcel_uid": "parcel_uid IN (SELECT parcel_uid FROM sl_p)",
        "instrument_uid": "instrument_uid IN (SELECT instrument_uid FROM sl_i)",
        "from_uid": "from_uid IN (SELECT instrument_uid FROM sl_i)",
        "to_uid": "to_uid IN (SELECT instrument_uid FROM sl_i)",
        "case_uid": "case_uid IN (SELECT case_uid FROM sl_c)",
        "party_id": "(source_id, party_id) IN (SELECT (source_id, party_id) FROM sl_party)",
        "name_key": "name_key IN (SELECT name_key FROM sl_k)",
        "address_id": "address_id IN (SELECT address_id FROM sl_a)",
    }
    db = con.execute("SELECT current_database()").fetchone()
    src = str(db[0]) if db else "main"
    out.unlink(missing_ok=True)
    con.execute(f"ATTACH '{out}' AS sl (READ_WRITE)")
    tables = con.execute("""SELECT t.table_name, t.estimated_size,
                                   list(c.column_name ORDER BY c.column_index)
                            FROM duckdb_tables() t JOIN duckdb_columns() c
                              USING (database_name, schema_name, table_name)
                            WHERE t.database_name = ? AND t.schema_name = 'main'
                            GROUP BY ALL ORDER BY 1""", [src]).fetchall()  # fmt: skip
    counts: dict[str, int] = {}
    for table, size, cols in tables:
        conds = [f for c, f in filters.items() if c in cols
                 and (c != "party_id" or "source_id" in cols)]  # fmt: skip
        where = (" OR ".join(conds) if conds
                 else "true" if int(size) <= SLICE_WHOLE_ROWS else "false")  # fmt: skip
        sql = f'CREATE TABLE sl."{table}" AS SELECT * FROM "{src}".main."{table}" WHERE {where}'  # noqa: S608
        con.execute(sql)
        n = con.execute(f'SELECT count(*) FROM sl."{table}"').fetchone()  # noqa: S608
        counts[table] = int(n[0]) if n else 0
    views = con.execute("SELECT sql FROM duckdb_views() WHERE database_name = ? AND "
                        "schema_name = 'main' AND NOT internal", [src]).fetchall()  # fmt: skip
    con.execute("USE sl")
    try:
        con.execute(address_macros())  # stored in the file, as in the index: its views call them
        _create_views(con, [str(view) for (view,) in views])
    finally:
        con.execute(f"USE {src}")
    con.execute("DETACH sl")
    log(f"slice: {sum(counts.values()):,} rows in {sum(1 for v in counts.values() if v)} tables")
    return counts


def holdout(case_id: str, share: float = 0.3) -> bool:
    """Whether a case is held out of tuning: a fixed 30% by the hash of its id, so the same
    cases stay held out from run to run and nobody picks them."""
    h = int(hashlib.sha256(case_id.encode()).hexdigest()[:8], 16)
    return h / 0x100000000 < share


def counts_report(cases: list[dict[str, Any]]) -> str:
    """The nightly report: per kind the five results and the score, then the misses per kind,
    tag and cause, for the held-out cases only. Counts and the audit's fixed cause strings
    only: no case id, name, address, document number or error text."""
    from equity.audit import RESULTS, accuracy, case_misses

    held = [c for c in cases if c.get("result") and holdout(str(c["id"]))]
    kinds: dict[str, dict[str, int]] = {}
    leaks: dict[tuple[str, str, str], int] = {}
    for c in held:
        k = kinds.setdefault(str(c["kind"]), dict.fromkeys(RESULTS, 0))
        out = str(c["result"].get("outcome"))
        k[out] = k.get(out, 0) + 1
        for tag, cause in case_misses(c["result"]):
            key = (str(c["kind"]), tag, _cause_class(cause))
            leaks[key] = leaks.get(key, 0) + 1
    lines = [f"held-out cases: {len(held)} of {len(cases)}", "",
             "| kind | " + " | ".join(RESULTS) + " | score | cannot be known |",
             "|---" * (len(RESULTS) + 3) + "|"]  # fmt: skip
    for kind, k in sorted(kinds.items()):
        acc, cannot = accuracy(k)
        lines.append(f"| {kind} | " + " | ".join(str(k[r]) for r in RESULTS)
                     + f" | {'-' if acc is None else f'{acc:.0%}'}"
                     + f" | {'-' if cannot is None else f'{cannot:.0%}'} |")  # fmt: skip
    lines += ["", "| misses | kind | tag | cause |", "|---|---|---|---|"]
    for (kind, tag, cause), n in sorted(leaks.items(), key=lambda x: (-x[1], x[0])):
        lines.append(f"| {n} | {kind} | {tag} | {cause} |")
    return "\n".join(lines) + "\n"


def _cause_class(cause: str) -> str:
    """A cause as the audit writes it, with anything that is not its fixed wording (a count,
    a document type read from a source) replaced, so the report carries no source text."""
    return re.sub(r"\([^)]*\)$", "(...)", re.sub(r"\d+", "N", cause))


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("cases", type=Path)
    r.add_argument("--db", type=Path, default=DEFAULT_DB)
    r.add_argument("--again", action="store_true", help="re-run cases that have a result")
    r.add_argument("--extra-refs", type=Path, action="append", default=None,
                   help="instrument_ref Parquet to read as if loaded (repeatable)")  # fmt: skip
    sl = sub.add_parser("slice", help="write the rows the cases read to a private index file")
    sl.add_argument("out", type=Path)
    sl.add_argument("cases", type=Path, nargs="+")
    sl.add_argument("--db", type=Path, default=DEFAULT_DB)
    rep = sub.add_parser("report", help="counts-only report of the held-out cases")
    rep.add_argument("cases", type=Path, nargs="+")
    fl = sub.add_parser("floors", help="exit 1 when a kind is under its accuracy floor")
    fl.add_argument("cases", type=Path, nargs="+")
    fl.add_argument("--group", default="full", help="the floors group (fast or full)")
    args = ap.parse_args(argv)
    if args.cmd == "floors":
        from equity.audit import FLOORS, below_floors, score

        floors = (yaml.safe_load(FLOORS.read_text(encoding="utf-8")) or {}).get(args.group) or {}
        low = below_floors(score({"cases": [c for p in args.cases for c in load(p)["cases"]]}),
                           floors)  # fmt: skip
        print("\n".join(low) or f"every kind meets its {args.group} floor")
        return 1 if low else 0
    if args.cmd == "slice":
        con = connect(args.db, read_only=True)
        write_slice(con, [c for p in args.cases for c in load(p)["cases"]], args.out)
        return 0
    if args.cmd == "report":
        print(counts_report([c for p in args.cases for c in load(p)["cases"]]), end="")
        return 0
    print(f"ran {run(args.cases, args.db, args.again, args.extra_refs)} cases")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())


__all__ = ["compare_title", "grade_pair", "nyc_parcel_uid", "phl_parcel_uid", "software_parcel"]
