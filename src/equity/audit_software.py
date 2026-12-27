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
import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import duckdb

from equity import title_report
from equity.audit import load, save, words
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
            "holder": e.get("holder_of_record")}  # fmt: skip


def software_stack(con: duckdb.DuckDBPyConnection, parcel_uid: str) -> dict[str, Any]:
    """The parcel's encumbrances as the title report lists them (it takes them from
    forensic.priority_stack, as here), without the report's owner and judgment reads."""
    from equity.forensic import priority_stack

    found = con.execute("SELECT 1 FROM parcels WHERE parcel_uid = ? LIMIT 1",
                        [parcel_uid]).fetchone()  # fmt: skip
    if not found:
        return {"parcel_uid": parcel_uid, "parcel_found": False}
    stack = priority_stack(con, parcel_uid)
    return {"parcel_uid": parcel_uid, "parcel_found": True,
            "encumbrances": [_encumbrance(e) for e in stack.get("encumbrances") or []]}  # fmt: skip


def software_parcel(con: duckdb.DuckDBPyConnection, parcel_uid: str) -> dict[str, Any]:
    rep = title_report.report(con, parcel_uid)
    if rep is None:
        return {"parcel_uid": parcel_uid, "parcel_found": False}
    chain = rep.get("chain") or []
    vest = rep.get("vesting") or {}
    chain_now = vest.get("chain_on_as_of") or []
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
        "gaps": rep.get("gaps") or [],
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
    }
    for m in exp.get("mortgages") or []:
        st = m.get("status")
        e = sw_m.get(str(m.get("document_id")))
        if st in ("not_shown", "unclear"):
            mism["unverifiable"] += 1
        elif e is None:
            mism["not_loaded"] += 1
        elif st in ("satisfied", "satisfied_by_name") and not e["released"]:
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
    if not misses:
        return {"outcome": "match", "checks": checks}
    tag, cause = misses[0]
    return {
        "outcome": "miss",
        "tag": tag,
        "cause": cause,
        "checks": checks,
        "other_misses": [c for _, c in misses[1:]],
    }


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
    if st in ("satisfied", "paid") and not sw["released"] and what == "NYS warrant":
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
    if not misses:
        return {"outcome": "match", "checks": checks}
    out = {
        "outcome": "miss",
        "tag": misses[0][0],
        "cause": misses[0][1],
        "checks": checks,
        "other_misses": [c for _, c in misses[1:]],
    }
    if question:
        out["question"] = question
    return out


def compare_mortgage(exp: Mapping[str, Any], sw: Mapping[str, Any], city: str) -> dict[str, Any]:
    if not sw.get("parcel_found"):
        return {"outcome": "miss", "tag": "missing_data", "cause": f"{city}: parcel not in index"}
    e = _enc_by_doc(sw, {"MORTGAGE"}).get(str(exp.get("document_id")))
    st = exp.get("status")
    if st in ("unclear", "not_shown"):
        return {"outcome": "unverifiable", "cause": f"{city}: the public record does not show it"}
    if e is None:
        return {
            "outcome": "miss",
            "tag": "missing_data",
            "cause": f"{city}: mortgage not on parcel",
        }
    checks = {
        "status_expected": st,
        "software_released": e["released"],
        "holder_expected": exp.get("holder"),
        "holder_software": e.get("holder"),
    }
    if st in ("satisfied", "satisfied_by_name") and not e["released"]:
        cause = (
            "satisfaction cites no mortgage in the source"
            if city == "PHL"
            else "satisfaction cites it by CRFN / reel-page (not linked)"
            if not exp.get("consolidated_into")
            else "satisfaction cites the consolidation, not this mortgage"
        )
        out = {
            "outcome": "miss",
            "tag": "missing_data" if city == "PHL" else "wrong_rule",
            "cause": f"{city}: satisfied mortgage shown open: {cause}",
            "checks": checks,
        }
        if city == "PHL":
            out["question"] = (
                "Philadelphia: may a satisfaction recorded on the parcel by the same lender, "
                "naming no mortgage, be taken as releasing the earlier mortgage?"
            )
        return out
    if st == "open" and e["released"]:
        return {
            "outcome": "miss",
            "tag": "wrong_rule",
            "cause": f"{city}: open mortgage shown released",
            "checks": checks,
        }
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
        return {
            "outcome": "miss",
            "tag": "wrong_rule" if have or unlinked else "missing_data",
            "cause": f"{city}: holder after assignment differs"
            + (": latest assignment cites it by CRFN / reel-page (not linked)" if unlinked else ""),
            "checks": checks,
        }
    return {"outcome": "match", "checks": checks}


