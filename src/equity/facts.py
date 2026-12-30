"""Fact sheets: everything the index holds that bears on one lead, as one JSON document, for a
scorer (a person, or Claude applying the owner's rubric) to read. Deterministic: it gathers
and labels facts, it does not weigh them. Every fact carries the ref it came from.

    uv run python -m equity.facts 123                 # lead_id from the leads table
    uv run python -m equity.facts --state OH --top 25  # the best-ranked leads, to files

A sheet has the lead row, identity grades for its debtor-owner pairs (grade_pair), the debts
with whether a release points at them, each owned parcel's value (and every value by basis,
source and year, with the latest year's spread), equity, homestead, tax delinquency, the
trust facts its owners' names print and deeds after the debt, the debtor's cases (judgment
terms, bankruptcy), the stored bankruptcy facts (equity.bankruptcy_facts), debts owed to the
debtor (`held_as_creditor`: documents and cases where a party under the debtor record's name
key is creditor, lender, assignee or plaintiff, or the vendor on a land contract, as `--show`
lists them; a same-name lead until the record is read, each cited by the party's ref and the
record's uid), the state's judgment-lien law (confirmed: config/sol.yaml; proposed and
unverified: config/sol_proposed.yaml, labelled so), the scoring factors named as in
config/scoring.yaml, IRS-listed exempt organizations of the debtor's name
(`exempt_org_same_name`, a lead), each parcel's context (listings by kind, parcel facts, the
chain's open holders and their tenancy, the debtor's name in a rental registration name list),
each open mortgage on a parcel whose lender recorded an earlier mortgage on it
(`open_mortgages_same_lender_prior`, the saved search open_mortgage_same_lender_prior), and
`gaps`: what is unknown, so no reader mistakes a gap for a zero.

Sheets name people: files go under data/derived/scores/facts/ (git-ignored).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb

from equity import owner_dates
from equity.config import _load
from equity.parcel_context import rental_name_list_matches
from equity.rules import searches
from equity.search import (
    DEBT_TYPES,
    _in,
    _named,
    _rows,
    grade_pair,
    lots_of,
    pair_names,
    show,
    show_parcel,
    suppressed,
    suppression_keys,
)
from equity.search_index import DEFAULT_DB, by_key, connect, not_restricted_refs

OUT = Path("data") / "derived" / "scores" / "facts"
MAX_PAIRS = 5  # debtor and owner refs graded per side
SHEET_VERSION = "7"  # 2: bankruptcy_facts; 3: held_as_creditor; 4: value history, owner trust facts
# 5: parcel bankruptcy facts (co_owner_in_bankruptcy); 6: parcel context (listings by kind,
# parcel facts, open chain holders with tenancy, rental name-list matches),
# exempt_org_same_name, land-contract vendor rows in held_as_creditor;
# 7: open_mortgages_same_lender_prior per parcel
SAME_LENDER_PRIOR = "open_mortgage_same_lender_prior"


def _ref(ref: str) -> tuple[str, str]:
    src, _, pid = ref.partition(":")
    return src, pid


def _law(state: str, config_dir: Path | None = None) -> dict[str, Any]:
    confirmed = (_load("sol.yaml", config_dir).get("states") or {}).get(state) or {}
    try:
        proposed = (_load("sol_proposed.yaml", config_dir).get("states") or {}).get(state) or {}
    except FileNotFoundError:
        proposed = {}
    return {
        "confirmed": {k: v for k, v in confirmed.items() if v is not None},
        "proposed_unverified": proposed,
        "note": "confirmed values come only from config/sol.yaml (owner-filled); proposed "
                "values are research, not confirmed, and must be labelled as such",
    }  # fmt: skip


LISTING_COUNT_KEYS = ("listings", "sources_searched", "sources_found", "first_dated_on",
                      "last_dated_on", "owner_name_key_listings")  # fmt: skip


def _parcel_address_ids(con: duckdb.DuckDBPyConnection, uid: str) -> set[str]:
    """The parcel's situs addresses and its owners' mailing addresses (address_ids)."""
    situs = con.execute("SELECT situs_address_id FROM parcels WHERE parcel_uid = ?", [uid])
    out = {str(r[0]) for r in situs.fetchall() if r[0] is not None}
    held = con.execute(f"""SELECT source_id, party_id FROM owners
        WHERE {by_key(con, "owners", "parcel_uid", [uid])}""").fetchall()  # noqa: S608
    who = _named(con, [(str(s), str(p)) for s, p in held], "source_id, party_id, address_id")
    return out | {str(r["address_id"]) for r in who if r["address_id"] is not None}


def _listing_counts(context: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Per listing kind of a parcel's context (equity.parcel_context), its counts and dates
    without the rows: a rental registration naming an owner's name key is a same-name lead
    that the parcel is let, never a label."""
    return {kind: {k: v.get(k) for k in LISTING_COUNT_KEYS}
            for kind, v in sorted((context.get("listings") or {}).items())}  # fmt: skip


