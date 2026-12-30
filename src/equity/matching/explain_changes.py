"""Why each debtor-property match was gained or lost since the stored run.

A match is one debtor on one debt, paired with one owner of one parcel, while the debt is open.
Every match only one of the two runs holds is put under exactly one cause, the first that fits:

  source_missing  its debt's source was not read by the other run, or its parcel has no owner at
                  all in the other run while a source of owners is missing or finished empty
                  (a parcel that is still owned, by someone else, was sold: owner_changed)
  record_gone     the source was read, but the other run has no such debtor on such a debt
  debt_closed     the debt is released or satisfied in one run and open in the other
  owner_changed   the owner no longer holds the parcel, or the owner row is newer than the last
                  run; also any change while the rules are the same (a name or address on
                  the owner's record or the debtor's changed)
  rule_changed    the debt and the owner are in both, and the matcher's code or the run's
                  source list differs

What a run must leave behind for this is written by `record`:

  <run>/run_debts.parquet     a 64-bit digest of each debtor on each debt, its source, and
                              whether it was released (uploaded: next week's run compares with it)
  summary.json "inputs"       debts per source, the newest owner row, a digest of the rules
  <derived>/_gate/<run>.parquet   a digest of each owner on each parcel, and of each parcel
                              (this machine only)

For a stored run from before these files, its claims.parquet gives the debts, and its rules count
as different. claims.parquet leaves lis pendens out: a stored match on a debt it lacks takes the
source this run gives that debt.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import duckdb

CAUSES = ("source_missing", "record_gone", "debt_closed", "owner_changed", "rule_changed")
RUN_DEBTS, CHANGES = "run_debts.parquet", "match_changes.parquet"
# Changing these does not change a match.
NOT_RULES = {"run_gate.py", "explain_changes.py", "changes.py", "__init__.py"}

MACROS = """
CREATE OR REPLACE TEMP MACRO pair_key(a, b) AS
    CAST(md5_number_lower(coalesce(a, '') || '|' || coalesce(b, '')) AS UBIGINT);
-- The debtor side of a lien on a parcel is its owner of the day, not a party of the record.
CREATE OR REPLACE TEMP MACRO debt_key(instrument, party) AS
    pair_key(instrument, CASE WHEN starts_with(party, 'owner-of:') THEN '' ELSE party END);
"""


def rules_digest(spec: object = None) -> str:
    """A digest of the matcher's code and the run's own settings (its STATES entry)."""
    h = hashlib.sha256()
    for path in sorted(Path(__file__).parent.glob("*.py")):
        if path.name not in NOT_RULES:
            h.update(path.name.encode() + b"\0" + path.read_bytes())
    h.update(json.dumps(spec, sort_keys=True, default=str).encode())
    return h.hexdigest()[:16]


def gate_file(out: Path) -> Path:
    return out.parent / "_gate" / f"{out.name}.parquet"


def record(con: duckdb.DuckDBPyConnection, out: Path) -> dict[str, Any]:
    """Write what the next run and the gate compare with, from the run's `debtors` and `owners`.
    Returns the summary's "inputs"."""
    con.execute(MACROS)
    con.execute(f"""
        COPY (SELECT debt_key(instrument_uid, party_id) AS k, min(source_id) AS source_id,
                     bool_or(released) AS released
              FROM debtors GROUP BY k ORDER BY source_id, k)
        TO '{(out / RUN_DEBTS).as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)""")  # noqa: S608
    owners = gate_file(out)
    owners.parent.mkdir(parents=True, exist_ok=True)
    con.execute(f"""
        COPY (SELECT DISTINCT pair_key(party_id, parcel_uid) AS k, pair_key(parcel_uid, NULL) AS p
              FROM owners)
        TO '{owners.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)""")  # noqa: S608
    newest = con.execute("SELECT max(owner_seen_on) FROM owners").fetchone()
    debts = con.execute(
        "SELECT source_id, count(DISTINCT instrument_uid) FROM debtors GROUP BY 1 ORDER BY 1"
    ).fetchall()
    return {
        "debts_by_source": {str(s): int(n) for s, n in debts},
        "owners_seen_on": str(newest[0]) if newest and newest[0] else None,
    }


