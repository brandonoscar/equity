"""Read the mentions table (equity.mentions) a few blocks at a time, from local files or
straight from object storage, without downloading the whole thing.

    uv run python -m equity.remote_lookup --out data/mentions --build v1 --value "ACME LLC"
    uv run python -m equity.remote_lookup --out data/mentions --build v1 --record oh.noble...:42
    uv run python -m equity.remote_lookup --probe-range            # does storage serve byte ranges?

A lookup computes the key's hash group (the same `hash(key) % 256` the build used, via DuckDB,
so the two always agree), reads that group's `_map.json`, keeps only the blocks whose
[min, max] span the key, and downloads only those block Parquet files. One point lookup reads
one or two ~20k-row blocks — a few hundred KB — so it stays well under the 20 MB target.

This module reads only. It never writes to shared storage.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import duckdb

from equity.mentions import GROUPS, ORDERS, register_macros

DEFAULT_URL = "https://xxdygfwpeijrrpggqpbi.supabase.co/storage/v1"
BUCKET = "lake"


@dataclass
class Fetched:
    """One lookup's answer plus what it cost."""

    rows: list[dict[str, object]]
    bytes_read: int
    blocks_read: int
    seconds: float


class Blocks:
    """Where the mentions blocks live. Subclasses read a file whole or a byte range; both count
    bytes read so a lookup can report its cost."""

    def read(self, rel: str) -> bytes:
        raise NotImplementedError

    def exists(self, rel: str) -> bool:
        raise NotImplementedError


@dataclass
class LocalBlocks(Blocks):
    root: Path

    def read(self, rel: str) -> bytes:
        return (self.root / rel).read_bytes()

    def exists(self, rel: str) -> bool:
        return (self.root / rel).exists()


@dataclass
class StoreBlocks(Blocks):
    """Mentions blocks under a prefix in a Supabase storage bucket. Reads over plain HTTPS; in
    the cloud session the proxy injects the key, so no credential is needed here. The whole-file
    GET is all a block read needs; `read_range` is for the byte-range capability probe."""

    prefix: str
    base_url: str = DEFAULT_URL
    bucket: str = BUCKET

    def _url(self, rel: str) -> str:
        return f"{self.base_url}/object/{self.bucket}/{self.prefix.rstrip('/')}/{rel}"

    def read(self, rel: str) -> bytes:
        with urllib.request.urlopen(self._url(rel), timeout=600) as resp:  # noqa: S310
            data: bytes = resp.read()
            return data

    def exists(self, rel: str) -> bool:
        req = urllib.request.Request(self._url(rel), method="HEAD")  # noqa: S310
        try:
            with urllib.request.urlopen(req, timeout=60):  # noqa: S310
                return True
        except urllib.error.HTTPError:
            return False

    def read_range(self, rel: str, start: int, end: int) -> tuple[int, bytes]:
        """GET bytes [start, end]. Returns the HTTP status (206 means the range was honoured,
        200 means the server ignored it and sent the whole file) and the body."""
        req = urllib.request.Request(self._url(rel), headers={"Range": f"bytes={start}-{end}"})  # noqa: S310
        with urllib.request.urlopen(req, timeout=120) as resp:  # noqa: S310
            return resp.status, resp.read()


def _con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    register_macros(con)
    return con


def group_of(con: duckdb.DuckDBPyConnection, key: str) -> int:
    """The hash group a key falls in — the same expression equity.mentions used to write it."""
    row = con.execute(f"SELECT (hash(?) % {GROUPS})::INTEGER", [key]).fetchone()
    return int(row[0]) if row else 0


def normalize(con: duckdb.DuckDBPyConnection, kind: str, raw: str) -> str:
    """Turn a raw query into the value_key the table is sorted by, by kind."""
    if kind in ("name", "business"):
        expr = "name_key(?)"
    elif kind == "address":
        expr = "addr_key(?, NULL)"  # caller may pass 'street|zip' already; else street only
        row = con.execute(
            "SELECT CASE WHEN ? LIKE '%|%' THEN ? ELSE addr_key(?, NULL) END", [raw, raw, raw]
        ).fetchone()
        return str(row[0]) if row and row[0] is not None else ""
    else:  # parcel, document, case
        expr = "ident_key(?)" if kind != "parcel" else "?"
    row = con.execute(f"SELECT {expr}", [raw]).fetchone()
    return str(row[0]) if row and row[0] is not None else raw