def parcel_context_facts(con: duckdb.DuckDBPyConnection, uid: str, rec: dict[str, Any],
                         keys: list[str], state: str) -> dict[str, Any]:  # fmt: skip
    """One parcel record's context (a show_parcel record of `uid`), as the fact sheet and
    `equity.lead_export export --index` give it: listings by kind (counts and dates, rows left
    out), parcel facts, the deed chain's open holders with the tenancy the deed prints, and
    the names in the state's rental registration name lists with one of these name keys (each
    ref once, in key order; same_address when the list's address is an owner's or the
    situs). A same-name match is a lead, never identity."""
    addresses = _parcel_address_ids(con, uid)
    rentals: dict[str, dict[str, Any]] = {}
    for key in keys:
        for m in rental_name_list_matches(con, key, state, addresses):
            rentals.setdefault(m["ref"], m)
    return {
        # parcel context: rental registry, short-term rental and permit listings by kind
        # (counts, dates, listings naming an owner's name key; rows left out)
        "listings": _listing_counts(rec.get("context") or {}),
        "parcel_facts": rec.get("parcel_facts"),
        # who the deed chain vests the parcel in now, with the tenancy the deed prints
        "chain_open_holders": (rec.get("chain") or {}).get("open", []),
        # the debtor's name in a rental registration name list of the state (by name, and
        # same_address when the list's address is an owner's or the situs)
        "rental_name_list_matches": list(rentals.values()),
    }


def same_lender_prior(con: duckdb.DuckDBPyConnection, state: str,
                      parcels: list[str]) -> dict[str, list[dict[str, Any]]]:  # fmt: skip
    """The saved search open_mortgage_same_lender_prior (config/searches/, its own params)
    on these parcels of the state: per parcel_uid, each open mortgage whose lender recorded
    an earlier mortgage on the parcel, with that earlier mortgage's ref and release. Empty
    when the index lacks a table the search needs."""
    spec = searches.load(searches.SEARCH_DIR / f"{SAME_LENDER_PRIOR}.yaml")
    _name, sql, params, requires = searches.validate(spec)
    have = {str(r[0]) for r in con.execute(
        "SELECT table_name FROM duckdb_tables() UNION SELECT view_name FROM duckdb_views()"
    ).fetchall()}  # fmt: skip
    if not parcels or set(requires) - have:
        return {}
    cur = con.execute(sql, {**params, "state": state, "parcels": parcels})
    cols = [d[0] for d in cur.description]
    out: dict[str, list[dict[str, Any]]] = {}
    for r in cur.fetchall():
        row = dict(zip(cols, r, strict=True))
        uid = str(row.pop("parcel_uid"))
        for k in ("source_id", "instrument_uid"):
            row.pop(k)
        out.setdefault(uid, []).append(row)
    return out


def lead_row(con: duckdb.DuckDBPyConnection, lead_id: int) -> dict[str, Any] | None:
    hide = not_restricted_refs("debtor_refs")
    rows = _rows(con, f"SELECT * FROM leads WHERE lead_id = ?{hide}", [lead_id])  # noqa: S608
    return rows[0] if rows else None


def bankruptcy_state(
    cases: list[dict[str, Any]], flags: list[str] | None
) -> tuple[int | None, int]:
    """(an open bankruptcy, a discharge) from the debtor records' own bankruptcy cases and the
    matcher's flags ("13 open", "closed"); open is None when neither names a bankruptcy."""
    own = [c for c in cases if c.get("bankruptcy_chapter") or c.get("case_type") == "bk"]
    linked = {str(f).split()[-1] for f in flags or [] if str(f).strip()}
    ended = ("discharge_on", "dismissed_on", "closed_on")
    is_open = "open" in linked or any(not any(c.get(k) for k in ended) for c in own)
    discharged = "discharged" in linked or any(c.get("discharge_on") for c in own)
    return (int(is_open) if own or linked else None), int(discharged)


