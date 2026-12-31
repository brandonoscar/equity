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
from datetime import date, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any

import duckdb

from equity import chain_of_title
from equity.config import _load
from equity.matching.holders import holder_of_record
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
    when only one release can pay it, basis (lender, assignee, mers, doubt) and the group's
    release count. With as_of, only releases recorded on or before it."""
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
    uids = [d["instrument_uid"] for d in mtgs] + [r["instrument_uid"] for r in rels]
    cited = _rows(con, f"""
        SELECT DISTINCT to_uid, from_uid FROM instrument_refs WHERE ref_type = 'releases'
          AND (to_uid IN {_in(uids)} OR from_uid IN {_in(uids)})""", [])  # noqa: S608  # fmt: skip
    roles = _rows(con, f"""
        SELECT source_id, instrument_uid, party_id, role FROM {_doc_table(con)}
        WHERE role IN {_in(("borrower", *RELEASE_LENDER_ROLES))}
          AND instrument_uid IN {_in(uids)}""", [])  # noqa: S608  # fmt: skip
    who = names_by_party(con, {(r["source_id"], r["party_id"]) for r in roles})
    names = [(r["instrument_uid"], "borrower" if r["role"] == "borrower" else "lender",
              who[(r["source_id"], r["party_id"])])
             for r in roles if (r["source_id"], r["party_id"]) in who]  # fmt: skip
    assignees = [(d["instrument_uid"], n) for d in mtgs
                 for a in d.get("assignments", []) for n in a["assignees"]]  # fmt: skip
    links = release_links.for_lot(
        [(d["instrument_uid"], d["recorded_on"]) for d in mtgs],
        [(r["instrument_uid"], r["recorded_on"]) for r in rels],
        names,
        assignees,
        [(str(c["to_uid"]), str(c["from_uid"])) for c in cited],
    )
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
    its other statuses (likely_paid, recent_loan, one_of_n, too_many) leave the mortgage open.
    With as_of, a link counts only when its payoff is known and recorded by then; one paid by
    an unknown paper of several reads date_unknown and stays open."""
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
        SELECT p.*, i.recorded_on AS paid_on FROM payoff_links p LEFT JOIN instruments i
          ON i.source_id = p.source_id AND i.instrument_uid = p.release_uid
        WHERE p.mortgage_uid IN {_in(d["instrument_uid"] for d in mtgs)}""", [])}  # noqa: S608  # fmt: skip
    for d in mtgs:
        r = rows.get((d["source_id"], d["instrument_uid"]))
        if r is None:
            continue
        status = "released_parties" if r["status"] == "paid" else r["status"]
        if as_of is not None and r["release_uid"] is None:
            status = "date_unknown"
        elif as_of is not None and (r["paid_on"] is None or r["paid_on"] > as_of):
            continue
        d["release_link"] = {"status": status, "release_uid": r["release_uid"],
                             "basis": r["basis"], "candidates": r["candidates"],
                             "releases": r["releases"]}  # fmt: skip
        if status == "released_parties":
            d["released"] = True
    return covered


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
    con: duckdb.DuckDBPyConnection, docs: list[dict[str, Any]], as_of: date | None = None
) -> None:
    """Each document's release status, its partial releases, and its renewal or re-recording
    links, from instrument_refs as recorded (nothing inferred):

      release_status  released                  a release or satisfaction points at it, or
                                                its raw type reads '(satisfied)'
                      released_by_parties       a release that cites nothing pays it, by
                                                release_links (_party_releases), or a
                                                satisfaction pays the judgment, by
                                                judgment_releases (_judgment_party_releases):
                                                "paid, by matching parties"
                      partial_release_recorded  only a partial release points at it (it may
                                                free another parcel than this one)
                      no_release_linked         none does, and its source links releases to
                                                the documents they release
                      source_links_no_releases  none does, and its source links no release to
                                                any document: a release may exist unlinked
      partial_releases  the partial releases pointing at it
      renewal_links     extends / re_records refs: the documents that renew or re-record it
                        (direction 'by') and the documents it renews or re-records ('of')
      subordination_links  subordinates refs as recorded: the subordination documents that
                        point at it (direction 'by': the document named is put behind another
                        by that record) and, on a subordination document, the documents it
                        names ('of'). Listed only: the stack's order is not changed, and what
                        the subordination ranks it behind is in the record, not here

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
        if (d.get("release_link") or {}).get("status") == "released_parties" or (
            d.get("judgment_release_link") or {}
        ).get("status") == "paid_parties":
            d["release_status"] = "released_by_parties"
        elif d["released"]:
            d["release_status"] = "released"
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


