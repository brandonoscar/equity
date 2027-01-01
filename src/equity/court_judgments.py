"""Court money judgments from case records (judgments, case_parties, cases, docket text), matched
by name to property owners in the same state and graded by the matcher's rules, stored as
court_judgments with the same columns as judgments_ranked (so --judgments, the MCP tool and the
collectability sheet read both) plus the case's own facts.

judgments_ranked starts from leads, whose debtors are parties on recorded documents; a court
judgment is a case, so its debtors never reach leads. This table covers every source whose debt
kind's legal_form is court_judgment (config/debt_kinds.yaml) and that has judgment rows.

Per judgment (one row per matched parcel, or one row with no parcel):
  debtor        the case's debtor parties, or its defendants when it names no debtor
  creditors     the other side (creditor, plaintiff); creditor_type government when a name is
                flagged government or matches search_index.GOVERNMENT, else private
  amount        the judgment's principal; else the judgment terms' principal; else the largest
                dollar figure in a docket entry that mentions a judgment (amount_basis says
                which: judgment, judgment_terms, docket_text)
  satisfied_on  the source's own judgment_event 'satisfied' (search_index loads them as
                judgment_events) once every judgment of the case has ended, else the first
                docket entry that mentions a satisfaction of the judgment, with its text
                (satisfaction_text names the event row when the event decided);
                vacated_on likewise for a judgment_event 'vacated' or a vacatur in the docket
                (facts; the search decides what to hide). A partial satisfaction (an event
                'partial_satisfaction', with its amount in the text; or a docket entry that
                says partial, or "AS TO <one defendant>"; or a case where only some of its
                judgments were satisfied) is partial_satisfied_on instead: the judgment stands.
                So does one renewed or revived after its ending, one whose satisfaction the
                docket sets aside, and one whose ending is dated in the future or before its
                own entry; partial_satisfaction_text says which
  obligors      every party of the case the source prints as owing its judgments
                (judgment_obligors: ref, name, role, liability), else, for a source that writes
                none, the debtor side with role empty; released_on on an obligor whose name key
                is the name a partial satisfaction gives after "AS TO" (exact name key, else
                empty: nothing guessed). obligor_count counts them
  grade         against each owner with the debtor's exact name key in the same state:
                A same_name_same_address (the debtor's address is the owner's mailing address
                  or the parcel's situs: the same address_id, as search --grade compares)
                B same_name_same_zip; same_business_same_county (an organization's name, on a
                  parcel in the county of the court; county courts only)
                C same_name_same_state
                Names of one word are not matched (surname only), nor names whose suffixes
                conflict (JR and SR); a debtor whose name matches
                more than MAX_PARCELS parcels in the state keeps one row with no parcel and
                owned_parcels counted, since a name that common says nothing.
  state         the source's state; a federal source's from its court id (us.nysd -> NY). A court
                id that names no district (us.district) takes the one state the debtors'
                addresses give, else US: not known
  money         as judgments_ranked: senior open mortgages, deeds of trust and debts recorded on
                the parcel before the judgment's date, and delinquent property tax listings
                (kind delinquent_property_tax, amount unknown), each item labelled by kind;
                equity behind it and recoverable only where the county's mortgages are in the
                index (recorder_counties) and every amount ahead is known
"""

from __future__ import annotations

from typing import Any

import duckdb

from equity import bankruptcy_facts, debt_status

MAX_PARCELS = 25
# A docket entry that satisfies a judgment only in part: it says partial, or it names whom it
# satisfies the judgment as to ("SATISFACTION OF JUDGMENT AS TO <one defendant> ONLY"), unless
# that is all of them. The judgment stands (against the others).
PARTIAL = ("(text ILIKE '%partial%' OR (regexp_matches(upper(text), '\\bAS T[OI]\\s')"
           " AND upper(text) NOT LIKE '%AS TO ALL%'))")  # fmt: skip

# A docket entry that sets a satisfaction aside ("ORDER VACATING SATISFACTION OF JUDGMENT"): the
# judgment stands again, so it is neither a satisfaction nor a vacated judgment.
UNDONE = "regexp_matches(upper(text), '\\bVACAT(E|ED|ING|UR)\\b.*\\bSATISF')"

# Whose judgments: every case as a whole (party_id ''), and, where one case holds several debtors'
# separate judgments (Westchester files up to 95 under one number), each debtor of it with the
# judgments that name them. Only where the source names an obligor of every judgment of the case:
# else whose a judgment is is not known, and the case stands as one.
_UNIT_SQL = """
CREATE OR REPLACE TEMP TABLE _cj_unit AS
WITH ji AS (
    SELECT DISTINCT source_id, case_uid, judgment_uid FROM judgment_ids
    WHERE source_id IN (SELECT source_id FROM _cj_src)
), many AS (
    SELECT source_id, case_uid, count(*) AS judgments FROM ji GROUP BY ALL HAVING count(*) > 1
), ow AS (
    SELECT DISTINCT ji.source_id, ji.case_uid, o.party_id, ji.judgment_uid
    FROM judgment_obligors o JOIN ji USING (source_id, judgment_uid)
    JOIN many USING (source_id, case_uid)
), known AS (
    SELECT source_id, case_uid, any_value(many.judgments) AS judgments
    FROM ow JOIN many USING (source_id, case_uid)
    GROUP BY ALL HAVING count(DISTINCT ow.judgment_uid) = any_value(many.judgments)
)
SELECT source_id, case_uid, '' AS party_id, judgment_uid FROM ji
UNION ALL
SELECT source_id, case_uid, party_id, judgment_uid FROM ow JOIN known USING (source_id, case_uid)
QUALIFY count(*) OVER (PARTITION BY source_id, case_uid, party_id) < known.judgments
"""
_UNIT_EMPTY = """
CREATE OR REPLACE TEMP TABLE _cj_unit (source_id VARCHAR, case_uid VARCHAR, party_id VARCHAR,
    judgment_uid VARCHAR)
"""