def fact_sheet(
    con: duckdb.DuckDBPyConnection,
    lead_id: int,
    config_dir: Path | None = None,
    as_of: date | None = None,
    suppression_dir: Path | None = None,
) -> dict[str, Any] | None:
    """The fact sheet for one lead (module doc), or None if there is no such lead. `as_of`
    (default today, UTC) is the date ages and years left are counted to."""
    as_of = as_of or datetime.now(UTC).date()
    lead = lead_row(con, lead_id)
    if lead is None:
        return None
    keys = suppression_keys(suppression_dir)
    if suppressed(lead["debtor_name"], keys):  # no names, no facts: only that it is withheld
        note = "the debtor's name is on a suppression list (equity.suppression)"
        return {"lead_id": lead_id, "suppressed": True, "note": note}
    gaps: list[str] = []
    if lead.get("gate_eligible") is None:
        gaps.append("action gate not run on these debtor records (equity.matching.gate)")
    debtors = list(lead["debtor_refs"] or [])
    owners = list(lead["owner_refs"] or [])
    names = pair_names(con, debtors[:MAX_PAIRS] + owners[:MAX_PAIRS])
    pairs = [
        {"debtor_ref": d, "owner_ref": o, **grade_pair(con, d, o, names)}
        for d in debtors[:MAX_PAIRS] for o in owners[:MAX_PAIRS]
    ]  # fmt: skip
    order = {"A": 0, "B": 1, "C": 2, "reject": 3}
    pairs.sort(key=lambda p: (order.get(p["grade"], 9), p["debtor_ref"], p["owner_ref"]))
    if len(debtors) > MAX_PAIRS or len(owners) > MAX_PAIRS:
        gaps.append(f"identity graded on the first {MAX_PAIRS} records a side of "
                    f"{len(debtors)} debtor and {len(owners)} owner records")  # fmt: skip

    ids = {_ref(r)[1] for r in debtors}
    # the documents by literal ids: joined on the parties alone, all of instruments is read
    docs = {str(u) for (u,) in con.execute(
        f"SELECT DISTINCT instrument_uid FROM instrument_parties WHERE party_id IN {_in(ids)}"  # noqa: S608
    ).fetchall()} if ids else set()  # fmt: skip
    debts = _rows(con, f"""
        SELECT ip.source_id || ':' || ip.party_id AS debtor_ref, ip.role, i.source_id,
               i.instrument_uid, i.doc_type, i.doc_type_raw, i.recorded_on, i.amount,
               EXISTS (SELECT 1 FROM instrument_refs r WHERE r.source_id = i.source_id
                       AND r.to_uid = i.instrument_uid
                       AND r.ref_type IN ('releases', 'satisfies_judgment'))
               OR coalesce(i.doc_type_raw, '') LIKE '%(satisfied)' AS released
        FROM instrument_parties ip JOIN instruments i USING (source_id, instrument_uid)
        WHERE ip.party_id IN {_in(ids)} AND i.doc_type IN {_in(DEBT_TYPES)}
          AND i.instrument_uid IN {_in(docs)}
        ORDER BY i.recorded_on, i.instrument_uid
    """, []) if docs else []  # noqa: S608  # fmt: skip
    debts = [d for d in debts if d["debtor_ref"] in set(debtors)]
    lots = lots_of(con, ((d["source_id"], d["instrument_uid"]) for d in debts))
    for d in debts:
        d["recorded_against"] = lots.get((d["source_id"], d["instrument_uid"])) or None
    open_debts = [d for d in debts if not d["released"]]
    if any(d["amount"] is None for d in open_debts):
        gaps.append(f"{sum(d['amount'] is None for d in open_debts)} open debts have no "
                    "recorded amount")  # fmt: skip

    parcels = []
    first_debt = lead["first_debt_on"]
    lead_parcels = [str(u) for u in list(lead["parcel_uids"] or [])[:20]]
    refi = same_lender_prior(con, str(lead["state"]), lead_parcels)
    for uid in lead_parcels:
        for rec in show_parcel(con, uid):
            deeds_after = [
                d for d in rec["documents"] if d["doc_type"] == "DEED" and first_debt
                and d["recorded_on"] and d["recorded_on"] > first_debt]  # fmt: skip
            eq = rec.get("equity")
            parcels.append({
                "parcel_uid": uid, "source_id": rec["source_id"],
                "situs": ", ".join(str(x) for x in (rec["situs_line1"], rec["situs_city"],
                                                     rec["situs_zip"]) if x),
                "tax_year": rec["tax_year"], "appraised_total": rec["appraised_total"],
                "assessed_value": rec["assessed_value"], "homestead": rec["homestead"],
                "equity": eq,
                # who the tax roll names as paying for a mortgage: not a recorded mortgage
                **({"lender_listing": rec["lender_listing"]}
                   if rec.get("lender_listing") else {}),
                "tax_delinquency": rec["tax_delinquency"], "value_parts": rec["value_parts"],
                "owner_types": rec["owner_types"],
                # every value by basis, source and year, and the latest year's spread per basis
                "values_by_year": rec["values_by_year"],
                "value_latest_year": rec["value_summary"]["latest_year"],
                # what each owner's printed name states about a trust
                "owner_trust_facts": [{"ref": o["ref"], **f} for o in rec["owners"]
                                      for f in o["trust_facts"]],
                "deeds_after_first_debt": [
                    {"instrument_uid": d["instrument_uid"], "recorded_on": d["recorded_on"],
                     "parties": d["parties"]} for d in deeds_after],
                "open_liens_recorded_against": [
                    d["instrument_uid"] for d in rec["documents"]
                    if d["doc_type"] in DEBT_TYPES and not d["released"]],
                # open mortgages whose lender (same name) recorded an earlier mortgage on the
                # parcel: a refinance (earlier one paid, release maybe missing) or two loans
                # that stack; the search does not say which
                "open_mortgages_same_lender_prior": refi.get(uid, []),
                # equity.bankruptcy_facts about the parcel: co_owner_in_bankruptcy (a lead)
                "bankruptcy_facts": rec.get("bankruptcy_facts", []),
                **parcel_context_facts(con, uid, rec, [lead["name_key"]], lead["state"]),
            })  # fmt: skip
            if eq is None and rec["appraised_total"] is None and rec["assessed_value"] is None:
                gaps.append(f"{uid}: no value in the source, equity unknown")
            elif eq is None:
                gaps.append(f"{uid}: no recorder data in the index, senior mortgages unknown")
            elif eq.get("principal_unknown"):
                gaps.append(f"{uid}: an open mortgage has no recorded amount")
            named = [x for x in rec.get("lender_listing", [])
                     if x["listing_kind"] in ("tax_service", "lender_name", "code")]  # fmt: skip
            if named and not (eq or {}).get("open_mortgages"):
                gaps.append(f"{uid}: the tax roll names a mortgage payer "
                            f"({named[0].get('code_name') or named[0]['listed_as']}, "
                            f"{named[0]['source_id']}) but no open "
                            "mortgage is in the index")  # fmt: skip
            if rec["homestead"] is None:
                gaps.append(f"{uid}: homestead status not in the source")
            gaps += owner_dates.gaps(uid, rec["owners"])

    cases = []
    bk_facts: dict[tuple[Any, ...], dict[str, Any]] = {
        (f["fact"], f["subject_id"], f["related_id"]): f
        for p in parcels for f in p["bankruptcy_facts"]}  # fmt: skip
    # Debts owed to the debtor, keyed by (kind, party ref, record): debtor records under the
    # same name key list the same rows, so each is kept once, with the first record's ref.
    owed: dict[tuple[str, str, str], dict[str, Any]] = {}
    exempt: dict[str, dict[str, Any]] = {}
    for ref in debtors[:MAX_PAIRS]:
        e = show(con, ref)
        if e is not None:
            for x in e.exempt_org_same_name:
                exempt.setdefault(x["ref"], {"debtor_ref": ref, **x, "match": "same_name_key"})
            cases += [{"debtor_ref": ref, **c} for c in e.cases]
            bk_facts.update({(f["fact"], f["subject_id"], f["related_id"]): f
                             for f in e.bankruptcy_facts})  # fmt: skip
            for h in e.held_as_creditor:
                owed.setdefault((h["kind"], h["ref"], h["record_uid"]),
                                {"debtor_ref": ref, **h, "match": "same_name_key"})  # fmt: skip
    state = str(lead["state"])
    law = _law(state, config_dir)
    if not law["confirmed"].get("judgment_enforceable_years"):
        gaps.append(f"{state}: judgment enforcement period not confirmed in config/sol.yaml")

    sol_years = law["confirmed"].get("judgment_enforceable_years")
    years_left = None
    if sol_years and first_debt:
        years_left = round(float(sol_years) - (as_of - first_debt).days / 365.25, 2)
    bk_open, bk_discharged = bankruptcy_state(cases, lead["matcher_bankruptcy"])
    factors = {  # named as in config/scoring.yaml; None = unknown here, not zero
        # null when open debts state no amount: unknown, not zero
        "open_amount": sum(known) if (known := [float(d["amount"]) for d in open_debts
                                               if d["amount"] is not None]) or not open_debts
        else None,
        "parcel_value": lead["parcel_value"],
        "parcels": lead["owned_parcels"],
        "court_judgment": int(any(d["doc_type"] in ("JUDGMENT_LIEN", "ABSTRACT_OF_JUDGMENT")
                                  for d in open_debts) or any(c.get("judgment_on")
                                                              for c in cases)),
        "charged_off_loan": None,
        "tax_debt": int(any(d["doc_type"].startswith("TAX_LIEN") for d in open_debts)),
        "bankruptcy_open": bk_open,
        "bankruptcy_discharged": bk_discharged,
        "transfers_after_debt": lead["deeds_after_debt"],
        "nominee_transfer": None,
        "sol_years_left": years_left,
    }  # fmt: skip
    sheet = {
        "sheet_version": SHEET_VERSION,
        "as_of": as_of.isoformat(),
        "lead_id": lead_id,
        "lead": lead,
        "identity": pairs,
        "debts": debts,
        "parcels": parcels,
        "cases": cases,
        # equity.bankruptcy_facts on the debtor records, their cases and documents
        "bankruptcy_facts": [bk_facts[k] for k in sorted(bk_facts, key=str)],
        # search.held_as_creditor on the debtor records, in --show's order
        "held_as_creditor": list(owed.values()),
        # search.exempt_org_same_name on the debtor records: IRS EO BMF organizations of the
        # same name (a lead, not identity)
        "exempt_org_same_name": [exempt[k] for k in sorted(exempt)],
        "law": law,
        "factors": factors,
        "gaps": sorted(set(gaps)),
        "suppression_checked": keys is not None,
    }
    body = json.dumps(sheet, sort_keys=True, default=str)
    sheet["sheet_sha256"] = hashlib.sha256(body.encode()).hexdigest()
    return sheet


