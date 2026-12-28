"""Bankruptcy facts from the search index: earlier filings under the same debtor name, days
between filings, the trustee, a debt's holder that is itself a bankruptcy debtor, and an
organization debtor's officer who is one. Exact rules on the indexed records, no AI, no
opinion words (docs/definitions.md "Bankruptcy facts"). Schedules and claims registers are
PACER documents and are not read.

Rule bankruptcy_facts.<fact>[.<match rule>], version 1, per state: the bankruptcy cases
(cases.case_type 'bk') of the state's bankruptcy courts (config/courts.yaml, kept in the index
as bankruptcy_courts), from every source that lists them (the CM/ECF RSS feeds and
CourtListener's docket file share one case_uid per case). A case's filing date is the earliest
of its docket filing date (cases.filed_on), its petition entry (bankruptcies.petition_on) and
its petition event (bankruptcy_events); a case with none of the three takes no part in the
filing order.

Names are compared as the bankruptcy screen compares them (equity.matching.bankruptcy):
  person_name  neither record is an organization, same name_key, and the name carries no
               name_flag (two or more words, not a placeholder or withheld name)
  org_name     both records are organizations, same org_key (punctuation and legal form
               ignored), not a placeholder
Joint petitions are split into one debtor per name by the adapters; an alias in one caption
("JOHN DOE AKA JACK DOE") is not split here, so it matches neither name. A same-name link is a
lead, never proof that the records are one person or company.

Facts (subject -> related, value):
  prior_bankruptcy_filings          case -> its debtor record: the number of bankruptcy cases
                                    of the state filed before this one (strictly earlier
                                    date) under the same debtor name; only when one or more
  days_since_prior_bankruptcy_filing  case -> the latest earlier case of the same debtor
                                    name: days from that filing to this one
  bankruptcy_trustee                case -> the trustee record (case_parties role 'trustee',
                                    from the RSS item's "Trustee:"): the name as printed
  holder_in_bankruptcy              a debt document (DEBT_TYPES) or judgment case of the state
                                    -> a bankruptcy case of the state whose debtor has the name
                                    of a party the record holds out as owed (a document party
                                    other than debtor, borrower or grantor; a case plaintiff,
                                    creditor or petitioner): yes
  company_officer_in_bankruptcy     an organization debtor record of the state (debtor,
                                    borrower or grantor on a debt document; defendant in a
                                    judgment case) -> a bankruptcy case of the state whose
                                    debtor has the name of a person holding a role in a
                                    registered business of the state with the debtor's
                                    org_key: the role as the registry prints it (the reverse of
                                    the screen's bankruptcy_affiliates, which reads a person
                                    debtor's own company)
  co_owner_in_bankruptcy            a parcel -> a bankruptcy case of the state whose debtor
                                    has the name of one of the parcel's owners of record
                                    (owners: an owner roll's current snapshot, in the state of
                                    the roll) when the parcel has another owner of record by
                                    name (two or more distinct name_keys among its owners; a
                                    joint owner string printed as one party counts once): the
                                    matching owner's name as printed. A lead that a co-owner
                                    may be in bankruptcy, not proof; the action gate does not
                                    read it
as_of: the latest filing date among the state's bankruptcy cases, so a re-run on the same rows
gives the same facts. Beyond derived_fact's columns each row carries state, match_key (the
compared name key, without its org:/person: tag) and case_filed_on (the filing date of the
bankruptcy case the fact is about: the subject case, else the related one). Ids: a case is
its case_uid (global) and a parcel its parcel_uid; any other subject or related id is a ref,
source_id:party_id or source_id:instrument_uid, and a business source_id:business:sos_id
(equity.search.show_business). citations: the refs the fact reads.

Where they live: the search index table bankruptcy_facts, built by store() in compact and
pull in one national pass (each step narrowed to the names a bankruptcy debtor of the same
state has before the next join, so the national tables are read once, not once a state).
derived_fact checks its fact names against a list a migration fixes, so these six stay in
the index until a migration adds them.

The same-name count (same_name_counts: leads and court_judgments, same_name_bankruptcies) reads
the same cases, whatever the source and whether or not the petition itself was seen, and splits
the aliases and joint names in a caption; an organization also compares by org_key, so INC and
INCORPORATED, or no legal form, are the same name. How far a zero can be trusted is a separate
table, bankruptcy_coverage: one row per court of config/courts.yaml for each stored table that
holds counts (COUNTED), taken when that table's build started, so counts are never read with a
date newer than they are:
  history_to       the court's last filing in the national docket file (HISTORY), no later than
                   the median court's, so one mistyped date does not move it; NULL: none loaded
  feed_from, feed_to  the last unbroken run of dates with an entry in the court's own feed (only
                   weekends and federal holidays may be missing)
  checked_through  feed_to when that run reaches back to history_to and holds a petition (some
                   courts' feeds never print one), else history_to: a filing after this date
                   may not be in the index
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from functools import cache
from itertools import pairwise
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity.config import CONFIG_DIR

RULE_VERSION = "1"
FACTS = ("prior_bankruptcy_filings", "days_since_prior_bankruptcy_filing", "bankruptcy_trustee",
         "holder_in_bankruptcy", "company_officer_in_bankruptcy",
         "co_owner_in_bankruptcy")  # fmt: skip
# Debt document types (equity.search_index.DEBT_TYPES, repeated so this module stays free of it).
DEBT_TYPES = ("JUDGMENT_LIEN", "ABSTRACT_OF_JUDGMENT", "EXECUTION", "LIS_PENDENS",
              "MECHANICS_LIEN", "STATUTORY_LIEN", "TAX_LIEN_STATE", "TAX_LIEN_FEDERAL",
              "COURT_ORDER")  # fmt: skip
OBLIGOR_ROLES = ("debtor", "borrower", "grantor")
CASE_HOLDER_ROLES = ("plaintiff", "creditor", "petitioner")

SCHEMA = """
-- The bankruptcy courts of each state (config/courts.yaml, ids ending in 'b'), refilled by
-- sync_courts: which cases are a state's bankruptcy cases (equity.bankruptcy_facts).
CREATE TABLE IF NOT EXISTS bankruptcy_courts (court_id VARCHAR, state VARCHAR);
"""
# The national docket file: the history of every bankruptcy court, a quarterly snapshot.
HISTORY = "us.courtlistener.bankruptcy_dockets"
SPLIT_PARTS = 16
COUNTED = ("leads", "judgments_ranked", "court_judgments")  # tables with same_name_bankruptcies
_COVERAGE = ("(court_id VARCHAR, state VARCHAR, history_to DATE, feed_from DATE, feed_to DATE, "
             "checked_through DATE)")  # fmt: skip


def courts(config_dir: Path | None = None) -> list[tuple[str, str]]:
    """(court_id, state) of every bankruptcy court config/courts.yaml lists."""
    data = yaml.safe_load(((config_dir or CONFIG_DIR) / "courts.yaml").read_text())
    out = {(str(c).lower(), str(st).upper())
           for st, ids in ((data or {}).get("courts") or {}).items()
           for c in ids or [] if str(c).lower().endswith("b")}  # fmt: skip
    return sorted(out)


def sync_courts(con: duckdb.DuckDBPyConnection, config_dir: Path | None = None) -> int:
    """Refill bankruptcy_courts from config/courts.yaml. Returns the number of courts."""
    con.execute(SCHEMA)
    rows = courts(config_dir)
    con.execute("DELETE FROM bankruptcy_courts")
    if rows:
        con.executemany("INSERT INTO bankruptcy_courts VALUES (?, ?)", [list(r) for r in rows])
    return len(rows)


def _list(values: Iterable[str]) -> str:
    return ", ".join(f"'{v}'" for v in values)


# The match key of a printed name, as the screen compares names (module docstring): NULL when
# the name takes part in no rule.
_KEY = """CASE WHEN {k} = 'org' THEN
                  CASE WHEN coalesce({f}, '') <> 'placeholder' AND org_key({n}) <> ''
                       THEN 'org:' || org_key({n}) END
              WHEN {f} IS NULL AND coalesce({nk}, '') <> '' THEN 'person:' || {nk} END"""


def _key(alias: str) -> str:
    return _KEY.format(k=f"{alias}.party_kind", f=f"{alias}.name_flag",
                       n=f"{alias}.raw_name", nk=f"{alias}.name_key")  # fmt: skip


def _party_select(key_n: str) -> str:
    """The bankruptcy cases' debtor and trustee records."""
    return f"""
        SELECT DISTINCT b.case_uid, b.state, b.case_ref, b.filed_on, cp.role,
               cp.source_id || ':' || cp.party_id AS ref, n.raw_name, {key_n} AS mkey
        FROM _bkf_case b JOIN case_parties cp ON cp.case_uid = b.case_uid
        JOIN names n ON n.source_id = cp.source_id AND n.party_id = cp.party_id
        WHERE cp.role IN ('debtor', 'trustee')"""  # noqa: S608 - only module constants are interpolated


