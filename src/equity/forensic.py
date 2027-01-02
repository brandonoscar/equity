"""Forensic asset tracing over the search index: the evidence a judgment-recovery investigator
assembles, gathered by fixed rules. It lists facts and named signs; it never concludes that a
transfer was fraudulent or that two records are one person. Those are a lawyer's and a
court's calls, made on the documents.

    uv run python -m equity.forensic --stack <parcel_uid> [--lien <instrument_uid>] [--as-of D]
    uv run python -m equity.forensic --badges <source_id:party_id>
    uv run python -m equity.forensic --ring <source_id:party_id>
    uv run python -m equity.forensic --timeline <source_id:party_id>
    uv run python -m equity.forensic --household <source_id:party_id>
    uv run python -m equity.forensic --portfolios OH [--min-leads 3]

stack       every encumbrance recorded against a parcel by recording date, released or open,
            and for a given lien: what is senior to it (recorded earlier), what is junior,
            and the equity behind it net of only the senior debt; each encumbrance with its
            assignments and holder of record, release status, renewal or re-recording
            links, the mortgages the debtor granted between two recordings of a recorded
            judgment (mortgages_between_recordings; no lapse inferred) and who the deed
            chain vests the parcel in on its recording date
            (--csv writes the open positions with them); with --as-of, the stack on that
            date (documents and releases recorded on or before it; AS_OF_RULE). Each carries
            a kind: mortgage, debt, or land_contract (a recorded LAND_CONTRACT: the vendor, its
            grantor, is listed as the secured party and the vendee, its grantee, as the
            debtor side; ahead of a lien it is subtracted only at an amount the record
            states, and one with no stated amount is listed without making the equity
            unknown: no balance is guessed)
badges      deeds out by the debtor's name in the state, from 180 days before the first
            debt on, each with the UVTA-style badges the records show (badges below)
ring        businesses the debtor's name holds a role in, their parcels, whether they were
            formed after the debt, and deeds from the debtor into them
timeline    one dated list of the debtor's documents, cases, judgments, bankruptcy events,
            business formations and deeds on parcels the name owns
household   other owners at the debtor's mailing address, and the same name owning in other
            states with the same mailing ZIP: labelled leads, not identity
portfolios  creditors holding open judgments against graded (A/B) leads with equity: who
            holds the paper worth buying

Badges on a deed (a sign is a reason to look, not a finding):
  same_name_grantee   a grantee has the debtor's exact name_key (to a trust, a new form)
  shares_name_word    a grantee person shares a 3+ letter name word with the debtor (a
                      relative, maybe; common surnames make this weak)
  grantee_org         a grantee is an organization
  grantee_run_by_debtor  a grantee organization's registry lists a role holder with the
                      debtor's name_key (member, manager, officer, agent)
  grantee_at_debtor_address  a grantee's address is the debtor's address
  no_consideration    no consideration recorded
  nominal             consideration at or below rules.yaml nominal_consideration_max (only
                      when the owner has set it; otherwise this badge is never given)
  quitclaim           the raw document type reads as a quitclaim
  debtor_still_listed the debtor's name is still a listed owner of the parcel in a snapshot
                      observed after the deed (possession or tax mailing kept)
  shortly_before_debt recorded within 180 days before the first debt
  within_year_of_debt recorded within 365 days after the first debt

Badges are screens (thresholds and judgment words: docs/definitions.md "Searches"). Each deed
also carries `facts`: the derived facts of docs/definitions.md "Transfers" that the index can
compute exactly, under the same names, with no threshold applied:
  deed_consideration                   consideration printed on the deed (absent: none)
  deed_days_after_judgment             [{judgment, days}] from each judgment against the
                                       debtor's name in the state (recorded judgment liens and
                                       abstracts, and court judgments) to the deed
  grantee_shares_mailing_address       a grantee's address is the grantor's (street and ZIP)
  grantor_holds_grantee_registry_role  the registry role the debtor's name holds in a company
                                       grantee (absent: none)
  grantee_company_age_days             days from a company grantee's formation to the deed
grantee_shares_surname and grantor_still_mailing_address are not given: names in the index
are not split into given name and surname, and owner snapshots are not tax mailing records.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any

import duckdb

from equity import chain_of_title
from equity.config import _load
from equity.matching import lien_order, same_debt
from equity.matching.holders import holder_of_record
from equity.mortgage_search import county_searched
from equity.search import (
    DEBT_TYPES,
    _doc_table,
    _in,
    _named,
    _parcel_records,
    _rows,
    addresses_by_id,
    names_by_party,
)
from equity.search_index import (
    DEFAULT_DB,
    connect,
    not_restricted,
    not_restricted_refs,
    restricted_ref,
)

MORTGAGES = ("MORTGAGE", "DEED_OF_TRUST")
# A recorded land contract (contract for deed, installment land contract, memorandum): listed
# beside the mortgages as kind land_contract, its vendor shown as the secured party.
LAND_CONTRACTS = ("LAND_CONTRACT",)
ENCUMBRANCES = (*MORTGAGES, *DEBT_TYPES, *LAND_CONTRACTS)
# Senior whatever their recording date (property and state tax liens, by statute). A federal
# tax lien ranks by its filing date against an earlier judgment lien (26 U.S.C. 6323(a)).
TAX_LIENS = ("TAX_LIEN_STATE",)
QUITCLAIM_WORDS = ("QUIT", "QCD", "Q/C", "Q C D")
BEFORE_DAYS = 180
AFTER_DAYS = 365
AS_OF_RULE = (
    "valid time is the recording date: a document counts on the date when it was recorded on "
    "or before it (same day included: the index has no time of day), and a lien is released "
    "on the date only when a release or satisfaction pointing at it was recorded on or before "
    "it. The index keeps no transaction-time history of documents (when a row was loaded or "
    "corrected), so this is today's records cut to the date, not what the records showed on "
    "the date: a document recorded by then but loaded later is counted"
)


def nominal_max(config_dir: Path | None = None) -> float | None:
    """rules.yaml transfer_flags.nominal_consideration_max (Brandon's), or None if unset."""
    value = (_load("rules.yaml", config_dir).get("transfer_flags") or {}).get(
        "nominal_consideration_max")  # fmt: skip
    return None if value is None else float(value)


def _split(ref: str) -> tuple[str, str]:
    src, _, pid = ref.partition(":")
    return src, pid


def _party(con: duckdb.DuckDBPyConnection, ref: str) -> dict[str, Any] | None:
    """The party behind a ref, or None (also for a restricted source: search_index)."""
    if restricted_ref(ref):
        return None
    src, pid = _split(ref)
    rows = _named(con, [(src, pid)],
                  "source_id, party_id, raw_name, name_key, party_kind, address_id")  # fmt: skip
    st = con.execute("SELECT state FROM sources WHERE source_id = ?", [src]).fetchone()
    for r in rows:
        r["state"] = st[0] if st else None
    if not rows:
        return None
    a = addresses_by_id(con, [rows[0]["address_id"]]).get(rows[0]["address_id"], {})
    return {**rows[0], **{k: a.get(k) for k in ("line1", "city", "zip5", "street")}}


# A record whose printed name ends in another generation (JR, SR, III) than the debtor's is
# another person; name_key drops the suffix, so it is compared here. Its parameter is the name.
SAME_GENERATION = "coalesce(name_suffix(n.raw_name) = name_suffix(?), true)"


def _same_name(
    con: duckdb.DuckDBPyConnection, key: str, state: str, name: str | None = None
) -> list[tuple[str, str]]:
    """Every record with this exact name_key in the state (source_id, party_id); with `name`
    (as printed), none of another generation."""
    sql = f"""
        SELECT n.source_id, n.party_id FROM names n JOIN sources s USING (source_id)
        WHERE n.name_key = ? AND s.state = ? AND {SAME_GENERATION}
          {not_restricted("n.source_id")}"""  # noqa: S608
    rows = con.execute(sql, [key, state, name]).fetchall()
    return [(str(a), str(b)) for a, b in rows]


def _first_debt(con: duckdb.DuckDBPyConnection, records: list[tuple[str, str]]) -> date | None:
    ids = {p for _s, p in records}
    if not ids:
        return None
    rows = con.execute(f"""
        SELECT ip.source_id, ip.party_id, min(i.recorded_on)
        FROM instrument_parties ip JOIN instruments i USING (source_id, instrument_uid)
        WHERE ip.party_id IN {_in(ids)} AND i.doc_type IN {_in(DEBT_TYPES)}
          AND ip.role IN ('debtor', 'borrower', 'grantor')
        GROUP BY 1, 2""").fetchall()  # noqa: S608  # fmt: skip
    mine = set(records)
    dates = [d for s, p, d in rows if (str(s), str(p)) in mine and d is not None]
    dates += [on for _ref, on in _judgments(con, records)]  # a court judgment is a debt too
    return min(dates) if dates else None


def _judgments(
    con: duckdb.DuckDBPyConnection, records: list[tuple[str, str]]
) -> list[tuple[str, date]]:
    """[(ref, date)] of the judgments against these records: recorded judgment liens and
    abstracts (recording date) and court judgments (entry date), oldest first."""
    ids = {p for _s, p in records}
    if not ids:
        return []
    mine = set(records)
    recorded = con.execute(f"""
        SELECT ip.source_id, ip.party_id, i.instrument_uid, i.recorded_on
        FROM instrument_parties ip JOIN instruments i USING (source_id, instrument_uid)
        WHERE ip.party_id IN {_in(ids)} AND ip.role IN ('debtor', 'borrower', 'grantor')
          AND i.doc_type IN ('JUDGMENT_LIEN', 'ABSTRACT_OF_JUDGMENT')
          AND i.recorded_on IS NOT NULL""").fetchall()  # noqa: S608  # fmt: skip
    entered = con.execute(f"""
        SELECT cp.source_id, cp.party_id, j.case_uid, j.entered_on
        FROM case_parties cp JOIN judgments j USING (source_id, case_uid)
        WHERE cp.party_id IN {_in(ids)} AND cp.role IN ('debtor', 'defendant')
          AND j.entered_on IS NOT NULL""").fetchall()  # noqa: S608  # fmt: skip
    out = {(f"{s}:{u}", on) for s, p, u, on in recorded + entered if (str(s), str(p)) in mine}
    return sorted(out, key=lambda x: (x[1], x[0]))


def org_records(
    con: duckdb.DuckDBPyConnection, org_name: str, state: str
) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """Party records and registered businesses in the state whose name is this organization
    by org_key (punctuation and legal form ignored): ([(source_id, party_id)],
    [(source_id, sos_id)]). Candidates come from name_words (every org_key word present)."""
    row = con.execute("SELECT org_key(?)", [org_name]).fetchone()
    target = str(row[0]) if row and row[0] else ""
    words = [w for w in target.split(" ") if len(w) >= 2]
    if not words:
        return [], []
    keys = [str(r[0]) for r in con.execute(f"""
        SELECT name_key FROM name_words WHERE word IN {_in(words)}
        GROUP BY name_key HAVING count(DISTINCT word) = {len(words)}""").fetchall()]  # noqa: S608  # fmt: skip
    if not keys:
        return [], []
    parties = con.execute(f"""
        SELECT n.source_id, n.party_id FROM names n JOIN sources s USING (source_id)
        WHERE n.name_key IN {_in(keys)} AND s.state = ? AND org_key(n.raw_name) = ?
          {not_restricted("n.source_id")}
    """, [state, target]).fetchall()  # noqa: S608  # fmt: skip
    firms = con.execute(f"""
        SELECT b.source_id, b.sos_id FROM businesses b JOIN sources s USING (source_id)
        WHERE b.name_key IN {_in(keys)} AND s.state = ? AND org_key(b.name) = ?
    """, [state, target]).fetchall()  # noqa: S608  # fmt: skip
    return ([(str(a), str(b)) for a, b in parties], [(str(a), str(b)) for a, b in firms])


# -- (1) lien priority stack ------------------------------------------------------------------


def _assignment_chains(
    con: duckdb.DuckDBPyConnection, docs: list[dict[str, Any]], as_of: date | None = None
) -> None:
    """Each document's assignments, oldest first: the recorded documents that cite it as
    assigned (instrument_refs assigns), with their assignors and assignees as printed. An
    assignment with no assignee of record lists none. With as_of, only the assignments
    recorded on or before it (one with no recording date loaded is left out)."""
    cut = "" if as_of is None else "AND i.recorded_on <= ?"
    refs = _rows(con, f"""
        SELECT r.source_id, r.to_uid, r.from_uid, i.recorded_on FROM instrument_refs r
        LEFT JOIN instruments i ON i.source_id = r.source_id AND i.instrument_uid = r.from_uid
        WHERE r.ref_type = 'assigns' AND r.from_uid IS NOT NULL
          AND r.to_uid IN {_in(d["instrument_uid"] for d in docs)} {cut}
        ORDER BY i.recorded_on NULLS LAST, r.from_uid""", [] if as_of is None else [as_of])  # noqa: S608  # fmt: skip
    roles = _rows(con, f"""
        SELECT source_id, instrument_uid, party_id, role FROM {_doc_table(con)}
        WHERE role IN ('assignor', 'assignee')
          AND instrument_uid IN {_in(r["from_uid"] for r in refs)}""", [])  # noqa: S608  # fmt: skip
    who = names_by_party(con, {(r["source_id"], r["party_id"]) for r in roles})

    def named(src: str, uid: str, role: str) -> list[str]:
        return sorted({who[(r["source_id"], r["party_id"])] for r in roles
                       if (r["source_id"], r["instrument_uid"], r["role"]) == (src, uid, role)
                       and (r["source_id"], r["party_id"]) in who})  # fmt: skip

    for d in docs:
        d["assignments"] = [
            {"instrument_uid": r["from_uid"], "recorded_on": r["recorded_on"],
             "assignors": named(r["source_id"], r["from_uid"], "assignor"),
             "assignees": named(r["source_id"], r["from_uid"], "assignee")}
            for r in refs if (r["source_id"], r["to_uid"]) == (d["source_id"], d["instrument_uid"])
        ]  # fmt: skip


# Roles that name a release's or mortgage's lender side, read by release_links.
RELEASE_LENDER_ROLES = ("lender", "creditor")


def _papers_across_lots(
    con: duckdb.DuckDBPyConnection,
    parcel: str,
    releases: list[dict[str, Any]],
    as_of: date | None = None,
) -> list[dict[str, Any]]:
    """The loans and releases of the other lots these releases cover, then of the lots the
    releases found there cover, to the end: one of those loans may be what a release pays. A
    release that cites its loan leads nowhere. With as_of, only papers recorded by then."""
    cut = "" if as_of is None else "AND i.recorded_on <= ?"
    day = [] if as_of is None else [as_of]
    out: list[dict[str, Any]] = []
    seen, look = {parcel}, {str(r["instrument_uid"]) for r in releases}
    asked: set[str] = set()
    while look:
        asked |= look
        lots = {str(r["parcel_uid"]) for r in _rows(con, f"""
            SELECT DISTINCT parcel_uid FROM instrument_parcels
            WHERE instrument_uid IN {_in(look)} AND instrument_uid NOT IN (
                SELECT from_uid FROM instrument_refs
                WHERE ref_type = 'releases' AND from_uid IN {_in(look)})""", [])} - seen  # noqa: S608  # fmt: skip
        if not lots:
            break
        seen |= lots
        found = _rows(con, f"""
            SELECT DISTINCT i.source_id, i.instrument_uid, i.doc_type, i.recorded_on, x.parcel_uid
            FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
            WHERE i.doc_type IN {_in((*MORTGAGES, "RELEASE"))} AND x.parcel_uid IN {_in(lots)}
              {cut}""", day)  # noqa: S608  # fmt: skip
        out += found
        look = {str(d["instrument_uid"]) for d in found if d["doc_type"] == "RELEASE"} - asked
    return out


def _party_releases(
    con: duckdb.DuckDBPyConnection,
    docs: list[dict[str, Any]],
    parcel: str,
    as_of: date | None = None,
) -> None:
    """Releases on the parcel that cite nothing, tied to its mortgages by the weekly match's
    own rule (equity.matching.release_links), so the stack and the match agree. Each mortgage
    gets release_link: None when no such release could pay it, else status released_parties
    (the records leave no other reading; `released` is set) or one_of_n (a release pays one
    of `candidates` mortgages, which one is unknown: it stays unreleased), the release_uid
    when only one release can pay it, basis (lender, assignee, mers, purchase, doubt) and the
    group's release count. With as_of, only releases recorded on or before it."""
    from equity.matching import release_links

    mtgs = [d for d in docs if d["doc_type"] in MORTGAGES]
    for d in mtgs:
        d["release_link"] = None
    stored = _stored_payoffs(con, mtgs, as_of)
    mtgs = [d for d in mtgs if d["source_id"] not in stored]
    if not mtgs:
        return
    cut = "" if as_of is None else "AND i.recorded_on <= ?"
    rels = _rows(con, f"""
        SELECT i.source_id, i.instrument_uid, i.recorded_on
        FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
        WHERE x.parcel_uid = ? AND i.doc_type = 'RELEASE' {cut}""",  # noqa: S608
        [parcel] if as_of is None else [parcel, as_of])  # fmt: skip
    rels = [x for x in rels if x["source_id"] not in stored]
    if not rels:
        return
    other = _papers_across_lots(con, parcel, rels, as_of)
    loans = [d for d in other if d["doc_type"] != "RELEASE"]
    _assignment_chains(con, loans, as_of)
    uids = [d["instrument_uid"] for d in [*mtgs, *rels, *other]]
    lots = [parcel, *{d["parcel_uid"] for d in other}]
    deeds = _rows(con, f"""
        SELECT i.source_id, i.instrument_uid, i.recorded_on, p.party_id, p.role, x.parcel_uid
        FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
        JOIN {_doc_table(con)} p USING (source_id, instrument_uid)
        WHERE x.parcel_uid IN {_in(lots)} AND i.doc_type = 'DEED'
          AND p.role IN ('grantee', 'grantor')""", [])  # noqa: S608  # fmt: skip
    cited = _rows(con, f"""
        SELECT DISTINCT to_uid, from_uid FROM instrument_refs WHERE ref_type = 'releases'
          AND (to_uid IN {_in(uids)} OR from_uid IN {_in(uids)})""", [])  # noqa: S608  # fmt: skip
    roles = _rows(con, f"""
        SELECT source_id, instrument_uid, party_id, role FROM {_doc_table(con)}
        WHERE role IN {_in(("borrower", *RELEASE_LENDER_ROLES))}
          AND instrument_uid IN {_in(uids)}""", [])  # noqa: S608  # fmt: skip
    who = names_by_party(con, {(r["source_id"], r["party_id"]) for r in [*roles, *deeds]})
    names = [(r["instrument_uid"], "borrower" if r["role"] == "borrower" else "lender",
              who[(r["source_id"], r["party_id"])])
             for r in roles if (r["source_id"], r["party_id"]) in who]  # fmt: skip
    assignees = [(d["instrument_uid"], n) for d in [*mtgs, *loans]
                 for a in d.get("assignments", []) for n in a["assignees"]]  # fmt: skip
    links = release_links.for_lot(
        [(d["instrument_uid"], d["recorded_on"]) for d in mtgs],
        [(r["instrument_uid"], r["recorded_on"]) for r in rels],
        names,
        assignees,
        [(str(c["to_uid"]), str(c["from_uid"])) for c in cited],
        [(d["instrument_uid"], d["recorded_on"], d["role"], who[(d["source_id"], d["party_id"])],
          None if d["parcel_uid"] == parcel else d["parcel_uid"])
         for d in deeds if (d["source_id"], d["party_id"]) in who],
        sorted({(d["instrument_uid"], d["source_id"]) for d in [*mtgs, *rels, *other]}),
        [(d["instrument_uid"], d["parcel_uid"],
          "RELEASE" if d["doc_type"] == "RELEASE" else "MORTGAGE", d["recorded_on"])
         for d in other],
    )  # fmt: skip
    for d in mtgs:
        got = links.get(d["instrument_uid"])
        if got is None:
            continue
        status, release, basis, candidates, releases = got
        d["release_link"] = {"status": status, "release_uid": release, "basis": basis,
                             "candidates": candidates, "releases": releases}  # fmt: skip
        if status == "released_parties":
            d["released"] = True


def _stored_payoffs(
    con: duckdb.DuckDBPyConnection, mtgs: list[dict[str, Any]], as_of: date | None
) -> set[str]:
    """Set release_link from payoff_links on the mortgages of the sources that table covers, and
    return those sources: release_links' lot rule is not run on them, since it would take a
    partial release or a refinance's payoff for theirs. 'paid' there reads released_parties;
    its other statuses (likely_paid, recent_loan, one_of_n) leave the mortgage open.
    With as_of, a link whose payoffs were all recorded later is left out; a mortgage paid by an
    unknown one of several payoffs, some recorded by then and some not, reads date_unknown and
    stays open."""
    has = con.execute(
        "SELECT count(*) FROM duckdb_tables() WHERE table_name = 'payoff_links'"
    ).fetchone()  # fmt: skip
    if not mtgs or not has or not has[0]:
        return set()
    covered = {str(r[0]) for r in con.execute(f"""
        SELECT DISTINCT source_id FROM payoff_links
        WHERE source_id IN {_in(d["source_id"] for d in mtgs)}""").fetchall()}  # noqa: S608  # fmt: skip
    if not covered:
        return covered
    rows = {(r["source_id"], r["mortgage_uid"]): r for r in _rows(con, f"""
        SELECT * FROM payoff_links
        WHERE mortgage_uid IN {_in(d["instrument_uid"] for d in mtgs)}""", [])}  # noqa: S608  # fmt: skip
    for d in mtgs:
        r = rows.get((d["source_id"], d["instrument_uid"]))
        if r is None:
            continue
        status = "released_parties" if r["status"] == "paid" else r["status"]
        if as_of is not None and r["status"] == "paid":
            # its row in instrument_refs names no payoff when several fit, which reads undated
            d["release_without_date"] = False
            d["release_recorded_on"] = d.get("release_recorded_on") or r["last_on"]
        if as_of is not None and (r["first_on"] is None or r["first_on"] > as_of):
            continue
        if as_of is not None and status == "released_parties" and r["last_on"] > as_of:
            status = "date_unknown"
        d["release_link"] = {"status": status, "release_uid": r["release_uid"],
                             "basis": r["basis"], "candidates": r["candidates"],
                             "releases": r["releases"], "last_on": r["last_on"]}  # fmt: skip
        if status == "released_parties":
            d["released"] = True
    return covered


def _lien_party_releases(
    con: duckdb.DuckDBPyConnection,
    docs: list[dict[str, Any]],
    parcel: str,
    as_of: date | None = None,
) -> None:
    """Releases on the parcel that cite nothing, tied to its association and statutory liens by
    both names (equity.matching.lien_releases). Such a lien gets release_link as a mortgage does
    (_party_releases), basis both_names. Needs _party_releases first: a release that pays a
    mortgage, or may, pays no lien here."""
    from equity.matching import lien_releases as lr

    liens = [d for d in docs if d["doc_type"] in lr.LIEN_TYPES]
    for d in liens:
        d["release_link"] = None
    if not liens:
        return
    cut, params = ("", []) if as_of is None else ("AND i.recorded_on <= ?", [as_of])
    rels = _rows(con, f"""
        SELECT i.source_id, i.instrument_uid, i.recorded_on
        FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
        WHERE x.parcel_uid = ? AND i.doc_type = 'RELEASE'
          AND i.source_id IN {_in(d["source_id"] for d in liens)} {cut}""",  # noqa: S608
        [parcel, *params])  # fmt: skip
    if not rels:
        return
    papers = [*liens, *rels, *(d for d in docs if d["doc_type"] in MORTGAGES)]
    uids = [d["instrument_uid"] for d in papers]
    cited = {(r["source_id"], u) for r in _rows(con, f"""
        SELECT source_id, to_uid, from_uid FROM instrument_refs WHERE ref_type = 'releases'
          AND (to_uid IN {_in(uids)} OR from_uid IN {_in(uids)})""", [])  # noqa: S608
        for u in (r["to_uid"], r["from_uid"])}  # fmt: skip
    roles = _rows(con, f"""
        SELECT source_id, instrument_uid, party_id, role FROM {_doc_table(con)}
        WHERE instrument_uid IN {_in(uids)}""", [])  # noqa: S608  # fmt: skip
    keyed = {(n["source_id"], n["party_id"]): str(n["name_key"]) for n in _named(
        con, [(r["source_id"], r["party_id"]) for r in roles],
        "source_id, party_id, name_key, name_flag")
        if n["name_key"] and n["name_flag"] in (None, "government")}  # fmt: skip

    def names(d: dict[str, Any], *only: str) -> frozenset[str]:
        return frozenset(
            keyed[(r["source_id"], r["party_id"])] for r in roles
            if (r["source_id"], r["instrument_uid"]) == (d["source_id"], d["instrument_uid"])
            and (not only or r["role"] in only) and (r["source_id"], r["party_id"]) in keyed
        )  # fmt: skip

    # a release naming a mortgage's two sides may be that mortgage's
    loans = [(names(d, *MORTGAGOR_ROLES), names(d, "lender"), d["recorded_on"])
             for d in docs if d["doc_type"] in MORTGAGES]  # fmt: skip

    def of_a_loan(r: dict[str, Any]) -> bool:
        mine = names(r)
        return any(b & mine and k & mine and on is not None and r["recorded_on"] is not None
                   and on <= r["recorded_on"] for b, k, on in loans)  # fmt: skip

    for src in sorted({d["source_id"] for d in liens}):
        links = lr.link(
            [lr.Lien(d["instrument_uid"], d["recorded_on"], names(d, *HOLDS), names(d, *OWES))
             for d in liens if d["source_id"] == src and not d["released"]
             and (src, d["instrument_uid"]) not in cited],
            [lr.Release(r["instrument_uid"], r["recorded_on"], names(r)) for r in rels
             if r["source_id"] == src and (src, r["instrument_uid"]) not in cited
             and not of_a_loan(r)])  # fmt: skip
        for d in liens:
            if d["source_id"] == src and (got := links.get(d["instrument_uid"])) is not None:
                status, release, n, k = got
                d["release_link"] = {"status": status, "release_uid": release,
                                     "basis": "both_names", "candidates": n,
                                     "releases": k}  # fmt: skip
                if status == "released_parties":
                    d["released"] = True


def _county_payoffs(
    con: duckdb.DuckDBPyConnection, docs: list[dict[str, Any]], as_of: date | None = None
) -> None:
    """Payoffs that print no lot (equity.matching.county_payoffs, the counties of
    config/county_payoffs.yaml). The rule needs the printed legal text and the whole county, so
    the stack reads the weekly match's answer (m_mortgage_status, basis county_*) instead of
    working one out: a mortgage with no release_link gets it, with status released_parties
    (`released` is set), one_of_n or maybe_older (its payoffs may pay an older loan: it stays
    unreleased). With as_of, only a payoff recorded on or before it."""
    from equity.matching import county_payoffs

    use = county_payoffs.rules()
    mtgs = [d for d in docs if d["doc_type"] in MORTGAGES and d["source_id"] in use
            and d.get("release_link") is None and not d["released"]]  # fmt: skip
    have = {str(r[0]) for r in con.execute(
        "SELECT column_name FROM duckdb_columns() WHERE table_name = 'm_mortgage_status'"
    ).fetchall()}  # fmt: skip
    if not mtgs or not {"release_basis", "release_note", "party_release_uid"} <= have:
        return
    rows = _rows(con, f"""
        SELECT DISTINCT s.instrument_uid, s.status, s.release_note, s.release_basis,
               s.release_candidates, s.release_group_releases, s.party_release_uid, r.recorded_on
        FROM m_mortgage_status s
        LEFT JOIN instruments r ON r.instrument_uid = s.party_release_uid
        WHERE s.release_basis LIKE 'county_%'
          AND s.instrument_uid IN {_in(d["instrument_uid"] for d in mtgs)}
        ORDER BY ALL""", [])  # noqa: S608  # fmt: skip
    for d in mtgs:
        got = next((r for r in rows if r["instrument_uid"] == d["instrument_uid"]), None)
        if got is None:
            continue
        paid = got["status"] == "released_parties"
        if as_of is not None and (
            not paid or got["recorded_on"] is None or got["recorded_on"] > as_of
        ):
            continue
        d["release_link"] = {
            "status": "released_parties" if paid else got["release_note"],
            "release_uid": got["party_release_uid"], "basis": got["release_basis"],
            "candidates": got["release_candidates"], "releases": got["release_group_releases"],
        }  # fmt: skip
        if paid:
            d["released"] = True


def _judgment_party_releases(
    con: duckdb.DuckDBPyConnection, docs: list[dict[str, Any]], as_of: date | None = None
) -> None:
    """Satisfactions that cite nothing, tied to the stack's recorded judgments by the weekly
    match's own rule (equity.matching.judgment_releases), from the judgment's county records:
    the satisfactions, other judgments and mortgages that name one of its debtors. Each
    judgment not already released gets judgment_release_link: None when no satisfaction could
    pay it, else status paid_parties (labelled "paid, by matching parties"; `released` is set),
    maybe_paid, one_of_n (one of `candidates` judgments is paid, which one is unknown) or
    unclear (its satisfaction could pay another lien instead, such as a mortgage or tax lien),
    with release_uid when one satisfaction pays it in every reading, basis and the group's
    satisfaction count. With as_of, only records on or before it."""
    from equity.matching import judgment_releases as jr

    juds = [d for d in docs if d["doc_type"] in jr.JUDGMENT_TYPES and not d["released"]]
    for d in juds:
        d["judgment_release_link"] = None
    if not juds:
        return
    srcs = sorted({d["source_id"] for d in juds})
    dt = _doc_table(con)
    juids = _in(d["instrument_uid"] for d in juds)
    sql = f"SELECT source_id, party_id FROM {dt} WHERE role IN {_in(jr.DEBTOR_ROLES)} AND instrument_uid IN {juids}"  # noqa: S608, E501
    own = _rows(con, sql, [])
    named = _named(
        con, {(r["source_id"], r["party_id"]) for r in own}, "source_id, party_id, name_key"
    )
    keys = {r["name_key"] for r in named if r["name_key"]}
    if not keys:
        return
    # every party of these sources with one of the debtors' keys (names is sorted by name_key)
    sql = f"SELECT DISTINCT source_id, party_id FROM names WHERE name_key IN {_in(keys)} AND source_id IN {_in(srcs)}"  # noqa: S608, E501
    same = _rows(con, sql, [])
    if not same:
        return
    cut = "" if as_of is None else "AND i.recorded_on <= ?"
    kinds = (*jr.JUDGMENT_TYPES, "RELEASE", *jr.OTHER_LIENS, *jr.OTHER_PAPERS)
    sql = f"""
        SELECT DISTINCT i.source_id, i.instrument_uid, i.doc_type, i.doc_type_raw, i.recorded_on
        FROM instrument_parties ip JOIN instruments i USING (source_id, instrument_uid)
        WHERE ip.party_id IN {_in(r["party_id"] for r in same)}
          AND ip.source_id IN {_in(srcs)} AND ip.role IN {_in(jr.DEBTOR_ROLES)}
          AND i.doc_type IN {_in(kinds)} {cut}"""  # noqa: S608
    recs = _rows(con, sql, [] if as_of is None else [as_of])
    have = {(r["source_id"], r["instrument_uid"]) for r in recs}
    recs += [
        {"source_id": d["source_id"], "instrument_uid": d["instrument_uid"],
         "doc_type": d["doc_type"], "doc_type_raw": d.get("doc_type_raw"),
         "recorded_on": d["recorded_on"]}
        for d in juds if (d["source_id"], d["instrument_uid"]) not in have
    ]  # fmt: skip
    if not any(r["doc_type"] == "RELEASE" for r in recs):
        return
    uids = _in(r["instrument_uid"] for r in recs)
    both = _in((*jr.DEBTOR_ROLES, *jr.CREDITOR_ROLES))
    sql = f"SELECT source_id, instrument_uid, party_id, role FROM {dt} WHERE role IN {both} AND instrument_uid IN {uids} AND source_id IN {_in(srcs)}"  # noqa: S608, E501
    roles = _rows(con, sql, [])
    who = names_by_party(con, {(r["source_id"], r["party_id"]) for r in roles})
    rels = _in(r["instrument_uid"] for r in recs if r["doc_type"] == "RELEASE")
    sql = f"SELECT DISTINCT from_uid, to_uid FROM instrument_refs WHERE from_uid IN {rels} AND source_id IN {_in(srcs)}"  # noqa: S608, E501
    cited = _rows(con, sql, [])
    links = jr.for_records(
        [(r["instrument_uid"],
          "JUDGMENT" if r["doc_type"] in jr.JUDGMENT_TYPES
          else "RELEASE" if r["doc_type"] == "RELEASE"
          else "PAPER" if r["doc_type"] in jr.OTHER_PAPERS else "LIEN",
          r["recorded_on"], r["doc_type_raw"]) for r in recs],
        [(r["instrument_uid"], "debtor" if r["role"] in jr.DEBTOR_ROLES else "creditor",
          who[(r["source_id"], r["party_id"])])
         for r in roles if (r["source_id"], r["party_id"]) in who],
        [(d["instrument_uid"], n) for d in juds
         for a in d.get("assignments", []) for n in a["assignees"]],
        [(str(c["from_uid"]), str(c["to_uid"])) for c in cited],
    )  # fmt: skip
    for d in juds:
        got = links.get(d["instrument_uid"])
        if got is None:
            continue
        status, release, basis, candidates, releases = got
        d["judgment_release_link"] = {
            "status": status, "release_uid": release, "basis": basis, "candidates": candidates,
            "releases": releases,
            "label": {"paid_parties": "paid, by matching parties",
                      "maybe_paid": "maybe paid, by matching parties",
                      "one_of_n": f"one of {candidates} judgments is paid, which one is unknown",
                      "unclear": "a satisfaction may pay it or another recorded paper"}[status],
        }  # fmt: skip
        if status == "paid_parties":
            d["released"] = True


# Full releases only: a partial release does not release the document on a date.
AS_OF_RELEASE_REFS = ("releases", "satisfies_judgment")
# With as_of: each encumbrance's release facts. A release counts on the date only when the
# releasing document is loaded with a recording date on or before it; the '(satisfied)' mark
# some sources print in the document type has no date, so it never counts on a past date.
_RELEASED_AS_OF = f"""
    EXISTS (SELECT 1 FROM instrument_refs r JOIN instruments ri
              ON ri.source_id = r.source_id AND ri.instrument_uid = r.from_uid
            WHERE r.source_id = i.source_id AND r.to_uid = i.instrument_uid
              AND r.ref_type IN {AS_OF_RELEASE_REFS} AND ri.recorded_on <= ?) AS released,
    (SELECT min(ri.recorded_on) FROM instrument_refs r JOIN instruments ri
              ON ri.source_id = r.source_id AND ri.instrument_uid = r.from_uid
            WHERE r.source_id = i.source_id AND r.to_uid = i.instrument_uid
              AND r.ref_type IN {AS_OF_RELEASE_REFS}) AS release_recorded_on,
    EXISTS (SELECT 1 FROM instrument_refs r LEFT JOIN instruments ri
              ON ri.source_id = r.source_id AND ri.instrument_uid = r.from_uid
            WHERE r.source_id = i.source_id AND r.to_uid = i.instrument_uid
              AND r.ref_type IN {AS_OF_RELEASE_REFS} AND ri.recorded_on IS NULL)
    OR coalesce(i.doc_type_raw, '') LIKE '%(satisfied)' AS release_without_date"""  # noqa: S608


def value_on(con: duckdb.DuckDBPyConnection, uid: str, on: date) -> dict[str, Any] | None:
    """The parcel's value for the latest tax year up to the date's year, from the current
    values (parcel_values) or the superseded ones (value_history), current first on a tie;
    None when no value is loaded for those years."""
    rows = _rows(con, """
        SELECT source_id, tax_year, appraised_total, assessed_value FROM (
            SELECT source_id, tax_year, appraised_total, assessed_value, 0 AS ord
            FROM parcel_values WHERE parcel_uid = ?
            UNION ALL
            SELECT source_id, tax_year, appraised_total, assessed_value, 1
            FROM value_history WHERE parcel_uid = ?)
        WHERE tax_year <= ? AND coalesce(appraised_total, assessed_value) IS NOT NULL
        ORDER BY tax_year DESC, ord, source_id LIMIT 1""", [uid, uid, on.year])  # fmt: skip
    if not rows:
        return None
    r = rows[0]
    appraised = r["appraised_total"] is not None
    value = r["appraised_total"] if appraised else r["assessed_value"]
    return {"source_id": r["source_id"], "tax_year": r["tax_year"],
            "basis": "appraised" if appraised else "assessed", "value": value}  # fmt: skip


def _owner_count_on(
    con: duckdb.DuckDBPyConnection, parcel: str, on: date
) -> tuple[int, str | None]:
    """Owners on a date by distinct name: the snapshot owners in force then
    (search.owners_as_of), else the grantees of the last deed recorded by then; (0, None)
    when neither is loaded."""
    from equity.search import owners_as_of

    past = owners_as_of(con, {parcel}, on).get(parcel, {})
    snaps = [o["raw_name"] for o in past.get("snapshot_owners", [])]
    deed = (past.get("last_deed") or {}).get("grantees") or []
    for basis, names in (("snapshot_owners", snaps), ("last_deed_grantees", deed)):
        named = [str(n) for n in names if n]
        if named:
            row = con.execute(
                "SELECT count(DISTINCT name_key(n)) FROM unnest(?::VARCHAR[]) AS t(n)", [named]
            ).fetchone()
            return (int(row[0]) if row else 0), basis
    return 0, None


# instrument_refs types that renew, extend or re-record the document they point at.
RENEWAL_REFS = ("extends", "re_records")
SUBORDINATION_REFS = ("subordinates",)
RELEASE_REFS = ("releases", "satisfies_judgment", "partial_release")


def _release_and_renewal(
    con: duckdb.DuckDBPyConnection,
    docs: list[dict[str, Any]],
    as_of: date | None = None,
    parcel: str | None = None,
) -> None:
    """Each document's release status, its partial releases, and its renewal or re-recording
    links, from instrument_refs as recorded (nothing inferred):

      release_status  released                  a release or satisfaction points at it, or
                                                its raw type reads '(satisfied)'
                      released_by_parties       a release that cites nothing pays it, by
                                                release_links (_party_releases) or
                                                county_payoffs (_county_payoffs), or a
                                                satisfaction pays the judgment, by
                                                judgment_releases (_judgment_party_releases):
                                                "paid, by matching parties"
                      partial_release_frees_this_parcel  a partial release that is itself
                                                recorded against `parcel` points at it, so the
                                                lien is discharged as to this lot (a lien
                                                released one lot at a time, e.g. NYC ACRIS).
                                                `released` is set true for this parcel.
                      partial_release_recorded  only a partial release points at it, and none
                                                is recorded against this parcel (it frees
                                                another lot, or no lot is linked)
                      released_with_its_debt    another recording of the same debt is released
                                                after this one was recorded (_debts)
                      no_release_linked         none does, and its source links releases to
                                                the documents they release
                      source_links_no_releases  none does, and its source links no release to
                                                any document: a release may exist unlinked
      partial_releases  the partial releases pointing at it (when one of these is itself
                        recorded against `parcel`, the status is partial_release_frees_this_parcel
                        and `released` is set true for this lot)
      renewal_links     extends / re_records refs: the documents that renew or re-record it
                        (direction 'by') and the documents it renews or re-records ('of')
      subordination_links  subordinates refs as recorded: the subordination documents that
                        point at it (direction 'by') and, on a subordination document, the
                        documents it
                        names ('of'). The document cited may be the lien put behind or the new
                        loan moved ahead: _lien_order reads which from the two sides' names

    With as_of, a partial release or a renewal recorded after the date, or with no recording
    date, is left out (AS_OF_RULE); release_status then reads by the as-of `released`.
    """
    if not docs:
        return
    uids = [d["instrument_uid"] for d in docs]
    refs = _rows(con, f"""
        SELECT r.source_id, r.from_uid, r.to_uid, r.ref_type, f.recorded_on AS from_on,
               t.recorded_on AS to_on
        FROM instrument_refs r
        LEFT JOIN instruments f ON f.source_id = r.source_id AND f.instrument_uid = r.from_uid
        LEFT JOIN instruments t ON t.source_id = r.source_id AND t.instrument_uid = r.to_uid
        WHERE r.ref_type IN {_in((*RENEWAL_REFS, *SUBORDINATION_REFS, "partial_release"))}
          AND (r.to_uid IN {_in(uids)} OR r.from_uid IN {_in(uids)})
        ORDER BY r.ref_type, r.from_uid, r.to_uid""", [])  # noqa: S608  # fmt: skip
    linking = {str(r[0]) for r in con.execute(f"""
        SELECT DISTINCT source_id FROM instrument_refs
        WHERE ref_type IN {_in(RELEASE_REFS)}
          AND source_id IN {_in(d["source_id"] for d in docs)}""").fetchall()}  # noqa: S608  # fmt: skip
    # The lots each partial-release document is itself recorded against: a partial release
    # recorded against `parcel` discharges the lien it points at as to this lot. Read from
    # instrument_parcels (as recorded); nothing is inferred when a partial release names no lot.
    pr_keys = {(r["source_id"], r["from_uid"]) for r in refs
               if r["ref_type"] == "partial_release" and r["from_uid"]}  # fmt: skip
    pr_parcels: dict[tuple[str, str], set[str]] = {}
    if parcel is not None and pr_keys:
        pr_rows = _rows(con, f"""
            SELECT source_id, instrument_uid, parcel_uid FROM instrument_parcels
            WHERE instrument_uid IN {_in(u for _s, u in pr_keys)}""", [])  # noqa: S608  # fmt: skip
        for row in pr_rows:
            key = (row["source_id"], row["instrument_uid"])
            if key in pr_keys:
                pr_parcels.setdefault(key, set()).add(str(row["parcel_uid"]))
    for d in docs:
        src, uid = d["source_id"], d["instrument_uid"]
        mine = [r for r in refs if r["source_id"] == src
                and (as_of is None or r["to_uid"] != uid
                     or (r["from_on"] is not None and r["from_on"] <= as_of))]  # fmt: skip
        d["partial_releases"] = [r["from_uid"] for r in mine if r["ref_type"] == "partial_release"
                                 and r["to_uid"] == uid and r["from_uid"]]  # fmt: skip
        d["renewal_links"] = (
            [{"direction": "by", "ref_type": r["ref_type"], "instrument_uid": r["from_uid"],
              "recorded_on": r["from_on"]}
             for r in mine if r["ref_type"] in RENEWAL_REFS and r["to_uid"] == uid
             and r["from_uid"]]
            + [{"direction": "of", "ref_type": r["ref_type"], "instrument_uid": r["to_uid"],
                "recorded_on": r["to_on"]}
               for r in mine if r["ref_type"] in RENEWAL_REFS and r["from_uid"] == uid
               and r["to_uid"]])  # fmt: skip
        d["subordination_links"] = (
            [{"direction": "by", "ref_type": r["ref_type"], "instrument_uid": r["from_uid"],
              "recorded_on": r["from_on"]}
             for r in mine if r["ref_type"] in SUBORDINATION_REFS and r["to_uid"] == uid
             and r["from_uid"]]
            + [{"direction": "of", "ref_type": r["ref_type"], "instrument_uid": r["to_uid"],
                "recorded_on": r["to_on"]}
               for r in mine if r["ref_type"] in SUBORDINATION_REFS and r["from_uid"] == uid
               and r["to_uid"]])  # fmt: skip
        freed = [pr for pr in d["partial_releases"]
                 if parcel is not None and parcel in pr_parcels.get((src, pr), set())]  # fmt: skip
        if (d.get("release_link") or {}).get("status") == "released_parties" or (
            d.get("judgment_release_link") or {}
        ).get("status") == "paid_parties":
            d["release_status"] = "released_by_parties"
        elif d["released"]:
            d["release_status"] = "released"
        elif freed:
            # A partial release recorded against this lot discharges the lien as to this lot:
            # the position is freed here, though the lien may stay open on other lots. The
            # partial releases that free it are in `partial_releases`.
            d["released"] = True
            d["release_status"] = "partial_release_frees_this_parcel"
        elif d["partial_releases"]:
            d["release_status"] = "partial_release_recorded"
        elif src in linking:
            d["release_status"] = "no_release_linked"
        else:
            d["release_status"] = "source_links_no_releases"


# Documents that record a judgment against land (a renewal or re-recording points at one by an
# extends / re_records ref), and the roles that name who owes it and who granted a mortgage.
JUDGMENT_RECORDINGS = ("JUDGMENT_LIEN", "ABSTRACT_OF_JUDGMENT")
JUDGMENT_DEBTOR_ROLES = ("debtor", "defendant")
MORTGAGOR_ROLES = ("borrower", "grantor")


def _mortgages_between_recordings(
    con: duckdb.DuckDBPyConnection, docs: list[dict[str, Any]]
) -> None:
    """Each recorded judgment's `mortgages_between_recordings`: the MORTGAGE and DEED_OF_TRUST
    documents of the stack recorded strictly after one recording of the judgment and strictly
    before its next one, whose borrower or grantor has the name (same name_key, no name_flag)
    of a debtor the judgment names. A judgment's recordings are its own recording date and
    those of the documents that renew or re-record it (renewal_links 'by', as loaded; with
    as_of, those recorded by then). The index-level counterpart of the run fact
    deed_between_judgment_filings: no lapse period is applied and nothing is said about
    whether the lien was in force in the gap; same-day documents are left out (no time of
    day). Needs _release_and_renewal first."""
    judg = [d for d in docs if d["doc_type"] in JUDGMENT_RECORDINGS]
    morts = [d for d in docs if d["doc_type"] in MORTGAGES and d["recorded_on"] is not None]
    for d in docs:
        d["mortgages_between_recordings"] = []
    if not judg or not morts:
        return
    want = [*JUDGMENT_DEBTOR_ROLES, *MORTGAGOR_ROLES]
    roles = _rows(con, f"""
        SELECT source_id, instrument_uid, party_id, role FROM {_doc_table(con)}
        WHERE role IN {_in(want)}
          AND instrument_uid IN {_in(d["instrument_uid"] for d in judg + morts)}""", [])  # noqa: S608  # fmt: skip
    keyed = {(r["source_id"], r["party_id"]): r for r in _named(
        con, [(r["source_id"], r["party_id"]) for r in roles],
        "source_id, party_id, name_key, name_flag")}  # fmt: skip

    def keys(d: dict[str, Any], allowed: tuple[str, ...]) -> set[str]:
        out = set()
        for r in roles:
            if (r["source_id"], r["instrument_uid"]) != (d["source_id"], d["instrument_uid"]):
                continue
            n = keyed.get((r["source_id"], r["party_id"]))
            if r["role"] in allowed and n and n["name_key"] and not n["name_flag"]:
                out.add(str(n["name_key"]))
        return out

    for d in judg:
        if d["recorded_on"] is None:
            continue
        debtors = keys(d, JUDGMENT_DEBTOR_ROLES)
        recs = sorted({(d["recorded_on"], d["instrument_uid"])}
                      | {(x["recorded_on"], x["instrument_uid"]) for x in d["renewal_links"]
                         if x["direction"] == "by" and x["recorded_on"] is not None})  # fmt: skip
        for (start, after), (end, before) in pairwise(recs):
            for m in morts:
                if not (start < m["recorded_on"] < end) or not keys(m, MORTGAGOR_ROLES) & debtors:
                    continue
                d["mortgages_between_recordings"].append({
                    "ref": f"{m['source_id']}:{m['instrument_uid']}",
                    "instrument_uid": m["instrument_uid"], "doc_type": m["doc_type"],
                    "recorded_on": m["recorded_on"], "amount": m["amount"],
                    "released": m["released"], "after_recording": after,
                    "after_recorded_on": start, "before_recording": before,
                    "before_recorded_on": end,
                    "days_after_recording": (m["recorded_on"] - start).days})  # fmt: skip


# Officers who deed land sold under a court's judgment.
SALE_OFFICERS = frozenset({"CLERK", "SHERIFF"})


def _court_sales(con: duckdb.DuckDBPyConnection, docs: list[dict[str, Any]], parcel: str,
                 as_of: date | None = None) -> None:  # fmt: skip
    """Each recorded judgment's `court_sales_after`: the deeds of the parcel by a clerk of court
    or sheriff recorded on or after it, with whether the buyer is the judgment's creditor
    (`to_creditor`). A foreclosure judgment ends in such a deed and no satisfaction is recorded,
    so it reads as open; the sale used it up as to this land, though a personal balance may be
    left. A flag only: the judgment stays unreleased."""
    judg = [d for d in docs if d["doc_type"] in JUDGMENT_RECORDINGS]
    for d in judg:
        d["court_sales_after"] = []
    if not judg:
        return
    cut, params = ("", []) if as_of is None else ("AND i.recorded_on <= ?", [as_of])
    deeds = _rows(con, f"""
        SELECT i.source_id, i.instrument_uid, i.recorded_on
        FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
        WHERE x.parcel_uid = ? AND i.doc_type = 'DEED' AND i.recorded_on IS NOT NULL {cut}
        ORDER BY i.recorded_on, i.instrument_uid""", [parcel, *params])  # noqa: S608  # fmt: skip
    if not deeds:
        return
    roles = _rows(con, f"""
        SELECT source_id, instrument_uid, party_id, role FROM {_doc_table(con)}
        WHERE role IN {_in((*HOLDS, "grantor", "grantee"))}
          AND instrument_uid IN {_in(d["instrument_uid"] for d in [*judg, *deeds])}""", [])  # noqa: S608  # fmt: skip
    keyed = {(n["source_id"], n["party_id"]): str(n["name_key"]) for n in _named(
        con, [(r["source_id"], r["party_id"]) for r in roles],
        "source_id, party_id, name_key") if n["name_key"]}  # fmt: skip

    def names(d: dict[str, Any], *only: str) -> set[str]:
        return {keyed[(r["source_id"], r["party_id"])] for r in roles if r["role"] in only
                and (r["source_id"], r["instrument_uid"]) == (d["source_id"], d["instrument_uid"])
                and (r["source_id"], r["party_id"]) in keyed}  # fmt: skip

    sales = [(x, names(x, "grantee")) for x in deeds
             if any(SALE_OFFICERS & set(k.split()) for k in names(x, "grantor"))]  # fmt: skip
    for d in judg:
        d["court_sales_after"] = [
            {"instrument_uid": x["instrument_uid"], "recorded_on": x["recorded_on"],
             "to_creditor": bool(names(d, *HOLDS) & buyers)}
            for x, buyers in sales
            if d["recorded_on"] is not None and x["recorded_on"] >= d["recorded_on"]]  # fmt: skip


# Documents that change or renew a debt and are not themselves another one.
AGREEMENTS = ("MODIFICATION", "EXTENSION")
# Roles that name who owes a recorded debt and who holds it, on any encumbrance.
OWES = ("borrower", "debtor", "defendant")
HOLDS = ("lender", "creditor", "plaintiff")
# Names that say who holds a lien: a city or a one-word lender holds its own mortgages, though
# such a name is never a lead (name_flag, search_index.py).
HOLDER_FLAGS = (None, "government", "one_word")


def _other_interest(con: duckdb.DuckDBPyConnection, docs: list[dict[str, Any]], parcel: str
                    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:  # fmt: skip
    """The stack's papers without the mortgages of a borrower who does not own the lot (a gas
    company's loan on its leases, recorded on every leased lot), and those mortgages, each with
    `other_interest`: what it states and the count of lots that shows it. Both by the rule of
    equity.matching.other_interest; an index built before it has none."""
    has = con.execute(
        "SELECT count(*) FROM duckdb_tables() WHERE table_name = 'other_interest_lots'"
    ).fetchone()
    found = {} if not has or not has[0] else {
        (r["source_id"], r["instrument_uid"]): r for r in _rows(con, """
            SELECT * FROM other_interest_lots WHERE parcel_uid = ?""", [parcel])}  # fmt: skip
    mine, elsewhere = [], []
    for d in docs:
        if (r := found.get((d["source_id"], d["instrument_uid"]))) is None:
            mine.append(d)
            continue
        elsewhere.append(d | {"other_interest": {
            "ref": f"{d['source_id']}:{d['instrument_uid']}", "recorded_on": d["recorded_on"],
            "doc_type_raw": d["doc_type_raw"], "amount": d["amount"], "parties": d["parties"],
            "released": bool(d["released"]), "lots": r["lots"],
            "holder_known": r["holder_known"],
            "lots_with_holder": r["lots_with_holder"],
            "lots_borrower_named": r["lots_borrower_named"]}})  # fmt: skip
    return mine, elsewhere


def _debts(con: duckdb.DuckDBPyConnection, docs: list[dict[str, Any]], parcel: str,
           as_of: date | None = None) -> dict[str, Any]:  # fmt: skip
    """The stack's papers and links for equity.matching.same_debt (which papers record one
    debt, and the one amount to count): every encumbrance, the consolidation, modification
    and extension agreements (AGREEMENTS) recorded against the parcel, the renewals of its
    judgments and liens filed as extensions, and the refs between
    them, those through an assignment included. Sets each document's `debt`: the debt it
    belongs to, why, the amount counted for it, and `open`. A document whose debt is paid by
    the release of another recording of it reads released, release_status
    'released_with_its_debt'. Needs _release_and_renewal first."""
    from equity.search import _single_judgment_cases, case_links

    cut, params = ("", []) if as_of is None else ("AND i.recorded_on <= ?", [as_of])
    signed = "executed_on" in {r[0] for r in con.execute("DESCRIBE instruments").fetchall()}
    agreements = _rows(con, f"""
        SELECT i.source_id, i.instrument_uid, i.doc_type, i.doc_type_raw, i.recorded_on, i.amount
        FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
        WHERE x.parcel_uid = ? AND i.doc_type IN {_in(AGREEMENTS)} {cut}
        ORDER BY i.recorded_on NULLS LAST, i.instrument_uid""", [parcel, *params])  # noqa: S608  # fmt: skip
    # A judgment's or lien's renewal filed as an extension, which often names no parcel.
    have = {(d["source_id"], d["instrument_uid"]) for d in agreements}
    debts = {(d["source_id"], d["instrument_uid"]): d for d in docs}
    owed = {k for k, d in debts.items() if d["doc_type"] not in MORTGAGES}
    renews = {}
    if owed:
        for r in _rows(con, f"""
            SELECT i.source_id, i.instrument_uid, i.doc_type, i.doc_type_raw, i.recorded_on,
                   i.amount, r.to_uid
            FROM instrument_refs r JOIN instruments i
              ON i.source_id = r.source_id AND i.instrument_uid = r.from_uid
            WHERE r.ref_type = 'extends' AND i.doc_type = 'EXTENSION' {cut}
              AND r.to_uid IN {_in(u for _s, u in owed)}
            ORDER BY i.recorded_on NULLS LAST, i.instrument_uid""", params):  # noqa: S608  # fmt: skip
            key, to = (r["source_id"], r["instrument_uid"]), (r["source_id"], r.pop("to_uid"))
            if to not in owed:
                continue
            renews[key] = to
            if key not in have:
                have.add(key)
                agreements.append(r)
    both = debts | {(d["source_id"], d["instrument_uid"]): d for d in agreements}
    if not both:
        return {"papers": [], "refs": [], "agreements": [], "others": set()}
    uids = [u for _s, u in both]
    links = _rows(con, f"""
        SELECT r.source_id, r.from_uid, r.to_uid, r.ref_type, i.recorded_on AS from_on
        FROM instrument_refs r
        LEFT JOIN instruments i ON i.source_id = r.source_id AND i.instrument_uid = r.from_uid
        WHERE (r.ref_type IN {_in((*same_debt.REFS, *RELEASE_REFS))} AND r.to_uid IN {_in(uids)})
           OR (r.ref_type IN {_in(same_debt.REFS)} AND r.from_uid IN {_in(uids)})""", [])  # noqa: S608  # fmt: skip
    if as_of is not None:
        links = [r for r in links if r["from_on"] is not None and r["from_on"] <= as_of]
    paid: dict[tuple[str, str], list[date | None]] = {}
    for r in links:
        if r["ref_type"] in ("releases", "satisfies_judgment"):
            paid.setdefault((r["source_id"], r["to_uid"]), []).append(r["from_on"])
    lots: dict[tuple[str, str], set[str]] = {}
    for r in _rows(con, f"""SELECT source_id, instrument_uid, parcel_uid FROM instrument_parcels
                            WHERE instrument_uid IN {_in(uids)}""", []):  # noqa: S608  # fmt: skip
        lots.setdefault((r["source_id"], r["instrument_uid"]), set()).add(str(r["parcel_uid"]))
    roles = _rows(con, f"""
        SELECT source_id, instrument_uid, party_id, role FROM {_doc_table(con)}
        WHERE instrument_uid IN {_in(uids)}""", [])  # noqa: S608  # fmt: skip
    flagged = {(r["source_id"], r["party_id"]): r for r in _named(
        con, [(r["source_id"], r["party_id"]) for r in roles],
        "source_id, party_id, name_key, name_flag") if r["name_key"]}  # fmt: skip
    names: dict[tuple[str, str, bool], set[str]] = {}
    parties: dict[tuple[str, str], set[str]] = {}
    for r in roles:
        key, name = (r["source_id"], r["instrument_uid"]), flagged.get(
            (r["source_id"], r["party_id"]))  # fmt: skip
        if name is None or key not in both:
            continue
        k, flag = name["name_key"], name["name_flag"]
        if not flag:
            parties.setdefault(key, set()).add(str(k))
        kind = _kind(both[key]["doc_type"])
        # a mortgage's grantor owes; a land contract's grantor is the vendor, who holds
        grantor_owes = kind != "land_contract"
        if r["role"] in OWES or r["role"] == ("grantor" if grantor_owes else "grantee"):
            if not flag:
                names.setdefault((*key, True), set()).add(str(k))
        elif flag in HOLDER_FLAGS and (r["role"] in HOLDS or r["role"] in ("grantor", "grantee")):
            names.setdefault((*key, False), set()).add(str(k))
    when: dict[tuple[str, str], date] = {}
    if signed:
        when = {(r["source_id"], r["instrument_uid"]): r["executed_on"] for r in _rows(con, f"""
            SELECT source_id, instrument_uid, executed_on FROM instruments
            WHERE executed_on IS NOT NULL AND instrument_uid IN {_in(uids)}""", [])}  # noqa: S608  # fmt: skip
    judged = [k for k, d in both.items() if d["doc_type"] in JUDGMENT_RECORDINGS]
    tied = {k: {str(c["case_ref"]) for c in v} for k, v in case_links(con, judged).items()
            } if judged else {}  # fmt: skip
    single = _single_judgment_cases(con, {c for v in tied.values() for c in v})

    def paper(key: tuple[str, str], d: dict[str, Any]) -> same_debt.Paper:
        kind = _kind(d["doc_type"])
        if key in renews:
            d = d | {"doc_type": debts[renews[key]]["doc_type"]}
            kind = _kind(d["doc_type"])
        if d["doc_type"] in AGREEMENTS:
            kind = "agreement"
        elif d["doc_type"] in JUDGMENT_RECORDINGS:
            kind = "judgment"
        elif kind == "debt":
            kind = str(d["doc_type"]).lower()  # a tax lien is only ever another tax lien
        on = paid.get(key, [])
        link = d.get("release_link") or {}
        if link.get("status") == "released_parties" and link.get("last_on"):
            # tied by payoff_links: paid by then, even when which of several payoffs is unknown
            on = [x for x in on if x] + [link["last_on"]]
        return same_debt.Paper(
            uid=":".join(key), kind=kind, on=d["recorded_on"],
            amount=None if d["amount"] is None else float(d["amount"]), raw=d["doc_type_raw"],
            released=bool(d.get("released") or on),
            released_on=max((x for x in on if x), default=None) if None not in on else None,
            debtors=frozenset(names.get((*key, True), ())),
            creditors=frozenset(names.get((*key, False), ())),
            lots=frozenset(lots.get(key, {parcel})), signed_on=when.get(key),
            cases=frozenset(tied.get(key, set()) & single),
            parties=frozenset(parties.get(key, ())))  # fmt: skip

    refs = [(f"{r['source_id']}:{r['from_uid']}", f"{r['source_id']}:{r['to_uid']}", r["ref_type"])
            for r in links if r["from_uid"] and r["to_uid"]
            and r["ref_type"] in same_debt.REFS]  # fmt: skip
    # an agreement may cite an assignment, which cites the mortgage: the assignments of the
    # papers here are in `links` already (their to_uid is one of them)
    papers = [paper(k, d) for k, d in both.items()]
    of: dict[str, same_debt.Debt] = {}
    for debt in same_debt.group(papers, refs):
        for p in debt.papers:
            of[p["uid"]] = debt
    for key, d in both.items():
        uid = ":".join(key)
        mine = of.get(uid)
        if mine is None:
            d["debt"] = None  # an agreement that names no mortgage loaded here
            continue
        why = next(p for p in mine.papers if p["uid"] == uid)
        d["debt"] = {
            "debt": mine.uid, "same_as": why["same_as"],
            "agreement_reason": why["agreement_reason"], "agreement": mine.agreement,
            "amount_counted": mine.amount, "amount_from": mine.amount_from,
            "papers": [p["uid"] for p in mine.papers], "note": mine.note,
            "maybe_same": mine.maybe_same, "open": mine.open,
        }  # fmt: skip
        if not mine.open and "released" in d and not d["released"]:
            d["released"], d["release_status"] = True, "released_with_its_debt"
    return {"papers": papers, "refs": refs, "agreements": agreements,
            "others": {f"{s}:{u}" for s, u in both if (s, u) not in debts}}  # fmt: skip


def _loans_not_held(con: duckdb.DuckDBPyConnection, docs: list[dict[str, Any]],
                    debts: dict[str, Any], parcel: str, as_of: date | None = None
                    ) -> list[dict[str, Any]]:  # fmt: skip
    """Papers recorded against the parcel about a loan the index does not hold: an assignment or
    agreement that ties itself to no document loaded and that none of the parcel's mortgages
    explains. Such a loan (most often older than the index) may still be open, at an amount not
    recorded here, and no total counts it. Left out:
      - a paper by the lender or a later holder of a mortgage recorded here and not yet paid that
        day; holders are followed from one assignment to the next, and every spelling of MERS is
        one name. A holder's time ends with a cited assignment by it. The same lender's second
        loan, not loaded, would be missed
      - one recorded the day an agreement counted at its own amount was (the loan it hands over
        is inside that amount)
      - one whose loan was paid since (_paid_since)
    Needs _debts first."""
    cut, params = ("", []) if as_of is None else ("AND i.recorded_on <= ?", [as_of])
    papers = _rows(con, f"""
        SELECT i.source_id, i.instrument_uid, i.doc_type, i.doc_type_raw, i.recorded_on
        FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
        WHERE x.parcel_uid = ? AND i.doc_type IN {_in((*AGREEMENTS, "ASSIGNMENT"))} {cut}
          AND NOT EXISTS (
            SELECT 1 FROM instrument_refs r JOIN instruments t
              ON t.source_id = r.source_id AND t.instrument_uid = r.to_uid
            WHERE r.source_id = i.source_id AND r.from_uid = i.instrument_uid)
        ORDER BY i.recorded_on NULLS LAST, i.instrument_uid""", [parcel, *params])  # noqa: S608  # fmt: skip
    if not papers:
        return []
    loans = [d for d in docs if d["doc_type"] in MORTGAGES]
    payoffs = _rows(con, f"""
        SELECT i.source_id, i.instrument_uid, i.recorded_on
        FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
        WHERE x.parcel_uid = ? AND i.doc_type = 'RELEASE' AND i.recorded_on IS NOT NULL {cut}
          AND NOT EXISTS (SELECT 1 FROM instrument_refs r WHERE r.source_id = i.source_id
                          AND r.from_uid = i.instrument_uid)""", [parcel, *params])  # noqa: S608  # fmt: skip
    given_on = [a for d in loans for a in d.get("assignments") or []]  # cited assignments
    filings = _rows(con, f"""
        SELECT i.source_id, i.instrument_uid, i.doc_type
        FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
        WHERE x.parcel_uid = ? AND i.doc_type = 'FIXTURE_FILING' {cut}""", [parcel, *params])  # noqa: S608  # fmt: skip
    # what else here a payoff may be for: another kind of lien, or a loan with no date
    others = [*filings, *(d for d in docs if d["doc_type"] not in MORTGAGES
                          or d["recorded_on"] is None)]  # fmt: skip
    all_ = [*papers, *loans, *payoffs, *given_on, *others]
    roles = _rows(con, f"""
        SELECT source_id, instrument_uid, party_id, role FROM {_doc_table(con)}
        WHERE instrument_uid IN {_in(d["instrument_uid"] for d in all_)}""", [])  # noqa: S608  # fmt: skip
    keyed = {(n["source_id"], n["party_id"]):
             "MERS" if lien_order.NOMINEE.search(str(n["name_key"])) else str(n["name_key"])
             for n in _named(con, [(r["source_id"], r["party_id"]) for r in roles],
                             "source_id, party_id, name_key") if n["name_key"]}  # fmt: skip
    who: dict[tuple[str, str, str], set[str]] = {}
    for r in roles:
        if (k := keyed.get((r["source_id"], r["party_id"]))) is not None:
            who.setdefault((r["source_id"], r["instrument_uid"], r["role"]), set()).add(k)
    tied = {f"{d['source_id']}:{d['instrument_uid']}": d.get("debt") for d in debts["agreements"]}
    whole = {d["recorded_on"] for d in debts["agreements"]
             if (x := d.get("debt")) and x["amount_from"]
             == f"{d['source_id']}:{d['instrument_uid']}"}  # fmt: skip

    def names(d: dict[str, Any], *wanted: str) -> set[str]:
        return set().union(*(who.get((d["source_id"], d["instrument_uid"], w), ()) for w in wanted))

    out: list[dict[str, Any]] = []
    # who holds each mortgage recorded here, from when, and until it was paid: its lender, its
    # cited assignees, then each assignee of an assignment by a holder
    given = [p for p in papers if p["doc_type"] == "ASSIGNMENT" and p["recorded_on"]]
    by_giver: dict[str, list[dict[str, Any]]] = {}
    for p in given:
        for k in names(p, "assignor"):
            by_giver.setdefault(k, []).append(p)
    paid_on = {p.uid: p.released_on for p in debts["papers"] if p.released}
    held: dict[str, set[tuple[date, date]]] = {}
    handed: dict[str, set[tuple[date, str]]] = {}  # who a past holder passed a loan to, and when
    for d in loans:
        if d["recorded_on"] is None:
            continue
        # paid on a day not recorded: it explains no later paper
        until = paid_on.get(f"{d['source_id']}:{d['instrument_uid']}", date.max) or d["recorded_on"]
        since = dict.fromkeys(names(d, "lender"), d["recorded_on"])
        ends: dict[str, date] = {}
        cited = sorted((a for a in d.get("assignments") or [] if a["recorded_on"]),
                       key=lambda a: (a["recorded_on"], a["instrument_uid"]))  # fmt: skip
        for a in cited:
            at = {"source_id": d["source_id"], **a}
            to = names(at, "assignee")
            for k in names(at, "assignor") - to:
                ends.setdefault(k, a["recorded_on"])
                handed.setdefault(k, set()).update((a["recorded_on"], x) for x in to)
            for k in to:
                since[k] = min(since.get(k, date.max), a["recorded_on"])
                ends.pop(k, None)  # it holds the loan again
        queue = list(since)
        while queue:
            k = queue.pop()
            for p in by_giver.get(k, []):
                if since[k] <= p["recorded_on"] <= min(until, ends.get(k, date.max)):
                    for x in names(p, "assignee"):
                        if p["recorded_on"] < since.get(x, date.max):
                            since[x] = p["recorded_on"]
                            queue.append(x)
        for k, on in since.items():
            held.setdefault(k, set()).add((on, min(until, ends.get(k, date.max))))

    left = []
    for p in papers:
        on = p["recorded_on"]
        if p["doc_type"] in AGREEMENTS:
            if tied.get(f"{p['source_id']}:{p['instrument_uid']}") is not None:
                continue
            by = names(p, "lender", "creditor", "other")
        else:
            if on in whole:
                continue
            by = names(p, "assignor")
        to = names(p, "assignee") if p["doc_type"] == "ASSIGNMENT" else by
        explained = on is not None and (
            any(a <= on <= b for k in by for a, b in held.get(k, ()))
            # an assignment made once more (a correction), to the one it went to before
            or any(day <= on and x in to for k in by for day, x in handed.get(k, ())))  # fmt: skip
        if not explained:
            left.append((p, by, to))
    # a payoff that a lien here could be the reason for says nothing of another loan
    claims = set().union(*(names(d, *HOLDS, "grantor") for d in others)) if others else set()
    spare = [(x["recorded_on"], n) for x in payoffs if (n := names(x, "lender", "creditor"))
             and not n & claims
             and not any(a <= x["recorded_on"] for k in n for a, _b in held.get(k, ()))
             ]  # fmt: skip
    paid = _paid_since(left, spare)
    for n_, (p, _by, _to) in enumerate(left):
        if n_ not in paid:
            out.append({"ref": f"{p['source_id']}:{p['instrument_uid']}",
                        "doc_type": p["doc_type"], "doc_type_raw": p["doc_type_raw"],
                        "recorded_on": p["recorded_on"]})  # fmt: skip
    return out


FILING_ENDS = 20


def _fixture_filings(con: duckdb.DuckDBPyConnection, parcel: str, as_of: date | None = None
                     ) -> list[dict[str, Any]]:  # fmt: skip
    """The financing statements (UCC fixture filings) recorded against the parcel, oldest first.
    They claim equipment fixed to the land, or a company's assets, and state no amount, so they
    are in no total, rank or equity figure. `last_recorded` is the latest of the filing and its
    continuations, which are part of it and not listed again; the years after which one lapses are
    not applied. `status`:

      ended            a recorded termination points at it or at one of its continuations
      may_have_ended   a release recorded later or on an unknown day, other than a mortgage's (it
                       names no lender), cites nothing and names the same secured party
      open             neither

    `ended_by`: those papers, at most FILING_ENDS of the uncited ones."""
    cut, params = ("", []) if as_of is None else ("AND i.recorded_on <= ?", [as_of])
    docs = _rows(con, f"""
        SELECT i.source_id, i.instrument_uid, i.doc_type, i.doc_type_raw, i.recorded_on
        FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
        WHERE x.parcel_uid = ? AND i.doc_type IN ('FIXTURE_FILING', 'RELEASE') {cut}
        ORDER BY i.recorded_on NULLS LAST, i.instrument_uid""", [parcel, *params])  # noqa: S608  # fmt: skip
    filings = {(d["source_id"], d["instrument_uid"]): d for d in docs
               if d["doc_type"] == "FIXTURE_FILING"}  # fmt: skip
    if not filings:
        return []
    uids = [d["instrument_uid"] for d in docs]
    more = _renewed_by(con, filings, as_of)
    # each filing and continuation under the first filing here it goes back to
    up = {(r["source_id"], r["from_uid"]): (r["source_id"], r["to_uid"]) for r in _rows(con, f"""
        SELECT source_id, from_uid, to_uid FROM instrument_refs
        WHERE from_uid IN {_in(u for _s, u in {*filings, *more})}
          AND ref_type IN {_in(RENEWAL_REFS)} ORDER BY to_uid DESC""", [])}  # noqa: S608  # fmt: skip
    of: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for k in sorted({*filings, *more}):
        root, way = k, {k}
        while (to := up.get(root)) in filings or to in more:
            if to is None or to in way:
                break
            root = to
            way.add(to)
        of.setdefault(root, []).append(k)
    later = _rows(con, f"""
        SELECT r.source_id, r.from_uid, r.to_uid
        FROM instrument_refs r JOIN instruments i
          ON i.source_id = r.source_id AND i.instrument_uid = r.from_uid
        WHERE r.to_uid IN {_in(u for _s, u in {*filings, *more})}
          AND r.ref_type = 'releases' {cut}""", params)  # noqa: S608  # fmt: skip
    ending: dict[tuple[str, str], set[str]] = {}
    for r in later:
        ending.setdefault((r["source_id"], r["to_uid"]), set()).add(
            f"{r['source_id']}:{r['from_uid']}")  # fmt: skip
    citing = {(r["source_id"], r["from_uid"]) for r in _rows(con, f"""
        SELECT source_id, from_uid FROM instrument_refs WHERE from_uid IN {_in(uids)}""", [])}  # noqa: S608  # fmt: skip
    roles = _rows(con, f"""
        SELECT source_id, instrument_uid, party_id, role FROM {_doc_table(con)}
        WHERE instrument_uid IN {_in(uids)}""", [])  # noqa: S608  # fmt: skip
    named = {(n["source_id"], n["party_id"]): n for n in _named(
        con, [(r["source_id"], r["party_id"]) for r in roles],
        "source_id, party_id, name_key, raw_name")}  # fmt: skip
    who: dict[tuple[str, str], list[tuple[str, str, str]]] = {}
    for r in roles:
        if n := named.get((r["source_id"], r["party_id"])):
            who.setdefault((r["source_id"], r["instrument_uid"]), []).append(
                (r["role"], str(n["name_key"] or ""), str(n["raw_name"])))  # fmt: skip
    loose = []
    for d in docs:
        at = (d["source_id"], d["instrument_uid"])
        if d["doc_type"] == "RELEASE" and at not in citing:
            loose.append((at, d["recorded_on"], {k for _r, k, _n in who.get(at, []) if k},
                          any(role == "lender" for role, _k, _n in who.get(at, []))))  # fmt: skip
    out = []
    for at, d in filings.items():
        if at not in of:
            continue  # a continuation of another filing here
        ends = {x for k in of[at] for x in ending.get(k, ())}
        held_as = "creditor" if any(r == "creditor" for r, _k, _n in who.get(at, [])) else "lender"
        secured = {k for role, k, _n in who.get(at, []) if role == held_as and k}
        maybe = [f"{x[0]}:{x[1]}" for x, on, names, loan in loose if names & secured
                 and not (loan and held_as == "creditor")
                 and (on is None or d["recorded_on"] is None or on >= d["recorded_on"])
                 ]  # fmt: skip
        days = [x for k in of[at] if (x := (filings.get(k) or more[k])["recorded_on"])]
        out.append({
            "ref": f"{at[0]}:{at[1]}", "doc_type_raw": d["doc_type_raw"],
            "recorded_on": d["recorded_on"], "last_recorded": max(days, default=None),
            "status": "ended" if ends else "may_have_ended" if maybe else "open",
            "ended_by": sorted(ends) or maybe[:FILING_ENDS],
            "debtor": sorted({n for role, _k, n in who.get(at, []) if role == "debtor"}),
            "secured_party": sorted({n for role, _k, n in who.get(at, []) if role == held_as}),
        })  # fmt: skip
    return out


def _renewed_by(con: duckdb.DuckDBPyConnection, of: Iterable[tuple[str, str]],
                as_of: date | None = None) -> dict[tuple[str, str], dict[str, Any]]:  # fmt: skip
    """Every paper that renews, continues or re-records one of these, or one that does, to the
    end: {(source, uid): its type, day and the paper it cites (`to_uid`)}."""
    cut, params = ("", []) if as_of is None else ("AND i.recorded_on <= ?", [as_of])
    out: dict[tuple[str, str], dict[str, Any]] = {}
    seen = set(of)
    last = set(seen)
    while last:
        rows = _rows(con, f"""
            SELECT r.source_id, r.to_uid, i.instrument_uid, i.doc_type, i.recorded_on
            FROM instrument_refs r JOIN instruments i
              ON i.source_id = r.source_id AND i.instrument_uid = r.from_uid
            WHERE r.to_uid IN {_in(u for _s, u in last)} AND r.ref_type IN {_in(RENEWAL_REFS)}
              {cut} ORDER BY i.instrument_uid, r.to_uid""", params)  # noqa: S608  # fmt: skip
        new = {(r["source_id"], r["instrument_uid"]): r for r in rows
               if (r["source_id"], r["to_uid"]) in last}  # fmt: skip
        last = set(new) - seen
        seen |= last
        out |= {k: new[k] for k in last}
    return out


def _paid_since(papers: list[tuple[dict[str, Any], set[str], set[str]]],
                payoffs: list[tuple[date, set[str]]]) -> set[int]:  # fmt: skip
    """Which of these papers about loans not held (each with who signs it and who holds the loan
    after it) had their loan paid since, by position. `payoffs`: day and releasing party of each
    payoff that cites nothing and fits no mortgage here. Assignments that follow on from one
    another are one loan; an agreement is a loan of its own. A loan counts as paid only when
    there is a payoff for every loan its last holder is left with. MERS pays for many lenders:
    its name settles nothing."""
    loans: list[tuple[list[int], date, set[str]]] = []
    for n, (p, by, to) in enumerate(papers):  # in recording order, undated last
        if p["recorded_on"] is None:
            continue
        before = [x for x in loans if x[2] & by] if p["doc_type"] == "ASSIGNMENT" else []
        if len(before) == 1:
            loans.remove(before[0])
        loans.append(([*(before[0][0] if len(before) == 1 else ()), n], p["recorded_on"],
                      to - {"MERS"}))  # fmt: skip
    paid: set[int] = set()
    undated = [to for p, _by, to in papers if p["recorded_on"] is None]
    for at, on, holder in loans:
        fits = [k for day, k in payoffs if day >= on and k & holder]
        # every loan one of those payoffs may be for
        near = holder.union(*fits)
        rivals = sum(bool(x[2] & near) for x in loans) + sum(bool(x & near) for x in undated)
        if fits and len(fits) >= rivals:
            paid.update(at)
    return paid


# A subordination's parties: the lender whose lien goes behind (indexed as the lender, creditor
# or grantor) against everyone else. An index that gives every party one role gives no sides.
GIVES_WAY = ("lender", "creditor", "grantor")
NOT_LIENS = (*TAX_LIENS, "LIS_PENDENS")  # outranks by law; claims no amount


def _lien_order(con: duckdb.DuckDBPyConnection, docs: list[dict[str, Any]],
                debts: dict[str, Any], parcel: str, as_of: date | None = None
                ) -> dict[str, Any]:  # fmt: skip
    """The parcel's open liens in recording order and as the recorded subordinations state it
    (equity.matching.lien_order, which says when that is settled). Tax liens and lis pendens
    are left out. Needs _debts first.

      status            as_recorded, changed or not_settled
      by_recording      one row per open lien: the amount recorded, the later papers that
                        change it (`changed_by`, each with its amount) and the amount counted
      as_subordinated   the same liens in the stated order; None when not settled
      subordinations    each paper: the liens it puts behind and ahead, its effect, and why
                        when the record leaves it open
      doubts            what else may change the order (_order_doubts, added by priority_stack)"""
    refs = {(f"{d['source_id']}:{d['instrument_uid']}"): d for d in docs}
    papers = {p.uid: p for p in debts["papers"]}
    extra = {f"{d['source_id']}:{d['instrument_uid']}": d for d in debts["agreements"]}
    # one lien per set of papers that record it again
    first: dict[str, str] = {}
    lien_docs: dict[str, list[dict[str, Any]]] = {}
    for uid, d in refs.items():
        if d["doc_type"] in NOT_LIENS:
            continue
        root = uid
        seen: set[str] = set()
        while root not in seen:
            seen.add(root)
            ties = [t["uid"] for t in ((refs[root].get("debt") or {}).get("same_as") or [])
                    if t["uid"] in refs]  # fmt: skip
            root = ties[0] if ties else root
        first[uid] = root
        lien_docs.setdefault(root, []).append(d)
    cited_by: dict[str, set[str]] = {u: {root} for u, root in first.items()}
    for uid, d in extra.items():
        of = (d.get("debt") or {}).get("papers") or []
        cited_by.setdefault(uid, set()).update(first[u] for u in of if u in first)
    assigned: dict[str, dict[str, date | None]] = {}
    for group in lien_docs.values():
        for one in group:
            root = first[f"{one['source_id']}:{one['instrument_uid']}"]
            for a in one.get("assignments") or []:
                key = f"{one['source_id']}:{a['instrument_uid']}"
                assigned.setdefault(root, {})[key] = a["recorded_on"]
                cited_by.setdefault(key, set()).add(root)
    links = _rows(con, f"""
        SELECT source_id, from_uid, to_uid FROM instrument_refs
        WHERE ref_type IN {_in(SUBORDINATION_REFS)} AND from_uid IS NOT NULL
          AND to_uid IN {_in(u.split(":", 1)[1] for u in cited_by)}""", [])  # noqa: S608  # fmt: skip
    cites: dict[tuple[str, str], set[str]] = {}
    for r in links:
        roots = cited_by.get(f"{r['source_id']}:{r['to_uid']}")
        if roots:
            cites.setdefault((r["source_id"], r["from_uid"]), set()).update(roots)
    cut, params = ("", []) if as_of is None else ("AND i.recorded_on <= ?", [as_of])
    found = _rows(con, f"""
        SELECT DISTINCT i.source_id, i.instrument_uid, i.doc_type_raw, i.recorded_on
        FROM instruments i
        LEFT JOIN instrument_parcels x ON x.source_id = i.source_id
          AND x.instrument_uid = i.instrument_uid AND x.parcel_uid = ?
        WHERE ((x.parcel_uid IS NOT NULL AND i.doc_type = 'SUBORDINATION')
               OR i.instrument_uid IN {_in(u for _s, u in cites)}) {cut}
        ORDER BY i.recorded_on NULLS LAST, i.instrument_uid""", [parcel, *params])  # noqa: S608  # fmt: skip
    here = {(r["source_id"], r["instrument_uid"]) for r in _rows(con, """
        SELECT source_id, instrument_uid FROM instrument_parcels WHERE parcel_uid = ?""",
                                                                 [parcel])}  # fmt: skip
    found = [r for r in found if (k := (r["source_id"], r["instrument_uid"])) in here or k in cites]
    ask = {(r["source_id"], r["instrument_uid"]) for r in found} | {
        (u.split(":", 1)[0], u.split(":", 1)[1]) for a in assigned.values() for u in a
    }
    roles = _rows(con, f"""
        SELECT source_id, instrument_uid, party_id, role FROM {_doc_table(con)}
        WHERE instrument_uid IN {_in(u for _s, u in ask)}""", []) if ask else []  # noqa: S608  # fmt: skip
    roles = [r for r in roles if (r["source_id"], r["instrument_uid"]) in ask]
    keyed = {(r["source_id"], r["party_id"]): str(r["name_key"]) for r in _named(
        con, [(r["source_id"], r["party_id"]) for r in roles],
        "source_id, party_id, name_key, name_flag")
        if r["name_key"] and r["name_flag"] in HOLDER_FLAGS} if roles else {}  # fmt: skip
    who: dict[str, list[tuple[str, str]]] = {}
    for r in roles:
        if (name := keyed.get((r["source_id"], r["party_id"]))) is not None:
            who.setdefault(f"{r['source_id']}:{r['instrument_uid']}", []).append((r["role"], name))

    liens = []
    for root, mine in lien_docs.items():
        own = [papers[f"{d['source_id']}:{d['instrument_uid']}"] for d in mine]
        paid = [p.released_on for p in own if p.released]
        liens.append(lien_order.Lien(
            uid=root, on=min((p.on for p in own if p.on), default=None),
            holders=lien_order.names(k for p in own for k in p.creditors),
            debt=(mine[0].get("debt") or {}).get("debt") or root,
            open=any(not d["released"] for d in mine),
            closed_on=None if None in paid else max((x for x in paid if x), default=None),
            assignees=tuple((on, name) for a, on in assigned.get(root, {}).items()
                            for role, name in who.get(a, []) if role == "assignee")))  # fmt: skip
    subs = []
    for r in found:
        uid = f"{r['source_id']}:{r['instrument_uid']}"
        named = who.get(uid, [])
        gives = lien_order.names(k for role, k in named if role in GIVES_WAY)
        rest = lien_order.names(k for role, k in named if role not in GIVES_WAY)
        sided = any(role in GIVES_WAY for role, _k in named)
        subs.append(lien_order.Subordination(
            uid=uid, on=r["recorded_on"], gives=gives, takes=rest if sided else frozenset(),
            named=frozenset() if sided else rest,
            cites=frozenset(cites.get((r["source_id"], r["instrument_uid"]), ())),
            raw=r["doc_type_raw"]))  # fmt: skip
    out = lien_order.order(liens, subs)

    def row(uid: str) -> dict[str, Any]:
        mine, debt = lien_docs[uid], refs[uid].get("debt") or {}
        others = [d for d in mine if d is not refs[uid]]
        others += [extra[u] for u in debt.get("papers") or [] if u in extra]
        others.sort(key=lambda d: (d["recorded_on"] or date.max, d["instrument_uid"]))
        return {
            "lien": uid, "doc_type": refs[uid]["doc_type"],
            "recorded_on": refs[uid]["recorded_on"], "amount_recorded": refs[uid]["amount"],
            "changed_by": [{"uid": f"{d['source_id']}:{d['instrument_uid']}",
                            "doc_type_raw": d["doc_type_raw"], "recorded_on": d["recorded_on"],
                            "amount": d["amount"]} for d in others],
            "debt": debt.get("debt") or uid, "amount_counted": debt.get("amount_counted"),
            "note": debt.get("note"),
        }  # fmt: skip

    stated = out["as_subordinated"]
    return out | {
        "by_recording": [row(u) for u in out["by_recording"]],
        "as_subordinated": None if stated is None else [row(u) for u in stated],
        "note": "recorded subordinations only: an unrecorded agreement is not here. Tax liens "
                "and lis pendens are left out. not_settled: the record does not say which lien "
                "gives way to which, or another lien stands between them",
    }  # fmt: skip


def _order_doubts(con: duckdb.DuckDBPyConnection, docs: list[dict[str, Any]],
                  not_held: list[dict[str, Any]], parcel: str, on: date,
                  as_of: date | None = None) -> list[dict[str, Any]]:  # fmt: skip
    """What may put the open liens in another order than the one shown, though no paper here
    settles it. The order itself is not changed. `why`:

      loan_not_held     papers on the parcel point to a loan that is not loaded (_loans_not_held).
                        It may be open and ahead, and no amount is known
      judgment_lapsed   an open recorded judgment is older, on `on`, than the state's confirmed
                        lien term (config/sol.yaml lien_years) counted from its last recording:
                        its own, its renewals', their renewals' and its re-recordings'. It may
                        have been renewed in a paper that is not loaded or not tied to it
      date_unknown      the judgment or one of those papers has no recording date
      term_unknown      the state has no confirmed term: whether it lapsed can't be told

    One row per judgment debt (term_unknown: one for all), only when another debt is open."""
    from equity.collect import clock  # collect imports this module
    from equity.judgment_coverage import STATE_BY_FIPS

    def debt(d: dict[str, Any]) -> str:
        return (d.get("debt") or {}).get("debt") or f"{d['source_id']}:{d['instrument_uid']}"

    liens = [d for d in docs if not d["released"] and d["doc_type"] not in NOT_LIENS]
    out: list[dict[str, Any]] = []
    if liens and not_held:
        out.append({"why": "loan_not_held", "refs": [x["ref"] for x in not_held]})
    if len({debt(d) for d in liens}) < 2:
        return out
    judgments: dict[str, list[dict[str, Any]]] = {}
    for d in liens:
        if d["doc_type"] in JUDGMENT_RECORDINGS:
            judgments.setdefault(debt(d), []).append(d)
    unknown: list[str] = []
    for papers in judgments.values():
        refs = [f"{d['source_id']}:{d['instrument_uid']}" for d in papers]
        days = {(d["source_id"], d["instrument_uid"]): d["recorded_on"] for d in papers}
        days |= {k: x["recorded_on"] for k, x in _renewed_by(con, days, as_of).items()}
        dated = [x for x in days.values() if x]
        source = papers[0]["source_id"]
        state = STATE_BY_FIPS.get(parcel[:2])
        if state is None:
            row = con.execute("SELECT state FROM sources WHERE source_id = ?", [source]).fetchone()
            state = row[0] if row else None
        rule = clock(state or "", max(dated, default=on), on)
        if rule["lien_until"] is None:
            unknown += refs
        elif dated and rule["lien_until"] >= on:
            continue
        elif len(dated) < len(days):
            out.append({"why": "date_unknown", "refs": refs})
        else:
            out.append({"why": "judgment_lapsed", "refs": refs, "lien_until": rule["lien_until"],
                        "lien_years": rule["lien_years"], "statute": rule["statute"]})  # fmt: skip
    if unknown:
        out.append({"why": "term_unknown", "refs": unknown})
    return out


def _ahead_as_stated(d: dict[str, Any], docs: list[dict[str, Any]],
                     order: dict[str, Any]) -> list[dict[str, Any]]:  # fmt: skip
    """The open documents ahead of `d` in the order the subordinations state: the liens before
    it, those of its own day whose order nothing settles, and what is no lien in that order
    (tax liens, lis pendens) as recording order has it."""
    ref = f"{d['source_id']}:{d['instrument_uid']}"
    root: dict[str, str] = {}
    for r in order["by_recording"]:
        root |= {r["lien"]: r["lien"]} | {c["uid"]: r["lien"] for c in r["changed_by"]}
    line = [r["lien"] for r in order["as_subordinated"]]
    day = {r["lien"]: r["recorded_on"] for r in order["by_recording"]}
    behind = {(b, a) for p in order["subordinations"] if p["effect"] in ("changes", "confirms")
              for b in p["behind"] for a in p["ahead"]}  # fmt: skip
    me = root.get(ref)
    out = []
    for s in docs:
        if s["released"] or s is d:
            continue
        it = root.get(f"{s['source_id']}:{s['instrument_uid']}")
        if me is None or it is None:
            on, mine = s["recorded_on"], d["recorded_on"]
            ahead = s["doc_type"] in TAX_LIENS or bool(on and mine and on <= mine)
        elif it == me:
            ahead = False
        else:
            ahead = line.index(it) < line.index(me) or (
                day[it] is not None and day[it] == day[me] and (it, me) not in behind
            )
        if ahead:
            out.append(s)
    return out


def _count(debts: dict[str, Any] | None, docs: list[dict[str, Any]], by: date | None = None
           ) -> list[same_debt.Debt]:  # fmt: skip
    """The open debts these documents record, each once. `by`: only papers recorded on or
    before it take part (and `docs` whatever their date), so a later agreement does not
    change what stood ahead of a lien. debts None: each document is its own debt."""
    refs = [f"{d['source_id']}:{d['instrument_uid']}" for d in docs]
    if debts is None:
        papers = [
            same_debt.Paper(u, "x", amount=None if d["amount"] is None else float(d["amount"]))
            for u, d in zip(refs, docs, strict=True)
        ]
        return same_debt.group(papers)
    want = set(refs)
    return [x for x in same_debt.group(
        [p for p in debts["papers"] if p.uid in want
         or ((p.uid in debts["others"] or p.released)
             and (by is None or (p.on is not None and p.on <= by)))], debts["refs"])
        if x.open and any(p["uid"] in want for p in x.papers)]  # fmt: skip


def _holder_of_record(d: dict[str, Any]) -> list[str]:
    """The assignees of the document's latest recorded assignment (equity.matching.holders
    rule): empty when no assignment is loaded or the latest names no assignee. The creditor
    or lender of record is never reported as the holder."""
    return holder_of_record([
        {"from_uid": a["instrument_uid"], "assigned_on": a["recorded_on"],
         "assignors": a["assignors"], "assignees": a["assignees"], "origin": "recorded",
         "basis": "recorded"} for a in d.get("assignments") or []])  # fmt: skip


def values_by_source(
    con: duckdb.DuckDBPyConnection, uid: str, on: date | None = None
) -> list[dict[str, Any]]:
    """Each value source's latest value for the parcel, as the source gives it: one row per
    source, its latest tax year (up to the date's year with `on`, from the current values or
    the superseded ones, current first on a tie), appraised where it gives one, else assessed.
    Never averaged across sources, never adjusted by an index or a ratio."""
    hist, params = ("", [uid]) if on is None else ("""
            UNION ALL
            SELECT source_id, tax_year, appraised_total, assessed_value, 1
            FROM value_history WHERE parcel_uid = ?""", [uid, uid])  # fmt: skip
    year, by = ("", []) if on is None else ("AND tax_year <= ?", [on.year])
    rows = _rows(con, f"""
        SELECT source_id, tax_year, appraised_total, assessed_value FROM (
            SELECT source_id, tax_year, appraised_total, assessed_value, 0 AS ord
            FROM parcel_values WHERE parcel_uid = ?{hist})
        WHERE coalesce(appraised_total, assessed_value) IS NOT NULL {year}
        QUALIFY row_number() OVER (PARTITION BY source_id ORDER BY tax_year DESC, ord) = 1
        ORDER BY source_id""", [*params, *by])  # noqa: S608  # fmt: skip
    for r in rows:
        appraised = r["appraised_total"] is not None
        r["basis"] = "appraised" if appraised else "assessed"
        r["value"] = r["appraised_total"] if appraised else r["assessed_value"]
    return rows


def _unjoined(con: duckdb.DuckDBPyConnection, parcel: str) -> list[dict[str, Any]]:
    """The recorder sources whose mortgages name this county's parcels by other numbers than its
    roll does (equity.mortgage_search.unjoined_sql): source_id, lots, on_roll."""
    has = con.execute(
        "SELECT count(*) FROM duckdb_tables() WHERE table_name = 'unjoined_recorders'"
    ).fetchone()
    if not has or not has[0]:
        return []
    return _rows(con, "SELECT source_id, lots, on_roll FROM unjoined_recorders WHERE fips = ? "
                      "ORDER BY source_id", [parcel[:5]])  # fmt: skip


def equity_by_value(values: list[dict[str, Any]], docs: list[dict[str, Any]],
                    debts: dict[str, Any] | None = None,
                    maybe: Sequence[dict[str, Any]] = ()) -> list[dict[str, Any]]:  # fmt: skip
    """Beside each source's value (values_by_source), that value less the principal the open
    mortgages and deeds of trust of the stack state: gross equity by value source, one row per
    source, never combined. Mortgages stating no principal are counted, not guessed, and then
    the figure is an upper bound (`open_mortgages_without_amount` > 0). `maybe`: open loans that
    may or may not be the lot owner's (_other_interest), or a recorder whose papers can't be found
    by this parcel's number: with one, the figure is unknown."""
    m = _mortgages_open(docs, debts)
    known = m["principal_known"]
    return [{"source_id": v["source_id"], "tax_year": v["tax_year"], "basis": v["basis"],
             "value": v["value"], "open_mortgage_principal_known": known,
             "open_mortgages_without_amount": m["without_amount"],
             "value_less_open_mortgages": None if maybe else round(float(v["value"]) - known, 2)}
            for v in values]  # fmt: skip


def find_parcel(con: duckdb.DuckDBPyConnection, parcel: str) -> str:
    """The parcel_uid of a parcel given by its uid or by the id its county prints, for a
    question typed by hand (the lien_stack tool, --stack). An id that is no parcel of the index
    raises: an empty stack would read as a clean title. Reports that walk many parcels call
    priority_stack with the uids they hold."""
    parcel = parcel.strip()
    if any(con.execute(f"SELECT 1 FROM {t} WHERE parcel_uid = ? LIMIT 1", [parcel]).fetchone()  # noqa: S608
           for t in ("instrument_parcels", "owners", "parcel_values")):  # fmt: skip
        return parcel
    uids = sorted({str(r["parcel_uid"]) for r in _parcel_records(con, parcel)})
    if len(uids) == 1:
        return uids[0]
    if uids:
        raise LookupError(f"{len(uids)} parcels are printed as {parcel}: ask for one of "
                          f"{', '.join(uids[:10])}")  # fmt: skip
    raise LookupError(f"no parcel {parcel} in this index")


def priority_stack(
    con: duckdb.DuckDBPyConnection,
    parcel: str,
    lien: str | None = None,
    as_of: date | None = None,
) -> dict[str, Any]:
    """Every encumbrance recorded against a parcel, oldest first, with whether a recorded
    release points at it; with `lien` (an instrument_uid on the parcel), its position.

    With `as_of`, the stack on that date (valid time is the recording date; the index keeps
    no history of when a row was loaded): only documents recorded on or before it (an
    undated one is left out and counted); released only by a release recorded on or before
    it; assignments recorded by then; the value of the latest tax year up to the date's
    year; tax delinquency listings observed by then; owners by name on the date
    (search.owners_as_of). Without it the output is today's, unchanged.

    `values_by_source` gives each value source's latest value as given, and `equity_by_value`
    each of them less the open mortgages' stated principal (gross, per source, never averaged);
    `value` stays the single figure the positions use."""
    params: list[Any]
    if as_of is None:
        released = """
               EXISTS (SELECT 1 FROM instrument_refs r WHERE r.source_id = i.source_id
                       AND r.to_uid = i.instrument_uid
                       AND r.ref_type IN ('releases', 'satisfies_judgment'))
               OR coalesce(i.doc_type_raw, '') LIKE '%(satisfied)' AS released"""
        cut, params = "", [parcel]
    else:
        released = _RELEASED_AS_OF
        cut, params = "AND i.recorded_on <= ?", [as_of, parcel, as_of]
    docs = _rows(con, f"""
        SELECT i.source_id, i.instrument_uid, i.doc_type, i.doc_type_raw, i.recorded_on,
               i.amount,{released}
        FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
        WHERE x.parcel_uid = ? AND i.doc_type IN {_in(ENCUMBRANCES)} {cut}
        ORDER BY i.recorded_on NULLS LAST, i.instrument_uid
    """, params)  # noqa: S608  # fmt: skip
    # Each document's parties: keyed lookups (doc_parties, party_names), not a join to names.
    roles = _rows(con, f"""
        SELECT source_id, instrument_uid, party_id, role FROM {_doc_table(con)}
        WHERE instrument_uid IN {_in(d["instrument_uid"] for d in docs)}""", [])  # noqa: S608  # fmt: skip
    who = names_by_party(con, {(r["source_id"], r["party_id"]) for r in roles})
    for d in docs:
        d["parties"] = sorted(
            (f"{who[(r['source_id'], r['party_id'])]} ({r['role']})", r["role"])
            for r in roles
            if (r["source_id"], r["instrument_uid"]) == (d["source_id"], d["instrument_uid"])
            and (r["source_id"], r["party_id"]) in who
        )
        d["parties"] = [p for p, _role in sorted(d["parties"], key=lambda x: (x[1], x[0]))]
        d["kind"] = _kind(d["doc_type"])
        if d["kind"] == "land_contract":
            # the vendor (role grantor) as secured party, the vendee (role grantee) as the
            # debtor side: names as the index prints them
            named = {(r["role"], who[(r["source_id"], r["party_id"])]) for r in roles
                     if (r["source_id"], r["instrument_uid"])
                     == (d["source_id"], d["instrument_uid"])
                     and (r["source_id"], r["party_id"]) in who}  # fmt: skip
            d["secured_party"] = sorted(n for role, n in named if role == "grantor")
            d["debtor_side"] = sorted(n for role, n in named if role == "grantee")
    docs, elsewhere = _other_interest(con, docs, parcel)
    maybe = [d for d in elsewhere
             if not d["released"] and not d["other_interest"]["holder_known"]]  # fmt: skip
    # a recorder whose parcel numbers are not the roll's may hold loans on it, of any date
    unjoined = _unjoined(con, parcel)
    maybe += [{"instrument_uid": f"{x['source_id']}: parcel numbers not the roll's",
               "recorded_on": date.min} for x in unjoined]  # fmt: skip
    # the county is not confirmed `searched` for mortgages (under SEARCHED_SHARE of them are tied
    # to a parcel, or none are): an open loan may be senior and untied to this parcel, so its
    # equity is unknown, not the full value ("senior debt is unknown, not zero"). The same gate
    # equity.claim_package applies, kept here so the two equity paths agree.
    searched = county_searched(con, parcel[:5])
    if not searched:
        maybe.append({"instrument_uid": f"{parcel[:5]}: county not fully searched for mortgages",
                      "recorded_on": date.min})  # fmt: skip
    _assignment_chains(con, docs, as_of)
    _party_releases(con, docs, parcel, as_of)
    _lien_party_releases(con, docs, parcel, as_of)
    _county_payoffs(con, docs, as_of)
    _judgment_party_releases(con, docs, as_of)
    _release_and_renewal(con, docs, as_of, parcel)
    _mortgages_between_recordings(con, docs)
    _court_sales(con, docs, parcel, as_of)
    debts = _debts(con, docs, parcel, as_of)
    order = _lien_order(con, docs, debts, parcel, as_of)
    not_held = _loans_not_held(con, [*docs, *elsewhere], debts, parcel, as_of)
    today = as_of or datetime.now(UTC).date()
    order["doubts"] = _order_doubts(con, docs, not_held, parcel, today, as_of)
    periods = chain_of_title.periods(con, [parcel])
    for d in docs:
        d["holder_of_record"] = _holder_of_record(d)
        on = d["recorded_on"]
        # who the deed chain vests the parcel in on the recording date (a deed recorded the
        # same day counts as in force: the index has no time of day); None: no chain built
        d["vesting_at_recording"] = (None if periods is None or on is None
                                     else chain_of_title.owners_on(periods, on))  # fmt: skip
    if as_of is None:
        # the value of the LATEST tax year, not max(value) and max(year) taken apart: those two
        # maxes can come from different years (and different sources), overstating equity when a
        # parcel's value has fallen. One source per year, deterministic on a tie (value_on's rule).
        value = con.execute(
            """
            SELECT coalesce(appraised_total, assessed_value), tax_year
            FROM parcel_values WHERE parcel_uid = ?
              AND coalesce(appraised_total, assessed_value) IS NOT NULL
            ORDER BY tax_year DESC NULLS LAST, source_id LIMIT 1""",
            [parcel],
        ).fetchone()
        value = value or (None, None)
    else:
        v = value_on(con, parcel, as_of)
        value = (v["value"], v["tax_year"]) if v else (None, None)
    # Property tax listed delinquent on the parcel: ahead of every lien whatever its date, at
    # an amount the delinquency lists do not state.
    seen, by = ("", []) if as_of is None else ("AND observed_on <= ?", [as_of])
    tax = _rows(con, f"""
        SELECT source_id, certificate_no, status_raw, times_listed, observed_on
        FROM tax_delinquencies WHERE parcel_uid = ? {seen}
        ORDER BY observed_on DESC NULLS LAST, source_id, certificate_no""", [parcel, *by])  # noqa: S608  # fmt: skip
    # Owners of record by distinct name: with no stated shares, an equal split (assumed).
    if as_of is None:
        owners = con.execute("""
            SELECT count(DISTINCT coalesce(n.name_key, o.party_id)) FROM owners o
            LEFT JOIN names n USING (source_id, party_id) WHERE o.parcel_uid = ?""",
                             [parcel]).fetchone()  # fmt: skip
        n_owners = int(owners[0]) if owners and owners[0] else 0
    else:
        n_owners, owners_basis = _owner_count_on(con, parcel, as_of)
    share = round(1 / n_owners, 6) if n_owners else None
    by_source = values_by_source(con, parcel, as_of)
    out: dict[str, Any] = {
        "parcel_uid": parcel, "value": value[0] if value else None,
        "value_tax_year": value[1] if value else None,
        "values_by_source": by_source,
        "equity_by_value": equity_by_value(by_source, docs, debts, maybe), "encumbrances": docs,
        "agreements": debts["agreements"], "mortgage_debts": _mortgages_open(docs, debts),
        "lien_order": order, "loans_not_held": not_held,
        "fixture_filings": _fixture_filings(con, parcel, as_of),
        "other_interest_loans": [x["other_interest"] for x in elsewhere],
        "unjoined_recorders": unjoined,
        "county_searched": searched,
        "tax_delinquencies": tax,
        "owners_of_record": n_owners, "owner_share": share,
        "owner_share_basis": "equal_split_assumed" if share is not None else None,
        "note": "priority here is recording order; state and property tax liens count as "
                "senior whatever their date, federal tax liens by their filing date (26 U.S.C. "
                "6323(a)), same-day recordings as senior (their order is unknown), and a "
                "purchase-money mortgage can outrank an earlier judgment lien: confirm the "
                "order with a title search. Delinquent property tax counts as senior at an "
                "unknown amount; the owner share is an equal split unless a deed states one. "
                "A land contract ahead counts only at an amount its record states; one with "
                "none is listed (land_contracts_ahead_amount_unstated), not subtracted",
    }  # fmt: skip
    if as_of is not None:
        undated = con.execute(f"""
            SELECT count(*) FROM instrument_parcels x JOIN instruments i
              USING (source_id, instrument_uid)
            WHERE x.parcel_uid = ? AND i.doc_type IN {_in(ENCUMBRANCES)}
              AND i.recorded_on IS NULL""", [parcel]).fetchone()  # noqa: S608  # fmt: skip
        out |= {
            "as_of": as_of.isoformat(),
            "value_source_id": v["source_id"] if v else None,
            "value_basis": v["basis"] if v else None,
            "owners_basis": owners_basis,
            "undated_left_out": int(undated[0]) if undated else 0,
            "mortgages_open": _mortgages_open(docs, debts),
            "as_of_rule": AS_OF_RULE,
        }
    out["positions"] = [
        _position(d, docs, tax, out["value"], share, debts, order, maybe)
        for d in docs if not d["released"]]  # fmt: skip
    if lien is None:
        return out
    mine = next((d for d in docs if lien in (d["instrument_uid"],
                 f"{d['source_id']}:{d['instrument_uid']}")), None)  # fmt: skip
    if mine is None:
        when = "" if as_of is None else f" on or before {as_of.isoformat()}"
        out["position"] = {"error": f"{lien} is not recorded against {parcel}{when}"}
        return out
    lien = str(mine["instrument_uid"])
    if mine["released"]:  # a released lien has no place in line and nothing behind it
        out["position"] = {
            "lien": lien, "recorded_on": mine["recorded_on"], "released": True, "rank": None,
            "equity_behind_lien": None, "senior": [], "junior": [],
            "note": "a recorded release or satisfaction points at this lien"}  # fmt: skip
        return out
    pos = _position(mine, docs, tax, out["value"], share, debts, order, maybe)
    own = set(pos["own_debt_papers"])
    junior = [d for d in docs if not d["released"] and d["instrument_uid"] != lien
              and d["instrument_uid"] not in pos["senior"]
              and f"{d['source_id']}:{d['instrument_uid']}" not in own]  # fmt: skip
    out["position"] = {
        "lien": lien, "recorded_on": mine["recorded_on"], "rank": pos["rank"],
        "senior": pos["senior"], "junior": [d["instrument_uid"] for d in junior],
        "senior_amount_known": pos["amount_ahead_known"],
        "senior_papers_amount": pos["papers_amount_ahead"], "senior_debts": pos["debts_ahead"],
        "own_debt_papers": pos["own_debt_papers"],
        "senior_amount_unknown": pos["amount_ahead_unknown"],
        "senior_land_contracts_amount_unstated": pos["land_contracts_ahead_amount_unstated"],
        "same_day_as_lien": pos["same_day"],
        "equity_behind_lien": pos["equity_behind"],
        "equity_share_behind_lien": pos["equity_share_behind"],
        "lien_order": pos["lien_order"], "as_subordinated": pos["as_subordinated"],
        "junior_mortgages_after_lien": [d["instrument_uid"] for d in junior
                                        if d["doc_type"] in MORTGAGES],
        "mortgages_between_recordings": mine["mortgages_between_recordings"],
    }  # fmt: skip
    return out


def _kind(doc_type: str) -> str:
    """An encumbrance's kind in the stack: mortgage, land_contract or debt."""
    if doc_type in MORTGAGES:
        return "mortgage"
    return "land_contract" if doc_type in LAND_CONTRACTS else "debt"


def _mortgages_open(docs: list[dict[str, Any]], debts: dict[str, Any] | None = None
                    ) -> dict[str, Any]:  # fmt: skip
    """The mortgages and deeds of trust in a stack with no release counted: their refs, the
    principal they state with each debt counted once (_debts; `principal_papers` adds up every
    paper as recorded), how many debts they record, and how many of those state no amount."""
    open_ = [d for d in docs if d["doc_type"] in MORTGAGES and not d["released"]]
    total = same_debt.total(_count(debts, open_))
    return {
        "refs": [f"{d['source_id']}:{d['instrument_uid']}" for d in open_],
        "principal_known": total["amount"],
        "without_amount": total["without_amount"],
        "debts": total["debts"], "principal_papers": total["papers_amount"],
    }  # fmt: skip


def _position(d: dict[str, Any], docs: list[dict[str, Any]], tax: list[dict[str, Any]],
              value: Any, share: float | None, debts: dict[str, Any] | None = None,
              order: dict[str, Any] | None = None,
              maybe: Iterable[dict[str, Any]] = ()) -> dict[str, Any]:  # fmt: skip
    """One encumbrance's place in the stack: the open documents ahead of it (tax liens, and
    anything recorded the same day or before, same-day as senior), delinquent tax listings
    (unknown amounts), the known amount ahead, and the equity behind it when every amount
    ahead is known. A land contract ahead with no stated amount is listed apart
    (land_contracts_ahead_amount_unstated) and leaves the equity as it is: its balance is not
    in the record, and none is guessed.

    `senior` lists every paper ahead; the amount and the rank count each debt once
    (`debts_ahead`, one row per debt with its papers, the reason they are one, and the amount
    counted, from papers recorded by this document's date). `papers_amount_ahead` adds up
    every paper as recorded. Another recording of this document's own debt is not ahead of it:
    it is in `own_debt_papers`.

    All of that is by recording date. `lien_order` is the parcel's status from _lien_order, and
    when recorded subordinations change the order, `as_subordinated` gives this document's rank,
    what is ahead of it, the amount and the equity behind it in the order they state."""
    when = d["recorded_on"]
    # a company's loan on many lots, which may be this lot's owner's: ahead at no known amount
    may_be = [x["instrument_uid"] for x in maybe
              if when and x["recorded_on"] and x["recorded_on"] <= when]  # fmt: skip
    own = set((d.get("debt") or {}).get("papers") or ()) - {
        f"{d['source_id']}:{d['instrument_uid']}"
    }
    senior = [s for s in docs if not s["released"] and s["instrument_uid"] != d["instrument_uid"]
              and f"{s['source_id']}:{s['instrument_uid']}" not in own
              and (s["doc_type"] in TAX_LIENS
                   or (when and s["recorded_on"] and s["recorded_on"] <= when))]  # fmt: skip
    ahead = _count(debts, senior, when)
    known = sum(x.amount or 0.0 for x in ahead)
    at = {f"{s['source_id']}:{s['instrument_uid']}": s for s in senior}
    blank = [at[u] for x in ahead for u in x.unstated if u in at]
    unstated = [s["instrument_uid"] for s in blank if s["doc_type"] in LAND_CONTRACTS]
    unknown = [s["instrument_uid"] for s in blank if s["doc_type"] not in LAND_CONTRACTS]
    unknown += [f"{t['source_id']}:{t['certificate_no'] or 'delinquent'}" for t in tax] + may_be
    equity = None
    if value is not None and not unknown:
        equity = round(float(value) - known, 2)
    status = (order or {}).get("status")
    stated = None
    if order is not None and status == "changed":
        first = [s for s in _ahead_as_stated(d, docs, order)
                 if f"{s['source_id']}:{s['instrument_uid']}" not in own]  # fmt: skip
        by = max((x for x in (when, *(s["recorded_on"] for s in first)) if x), default=None)
        total = _count(debts, first, by)
        got = {f"{s['source_id']}:{s['instrument_uid']}": s for s in first}
        blank_ = [got[u] for x in total for u in x.unstated if u in got]
        no_amount = [s["instrument_uid"] for s in blank_ if s["doc_type"] not in LAND_CONTRACTS]
        no_amount += [f"{t['source_id']}:{t['certificate_no'] or 'delinquent'}" for t in tax]
        no_amount += may_be
        amount = sum(x.amount or 0.0 for x in total)
        stated = {
            "rank": 1 + len(total) + len(tax), "senior": [s["instrument_uid"] for s in first],
            "amount_ahead_known": amount, "amount_ahead_unknown": no_amount,
            "equity_behind": round(float(value) - amount, 2)
            if value is not None and not no_amount else None,
        }  # fmt: skip
    return {
        "lien_order": status, "as_subordinated": stated,
        "rank_as_subordinated": (stated or {}).get("rank"),
        "amount_ahead_as_subordinated": (stated or {}).get("amount_ahead_known"),
        "instrument_uid": d["instrument_uid"], "doc_type": d["doc_type"],
        "kind": _kind(d["doc_type"]), "recorded_on": when,
        "amount": d["amount"], "rank": 1 + len(ahead) + len(tax),
        "senior": [s["instrument_uid"] for s in senior],
        "same_day": [s["instrument_uid"] for s in senior if s["recorded_on"] == when],
        "amount_ahead_known": known, "amount_ahead_unknown": unknown,
        "land_contracts_ahead_amount_unstated": unstated,
        "papers_amount_ahead": round(sum(x.papers_amount for x in ahead), 2),
        "debts_ahead": [{"debt": x.uid, "papers": x.papers, "amount": x.amount,
                         "amount_from": x.amount_from, "papers_amount": x.papers_amount,
                         "note": x.note, "maybe_same": x.maybe_same} for x in ahead],
        "own_debt_papers": sorted(own),
        "equity_behind": equity,
        "equity_share_behind": round(equity * share, 2)
        if equity is not None and share is not None else None,
        "parties": d.get("parties") or [],
        "holder_of_record": d.get("holder_of_record") or [],
        "assignments": len(d.get("assignments") or []),
        "vesting_at_recording": d.get("vesting_at_recording"),
        "release_status": d.get("release_status"),
        "partial_releases": d.get("partial_releases") or [],
        "renewal_links": d.get("renewal_links") or [],
        "mortgages_between_recordings": d.get("mortgages_between_recordings") or [],
    }  # fmt: skip


POSITION_COLUMNS = ("rank", "instrument_uid", "doc_type", "recorded_on", "amount",
                    "amount_ahead_known", "amount_ahead_unknown", "equity_behind",
                    "equity_share_behind", "same_day", "senior", "kind",
                    "land_contracts_ahead_amount_unstated", "parties",
                    "holder_of_record", "assignments", "vesting_at_recording",
                    "release_status", "partial_releases", "renewal_links",
                    "papers_amount_ahead", "own_debt_papers", "lien_order",
                    "rank_as_subordinated", "amount_ahead_as_subordinated")  # fmt: skip


def _cell(column: str, value: Any) -> Any:
    """One CSV cell: lists joined with '; ', vesting as 'NAME (tenancy)', renewal links as
    'by|of <ref_type> <instrument_uid> <recorded_on>'; None (unknown) stays blank."""
    if value is None:
        return None
    if column == "vesting_at_recording":
        value = [h["raw_name"] + (f" ({h['tenancy']})" if h.get("tenancy") else "")
                 for h in value]  # fmt: skip
    elif column == "renewal_links":
        value = [" ".join(str(x) for x in (r["direction"], r["ref_type"], r["instrument_uid"],
                                           r["recorded_on"]) if x is not None)
                 for r in value]  # fmt: skip
    return "; ".join(map(str, value)) if isinstance(value, list) else value


def write_stack_csv(stack: dict[str, Any], path: Path) -> int:
    """The stack's positions as CSV (lists joined with '; '), with the parcel's value, owner
    share and its basis on every row; returns the row count. Holder of record, vesting,
    release status and renewal links are what the loaded records state: blank when none is
    loaded (vesting_at_recording blank: no deed chain built), never filled with a guess."""
    import csv

    head = ("parcel_uid", "value", "value_tax_year", "owners_of_record", "owner_share",
            "owner_share_basis")  # fmt: skip
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow([*head, *POSITION_COLUMNS])
        for p in stack["positions"]:
            w.writerow([*(stack[k] for k in head),
                        *(_cell(c, p[c]) for c in POSITION_COLUMNS)])  # fmt: skip
    return len(stack["positions"])


# -- (2) badges on deeds out -------------------------------------------------------------------


def transfer_badges(
    con: duckdb.DuckDBPyConnection, ref: str, config_dir: Path | None = None
) -> dict[str, Any]:
    """Deeds out by the debtor's name in the state from BEFORE_DAYS before the first debt, each
    with the badges the records show (module doc)."""
    p = _party(con, ref)
    if p is None:
        return {"error": f"no party {ref}"}
    records = _same_name(con, p["name_key"], p["state"], p["raw_name"])
    first = _first_debt(con, records)
    if first is None:
        return {"debtor": ref, "first_debt_on": None, "deeds": [],
                "note": "no debt document under this name in the state"}  # fmt: skip
    since = first - timedelta(days=BEFORE_DAYS)
    ids = {pid for _s, pid in records}
    mine = set(records)
    out_deeds = [r for r in _rows(con, f"""
        SELECT ip.source_id, ip.party_id, i.instrument_uid, i.doc_type_raw, i.recorded_on,
               i.consideration
        FROM instrument_parties ip JOIN instruments i USING (source_id, instrument_uid)
        WHERE ip.party_id IN {_in(ids)} AND ip.role = 'grantor' AND i.doc_type = 'DEED'
          AND i.recorded_on >= ?
        ORDER BY i.recorded_on""", [since]) if (r["source_id"], r["party_id"]) in mine]  # noqa: S608  # fmt: skip
    nominal = nominal_max(config_dir)
    judgments = _judgments(con, records)
    words = {w for w in p["name_key"].split(" ") if len(w) >= 3}
    deeds = []
    for d in out_deeds:
        ge = con.execute(f"""
            SELECT party_id FROM {_doc_table(con)}
            WHERE source_id = ? AND instrument_uid = ? AND role = 'grantee'""",  # noqa: S608
            [d["source_id"], d["instrument_uid"]]).fetchall()  # fmt: skip
        gcols = "source_id, party_id, raw_name, name_key, party_kind, address_id"
        grantees = _named(con, {(d["source_id"], str(g[0])) for g in ge}, gcols)
        gaddr = addresses_by_id(con, (g["address_id"] for g in grantees))
        for g in grantees:
            a = gaddr.get(g["address_id"], {})
            g["zip5"], g["street"] = a.get("zip5"), a.get("street")
        parcels = [str(r[0]) for r in con.execute(
            "SELECT parcel_uid FROM instrument_parcels WHERE source_id = ? AND instrument_uid = ?",
            [d["source_id"], d["instrument_uid"]]).fetchall()]  # fmt: skip
        badges: list[str] = []
        evidence: list[str] = []
        facts: dict[str, Any] = {}
        for g in grantees:
            if g["name_key"] == p["name_key"]:
                badges.append("same_name_grantee")
            elif g["party_kind"] != "org" and words & set(str(g["name_key"]).split(" ")):
                badges.append("shares_name_word")
                shared = sorted(words & set(str(g["name_key"]).split(" ")))
                evidence.append(f"grantee {g['raw_name']} shares {shared}")
            if g["party_kind"] == "org":
                badges.append("grantee_org")
                _parties, firms = org_records(con, str(g["raw_name"]), p["state"])
                run = con.execute(f"""
                    SELECT b.name, r.role FROM businesses b
                    JOIN business_roles r USING (source_id, sos_id)
                    JOIN names n ON n.source_id = r.source_id AND n.party_id = r.party_id
                    WHERE b.sos_id IN {_in(f for _s, f in firms)} AND n.name_key = ?
                    ORDER BY r.role LIMIT 3""", [p["name_key"]]).fetchall() if firms else []  # noqa: S608  # fmt: skip
                if run:
                    badges.append("grantee_run_by_debtor")
                    evidence += [f"{n} lists {p['raw_name']} as {r}" for n, r in run]
                    facts.setdefault("grantor_holds_grantee_registry_role", str(run[0][1]))
                formed = con.execute(f"""
                    SELECT min(formed_on) FROM businesses
                    WHERE sos_id IN {_in(f for _s, f in firms)}""").fetchone() if firms else None  # noqa: S608  # fmt: skip
                if formed and formed[0] is not None:
                    facts["grantee_company_age_days"] = (d["recorded_on"] - formed[0]).days
            same_addr = (g["address_id"] and g["address_id"] == p["address_id"]) or (
                g["street"] and g["street"] == p["street"] and g["zip5"] == p["zip5"]
            )
            if same_addr:
                badges.append("grantee_at_debtor_address")
        facts["grantee_shares_mailing_address"] = "grantee_at_debtor_address" in badges
        if d["consideration"] is not None:
            facts["deed_consideration"] = float(d["consideration"])
        facts["deed_days_after_judgment"] = [
            {"judgment": j, "days": (d["recorded_on"] - on).days} for j, on in judgments
        ]
        if d["consideration"] is None:
            badges.append("no_consideration")
        elif nominal is not None and float(d["consideration"]) <= nominal:
            badges.append("nominal")
        raw = str(d["doc_type_raw"] or "").upper()
        if any(w in raw for w in QUITCLAIM_WORDS):
            badges.append("quitclaim")
        if parcels:
            still = con.execute(f"""
                SELECT count(*) FROM owners o JOIN names n USING (source_id, party_id)
                WHERE o.parcel_uid IN {_in(parcels)} AND n.name_key = ? AND o.observed_on > ?
            """, [p["name_key"], d["recorded_on"]]).fetchone()  # noqa: S608  # fmt: skip
            if still and still[0]:
                badges.append("debtor_still_listed")
        days = (d["recorded_on"] - first).days
        if days < 0:
            badges.append("shortly_before_debt")
        elif days <= AFTER_DAYS:
            badges.append("within_year_of_debt")
        deeds.append({
            "deed": f"{d['source_id']}:{d['instrument_uid']}", "recorded_on": d["recorded_on"],
            "days_after_first_debt": days, "doc_type_raw": d["doc_type_raw"],
            "consideration": d["consideration"], "parcels": parcels,
            "grantees": [g["raw_name"] for g in grantees],
            "badges": sorted(set(badges)), "evidence": evidence,
            "facts": dict(sorted(facts.items())),
        })  # fmt: skip
    return {
        "debtor": ref, "name_key": p["name_key"], "state": p["state"], "first_debt_on": first,
        "nominal_threshold": nominal,
        "note": "badges are reasons to review a transfer (UVTA badges of fraud), not findings; "
                "deeds are matched by exact name in the state, so a namesake's deed can appear"
                + ("" if nominal is not None else "; rules.yaml nominal_consideration_max is "
                   "unset, so no deed is marked nominal"),
        "deeds": deeds,
    }  # fmt: skip


# -- (3) entity and nominee rings ------------------------------------------------------------


def entity_ring(con: duckdb.DuckDBPyConnection, ref: str) -> dict[str, Any]:
    """Businesses the debtor's name holds a role in (in the state), with their parcels,
    formation date against the first debt, and deeds from the debtor's name into them."""
    p = _party(con, ref)
    if p is None:
        return {"error": f"no party {ref}"}
    first = _first_debt(con, _same_name(con, p["name_key"], p["state"], p["raw_name"]))
    firms = _rows(con, f"""
        SELECT DISTINCT b.source_id, b.sos_id, b.name, b.name_key, b.org_form, b.status,
               b.formed_on, r.role, r.title
        FROM names n JOIN sources s USING (source_id)
        JOIN business_roles r ON r.source_id = n.source_id AND r.party_id = n.party_id
        JOIN businesses b ON b.source_id = r.source_id AND b.sos_id = r.sos_id
        WHERE n.name_key = ? AND s.state = ? AND {SAME_GENERATION}
        ORDER BY b.formed_on NULLS LAST, b.name""", [p["name_key"], p["state"], p["raw_name"]])  # noqa: S608  # fmt: skip
    ring = []
    for f in firms:
        records, _firms = org_records(con, str(f["name"]), p["state"])
        ids, mine = {pid for _s, pid in records}, set(records)
        owned_sql = f"""
            SELECT DISTINCT o.source_id, o.party_id, o.parcel_uid,
                   o.source_id || ':' || o.party_id AS owner_ref,
                   v.appraised_total, v.assessed_value, v.tax_year
            FROM owners o
            LEFT JOIN parcel_values v ON v.source_id = o.source_id AND v.parcel_uid = o.parcel_uid
            WHERE o.party_id IN {_in(ids)}"""  # noqa: S608
        parcels = [r for r in _rows(con, owned_sql, [])
                   if (r["source_id"], r["party_id"]) in mine] if ids else []  # fmt: skip
        for r in parcels:
            del r["source_id"], r["party_id"]
        into_sql = f"""
            SELECT DISTINCT ge.source_id AS g_src, ge.party_id AS g_pid,
                   i.source_id || ':' || i.instrument_uid AS deed, i.recorded_on, i.consideration
            FROM instrument_parties ge
            JOIN instruments i
              ON i.source_id = ge.source_id AND i.instrument_uid = ge.instrument_uid
            JOIN instrument_parties gr ON gr.source_id = ge.source_id
                 AND gr.instrument_uid = ge.instrument_uid AND gr.role = 'grantor'
            JOIN names gn ON gn.source_id = gr.source_id AND gn.party_id = gr.party_id
            WHERE ge.role = 'grantee' AND ge.party_id IN {_in(ids)} AND gn.name_key = ?
              AND i.doc_type = 'DEED'"""  # noqa: S608
        into = [r for r in _rows(con, into_sql, [p["name_key"]])
                if (r["g_src"], r["g_pid"]) in mine] if ids else []  # fmt: skip
        for r in into:
            del r["g_src"], r["g_pid"]
        at_home = con.execute("""
            SELECT a.line1, a.zip5 FROM business_addresses ba
            JOIN addresses a ON a.address_id IN (ba.principal_address_id, ba.mailing_address_id)
            WHERE ba.source_id = ? AND ba.sos_id = ?
              AND (a.address_id = ? OR (a.zip5 = ? AND street_norm(a.line1) = ?))
            LIMIT 1""", [f["source_id"], f["sos_id"], p["address_id"], p["zip5"],
                         p["street"]]).fetchone()  # fmt: skip
        ring.append({
            "business": f"{f['source_id']}:business:{f['sos_id']}", "name": f["name"],
            "org_form": f["org_form"], "status": f["status"], "formed_on": f["formed_on"],
            "debtor_role": f["role"], "title": f["title"],
            "formed_after_first_debt": bool(first and f["formed_on"] and f["formed_on"] > first),
            "registered_at_debtor_address": at_home is not None,
            "parcels": parcels, "deeds_from_debtor": into,
        })  # fmt: skip
    return {"debtor": ref, "name_key": p["name_key"], "state": p["state"],
            "first_debt_on": first, "businesses": ring,
            "note": "roles are matched on the exact name in the state's registry: a namesake "
                    "can appear"}  # fmt: skip


# -- (5) timeline ------------------------------------------------------------------------------


def timeline(con: duckdb.DuckDBPyConnection, ref: str) -> dict[str, Any]:
    """One dated list for the debtor's name in the state: documents (with role), cases,
    judgments, bankruptcy events, business formations, and deeds on parcels it owns."""
    p = _party(con, ref)
    if p is None:
        return {"error": f"no party {ref}"}
    records = _same_name(con, p["name_key"], p["state"], p["raw_name"])
    ids, mine = {pid for _s, pid in records}, set(records)
    events: list[dict[str, Any]] = []
    for r in _rows(con, f"""
        SELECT ip.source_id, ip.party_id, ip.role, i.instrument_uid, i.doc_type, i.recorded_on,
               i.amount, i.consideration
        FROM instrument_parties ip JOIN instruments i USING (source_id, instrument_uid)
        WHERE ip.party_id IN {_in(ids)}""", []) if ids else []:  # noqa: S608  # fmt: skip
        if (r["source_id"], r["party_id"]) in mine:
            events.append({"on": r["recorded_on"], "kind": r["doc_type"], "role": r["role"],
                           "ref": f"{r['source_id']}:{r['instrument_uid']}",
                           "amount": r["amount"] or r["consideration"],
                           "record": f"{r['source_id']}:{r['party_id']}"})  # fmt: skip
    for r in _rows(con, f"""
        SELECT cp.source_id, cp.party_id, cp.role, c.case_uid, c.case_number, c.filed_on,
               c.closed_on, c.status, j.entered_on, j.principal, b.chapter, b.petition_on,
               b.discharge_on, b.dismissed_on
        FROM case_parties cp JOIN cases c USING (source_id, case_uid)
        LEFT JOIN judgments j USING (source_id, case_uid)
        LEFT JOIN bankruptcies b USING (source_id, case_uid)
        WHERE cp.party_id IN {_in(ids)}""", []) if ids else []:  # noqa: S608  # fmt: skip
        if (r["source_id"], r["party_id"]) not in mine:
            continue
        case = f"{r['source_id']}:{r['case_uid']}"
        events.append({"on": r["filed_on"], "kind": "CASE_FILED", "role": r["role"],
                       "ref": case, "detail": r["case_number"], "status": r["status"]})  # fmt: skip
        for when, kind in ((r["entered_on"], "JUDGMENT_ENTERED"), (r["closed_on"], "CASE_CLOSED"),
                           (r["discharge_on"], "BANKRUPTCY_DISCHARGE"),
                           (r["dismissed_on"], "BANKRUPTCY_DISMISSED")):  # fmt: skip
            if when:
                amount = r["principal"] if kind == "JUDGMENT_ENTERED" else None
                events.append({"on": when, "kind": kind, "ref": case, "amount": amount})
        if r["chapter"]:
            events.append({"on": r["petition_on"], "kind": f"BANKRUPTCY_CH{r['chapter']}",
                           "ref": case})  # fmt: skip
    for f in entity_ring(con, ref)["businesses"]:
        events.append({"on": f["formed_on"], "kind": "BUSINESS_FORMED", "ref": f["business"],
                       "detail": f"{f['name']} ({f['debtor_role']})"})  # fmt: skip
    sql = f"SELECT DISTINCT parcel_uid FROM owners WHERE party_id IN {_in(ids)}"  # noqa: S608
    owned = [str(r[0]) for r in con.execute(sql).fetchall()] if ids else []
    seen = {e["ref"] for e in events}
    for r in _rows(con, f"""
        SELECT i.source_id, i.instrument_uid, i.doc_type, i.recorded_on, i.amount,
               i.consideration, x.parcel_uid
        FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
        WHERE x.parcel_uid IN {_in(owned)} AND i.doc_type IN ('DEED', 'MORTGAGE',
              'DEED_OF_TRUST', 'RELEASE')""", []) if owned else []:  # noqa: S608  # fmt: skip
        key = f"{r['source_id']}:{r['instrument_uid']}"
        if key not in seen:
            events.append({"on": r["recorded_on"], "kind": f"{r['doc_type']}_ON_OWNED_PARCEL",
                           "ref": key, "parcel_uid": r["parcel_uid"],
                           "amount": r["amount"] or r["consideration"]})  # fmt: skip
    events.sort(key=lambda e: (e["on"] is None, e["on"] or date.min, e["kind"], e["ref"]))
    return {"debtor": ref, "name": p["raw_name"], "state": p["state"],
            "records_under_name": len(records), "events": events,
            "note": "events are gathered by exact name in the state: a namesake's records can "
                    "appear; check each ref"}  # fmt: skip


# -- (5b) rights map as of a petition date ------------------------------------------------------

STACK_KEEP = ("parcel_uid", "value", "value_tax_year", "value_basis", "value_source_id",
              "values_by_source", "equity_by_value", "mortgages_open", "owners_of_record",
              "owners_basis", "undated_left_out")  # fmt: skip
DOC_KEEP = ("source_id", "instrument_uid", "doc_type", "recorded_on", "amount", "released",
            "release_status", "parties", "subordination_links")  # fmt: skip
NOT_A_SUIT = ("bk",)


def rights_map(con: duckdb.DuckDBPyConnection, ref: str, petition: date) -> dict[str, Any]:
    """The debtor's rights map as of a petition date, from the parts the index holds, each cut
    to that date by AS_OF_RULE (valid time is the recording, filing or entry date; the index
    keeps no history of when a row was loaded):

      parcels        parcels the debtor's name held on the date: a snapshot owner observed by
                     then and not superseded (search.owners_as_of) under one of the debtor's
                     records, or the last deed recorded by then naming the name as grantee;
                     each with its stack on the date (priority_stack with as_of, trimmed)
      judgments      judgments entered on or before the date in cases naming the name
      pending_suits  non-bankruptcy cases naming the name, filed by the date, with no judgment
                     entered and no closing date on or before it
      lis_pendens    LIS_PENDENS documents recorded by the date naming the name or on a parcel
                     above, with no release recorded by then
      forced_sales   sale rows on those parcels, each marked before or on/after the date (a
                     sale row's status is the latest list's, not the status on the date)
      businesses     the entity ring's businesses formed on or before the date (roles as the
                     registry prints them now)
      events         the timeline's dated events on or before the date

    Everything is gathered by exact name in the state, as the timeline: a namesake's records
    can appear, so each ref is to be read."""
    p = _party(con, ref)
    if p is None:
        return {"error": f"no party {ref}"}
    key, state = p["name_key"], p["state"]
    records = _same_name(con, key, state, p["raw_name"])
    ids, mine = {pid for _s, pid in records}, {f"{s}:{pid}" for s, pid in records}
    cand = {str(r[0]) for r in con.execute(
        f"SELECT DISTINCT parcel_uid FROM owners WHERE party_id IN {_in(ids)}"  # noqa: S608
    ).fetchall()} if ids else set()  # fmt: skip
    hist = {str(r[0]) for r in con.execute(
        f"SELECT DISTINCT parcel_uid FROM owner_history WHERE party_id IN {_in(ids)}"  # noqa: S608
    ).fetchall()} if ids else set()  # fmt: skip
    deeded = {str(r[0]) for r in con.execute(f"""
        SELECT DISTINCT x.parcel_uid FROM instrument_parties ip
        JOIN instruments i USING (source_id, instrument_uid)
        JOIN instrument_parcels x USING (source_id, instrument_uid)
        WHERE ip.party_id IN {_in(ids)} AND ip.role = 'grantee' AND i.doc_type = 'DEED'
          AND i.recorded_on <= ?""", [petition]).fetchall()} if ids else set()  # noqa: S608  # fmt: skip
    from equity.search import owners_as_of

    every = cand | hist | deeded
    held = owners_as_of(con, every, petition) if every else {}
    gkeys = {str(g): str(k) for g, k in con.execute(
        "SELECT g, name_key(g) FROM (SELECT unnest(?::VARCHAR[]) AS g)",
        [sorted({g for h in held.values() for g in (h.get("last_deed") or {}).get("grantees")
                 or []})]).fetchall()}  # fmt: skip
    parcels = []
    for uid in sorted(held):
        h = held[uid]
        basis = []
        if any(o["ref"] in mine for o in h.get("snapshot_owners", [])):
            basis.append("snapshot_owner")
        if any(gkeys.get(g) == key for g in (h.get("last_deed") or {}).get("grantees") or []):
            basis.append("last_deed_grantee")
        if not basis:
            continue
        s = priority_stack(con, uid, None, petition)
        parcels.append({"basis": basis, "owners_on_date": h,
                        **{k: s.get(k) for k in STACK_KEEP},
                        "tax_delinquencies_listed": len(s["tax_delinquencies"]),
                        "encumbrances": [{k: d.get(k) for k in DOC_KEEP}
                                         for d in s["encumbrances"]]})  # fmt: skip
    uids = [str(x["parcel_uid"]) for x in parcels]
    cases = _rows(con, f"""
        SELECT cp.source_id || ':' || cp.case_uid AS ref, cp.source_id || ':' || cp.party_id
               AS record, cp.role, c.case_number, c.case_type, c.filed_on, c.closed_on,
               c.status, j.entered_on, j.principal
        FROM case_parties cp JOIN cases c USING (source_id, case_uid)
        LEFT JOIN judgments j USING (source_id, case_uid)
        WHERE cp.party_id IN {_in(ids)} AND c.filed_on <= ?
        ORDER BY c.filed_on, ref""", [petition]) if ids else []  # noqa: S608  # fmt: skip
    cases = [c for c in cases if c["record"] in mine]
    judgments = [c for c in cases if c["entered_on"] is not None and c["entered_on"] <= petition]
    pending = [c for c in cases if c["case_type"] not in NOT_A_SUIT
               and not (c["entered_on"] is not None and c["entered_on"] <= petition)
               and not (c["closed_on"] is not None and c["closed_on"] <= petition)]  # fmt: skip
    lp = _rows(con, f"""
        SELECT DISTINCT i.source_id, i.instrument_uid, i.recorded_on, i.amount,
               (SELECT list(DISTINCT x.parcel_uid ORDER BY x.parcel_uid)
                  FROM instrument_parcels x WHERE x.source_id = i.source_id
                   AND x.instrument_uid = i.instrument_uid) AS parcels,
               (SELECT list(DISTINCT ip.source_id || ':' || ip.party_id)
                  FROM instrument_parties ip WHERE ip.source_id = i.source_id
                   AND ip.instrument_uid = i.instrument_uid) AS party_refs
        FROM instruments i
        WHERE i.doc_type = 'LIS_PENDENS' AND i.recorded_on <= ? AND (
              EXISTS (SELECT 1 FROM instrument_parcels x WHERE x.source_id = i.source_id
                      AND x.instrument_uid = i.instrument_uid AND x.parcel_uid IN {_in(uids)})
              OR EXISTS (SELECT 1 FROM instrument_parties ip WHERE ip.source_id = i.source_id
                         AND ip.instrument_uid = i.instrument_uid
                         AND ip.party_id IN {_in(ids)}))
          AND NOT EXISTS (SELECT 1 FROM instrument_refs r JOIN instruments ri
                            ON ri.source_id = r.source_id AND ri.instrument_uid = r.from_uid
                          WHERE r.source_id = i.source_id AND r.to_uid = i.instrument_uid
                            AND r.ref_type IN ('releases', 'satisfies_judgment')
                            AND ri.recorded_on <= ?)
        ORDER BY i.recorded_on, i.instrument_uid""", [petition, petition])  # noqa: S608  # fmt: skip
    lis = [{**{k: v for k, v in r.items() if k != "party_refs"},
            "names_debtor": any(x in mine for x in r["party_refs"] or [])}
           for r in lp if (uids and set(r["parcels"] or []) & set(uids))
           or any(x in mine for x in r["party_refs"] or [])]  # fmt: skip
    sales = _rows(con, f"""
        SELECT source_id, sale_uid, sale_type, parcel_uid, status, scheduled_on, held_on,
               opening_bid, winning_bid, surplus_amount
        FROM forced_sales WHERE parcel_uid IN {_in(uids)}
        ORDER BY coalesce(held_on, scheduled_on) NULLS LAST, sale_uid""", []) if uids else []  # noqa: S608  # fmt: skip
    for r in sales:
        on = r["held_on"] or r["scheduled_on"]
        r["relative_to_petition"] = (None if on is None else
                                     "before" if on < petition else "on_or_after")  # fmt: skip
    firms = [f for f in entity_ring(con, ref)["businesses"]
             if f.get("formed_on") is not None and f["formed_on"] <= petition]  # fmt: skip
    events = [e for e in timeline(con, ref)["events"]
              if e["on"] is not None and e["on"] <= petition]  # fmt: skip
    return {
        "debtor": ref, "name": p["raw_name"], "state": state, "as_of_petition":
        petition.isoformat(), "records_under_name": len(records), "parcels": parcels,
        "judgments": judgments, "pending_suits": pending, "lis_pendens": lis,
        "forced_sales": sales,
        "businesses": [{k: f.get(k) for k in ("business", "name", "debtor_role", "formed_on")}
                       for f in firms],
        "events": events, "as_of_rule": AS_OF_RULE,
        "note": "gathered by exact name in the state: a namesake's records can appear; check "
                "each ref. A part the index does not date (a sale row's status, a registry "
                "role) is shown as loaded, not as of the date",
    }  # fmt: skip


# -- (6) household and cross-state -------------------------------------------------------------


def household(con: duckdb.DuckDBPyConnection, ref: str, limit: int = 100) -> dict[str, Any]:
    """Leads around the debtor's address: other owner records mailed at it, parcels whose
    property address it is, and the same name owning in other states with the same mailing
    ZIP. Every row is a lead to check, never an identity. Up to `limit` of each kind, in a fixed
    order; `cut` names the kinds that have more."""
    p = _party(con, ref)
    if p is None:
        return {"error": f"no party {ref}"}
    cut: list[str] = []

    def add(link: str, rows: list[dict[str, Any]]) -> None:
        if len(rows) > limit:
            cut.append(link)
        out["leads"] += [dict(r, link=link) for r in rows[:limit]]

    out: dict[str, Any] = {"debtor": ref, "address": " ".join(
        str(x) for x in (p["line1"], p["city"], p["zip5"]) if x), "leads": []}  # fmt: skip
    if p["street"] and p["zip5"]:
        add("owner_mailed_at_debtor_address", _rows(con, f"""
            SELECT DISTINCT n.source_id || ':' || n.party_id AS ref, n.raw_name, o.parcel_uid
            FROM addresses a JOIN names n ON n.address_id = a.address_id
            JOIN owners o ON o.source_id = n.source_id AND o.party_id = n.party_id
            WHERE a.zip5 = ? AND street_norm(a.line1) = ?
              AND (n.name_key <> ? OR NOT {SAME_GENERATION})
              {not_restricted("n.source_id")}
            ORDER BY ALL LIMIT {int(limit) + 1}""",  # noqa: S608
            [p["zip5"], p["street"], p["name_key"], p["raw_name"]]))  # fmt: skip
        add("parcel_at_debtor_address", _rows(con, f"""
            SELECT DISTINCT p.parcel_uid, p.source_id, n.raw_name AS owner
            FROM addresses a JOIN parcels p ON p.situs_address_id = a.address_id
            LEFT JOIN owners o ON o.source_id = p.source_id AND o.parcel_uid = p.parcel_uid
            LEFT JOIN names n ON n.source_id = o.source_id AND n.party_id = o.party_id
            WHERE a.zip5 = ? AND street_norm(a.line1) = ?
            ORDER BY ALL LIMIT {int(limit) + 1}""", [p["zip5"], p["street"]]))  # noqa: S608  # fmt: skip
    if p["zip5"]:
        others = _rows(con, f"""
            SELECT DISTINCT n.source_id || ':' || n.party_id AS ref, n.raw_name, s.state,
                   o.parcel_uid, n.address_id
            FROM names n JOIN sources s USING (source_id)
            JOIN owners o ON o.source_id = n.source_id AND o.party_id = n.party_id
            WHERE n.name_key = ? AND s.state <> ? AND n.address_id IS NOT NULL
              AND {SAME_GENERATION}
              {not_restricted("n.source_id")}
            ORDER BY ALL LIMIT 5000""", [p["name_key"], p["state"], p["raw_name"]])  # noqa: S608  # fmt: skip
        zips = addresses_by_id(con, (r["address_id"] for r in others))
        same = [r for r in others if zips.get(r["address_id"], {}).get("zip5") == p["zip5"]]
        add("same_name_other_state_same_mailing_zip",
            [{k: v for k, v in r.items() if k != "address_id"} for r in same])  # fmt: skip
        if len(others) == 5000 and "same_name_other_state_same_mailing_zip" not in cut:
            cut.append("same_name_other_state_same_mailing_zip")  # more of the name to look at
    out["cut"] = cut
    out["note"] = (
        "leads only: a shared address can be a relative, a tenant, a landlord or a "
        "mail drop; a same name elsewhere needs the matcher's evidence"
    )
    return out


# -- (4) creditor portfolios -------------------------------------------------------------------


def creditor_portfolios(
    con: duckdb.DuckDBPyConnection, state: str, min_leads: int = 3, limit: int = 100
) -> list[dict[str, Any]]:
    """Creditors on open judgment documents against A/B-graded leads in the state, with how
    many leads, the debt they hold, and the leads' known net equity: who to ask about buying
    the paper. A judgment with a recorded assignment counts for the latest assignment's
    assignee, and for no one when that names none. leads_net_equity_known adds each lead's own
    figure, so a parcel two leads own together is in it twice.
    Government creditors are kept and marked (name_flag)."""
    return _rows(con, f"""
        WITH lead_debtors AS (
            SELECT l.lead_id, l.grade, l.net_equity_known, l.parcel_value,
                   split_part(r, ':', 1) AS src, r[length(split_part(r, ':', 1)) + 2:] AS pid
            FROM leads l, unnest(l.debtor_refs) t(r)
            WHERE l.state = ? AND l.grade IN ('A', 'B') {not_restricted_refs("l.debtor_refs")}
        ), debts AS (
            SELECT DISTINCT d.lead_id, d.grade, d.net_equity_known, d.parcel_value,
                   i.source_id, i.instrument_uid, i.amount
            FROM lead_debtors d
            JOIN instrument_parties ip ON ip.source_id = d.src AND ip.party_id = d.pid
            JOIN instruments i
              ON i.source_id = ip.source_id AND i.instrument_uid = ip.instrument_uid
            WHERE i.doc_type IN ('JUDGMENT_LIEN', 'ABSTRACT_OF_JUDGMENT', 'EXECUTION')
              AND NOT EXISTS (SELECT 1 FROM instrument_refs r WHERE r.source_id = i.source_id
                              AND r.to_uid = i.instrument_uid
                              AND r.ref_type IN ('releases', 'satisfies_judgment'))
              AND coalesce(i.doc_type_raw, '') NOT LIKE '%(satisfied)'
        ), sold AS (  -- a judgment's latest recorded assignment
            SELECT r.source_id, r.to_uid AS instrument_uid, r.from_uid
            FROM instrument_refs r
            JOIN instruments a ON a.source_id = r.source_id AND a.instrument_uid = r.from_uid
            WHERE r.ref_type = 'assigns'
              AND r.to_uid IN (SELECT instrument_uid FROM debts)
            QUALIFY row_number() OVER (PARTITION BY r.source_id, r.to_uid
                                 ORDER BY a.recorded_on DESC NULLS LAST, r.from_uid DESC) = 1
        ), held AS (  -- whom it names; a sale that names no buyer leaves no one to ask
            SELECT s.source_id, s.instrument_uid, c.party_id
            FROM sold s JOIN instrument_parties c ON c.source_id = s.source_id
                 AND c.instrument_uid = s.from_uid AND c.role = 'assignee'
            UNION ALL
            SELECT c.source_id, c.instrument_uid, c.party_id
            FROM instrument_parties c SEMI JOIN debts d
              ON d.source_id = c.source_id AND d.instrument_uid = c.instrument_uid
            ANTI JOIN sold ON sold.source_id = c.source_id
                 AND sold.instrument_uid = c.instrument_uid
            WHERE c.role IN ('creditor', 'plaintiff', 'grantee', 'lienholder')
        ), creditors AS (
            SELECT d.*, n.name_key AS creditor_key, n.raw_name AS creditor, n.name_flag
            FROM debts d JOIN held c USING (source_id, instrument_uid)
            JOIN names n ON n.source_id = c.source_id AND n.party_id = c.party_id
        ), owed AS (  -- each judgment once, however many of its debtors are leads
            SELECT creditor_key, count(*) AS judgments, sum(amount) AS judgment_amount
            FROM (SELECT DISTINCT creditor_key, source_id, instrument_uid, amount FROM creditors)
            GROUP BY creditor_key
        ), equity AS (  -- each lead once, however many judgments it owes
            SELECT creditor_key, sum(net_equity_known) AS leads_net_equity_known
            FROM (SELECT DISTINCT creditor_key, lead_id, net_equity_known FROM creditors)
            GROUP BY creditor_key
        )
        SELECT creditor_key, min(creditor) AS creditor, min(name_flag) AS name_flag,
               count(DISTINCT lead_id) AS leads,
               count(DISTINCT lead_id) FILTER (WHERE grade = 'A') AS grade_a_leads,
               any_value(judgments) AS judgments, any_value(judgment_amount) AS judgment_amount,
               any_value(leads_net_equity_known) AS leads_net_equity_known,
               list(DISTINCT lead_id ORDER BY lead_id)[1:50] AS lead_ids
        FROM creditors JOIN owed USING (creditor_key) JOIN equity USING (creditor_key)
        GROUP BY creditor_key
        HAVING count(DISTINCT lead_id) >= ?
        ORDER BY grade_a_leads DESC, leads DESC, judgment_amount DESC NULLS LAST
        LIMIT {int(limit)}
    """, [state.upper(), min_leads])  # noqa: S608  # fmt: skip


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--stack", metavar="PARCEL_UID")
    g.add_argument("--badges", metavar="REF")
    g.add_argument("--ring", metavar="REF")
    g.add_argument("--timeline", metavar="REF")
    g.add_argument("--household", metavar="REF")
    g.add_argument("--portfolios", metavar="STATE")
    g.add_argument("--rights-map", metavar="REF",
                   help="the debtor's rights map as of --as-of-petition")  # fmt: skip
    ap.add_argument("--lien", help="with --stack: the lien's instrument_uid")
    ap.add_argument("--csv", type=Path, help="with --stack: also write the positions as CSV")
    ap.add_argument("--as-of", type=date.fromisoformat,
                    help="with --stack: the stack on this date (YYYY-MM-DD)")  # fmt: skip
    ap.add_argument("--as-of-petition", type=date.fromisoformat,
                    help="with --rights-map: the petition date (YYYY-MM-DD)")  # fmt: skip
    ap.add_argument("--min-leads", type=int, default=3)
    args = ap.parse_args(argv)
    if args.rights_map and not args.as_of_petition:
        ap.error("--rights-map needs --as-of-petition")
    con = connect(args.db, read_only=True)
    out: Any
    if args.stack:
        out = priority_stack(con, find_parcel(con, args.stack), args.lien, args.as_of)
        if args.csv:
            write_stack_csv(out, args.csv)
    elif args.badges:
        out = transfer_badges(con, args.badges)
    elif args.ring:
        out = entity_ring(con, args.ring)
    elif args.timeline:
        out = timeline(con, args.timeline)
    elif args.household:
        out = household(con, args.household)
    elif args.rights_map:
        out = rights_map(con, args.rights_map, args.as_of_petition)
    else:
        out = creditor_portfolios(con, args.portfolios, args.min_leads)
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