# The source's own judgment events, by case: a case's judgments all ended (satisfied or
# vacated) end it, on the latest date; some ended, or a partial satisfaction, leave it standing.
# An event does not end a judgment that was renewed or revived after it, nor when its date is in
# the future or before the judgment was entered (a wrong date, or another judgment's event: can't
# tell); the text then says so. sat_dates: every satisfied event's date, counted or not. Built
# from judgment_events and judgment_ids when the index holds them (search_index), else empty.
_EV_SQL = """
CREATE OR REPLACE TEMP TABLE _cj_per AS
WITH e AS (  -- a judgment row or an event stored twice is one
    SELECT DISTINCT i.source_id, i.case_uid, u.party_id, i.judgment_uid,
           e.event, e.event_date, e.amount,
           CASE WHEN e.event_date > current_date THEN 'a date still to come'
                WHEN e.event_date < i.entered_on THEN 'before the judgment was entered'
                END AS doubt
    FROM judgment_events e JOIN judgment_ids i USING (source_id, judgment_uid)
    JOIN _cj_unit u ON u.source_id = i.source_id AND u.case_uid = i.case_uid
                   AND u.judgment_uid = i.judgment_uid
    WHERE e.source_id IN (SELECT source_id FROM _cj_src) AND e.event_date IS NOT NULL
), back AS (
    SELECT source_id, case_uid, party_id, judgment_uid, max(event_date) AS back_on
    FROM e WHERE event IN ('renewed', 'revived') AND doubt IS NULL GROUP BY ALL
), k AS (  -- why an ending does not count
    SELECT e.*, CASE WHEN e.event IN ('satisfied', 'vacated') THEN coalesce(e.doubt,
               CASE WHEN back.back_on > e.event_date
                    THEN 'then renewed or revived ' || back.back_on END) END AS why_not
    FROM e LEFT JOIN back USING (source_id, case_uid, party_id, judgment_uid)
)  -- each judgment: its first ending that counts, and its partial payments
    SELECT source_id, case_uid, party_id, judgment_uid,
           min(event_date) FILTER (WHERE event = 'satisfied' AND why_not IS NULL) AS sat_on,
           min(event_date) FILTER (WHERE event = 'vacated' AND why_not IS NULL) AS vac_on,
           min(event_date) FILTER (WHERE event = 'partial_satisfaction' AND doubt IS NULL)
             AS partial_on,
           bool_or(event = 'partial_satisfaction') AS partial,
           sum(amount) FILTER (WHERE event = 'partial_satisfaction') AS partly_paid,
           string_agg(event || ' ' || event_date || ' (' || why_not || ': not counted)', ', '
                      ORDER BY event_date, event) FILTER (WHERE why_not IS NOT NULL) AS doubts,
           list(DISTINCT event_date) FILTER (WHERE event = 'satisfied') AS sat_dates
    FROM k GROUP BY ALL;

CREATE OR REPLACE TEMP TABLE _cj_ev AS
WITH n AS (
    SELECT source_id, case_uid, party_id, count(DISTINCT judgment_uid) AS judgments
    FROM _cj_unit GROUP BY ALL
), c AS (
    SELECT per.source_id, per.case_uid, per.party_id, any_value(n.judgments) AS judgments,
           count(per.sat_on) AS sats, max(per.sat_on) AS sat_on,
           count(*) FILTER (WHERE per.sat_on IS NULL AND per.vac_on IS NOT NULL) AS vacs,
           max(per.vac_on) FILTER (WHERE per.sat_on IS NULL) AS vac_on,
           least(min(per.partial_on), min(per.sat_on)) AS first_on,
           bool_or(per.partial) AS partial, sum(per.partly_paid) AS partly_paid,
           string_agg(per.doubts, ', ' ORDER BY per.judgment_uid) AS doubts,
           flatten(list(per.sat_dates)) AS sat_dates
    FROM _cj_per per JOIN n USING (source_id, case_uid, party_id) GROUP BY ALL
), s AS (SELECT *, sats + vacs = judgments AS over FROM c)
SELECT source_id, case_uid, party_id, over, sat_dates,
       CASE WHEN over AND sats > 0 THEN sat_on END AS satisfied_on,
       CASE WHEN over AND sats > 0 THEN 'judgment_event: satisfied' ||
            CASE WHEN vacs > 0 THEN ' (' || vacs || ' of ' || judgments || ' judgments vacated)'
                 ELSE '' END END AS satisfaction_text,
       CASE WHEN over AND sats = 0 THEN vac_on END AS vacated_on,
       CASE WHEN NOT over THEN first_on END AS partial_satisfied_on,
       CASE WHEN NOT over THEN 'judgment_event: ' || nullif(concat_ws(', ',
            CASE WHEN sats > 0 THEN sats || ' of ' || judgments || ' judgments satisfied' END,
            CASE WHEN vacs > 0 THEN vacs || ' of ' || judgments || ' judgments vacated' END,
            CASE WHEN partial THEN 'partial_satisfaction' END,
            partly_paid || ' paid', doubts), '') END AS partial_satisfaction_text
FROM s
"""
_EV_EMPTY = """
CREATE OR REPLACE TEMP TABLE _cj_per (source_id VARCHAR, case_uid VARCHAR, party_id VARCHAR,
    judgment_uid VARCHAR, sat_on DATE, vac_on DATE);
CREATE OR REPLACE TEMP TABLE _cj_ev (source_id VARCHAR, case_uid VARCHAR, party_id VARCHAR,
    over BOOLEAN, sat_dates DATE[], satisfied_on DATE, satisfaction_text VARCHAR, vacated_on DATE,
    partial_satisfied_on DATE, partial_satisfaction_text VARCHAR)
"""

