"""Mortgage status on matched parcels, and estimated equity per debtor (exact rules, no AI).

Runs after equity.matching.resolve has built `matches`, `parcel_value` and `debtor_summary`
on the same connection. A deed of trust (the security instrument in Texas, California and
other deed-of-trust states) is a mortgage here: every rule below treats DEED_OF_TRUST as
MORTGAGE. Recorder sources (ACRIS) give mortgages, satisfactions and deeds with
their lots and parties. Only a recorded release closes a mortgage (decision 2026-12-01,
replacing the 2026-11-22 payoff and sale rules), matched to it in one of two ways:

  released_ref      a release instrument cites it (instrument_ref 'releases')
  released_parties  a release that cites nothing, decided by equity.matching.release_links:
                    same lot, recorded on or after it, a shared borrower (same name_key, a
                    key of at least two words), and a releasing party that is its lender, an
                    assignee of a recorded assignment that cites it, or MERS on both. One
                    release closes one mortgage; a mortgage is released only when every
                    pairing of the group's releases and mortgages needs it. When a release
                    pays one of several mortgages and the records do not say which, each
                    stays open with release_note 'one_of_n' and release_candidates N. No tie
                    is broken by date (the rule until 2026-12-27 took the newest mortgage;
                    on the New York test it was right on 391 of 602, release_links on 345 of
                    354 it could score: docs/release_links.md).
                    In counties whose payoffs print no lot (config/county_payoffs.yaml) the
                    payoff is found in the whole county index instead, under the stricter
                    rule of equity.matching.county_payoffs (release_basis county_lender or
                    county_assignee; docs/county_payoffs.md).

Recorded judgments of the run's debtors get the same treatment from the debt sources' own
records (equity.matching.judgment_releases): judgment_status per judgment, and in
debtor_summary judgments_paid_parties (every reading needs the judgment paid: "paid, by
matching parties"), judgments_paid_unclear (one of several, or the satisfaction could pay a
mortgage instead) and judgment_release_links. No debtor or judgment is dropped, and open_amount
still counts them.

Every other mortgage is open: no release found in the loaded records. A later sale is a
signal, not a release (signal 'sold_since': a deed recorded on the lot after it conveys the
lot to grantees none of whom is one of its borrowers). The mortgage stays open and keeps
counting against equity until a release is found; a lien that looks paid but was never
released is a lead, not a closed file. Partial releases do not close a mortgage.

Mortgage amounts are the amounts secured when recorded, not today's balance, so open debt is
an upper bound and equity a lower bound. A mortgage spanning several lots counts once per
debtor, at its full amount.

One debt recorded more than once (a correction, a re-recording, mortgages joined by a
consolidation agreement) counts once: open_mortgage_amount and equity_est take one amount per
debt (equity.matching.same_debt, whose reasons mortgage_status keeps per paper).
open_mortgages counts the papers, open_mortgage_debts the debts, and
open_mortgage_papers_amount adds up every open paper as recorded.

A deed of trust (doc_type DEED_OF_TRUST, e.g. the Utah County Recorder's D TR / TR D) counts
as a mortgage throughout: borrower, release and sale rules are the same.

Equity is only claimed where mortgages were checked. mortgage_search says how each debtor's
counties (the parcel id's FIPS prefix) were searched, by the rule in equity.mortgage_search:

  searched         in every one of them at least 95% of the loaded mortgages have a parcel
  partly_searched  in at least one of them some mortgages do, but not in all as above
  not_searched     no mortgage has a parcel in any of them, however many deeds do

mortgages_checked is true for `searched` only, and equity_est is NULL otherwise.
equity_partial_est is the same subtraction for `partly_searched`: the value less the mortgages
that were found, when others may exist.

A company's loan on lots it only leases (equity.matching.other_interest, docs/other_interest.md)
is in no total: other_interest_loans counts them, and equity is NULL where one may be the lot
owner's own (other_interest_unclear).

Condominium units: recorders index a unit's documents by unit lot, the assessment roll
carries the condominium as one billing lot. With a parcel_link source (condo_unit_of), a unit
lot's documents join to the billing lot; the release rules still run on the unit lot itself.
A billing lot stands for the whole building, so an open mortgage on a unit counts against a
debtor only when one of its borrowers has the debtor's name_key.
"""

from __future__ import annotations

import datetime as dt
import json
import tempfile
from dataclasses import replace
from pathlib import Path

import duckdb

from equity.matching.release_links import suffix_sql, usable_name
from equity.mortgage_search import county_sql, unjoined_sql

RELEASE_RULES = ("released_ref", "released_parties")


def attach(
    con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str], link_sources: list[str]
) -> None:
    from equity.matching.resolve import _view

    _view(con, "m_link", lake, link_sources, "parcel_link")
    _view(con, "m_inst", lake, sources, "instrument")
    _view(con, "m_lot", lake, sources, "instrument_parcel")
    _view(con, "m_ip", lake, sources, "instrument_party")
    _view(con, "m_party", lake, sources, "party")
    _view(con, "m_ref", lake, sources, "instrument_ref")


