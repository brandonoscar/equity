"""The match decision log: every debtor-owner link a run's rules made, at a level.

One row per row of `matches` (debtor party, its instrument, owner party, parcel), in the
`match_decision` shape (V0025):

  left        the debtor party ('party', debtor_party_id)
  right       the owner party ('party', owner_party_id), or the parcel ('parcel', parcel_uid)
              when the rule matched a lot no source names an owner for
  level       'confirmed' for a rule decision 'auto' (merged and totalled), 'likely' for
              'review' (shown and ranked, never totalled). Nothing here writes 'possible'
              (name only) or 'rejected': those are a person's, or wait on the project owner.
  evidence    the instrument, parcel, rule, key, owner basis and corroborating kinds
  decided_by  'rule:<rule_id>@<MATCH_RULE_VERSION>'
  decided_at  the run's as_of: the latest recording or entry date among its debts (runs are
              repeatable, so no clock time is stored)
  reason      'corroborated: <kinds>' when independent review rules lifted the pair to auto

decision_id is a digest of left, right, level, decided_by, instrument and parcel, so the same
decision in a later run has the same id.

The log (match_decision_log.parquet in the run folder) is append-only: a run adds the
decisions whose id it does not hold yet, and stamps superseded_at (this run's as_of) on a
rule's earlier decision for the same debtor, instrument, owner and parcel when this run decided
it otherwise (or no longer made it). A person's decision (decided_by not 'rule:...') is never
superseded by a rule, and a rule decision on a pair a person has decided is still logged, not
applied over it. Nothing is deleted. The counts returned describe the log, not what this run
changed, so running the same inputs again reports the same.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

MATCH_RULE_VERSION = "1"
TABLES = ["match_decision"]
LOG = "match_decision_log.parquet"

SQL = """
CREATE OR REPLACE TEMP TABLE match_decision AS
WITH m AS (
    SELECT debtor_party_id, instrument_uid, owner_party_id, parcel_uid, rule_id, decision,
           key, owner_basis, corroborated_by,
           CASE WHEN owner_party_id IS NOT NULL THEN 'party' ELSE 'parcel' END AS right_kind,
           coalesce(owner_party_id, parcel_uid) AS right_id,
           CASE decision WHEN 'auto' THEN 'confirmed' WHEN 'review' THEN 'likely' END AS level,
           'rule:' || rule_id || '@' || $version AS decided_by
    FROM matches
    WHERE debtor_party_id IS NOT NULL AND coalesce(owner_party_id, parcel_uid) IS NOT NULL
)
SELECT substr(sha256(concat_ws('|', 'party', debtor_party_id, right_kind, right_id, level,
                               decided_by, coalesce(instrument_uid, ''),
                               coalesce(parcel_uid, ''))), 1, 32) AS decision_id,
       'party' AS left_kind, debtor_party_id AS left_id, right_kind, right_id, level,
       to_json({instrument_uid: instrument_uid, parcel_uid: parcel_uid, rule_id: rule_id,
                key: key, owner_basis: owner_basis,
                corroborated_by: corroborated_by}) AS evidence,
       decided_by, CAST($as_of AS TIMESTAMPTZ) AS decided_at,
       CASE WHEN len(corroborated_by) > 0
            THEN 'corroborated: ' || array_to_string(corroborated_by, ', ') END AS reason,
       CAST(NULL AS TIMESTAMPTZ) AS superseded_at
FROM m
WHERE level IS NOT NULL
"""

# The pair a decision is about: debtor, owner side, instrument and parcel.
PAIR_MACRO = """
CREATE OR REPLACE MACRO md_pair(left_id, right_kind, right_id, evidence) AS concat_ws('|',
    left_id, right_kind, right_id, coalesce(evidence->>'instrument_uid', ''),
    coalesce(evidence->>'parcel_uid', ''))
"""


def as_of(con: duckdb.DuckDBPyConnection) -> str:
    """The run's as_of date: the latest recording or entry date among its debts."""
    row = con.execute("SELECT max(recorded_on) FROM debtors").fetchone()
    return str(row[0]) if row and row[0] is not None else "1970-01-01"


def build(con: duckdb.DuckDBPyConnection) -> None:
    """Build `match_decision` from `matches` (after resolve.match, and the corroboration
    step, have run)."""
    cols = {c[0] for c in con.execute("DESCRIBE matches").fetchall()}
    if "owner_basis" not in cols:
        con.execute("ALTER TABLE matches ADD COLUMN owner_basis VARCHAR")
    if "corroborated_by" not in cols:
        con.execute("ALTER TABLE matches ADD COLUMN corroborated_by VARCHAR[]")
    con.execute(SQL, {"version": MATCH_RULE_VERSION, "as_of": as_of(con)})


def append_log(con: duckdb.DuckDBPyConnection, out: Path) -> dict[str, int]:
    """Append this run's `match_decision` rows to the log in `out` and supersede a rule's
    earlier decisions this run did not repeat. Returns counts of the log."""
    path = out / LOG
    if path.exists():
        con.execute(f"CREATE OR REPLACE TEMP TABLE md_log AS "  # noqa: S608
                    f"SELECT * FROM read_parquet('{path.as_posix()}')")  # fmt: skip
    else:
        con.execute("CREATE OR REPLACE TEMP TABLE md_log AS "
                    "SELECT * FROM match_decision LIMIT 0")  # fmt: skip
    con.execute(
        """
        UPDATE md_log SET superseded_at = CAST($as_of AS TIMESTAMPTZ)
        WHERE superseded_at IS NULL AND decided_by LIKE 'rule:%'
          AND decision_id NOT IN (SELECT decision_id FROM match_decision)
    """,
        {"as_of": as_of(con)},
    )
    con.execute("INSERT INTO md_log SELECT * FROM match_decision "
                "WHERE decision_id NOT IN (SELECT decision_id FROM md_log)")  # fmt: skip
    out.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY (SELECT * FROM md_log ORDER BY decided_at, decision_id) "  # noqa: S608
                f"TO '{path.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip
    con.execute(PAIR_MACRO)
    person = con.execute("""
        SELECT count(DISTINCT r.decision_id) FROM match_decision r JOIN md_log p
          ON md_pair(p.left_id, p.right_kind, p.right_id, p.evidence)
             = md_pair(r.left_id, r.right_kind, r.right_id, r.evidence)
        WHERE p.superseded_at IS NULL AND p.decided_by NOT LIKE 'rule:%'
    """).fetchone()
    counts = con.execute(
        "SELECT (SELECT count(*) FROM match_decision), count(*), "
        "count(*) FILTER (WHERE superseded_at IS NOT NULL) FROM md_log"
    ).fetchone()
    assert counts is not None
    return {
        "this_run": int(counts[0]),
        "log_rows": int(counts[1]),
        "log_superseded": int(counts[2]),
        "under_person_decision": int(person[0]) if person else 0,
    }