def top_leads(con: duckdb.DuckDBPyConnection, state: str, n: int,
              suppression_dir: Path | None = None) -> list[int]:  # fmt: skip
    """The state's best-ranked A/B leads, without names on a suppression list."""
    sql = (
        "SELECT lead_id, debtor_name FROM leads WHERE state = ? AND grade IN ('A', 'B') "  # noqa: S608
        + not_restricted_refs("debtor_refs")
        + " "
        "ORDER BY grade, net_equity_known DESC NULLS LAST, debt_amount DESC NULLS LAST"
    )
    keys = suppression_keys(suppression_dir)
    out: list[int] = []
    cur = con.execute(sql, [state.upper()])
    while len(out) < n and (rows := cur.fetchmany(1000)):
        out += [int(r[0]) for r in rows if not suppressed(r[1], keys)]
    return out[:n]


def write_sheets(con: duckdb.DuckDBPyConnection, ids: list[int], out: Path,
                 suppression_dir: Path | None = None,
                 action_log: Path | None = None) -> dict[str, int]:  # fmt: skip
    """One <lead_id>.json per lead under out; a suppressed lead is not written. Recorded in
    the action log (equity.security.log_action: counts only)."""
    from equity.security import log_action

    out.mkdir(parents=True, exist_ok=True)
    counts = {"written": 0, "suppressed": 0, "missing": 0}
    for lid in ids:
        sheet = fact_sheet(con, lid, suppression_dir=suppression_dir)
        if sheet is None or sheet.get("suppressed"):
            counts["missing" if sheet is None else "suppressed"] += 1
            continue
        (out / f"{lid}.json").write_text(json.dumps(sheet, indent=1, default=str))
        counts["written"] += 1
    log_action("fact_sheets", out, counts["written"], counts["suppressed"],
               suppression_keys(suppression_dir) is not None, "internal_review",
               log=action_log)  # fmt: skip
    return counts


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("lead_id", nargs="*", type=int)
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    ap.add_argument("--state", help="with --top: the state's best-ranked A/B leads")
    ap.add_argument("--top", type=int, default=0)
    ap.add_argument("--out", type=Path, help="write one <lead_id>.json per sheet here")
    args = ap.parse_args(argv)
    con = connect(args.db, read_only=True)
    ids = list(args.lead_id)
    if args.state and args.top:
        ids += top_leads(con, args.state, args.top)
    if not ids:
        ap.error("give lead ids, or --state and --top")
    out = args.out or (OUT if len(ids) > 1 else None)
    if out is not None:
        print(f"{out}: {write_sheets(con, ids, out)}")
        return 0
    for lid in ids:
        sheet = fact_sheet(con, lid)
        if sheet is None:
            print(f"no lead {lid}", file=sys.stderr)
            continue
        print(json.dumps(sheet, indent=1, default=str))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