def _debts(con: duckdb.DuckDBPyConnection, table: str, folder: Path) -> bool:
    """Load a run's debts as (k, source_id, released). False when it left none to read."""
    debts, claims = folder / RUN_DEBTS, folder / "claims.parquet"
    if debts.exists():
        con.execute(f"CREATE TEMP TABLE {table} AS SELECT * FROM '{debts.as_posix()}'")  # noqa: S608
        return True
    if not claims.exists():
        con.execute(f"CREATE TEMP TABLE {table} (k UBIGINT, source_id VARCHAR, released BOOLEAN)")
        return False
    con.execute(f"""
        CREATE TEMP TABLE {table} AS
        SELECT debt_key(claim_uid, party) AS k, min(source_id) AS source_id,
               bool_or(coalesce(released, false)) AS released
        FROM (SELECT claim_uid, source_id, released,
                     unnest(list_append(coalesce(debtor_party_ids, []), 'owner-of:')) AS party
              FROM '{claims.as_posix()}') GROUP BY 1""")  # noqa: S608
    return True


PAIRS_SQL = """
CREATE TEMP TABLE {tag}_pair AS
SELECT m.debtor_party_id, m.instrument_uid, m.owner_party_id, m.parcel_uid,
       min(m.rule_id) AS rule_id, bool_or(m.decision = 'auto') AS confirmed,
       max(m.owner_seen_on) AS owner_seen_on, any_value(d.source_id) AS source_id
FROM (SELECT * FROM (SELECT NULL::DATE AS owner_seen_on WHERE false)
      UNION ALL BY NAME SELECT * FROM '{file}') m
LEFT JOIN {tag}_debt d ON d.k = debt_key(m.instrument_uid, m.debtor_party_id)
WHERE NOT coalesce(d.released, false)
GROUP BY m.debtor_party_id, m.instrument_uid, m.owner_party_id, m.parcel_uid
"""
CHANGES_SQL = """
CREATE TEMP TABLE match_changes AS
WITH lost AS (
    SELECT o.* EXCLUDE (source_id), coalesce(o.source_id, d.source_id) AS source_id,
           d.k IS NOT NULL AS debt_there, coalesce(d.released, false) AS debt_closed,
           own.k IS NOT NULL OR o.owner_party_id IS NULL AS owner_there,
           NOT EXISTS (SELECT 1 FROM new_owner p WHERE p.p = pair_key(o.parcel_uid, NULL))
               AS parcel_gone
    FROM old_pair o
    LEFT JOIN new_debt d ON d.k = debt_key(o.instrument_uid, o.debtor_party_id)
    LEFT JOIN new_owner own ON own.k = pair_key(o.owner_party_id, o.parcel_uid)
    WHERE NOT EXISTS (SELECT 1 FROM new_pair n WHERE n.debtor_party_id = o.debtor_party_id
        AND n.instrument_uid = o.instrument_uid
        AND n.owner_party_id IS NOT DISTINCT FROM o.owner_party_id
        AND n.parcel_uid IS NOT DISTINCT FROM o.parcel_uid)
), gained AS (
    SELECT n.*, d.k IS NOT NULL AS debt_there, coalesce(d.released, false) AS debt_closed
    FROM new_pair n LEFT JOIN old_debt d ON d.k = debt_key(n.instrument_uid, n.debtor_party_id)
    WHERE NOT EXISTS (SELECT 1 FROM old_pair o WHERE o.debtor_party_id = n.debtor_party_id
        AND o.instrument_uid = n.instrument_uid
        AND o.owner_party_id IS NOT DISTINCT FROM n.owner_party_id
        AND o.parcel_uid IS NOT DISTINCT FROM n.parcel_uid)
)
SELECT 'lost' AS change,
       CASE WHEN NOT debt_there AND source_id NOT IN (SELECT unnest($sources::VARCHAR[]))
            THEN 'rule_changed'  -- the run was told to stop reading it
            WHEN NOT debt_there AND (source_id IN (SELECT unnest($missing::VARCHAR[]))
                 OR source_id NOT IN (SELECT source_id FROM new_debt)) THEN 'source_missing'
            WHEN NOT debt_there THEN 'record_gone'
            WHEN debt_closed THEN 'debt_closed'
            WHEN NOT owner_there AND parcel_gone AND $owners_missing THEN 'source_missing'
            WHEN NOT owner_there OR $same_rules THEN 'owner_changed'
            ELSE 'rule_changed' END AS cause,
       source_id, rule_id, confirmed, debtor_party_id, instrument_uid, owner_party_id, parcel_uid
FROM lost
UNION ALL
SELECT 'gained',
       CASE WHEN NOT debt_there AND source_id NOT IN (SELECT source_id FROM old_debt)
            THEN 'source_missing'  -- from the last run
            WHEN NOT debt_there THEN 'record_gone'  -- not in the last run: a new record
            WHEN debt_closed THEN 'debt_closed'  -- in the last run, open again now
            WHEN $same_rules OR owner_seen_on > $owners_seen_on::DATE THEN 'owner_changed'
            ELSE 'rule_changed' END,
       source_id, rule_id, confirmed, debtor_party_id, instrument_uid, owner_party_id, parcel_uid
FROM gained;
"""
COUNT_SQL = """
SELECT {by}, count(*) FILTER (WHERE side = 'old') AS o, count(*) FILTER (WHERE side = 'new') AS n
FROM (SELECT 'old' AS side, * FROM old_pair UNION ALL BY NAME SELECT 'new' AS side, * FROM new_pair)
GROUP BY 1 HAVING o > 0 OR n > 0 ORDER BY 1
"""