def lookup(
    blocks: Blocks,
    build: str,
    order: str,
    key: str,
    *,
    con: duckdb.DuckDBPyConnection | None = None,
    prefix: bool = False,
    limit: int | None = None,
) -> Fetched:
    """Read every mention whose sort key equals `key` (or starts with it, when prefix), in the
    given sort order, touching only the blocks the group map says could hold it."""
    if order not in ORDERS:
        raise ValueError(f"unknown order {order!r}")
    con = con or _con()
    t0 = time.perf_counter()
    grp = group_of(con, key)
    rel_map = f"{build}/{order}/{grp:03d}/_map.json"
    if not blocks.exists(rel_map):
        return Fetched([], 0, 0, time.perf_counter() - t0)
    raw = blocks.read(rel_map)
    read_bytes = len(raw)
    mp = json.loads(raw)
    hi = key + "\uffff" if prefix else key
    want = [b for b in mp["blocks"] if b["min"] <= hi and b["max"] >= key]
    rows: list[dict[str, object]] = []
    for b in want:
        data = blocks.read(f"{build}/{order}/{grp:03d}/{b['block']}.parquet")
        read_bytes += len(data)
        with tempfile.NamedTemporaryFile(suffix=".parquet") as fh:
            fh.write(data)
            fh.flush()
            keycol = mp["key"]
            cmp = f"{keycol} LIKE ? || '%'" if prefix else f"{keycol} = ?"
            sql = (
                f"SELECT value, value_key, kind, role, record, party, source, "  # noqa: S608
                f"CAST(date AS VARCHAR) AS date, n_records FROM read_parquet('{fh.name}') "
                f"WHERE {cmp}"
            )
            for r in con.execute(sql, [key]).fetchall():
                rows.append(
                    dict(
                        zip(
                            (
                                "value",
                                "value_key",
                                "kind",
                                "role",
                                "record",
                                "party",
                                "source",
                                "date",
                                "n_records",
                            ),
                            r,
                            strict=True,
                        )
                    )
                )
            if limit and len(rows) >= limit:
                break
    return Fetched(rows[:limit] if limit else rows, read_bytes, len(want), time.perf_counter() - t0)


def load_manifest(blocks: Blocks, build: str) -> dict[str, object] | None:
    """The build's manifest (sources, coverage), or None if this build is not present here."""
    rel = f"{build}/_manifest.json"
    if not blocks.exists(rel):
        return None
    data: dict[str, object] = json.loads(blocks.read(rel))
    return data


def _coverage_note(cover: dict[str, object]) -> str:
    states_raw = cover.get("states") or []
    per = cover.get("per_source") or {}
    states = [str(s) for s in states_raw] if isinstance(states_raw, list) else []
    spans: list[str] = []
    if isinstance(per, dict):
        for d in per.values():
            if isinstance(d, dict):
                for field in ("date_min", "date_max"):
                    v = d.get(field)
                    if isinstance(v, str):
                        spans.append(v)
    n_sources = len(per) if isinstance(per, dict) else 0
    span = f" data dated {min(spans)}..{max(spans)}" if spans else ""
    return (
        f"This build covers {n_sources} sources in states {', '.join(states) or '(none)'};"
        f"{span}. A value outside these sources is NOT in this build: 'no match' here means "
        f"'not collected here', not 'does not exist'. The covered sources are listed under "
        f"'coverage'."
    )