SQL = (
    """
CREATE TEMP TABLE unit_of AS
SELECT from_parcel_uid, any_value(to_parcel_uid) AS to_parcel_uid
FROM m_link WHERE link_type = 'condo_unit_of' GROUP BY from_parcel_uid;
CREATE TEMP TABLE m_docs AS
SELECT * FROM (
    SELECT DISTINCT l.instrument_uid, l.parcel_uid AS lot_uid,
           coalesce(u.to_parcel_uid, l.parcel_uid) AS parcel_uid,
           u.to_parcel_uid IS NOT NULL AS via_unit,
           -- A deed of trust (Utah) is the security instrument a mortgage is elsewhere.
           CASE WHEN i.doc_type = 'DEED_OF_TRUST' THEN 'MORTGAGE' ELSE i.doc_type END
               AS doc_type, i.recorded_on, i.principal_amount
    FROM m_lot l JOIN m_inst i ON i.instrument_uid = l.instrument_uid
    LEFT JOIN unit_of u ON u.from_parcel_uid = l.parcel_uid
    WHERE i.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST', 'RELEASE', 'DEED'))
WHERE parcel_uid IN (SELECT parcel_uid FROM matches);
CREATE TEMP TABLE m_names AS
SELECT DISTINCT ip.instrument_uid, ip.role, name_key(p.raw_name) AS k
FROM m_ip ip JOIN m_party p ON p.party_id = ip.party_id
WHERE ip.role IN ('borrower', 'grantee', 'lender')
  AND ip.instrument_uid IN (SELECT instrument_uid FROM m_docs)
  AND name_words(name_key(p.raw_name)) >= 2;
-- Each document's names in one role as a list: two documents are paired by lot or citation
-- first and their lists compared after (joined on the names, New York filled the disk).
CREATE TEMP TABLE m_ks AS
SELECT instrument_uid, role, list(DISTINCT k) AS ks FROM m_names GROUP BY instrument_uid, role;
CREATE TEMP TABLE cited AS
SELECT DISTINCT r.to_uid AS mortgage_uid, r.from_uid AS release_uid
FROM m_ref r WHERE r.ref_type = 'releases';
-- Inputs of equity.matching.release_links (releases that cite nothing): the lot's mortgages
-- and releases, their borrower and lender-side names, and assignees of assignments that cite
-- a mortgage.
CREATE TEMP TABLE rl_docs AS
SELECT DISTINCT instrument_uid, lot_uid, doc_type, recorded_on FROM m_docs
WHERE doc_type IN ('MORTGAGE', 'RELEASE');
CREATE TEMP TABLE rl_cited AS SELECT mortgage_uid, release_uid FROM cited;
-- The other lots those releases are recorded on, matched or not, then the lots of the releases
-- found there, to the end: a release of two lots may pay the loan on the other one, unless
-- another release pays that. So the answer for a lot does not depend on which lots are matched.
CREATE TEMP TABLE rl_span AS
SELECT DISTINCT l.instrument_uid, l.parcel_uid AS lot_uid
FROM m_lot l JOIN m_inst i USING (instrument_uid)
WHERE i.doc_type = 'RELEASE' AND l.instrument_uid NOT IN (SELECT release_uid FROM rl_cited)
QUALIFY count(*) OVER (PARTITION BY l.instrument_uid) > 1;
CREATE TEMP TABLE rl_reach AS
WITH RECURSIVE reach(lot_uid) AS (
    SELECT DISTINCT lot_uid FROM rl_docs WHERE doc_type = 'MORTGAGE'
    UNION
    SELECT b.lot_uid FROM reach r JOIN rl_span a ON a.lot_uid = r.lot_uid
    JOIN rl_span b ON b.instrument_uid = a.instrument_uid)
SELECT lot_uid FROM reach;
INSERT INTO rl_docs
SELECT DISTINCT l.instrument_uid, l.parcel_uid,
       CASE WHEN i.doc_type = 'RELEASE' THEN 'RELEASE' ELSE 'MORTGAGE' END, i.recorded_on
FROM m_lot l JOIN m_inst i USING (instrument_uid)
WHERE i.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST', 'RELEASE')
  AND l.parcel_uid IN (SELECT lot_uid FROM rl_reach)
  AND l.parcel_uid NOT IN (SELECT lot_uid FROM rl_docs);
CREATE TEMP TABLE rl_names AS
SELECT DISTINCT ip.instrument_uid,
       CASE WHEN ip.role = 'borrower' THEN 'borrower' ELSE 'lender' END AS role,
       name_key(p.raw_name) AS k
FROM m_ip ip JOIN m_party p ON p.party_id = ip.party_id
WHERE ip.role IN ('borrower', 'lender', 'creditor')
  AND ip.instrument_uid IN (SELECT instrument_uid FROM rl_docs)
  AND USABLE_BY_ROLE;
CREATE TEMP TABLE rl_deed_lots AS
SELECT DISTINCT l.instrument_uid, l.parcel_uid AS lot_uid, i.recorded_on
FROM m_lot l JOIN m_inst i USING (instrument_uid)
WHERE i.doc_type = 'DEED'
  AND l.parcel_uid IN (SELECT lot_uid FROM rl_docs WHERE doc_type = 'RELEASE');
CREATE TEMP TABLE rl_suffix AS
SELECT DISTINCT ip.instrument_uid, name_key(p.raw_name) AS k, SUFFIX_OF_NAME AS sfx
FROM m_ip ip JOIN m_party p ON p.party_id = ip.party_id
WHERE name_words(name_key(p.raw_name)) >= 2
  AND ((ip.role = 'borrower' AND ip.instrument_uid IN (SELECT instrument_uid FROM rl_docs))
       OR (ip.role = 'grantee'
           AND ip.instrument_uid IN (SELECT instrument_uid FROM rl_deed_lots)));
CREATE TEMP TABLE rl_source AS
SELECT DISTINCT instrument_uid, source_id AS source FROM m_inst
WHERE instrument_uid IN (SELECT instrument_uid FROM rl_docs);
CREATE TEMP TABLE rl_assignee AS
WITH a AS (
    SELECT DISTINCT from_uid, to_uid FROM m_ref WHERE ref_type = 'assigns'
      AND to_uid IN (SELECT instrument_uid FROM rl_docs WHERE doc_type = 'MORTGAGE'))
SELECT DISTINCT a.to_uid AS mortgage_uid, name_key(p.raw_name) AS k
FROM a JOIN m_ip ip ON ip.instrument_uid = a.from_uid AND ip.role = 'assignee'
JOIN m_party p ON p.party_id = ip.party_id
WHERE USABLE_LENDER;
CREATE TEMP TABLE rl_deeds AS
SELECT DISTINCT d.instrument_uid, d.lot_uid, d.recorded_on, ip.role AS side,
       name_key(p.raw_name) AS k
FROM rl_deed_lots d JOIN m_ip ip ON ip.instrument_uid = d.instrument_uid
                                AND ip.role IN ('grantee', 'grantor')
JOIN m_party p ON p.party_id = ip.party_id
WHERE name_words(name_key(p.raw_name)) >= 2;
""".replace("SUFFIX_OF_NAME", suffix_sql("p.raw_name"))
    .replace("USABLE_BY_ROLE", usable_name("name_key(p.raw_name)", "ip.role"))
    .replace("USABLE_LENDER", usable_name("name_key(p.raw_name)"))
)