def equity_by_value(values: list[dict[str, Any]], docs: list[dict[str, Any]]
                    ) -> list[dict[str, Any]]:  # fmt: skip
    """Beside each source's value (values_by_source), that value less the principal the open
    mortgages and deeds of trust of the stack state: gross equity by value source, one row per
    source, never combined. Mortgages stating no principal are counted, not guessed, and then
    the figure is an upper bound (`open_mortgages_without_amount` > 0)."""
    m = _mortgages_open(docs)
    known = m["principal_known"]
    return [{"source_id": v["source_id"], "tax_year": v["tax_year"], "basis": v["basis"],
             "value": v["value"], "open_mortgage_principal_known": known,
             "open_mortgages_without_amount": m["without_amount"],
             "value_less_open_mortgages": round(float(v["value"]) - known, 2)}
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
    _assignment_chains(con, docs, as_of)
    _party_releases(con, docs, parcel, as_of)
    _judgment_party_releases(con, docs, as_of)
    _release_and_renewal(con, docs, as_of)
    _mortgages_between_recordings(con, docs)
    periods = chain_of_title.periods(con, [parcel])
    for d in docs:
        d["holder_of_record"] = _holder_of_record(d)
        on = d["recorded_on"]
        # who the deed chain vests the parcel in on the recording date (a deed recorded the
        # same day counts as in force: the index has no time of day); None: no chain built
        d["vesting_at_recording"] = (None if periods is None or on is None
                                     else chain_of_title.owners_on(periods, on))  # fmt: skip
    if as_of is None:
        value = con.execute("""
            SELECT max(coalesce(appraised_total, assessed_value)), max(tax_year)
            FROM parcel_values WHERE parcel_uid = ?""", [parcel]).fetchone()  # fmt: skip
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
        "equity_by_value": equity_by_value(by_source, docs), "encumbrances": docs,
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
            "mortgages_open": _mortgages_open(docs),
            "as_of_rule": AS_OF_RULE,
        }
    out["positions"] = [_position(d, docs, tax, out["value"], share) for d in docs
                        if not d["released"]]  # fmt: skip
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
    pos = _position(mine, docs, tax, out["value"], share)
    junior = [d for d in docs if not d["released"] and d["instrument_uid"] != lien
              and d["instrument_uid"] not in pos["senior"]]  # fmt: skip
    out["position"] = {
        "lien": lien, "recorded_on": mine["recorded_on"], "rank": pos["rank"],
        "senior": pos["senior"], "junior": [d["instrument_uid"] for d in junior],
        "senior_amount_known": pos["amount_ahead_known"],
        "senior_amount_unknown": pos["amount_ahead_unknown"],
        "senior_land_contracts_amount_unstated": pos["land_contracts_ahead_amount_unstated"],
        "same_day_as_lien": pos["same_day"],
        "equity_behind_lien": pos["equity_behind"],
        "equity_share_behind_lien": pos["equity_share_behind"],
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


def _mortgages_open(docs: list[dict[str, Any]]) -> dict[str, Any]:
    """The mortgages and deeds of trust in a stack with no release counted: their refs, the
    principal they state, and how many state none."""
    open_ = [d for d in docs if d["doc_type"] in MORTGAGES and not d["released"]]
    return {
        "refs": [f"{d['source_id']}:{d['instrument_uid']}" for d in open_],
        "principal_known": sum(float(d["amount"]) for d in open_ if d["amount"] is not None),
        "without_amount": sum(d["amount"] is None for d in open_),
    }


def _position(d: dict[str, Any], docs: list[dict[str, Any]], tax: list[dict[str, Any]],
              value: Any, share: float | None) -> dict[str, Any]:  # fmt: skip
    """One encumbrance's place in the stack: the open documents ahead of it (tax liens, and
    anything recorded the same day or before, same-day as senior), delinquent tax listings
    (unknown amounts), the known amount ahead, and the equity behind it when every amount
    ahead is known. A land contract ahead with no stated amount is listed apart
    (land_contracts_ahead_amount_unstated) and leaves the equity as it is: its balance is not
    in the record, and none is guessed."""
    when = d["recorded_on"]
    senior = [s for s in docs if not s["released"] and s["instrument_uid"] != d["instrument_uid"]
              and (s["doc_type"] in TAX_LIENS
                   or (when and s["recorded_on"] and s["recorded_on"] <= when))]  # fmt: skip
    known = sum(float(s["amount"]) for s in senior if s["amount"] is not None)
    unstated = [s["instrument_uid"] for s in senior
                if s["amount"] is None and s["doc_type"] in LAND_CONTRACTS]  # fmt: skip
    unknown = [s["instrument_uid"] for s in senior
               if s["amount"] is None and s["doc_type"] not in LAND_CONTRACTS]  # fmt: skip
    unknown += [f"{t['source_id']}:{t['certificate_no'] or 'delinquent'}" for t in tax]
    equity = None
    if value is not None and not unknown:
        equity = round(float(value) - known, 2)
    return {
        "instrument_uid": d["instrument_uid"], "doc_type": d["doc_type"],
        "kind": _kind(d["doc_type"]), "recorded_on": when,
        "amount": d["amount"], "rank": 1 + len(senior) + len(tax),
        "senior": [s["instrument_uid"] for s in senior],
        "same_day": [s["instrument_uid"] for s in senior if s["recorded_on"] == when],
        "amount_ahead_known": known, "amount_ahead_unknown": unknown,
        "land_contracts_ahead_amount_unstated": unstated,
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
                    "release_status", "partial_releases", "renewal_links")  # fmt: skip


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