_SQL = """
CREATE OR REPLACE TEMP TABLE _cj AS
WITH j AS (
    SELECT source_id, case_uid, min(entered_on) AS entered_on, max(principal) AS principal,
           string_agg(DISTINCT judgment_type, ', ' ORDER BY judgment_type) AS judgment_type
    FROM judgments WHERE source_id IN (SELECT source_id FROM _cj_src)
    GROUP BY ALL
), jt AS (
    SELECT source_id, case_uid, max(principal) AS principal FROM judgment_terms
    WHERE source_id IN (SELECT source_id FROM _cj_src) GROUP BY ALL
), undone AS (
    SELECT source_id, case_uid, max(entry_date) AS undone_on FROM docket_entries
    WHERE source_id IN (SELECT source_id FROM _cj_src) AND text ILIKE '%satisf%' AND __UNDONE__
    GROUP BY ALL
), dk AS (
    SELECT source_id, case_uid,
           max(TRY_CAST(replace(regexp_extract(text, '\\$\\s*([0-9][0-9,]*(\\.[0-9]{2})?)', 1),
                                ',', '') AS DECIMAL(14, 2)))
             FILTER (WHERE text ILIKE '%judgment%' AND text NOT ILIKE '%motion%') AS amount,
           min(entry_date) FILTER (WHERE text ILIKE '%satisf%' AND NOT __PARTIAL__)
             AS satisfied_on,
           arg_min(text, entry_date) FILTER (WHERE text ILIKE '%satisf%' AND NOT __PARTIAL__)
             AS satisfaction_text,
           list(DISTINCT entry_date) FILTER (WHERE text ILIKE '%satisf%' AND __PARTIAL__)
             AS partial_dates,
           min(entry_date) FILTER (WHERE text ILIKE '%satisf%' AND __PARTIAL__)
             AS partial_satisfied_on,
           arg_min(text, entry_date) FILTER (WHERE text ILIKE '%satisf%' AND __PARTIAL__)
             AS partial_satisfaction_text,
           min(entry_date) FILTER (WHERE text ILIKE '%judgment%' AND text ILIKE '%vacat%'
                                   AND text NOT ILIKE '%motion%' AND text NOT ILIKE '%deny%'
                                   AND text NOT ILIKE '%denied%') AS vacated_on
    FROM docket_entries d WHERE source_id IN (SELECT source_id FROM _cj_src)
      -- a satisfaction set aside, and the one it sets aside, end nothing
      AND NOT (text ILIKE '%satisf%' AND EXISTS (
          SELECT 1 FROM undone u WHERE u.source_id = d.source_id AND u.case_uid = d.case_uid
            AND u.undone_on >= d.entry_date))
    GROUP BY ALL
), ev AS (  -- the source's own events, checked against its docket: a satisfaction the docket gives
    -- that day as one defendant's or as partial leaves the judgment standing, as does one set aside
    SELECT v.*, v.satisfied_on IS NOT NULL
             AND (coalesce(list_contains(dk.partial_dates, v.satisfied_on), false)
                  OR coalesce(u.undone_on >= v.satisfied_on, false)) AS stands
    FROM _cj_ev v LEFT JOIN dk USING (source_id, case_uid)
    LEFT JOIN undone u USING (source_id, case_uid) WHERE v.party_id = ''
), pl AS (  -- a federal court no district is given for: the one state its debtors' addresses give
    -- (a defendant only where the case names no debtor, as _cj_parties reads the sides)
    SELECT cp.source_id, cp.case_uid, min(a.state) AS state
    FROM cases c JOIN sources cs ON cs.source_id = c.source_id AND cs.state = 'US'
    LEFT JOIN _cj_courts fc ON fc.court_id = c.court_id
    JOIN (SELECT *, bool_or(role = 'debtor') OVER (PARTITION BY source_id, case_uid) AS has_debtor
          FROM case_parties WHERE source_id IN (SELECT source_id FROM _cj_src)) cp
      ON cp.source_id = c.source_id AND cp.case_uid = c.case_uid
    JOIN names n ON n.source_id = cp.source_id AND n.party_id = cp.party_id
    JOIN addresses a ON a.address_id = n.address_id
    WHERE fc.state IS NULL AND a.state IN (SELECT state FROM _cj_fips)
      AND (cp.role = 'debtor' OR (cp.role = 'defendant' AND NOT cp.has_debtor))
      AND c.source_id IN (SELECT source_id FROM _cj_src)
    GROUP BY ALL HAVING count(DISTINCT a.state) = 1
)
SELECT j.source_id, j.case_uid, j.entered_on, j.judgment_type,
       coalesce(j.principal, jt.principal, dk.amount) AS amount,
       CASE WHEN j.principal IS NOT NULL THEN 'judgment'
            WHEN jt.principal IS NOT NULL THEN 'judgment_terms'
            WHEN dk.amount IS NOT NULL THEN 'docket_text' END AS amount_basis,
       -- the source's own events first (_cj_ev), then the docket text
       -- (the docket's line of an event that does not end the case ends nothing either)
       CASE WHEN ev.satisfied_on IS NOT NULL AND NOT ev.stands THEN ev.satisfied_on
            WHEN NOT ev.over AND list_contains(ev.sat_dates, dk.satisfied_on) THEN NULL
            ELSE dk.satisfied_on END AS satisfied_on,
       CASE WHEN ev.satisfied_on IS NOT NULL AND NOT ev.stands THEN ev.satisfaction_text
            WHEN NOT ev.over AND list_contains(ev.sat_dates, dk.satisfied_on) THEN NULL
            ELSE dk.satisfaction_text END AS satisfaction_text,
       coalesce(ev.partial_satisfied_on, dk.partial_satisfied_on) AS partial_satisfied_on,
       CASE WHEN ev.partial_satisfaction_text IS NOT NULL THEN ev.partial_satisfaction_text
            ELSE dk.partial_satisfaction_text END AS partial_satisfaction_text,
       coalesce(ev.vacated_on, dk.vacated_on) AS vacated_on,
       c.court_id, c.case_number, c.case_type, c.nature_of_suit, c.status AS case_status,
       printed_status(j.source_id, 'court_case', 'status', c.status) AS printed_status,
       CASE WHEN s.state = 'US' THEN coalesce(fc.state, pl.state, 'US') ELSE s.state END AS state,
       src.county_fips, un.undone_on, dk.partial_dates,
       -- the docket's own lines, for a debtor whose judgments are not the whole case: a
       -- satisfaction dated as one of the source's events is that judgment's, not the case's
       CASE WHEN NOT coalesce(list_contains(ev.sat_dates, dk.satisfied_on), false)
            THEN dk.satisfied_on END AS dk_satisfied_on,
       dk.satisfaction_text AS dk_satisfaction_text, dk.vacated_on AS dk_vacated_on,
       dk.partial_satisfied_on AS dk_partial_on, dk.partial_satisfaction_text AS dk_partial_text
FROM j LEFT JOIN undone un USING (source_id, case_uid)
LEFT JOIN jt USING (source_id, case_uid) LEFT JOIN dk USING (source_id, case_uid)
LEFT JOIN ev USING (source_id, case_uid)
LEFT JOIN cases c USING (source_id, case_uid)
LEFT JOIN _cj_courts fc USING (court_id) LEFT JOIN pl USING (source_id, case_uid)
JOIN sources s USING (source_id) JOIN _cj_src src USING (source_id)
WHERE j.entered_on IS NOT NULL;

CREATE OR REPLACE TEMP TABLE _cj_parties AS
WITH p AS (
    SELECT cp.source_id, cp.case_uid, cp.party_id, cp.role,
           bool_or(cp.role = 'debtor') OVER (PARTITION BY cp.source_id, cp.case_uid) AS has_debtor
    FROM case_parties cp WHERE cp.source_id IN (SELECT source_id FROM _cj_src)
)
SELECT p.source_id, p.case_uid, p.party_id,
       CASE WHEN p.role = 'debtor' OR (p.role = 'defendant' AND NOT p.has_debtor) THEN 'debtor'
            WHEN p.role IN ('creditor', 'plaintiff') THEN 'creditor' END AS side,
       n.raw_name, n.name_key, n.party_kind, n.org_form, n.name_flag, a.street_key, a.zip5,
       n.address_id, name_suffix(n.raw_name) AS suffix
FROM p JOIN names n ON n.source_id = p.source_id AND n.party_id = p.party_id
LEFT JOIN addresses a ON a.address_id = n.address_id
WHERE p.role IN ('debtor', 'defendant', 'creditor', 'plaintiff');

CREATE OR REPLACE TEMP TABLE _cj_obligors AS
WITH ob AS (  -- the source's judgment_obligor rows, by case
    SELECT DISTINCT ji.source_id, ji.case_uid, o.party_id, o.role, o.liability
    FROM judgment_obligors o
    JOIN judgment_ids ji ON ji.source_id = o.source_id AND ji.judgment_uid = o.judgment_uid
    WHERE o.source_id IN (SELECT source_id FROM _cj_src)
), fallback AS (  -- a source that writes none: the case's debtor side, role not recorded
    SELECT DISTINCT p.source_id, p.case_uid, p.party_id, NULL::VARCHAR, NULL::VARCHAR
    FROM _cj_parties p
    WHERE p.side = 'debtor' AND NOT EXISTS (SELECT 1 FROM ob WHERE ob.source_id = p.source_id
                                            AND ob.case_uid = p.case_uid)
), rel AS (  -- "SATISFACTION OF JUDGMENT AS TO <one defendant> [ONLY]": the name it gives
    SELECT source_id, case_uid, entry_date, name_key(regexp_replace(regexp_replace(
               regexp_extract(regexp_replace(upper(text), '\\(OR\\.[^)]*\\)', '', 'g'),
                              '\\bAS T[OI]\\s+(.*)$', 1),
               '^DEFENDANTS?\\s+', ''), '\\s*\\bONLY\\b.*$', '')) AS key
    FROM docket_entries
    WHERE source_id IN (SELECT source_id FROM _cj_src) AND text ILIKE '%satisf%' AND __PARTIAL__
)
SELECT a.source_id, a.case_uid, count(DISTINCT a.party_id) AS obligor_count,
       list({'ref': a.source_id || ':' || a.party_id, 'name': n.raw_name, 'role': a.role,
             'liability': a.liability, 'released_on': r.released_on}
            ORDER BY n.raw_name, a.party_id) AS obligors
FROM (SELECT * FROM ob UNION ALL SELECT * FROM fallback) a
JOIN (SELECT DISTINCT source_id, case_uid, party_id, raw_name, name_key FROM _cj_parties) n
  ON n.source_id = a.source_id AND n.case_uid = a.case_uid AND n.party_id = a.party_id
LEFT JOIN (SELECT source_id, case_uid, key, min(entry_date) AS released_on FROM rel
           WHERE key <> '' GROUP BY ALL) r
  ON r.source_id = a.source_id AND r.case_uid = a.case_uid AND r.key = n.name_key
GROUP BY a.source_id, a.case_uid;

CREATE OR REPLACE TEMP TABLE _cj_debtors AS
SELECT DISTINCT d.*, cj.state FROM _cj_parties d JOIN _cj cj USING (source_id, case_uid)
WHERE d.side = 'debtor' AND d.name_key IS NOT NULL AND len(string_split(d.name_key, ' ')) >= 2
  AND coalesce(d.name_flag, '') NOT IN ('placeholder', 'government');

-- who owes a debtor's own judgments with them
CREATE OR REPLACE TEMP TABLE _cj_with AS
SELECT u.source_id, u.case_uid, u.party_id,
       list(DISTINCT u.source_id || ':' || o.party_id) AS refs
FROM _cj_unit u JOIN judgment_obligors o USING (source_id, judgment_uid)
WHERE u.party_id <> '' GROUP BY u.source_id, u.case_uid, u.party_id;

-- The source's events of a debtor's own judgments. As for the case: a satisfaction the docket
-- set aside later ends nothing, nor one it gives that day as one defendant's, unless this
-- debtor is the one it names or owes the judgments alone.
CREATE OR REPLACE TEMP TABLE _cj_own_ev AS
SELECT e.* FROM _cj_ev e JOIN _cj cj USING (source_id, case_uid)
LEFT JOIN _cj_with w ON w.source_id = e.source_id AND w.case_uid = e.case_uid
                    AND w.party_id = e.party_id
LEFT JOIN _cj_obligors ob ON ob.source_id = e.source_id AND ob.case_uid = e.case_uid
WHERE e.party_id <> '' AND (e.satisfied_on IS NULL OR NOT (
    coalesce(cj.undone_on >= e.satisfied_on, false)
    OR (coalesce(list_contains(cj.partial_dates, e.satisfied_on), false) AND len(w.refs) > 1
        AND len(list_filter(coalesce(ob.obligors, []), lambda x: x.released_on = e.satisfied_on
                AND x.ref = e.source_id || ':' || e.party_id)) = 0)));

-- What each debtor owes: the case's facts, and in a case filed for several debtors the facts of
-- the judgments that name this one. The amount and date are those of the judgments that still
-- stand, where any does: not of one already paid or vacated.
CREATE OR REPLACE TEMP TABLE _cj_debt AS
WITH u AS (
    SELECT u.*, i.entered_on, i.principal, i.judgment_type,
           p.sat_on IS NULL AND p.vac_on IS NULL AS stands
    FROM _cj_unit u JOIN judgment_ids i ON i.source_id = u.source_id AND i.case_uid = u.case_uid
         AND i.judgment_uid = u.judgment_uid
    LEFT JOIN _cj_per p ON p.source_id = u.source_id AND p.case_uid = u.case_uid
         AND p.party_id = u.party_id AND p.judgment_uid = u.judgment_uid
), f AS (
    SELECT source_id, case_uid, party_id, bool_or(stands) AND NOT bool_and(stands) AS some_ended,
           CASE WHEN bool_or(stands) THEN min(entered_on) FILTER (WHERE stands)
                ELSE min(entered_on) END AS entered_on,
           CASE WHEN bool_or(stands) THEN max(principal) FILTER (WHERE stands)
                ELSE max(principal) END AS amount,
           list(DISTINCT judgment_uid ORDER BY judgment_uid) AS uids,
           string_agg(DISTINCT judgment_type, ', ' ORDER BY judgment_type) AS judgment_type
    FROM u GROUP BY ALL
), d AS (
    SELECT DISTINCT d.source_id, d.case_uid, d.party_id, o.party_id IS NOT NULL AS own
    FROM _cj_debtors d LEFT JOIN f o ON o.source_id = d.source_id AND o.case_uid = d.case_uid
                                    AND o.party_id = d.party_id
)
SELECT cj.* EXCLUDE (undone_on, partial_dates, dk_satisfied_on, dk_satisfaction_text,
                     dk_vacated_on, dk_partial_on, dk_partial_text, entered_on, amount,
                     amount_basis, judgment_type, satisfied_on, satisfaction_text, vacated_on,
                     partial_satisfied_on, partial_satisfaction_text),
       d.party_id, d.own, f.uids AS judgment_uids,
       CASE WHEN d.own THEN f.entered_on ELSE coalesce(CASE WHEN f.some_ended THEN f.entered_on
            END, cj.entered_on) END AS entered_on,
       CASE WHEN d.own OR (f.some_ended AND cj.amount_basis = 'judgment') THEN f.amount
            ELSE cj.amount END AS amount,
       CASE WHEN NOT d.own AND NOT (coalesce(f.some_ended, false) AND cj.amount_basis = 'judgment')
            THEN cj.amount_basis WHEN f.amount IS NOT NULL THEN 'judgment' END AS amount_basis,
       CASE WHEN d.own THEN f.judgment_type ELSE cj.judgment_type END AS judgment_type,
       CASE WHEN NOT d.own THEN cj.satisfied_on WHEN e.vacated_on IS NULL
            THEN coalesce(e.satisfied_on, cj.dk_satisfied_on) END AS satisfied_on,
       CASE WHEN NOT d.own THEN cj.satisfaction_text
            WHEN e.satisfied_on IS NOT NULL THEN e.satisfaction_text
            WHEN e.vacated_on IS NULL AND cj.dk_satisfied_on IS NOT NULL
            THEN cj.dk_satisfaction_text END AS satisfaction_text,
       CASE WHEN NOT d.own THEN cj.vacated_on WHEN e.satisfied_on IS NULL
            THEN coalesce(e.vacated_on, cj.dk_vacated_on) END AS vacated_on,
       CASE WHEN NOT d.own THEN cj.partial_satisfied_on
            WHEN e.partial_satisfaction_text IS NOT NULL THEN e.partial_satisfied_on
            ELSE cj.dk_partial_on END AS partial_satisfied_on,
       CASE WHEN d.own THEN coalesce(e.partial_satisfaction_text, cj.dk_partial_text)
            ELSE cj.partial_satisfaction_text END AS partial_satisfaction_text
FROM d JOIN _cj cj USING (source_id, case_uid)
LEFT JOIN f ON f.source_id = d.source_id AND f.case_uid = d.case_uid
           AND f.party_id = CASE WHEN d.own THEN d.party_id ELSE '' END
LEFT JOIN _cj_own_ev e ON d.own AND e.source_id = d.source_id AND e.case_uid = d.case_uid
                      AND e.party_id = d.party_id;

CREATE OR REPLACE TEMP TABLE _cj_keys AS SELECT DISTINCT name_key FROM _cj_debtors;

CREATE OR REPLACE TEMP TABLE _cj_names AS  -- staged: each join builds on the small side
SELECT n.source_id, n.party_id, n.name_key, n.address_id, name_suffix(n.raw_name) AS suffix
FROM names n JOIN _cj_keys k USING (name_key);

CREATE OR REPLACE TEMP TABLE _cj_own AS
SELECT n.name_key, o.source_id, o.party_id, o.parcel_uid, n.address_id, n.suffix
FROM owners o JOIN _cj_names n ON o.source_id = n.source_id AND o.party_id = n.party_id;

CREATE OR REPLACE TEMP TABLE _cj_owners AS
WITH pc AS (
    SELECT p.source_id, p.parcel_uid, p.situs_address_id FROM parcels p
    JOIN (SELECT DISTINCT source_id, parcel_uid FROM _cj_own) u USING (source_id, parcel_uid)
), ids AS (
    SELECT address_id FROM _cj_own WHERE address_id IS NOT NULL
    UNION SELECT situs_address_id FROM pc WHERE situs_address_id IS NOT NULL
), ad AS (
    SELECT a.address_id, a.street_key, a.zip5 FROM addresses a JOIN ids USING (address_id)
)
SELECT o.name_key, o.source_id, o.party_id, o.parcel_uid, sf.state,
       o.address_id AS m_addr, ma.zip5 AS m_zip, pc.situs_address_id AS s_addr, sa.zip5 AS s_zip,
       o.suffix
FROM _cj_own o JOIN _cj_fips sf ON sf.fips = left(o.parcel_uid, 2)
LEFT JOIN ad ma ON ma.address_id = o.address_id
LEFT JOIN pc ON pc.source_id = o.source_id AND pc.parcel_uid = o.parcel_uid
LEFT JOIN ad sa ON sa.address_id = pc.situs_address_id;

CREATE OR REPLACE TEMP TABLE _cj_match AS
WITH m AS (
    SELECT d.source_id, d.case_uid, d.party_id, o.parcel_uid,
           max(CASE WHEN d.address_id IS NOT NULL
                     AND d.address_id IN (o.m_addr, o.s_addr) THEN 3
                    WHEN d.zip5 IS NOT NULL AND d.zip5 IN (o.m_zip, o.s_zip) THEN 2
                    WHEN (d.party_kind = 'org' OR d.org_form IS NOT NULL)
                         AND left(o.parcel_uid, 5) = cj.county_fips THEN 1
                    ELSE 0 END) AS level,
           bool_or(d.address_id IS NOT NULL AND d.address_id = o.s_addr) AS at_situs,
           list(DISTINCT o.source_id || ':' || o.party_id
                ORDER BY o.source_id || ':' || o.party_id) AS owner_refs
    FROM _cj_debtors d JOIN _cj cj USING (source_id, case_uid)
    JOIN _cj_owners o ON o.name_key = d.name_key AND o.state = d.state
    WHERE d.suffix IS NULL OR o.suffix IS NULL OR d.suffix = o.suffix  -- JR vs SR: no match
    GROUP BY ALL
)
SELECT *, count(*) OVER (PARTITION BY source_id, case_uid, party_id) AS owned_parcels FROM m;
"""

