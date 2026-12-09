"""Run an adapter for real: fetch, keep the raw bytes, normalize, bulk-load.

    uv run python -m equity.ingest ar.statewide.parcels --partition county_fips=013
    uv run python -m equity.ingest ar.statewide.parcels --all     # whole state

(--db defaults to data/equity.duckdb, --raw to data/raw.)

Raw responses are written to data/raw/<source_id>/<fetch_id>.gz before normalization, so any
fact can be re-derived from the exact bytes it came from. data/ is git-ignored.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from collections.abc import Callable, Iterator
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb

from equity.adapters.base import Adapter, Fetched, FetchRequest
from equity.adapters.rows import fetch_id, fetch_log_row
from equity.schema.bulk import load_bulk
from equity.schema.clock import Clock, system_clock
from equity.schema.load import LoadStats, load_rows
from equity.schema.migrate import connect, migrate

# Provenance first so every fact's references exist when it lands.
LOAD_ORDER = ("source", "fetch_log", "source_record", "address")


def store_raw(fetched: Fetched, raw_dir: Path) -> Path:
    folder = raw_dir / fetched.source_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{fetch_id(fetched)}.gz"
    with gzip.open(path, "wb") as fh:
        fh.write(fetched.content)
    meta = {"request": fetched.request, "retrieved_at": fetched.retrieved_at.isoformat(),
            "http_status": fetched.http_status, "content_type": fetched.content_type}  # fmt: skip
    (folder / f"{fetch_id(fetched)}.json").write_text(json.dumps(meta, sort_keys=True))
    return path


def load_fetched(
    con: duckdb.DuckDBPyConnection, adapter: Adapter, fetched: Fetched, raw_path: Path, clock: Clock
) -> LoadStats:
    stats = LoadStats()
    load_rows(con, "source", [dict(adapter.source_row())], clock, stats)
    log = fetch_log_row(fetched, type(adapter).__name__, adapter.adapter_version, str(raw_path))
    load_rows(con, "fetch_log", [dict(log.row)], clock, stats)
    by_table: dict[str, list[dict[str, Any]]] = {}
    for item in adapter.normalize(fetched):
        by_table.setdefault(item.table, []).append(dict(item.row))
    for table, derive in (("title_vesting", title_vesting), ("value_estimate", value_estimate)):
        rows = list(derive(by_table))
        if rows:
            by_table.setdefault(table, []).extend(rows)
    ordered = [t for t in LOAD_ORDER if t in by_table] + sorted(
        t for t in by_table if t not in LOAD_ORDER
    )
    for table in ordered:
        load_bulk(con, table, by_table[table], clock, stats)
    return stats


PROVENANCE = ("source_record_id", "source_id", "jurisdiction", "record_key", "source_uri",
              "retrieved_at", "content_sha256")  # fmt: skip


def title_vesting(by_table: dict[str, list[dict[str, Any]]]) -> Iterator[dict[str, Any]]:
    """title_vesting rows from the owner names of a fetch's owner_snapshot rows: the form of
    ownership (names.vesting_form) and share (names.stated_share) the owner string states,
    valid_from the roll's observed_on (the date the roll showed it, not when it began). Only
    owners whose string states a form or a share get a row; a share not stated is NULL."""
    from equity.matching.names import stated_share, vesting_form

    names = {p["party_id"]: p.get("raw_name") for p in by_table.get("party", [])}
    seen: set[tuple[Any, ...]] = set()
    for snap in by_table.get("owner_snapshot", []):
        raw = names.get(snap.get("party_id"))
        key = (snap.get("parcel_uid"), snap.get("party_id"), snap.get("observed_on"))
        if not raw or key[2] is None or key in seen:
            continue
        seen.add(key)
        form, share = vesting_form(raw), stated_share(raw)
        if form == "unknown" and share is None:
            continue
        yield {"parcel_uid": snap["parcel_uid"], "party_id": snap["party_id"],
               "tenancy_form": form, "share_pct": share, "share_stated": share is not None,
               "vesting_raw": raw, "valid_from": snap["observed_on"], "valid_to": None,
               **{k: snap[k] for k in PROVENANCE}}  # fmt: skip


def _day(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def value_estimate(by_table: dict[str, list[dict[str, Any]]]) -> Iterator[dict[str, Any]]:
    """value_estimate rows, as the source gives them (provider = the source): each
    parcel_assessment's appraised_total (basis appraised) and assessed_value (assessed) as of
    its valid_from, the source's valuation date; and each DEED's stated price (sale_price, as
    of its recording) when the fetch names exactly one lot for it. Nominal prices stay: the
    run drops them (rules.yaml nominal_consideration_max). A valuation date after retrieval
    is left out; of two values with the same parcel, basis, source and date the first kept is
    the assessment row loaded first, or the deed with the lowest instrument_uid."""
    out: dict[tuple[Any, ...], dict[str, Any]] = {}

    def add(parcel: Any, basis: str, as_of: Any, value: Any, prov: dict[str, Any]) -> None:
        day = _day(as_of)
        if not parcel or day is None or value is None or Decimal(str(value)) < 0:
            return
        retrieved = _day(prov.get("retrieved_at"))
        if retrieved is not None and day > retrieved:
            return
        key = (parcel, basis, prov["source_id"], day)
        out.setdefault(key, {"parcel_uid": parcel, "basis": basis, "provider": prov["source_id"],
                             "as_of": day, "value": value,
                             **{k: prov[k] for k in PROVENANCE}})  # fmt: skip

    for a in by_table.get("parcel_assessment", []):
        add(a.get("parcel_uid"), "appraised", a.get("valid_from"), a.get("appraised_total"), a)
        add(a.get("parcel_uid"), "assessed", a.get("valid_from"), a.get("assessed_value"), a)
    lots: dict[str, set[str]] = {}
    for link in by_table.get("instrument_parcel", []):
        lots.setdefault(link["instrument_uid"], set()).add(link["parcel_uid"])
    deeds = sorted((i for i in by_table.get("instrument", [])
                    if i.get("doc_type") == "DEED" and i.get("consideration")),
                   key=lambda i: str(i["instrument_uid"]))  # fmt: skip
    for d in deeds:
        lot = lots.get(d["instrument_uid"], set())
        if len(lot) == 1 and Decimal(str(d["consideration"])) > 0:
            add(next(iter(lot)), "sale_price", d.get("recorded_on"), d["consideration"], d)
    yield from out.values()


def partitions(adapter: Adapter) -> Iterator[dict[str, str]]:
    plan: Callable[[], Iterator[dict[str, str]]] | None = getattr(adapter, "partitions", None)
    if plan is None:
        yield {}
        return
    yield from plan()


def run(
    adapter: Adapter,
    db_path: str,
    raw_dir: Path,
    requests: list[dict[str, str]],
    clock: Clock = system_clock,
    log: Callable[[str], None] = print,
) -> LoadStats:
    con = connect(db_path)
    migrate(con, clock)
    total = LoadStats()
    for params in requests:
        fetched = adapter.fetch(FetchRequest(params))
        raw = store_raw(fetched, raw_dir)
        stats = load_fetched(con, adapter, fetched, raw, clock)
        total.inserted += stats.inserted
        total.unchanged += stats.unchanged
        total.superseded += stats.superseded
        for t, n in stats.by_table.items():
            total.by_table[t] = total.by_table.get(t, 0) + n
        log(f"{adapter.source_id} {params}: +{stats.inserted} new, {stats.unchanged} unchanged, "
            f"{stats.superseded} superseded")  # fmt: skip
    con.close()
    return total


def main(argv: list[str]) -> int:
    from equity.adapters.registry import by_source_id

    ap = argparse.ArgumentParser(prog="equity.ingest")
    ap.add_argument("source_id")
    ap.add_argument("--db", default="data/equity.duckdb")
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--partition", action="append", default=[],
                    help="key=value request params (repeatable), e.g. county_fips=013")  # fmt: skip
    ap.add_argument("--all", action="store_true", help="every partition the adapter plans")
    args = ap.parse_args(argv)
    adapter = by_source_id(args.source_id)()
    if args.all:
        requests = list(partitions(adapter))
    else:
        requests = [dict(p.split("=", 1) for p in args.partition)]
    Path(args.db).parent.mkdir(parents=True, exist_ok=True)
    stats = run(adapter, args.db, Path(args.raw), requests)
    print(json.dumps({"inserted": stats.inserted, "unchanged": stats.unchanged,
                      "superseded": stats.superseded, "rows_by_table": stats.by_table},
                     indent=2, sort_keys=True))  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