def _steps() -> list[str]:
    """The build, one national pass, as temp tables (each narrowed to the names a bankruptcy
    debtor of the same state has before the next join), then the facts."""
    key_n = _key("n")
    # a name that can carry a bankruptcy debtor's key (filtered before any DISTINCT: lenders
    # and other organizations on every debt document would otherwise all be kept first)
    wanted = """(CASE WHEN n.party_kind = 'org'
                      THEN org_key(n.raw_name) IN (SELECT org_key FROM _bkf_keys)
                      ELSE n.name_key IN (SELECT person_key FROM _bkf_keys) END)"""
    debt, obligor, holder = _list(DEBT_TYPES), _list(OBLIGOR_ROLES), _list(CASE_HOLDER_ROLES)
    return [
        # each bankruptcy case of a listed bankruptcy court, its state and filing date
        """
        CREATE OR REPLACE TEMP TABLE _bkf_case AS
        WITH bkc AS (
            SELECT c.case_uid, min(k.state) AS state, min(c.filed_on) AS docket_on,
                   min(c.source_id || ':' || c.case_uid) AS case_ref
            FROM cases c JOIN bankruptcy_courts k ON k.court_id = c.court_id
            WHERE c.case_type = 'bk' GROUP BY c.case_uid
        ), pet AS (
            SELECT case_uid, petition_on AS on_ FROM bankruptcies
            WHERE petition_on IS NOT NULL AND case_uid IN (SELECT case_uid FROM bkc)
            UNION ALL
            SELECT case_uid, event_date FROM bankruptcy_events
            WHERE event = 'petition' AND case_uid IN (SELECT case_uid FROM bkc)
        )
        SELECT b.case_uid, b.state, b.case_ref, least(b.docket_on, min(p.on_)) AS filed_on
        FROM bkc b LEFT JOIN pet p USING (case_uid)
        GROUP BY b.case_uid, b.state, b.case_ref, b.docket_on""",
        # their debtor and trustee records
        f"CREATE OR REPLACE TEMP TABLE _bkf_party AS {_party_select(key_n)}",
        # one row per debtor name and case (a joint petition gives two names)
        """
        CREATE OR REPLACE TEMP TABLE _bkf_deb AS
        SELECT state, mkey, case_uid, any_value(case_ref) AS case_ref,
               any_value(filed_on) AS filed_on, min(ref) AS ref
        FROM _bkf_party WHERE role = 'debtor' AND mkey IS NOT NULL
        GROUP BY state, mkey, case_uid""",
        """
        CREATE OR REPLACE TEMP TABLE _bkf_states AS SELECT DISTINCT state FROM _bkf_case""",
        """
        CREATE OR REPLACE TEMP TABLE _bkf_keys AS
        SELECT DISTINCT state, mkey,
               CASE WHEN starts_with(mkey, 'person:') THEN mkey[8:] END AS person_key,
               CASE WHEN starts_with(mkey, 'org:') THEN mkey[5:] END AS org_key
        FROM _bkf_deb""",
        # parties a debt document or judgment case holds out as owed, with a debtor's name
        f"""
        CREATE OR REPLACE TEMP TABLE _bkf_held AS
        WITH doc AS (
            SELECT DISTINCT s.state, 'instrument' AS kind,
                   i.source_id || ':' || i.instrument_uid AS sid,
                   ip.source_id || ':' || ip.party_id AS holder_ref, {key_n} AS mkey
            FROM instruments i JOIN sources s ON s.source_id = i.source_id
            JOIN instrument_parties ip
              ON ip.source_id = i.source_id AND ip.instrument_uid = i.instrument_uid
            JOIN names n ON n.source_id = ip.source_id AND n.party_id = ip.party_id
            WHERE i.doc_type IN ({debt}) AND ip.role NOT IN ({obligor})
              AND i.source_id NOT IN (SELECT source_id FROM restricted_sources)
              AND s.state IN (SELECT state FROM _bkf_states) AND {wanted}
        ), kase AS (
            SELECT DISTINCT s.state, 'case' AS kind, c.case_uid AS sid,
                   cp.source_id || ':' || cp.party_id AS holder_ref, {key_n} AS mkey
            FROM judgments j JOIN sources s ON s.source_id = j.source_id
            JOIN cases c ON c.source_id = j.source_id AND c.case_uid = j.case_uid
            JOIN case_parties cp ON cp.source_id = c.source_id AND cp.case_uid = c.case_uid
            JOIN names n ON n.source_id = cp.source_id AND n.party_id = cp.party_id
            WHERE cp.role IN ({holder}) AND c.case_type <> 'bk'
              AND s.state IN (SELECT state FROM _bkf_states) AND {wanted}
        )
        SELECT * FROM (FROM doc UNION ALL FROM kase)
        WHERE (state, mkey) IN (SELECT (state, mkey) FROM _bkf_keys)""",  # noqa: S608 - only module constants are interpolated
        # people in a role in a registered business named as an organization debtor
        f"""
        CREATE OR REPLACE TEMP TABLE _bkf_officer AS
        WITH role AS (  -- role holders with a bankruptcy debtor's name in the business's state
            SELECT s.state, r.source_id, r.sos_id, r.source_id || ':' || r.party_id AS officer_ref,
                   trim(r.role || CASE WHEN coalesce(r.title, '') <> ''
                                       THEN ': ' || r.title ELSE '' END) AS role_text,
                   {key_n} AS mkey
            FROM business_roles r JOIN sources s ON s.source_id = r.source_id
            JOIN names n ON n.source_id = r.source_id AND n.party_id = r.party_id
            WHERE coalesce(r.role, '') <> '' AND coalesce(n.party_kind, '') <> 'org'
              AND s.state IN (SELECT state FROM _bkf_states)
              AND n.name_key IN (SELECT person_key FROM _bkf_keys)
        ), held AS (
            SELECT * FROM role WHERE (state, mkey) IN (SELECT (state, mkey) FROM _bkf_keys)
        ), firm AS (
            SELECT DISTINCT h.state, b.source_id, b.sos_id, org_key(b.name) AS okey
            FROM businesses b JOIN held h ON h.source_id = b.source_id AND h.sos_id = b.sos_id
        ), debtor AS (  -- organization debtor records, by org_key
            SELECT DISTINCT s.state, ip.source_id || ':' || ip.party_id AS ref,
                   org_key(n.raw_name) AS okey
            FROM instruments i JOIN sources s ON s.source_id = i.source_id
            JOIN instrument_parties ip
              ON ip.source_id = i.source_id AND ip.instrument_uid = i.instrument_uid
            JOIN names n ON n.source_id = ip.source_id AND n.party_id = ip.party_id
            WHERE i.doc_type IN ({debt}) AND ip.role IN ({obligor}) AND n.party_kind = 'org'
              AND coalesce(n.name_flag, '') <> 'placeholder'
              AND i.source_id NOT IN (SELECT source_id FROM restricted_sources)
              AND s.state IN (SELECT state FROM _bkf_states)
              AND org_key(n.raw_name) IN (SELECT okey FROM firm)
            UNION
            SELECT DISTINCT s.state, cp.source_id || ':' || cp.party_id, org_key(n.raw_name)
            FROM judgments j JOIN sources s ON s.source_id = j.source_id
            JOIN case_parties cp ON cp.source_id = j.source_id AND cp.case_uid = j.case_uid
            JOIN names n ON n.source_id = cp.source_id AND n.party_id = cp.party_id
            WHERE cp.role = 'defendant' AND n.party_kind = 'org'
              AND coalesce(n.name_flag, '') <> 'placeholder'
              AND s.state IN (SELECT state FROM _bkf_states)
              AND org_key(n.raw_name) IN (SELECT okey FROM firm)
        )
        SELECT DISTINCT d.state, d.ref AS debtor_ref,
               f.source_id || ':business:' || f.sos_id AS biz_ref, h.officer_ref, h.role_text,
               h.mkey
        FROM debtor d JOIN firm f ON f.state = d.state AND f.okey = d.okey AND d.okey <> ''
        JOIN held h ON h.state = f.state AND h.source_id = f.source_id AND h.sos_id = f.sos_id""",  # noqa: S608 - only module constants are interpolated
        # owners of record with a bankruptcy debtor's name in the roll's state, on parcels
        f"""
        CREATE OR REPLACE TEMP TABLE _bkf_coown AS
        WITH o AS (
            SELECT s.state, o.parcel_uid, o.source_id || ':' || o.party_id AS ref, n.raw_name,
                   {key_n} AS mkey, coalesce(nullif(n.name_key, ''), o.source_id || ':'
                                             || o.party_id) AS who
            FROM owners o JOIN sources s ON s.source_id = o.source_id
            JOIN names n ON n.source_id = o.source_id AND n.party_id = o.party_id
            WHERE o.parcel_uid IS NOT NULL AND s.state IN (SELECT state FROM _bkf_states)
              AND {wanted}
        )
        SELECT * FROM o WHERE (state, mkey) IN (SELECT (state, mkey) FROM _bkf_keys)""",  # noqa: S608 - only module constants are interpolated
        # every owner of record of those parcels, by name (who), for the co-owner test
        """
        CREATE OR REPLACE TEMP TABLE _bkf_coown_all AS
        SELECT DISTINCT o.parcel_uid, o.source_id || ':' || o.party_id AS ref,
               coalesce(nullif(n.name_key, ''), o.source_id || ':' || o.party_id) AS who
        FROM owners o LEFT JOIN names n ON n.source_id = o.source_id AND n.party_id = o.party_id
        WHERE o.parcel_uid IN (SELECT parcel_uid FROM _bkf_coown)""",
        # the facts
        f"""
        CREATE OR REPLACE TEMP TABLE _bkf_facts AS
        WITH ord AS (
            SELECT *,
                   count(*) OVER w AS prior_n, max(filed_on) OVER w AS prior_on
            FROM _bkf_deb WHERE filed_on IS NOT NULL
            WINDOW w AS (PARTITION BY state, mkey ORDER BY filed_on RANGE BETWEEN UNBOUNDED
                         PRECEDING AND INTERVAL 1 DAY PRECEDING)
        ), prior_case AS (  -- the latest earlier case (the first case_uid among same-day ones)
            SELECT o.state, o.mkey, o.case_uid, min(p.case_uid) AS prior_uid,
                   min(p.case_ref) AS prior_ref
            FROM ord o JOIN _bkf_deb p
              ON p.state = o.state AND p.mkey = o.mkey AND p.filed_on = o.prior_on
            GROUP BY o.state, o.mkey, o.case_uid
        ), f_prior AS (
            SELECT o.state, 'case' AS subject_kind, o.case_uid AS subject_id,
                   'party' AS related_kind, o.ref AS related_id,
                   'prior_bankruptcy_filings' AS fact, o.mkey, o.prior_n::DOUBLE AS value_num,
                   NULL::BOOLEAN AS value_bool, NULL::DATE AS value_date,
                   NULL::VARCHAR AS value_text, o.filed_on AS case_filed_on,
                   [o.case_ref, o.ref, pc.prior_ref] AS citations
            FROM ord o JOIN prior_case pc USING (state, mkey, case_uid)
            WHERE o.prior_n > 0
        ), f_days AS (
            SELECT o.state, 'case', o.case_uid, 'case', pc.prior_uid,
                   'days_since_prior_bankruptcy_filing', o.mkey,
                   date_diff('day', o.prior_on, o.filed_on)::DOUBLE, NULL::BOOLEAN, NULL::DATE,
                   NULL::VARCHAR, o.filed_on, [o.case_ref, pc.prior_ref]
            FROM ord o JOIN prior_case pc USING (state, mkey, case_uid)
            WHERE o.prior_n > 0
        ), f_trustee AS (
            SELECT DISTINCT state, 'case', case_uid, 'party', ref, 'bankruptcy_trustee',
                   NULL::VARCHAR, NULL::DOUBLE, NULL::BOOLEAN, NULL::DATE, raw_name, filed_on,
                   [case_ref, ref]
            FROM _bkf_party WHERE role = 'trustee' AND coalesce(raw_name, '') <> ''
        ), f_holder AS (
            SELECT DISTINCT h.state, h.kind, h.sid, 'case', d.case_uid, 'holder_in_bankruptcy',
                   h.mkey, NULL::DOUBLE, true, NULL::DATE, NULL::VARCHAR, d.filed_on,
                   [h.sid, h.holder_ref, d.ref, d.case_ref]
            FROM _bkf_held h JOIN _bkf_deb d ON d.state = h.state AND d.mkey = h.mkey
        ), f_officer AS (
            SELECT DISTINCT o.state, 'party', o.debtor_ref, 'case', d.case_uid,
                   'company_officer_in_bankruptcy', o.mkey, NULL::DOUBLE, NULL::BOOLEAN,
                   NULL::DATE, o.role_text, d.filed_on,
                   [o.debtor_ref, o.biz_ref, o.officer_ref, d.ref, d.case_ref]
            FROM _bkf_officer o JOIN _bkf_deb d ON d.state = o.state AND d.mkey = o.mkey
        ), coown AS (  -- the matching owner records and the parcel's other owners by name
            SELECT h.state, h.parcel_uid, h.mkey, min(h.raw_name) AS raw_name,
                   list(DISTINCT h.ref ORDER BY h.ref) AS owner_refs,
                   list(DISTINCT a.ref ORDER BY a.ref) AS other_refs
            FROM _bkf_coown h JOIN _bkf_coown_all a
              ON a.parcel_uid = h.parcel_uid AND a.who <> h.who
            GROUP BY h.state, h.parcel_uid, h.mkey
        ), f_coowner AS (
            SELECT DISTINCT o.state, 'parcel', o.parcel_uid, 'case', d.case_uid,
                   'co_owner_in_bankruptcy', o.mkey, NULL::DOUBLE, NULL::BOOLEAN, NULL::DATE,
                   o.raw_name, d.filed_on,
                   list_concat(o.owner_refs, o.other_refs, [d.ref, d.case_ref])
            FROM coown o JOIN _bkf_deb d ON d.state = o.state AND d.mkey = o.mkey
        ), last AS (
            SELECT state, max(filed_on) AS as_of FROM _bkf_case GROUP BY state
        ), facts AS (
            FROM f_prior UNION ALL FROM f_days UNION ALL FROM f_trustee
            UNION ALL FROM f_holder UNION ALL FROM f_officer UNION ALL FROM f_coowner
        )
        SELECT f.state, f.subject_kind, f.subject_id, f.related_kind, f.related_id, f.fact,
               'bankruptcy_facts.' || f.fact
                 || CASE WHEN starts_with(f.mkey, 'org:') THEN '.org_name'
                         WHEN starts_with(f.mkey, 'person:') THEN '.person_name' ELSE '' END
                 AS rule_id,
               '{RULE_VERSION}' AS rule_version,
               regexp_replace(f.mkey, '^(org|person):', '') AS match_key,
               f.value_num, f.value_bool, f.value_date, f.value_text, f.case_filed_on,
               l.as_of, list_filter(f.citations, lambda x: x IS NOT NULL) AS citations
        FROM facts f LEFT JOIN last l USING (state)
        ORDER BY f.subject_id, f.fact, f.related_id""",  # noqa: S608 - only module constants are interpolated
    ]