def compare(
    old: Path,
    new: Path,
    *,
    sources: list[str],
    missing: list[str],
    owners_missing: bool,
) -> dict[str, Any]:
    """Compare the run in `new` with the stored one in `old`; writes new/match_changes.parquet
    (record ids, no names) and returns counts only."""
    was = json.loads((old / "summary.json").read_text())
    now = json.loads((new / "summary.json").read_text())
    con = duckdb.connect()
    con.execute(MACROS)
    had_debts = _debts(con, "old_debt", old)
    _debts(con, "new_debt", new)
    con.execute(f"CREATE TEMP VIEW new_owner AS SELECT k, p FROM '{gate_file(new).as_posix()}'")  # noqa: S608
    for tag, folder in (("old", old), ("new", new)):
        con.execute(PAIRS_SQL.format(tag=tag, file=(folder / "matches.parquet").as_posix()))
    if not (old / RUN_DEBTS).exists():  # claims.parquet: no lis pendens
        con.execute("""
            UPDATE old_pair o SET source_id = d.source_id FROM new_debt d
            WHERE o.source_id IS NULL AND d.k = debt_key(o.instrument_uid, o.debtor_party_id)""")
    rules = was.get("rules_digest")
    same_rules = rules is not None and rules == now.get("rules_digest")
    con.execute(CHANGES_SQL, {
        "sources": sources, "missing": missing, "owners_missing": owners_missing,
        "same_rules": same_rules,
        "owners_seen_on": was.get("inputs", {}).get("owners_seen_on")})  # fmt: skip
    target = (new / CHANGES).as_posix()
    con.execute(f"COPY (SELECT * FROM match_changes ORDER BY ALL) TO '{target}' "  # noqa: S608
                "(FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip

    def one(sql: str) -> int:
        row = con.execute(sql).fetchone()
        return int(row[0]) if row else 0

    def by(col: str) -> dict[str, list[int]]:
        return {str(k): [o, n] for k, o, n in con.execute(COUNT_SQL.format(by=col)).fetchall()}

    causes: dict[str, dict[str, int]] = {c: dict.fromkeys(CAUSES, 0) for c in ("lost", "gained")}
    for change, cause, n in con.execute(
        "SELECT change, cause, count(*) FROM match_changes GROUP BY ALL").fetchall():  # fmt: skip
        causes[change][cause] = n
    result: dict[str, Any] = {
        "matches": [one("SELECT count(*) FROM old_pair"), one("SELECT count(*) FROM new_pair")],
        "confirmed": [one("SELECT count(*) FROM old_pair WHERE confirmed"),
                      one("SELECT count(*) FROM new_pair WHERE confirmed")],
        "same_rules": same_rules,
        "last_run_debts_known": had_debts,
        **causes,
        "by_source": by("coalesce(source_id, 'unknown')"),
        "by_rule": by("rule_id"),
        # By the debt's source when the debt is gone; an owner source's losses apart.
        "lost_with_source": dict(con.execute(
            "SELECT coalesce(source_id, 'unknown'), count(*) FROM match_changes c"
            " WHERE change = 'lost' AND cause = 'source_missing' AND NOT EXISTS (SELECT 1"
            "  FROM new_debt d WHERE d.k = debt_key(c.instrument_uid, c.debtor_party_id))"
            " GROUP BY 1 ORDER BY 1"
        ).fetchall()),
        "lost_with_owners": one("""
            SELECT count(*) FROM match_changes c WHERE change = 'lost'
              AND cause = 'source_missing' AND EXISTS (SELECT 1 FROM new_debt d
              WHERE d.k = debt_key(c.instrument_uid, c.debtor_party_id))"""),
        "regraded": one("""
            SELECT count(*) FROM old_pair o JOIN new_pair n
              ON n.debtor_party_id = o.debtor_party_id AND n.instrument_uid = o.instrument_uid
             AND n.owner_party_id IS NOT DISTINCT FROM o.owner_party_id
             AND n.parcel_uid IS NOT DISTINCT FROM o.parcel_uid
            WHERE n.confirmed <> o.confirmed"""),
    }  # fmt: skip
    con.close()
    return result
