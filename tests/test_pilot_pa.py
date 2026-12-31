"""Deterministic rules behind the PA company-owned-property lead pilot (docs/pilots/pa.md).

Self-contained: tiny synthetic tables in an in-memory DuckDB, no lake and no network.
Each test pins one rule the pilot depends on so a later change that breaks it is caught.
No real names: fixtures use SYNTH placeholders only.
"""

from __future__ import annotations

import duckdb
import pytest


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    c = duckdb.connect()
    c.execute("PRAGMA threads=1")
    return c


def test_recorder_upi_normalizes_to_the_owner_list_parcel() -> None:
    """A recorder UPI '42019-NN-NNN-NNN-000-0000' drops the unit suffix to join the owner
    list's '42019-NN-NNN-NNN'; a non-zero unit ending is left alone (a unit inside a parcel)."""
    c = duckdb.connect()
    rows = c.execute(
        r"""
        WITH ip(parcel_uid) AS (VALUES
            ('42019-35-070-626-000-0000'),   -- normal parcel
            ('42019-35-070-626-000-0007'))   -- a unit inside it, left alone
        SELECT parcel_uid, regexp_replace(parcel_uid, '-000-0000$', '') AS norm FROM ip
        """
    ).fetchall()
    assert rows[0][1] == "42019-35-070-626"
    assert rows[1][1] == "42019-35-070-626-000-0007"


def test_companies_only_people_are_cant_tell(con: duckdb.DuckDBPyConnection) -> None:
    """party_kind='org' is a company; 'unknown' (a natural person) is never a company lead."""
    con.execute(
        """CREATE TABLE party(party_id VARCHAR, party_kind VARCHAR, org_name_norm VARCHAR);
           INSERT INTO party VALUES
             ('p1','org','SYNTH HOLDINGS'),
             ('p2','unknown',NULL)"""
    )
    got = {
        r[0]
        for r in con.execute(
            "SELECT org_name_norm FROM party WHERE party_kind='org' AND org_name_norm IS NOT NULL"
        ).fetchall()
    }
    assert got == {"SYNTH HOLDINGS"}