TEMP = ("_bkf_case_all", "_bkf_out", "_bkf_states", "_bkf_case", "_bkf_party", "_bkf_deb",
        "_bkf_keys", "_bkf_held", "_bkf_officer", "_bkf_coown", "_bkf_coown_all",
        "_bkf_facts")  # fmt: skip


def store(con: duckdb.DuckDBPyConnection, log: Any = lambda _m: None) -> int:
    """(Re)build the bankruptcy_facts table (compact and pull): computed into temp tables,
    then swapped in sorted by subject_id, so a failed run leaves the old table in place.
    Returns its row count."""
    sync_courts(con)
    steps = _steps()
    # One state at a time: every fact compares records of one state, so the states' facts
    # together are those of one national pass (tests/test_bankruptcy_facts.py). A national pass
    # over every bankruptcy case's parties (25M cases) spilled more than the disk held.
    con.execute(steps[0])
    con.execute("CREATE OR REPLACE TEMP TABLE _bkf_case_all AS FROM _bkf_case")
    states = [
        str(r[0])
        for r in con.execute(
            "SELECT DISTINCT state FROM _bkf_case_all WHERE state IS NOT NULL ORDER BY 1"
        ).fetchall()
    ]
    con.execute("DROP TABLE IF EXISTS _bkf_out")
    for state in states:
        con.execute("CREATE OR REPLACE TEMP TABLE _bkf_case AS FROM _bkf_case_all WHERE state = ?",
                    [state])  # fmt: skip
        for sql in steps[1:]:
            con.execute(sql)
        if state == states[0]:
            con.execute("CREATE TEMP TABLE _bkf_out AS FROM _bkf_facts")
        else:
            con.execute("INSERT INTO _bkf_out FROM _bkf_facts")
        log(f"bankruptcy_facts {state}")
    if not states:  # no bankruptcy case: the steps on no cases give the empty table
        for sql in steps[1:]:
            con.execute(sql)
        con.execute("CREATE TEMP TABLE _bkf_out AS FROM _bkf_facts")
    con.execute(
        "CREATE OR REPLACE TABLE bankruptcy_facts AS "
        "FROM _bkf_out ORDER BY subject_id, fact, related_id"
    )
    for t in TEMP:
        con.execute(f"DROP TABLE IF EXISTS {t}")
    con.execute("CHECKPOINT")
    row = con.execute("SELECT count(*) FROM bankruptcy_facts").fetchone()
    n = int(row[0]) if row else 0
    log(f"bankruptcy_facts {n:,}")
    return n


