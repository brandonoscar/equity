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

A person's rows are appended by equity.match_review (append_rows): its evidence names the pair
(instrument_uid, parcel_uid, as on a rule's row) and an action, 'decide' or 'undo' (absent:
decide). No row is ever changed after it is written: a person's later row on the same pair
supersedes the earlier one, and an undo row ('undoes': the decision_id it withdraws, the same
level, and superseded_at = its own decided_at, since it carries no decision of its own) takes a
decision back. person_in_force reads the person's decision in force on each pair from that.

The stored log (derived/<run>/ in the lake bucket) outlives the machines that run the match:

    uv run python -m equity.matching.decisions join --run OH   # stored rows into the local log
    uv run python -m equity.matching.decisions save --run OH   # ...then store the joined log

A weekly run joins before matching, so this run's rows are added to the log and not to an empty
one, and again before it uploads, for what a person saved meanwhile. A person who recorded
decisions on their own machine saves them. A stored log that cannot be read stops the run: going
on would store a log without it.
"""

from __future__ import annotations

import argparse
import os
import re
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import duckdb

from equity.lake_sync import DEFAULT_URL, Store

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

# The decision in force on each pair a person has decided, in a log table: the person's latest
# 'decide' row on the pair (by decided_at) that no undo row withdraws. A pair whose every
# decision was undone has none. Needs PAIR_MACRO.
PERSON_SQL = """
CREATE OR REPLACE TEMP VIEW md_person_in_force AS
WITH p AS (
    SELECT *, md_pair(left_id, right_kind, right_id, evidence) AS pair,
           coalesce(evidence->>'action', 'decide') AS action
    FROM {log} WHERE decided_by NOT LIKE 'rule:%'
), undone AS (
    SELECT evidence->>'undoes' AS decision_id FROM p
    WHERE action = 'undo' AND evidence->>'undoes' IS NOT NULL
)
SELECT * EXCLUDE (action) FROM p
WHERE action = 'decide' AND superseded_at IS NULL
  AND decision_id NOT IN (SELECT decision_id FROM undone)
QUALIFY row_number() OVER (PARTITION BY pair ORDER BY decided_at DESC, decision_id DESC) = 1
"""

# The log's columns in the match_decision shape (V0025), for a log that does not exist yet.
LOG_COLUMNS = {
    "decision_id": "VARCHAR", "left_kind": "VARCHAR", "left_id": "VARCHAR",
    "right_kind": "VARCHAR", "right_id": "VARCHAR", "level": "VARCHAR", "evidence": "JSON",
    "decided_by": "VARCHAR", "decided_at": "TIMESTAMPTZ", "reason": "VARCHAR",
    "superseded_at": "TIMESTAMPTZ",
}  # fmt: skip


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
    # A decision an earlier run dropped and this one makes again is in force again.
    con.execute("UPDATE md_log SET superseded_at = NULL WHERE superseded_at IS NOT NULL AND "
                "decided_by LIKE 'rule:%' AND decision_id IN "
                "(SELECT decision_id FROM match_decision)")  # fmt: skip
    con.execute("INSERT INTO md_log SELECT * FROM match_decision "
                "WHERE decision_id NOT IN (SELECT decision_id FROM md_log)")  # fmt: skip
    out.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY (SELECT * FROM md_log ORDER BY decided_at, decision_id) "  # noqa: S608
                f"TO '{path.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip
    person_in_force(con, "md_log")
    person = con.execute("""
        SELECT count(DISTINCT r.decision_id) FROM match_decision r JOIN md_person_in_force p
          ON p.pair = md_pair(r.left_id, r.right_kind, r.right_id, r.evidence)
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


def person_in_force(con: duckdb.DuckDBPyConnection, log: str) -> None:
    """Create md_person_in_force over the log table `log` (PERSON_SQL)."""
    con.execute(PAIR_MACRO)
    con.execute(PERSON_SQL.format(log=log))


def read_log(con: duckdb.DuckDBPyConnection, out: Path, table: str = "md_log") -> bool:
    """Load the log in `out` into the temp table `table` (empty, in the log's shape, when
    there is no log yet). Returns whether a log file existed."""
    path = out / LOG
    if path.exists():
        con.execute(f"CREATE OR REPLACE TEMP TABLE {table} AS "  # noqa: S608
                    "SELECT * FROM read_parquet(?)", [path.as_posix()])  # fmt: skip
        return True
    cols = ", ".join(f"{c} {t}" for c, t in LOG_COLUMNS.items())
    con.execute(f"CREATE OR REPLACE TEMP TABLE {table} ({cols})")
    return False


