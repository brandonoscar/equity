"""Lien status of recorded mortgages on matched lots: the first rule that fills `lien_status`
(schema V0025 as reshaped by V0026; definitions in docs/definitions.md). Exact rules, no AI.

Runs after equity.matching.equity has built `mortgage_status` (and its `cited` and
`party_release` tables) on the same connection, and reuses its release matching: only a
recorded release closes a mortgage. One row per mortgage and lot it names (a mortgage on
several lots has a row per lot), with the lot as parcel_uid and the lot id's FIPS prefix as
county_fips (NULL when the prefix is not five digits). Statuses say only what was found:

  release_matched      a release matched to it (mortgage_status released_ref or
                       released_parties); release_uid the release
  no_release_found     no release matched, and releases were loaded in the lot's county for
                       the mortgage's whole life
  releases_not_loaded  no release matched, and releases were not loaded: nothing can be said

No status says a lien is expired. statutory_deadline and deadline_rule_ref stay empty until
owner-approved state rules are loaded; a search compares dates, the table states none.

Coverage (whether "no release found" means anything). record_coverage rows are preferred:
when the run's recorder sources have current (not superseded) record_coverage rows for
record_class 'release' in the county, the mortgage is covered only if one complete row spans
its whole life: covered_from on or before its recording date (NULL: from the first record)
and covered_to on or after as_of (NULL: still current).

INTERIM RULE, until sources load record_coverage: a county with no such rows counts as
covered for a mortgage when the run's recorder sources have a RELEASE instrument on a lot in
that county recorded on or before the mortgage's recording date. Releases loaded from then on
are taken to be every release since; a county with no release at all is never covered.

release_problem: the matched release cites the mortgage but was recorded before it, or it
was matched by parties and names none of the mortgage's borrowers (the party rule requires a
shared borrower name, so this should not happen), or its releasing (lender) party has the
name key of one of the mortgage's own borrowers: a release signed by the borrower side, not
by the lender of record (version 2). False otherwise. The release still matches: the flag
says what the record shows, a person decides whether the release is good. When several releases
match, a release without a problem is cited first, then the earliest.

legal_form, creditor, attaches_to and restricted come from config/debt_kinds.yaml (kind
'mortgage') via equity.matching.resolve.kind_attributes(). amount is the principal amount
secured when recorded (amount_basis 'actual'), or NULL ('unknown'). as_of is the latest
recording date in the run's recorder instruments (the records are complete to then), so a
re-run on the same lake gives the same rows. citations: the mortgage, then the release.

Output: lien_status.parquet in the run's derived folder, rows of one run (run_id: rule,
version, as_of and the recorder sources).
"""

from __future__ import annotations

import datetime as dt
import hashlib
from pathlib import Path

import duckdb

from equity.matching.resolve import _view, kind_attributes

RULE_ID = "lien_status.recorded_mortgage"
RULE_VERSION = "2"
KIND = "mortgage"
TABLES = ("lien_status",)

PREP_SQL = """
CREATE OR REPLACE TEMP TABLE ls_first_release AS
SELECT split_part(l.parcel_uid, '-', 1) AS county, min(i.recorded_on) AS first_release
FROM m_lot l JOIN m_inst i ON i.instrument_uid = l.instrument_uid
WHERE i.doc_type = 'RELEASE' AND i.recorded_on IS NOT NULL
GROUP BY 1;
CREATE OR REPLACE TEMP TABLE ls_cov AS
SELECT county_fips, complete, covered_from, covered_to FROM m_cov
WHERE record_class = 'release' AND superseded_at IS NULL;
CREATE OR REPLACE TEMP TABLE ls_mortgage AS
SELECT instrument_uid, lot_uid, recorded_on, principal_amount, status,
       split_part(lot_uid, '-', 1) AS county
FROM mortgage_status
QUALIFY row_number() OVER (PARTITION BY instrument_uid, lot_uid
                           ORDER BY recorded_on, principal_amount) = 1;
-- The release that closed each released mortgage, by the rule that closed it.
CREATE OR REPLACE TEMP TABLE ls_release AS
SELECT mortgage_uid, release_uid, problem FROM (
    SELECT m.instrument_uid AS mortgage_uid, x.release_uid, r.recorded_on AS release_on,
        (CASE WHEN x.status = 'released_ref' THEN coalesce(r.recorded_on < m.recorded_on, false)
             ELSE NOT EXISTS (
                SELECT 1 FROM m_names sn
                JOIN m_names mn ON mn.instrument_uid = m.instrument_uid
                               AND mn.role = 'borrower' AND mn.k = sn.k
                WHERE sn.instrument_uid = x.release_uid AND sn.role = 'borrower')
        END)
        -- The release's releasing (lender) party is one of the mortgage's own borrowers.
        OR EXISTS (
            SELECT 1 FROM m_names sl
            JOIN m_names mb ON mb.instrument_uid = m.instrument_uid
                           AND mb.role = 'borrower' AND mb.k = sl.k
            WHERE sl.instrument_uid = x.release_uid AND sl.role = 'lender') AS problem
    FROM (SELECT DISTINCT instrument_uid, recorded_on, status FROM ls_mortgage
          WHERE status <> 'open') m
    JOIN (SELECT mortgage_uid, release_uid, 'released_ref' AS status FROM cited
          UNION ALL
          SELECT mortgage_uid, release_uid, 'released_parties' FROM party_release) x
      ON x.mortgage_uid = m.instrument_uid AND x.status = m.status
    LEFT JOIN (SELECT instrument_uid, min(recorded_on) AS recorded_on FROM m_inst
               GROUP BY 1) r ON r.instrument_uid = x.release_uid)
QUALIFY row_number() OVER (PARTITION BY mortgage_uid
                           ORDER BY problem, release_on NULLS LAST, release_uid) = 1;
"""