_STORE = """
CREATE OR REPLACE TABLE court_judgments AS
WITH cred AS (
    SELECT source_id, case_uid, list(DISTINCT raw_name ORDER BY raw_name) AS creditors,
           bool_or(name_flag = 'government' OR regexp_matches(upper(raw_name), $gov)) AS gov
    FROM _cj_parties WHERE side = 'creditor' GROUP BY ALL
), rows AS (  -- matched parcels; a name on too many parcels keeps one row without them
    SELECT d.source_id, d.case_uid, d.party_id, d.raw_name, d.name_key,
           d.street_key, d.zip5, m.parcel_uid, m.level, m.at_situs, m.owner_refs,
           m.owned_parcels
    FROM _cj_debtors d JOIN _cj_match m USING (source_id, case_uid, party_id)
    WHERE m.owned_parcels <= $max_parcels
    UNION ALL
    SELECT d.source_id, d.case_uid, d.party_id, d.raw_name, d.name_key, d.street_key, d.zip5,
           NULL, NULL, NULL, NULL, max(m.owned_parcels)
    FROM _cj_debtors d LEFT JOIN _cj_match m USING (source_id, case_uid, party_id)
    GROUP BY ALL HAVING max(m.owned_parcels) IS NULL OR max(m.owned_parcels) > $max_parcels
), senior_rows AS (  -- as judgments_ranked (search_index.SENIOR_ITEMS_SQL): each line by kind
    SELECT r.source_id, r.case_uid, r.party_id, r.parcel_uid,
           m.source_id || ':' || m.instrument_uid AS ref, __SENIOR_KIND__ AS kind,
           m.doc_type, m.recorded_on,
           CAST(NULL AS DATE) AS observed_on, CAST(NULL AS VARCHAR) AS status_raw,
           CASE WHEN oi.instrument_uid IS NULL THEN m.amount END AS amount
    FROM (SELECT DISTINCT source_id, case_uid, party_id, parcel_uid FROM rows
          WHERE parcel_uid IS NOT NULL) r
    JOIN _cj_debt cj USING (source_id, case_uid, party_id)
    JOIN instrument_parcels x ON x.parcel_uid = r.parcel_uid
    JOIN instruments m ON m.source_id = x.source_id AND m.instrument_uid = x.instrument_uid
    LEFT JOIN other_interest_lots oi ON oi.parcel_uid = x.parcel_uid
         AND oi.source_id = m.source_id AND oi.instrument_uid = m.instrument_uid
    WHERE ((m.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST', __DEBT__)
            AND m.recorded_on <= cj.entered_on) OR m.doc_type = 'TAX_LIEN_STATE')
      AND oi.holder_known IS NOT true  -- a loan on someone else's lot (other_interest)
      AND m.source_id NOT IN (SELECT source_id FROM restricted_sources)
      AND NOT EXISTS (SELECT 1 FROM instrument_refs f WHERE f.source_id = m.source_id
                      AND f.to_uid = m.instrument_uid
                      AND f.ref_type IN ('releases', 'satisfies_judgment'))
      AND NOT debt_closed(m.doc_type_raw)  -- marked paid, vacated or released (debt_status)
    UNION ALL  -- property tax listed delinquent on the parcel (no amount printed)
    SELECT DISTINCT r.source_id, r.case_uid, r.party_id, r.parcel_uid,
           t.source_id || ':' || t.certificate_no,
           'delinquent_property_tax', CAST(NULL AS VARCHAR), CAST(NULL AS DATE), t.observed_on,
           t.status_raw, CAST(NULL AS DOUBLE)
    FROM (SELECT DISTINCT source_id, case_uid, party_id, parcel_uid FROM rows
          WHERE parcel_uid IS NOT NULL) r
    JOIN tax_delinquencies t ON t.parcel_uid = r.parcel_uid
    WHERE t.source_id NOT IN (SELECT source_id FROM restricted_sources)
), senior AS (
    SELECT source_id, case_uid, party_id, parcel_uid, __SENIOR_ITEMS__ AS items,
           sum(amount) AS known, count(*) FILTER (WHERE amount IS NULL) AS unknown
    FROM senior_rows GROUP BY ALL
), pv AS (
    SELECT parcel_uid,
           arg_max(coalesce(appraised_total, assessed_value), tax_year) AS value,
           arg_max(CASE WHEN appraised_total IS NOT NULL THEN 'appraised'
                        WHEN assessed_value IS NOT NULL THEN 'assessed' END, tax_year)
             AS value_basis,
           max(tax_year) AS value_tax_year, bool_or(homestead) AS homestead
    FROM parcel_values WHERE parcel_uid IN (SELECT parcel_uid FROM rows)
      AND coalesce(appraised_total, assessed_value) > 0
    GROUP BY parcel_uid
), nf AS (
    SELECT n.name_key, s.state, count(*) AS name_records_in_state
    FROM names n JOIN sources s ON s.source_id = n.source_id
    WHERE n.name_key IN (SELECT name_key FROM _cj_debtors)
    GROUP BY ALL
), bk AS (
    SELECT name_key, state, cases FROM _bk_same
)
SELECT r.source_id || ':' || r.case_uid AS judgment_ref,
       cj.state, CAST(NULL AS BIGINT) AS lead_id, r.source_id, 'court_judgment' AS debt_kind,
       'COURT_JUDGMENT' AS doc_type, cj.judgment_type AS doc_type_raw,
       cj.entered_on AS recorded_on, date_diff('day', cj.entered_on, current_date) AS age_days,
       CAST(cj.amount AS DOUBLE) AS amount, c.creditors,
       CASE WHEN c.gov THEN 'government' WHEN c.creditors IS NOT NULL THEN 'private'
            ELSE 'unknown' END AS creditor_type,
       r.source_id || ':' || r.party_id AS debtor_ref, r.raw_name AS debtor_name, r.name_key,
       nf.name_records_in_state,
       CASE r.level WHEN 3 THEN 'A' WHEN 2 THEN 'B' WHEN 1 THEN 'B' WHEN 0 THEN 'C' END
         AS grade,
       CASE r.level WHEN 3 THEN 'same_name_same_address' WHEN 2 THEN 'same_name_same_zip'
            WHEN 1 THEN 'same_business_same_county' WHEN 0 THEN 'same_name_same_state'
            ELSE 'no_owner_match' END AS grade_rule,
       r.parcel_uid, pv.value AS parcel_value, pv.value_basis, pv.value_tax_year, pv.homestead,
       coalesce(s.items, []) AS senior_items, coalesce(s.known, 0) AS senior_known,
       coalesce(s.unknown, 0) AS senior_unknown,
       left(r.parcel_uid, 5) IN (SELECT fips FROM recorder_counties) AS mortgages_recorded,
       CASE WHEN r.parcel_uid IS NOT NULL AND coalesce(s.unknown, 0) = 0
                 AND left(r.parcel_uid, 5) IN (SELECT fips FROM recorder_counties
                           ANTI JOIN unjoined_recorders USING (fips))
            THEN pv.value - coalesce(s.known, 0) END AS equity_behind_lien,
       sol.years AS enforceable_years,
       round(sol.years - date_diff('day', cj.entered_on, current_date) / 365.25, 2)
         AS years_left,
       CASE WHEN r.parcel_uid IS NOT NULL AND coalesce(s.unknown, 0) = 0
                 AND pv.value IS NOT NULL AND cj.amount IS NOT NULL
                 AND left(r.parcel_uid, 5) IN (SELECT fips FROM recorder_counties
                           ANTI JOIN unjoined_recorders USING (fips))
            THEN greatest(least(CAST(cj.amount AS DOUBLE), pv.value - coalesce(s.known, 0)), 0)
       END AS recoverable,
       r.owned_parcels, CAST(NULL AS DOUBLE) AS lead_parcel_value,
       CAST(NULL AS DOUBLE) AS net_equity_known, pv.homestead AS homestead_any,
       r.at_situs AS owner_occupied_any, CAST(NULL AS BIGINT) AS deeds_after_debt,
       CAST(NULL AS DATE) AS last_deed_on, CAST(NULL AS VARCHAR) AS matcher_bankruptcy,
       coalesce(bk.cases, 0) AS same_name_bankruptcies, CAST(NULL AS BOOLEAN) AS gate_eligible,
       CAST(NULL AS VARCHAR[]) AS gate_blocks, CAST(NULL AS BOOLEAN) AS deceased_flag,
       r.owner_refs,
       -- the case's own facts
       cj.court_id, cj.case_number, cj.case_type, cj.nature_of_suit, cj.case_status,
       cj.amount_basis, cj.satisfied_on, cj.satisfaction_text, cj.partial_satisfied_on,
       cj.partial_satisfaction_text, cj.vacated_on,
       r.street_key AS debtor_street_key, r.zip5 AS debtor_zip,
       CASE WHEN w.refs IS NULL THEN coalesce(ob.obligor_count, 0)
            ELSE len(list_distinct(list_transform(list_filter(ob.obligors,
                     lambda x: list_contains(w.refs, x.ref)), lambda x: x.ref))) END
         AS obligor_count,
       CASE WHEN w.refs IS NULL THEN ob.obligors
            ELSE list_filter(ob.obligors, lambda x: list_contains(w.refs, x.ref)) END AS obligors,
       cj.judgment_uids,
       -- one status, with its reason (equity.debt_status): a dated ending, else the printed word
       CASE WHEN cj.satisfied_on IS NOT NULL THEN 'paid'
            WHEN cj.vacated_on IS NOT NULL THEN 'vacated'
            ELSE coalesce(cj.printed_status, 'open') END AS debt_status,
       CASE WHEN cj.satisfied_on IS NOT NULL THEN cj.satisfaction_text
            WHEN cj.vacated_on IS NOT NULL THEN 'vacated on ' || cj.vacated_on
            WHEN cj.printed_status IS NOT NULL THEN 'status=' || cj.case_status
       END AS debt_status_reason
FROM rows r JOIN _cj_debt cj USING (source_id, case_uid, party_id)
LEFT JOIN _cj_with w ON w.source_id = r.source_id AND w.case_uid = r.case_uid
                    AND w.party_id = r.party_id
LEFT JOIN cred c USING (source_id, case_uid)
LEFT JOIN _cj_obligors ob ON ob.source_id = r.source_id AND ob.case_uid = r.case_uid
LEFT JOIN senior s ON s.source_id = r.source_id AND s.case_uid = r.case_uid
                  AND s.party_id = r.party_id
                  AND s.parcel_uid = r.parcel_uid
LEFT JOIN pv ON pv.parcel_uid = r.parcel_uid
LEFT JOIN nf ON nf.name_key = r.name_key AND nf.state = cj.state
            AND cj.state <> 'US'  -- no state is known: not the records of every federal source
LEFT JOIN bk ON bk.name_key = r.name_key AND bk.state = cj.state
LEFT JOIN _j_sol sol ON sol.state = cj.state
ORDER BY r.source_id, r.case_uid, r.party_id, r.parcel_uid
"""