def compare_lien_order(exp: Mapping[str, Any], sw: Mapping[str, Any], city: str) -> dict[str, Any]:
    if not sw.get("parcel_found"):
        return {"outcome": "miss", "tag": "missing_data", "cause": f"{city}: parcel not in index"}
    want = [str(x["document_id"]) for x in exp.get("order") or []]
    opn = [e for e in sw.get("encumbrances", []) if not e["released"]]
    have = [_doc_id(e["uid"]) for e in opn]
    extra = [
        d
        for d in have
        if d not in want
        and any(
            _doc_id(e["uid"]) == d
            and e["doc_type"] in ("MORTGAGE", "TAX_LIEN_FEDERAL", "TAX_LIEN_STATE")
            for e in opn
        )
    ]
    missing = [d for d in want if d not in have]
    common_w = [d for d in want if d in have]
    common_h = [d for d in have if d in want]
    checks = {"expected_open": len(want), "software_open": len(have), "extra_open": len(extra),
              "missing": len(missing), "first_expected": want[:1],
              "first_software": have[:1]}  # fmt: skip
    if common_w != common_h:
        return {
            "outcome": "miss",
            "tag": "wrong_rule",
            "cause": f"{city}: order differs",
            "checks": checks,
        }
    kinds = {str(x["document_id"]): str(x.get("kind")) for x in exp.get("order") or []}
    if missing and all(kinds.get(d) == "TLS" for d in missing):
        return {
            "outcome": "miss",
            "tag": "wrong_rule",
            "cause": f"{city}: open sold tax lien (TLS certificate) not in the stack: the "
            "document code is mapped to OTHER",
            "checks": checks,
            "question": "Where does a sold NYC tax lien (TLS certificate) rank against "
            "mortgages recorded before it (rules.yaml priority.property_tax_first is unset)?",
        }
    if missing:
        return {
            "outcome": "miss",
            "tag": "missing_data",
            "cause": f"{city}: open encumbrance missing or shown released",
            "checks": checks,
        }
    if extra:
        return {
            "outcome": "miss",
            "tag": "wrong_rule",
            "cause": f"{city}: a mortgage the records show satisfied is still in the stack "
            + (
                "(the satisfaction names no mortgage)"
                if city == "PHL"
                else "(its satisfaction or consolidation is not linked)"
            ),
            "checks": checks,
        }
    return {"outcome": "match", "checks": checks}


BK_SOURCES = ("us.courtlistener.bankruptcy_dockets", "us.nysb.rss", "us.nynb.rss", "us.nywb.rss",
              "us.paeb.rss", "us.pawb.rss")  # fmt: skip


def bk_case_uid(court: str, docket_number: str) -> str:
    """The index's case uid: court, office (0 when the number names none), yy-bk-number."""
    parts = docket_number.split("-")
    office, yy, num = parts[-3:] if len(parts) >= 3 else ["0", *parts[-2:]]
    return f"{court}:{office}:{yy}-bk-{num}"


def software_bankruptcy(con: duckdb.DuckDBPyConnection, court: str, docket: str) -> dict[str, Any]:
    uid = bk_case_uid(court, docket)
    rows = _rows(con, "SELECT * FROM cases WHERE case_uid = ?", [uid])
    if not rows:
        return {"case_uid": uid, "found": False}
    r = rows[0]
    return {
        "case_uid": uid,
        "found": True,
        "source_id": r.get("source_id"),
        "filed_on": str(r.get("filed_on")),
        "closed_on": str(r.get("closed_on")),
        "status": r.get("status"),
        "case_type": r.get("case_type"),
    }


def compare_bankruptcy(exp: Mapping[str, Any], sw: Mapping[str, Any]) -> dict[str, Any]:
    if not sw.get("found"):
        return {"outcome": "miss", "tag": "missing_data", "cause": "bankruptcy case not loaded"}
    misses = []
    if str(exp.get("filed")) != sw["filed_on"][:10]:
        misses.append(("wrong_rule", "filed date differs"))
    term = exp.get("terminated")
    if bool(term) != (sw["closed_on"] not in ("None", "")):
        misses.append(("missing_data", "terminated date differs (open vs closed)"))
    if exp.get("date_debtor_dismissed"):
        misses.append(
            ("missing_data", "dismissed case shown only as closed (no dismissal in source)")
        )
    elif exp.get("chapter") and term:
        misses.append(
            ("missing_data", "discharge not knowable: closed case, no discharge in source")
        )
    checks = {
        "expected": {
            k: exp.get(k) for k in ("filed", "terminated", "chapter", "date_debtor_dismissed")
        },
        "software": {k: sw.get(k) for k in ("filed_on", "closed_on", "status")},
    }
    if not misses:
        return {"outcome": "match", "checks": checks}
    return {
        "outcome": "miss",
        "tag": misses[0][0],
        "cause": misses[0][1],
        "checks": checks,
        "other_misses": [c for _, c in misses[1:]],
    }