# Every bankruptcy case with its state: its court's, else its source's (a court feed whose court
# courts.yaml does not list).
_SAME_CASE = """
CREATE OR REPLACE TEMP TABLE _bks_case AS
WITH ended AS (
    SELECT case_uid FROM bankruptcies WHERE discharge_on IS NOT NULL
    UNION SELECT case_uid FROM bankruptcy_events WHERE event = 'discharged'
), pet AS (
    SELECT case_uid, min(petition_on) AS petition_on FROM bankruptcies GROUP BY case_uid
)
SELECT c.case_uid, coalesce(k.state, nullif(s.state, 'US')) AS state,
       coalesce(min(pet.petition_on), min(c.filed_on)) AS filed_on,
       c.case_uid IN (SELECT case_uid FROM ended) AS discharged
FROM cases c JOIN sources s ON s.source_id = c.source_id
LEFT JOIN bankruptcy_courts k ON k.court_id = c.court_id
LEFT JOIN pet ON pet.case_uid = c.case_uid
WHERE (c.case_type = 'bk' OR pet.case_uid IS NOT NULL)
  AND coalesce(k.state, nullif(s.state, 'US')) IS NOT NULL
GROUP BY ALL"""


def same_name_counts(con: duckdb.DuckDBPyConnection, wanted: str) -> None:
    """TEMP TABLE _bk_same (state, name_key, cases, last_petition_on, any_discharge): the
    bankruptcy cases whose debtor has each name key that the query `wanted` returns. A caption
    that holds several names or an alias counts for each of them."""
    from equity.matching.resolve import NAME_MARK, name_variant_table

    sync_courts(con)
    con.execute(_SAME_CASE)
    con.execute(f"CREATE OR REPLACE TEMP TABLE _bks_want AS SELECT DISTINCT name_key "  # noqa: S608
                f"FROM ({wanted}) WHERE coalesce(name_key, '') <> ''")  # fmt: skip
    con.execute("""
        CREATE OR REPLACE TEMP TABLE _bks_org AS  -- the wanted organizations, form dropped
        SELECT DISTINCT name_key, org_key(raw_name) AS okey FROM names
        WHERE party_kind = 'org' AND name_key IN (SELECT name_key FROM _bks_want)
          AND org_key(raw_name) <> ''""")
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE _bks_debtor AS
        WITH d AS MATERIALIZED (
            SELECT DISTINCT b.state, b.case_uid, b.filed_on, b.discharged, n.raw_name,
                   n.name_key, n.party_kind,
                   regexp_matches(upper(replace(coalesce(n.raw_name, ''), '.', '')), ?) AS marked
            FROM _bks_case b
            JOIN case_parties cp ON cp.case_uid = b.case_uid AND cp.role = 'debtor'
            JOIN names n ON n.source_id = cp.source_id AND n.party_id = cp.party_id
        ), k AS MATERIALIZED (
            SELECT * EXCLUDE (party_kind), CASE WHEN party_kind IS DISTINCT FROM 'person'
                                                THEN org_key(raw_name) END AS okey,
                   party_kind = 'org' AS is_org
            FROM d
        )
        SELECT state, case_uid, filed_on, discharged, raw_name, name_key, marked,
               CASE WHEN is_org OR contains(okey, ' ') THEN okey END AS okey
        FROM k
        WHERE marked OR name_key IN (SELECT name_key FROM _bks_want)
           OR okey IN (SELECT okey FROM _bks_org)""",
        [NAME_MARK],
    )
    con.execute("CREATE OR REPLACE TEMP TABLE _bks_split (raw_name VARCHAR, name_key VARCHAR, "
                "okey VARCHAR)")  # fmt: skip
    for i in range(SPLIT_PARTS):  # split in Python: a part of the captions in memory at a time
        name_variant_table(con, "_bks_variant", "SELECT raw_name FROM _bks_debtor WHERE marked "  # noqa: S608
                           f"AND hash(raw_name) % {SPLIT_PARTS} = {i}")  # fmt: skip
        con.execute("INSERT INTO _bks_split SELECT DISTINCT raw_name, name_key(variant), "
                    "org_key(variant) FROM _bks_variant "
                    "WHERE name_key(variant) IN (SELECT name_key FROM _bks_want) "
                    "OR org_key(variant) IN (SELECT okey FROM _bks_org)")  # fmt: skip
    con.execute("""
        CREATE OR REPLACE TEMP TABLE _bk_same AS
        WITH printed AS (
            SELECT state, name_key, okey, case_uid, filed_on, discharged FROM _bks_debtor
            UNION
            SELECT d.state, v.name_key, v.okey, d.case_uid, d.filed_on, d.discharged
            FROM _bks_debtor d JOIN _bks_split v ON v.raw_name = d.raw_name
        ), hit AS (
            SELECT state, name_key, case_uid, filed_on, discharged FROM printed
            UNION
            SELECT p.state, o.name_key, p.case_uid, p.filed_on, p.discharged
            FROM printed p JOIN _bks_org o ON o.okey = p.okey
        )
        SELECT state, name_key, count(DISTINCT case_uid) AS cases,
               max(filed_on) AS last_petition_on, bool_or(discharged) AS any_discharge
        FROM hit WHERE name_key IN (SELECT name_key FROM _bks_want)
        GROUP BY state, name_key""")
    for t in ("_bks_case", "_bks_want", "_bks_org", "_bks_debtor", "_bks_variant", "_bks_split"):
        con.execute(f"DROP TABLE IF EXISTS {t}")


@cache
def federal_holidays(year: int) -> frozenset[date]:
    """The weekdays the federal courts close (5 U.S.C. 6103): a holiday on a Saturday is kept
    the Friday before, on a Sunday the Monday after. New Year's Day of the next year may fall
    on this year's last Friday."""

    def nth(month: int, weekday: int, n: int) -> date:
        first = date(year, month, 1)
        return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))

    memorial = date(year, 5, 31)
    memorial -= timedelta(days=memorial.weekday())
    fixed = [date(year, 1, 1), date(year, 6, 19), date(year, 7, 4), date(year, 11, 11),
             date(year, 12, 25), date(year + 1, 1, 1)]  # fmt: skip
    shift = {5: -1, 6: 1}
    kept = {d + timedelta(days=shift.get(d.weekday(), 0)) for d in fixed}
    return frozenset(kept | {nth(1, 0, 3), nth(2, 0, 3), memorial, nth(9, 0, 1), nth(10, 0, 2),
                             nth(11, 3, 4)})  # fmt: skip