STATUS_SQL = """
-- The releases release_links names as paying one mortgage (lien_status reads this table).
CREATE TEMP TABLE party_release AS
SELECT release_uid, mortgage_uid FROM rl_link
WHERE status = 'released_parties' AND release_uid IS NOT NULL;
CREATE TEMP TABLE mortgage_status AS
WITH sold AS (  -- a later deed on the lot to buyers of whom none was a borrower
    SELECT DISTINCT m.instrument_uid, m.lot_uid
    FROM m_docs m JOIN m_docs d ON d.lot_uid = m.lot_uid AND d.doc_type = 'DEED'
                               AND d.recorded_on > m.recorded_on
    LEFT JOIN m_ks b ON b.instrument_uid = m.instrument_uid AND b.role = 'borrower'
    LEFT JOIN m_ks g ON g.instrument_uid = d.instrument_uid AND g.role = 'grantee'
    WHERE m.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST')
      AND NOT coalesce(list_has_any(b.ks, g.ks), false)
)
SELECT m.instrument_uid, m.lot_uid, m.parcel_uid, m.via_unit, m.recorded_on, m.principal_amount,
    CASE
    WHEN m.instrument_uid IN (SELECT mortgage_uid FROM cited) THEN 'released_ref'
    WHEN l.status = 'released_parties' THEN 'released_parties'
    ELSE 'open' END AS status,
    CASE WHEN sold.lot_uid IS NOT NULL THEN 'sold_since' END AS signal,
    -- release_links: how the release side is tied to it (release_links.BASIS), the
    -- candidate mortgages and releases of its group; 'one_of_n' when a release in the group
    -- pays one of them and the records do not say which (the mortgage stays open)
    l.basis AS release_basis, l.candidates AS release_candidates,
    l.releases AS release_group_releases,
    -- the uncited release that pays it, when one release does in every reading
    l.release_uid AS party_release_uid,
    -- 'maybe_older' (county_payoffs only): the payoffs that could pay it may pay a loan made
    -- before the county's index starts, or another lien (the mortgage stays open)
    CASE WHEN l.status IN ('one_of_n', 'maybe_older')
              AND m.instrument_uid NOT IN (SELECT mortgage_uid FROM cited)
         THEN l.status END AS release_note
FROM m_docs m LEFT JOIN sold ON sold.instrument_uid = m.instrument_uid
                            AND sold.lot_uid = m.lot_uid
LEFT JOIN rl_link l ON l.mortgage_uid = m.instrument_uid
WHERE m.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST');
"""

# One debt, however often it was recorded (equity.matching.same_debt): mortgage_status gains
#   record_uid     the first recording of the same mortgage (its corrections and re-recordings
#                  share it); debt_uid: of the debt, one for the mortgages an agreement joins
#   debt_open      false when another recording of the debt is released, or the agreement is
#   debt_amount    the one amount counted for the debt; debt_papers_amount: every open paper's
#   debt_unstated  mortgages of the debt whose amount no paper states
#   agreement_uid, agreement_on, agreement_amount  the agreement whose amount is counted
#   debt_same_as, debt_agreement, debt_note, debt_maybe_same  why, as same_debt words it
DEBT_INPUT_SQL = """
CREATE TEMP TABLE sd_lot AS
SELECT lot_uid FROM m_docs WHERE doc_type = 'MORTGAGE' GROUP BY lot_uid
HAVING count(DISTINCT instrument_uid) > 1
UNION
SELECT DISTINCT l.parcel_uid FROM m_lot l JOIN m_inst i USING (instrument_uid)
WHERE i.doc_type IN ('MODIFICATION', 'EXTENSION') AND l.parcel_uid IN (SELECT lot_uid FROM m_docs);
CREATE TEMP TABLE sd_doc AS
SELECT DISTINCT instrument_uid, 'mortgage' AS kind FROM m_docs
WHERE doc_type = 'MORTGAGE' AND lot_uid IN (SELECT lot_uid FROM sd_lot)
UNION
SELECT DISTINCT i.instrument_uid, 'agreement' FROM m_inst i JOIN m_lot l USING (instrument_uid)
WHERE i.doc_type IN ('MODIFICATION', 'EXTENSION') AND l.parcel_uid IN (SELECT lot_uid FROM sd_lot);
"""