def test_open_money_excludes_satisfied_and_any_unmapped_disposition(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """Open money judgment = money type, not satisfied, and NO unmapped disposition of any kind
    (so Settled/Withdrawn/Discontinued/Dissolved -- and the rest -- are can't-tell, never open)."""
    con.execute(
        """CREATE TABLE judgment(judgment_uid VARCHAR, judgment_type VARCHAR);
           INSERT INTO judgment VALUES ('j_open','money'),('j_sat','money'),
             ('j_settled','money'),('j_tax','other');
           CREATE TABLE judgment_event(judgment_uid VARCHAR, event VARCHAR);
           INSERT INTO judgment_event VALUES ('j_sat','satisfied');
           CREATE TABLE data_issue(issue_code VARCHAR, detail VARCHAR);
           INSERT INTO data_issue VALUES
             ('judgment_disposition_unmapped',
              '{"disposition":"Settled","judgment_uid":"j_settled"}')"""
    )
    got = {
        r[0]
        for r in con.execute(
            """SELECT judgment_uid FROM judgment j WHERE j.judgment_type='money'
AND j.judgment_uid NOT IN (SELECT judgment_uid FROM judgment_event WHERE event='satisfied')
AND j.judgment_uid NOT IN (
  SELECT json_extract_string(detail,'$.judgment_uid') FROM data_issue
  WHERE issue_code='judgment_disposition_unmapped')"""
        ).fetchall()
    }
    assert got == {"j_open"}  # tax 'other', satisfied, and the Settled one are all out


def test_debtor_side_excludes_creditor_claimholder_and_garnishee(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """An obligor row is a genuine debtor only if it is not the judgment's claim_holder, not a
    creditor/plaintiff on the case, and not a GARNISHEE (banks holding the debtor's accounts)."""
    con.execute(
        """CREATE TABLE judgment_obligor(judgment_uid VARCHAR, party_id VARCHAR);
           INSERT INTO judgment_obligor VALUES
             ('j1','debtor_co'),('j1','garnishee_bank'),('j2','creditor_co');
           CREATE TABLE judgment(judgment_uid VARCHAR, case_uid VARCHAR);
           INSERT INTO judgment VALUES ('j1','c1'),('j2','c2');
           CREATE TABLE party(party_id VARCHAR, raw_name VARCHAR, org_name_norm VARCHAR);
           INSERT INTO party VALUES
             ('debtor_co','SYNTH DEBTOR LLC','SYNTH DEBTOR'),
             ('garnishee_bank','SYNTH BANK GARNISHEE','SYNTH BANK'),
             ('creditor_co','SYNTH CREDITOR LLC','SYNTH CREDITOR');
           CREATE TABLE claim_holder(claim_uid VARCHAR, holder_party_id VARCHAR);
           INSERT INTO claim_holder VALUES ('j2','creditor_co');
           CREATE TABLE case_party(case_uid VARCHAR, party_id VARCHAR, role VARCHAR);
           INSERT INTO case_party VALUES ('c1','debtor_co','debtor'),
             ('c1','garnishee_bank','debtor'),('c2','creditor_co','creditor')"""
    )
    got = {
        r[0]
        for r in con.execute(
            """SELECT p.org_name_norm
           FROM judgment_obligor o JOIN judgment j USING(judgment_uid)
           JOIN party p ON p.party_id=o.party_id
           WHERE upper(p.raw_name) NOT LIKE '%GARNISHEE%'
             AND NOT EXISTS (SELECT 1 FROM claim_holder ch
                   WHERE ch.claim_uid=j.judgment_uid AND ch.holder_party_id=o.party_id)
             AND EXISTS (SELECT 1 FROM case_party d
                   WHERE d.case_uid=j.case_uid AND d.party_id=o.party_id
                     AND d.role IN ('debtor','defendant'))
             AND NOT EXISTS (SELECT 1 FROM case_party cr
                   WHERE cr.case_uid=j.case_uid AND cr.party_id=o.party_id
                     AND cr.role IN ('creditor','plaintiff'))"""
        ).fetchall()
    }
    assert got == {"SYNTH DEBTOR"}  # garnishee bank and the creditor are excluded


def test_ownership_tie_needs_latest_deed_grantee_equals_current_owner(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """A confirmed company-owned parcel: the parcel's latest deed still names the company as
    grantee (no later deed out) and the owner list names the same company."""
    con.execute(
        """CREATE TABLE deed(parcel_uid VARCHAR, grantee VARCHAR, recorded_on DATE, seq INT);
           INSERT INTO deed VALUES
             ('P1','SYNTH CO',DATE '2020-01-01',1),   -- acquired
             ('P2','SYNTH CO',DATE '2019-01-01',1),   -- acquired then sold on
             ('P2','OTHER CO',DATE '2021-06-01',2);   -- later deed OUT
           CREATE TABLE owner_list(parcel_uid VARCHAR, owner VARCHAR);
           INSERT INTO owner_list VALUES ('P1','SYNTH CO'),('P2','OTHER CO')"""
    )
    rows = con.execute(
        """WITH latest AS (
             SELECT parcel_uid, grantee AS last_grantee FROM (
               SELECT parcel_uid, grantee,
                      row_number() OVER (PARTITION BY parcel_uid
                        ORDER BY recorded_on DESC, seq DESC) rn FROM deed) WHERE rn=1)
           SELECT o.parcel_uid FROM owner_list o JOIN latest l USING(parcel_uid)
           WHERE l.last_grantee = o.owner AND o.owner='SYNTH CO'"""
    ).fetchall()
    assert [r[0] for r in rows] == ["P1"]  # P2 had a later deed out, excluded


def test_butler_tax_and_statutory_liens_kept_apart_from_money(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """Butler types tax/mechanics/municipal liens as 'money'; they are separated by case type and
    kept apart from the genuine civil money count (Dauphin does this by judgment_type='other')."""
    con.execute(
        """CREATE TABLE judgment(judgment_uid VARCHAR, case_uid VARCHAR);
           INSERT INTO judgment VALUES ('j1','c1'),('j2','c2'),('j3','c3'),('j4','c4');
           CREATE TABLE court_case(case_uid VARCHAR, case_type VARCHAR);
           INSERT INTO court_case VALUES
             ('c1','Judgment - Confession'),('c2','Commonwealth Tax Lien'),
             ('c3','Mechanics Lien Claim'),('c4','Municipal Lien Claim')"""
    )
    got = {
        r[0]
        for r in con.execute(
            """SELECT j.judgment_uid FROM judgment j JOIN court_case cc USING(case_uid)
           WHERE NOT regexp_matches(upper(cc.case_type),
             '(TAX LIEN|LIEN CLAIM|MUNICIPAL LIEN)')"""
        ).fetchall()
    }
    assert got == {"j1"}  # only the confession is a genuine civil money judgment


def test_butler_recorder_parcel_parsed_from_legal_text() -> None:
    """Butler's deeds print 'Parcel: <number>' in legal text; the roll UID is that value plus
    -0000, first group padded to three digits (PR #458 line 5)."""
    c = duckdb.connect()
    rows = c.execute(
        r"""
        WITH d(legal) AS (VALUES
            ('Municipality: SYNTH TWP Parcel: 10-0X00-00X'),      -- two-digit first group
            ('Municipality: SYNTH BORO Parcel: 400-S0-X00 Acre: 0.287'))
        SELECT
          '42019-' || lpad(split_part(praw,'-',1),3,'0') || '-' ||
          split_part(praw,'-',2) || '-' || split_part(praw,'-',3) || '-0000'
        FROM (SELECT regexp_extract(legal,
                'Parcel:\s*([0-9A-Za-z]+-[0-9A-Za-z]+-[0-9A-Za-z]+)', 1) AS praw FROM d)
        """
    ).fetchall()
    assert [r[0] for r in rows] == ["42019-010-0X00-00X-0000", "42019-400-S0-X00-0000"]


def test_butler_later_deed_out_drops_parcel_space_insensitive(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """A lead parcel is dropped when a recorder deed conveys it to a *different* company after the
    owner-list date; a spacing variant ('S Y N' vs 'SYN') is not a different company."""
    con.execute(
        """CREATE TABLE owner_list(parcel_uid VARCHAR, owner VARCHAR);
           INSERT INTO owner_list VALUES
             ('P1','SYNCO PROPERTIES'),('P2','SYNTWO LLC'),('P3','SYNTHREE LLC');
           CREATE TABLE deed_grantee(parcel_uid VARCHAR, org_name_norm VARCHAR, recorded_on DATE);
           INSERT INTO deed_grantee VALUES
             ('P1','SYN CO PROPERTIES',DATE '2018-10-11'),   -- same co, spacing variant, pre-list
             ('P3','SYNOTHER PARTNERS',DATE '2023-11-03')"""  # later deed out, post-list
    )
    kept = {
        r[0]
        for r in con.execute(
            """SELECT o.parcel_uid FROM owner_list o
           WHERE NOT EXISTS (SELECT 1 FROM deed_grantee d WHERE d.parcel_uid=o.parcel_uid
             AND replace(d.org_name_norm,' ','') <> replace(o.owner,' ','')
             AND d.recorded_on > DATE '2023-04-10')"""
        ).fetchall()
    }
    assert kept == {"P1", "P2"}  # P3 sold after the list; P1's deed is the same company