def _joined(a: date, b: date) -> bool:
    """Whether only weekend days and federal holidays lie strictly between two dates."""
    if (b - a).days > 7:
        return False
    between = (a + timedelta(days=i) for i in range(1, (b - a).days))
    return all(d.weekday() >= 5 or d in federal_holidays(d.year) for d in between)


def last_run(days: Iterable[date]) -> tuple[date, date] | None:
    """The last unbroken run of dates (first, last), or None without dates."""
    found = sorted(set(days))
    if not found:
        return None
    start = found[0]
    for a, b in pairwise(found):
        if not _joined(a, b):
            start = b
    return start, found[-1]


def _have(con: duckdb.DuckDBPyConnection, *tables: str) -> list[str]:
    got = {str(r[0]) for r in con.execute("SELECT table_name FROM duckdb_tables()").fetchall()}
    return [t for t in tables if t in got]


def begin_coverage(
    con: duckdb.DuckDBPyConnection, build: str, resume: bool = False, source: str | None = None
) -> None:
    """Note how far the courts are checked as a build of `build` (one of COUNTED) starts. With
    resume, a note an unfinished build left is kept: its finished chunks were counted then.
    `source`: the counts are copied from that table, so its coverage is too."""
    pending = f"_bkcov_{build}"
    if resume and _have(con, pending):
        return
    if source is None:
        _measure_coverage(con, pending)
        return
    con.execute(f"CREATE OR REPLACE TABLE {pending} {_COVERAGE}")
    if _have(con, "bankruptcy_coverage"):
        con.execute(f"INSERT INTO {pending} SELECT * EXCLUDE (counted) FROM bankruptcy_coverage "  # noqa: S608
                    "WHERE counted = ?", [source])  # fmt: skip