DEBT_SQL = """
CREATE OR REPLACE TEMP TABLE mortgage_status AS
SELECT m.*, coalesce(s.record_uid, m.instrument_uid) AS record_uid,
       coalesce(s.debt_uid, m.instrument_uid) AS debt_uid,
       coalesce(s.debt_open, m.status = 'open') AS debt_open,
       CASE WHEN s.paper_uid IS NULL THEN m.principal_amount ELSE s.debt_amount END
           AS debt_amount,
       CASE WHEN s.paper_uid IS NULL THEN coalesce(m.principal_amount, 0)
            ELSE s.debt_papers_amount END AS debt_papers_amount,
       CASE WHEN s.paper_uid IS NULL THEN CAST(m.principal_amount IS NULL AS INTEGER)
            ELSE s.debt_unstated END AS debt_unstated,
       s.agreement_uid, s.agreement_on, s.agreement_amount, s.debt_same_as,
       s.debt_agreement, s.debt_note, s.debt_maybe_same
FROM mortgage_status m LEFT JOIN sd_out s ON s.paper_uid = m.instrument_uid;
"""

# A company's loan on lots it only leases (equity.matching.other_interest), over the mortgages of
# the matched lots and every lot they are on. mortgage_status gains other_interest: NULL (an
# ordinary mortgage), 'not_owner' (the lot is someone else's: in no total) or 'owner_unknown'
# (no paper or roll names the lot's owner: the debtor's equity is left unknown).
LEASE_SQL = """
CREATE TEMP TABLE ol_loan AS
SELECT l.instrument_uid FROM m_lot l
WHERE l.instrument_uid IN (SELECT instrument_uid FROM m_docs WHERE doc_type = 'MORTGAGE')
GROUP BY l.instrument_uid HAVING count(DISTINCT l.parcel_uid) >= {lots};
CREATE TEMP TABLE ol_at AS
SELECT DISTINCT parcel_uid FROM m_lot
WHERE instrument_uid IN (SELECT instrument_uid FROM ol_loan) AND parcel_uid IS NOT NULL;
CREATE TEMP TABLE ol_lot AS
SELECT DISTINCT '' AS source_id, instrument_uid, parcel_uid FROM m_lot
WHERE parcel_uid IN (SELECT parcel_uid FROM ol_at);
CREATE TEMP TABLE ol_inst AS
SELECT '' AS source_id, instrument_uid, any_value(doc_type) AS doc_type,
       any_value(doc_type_raw) AS doc_type_raw, min(recorded_on) AS recorded_on
FROM m_inst WHERE doc_type IN ('DEED', 'MORTGAGE', 'DEED_OF_TRUST')
  AND instrument_uid IN (SELECT instrument_uid FROM ol_lot) GROUP BY instrument_uid;
CREATE TEMP TABLE ol_ip AS
SELECT DISTINCT '' AS source_id, instrument_uid, party_id, role FROM m_ip
WHERE instrument_uid IN (SELECT instrument_uid FROM ol_inst);
CREATE TEMP TABLE ol_owner AS
SELECT DISTINCT '' AS source_id, 'o:' || party_id AS party_id, parcel_uid FROM {snap}
WHERE parcel_uid IN (SELECT parcel_uid FROM ol_at);
CREATE TEMP TABLE ol_name AS
SELECT '' AS source_id, party_id, any_value(raw_name) AS raw_name,
       name_key(any_value(raw_name)) AS name_key FROM (
    SELECT party_id, raw_name FROM m_party WHERE party_id IN (SELECT party_id FROM ol_ip)
    UNION ALL
    SELECT 'o:' || party_id, raw_name FROM {owner}
    WHERE 'o:' || party_id IN (SELECT party_id FROM ol_owner))
GROUP BY party_id;
CREATE TEMP TABLE other_interest_lots (source_id VARCHAR, instrument_uid VARCHAR,
    parcel_uid VARCHAR, lots INTEGER, lots_with_holder INTEGER, lots_borrower_named INTEGER,
    other_holders INTEGER, holder_known BOOLEAN);
"""

