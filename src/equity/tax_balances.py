"""Tax balance history: the amount each delinquent-tax or tax-lien listing showed in each dated
snapshot of its source (successive builds of the same list), as printed.

A delinquent tax list is rebuilt on its refresh schedule (config/refresh.yaml) and each
rebuild replaces the last, so the lake holds only the latest amounts. `equity.refresh finish`
keeps a dated copy of every refresh under the source's `_snapshots/<date>/`:

  instrument.parquet + instrument_parcel.parquet   listing-mode sources (the whole tables)
  tax_balance.parquet                              any other source whose debt kind
                                                   (config/debt_kinds.yaml) is one of
                                                   TAX_KINDS: one slim row per open listing

`build` reads those copies and writes data/derived/tax_balances/ (git-ignored):

  tax_balance_history.parquet  one row per listing per snapshot date of its source:
      source_id, listing_key (the instrument uid), parcel_uid (its lowest linked parcel),
      snapshot_date, on_list, amount (principal_amount as printed in that snapshot; empty
      when not printed or not on the list), previous_snapshot_date, previous_amount (the
      source's snapshot just before, when the listing was on it) and amount_change (amount
      minus previous_amount, when both are printed). A listing that was on a snapshot and is
      missing from the next gets one row with on_list false on that next date; nothing says
      why it dropped (paid, redeemed, sold, or the list was cut).
  summary.json                  per source: snapshot dates, listings, changed amounts

Nothing is estimated: a balance between snapshots, interest or penalties accrued since, and
the reason an amount changed are not computed.

    uv run python -m equity.tax_balances build
    uv run python -m equity.tax_balances show --parcel 06037-2004002014
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import duckdb

from equity.config import _load

LAKE = Path("data") / "lake"
OUT = Path("data") / "derived" / "tax_balances"
SNAPSHOTS = "_snapshots"
TABLE = "tax_balance"
TAX_KINDS = ("tax_delinquency", "tax_lien")


def tax_sources(config_dir: Path | None = None) -> set[str]:
    """Source ids whose debt kind is one of TAX_KINDS."""
    kinds = (_load("debt_kinds.yaml", config_dir).get("sources") or {}).items()
    return {str(s) for s, k in kinds if k in TAX_KINDS}


# One row per open listing (not a release) of a lake source or a listing snapshot folder.
_OPEN = """
    SELECT i.source_id, i.instrument_uid AS listing_key, min(p.parcel_uid) AS parcel_uid,
           any_value(i.principal_amount) AS amount
    FROM {inst} i
    LEFT JOIN {lots} p USING (instrument_uid)
    WHERE i.superseded_at IS NULL AND i.doc_type <> 'RELEASE'
    GROUP BY i.source_id, i.instrument_uid"""


NO_LOTS = "(SELECT NULL::VARCHAR AS instrument_uid, NULL::VARCHAR AS parcel_uid WHERE false)"


def _read(files: list[Path]) -> str:
    paths = ", ".join(f"'{p.as_posix()}'" for p in files)
    return f"read_parquet([{paths}], union_by_name = true)" if files else NO_LOTS


def snapshot(src: Path, day: str) -> Path | None:
    """Write src/_snapshots/<day>/tax_balance.parquet from the source's current instrument
    tables (None when it has no instruments). Called by equity.refresh.finish."""
    inst = sorted((src / "instrument").glob("*.parquet"))
    if not inst:
        return None
    lots = sorted((src / "instrument_parcel").glob("*.parquet"))
    sql = _OPEN.format(inst=_read(inst), lots=_read(lots))
    dest = src / SNAPSHOTS / day / f"{TABLE}.parquet"
    dest.parent.mkdir(parents=True, exist_ok=True)
    duckdb.connect().execute(
        f"COPY ({sql}) TO '{dest.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)"
    )
    return dest


def _day_select(day_dir: Path) -> str | None:
    """The open listings of one snapshot folder, from its slim copy or its listing tables."""
    slim, inst = day_dir / f"{TABLE}.parquet", day_dir / "instrument.parquet"
    day = day_dir.name  # a YYYY-MM-DD folder written by equity.refresh.finish
    if slim.exists():
        sql = (f"SELECT source_id, listing_key, parcel_uid, amount "  # noqa: S608
               f"FROM read_parquet('{slim.as_posix()}')")  # fmt: skip
    elif inst.exists():
        lots = day_dir / "instrument_parcel.parquet"
        sql = _OPEN.format(inst=_read([inst]), lots=_read([lots] if lots.exists() else []))
    else:
        return None
    return f"SELECT DATE '{day}' AS snapshot_date, * FROM ({sql})"  # noqa: S608


HISTORY_SQL = """
WITH s AS (SELECT * FROM snaps),
days AS (
    SELECT source_id, snapshot_date,
           lag(snapshot_date) OVER (PARTITION BY source_id ORDER BY snapshot_date) AS prev_day
    FROM (SELECT DISTINCT source_id, snapshot_date FROM s)
),
on_list AS (
    SELECT s.source_id, s.listing_key, s.parcel_uid, s.snapshot_date, true AS on_list,
           CAST(s.amount AS DECIMAL(14,2)) AS amount, d.prev_day
    FROM s JOIN days d USING (source_id, snapshot_date)
),
dropped AS (
    SELECT p.source_id, p.listing_key, p.parcel_uid, d.snapshot_date, false AS on_list,
           CAST(NULL AS DECIMAL(14,2)) AS amount, d.prev_day
    FROM days d JOIN s p ON p.source_id = d.source_id AND p.snapshot_date = d.prev_day
    WHERE NOT EXISTS (SELECT 1 FROM s c WHERE c.source_id = d.source_id
                      AND c.snapshot_date = d.snapshot_date AND c.listing_key = p.listing_key)
),
rows AS (SELECT * FROM on_list UNION ALL SELECT * FROM dropped)
SELECT r.source_id, r.listing_key, r.parcel_uid, r.snapshot_date, r.on_list, r.amount,
       CASE WHEN prev.listing_key IS NOT NULL THEN r.prev_day END AS previous_snapshot_date,
       CAST(prev.amount AS DECIMAL(14,2)) AS previous_amount,
       CASE WHEN r.on_list THEN r.amount - CAST(prev.amount AS DECIMAL(14,2)) END
           AS amount_change
