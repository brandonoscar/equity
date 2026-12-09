"""The purchase and return ledger: what was bid, bought, spent and recovered (audit H5,
docs/ledger_schema_proposal.md). Exact sums only, no estimates.

    uv run python -m equity.ledger import bid bids.csv
    uv run python -m equity.ledger import acquisition acquisitions.csv
    uv run python -m equity.ledger import cost costs.csv
    uv run python -m equity.ledger import recovery recoveries.csv
    uv run python -m equity.ledger returns [--today 2026-12-31]

(--db defaults to data/private/ledger.duckdb, git-ignored with the rest of data/.)

A CSV's header names the table's columns (any order; entered_at is set on import). Rows are
never updated: a correction is a new row with replaces_id set to the row it replaces. A row
whose id is already in the ledger with the same values is skipped, so a file can be imported
again; the same id with other values is refused. One file is one transaction: a bad row
loads nothing.

Costs and recoveries follow their acquisition through corrections: one entered against an
acquisition that was later replaced counts toward the replacement.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb

from equity.schema.clock import Clock, system_clock
from equity.schema.migrate import apply, discover_in
from equity.schema.migrate import connect as _connect

PACKAGE = "equity.ledger.migrations"
DEFAULT_DB = Path("data/private/ledger.duckdb")
TABLES = {"bid": "bid_id", "acquisition": "acquisition_id", "cost": "cost_id",
          "recovery": "recovery_id"}  # fmt: skip


class LedgerError(ValueError):
    pass


def connect(
    path: str | Path = ":memory:", clock: Clock = system_clock
) -> duckdb.DuckDBPyConnection:
    """Open the ledger and apply its migrations."""
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = _connect(str(path))
    apply(con, clock, discover_in(PACKAGE))
    return con


def _columns(con: duckdb.DuckDBPyConnection, table: str) -> dict[str, bool]:
    """column -> required (NOT NULL), entered_at left out."""
    rows = con.execute(
        "SELECT column_name, is_nullable FROM information_schema.columns "
        "WHERE table_name = ? ORDER BY ordinal_position", [table]).fetchall()  # fmt: skip
    return {str(c): n == "NO" for c, n in rows if c != "entered_at"}


def _same(a: Any, b: Any) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, Decimal | int | float) or isinstance(b, Decimal | int | float):
        return Decimal(str(a)) == Decimal(str(b))
    return str(a) == str(b)


def import_csv(con: duckdb.DuckDBPyConnection, table: str, path: Path,
               clock: Clock = system_clock) -> dict[str, int]:  # fmt: skip
    """Load one CSV into `table`. Returns {'inserted': n, 'skipped': n}."""
    if table not in TABLES:
        raise LedgerError(f"unknown table {table!r}; one of {sorted(TABLES)}")
    key = TABLES[table]
    cols = _columns(con, table)
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        header = [h.strip() for h in reader.fieldnames or []]
        unknown = sorted(set(header) - set(cols))
        missing = sorted(c for c, req in cols.items() if req and c not in header)
        if unknown or missing:
            raise LedgerError(f"{path.name}: unknown columns {unknown}, missing {missing}")
        rows = [{h.strip(): (v.strip() or None) if isinstance(v, str) else v
                 for h, v in r.items()} for r in reader]  # fmt: skip
    now = clock()
    inserted = skipped = 0
    con.execute("BEGIN TRANSACTION")
    try:
        for n, row in enumerate(rows, 2):
            have = con.execute(f"SELECT {', '.join(header)} FROM {table} WHERE {key} = ?",  # noqa: S608
                               [row.get(key)]).fetchone()  # fmt: skip
            if have is not None:
                if all(_same(a, row.get(h)) for h, a in zip(header, have, strict=True)):
                    skipped += 1
                    continue
                raise LedgerError(
                    f"{path.name} line {n}: {key} {row.get(key)!r} is already "
                    "in the ledger with other values; add a row with replaces_id"
                )
            names = [*header, "entered_at"]
            marks = ", ".join("?" for _ in names)
            try:
                con.execute(f"INSERT INTO {table} ({', '.join(names)}) VALUES ({marks})",  # noqa: S608
                            [*(row.get(h) for h in header), now])  # fmt: skip
            except duckdb.Error as exc:
                raise LedgerError(f"{path.name} line {n}: {exc}") from exc
            inserted += 1
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return {"inserted": inserted, "skipped": skipped}


# Each acquisition id (current or replaced) -> its current version, by following replaces_id.
RETURNS_SQL = """
WITH RECURSIVE chain(acquisition_id, current_id) AS (
    SELECT acquisition_id, acquisition_id FROM current_acquisition
    UNION ALL
    SELECT a.replaces_id, c.current_id
    FROM chain c JOIN acquisition a ON a.acquisition_id = c.acquisition_id
    WHERE a.replaces_id IS NOT NULL
), spent AS (
    SELECT ch.current_id, sum(x.amount) AS total FROM current_cost x
    JOIN chain ch ON ch.acquisition_id = x.acquisition_id GROUP BY ch.current_id
), got AS (
    SELECT ch.current_id, sum(x.amount) AS total FROM current_recovery x
    JOIN chain ch ON ch.acquisition_id = x.acquisition_id GROUP BY ch.current_id
)
SELECT a.acquisition_id, a.claim_uid, a.status, a.acquired_on, a.closed_on,
       a.price_paid, coalesce(s.total, 0) AS cost_total, coalesce(g.total, 0) AS recovered,
       coalesce(g.total, 0) - a.price_paid - coalesce(s.total, 0) AS net,
       date_diff('day', a.acquired_on, coalesce(a.closed_on, ?::DATE)) AS days_held,
       CASE WHEN a.face_amount > 0
            THEN CAST(round(coalesce(g.total, 0) / a.face_amount, 4) AS DECIMAL(9,4))
            END AS recovered_share_of_face
FROM current_acquisition a
LEFT JOIN spent s ON s.current_id = a.acquisition_id
LEFT JOIN got g ON g.current_id = a.acquisition_id
ORDER BY a.acquired_on, a.acquisition_id
"""


def returns(con: duckdb.DuckDBPyConnection, today: date) -> list[dict[str, Any]]:
    """Per current acquisition: price paid, costs, recovered, net, days held (to closed_on,
    or to `today` while open) and recovered as a share of face amount."""
    cur = con.execute(RETURNS_SQL, [today])
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]


def _json(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, date | datetime):
        return value.isoformat()
    return value


def main(argv: list[str], clock: Clock = system_clock,
         out: Callable[[str], None] = print) -> int:  # fmt: skip
    ap = argparse.ArgumentParser(prog="equity.ledger")
    ap.add_argument("--db", default=str(DEFAULT_DB))
    sub = ap.add_subparsers(dest="cmd", required=True)
    imp = sub.add_parser("import", help="load a CSV into one ledger table")
    imp.add_argument("table", choices=sorted(TABLES))
    imp.add_argument("csv", type=Path)
    ret = sub.add_parser("returns", help="paid, spent and recovered per acquisition")
    ret.add_argument("--today", type=date.fromisoformat, default=None)
    args = ap.parse_args(argv)
    con = connect(args.db, clock)
    try:
        if args.cmd == "import":
            out(json.dumps(import_csv(con, args.table, args.csv, clock)))
        else:
            today = args.today or clock().date()
            for row in returns(con, today):
                out(json.dumps({k: _json(v) for k, v in row.items()}))
    except LedgerError as exc:
        print(f"equity.ledger: {exc}", file=sys.stderr)
        return 1
    finally:
        con.close()
    return 0