def answer(
    blocks: Blocks,
    build: str,
    kind: str,
    raw: str,
    *,
    con: duckdb.DuckDBPyConnection | None = None,
    limit: int = 50,
) -> dict[str, object]:
    """Answer one query straight from storage and say what the build covers, so a caller can
    tell 'nothing found' from 'this build does not cover that'. `kind` is name, business,
    address, parcel, document or case."""
    con = con or _con()
    manifest = load_manifest(blocks, build)
    if manifest is None:
        return {"build": build, "present": False, "note": f"build {build!r} not found here"}
    cover = manifest.get("coverage") or {}
    assert isinstance(cover, dict)
    order = "address" if kind == "address" else "value"
    key = normalize(con, kind, raw)
    res = lookup(blocks, build, order, key, con=con, limit=limit)
    hit_sources = sorted({str(r["source"]) for r in res.rows})
    return {
        "build": build,
        "present": True,
        "query": {"kind": kind, "raw": raw, "key": key},
        "found": len(res.rows),
        "hit_sources": hit_sources,
        "rows": res.rows,
        "bytes_read": res.bytes_read,
        "mb": round(res.bytes_read / 1e6, 3),
        "seconds": round(res.seconds, 4),
        "coverage": cover,
        "note": _coverage_note(cover),
    }


def probe_range(store: StoreBlocks, build: str) -> dict[str, object]:
    """Check whether storage serves byte ranges (HTTP 206), by asking for the first 16 bytes of
    any block in the build. Answers the piece's 'does R2 support reading part of a file'."""
    for grp in range(GROUPS):
        rel = f"{build}/value/{grp:03d}/0000.parquet"
        if store.exists(rel):
            try:
                status, body = store.read_range(rel, 0, 15)
            except urllib.error.HTTPError as exc:
                return {"tested": rel, "range_supported": False, "http": exc.code}
            return {
                "tested": rel,
                "range_supported": status == 206,
                "http": status,
                "bytes_returned": len(body),
            }
    return {"tested": None, "range_supported": None, "note": "no block found to test"}


def _blocks(args: argparse.Namespace) -> Blocks:
    if args.store_prefix:
        return StoreBlocks(prefix=args.store_prefix, base_url=args.base_url)
    return LocalBlocks(root=Path(args.out))


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="equity.remote_lookup")
    ap.add_argument("--out", default="data/mentions", help="local mentions root")
    ap.add_argument("--store-prefix", help="storage prefix instead of local (e.g. mentions)")
    ap.add_argument("--base-url", default=DEFAULT_URL)
    ap.add_argument("--build", default="v1")
    ap.add_argument("--value")
    ap.add_argument("--address")
    ap.add_argument("--record")
    ap.add_argument("--parcel")
    ap.add_argument("--case")
    ap.add_argument("--document")
    ap.add_argument("--kind", default="name", help="how to normalise --value")
    ap.add_argument("--prefix", action="store_true")
    ap.add_argument("--probe-range", action="store_true")
    ap.add_argument(
        "--answer",
        action="store_true",
        help="answer from storage and report what the build covers (name/address/parcel/case)",
    )
    args = ap.parse_args(argv)
    if args.probe_range:
        store = args.store_prefix and StoreBlocks(prefix=args.store_prefix, base_url=args.base_url)
        if not store:
            print("--probe-range needs --store-prefix", file=sys.stderr)
            return 2
        print(json.dumps(probe_range(store, args.build), indent=2))
        return 0
    con = _con()
    if args.answer:
        picks = {
            "parcel": args.parcel,
            "case": args.case,
            "document": args.document,
            "address": args.address,
        }
        kind, raw = next(((k, v) for k, v in picks.items() if v is not None), (None, None))
        if raw is None and args.value is not None:
            kind, raw = args.kind, args.value
        if raw is None or kind is None:
            print(
                "--answer needs --value, --address, --parcel, --case or --document", file=sys.stderr
            )
            return 2
        print(json.dumps(answer(_blocks(args), args.build, kind, raw, con=con), indent=2))
        return 0
    if args.record is not None:
        res = lookup(_blocks(args), args.build, "record", args.record, con=con, prefix=args.prefix)
    elif args.address is not None:
        key = normalize(con, "address", args.address)
        res = lookup(_blocks(args), args.build, "address", key, con=con, prefix=args.prefix)
    elif args.value is not None:
        key = normalize(con, args.kind, args.value)
        res = lookup(_blocks(args), args.build, "value", key, con=con, prefix=args.prefix)
    else:
        print("give --value, --address or --record", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "blocks_read": res.blocks_read,
                "bytes_read": res.bytes_read,
                "mb": round(res.bytes_read / 1e6, 3),
                "seconds": round(res.seconds, 4),
                "n": len(res.rows),
                "rows": res.rows[:50],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
