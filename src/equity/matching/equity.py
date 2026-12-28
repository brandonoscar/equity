"""Mortgage status on matched parcels, and estimated equity per debtor (exact rules, no AI).

Runs after equity.matching.resolve has built `matches`, `parcel_value` and `debtor_summary`
on the same connection. A deed of trust (the security instrument in Texas, California and
other deed-of-trust states) is a mortgage here: every rule below treats DEED_OF_TRUST as
MORTGAGE. Recorder sources (ACRIS) give mortgages, satisfactions and deeds with
their lots and parties. Only a recorded release closes a mortgage (decision 2026-12-01,
replacing the 2026-11-22 payoff and sale rules), matched to it in one of two ways:

  released_ref      a release instrument cites it (instrument_ref 'releases')
  released_parties  a release that cites nothing, recorded on the same lot on or after it,
                    names one of its borrowers (same name_key; a key needs at least two
                    words). Each such release closes one mortgage only: the latest one
                    recorded on or before it that no release cites (about 3% of ACRIS
                    satisfactions cite the mortgage they pay off).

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

Equity is only claimed where mortgages were checked. mortgage_search says how each debtor's
counties (the parcel id's FIPS prefix) were searched, by the rule in equity.mortgage_search:

  searched         in every one of them at least 95% of the loaded mortgages have a parcel
  partly_searched  in at least one of them some mortgages do, but not in all as above
  not_searched     no mortgage has a parcel in any of them, however many deeds do

mortgages_checked is true for `searched` only, and equity_est is NULL otherwise.
equity_partial_est is the same subtraction for `partly_searched`: the value less the mortgages
that were found, when others may exist.

Condominium units: recorders index a unit's documents by unit lot, the assessment roll
carries the condominium as one billing lot. With a parcel_link source (condo_unit_of), a unit
lot's documents join to the billing lot; the release rules still run on the unit lot itself.
A billing lot stands for the whole building, so an open mortgage on a unit counts against a
debtor only when one of its borrowers has the debtor's name_key.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from equity.mortgage_search import county_sql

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
-- A release that cites nothing closes the latest earlier mortgage on its lot that shares a
-- borrower name and that no release cites: one mortgage per release.
CREATE TEMP TABLE party_release AS
SELECT s.instrument_uid AS release_uid, m.instrument_uid AS mortgage_uid
FROM m_docs s JOIN m_docs m ON m.lot_uid = s.lot_uid
                           AND m.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST')
                           AND m.recorded_on <= s.recorded_on
JOIN m_ks sn ON sn.instrument_uid = s.instrument_uid AND sn.role = 'borrower'
JOIN m_ks mn ON mn.instrument_uid = m.instrument_uid AND mn.role = 'borrower'
WHERE s.doc_type = 'RELEASE'
  AND s.instrument_uid NOT IN (SELECT release_uid FROM cited)
  AND m.instrument_uid NOT IN (SELECT mortgage_uid FROM cited)
  AND list_has_any(sn.ks, mn.ks)
QUALIFY row_number() OVER (PARTITION BY s.instrument_uid
                           ORDER BY m.recorded_on DESC, m.instrument_uid DESC) = 1;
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
    WHEN m.instrument_uid IN (SELECT mortgage_uid FROM party_release) THEN 'released_parties'
    ELSE 'open' END AS status,
    CASE WHEN sold.lot_uid IS NOT NULL THEN 'sold_since' END AS signal
FROM m_docs m LEFT JOIN sold ON sold.instrument_uid = m.instrument_uid
                            AND sold.lot_uid = m.lot_uid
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
CREATE OR REPLACE TEMP TABLE debtor_summary AS
SELECT d.*, coalesce(m.open_mortgages, 0) AS open_mortgages,
       coalesce(m.open_mortgage_amount, 0) AS open_mortgage_amount,
       coalesce(m.open_mortgages_no_amount, 0) AS open_mortgages_no_amount,
       coalesce(c.mortgage_search = 'searched', false) AS mortgages_checked,
       CASE WHEN c.mortgage_search = 'searched'
            THEN d.parcel_value - coalesce(m.open_mortgage_amount, 0) END AS equity_est,
       coalesce(c.mortgage_search, 'not_searched') AS mortgage_search,
       CASE WHEN c.mortgage_search = 'partly_searched'
            THEN d.parcel_value - coalesce(m.open_mortgage_amount, 0) END AS equity_partial_est
FROM debtor_summary d LEFT JOIN debtor_mortgages m USING (debtor_party_id)
LEFT JOIN debtor_checked c USING (debtor_party_id);
""".replace("RECORDER_COUNTY", county_sql("m_inst", "m_lot", "instrument_uid"))


def compute(
    con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str], link_sources: list[str]
) -> None:
    attach(con, lake, sources, link_sources)
    con.execute(SQL)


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