def _sources(con: duckdb.DuckDBPyConnection) -> list[tuple[str, str | None]]:
    """(source_id, county FIPS of a county court or None) for court-judgment sources with rows."""
    from equity.geo import county_by_name
    from equity.matching.resolve import debt_kinds, kind_attributes

    attrs, restricted = kind_attributes()
    kinds = debt_kinds()
    have = {r[0]: r[1] for r in con.execute("SELECT source_id, state FROM sources").fetchall()}
    with_rows = {r[0] for r in con.execute("SELECT DISTINCT source_id FROM judgments").fetchall()}
    out = []
    for src, kind in sorted(kinds.items()):
        if (attrs.get(kind, {}).get("legal_form") != "court_judgment" or kind in restricted
                or src not in have or src not in with_rows):  # fmt: skip
            continue
        state, county = str(have[src] or ""), None
        if state and state != "US":
            try:  # a county court's source id names its county (fl.citrus.civil)
                county = county_by_name(state, src.split(".")[1]).fips5
            except (KeyError, IndexError):
                county = None
        out.append((src, county))
    return out


def _federal_courts(con: duckdb.DuckDBPyConnection) -> None:
    """_cj_courts: each federal court id and its district's state (us.flmd: FL), NULL where the
    source names no district (us.district: EPA's judicial cases). Those cases take the one state
    their debtors' addresses give, else state 'US': the state is not known."""
    from equity.judgment_coverage import district_state

    con.execute("CREATE OR REPLACE TEMP TABLE _cj_courts (court_id VARCHAR, state VARCHAR)")
    rows = con.execute("""SELECT DISTINCT court_id FROM cases JOIN sources s USING (source_id)
        WHERE s.state = 'US' AND court_id IS NOT NULL
          AND source_id IN (SELECT source_id FROM _cj_src)""").fetchall()
    if rows:
        con.executemany("INSERT INTO _cj_courts VALUES (?, ?)",
                        [[c, district_state(str(c))] for (c,) in rows])  # fmt: skip