def finish_coverage(con: duckdb.DuckDBPyConnection, build: str) -> None:
    """Make the note of begin_coverage current, once the new table is in place."""
    con.execute(f"CREATE TABLE IF NOT EXISTS bankruptcy_coverage (counted VARCHAR, {_COVERAGE[1:]}")
    con.execute("DELETE FROM bankruptcy_coverage WHERE counted = ?", [build])
    con.execute(f"INSERT INTO bankruptcy_coverage SELECT ?, * FROM _bkcov_{build}", [build])  # noqa: S608
    con.execute(f"DROP TABLE _bkcov_{build}")


def _measure_coverage(con: duckdb.DuckDBPyConnection, table: str) -> None:
    """Build `table`: the coverage of each court as the index stands (module docstring)."""
    sync_courts(con)
    courts_ = con.execute("SELECT DISTINCT court_id, state FROM bankruptcy_courts "
                          "ORDER BY 1, 2").fetchall()  # fmt: skip
    history = dict(con.execute(
        "SELECT court_id, max(filed_on) FROM cases WHERE source_id = ? "
        "AND filed_on <= current_date GROUP BY court_id "
        "HAVING max(filed_on) IS NOT NULL", [HISTORY]).fetchall())  # fmt: skip
    ends = sorted(history.values())
    median = ends[len(ends) // 2] if ends else None
    seen: dict[str, list[date]] = {}
    for src, on in con.execute(
        "SELECT DISTINCT source_id, entry_date FROM docket_entries WHERE entry_date IS NOT NULL "
        "AND entry_date <= current_date AND source_id IN "
        "(SELECT 'us.' || court_id || '.rss' FROM bankruptcy_courts)").fetchall():  # fmt: skip
        seen.setdefault(str(src), []).append(on)
    petitions: dict[str, date] = dict(con.execute(
        "SELECT source_id, max(petition_on) FROM bankruptcies WHERE petition_on <= current_date "
        "GROUP BY source_id").fetchall())  # fmt: skip
    rows: list[list[Any]] = []
    for court, state in courts_:
        end = history.get(court)
        end = min(end, median) if end and median else None
        run = last_run(seen.get(f"us.{court}.rss", []))
        filed = petitions.get(f"us.{court}.rss")  # some feeds never print a petition
        joined = bool(end and run and filed and filed >= run[0]
                      and (run[0] <= end or _joined(end, run[0])))  # fmt: skip
        through = max(end, run[1]) if joined and end and run else end
        rows.append([court, state, end, *(run or (None, None)), through])
    con.execute(f"CREATE OR REPLACE TABLE {table} {_COVERAGE}")
    if rows:
        con.executemany(f"INSERT INTO {table} VALUES (?, ?, ?, ?, ?, ?)", rows)  # noqa: S608


def checked_through(con: duckdb.DuckDBPyConnection) -> dict[str, tuple[date | None, list[str]]]:
    """state -> (the date up to which every bankruptcy court of the state was checked, or None
    when one has no history loaded; the courts that hold it back). The oldest date over the
    stored tables that hold counts; empty when one of them has no coverage (built before the
    coverage was)."""
    if not _have(con, "bankruptcy_coverage"):
        return {}
    noted = {
        r[0] for r in con.execute("SELECT DISTINCT counted FROM bankruptcy_coverage").fetchall()
    }
    if not noted or set(_have(con, *COUNTED)) - noted:
        return {}
    by_state: dict[str, list[tuple[str, date | None]]] = {}
    got_all = con.execute("SELECT state, court_id, CASE WHEN bool_or(checked_through IS NULL) "
                          "THEN NULL ELSE min(checked_through) END FROM bankruptcy_coverage "
                          "GROUP BY 1, 2 ORDER BY 1, 2").fetchall()  # fmt: skip
    for state, court, on in got_all:
        by_state.setdefault(str(state), []).append((str(court), on))
    out: dict[str, tuple[date | None, list[str]]] = {}
    for state, got in by_state.items():
        missing = [c for c, on in got if on is None]
        known = [on for _c, on in got if on is not None]
        low = None if missing else min(known)
        out[state] = (low, missing or [c for c, on in got if on == low])
    return out


def _in(values: Iterable[str]) -> str:
    vals = sorted({v for v in values if v is not None})
    if not vals:
        return "(NULL)"
    return "(" + ", ".join("'" + v.replace("'", "''") + "'" for v in vals) + ")"


def facts_for(con: duckdb.DuckDBPyConnection, ids: Iterable[str]) -> list[dict[str, Any]] | None:
    """The stored bankruptcy facts whose subject or related id is one of ids (case_uids and
    refs), ordered; None when the index has no bankruptcy_facts table (built before it)."""
    have = con.execute(
        "SELECT count(*) FROM duckdb_tables() WHERE table_name = 'bankruptcy_facts'"
    ).fetchone()
    if not have or not have[0]:
        return None
    want = _in(ids)
    cur = con.execute(
        f"SELECT * FROM bankruptcy_facts WHERE subject_id IN {want} OR related_id IN {want} "  # noqa: S608
        "ORDER BY state, fact, subject_id, related_id"
    )
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]