FROM rows r
LEFT JOIN s prev ON prev.source_id = r.source_id AND prev.snapshot_date = r.prev_day
                AND prev.listing_key = r.listing_key
ORDER BY r.source_id, r.listing_key, r.snapshot_date
"""


def build(lake: Path = LAKE, out: Path = OUT, sources: set[str] | None = None) -> dict[str, Any]:
    """Write tax_balance_history.parquet and summary.json from every tax source's snapshots."""
    wanted = tax_sources() if sources is None else sources
    parts: list[str] = []
    for src in sorted(p for p in lake.iterdir() if (p / SNAPSHOTS).is_dir()) if lake.exists() \
            else []:  # fmt: skip
        if src.name not in wanted:
            continue
        for day_dir in sorted(d for d in (src / SNAPSHOTS).iterdir() if d.is_dir()):
            sql = _day_select(day_dir)
            if sql:
                parts.append(sql)
    if not parts:
        return {"snapshots": 0, "sources": {}}
    con = duckdb.connect()
    con.execute("CREATE TABLE snaps AS " + " UNION ALL BY NAME ".join(parts))
    con.execute(f"CREATE TABLE tax_balance_history AS {HISTORY_SQL}")
    out.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY tax_balance_history TO '{(out / 'tax_balance_history').as_posix()}"
                f".parquet' (FORMAT PARQUET)")  # fmt: skip
    by_source: dict[str, Any] = {}
    for sid, days, first, last, listings, changed, dropped in con.execute("""
        SELECT source_id, count(DISTINCT snapshot_date), min(snapshot_date)::VARCHAR,
               max(snapshot_date)::VARCHAR, count(DISTINCT listing_key),
               count(*) FILTER (WHERE amount_change IS NOT NULL AND amount_change <> 0),
               count(*) FILTER (WHERE NOT on_list)
        FROM tax_balance_history GROUP BY 1 ORDER BY 1""").fetchall():  # fmt: skip
        by_source[sid] = {"snapshots": days, "first": first, "last": last,
                          "listings": listings, "amounts_changed": changed,
                          "dropped": dropped}  # fmt: skip
    row = con.execute("SELECT count(*) FROM snaps").fetchone()
    summary = {"snapshots": row[0] if row else 0, "sources": by_source}
    (out / "summary.json").write_text(json.dumps(summary, indent=1, sort_keys=True))
    return summary


def show(parcel_uid: str, out: Path = OUT) -> list[dict[str, Any]]:
    """A parcel's balance history, oldest snapshot first (empty when none is built)."""
    path = out / "tax_balance_history.parquet"
    if not path.exists():
        return []
    cur = duckdb.connect().execute(
        f"SELECT * FROM read_parquet('{path.as_posix()}') WHERE parcel_uid = ? "  # noqa: S608
        "ORDER BY source_id, listing_key, snapshot_date",
        [parcel_uid],
    )
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.tax_balances")
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--out", type=Path, default=OUT)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    sh = sub.add_parser("show")
    sh.add_argument("--parcel", required=True)
    args = ap.parse_args(argv)
    if args.cmd == "build":
        print(json.dumps(build(args.lake, args.out), indent=1, sort_keys=True))
    else:
        print(json.dumps(show(args.parcel, args.out), indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