LEASE_STATUS_SQL = """
CREATE OR REPLACE TEMP TABLE mortgage_status AS
SELECT m.*, CASE WHEN o.holder_known THEN 'not_owner'
                 WHEN o.instrument_uid IS NOT NULL THEN 'owner_unknown' END AS other_interest
FROM mortgage_status m LEFT JOIN other_interest_lots o
  ON o.instrument_uid = m.instrument_uid AND o.parcel_uid = m.lot_uid;
-- A debtor matched to the lot (or to a unit's billing lot) under the borrower's own name: its loan.
UPDATE mortgage_status SET other_interest = NULL
WHERE other_interest IS NOT NULL AND (instrument_uid, parcel_uid) IN (
    SELECT (ip.instrument_uid, mp.parcel_uid)
    FROM m_ip ip JOIN m_party p ON p.party_id = ip.party_id
    JOIN debtors d ON d.name_key = name_key(p.raw_name) AND d.name_key <> ''
    JOIN matches mp ON mp.debtor_party_id = d.party_id
    WHERE ip.role = 'borrower'
      AND ip.instrument_uid IN (SELECT instrument_uid FROM other_interest_lots));
"""

DEBTOR_SQL = """
CREATE TEMP TABLE debtor_mortgages AS
WITH dk AS (
    SELECT party_id, list(DISTINCT name_key) AS ks FROM debtors
    WHERE party_id IN (SELECT debtor_party_id FROM matches) GROUP BY party_id
)
SELECT x.debtor_party_id, sum(x.papers) AS open_mortgages, count(*) AS open_mortgage_debts,
       sum(x.debt_amount) AS open_mortgage_amount,
       sum(x.debt_papers_amount) AS open_mortgage_papers_amount,
       count(*) FILTER (WHERE x.debt_unstated > 0) AS open_mortgages_no_amount
FROM (SELECT mp.debtor_party_id, s.debt_uid, count(DISTINCT s.instrument_uid) AS papers,
             any_value(s.debt_amount) AS debt_amount,
             any_value(s.debt_papers_amount) AS debt_papers_amount,
             any_value(s.debt_unstated) AS debt_unstated
      FROM (SELECT DISTINCT debtor_party_id, parcel_uid FROM matches) mp
      JOIN mortgage_status s ON s.parcel_uid = mp.parcel_uid
      LEFT JOIN m_ks b ON b.instrument_uid = s.instrument_uid AND b.role = 'borrower'
      LEFT JOIN dk ON dk.party_id = mp.debtor_party_id
      WHERE s.status = 'open' AND s.debt_open AND s.other_interest IS NULL
        AND (NOT s.via_unit OR coalesce(list_has_any(b.ks, dk.ks), false))
      GROUP BY mp.debtor_party_id, s.debt_uid) x
GROUP BY x.debtor_party_id;
-- Counties (parcel id FIPS prefix) whose mortgages can be found by parcel.
CREATE TEMP TABLE recorder_county AS RECORDER_COUNTY;
CREATE TEMP TABLE debtor_checked AS
SELECT debtor_party_id,
       CASE WHEN bool_and(coalesce(c.status = 'searched', false)) THEN 'searched'
            WHEN count(c.status) > 0 THEN 'partly_searched'
            ELSE 'not_searched' END AS mortgage_search
FROM (SELECT DISTINCT debtor_party_id, left(parcel_uid, 5) AS fips FROM matches
      WHERE parcel_uid IS NOT NULL) LEFT JOIN recorder_county c USING (fips)
GROUP BY debtor_party_id;
CREATE TEMP TABLE debtor_lease_loans AS
SELECT mp.debtor_party_id,
       count(DISTINCT s.instrument_uid) FILTER (WHERE s.other_interest = 'not_owner') AS others,
       count(DISTINCT s.instrument_uid) FILTER (WHERE s.other_interest = 'owner_unknown')
         AS unclear
FROM (SELECT DISTINCT debtor_party_id, parcel_uid FROM matches) mp
JOIN mortgage_status s ON s.parcel_uid = mp.parcel_uid
WHERE s.status = 'open' AND s.debt_open AND NOT s.via_unit AND s.other_interest IS NOT NULL
GROUP BY mp.debtor_party_id;
CREATE OR REPLACE TEMP TABLE debtor_summary AS
SELECT d.*, coalesce(m.open_mortgages, 0) AS open_mortgages,
       coalesce(m.open_mortgage_debts, 0) AS open_mortgage_debts,
       coalesce(m.open_mortgage_amount, 0) AS open_mortgage_amount,
       coalesce(m.open_mortgage_papers_amount, 0) AS open_mortgage_papers_amount,
       coalesce(m.open_mortgages_no_amount, 0) AS open_mortgages_no_amount,
       coalesce(c.mortgage_search = 'searched', false) AS mortgages_checked,
       coalesce(o.others, 0) AS other_interest_loans,
       coalesce(o.unclear, 0) AS other_interest_unclear,
       CASE WHEN c.mortgage_search = 'searched' AND coalesce(o.unclear, 0) = 0
            THEN d.parcel_value - coalesce(m.open_mortgage_amount, 0) END AS equity_est,
       coalesce(c.mortgage_search, 'not_searched') AS mortgage_search,
       CASE WHEN c.mortgage_search = 'partly_searched' AND coalesce(o.unclear, 0) = 0
            THEN d.parcel_value - coalesce(m.open_mortgage_amount, 0) END AS equity_partial_est
FROM debtor_summary d LEFT JOIN debtor_mortgages m USING (debtor_party_id)
LEFT JOIN debtor_checked c USING (debtor_party_id)
LEFT JOIN debtor_lease_loans o USING (debtor_party_id);
DROP TABLE debtor_lease_loans;
""".replace("RECORDER_COUNTY", county_sql("m_inst", "m_lot", "instrument_uid", "m_unjoined"))