STATUS_SQL = """
CREATE OR REPLACE TEMP TABLE lien_status AS
WITH m AS (
    SELECT m.*, r.release_uid, coalesce(r.problem, false) AS release_problem,
        CASE WHEN EXISTS (SELECT 1 FROM ls_cov c WHERE c.county_fips = m.county)
             THEN EXISTS (
                SELECT 1 FROM ls_cov c
                WHERE c.county_fips = m.county AND c.complete
                  AND (c.covered_from IS NULL OR c.covered_from <= m.recorded_on)
                  AND (c.covered_to IS NULL OR c.covered_to >= $as_of))
             ELSE EXISTS (
                SELECT 1 FROM ls_first_release f
                WHERE f.county = m.county AND f.first_release <= m.recorded_on)
        END AS covered
    FROM ls_mortgage m LEFT JOIN ls_release r ON r.mortgage_uid = m.instrument_uid)
SELECT substr(sha256($run_id || '|' || instrument_uid || '|' || lot_uid), 1, 32) AS row_id,
    $run_id AS run_id, instrument_uid AS lien_uid, 'instrument' AS lien_kind,
    lot_uid AS parcel_uid,
    CASE WHEN regexp_full_match(county, '[0-9]{5}') THEN county END AS county_fips,
    CASE WHEN status <> 'open' THEN 'release_matched' WHEN covered THEN 'no_release_found'
         ELSE 'releases_not_loaded' END AS status,
    release_uid, release_problem, $legal_form AS legal_form, $creditor AS creditor,
    $attaches_to AS attaches_to, $restricted AS restricted,
    CAST(principal_amount AS DECIMAL(14, 2)) AS amount,
    CASE WHEN principal_amount IS NULL THEN 'unknown' ELSE 'actual' END AS amount_basis,
    CAST(NULL AS DATE) AS statutory_deadline, CAST(NULL AS VARCHAR) AS deadline_rule_ref,
    CAST($as_of AS DATE) AS as_of,
    to_json(CASE WHEN release_uid IS NULL THEN [instrument_uid]
                 ELSE [instrument_uid, release_uid] END) AS citations
FROM m
ORDER BY lien_uid, parcel_uid;
"""


def run_id(as_of: dt.date | None, sources: list[str]) -> str:
    """The run's id: rule, version, as_of and a digest of the recorder sources."""
    digest = hashlib.sha256("\n".join(sorted(sources)).encode()).hexdigest()[:12]
    return f"{RULE_ID}@{RULE_VERSION}:{as_of or 'none'}:{digest}"


def compute(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str]) -> None:
    """Build `lien_status` from `mortgage_status` (equity.compute must have run)."""
    _view(con, "m_cov", lake, sources, "record_coverage")
    attrs, restricted = kind_attributes()
    row = con.execute("SELECT max(recorded_on) FROM m_inst").fetchone()
    as_of: dt.date | None = row[0] if row else None
    con.execute(PREP_SQL)
    con.execute(
        STATUS_SQL,
        {
            "as_of": as_of,
            "run_id": run_id(as_of, sources),
            "legal_form": attrs[KIND]["legal_form"],
            "creditor": attrs[KIND]["creditor"],
            "attaches_to": attrs[KIND]["attaches_to"],
            "restricted": KIND in restricted,
        },
    )


def summary(con: duckdb.DuckDBPyConnection) -> dict[str, object]:
    by_status = dict(
        con.execute("SELECT status, count(*) FROM lien_status GROUP BY 1 ORDER BY 1").fetchall()
    )
    row = con.execute("SELECT count(*) FILTER (WHERE release_problem) FROM lien_status").fetchone()
    return {
        "lien_status_by_status": by_status,
        "lien_status_release_problems": row[0] if row else 0,
    }