def store_court_judgments(con: duckdb.DuckDBPyConnection, log: Any = lambda _m: None) -> int:
    """(Re)build court_judgments. Needs a writable connection, _j_sol (search_index
    store_judgments sets it; this sets it too) and recorder_counties. Returns rows stored."""
    from equity.geo import counties
    from equity.search_index import (
        DEBT_TYPES,
        GOVERNMENT,
        SENIOR_ITEMS_SQL,
        SENIOR_KIND_SQL,
        _sol_years,
    )

    srcs = _sources(con)
    con.execute("CREATE OR REPLACE TEMP TABLE _cj_src (source_id VARCHAR, county_fips VARCHAR)")
    if srcs:
        con.executemany("INSERT INTO _cj_src VALUES (?, ?)", [list(s) for s in srcs])
    fips = sorted({(c.state_fips, c.state) for c in counties()})
    con.execute("CREATE OR REPLACE TEMP TABLE _cj_fips (fips VARCHAR, state VARCHAR)")
    con.executemany("INSERT INTO _cj_fips VALUES (?, ?)", [list(f) for f in fips])
    _federal_courts(con)
    con.execute("CREATE OR REPLACE TEMP TABLE _j_sol (state VARCHAR, years DOUBLE)")
    sol = list(_sol_years().items())
    if sol:
        con.executemany("INSERT INTO _j_sol VALUES (?, ?)", [list(r) for r in sol])
    log(f"court judgments from {len(srcs)} sources")
    tables = {str(r[0]) for r in con.execute("SELECT table_name FROM duckdb_tables()").fetchall()}
    con.execute(_UNIT_SQL if {"judgment_ids", "judgment_obligors"} <= tables else _UNIT_EMPTY)
    con.execute(_EV_SQL if {"judgment_events", "judgment_ids"} <= tables else _EV_EMPTY)
    debt_status.install(con)
    for stmt in (
        s
        for s in _SQL.replace("__PARTIAL__", PARTIAL).replace("__UNDONE__", UNDONE).split(";\n")
        if s.strip()
    ):
        con.execute(stmt)
    unknown = con.execute("""
        SELECT DISTINCT cj.source_id, cj.case_status FROM _cj cj
        WHERE cj.printed_status IS NULL AND cj.source_id IN (
            SELECT source_id FROM debt_status_word WHERE tbl = 'court_case')
        ORDER BY ALL LIMIT 10""").fetchall()  # a printed word the config does not list
    if unknown:
        raise debt_status.UnknownStatusWord(
            "court case statuses not in config/debt_status.yaml: "
            + ", ".join(f"{src} {word!r}" for src, word in unknown)
        )
    log("court judgments: matched to owners")
    debt = ", ".join(f"'{t}'" for t in DEBT_TYPES)
    bankruptcy_facts.begin_coverage(con, "court_judgments")
    bankruptcy_facts.same_name_counts(con, "SELECT name_key FROM _cj_debtors")
    con.execute(_STORE.replace("__DEBT__", debt).replace("$max_parcels", str(MAX_PARCELS))
                .replace("__SENIOR_KIND__", SENIOR_KIND_SQL)
                .replace("__SENIOR_ITEMS__", SENIOR_ITEMS_SQL)
                .replace("$gov", "'" + GOVERNMENT.replace("'", "''") + "'"))  # fmt: skip
    bankruptcy_facts.finish_coverage(con, "court_judgments")
    row = con.execute("SELECT count(*) FROM court_judgments").fetchone()
    return int(row[0]) if row else 0