# Judgments of the match's debtors that a satisfaction citing nothing may pay
# (equity.matching.judgment_releases). Nothing is dropped: open_amount still counts them; these
# columns say which are paid by matching parties and which are one of several.
JUDGMENT_SQL = """
CREATE OR REPLACE TEMP TABLE judgment_status AS
SELECT DISTINCT d.instrument_uid, l.status, l.release_uid, l.basis, l.candidates, l.releases
FROM debtors d JOIN jr_link l ON l.judgment_uid = d.instrument_uid
WHERE NOT d.released;
CREATE OR REPLACE TEMP TABLE debtor_summary AS
SELECT s.*, coalesce(j.paid, 0) AS judgments_paid_parties,
       coalesce(j.unsettled, 0) AS judgments_paid_unclear,
       j.links AS judgment_release_links
FROM debtor_summary s LEFT JOIN (
    SELECT d.party_id AS debtor_party_id,
           count(DISTINCT d.instrument_uid) FILTER (WHERE j.status IN ('paid_parties',
                                                                       'maybe_paid')) AS paid,
           count(DISTINCT d.instrument_uid) FILTER (WHERE j.status IN ('one_of_n', 'unclear'))
             AS unsettled,
           list(DISTINCT {'instrument_uid': d.instrument_uid, 'status': j.status,
                          'release_uid': j.release_uid, 'basis': j.basis,
                          'candidates': j.candidates}) AS links
    FROM debtors d JOIN judgment_status j USING (instrument_uid)
    GROUP BY d.party_id) j USING (debtor_party_id);
"""


def _has(con: duckdb.DuckDBPyConnection, name: str) -> bool:
    return bool(
        con.execute(
            "SELECT count(*) FROM (SELECT table_name FROM duckdb_tables() UNION ALL "
            "SELECT view_name FROM duckdb_views()) WHERE table_name = ?",
            [name],
        ).fetchone()[0]  # type: ignore[index]
    )


def judgments(con: duckdb.DuckDBPyConnection) -> None:
    """Settle the debtors' recorded judgments from the debt sources' own records (d_inst,
    d_ip, d_party, d_ref): judgment_status, and debtor_summary's judgment columns."""
    from equity.matching import judgment_releases

    if not all(_has(con, t) for t in ("debtors", "debtor_summary", "d_inst", "d_ip", "d_party",
                                      "d_ref")):  # fmt: skip
        return
    judgment_releases.build_inputs(
        con, "d_inst", "d_ip", "d_party", "d_ref",
        judgments="instrument_uid IN (SELECT instrument_uid FROM debtors)",
    )  # fmt: skip
    judgment_releases.link(con)
    con.execute(JUDGMENT_SQL)
    for t in ("jr_docs", "jr_names", "jr_ref", "jr_cited", "jr_assignee", "jr_pair", "jr_link"):
        con.execute(f"DROP TABLE IF EXISTS {t}")


def county_links(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str]) -> None:
    """Payoffs that print no lot (config/county_payoffs.yaml), tied to the matched lots'
    mortgages by equity.matching.county_payoffs: its rows join rl_link for mortgages the lot
    rule has nothing on, with basis county_<tie>. Papers the lot rule paired take no part."""
    from equity.matching import county_payoffs
    from equity.matching.resolve import COLUMNS, _view

    use = {s: r for s, r in county_payoffs.rules().items() if s in sources}
    if not use:
        return
    cols = {**COLUMNS["instrument"], "legal_desc_raw": "VARCHAR"}
    for name, table in (("cp_inst", "instrument"), ("cp_ip", "instrument_party"),
                        ("cp_party", "party"), ("cp_ref", "instrument_ref")):  # fmt: skip
        _view(con, name, lake, sorted(use), table, cols if table == "instrument" else None)
    county_payoffs.build_inputs(con, "cp_inst", "cp_ip", "cp_party", "cp_ref", use)
    con.execute("INSERT INTO cp_cited SELECT release_uid, mortgage_uid FROM rl_pair")
    county_payoffs.link(con)
    con.execute("""
        INSERT INTO rl_link
        SELECT mortgage_uid, status, release_uid, 'county_' || basis, candidates, releases
        FROM cp_link WHERE mortgage_uid IN (SELECT instrument_uid FROM rl_docs)
          AND mortgage_uid NOT IN (SELECT mortgage_uid FROM rl_link)""")
    for v in ("cp_inst", "cp_ip", "cp_party", "cp_ref"):
        con.execute(f"DROP VIEW {v}")
    for v in ("cp_docs", "cp_names", "cp_lots", "cp_cited", "cp_assigns", "cp_pair", "cp_link",
              "cp_suffix", "cp_weak"):  # fmt: skip
        con.execute(f"DROP TABLE {v}")


