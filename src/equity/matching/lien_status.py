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

Recorded judgment liens (version 3): every claim whose
legal_form is court_judgment, per parcel its debtor is auto-matched to (lien_kind the claim's
kind). release_matched when the claim is released (debtors.released) or a statement of release
is stored for it (equity.matching.claim_events, kind released; release_uid the recorded
document that says so, when there is one); no_release_found when the claim's source states a
release of any of its claims on or before this claim's date (the same interim coverage rule as
for mortgages, by source instead of county); else releases_not_loaded. release_problem: the
first release statement is dated before the claim. A run without mortgage sources gets a
lien_status of judgment rows only.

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
RULE_VERSION = "3"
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


COLUMNS = """
    row_id VARCHAR, run_id VARCHAR, lien_uid VARCHAR, lien_kind VARCHAR, parcel_uid VARCHAR,
    county_fips VARCHAR, status VARCHAR, release_uid VARCHAR, release_problem BOOLEAN,
    legal_form VARCHAR, creditor VARCHAR, attaches_to VARCHAR, restricted BOOLEAN,
    amount DECIMAL(14, 2), amount_basis VARCHAR, statutory_deadline DATE,
    deadline_rule_ref VARCHAR, as_of DATE, citations JSON"""

JUDGMENT_SQL = """
CREATE OR REPLACE TEMP TABLE ls_jl AS
SELECT DISTINCT c.claim_uid, c.claim_kind, c.source_id, c.debt_kind, c.legal_form, c.claim_on,
       c.amount, c.released, m.parcel_uid, split_part(m.parcel_uid, '-', 1) AS county
FROM claims c JOIN matches m ON m.instrument_uid = c.claim_uid
WHERE c.legal_form = 'court_judgment' AND m.decision = 'auto' AND m.parcel_uid IS NOT NULL;
CREATE OR REPLACE TEMP TABLE ls_jrel AS
SELECT uid AS claim_uid, from_uid AS release_uid, event_on FROM ls_ce
WHERE kind = 'released' AND uid IN (SELECT claim_uid FROM ls_jl)
QUALIFY row_number() OVER (PARTITION BY uid ORDER BY event_on NULLS LAST,
                                                     from_uid NULLS LAST) = 1;
CREATE OR REPLACE TEMP TABLE ls_jfirst AS
SELECT c.source_id, min(e.event_on) AS first_release
FROM ls_ce e JOIN claims c ON c.claim_uid = e.uid
WHERE e.kind = 'released' AND e.event_on IS NOT NULL GROUP BY 1;
INSERT INTO lien_status BY NAME
SELECT substr(sha256($run_id || '|' || j.claim_uid || '|' || j.parcel_uid), 1, 32) AS row_id,
    $run_id AS run_id, j.claim_uid AS lien_uid, j.claim_kind AS lien_kind, j.parcel_uid,
    CASE WHEN regexp_full_match(j.county, '[0-9]{5}') THEN j.county END AS county_fips,
    CASE WHEN j.released OR r.claim_uid IS NOT NULL THEN 'release_matched'
         WHEN f.first_release <= j.claim_on THEN 'no_release_found'
         ELSE 'releases_not_loaded' END AS status,
    r.release_uid, coalesce(r.event_on < j.claim_on, false) AS release_problem,
    j.legal_form, k.creditor, k.attaches_to, k.restricted,
    CAST(j.amount AS DECIMAL(14, 2)) AS amount,
    CASE WHEN j.amount IS NULL THEN 'unknown' ELSE 'actual' END AS amount_basis,
    CAST(NULL AS DATE) AS statutory_deadline, CAST(NULL AS VARCHAR) AS deadline_rule_ref,
    CAST($as_of AS DATE) AS as_of,
    to_json(list_filter([j.claim_uid, r.release_uid], lambda u: u IS NOT NULL)) AS citations
FROM ls_jl j JOIN ls_kind k ON k.kind = j.debt_kind
LEFT JOIN ls_jrel r ON r.claim_uid = j.claim_uid
LEFT JOIN ls_jfirst f ON f.source_id = j.source_id
WHERE j.claim_uid NOT IN (SELECT lien_uid FROM lien_status);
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


def add_judgments(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str]) -> None:
    """Add recorded judgment liens to `lien_status` (module docstring), creating it when the
    run has no mortgage sources. `sources` are the run's debtor and court sources."""
    from equity.matching import claim_events

    attrs, restricted = kind_attributes()
    if not _exists(con, "lien_status"):
        row = con.execute("SELECT max(recorded_on) FROM debtors").fetchone()
        day: dt.date | None = row[0] if row else None
        con.execute(f"CREATE TEMP TABLE lien_status ({COLUMNS})")
        rid = run_id(day, sources)
    else:
        got = con.execute("SELECT any_value(run_id), max(as_of) FROM lien_status").fetchone()
        mort = con.execute("SELECT max(recorded_on) FROM m_inst").fetchone()
        rid = got[0] if got and got[0] else run_id(mort[0] if mort else None, sources)
        day = got[1] if got and got[1] else (mort[0] if mort else None)
    con.execute("CREATE OR REPLACE TEMP TABLE ls_kind (kind VARCHAR, creditor VARCHAR, "
                "attaches_to VARCHAR, restricted BOOLEAN)")  # fmt: skip
    con.executemany("INSERT INTO ls_kind VALUES (?, ?, ?, ?)",
                    [(k, a["creditor"], a["attaches_to"], k in restricted)
                     for k, a in sorted(attrs.items())])  # fmt: skip
    claim_events.build(con, lake, sources, "ls_ce")
    con.execute(JUDGMENT_SQL, {"run_id": rid, "as_of": day})


def _exists(con: duckdb.DuckDBPyConnection, name: str) -> bool:
    row = con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_name = ?", [name]
    ).fetchone()
    return bool(row and row[0])


def summary(con: duckdb.DuckDBPyConnection) -> dict[str, object]:
    by_status = dict(
        con.execute("SELECT status, count(*) FROM lien_status GROUP BY 1 ORDER BY 1").fetchall()
    )
    row = con.execute("SELECT count(*) FILTER (WHERE release_problem) FROM lien_status").fetchone()
    return {
        "lien_status_by_status": by_status,
        "lien_status_release_problems": row[0] if row else 0,
    }