def software_docs_on_parcel(
    con: duckdb.DuckDBPyConnection, puid: str, source_id: str
) -> list[dict[str, Any]]:
    return _rows(con, "SELECT i.instrument_uid, i.doc_type, i.doc_type_raw, i.recorded_on "
                 "FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid) "
                 "WHERE x.parcel_uid = ? AND x.source_id = ?", [puid, source_id])  # fmt: skip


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
        hit = [d for d in listing if str(d["recorded_on"])[:7] == month[:7]]
        checks["final_sale_listing_found"] = bool(hit)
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
        return {
            "outcome": "match",
            "checks": checks,
            "question": "Who is owed and by when after a NYC tax lien sale (the lien trust's "
            "foreclosure, any surplus)? No approved rule.",
        }
    return {
        "outcome": "miss",
        "tag": misses[0][0],
        "cause": misses[0][1],
        "checks": checks,
        "other_misses": [c for _, c in misses[1:]],
    }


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
    parcels: dict[str, dict[str, Any]] = {}

    stacks: dict[str, dict[str, Any]] = {}

    def parcel(puid: str) -> dict[str, Any]:
        if puid not in parcels:
            parcels[puid] = software_parcel(con, puid)
        return parcels[puid]

    def stack(puid: str) -> dict[str, Any]:
        if puid in parcels:
            return parcels[puid]
        if puid not in stacks:
            stacks[puid] = software_stack(con, puid)
        return stacks[puid]

    for i, case in enumerate(data["cases"]):
        if i and i % 10 == 0:
            save(path, data)
            print(f"{i} of {len(data['cases'])}", flush=True)
        exp = case.get("expected") or {}
        subj = case.get("subject") or {}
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
        city = "NYC" if subj.get("bbl") else "PHL"
        puid = (
            nyc_parcel_uid(subj["bbl"])
            if subj.get("bbl")
            else phl_parcel_uid(subj["opa"])
            if subj.get("opa")
            else ""
        )
        if kind == "title" and puid:
            case["software"] = parcel(puid)
            case["result"] = compare_title(exp, case["software"], city)
        elif kind == "tax_sale" and puid:
            docs = (
                {
                    src: software_docs_on_parcel(con, puid, src)
                    for src in ("ny.nyc.acris.real", "ny.nyc.tax_lien_sale")
                }
                if city == "NYC"
                else {}
            )
            case["software"] = {**parcel(puid), "docs": docs}
            case["result"] = compare_tax_sale(case, parcel(puid), docs)
        elif kind == "mortgage":
            case["software"] = {
                "parcel_uid": puid,
                "parcel_found": stack(puid).get("parcel_found"),
            }
            case["result"] = compare_mortgage(exp, stack(puid), city)
            e = _enc_by_doc(stack(puid), {"MORTGAGE"}).get(str(exp.get("document_id")))
            case["software"]["encumbrance"] = e
        elif kind == "lien_order":
            sw = stack(puid)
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
            if subj.get("warrant_id"):
                uid = stable_id("ny.dtf.tax_warrants", "lien", str(subj["warrant_id"]))
                what = "NYS warrant"
                exp_parcels = {
                    nyc_parcel_uid(x["bbl"]) for x in exp.get("lots", []) if x.get("owns")
                }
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
        elif kind == "bankruptcy":
            sw = software_bankruptcy(con, subj["court"], subj["docket_number"])
            case["software"] = sw
            case["result"] = compare_bankruptcy(exp, sw)
        else:
            continue
        n += 1
    save(path, data)
    return n


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("cases", type=Path)
    r.add_argument("--db", type=Path, default=DEFAULT_DB)
    r.add_argument("--again", action="store_true", help="re-run cases that have a result")
    r.add_argument("--extra-refs", type=Path, action="append", default=None,
                   help="instrument_ref Parquet to read as if loaded (repeatable)")  # fmt: skip
    args = ap.parse_args(argv)
    print(f"ran {run(args.cases, args.db, args.again, args.extra_refs)} cases")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())


__all__ = ["compare_title", "grade_pair", "nyc_parcel_uid", "phl_parcel_uid", "software_parcel"]