def one_debt(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str]) -> None:
    """mortgage_status's debt columns: which mortgages are one debt, and the one amount."""
    from equity.matching import recorded_again, same_debt
    from equity.matching.resolve import COLUMNS, _view

    con.execute(DEBT_INPUT_SQL)
    _view(con, "sd_inst", lake, sources, "instrument",
          {**COLUMNS["instrument"], "executed_on": "DATE"})  # fmt: skip
    released = dict(con.execute("""
        SELECT s.instrument_uid, bool_or(s.status <> 'open') FROM mortgage_status s
        GROUP BY 1""").fetchall())  # fmt: skip
    paid: dict[str, dt.date | None] = {}
    for uid, on, blank in con.execute("""
        SELECT x.uid, max(r.recorded_on), bool_or(r.recorded_on IS NULL) FROM (
            SELECT to_uid AS uid, from_uid AS by_uid FROM m_ref WHERE ref_type = 'releases'
            UNION SELECT mortgage_uid, release_uid FROM party_release) x
        LEFT JOIN sd_inst r ON r.instrument_uid = x.by_uid
        WHERE x.uid IN (SELECT instrument_uid FROM sd_doc) GROUP BY 1""").fetchall():
        paid[uid] = None if blank else on
    papers = [
        same_debt.Paper(
            uid=uid, kind=kind, on=on, amount=amount, raw=raw,
            released=bool(released.get(uid)) or uid in paid, released_on=paid.get(uid),
            debtors=frozenset(debtors or ()), creditors=frozenset(creditors or ()),
            lots=frozenset(lots or ()), signed_on=signed, parties=frozenset(parties or ()),
        )
        for (uid, kind, on, amount, raw, signed, debtors, creditors, lots,
             parties) in con.execute("""
            SELECT d.instrument_uid, any_value(d.kind), min(i.recorded_on),
                   any_value(i.principal_amount), any_value(i.doc_type_raw), min(i.executed_on),
                   any_value(b.ks), any_value(l.ks), any_value(t.lots), any_value(n.ks)
            FROM sd_doc d JOIN sd_inst i ON i.instrument_uid = d.instrument_uid
            LEFT JOIN m_ks b ON b.instrument_uid = d.instrument_uid AND b.role = 'borrower'
            LEFT JOIN m_ks l ON l.instrument_uid = d.instrument_uid AND l.role = 'lender'
            LEFT JOIN (SELECT instrument_uid, list(DISTINCT parcel_uid) AS lots FROM m_lot
                       WHERE instrument_uid IN (SELECT instrument_uid FROM sd_doc)
                       GROUP BY 1) t ON t.instrument_uid = d.instrument_uid
            LEFT JOIN (SELECT ip.instrument_uid, list(DISTINCT name_key(p.raw_name)) AS ks
                       FROM m_ip ip JOIN m_party p ON p.party_id = ip.party_id
                       WHERE ip.instrument_uid IN (SELECT instrument_uid FROM sd_doc
                                                   WHERE kind = 'agreement')
                         AND name_words(name_key(p.raw_name)) >= 2
                       GROUP BY 1) n ON n.instrument_uid = d.instrument_uid
            GROUP BY d.instrument_uid ORDER BY d.instrument_uid""").fetchall()
    ]  # fmt: skip
    marks = ", ".join(f"'{r}'" for r in same_debt.REFS)
    refs = con.execute(f"""
        SELECT DISTINCT from_uid, to_uid, ref_type FROM m_ref
        WHERE ref_type IN ({marks}) AND (
            from_uid IN (SELECT instrument_uid FROM sd_doc)
            OR to_uid IN (SELECT instrument_uid FROM sd_doc))""").fetchall()  # noqa: S608  # fmt: skip
    again = tuple(f"{s}:" for s in recorded_again.load_sources())
    if again:
        # names as equity.matching.recorded_again reads them: a lender may be one word (MERS)
        said = {u: (lenders, suffix) for u, lenders, suffix in con.execute(f"""
            SELECT ip.instrument_uid, list(DISTINCT name_key(p.raw_name)) FILTER (
                       WHERE ip.role = 'lender'
                         AND {usable_name("name_key(p.raw_name)", "ip.role")}),
                   list(DISTINCT {suffix_sql("p.raw_name")})
                       FILTER (WHERE ip.role = 'borrower')
            FROM m_ip ip JOIN m_party p ON p.party_id = ip.party_id
            WHERE ip.instrument_uid IN (SELECT instrument_uid FROM sd_doc) GROUP BY 1
            """).fetchall()}  # noqa: S608  # fmt: skip
        refs += same_debt.recorded_again(
            replace(p, creditors=frozenset(said[p.uid][0] or ()),
                    suffix=" ".join(sorted(filter(None, said[p.uid][1] or ()))))
            for p in papers if p.uid.startswith(again) and p.uid in said)  # fmt: skip
    by = {p.uid: p for p in papers}
    rows = []
    for d in same_debt.group(papers, refs):
        ag = by[d.agreement] if d.agreement and d.amount_from == d.agreement else None
        for p in d.papers:
            if p["uid"] == d.agreement:
                continue
            rows.append([
                p["uid"], p["record"], d.uid, d.open, d.amount, d.papers_amount, len(d.unstated),
                ag.uid if ag else None, ag.on if ag else None, d.amount if ag else None,
                [f"{s['reason']} {s['uid']}" for s in p["same_as"]],
                f"{p['agreement_reason']} {d.agreement}" if d.agreement else None,
                d.note, d.maybe_same])  # fmt: skip
    con.execute("""
        CREATE TEMP TABLE sd_out (paper_uid VARCHAR, record_uid VARCHAR, debt_uid VARCHAR,
            debt_open BOOLEAN, debt_amount DOUBLE, debt_papers_amount DOUBLE,
            debt_unstated INTEGER, agreement_uid VARCHAR, agreement_on DATE,
            agreement_amount DOUBLE, debt_same_as VARCHAR[], debt_agreement VARCHAR,
            debt_note VARCHAR, debt_maybe_same VARCHAR[])""")
    with tempfile.TemporaryDirectory() as tmp:  # one file: a row at a time is slow in a state run
        path = Path(tmp) / "debts.json"
        with path.open("w") as f:
            for r in rows:
                f.write(json.dumps(r, default=str) + "\n")
        cols = [r[0] for r in con.execute("DESCRIBE sd_out").fetchall()]
        types = [r[1] for r in con.execute("DESCRIBE sd_out").fetchall()]
        if rows:
            pick = ", ".join(
                f"CAST(json_extract(j, '$[{i}]') AS {t}) AS {c}" if t.endswith("[]")
                else f"CAST(json_extract_string(j, '$[{i}]') AS {t}) AS {c}"
                for i, (c, t) in enumerate(zip(cols, types, strict=True)))  # fmt: skip
            con.execute(f"""INSERT INTO sd_out SELECT {pick} FROM read_json_objects(
                '{path}', format='newline_delimited') t(j)""")  # noqa: S608  # fmt: skip
    con.execute(DEBT_SQL)
    con.execute("DROP VIEW sd_inst; DROP TABLE sd_out; DROP TABLE sd_doc; DROP TABLE sd_lot")


