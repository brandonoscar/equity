"""Registry role history: the role holders (officer, member, manager, director, registered
agent...) that an earlier snapshot of a business registry listed and its latest snapshot does
not, each with the last date a snapshot listed it.

A registry build replaces the last one, so the lake holds only the latest roles. `snapshot`
keeps a dated copy of a registry's roles after a build, under the source's
`_snapshots/<date>/` (the day the copy is made, UTC):

  business_role.parquet   the source's current business_role rows
  role_party.parquet      the current party rows of their holders

`equity.refresh finish` makes it for a registry source (REGISTRY_SOURCES) that has a refresh
rule; registries are refreshed by hand (config/refresh.yaml), so after a hand rebuild run
`snapshot` yourself. `lake` then reads every snapshot of each registry and, when there are
two or more, writes (rule `registry_history.last_seen` v1):

  data/lake/<source>/business_role/role_history.parquet
      for each role (sos_id, party_id, role) some snapshot listed and the latest snapshot
      does not: its business_role row from the last snapshot that listed it, as that snapshot
      had it, with valid_to = the day that snapshot's row was read from the registry
      (retrieved_at, UTC), unless the row already had a valid_to. valid_from stays the
      registry's (the formation date, business_registry convention).
  data/lake/<source>/party/role_history.parquet
      the holders' party rows from the same snapshots, for holders the latest snapshot does
      not list in any role (so their names still resolve).

valid_to here is the last day the registry was seen listing the role: the role may have ended
any time between that day and the next snapshot, and nothing says why it is no longer listed
(a resignation, a removal, a replacement, an annual report that named someone else, or the
registry no longer printing the role). With one snapshot of a source nothing is derived.
party_id is a function of the source, entity id, role and cleaned name
(business_registry.BusinessRegistryAdapter), so the same holder has the same id in every
snapshot; a holder whose printed name changed is a different party.

    uv run python -m equity.registry_history snapshot co.sos.business ct.sos.business
    uv run python -m equity.registry_history lake [--source co.sos.business]
    uv run python -m equity.registry_history status
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

import duckdb

LAKE = Path("data") / "lake"
SNAPSHOTS = "_snapshots"
ROLES = "business_role.parquet"
PARTIES = "role_party.parquet"
LAKE_FILE = "role_history.parquet"
RULE_ID = "registry_history.last_seen"
RULE_VERSION = "1"
LOADER = ("row_id", "fact_hash", "ingested_at", "superseded_at")


@cache
def registry_sources() -> frozenset[str]:
    """The state business registries: config/business/*.yaml and the DC register."""
    from equity.adapters.business_registry import all_registry_adapters
    from equity.adapters.dc_business import DCBusiness

    return frozenset({c.source_id for c in all_registry_adapters()} | {DCBusiness.source_id})


def _parts(src: Path, table: str) -> list[Path]:
    """A source table's Parquet parts, this module's own output left out."""
    return sorted(p for p in (src / table).glob("*.parquet") if p.name != LAKE_FILE)


def _read(files: list[Path]) -> str:
    paths = ", ".join(f"'{p.as_posix()}'" for p in files)
    return f"read_parquet([{paths}], union_by_name = true)"


def snapshot(src: Path, day: str) -> Path | None:
    """Write src/_snapshots/<day>/business_role.parquet and role_party.parquet from the
    source's current rows (None when it has no business_role rows)."""
    roles = _parts(src, "business_role")
    if not roles:
        return None
    dest = src / SNAPSHOTS / day
    dest.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    try:
        con.execute(f"CREATE TABLE r AS SELECT * FROM {_read(roles)} "  # noqa: S608
                    "WHERE superseded_at IS NULL")  # fmt: skip
        con.execute(f"COPY r TO '{(dest / ROLES).as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)")
        parties = _parts(src, "party")
        query = (f"SELECT * FROM {_read(parties)} WHERE superseded_at IS NULL "  # noqa: S608
                 "AND party_id IN (SELECT party_id FROM r)" if parties
                 else "SELECT NULL::VARCHAR AS party_id WHERE false")  # fmt: skip
        con.execute(f"COPY ({query}) TO '{(dest / PARTIES).as_posix()}' "
                    "(FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip
    finally:
        con.close()
    return dest / ROLES


def snapshot_days(src: Path) -> list[str]:
    """The snapshot dates (YYYY-MM-DD folders) that hold a role copy, oldest first."""
    snaps = src / SNAPSHOTS
    if not snaps.is_dir():
        return []
    return sorted(d.name for d in snaps.iterdir() if d.is_dir() and (d / ROLES).exists())


def _union(src: Path, days: list[str], name: str) -> str:
    parts = [f"SELECT DATE '{d}' AS snapshot_date, * FROM "  # noqa: S608
             f"read_parquet('{(src / SNAPSHOTS / d / name).as_posix()}')"
             for d in days if (src / SNAPSHOTS / d / name).exists()]  # fmt: skip
    return " UNION ALL BY NAME ".join(parts)


# The last snapshot row of each role the latest snapshot no longer lists.
GONE_SQL = """
CREATE TABLE gone AS
SELECT * FROM (
    SELECT *, max(snapshot_date) OVER (PARTITION BY sos_id, party_id, role) AS last_day
    FROM snap_roles
)
WHERE last_day < (SELECT max(snapshot_date) FROM snap_roles) AND snapshot_date = last_day
QUALIFY row_number() OVER (PARTITION BY sos_id, party_id, role
                           ORDER BY valid_from DESC, retrieved_at DESC, row_id) = 1
"""


def history_rows(src: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(business_role rows, party rows) for the roles the latest snapshot no longer lists;
    both empty with fewer than two snapshots. Loader columns are left out."""
    days = snapshot_days(src)
    if len(days) < 2:
        return [], []
    con = duckdb.connect()
    try:
        con.execute("SET TimeZone = 'UTC'")
        con.execute(f"CREATE TABLE snap_roles AS {_union(src, days, ROLES)}")
        con.execute(GONE_SQL)
        drop = ", ".join(("snapshot_date", "last_day", *LOADER))
        roles = _dicts(con, f"""
            SELECT * EXCLUDE ({drop}) REPLACE (
                coalesce(valid_to, CAST(retrieved_at AS DATE)) AS valid_to)
            FROM gone ORDER BY sos_id, party_id, role""")  # noqa: S608  # fmt: skip
        party_sql = _union(src, days, PARTIES)
        parties: list[dict[str, Any]] = []
        if party_sql and roles:
            con.execute(f"CREATE TABLE snap_parties AS {party_sql}")
            parties = _dicts(con, f"""
                SELECT * EXCLUDE (snapshot_date, {", ".join(LOADER)}) FROM (
                    SELECT p.* FROM snap_parties p
                    JOIN (SELECT DISTINCT party_id, snapshot_date FROM gone) g
                      USING (party_id, snapshot_date)
                    WHERE p.party_id NOT IN (SELECT party_id FROM snap_roles
                        WHERE snapshot_date = (SELECT max(snapshot_date) FROM snap_roles))
                    QUALIFY row_number() OVER (PARTITION BY p.party_id
                                               ORDER BY p.snapshot_date DESC, p.row_id) = 1)
                ORDER BY party_id""")  # noqa: S608  # fmt: skip
    finally:
        con.close()
    return roles, parties


def _dicts(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict[str, Any]]:
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description or []]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def write(table: str, rows: list[dict[str, Any]], out: Path) -> int:
    """Check the rows against the schema (an in-memory migrated database; the loader adds
    row_id and fact_hash) and write one zstd Parquet file, replacing an earlier run's; no rows:
    no file. ingested_at is the latest retrieved_at of the rows, so a re-run on the same
    snapshots writes the same file."""
    from equity.schema.bulk import load_bulk
    from equity.schema.clock import fixed_clock
    from equity.schema.migrate import migrate

    if not rows:
        out.unlink(missing_ok=True)
        return 0
    at: datetime = max(r["retrieved_at"] for r in rows).astimezone(UTC)
    con = duckdb.connect()
    try:
        migrate(con, fixed_clock(at))
        load_bulk(con, table, rows, fixed_clock(at))
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".parquet.tmp")
        con.execute(f"COPY (SELECT * FROM {table} ORDER BY row_id) "  # noqa: S608
                    f"TO '{tmp.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip
        tmp.replace(out)
        n = con.execute(f"SELECT count(*) FROM {table}").fetchone()  # noqa: S608
    finally:
        con.close()
    return int(n[0]) if n else 0


def write_lake(src: Path) -> dict[str, int]:
    """Write (or remove) the source's role_history.parquet files from its snapshots."""
    roles, parties = history_rows(src)
    return {
        "snapshots": len(snapshot_days(src)),
        "roles_last_seen": write("business_role", roles, src / "business_role" / LAKE_FILE),
        "parties": write("party", parties, src / "party" / LAKE_FILE),
    }


def run(lake: Path = LAKE, only: list[str] | None = None,
        log: Any = print) -> dict[str, dict[str, int]]:  # fmt: skip
    """write_lake for every registry source with role snapshots (or the ones named)."""
    out: dict[str, dict[str, int]] = {}
    ids = only or sorted(s for s in registry_sources() if snapshot_days(lake / s))
    for sid in ids:
        res = write_lake(lake / sid)
        out[sid] = res
        if res["snapshots"] < 2:
            log(f"{sid}: {res['snapshots']} snapshot(s), nothing derived")
        else:
            log(f"{sid}: {res['snapshots']} snapshots, {res['roles_last_seen']} roles not on "
                f"the latest, {res['parties']} holder rows")  # fmt: skip
    return out


def status(lake: Path = LAKE) -> dict[str, Any]:
    """Per registry source: snapshot dates and rows in its role_history file."""
    out: dict[str, Any] = {}
    for sid in sorted(registry_sources()):
        src = lake / sid
        days = snapshot_days(src)
        if not days:
            continue
        f = src / "business_role" / LAKE_FILE
        sql = f"SELECT count(*) FROM read_parquet('{f.as_posix()}')"  # noqa: S608
        row = duckdb.connect().execute(sql).fetchone() if f.exists() else None
        out[sid] = {"snapshots": days, "roles_last_seen": int(row[0]) if row else 0}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.registry_history")
    ap.add_argument("--lake", type=Path, default=LAKE)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sn = sub.add_parser("snapshot", help="keep today's copy of registries' roles")
    sn.add_argument("source_ids", nargs="+")
    sn.add_argument("--day", help="YYYY-MM-DD (default: today, UTC)")
    lk = sub.add_parser("lake", help="write role_history.parquet from the snapshots")
    lk.add_argument("--source", action="append", help="a source_id (repeatable)")
    sub.add_parser("status")
    args = ap.parse_args(argv)
    if args.cmd == "snapshot":
        day = args.day or datetime.now(UTC).date().isoformat()
        for sid in args.source_ids:
            if sid not in registry_sources():
                print(f"{sid}: not a business registry source", file=sys.stderr)
                continue
            path = snapshot(args.lake / sid, day)
            print(f"{sid}: " + (f"wrote {path.parent}" if path else "no business_role rows"))
        return 0
    if args.cmd == "lake":
        run(args.lake, args.source)
        return 0
    print(json.dumps(status(args.lake), indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