def append_rows(out: Path, rows: Iterable[dict[str, Any]]) -> int:
    """Append a person's rows (dicts with the LOG_COLUMNS keys, evidence as JSON text) to the
    log in `out`, written as append_log writes it (sorted by decided_at, decision_id). Rows
    already in the log are copied unchanged; a rule's decided_by and a decision_id the log
    already holds are refused. The file is replaced in one rename, never left half written.
    Returns the rows appended."""
    new = list(rows)
    if not new:
        return 0
    for r in new:
        if set(r) != set(LOG_COLUMNS):
            raise ValueError(f"a log row needs exactly the columns {sorted(LOG_COLUMNS)}")
        if str(r["decided_by"]).startswith("rule:") or not str(r["decided_by"]).strip():
            raise ValueError("a person's row needs a decided_by that is not 'rule:...'")
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    read_log(con, out)
    ids = [str(r["decision_id"]) for r in new]
    held = con.execute("SELECT count(*) FROM md_log WHERE decision_id IN "
                       "(SELECT unnest(?::VARCHAR[]))", [ids]).fetchone()  # fmt: skip
    if len(set(ids)) != len(ids) or (held and held[0]):
        raise ValueError("decision_id already in the log")
    cols = list(LOG_COLUMNS)
    con.executemany(f"INSERT INTO md_log ({', '.join(cols)}) "  # noqa: S608
                    f"VALUES ({', '.join('?' for _ in cols)})",
                    [[r[c] for c in cols] for r in new])  # fmt: skip
    out.mkdir(parents=True, exist_ok=True)
    path, tmp = out / LOG, out / (LOG + ".tmp")
    con.execute(f"COPY (SELECT * FROM md_log ORDER BY decided_at, decision_id) "  # noqa: S608
                f"TO '{tmp.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip
    con.close()
    os.replace(tmp, path)
    return len(new)


def join_log(store: Store, run: str, out: Path) -> int:
    """Add the stored log's rows that the log in `out` lacks to it, and return how many. A row
    both hold stays as it is here: this machine's run is the later one. No stored log (a run's
    first time) adds nothing; one that is there and cannot be read raises."""
    if not re.fullmatch(r"[a-z0-9_-]+", run):
        raise ValueError(f"bad run name {run!r}")
    if LOG not in store.list_dir(f"derived/{run}/")[0]:
        return 0
    out.mkdir(parents=True, exist_ok=True)
    path, tmp = out / LOG, out / (LOG + ".tmp")
    with tempfile.TemporaryDirectory() as d:
        stored = Path(d) / LOG
        stored.write_bytes(store.download(f"derived/{run}/{LOG}"))
        con = duckdb.connect()
        con.execute("SET TimeZone = 'UTC'")
        read_log(con, out)
        cols = ", ".join(LOG_COLUMNS)
        added = con.execute(f"INSERT INTO md_log ({cols}) SELECT {cols} FROM read_parquet(?) "  # noqa: S608
                            "WHERE decision_id NOT IN (SELECT decision_id FROM md_log)",
                            [stored.as_posix()]).fetchone()  # fmt: skip
        con.execute(f"COPY (SELECT * FROM md_log ORDER BY decided_at, decision_id) "  # noqa: S608
                    f"TO '{tmp.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip
        con.close()
    os.replace(tmp, path)
    return int(added[0]) if added else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.matching.decisions")
    ap.add_argument("cmd", choices=("join", "save"))
    ap.add_argument("--run", required=True, help="a match run, e.g. OH")
    ap.add_argument("--derived", type=Path, default=Path("data/derived"))
    args = ap.parse_args(argv)
    run = str(args.run).lower()
    out = args.derived / run
    store = Store(base_url=os.environ.get("SUPABASE_STORAGE_URL", DEFAULT_URL),
                  key=os.environ.get("SUPABASE_SECRET_KEY") or None)  # fmt: skip
    added = join_log(store, run, out)
    print(f"{run}: {added} stored decisions added to the local log")
    if args.cmd == "save":
        if not (out / LOG).exists():
            print(f"{run}: no decision log to store")
            return 1
        store.upload(f"derived/{run}/{LOG}", out / LOG)
        print(f"{run}: log stored")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
