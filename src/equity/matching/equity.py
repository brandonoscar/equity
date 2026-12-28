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

A deed of trust (doc_type DEED_OF_TRUST, e.g. the Utah County Recorder's D TR / TR D) counts
as a mortgage throughout: borrower, release and sale rules are the same.

Equity is only claimed where mortgages were checked: a debtor's equity_est is NULL
(mortgages_checked false) when any of its matched parcels is in a county (the parcel id's
FIPS prefix) where the run's recorder sources have no recorded lot at all.

Condominium units: recorders index a unit's documents by unit lot, the assessment roll
carries the condominium as one billing lot. With a parcel_link source (condo_unit_of), a unit
lot's documents join to the billing lot; the release rules still run on the unit lot itself.
A billing lot stands for the whole building, so an open mortgage on a unit counts against a
debtor only when one of its borrowers has the debtor's name_key.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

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


SQL = """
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
CREATE TEMP TABLE rl_names AS
SELECT DISTINCT ip.instrument_uid,
       CASE WHEN ip.role = 'borrower' THEN 'borrower' ELSE 'lender' END AS role,
       name_key(p.raw_name) AS k
FROM m_ip ip JOIN m_party p ON p.party_id = ip.party_id
WHERE ip.role IN ('borrower', 'lender', 'creditor')
  AND ip.instrument_uid IN (SELECT instrument_uid FROM rl_docs)
  AND name_words(name_key(p.raw_name)) >= 2;
CREATE TEMP TABLE rl_assignee AS
WITH a AS (
    SELECT DISTINCT from_uid, to_uid FROM m_ref WHERE ref_type = 'assigns'
      AND to_uid IN (SELECT instrument_uid FROM rl_docs WHERE doc_type = 'MORTGAGE'))
SELECT DISTINCT a.to_uid AS mortgage_uid, name_key(p.raw_name) AS k
FROM a JOIN m_ip ip ON ip.instrument_uid = a.from_uid AND ip.role = 'assignee'
JOIN m_party p ON p.party_id = ip.party_id
WHERE name_words(name_key(p.raw_name)) >= 2;
"""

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
    -- release_links: how the release side is tied to it (lender, assignee, mers, doubt), the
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
CREATE TEMP TABLE debtor_mortgages AS
WITH dk AS (
    SELECT party_id, list(DISTINCT name_key) AS ks FROM debtors
    WHERE party_id IN (SELECT debtor_party_id FROM matches) GROUP BY party_id
)
SELECT x.debtor_party_id, count(*) AS open_mortgages,
       sum(x.principal_amount) AS open_mortgage_amount,
       count(*) FILTER (WHERE x.principal_amount IS NULL) AS open_mortgages_no_amount
FROM (SELECT DISTINCT mp.debtor_party_id, s.instrument_uid, s.principal_amount
      FROM (SELECT DISTINCT debtor_party_id, parcel_uid FROM matches) mp
      JOIN mortgage_status s ON s.parcel_uid = mp.parcel_uid
      LEFT JOIN m_ks b ON b.instrument_uid = s.instrument_uid AND b.role = 'borrower'
      LEFT JOIN dk ON dk.party_id = mp.debtor_party_id
      WHERE s.status = 'open'
        AND (NOT s.via_unit OR coalesce(list_has_any(b.ks, dk.ks), false))) x
GROUP BY x.debtor_party_id;
-- Counties (parcel id FIPS prefix) where the recorder sources have any recorded lot.
CREATE TEMP TABLE recorder_county AS
SELECT DISTINCT split_part(parcel_uid, '-', 1) AS county FROM m_lot;
CREATE TEMP TABLE debtor_checked AS
SELECT debtor_party_id,
       bool_and(split_part(parcel_uid, '-', 1) IN (SELECT county FROM recorder_county))
           AS mortgages_checked
FROM (SELECT DISTINCT debtor_party_id, parcel_uid FROM matches WHERE parcel_uid IS NOT NULL)
GROUP BY debtor_party_id;
CREATE OR REPLACE TEMP TABLE debtor_summary AS
SELECT d.*, coalesce(m.open_mortgages, 0) AS open_mortgages,
       coalesce(m.open_mortgage_amount, 0) AS open_mortgage_amount,
       coalesce(m.open_mortgages_no_amount, 0) AS open_mortgages_no_amount,
       coalesce(c.mortgages_checked, false) AS mortgages_checked,
       CASE WHEN c.mortgages_checked
            THEN d.parcel_value - coalesce(m.open_mortgage_amount, 0) END AS equity_est
FROM debtor_summary d LEFT JOIN debtor_mortgages m USING (debtor_party_id)
LEFT JOIN debtor_checked c USING (debtor_party_id);
"""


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
    for v in ("cp_docs", "cp_names", "cp_lots", "cp_cited", "cp_assigns", "cp_pair", "cp_link"):
        con.execute(f"DROP TABLE {v}")


def compute(
    con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str], link_sources: list[str]
) -> None:
    from equity.matching import release_links

    attach(con, lake, sources, link_sources)
    con.execute(SQL)
    release_links.link(con)
    county_links(con, lake, sources)
    con.execute(STATUS_SQL)
    con.execute(
        "DROP TABLE IF EXISTS rl_names; DROP TABLE IF EXISTS rl_assignee; "
        "DROP TABLE IF EXISTS rl_pair; DROP TABLE IF EXISTS rl_docs; "
        "DROP TABLE IF EXISTS rl_link; DROP TABLE IF EXISTS rl_cited"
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