def lease_loans(con: duckdb.DuckDBPyConnection) -> None:
    """mortgage_status.other_interest: mortgages a company took on lots it does not own."""
    from equity.matching import other_interest

    none = "(SELECT NULL::VARCHAR AS party_id, NULL::VARCHAR AS {} WHERE false)"
    roll = _has(con, "o_snap") and _has(con, "o_party")
    con.execute(LEASE_SQL.format(
        lots=other_interest.MIN_LOTS, snap="o_snap" if roll else none.format("parcel_uid"),
        owner="o_party" if roll else none.format("raw_name")))  # fmt: skip
    other_interest.build(con, tables={
        "instruments": "ol_inst", "instrument_parcels": "ol_lot", "instrument_parties": "ol_ip",
        "names": "ol_name", "owners": "ol_owner"})  # fmt: skip
    con.execute(LEASE_STATUS_SQL)
    for t in ("ol_loan", "ol_at", "ol_lot", "ol_inst", "ol_ip", "ol_owner", "ol_name",
              "other_interest_lots"):  # fmt: skip
        con.execute(f"DROP TABLE {t}")


def unjoined(con: duckdb.DuckDBPyConnection) -> None:
    """m_unjoined: recorder sources whose mortgages name parcels the owner sources' rolls number
    another way (equity.mortgage_search), so finding no mortgage there says nothing."""
    roll = "o_parcel" if _has(con, "o_parcel") else "(SELECT NULL::VARCHAR AS parcel_uid LIMIT 0)"
    sql = unjoined_sql("m_inst", "m_lot", "instrument_uid", roll,
                       "(SELECT from_parcel_uid FROM m_link "
                       "WHERE link_type = 'condo_unit_of')")  # fmt: skip
    con.execute(f"CREATE OR REPLACE TEMP TABLE m_unjoined AS {sql}")


def compute(
    con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str], link_sources: list[str]
) -> None:
    from equity.matching import release_links

    attach(con, lake, sources, link_sources)
    con.execute(SQL)
    release_links.link(con)
    county_links(con, lake, sources)
    con.execute(STATUS_SQL)
    one_debt(con, lake, sources)
    lease_loans(con)
    unjoined(con)
    con.execute(DEBTOR_SQL)
    con.execute("DROP TABLE m_unjoined")
    con.execute(
        "DROP TABLE IF EXISTS rl_names; DROP TABLE IF EXISTS rl_assignee; "
        "DROP TABLE IF EXISTS rl_pair; DROP TABLE IF EXISTS rl_docs; "
        "DROP TABLE IF EXISTS rl_deeds; DROP TABLE IF EXISTS rl_bought; "
        "DROP TABLE IF EXISTS rl_suffix; DROP TABLE IF EXISTS rl_source; "
        "DROP TABLE IF EXISTS rl_copy; "
        "DROP TABLE IF EXISTS rl_soon; DROP TABLE IF EXISTS rl_age; "
        "DROP TABLE IF EXISTS rl_new; DROP TABLE IF EXISTS rl_link; DROP TABLE IF EXISTS rl_cited"
    )
    judgments(con)


def summary(con: duckdb.DuckDBPyConnection) -> dict[str, object]:
    sql = "SELECT status, count(*) FROM mortgage_status GROUP BY 1 ORDER BY 1"
    by_status = dict(con.execute(sql).fetchall())
    row = con.execute(
        "SELECT count(*) FILTER (WHERE equity_est > 0), round(sum(equity_est) FILTER ("
        "WHERE equity_est > 0), 2) FROM debtor_summary WHERE has_auto"
    ).fetchone()
    return {
        "mortgage_lots_by_status": by_status,
        "debtors_auto_with_positive_equity": row[0] if row else 0,
        "equity_est_auto_positive": row[1] if row else None,
    }
