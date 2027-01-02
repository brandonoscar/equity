"""A packed copy of what the matcher reads, from the Supabase lake into a private Cloudflare R2
bucket. Supabase bills every download; R2 does not, so after one copy a match can be run again
and again at no download cost.

    python -m equity.match_store size                     what a copy would read (downloads nothing)
    python -m equity.match_store copy --bucket BUCKET     make the copy, or go on with a stopped one
    python -m equity.match_store check --bucket BUCKET    compare the copy with its row counts

The copy holds, for every source the match runs read (resolve.state_sources), the tables and
COLUMNS the matcher reads, as lake/<source>/<table>/pack-NNNNN.parquet: the lake's own layout, so
the matcher reads it unchanged. Thousands of small files become a few. manifest/<source>.json says
which stored files went in and how many rows each side has; it is written last, so a source without
one is not finished.

- What is read: of a file over WHOLE_BYTES only the columns copied, by HTTP range requests. Most
  of a stored file is hashes and provenance nobody matches on.
- Cost: every byte Supabase sends is counted, retries and listings included, and the count is kept
  in the bucket (SPENT), so a copy continued on another machine goes on with it. A request that
  would pass --cap-usd is not made: the copy stops (exit 3).
- Stopping: run it again. A source whose stored files have not changed is not read twice, nor is
  a finished big table of one that was under way (partial/<source>.json).
- Rows: each table's packs must have the rows, and the values, of the files they replace, and the
  bucket must hold the bytes sent, before the source counts as copied.
- Privacy: Social Security numbers and birth dates are cut from the text copied
  (equity.privacy.strip_private), whatever the lake holds. No column for either is copied.

Nothing in Supabase is changed. The bucket must exist: none is created or deleted. Access to R2 as
in equity.r2_store: an API token, in CLOUDFLARE_API_TOKEN or injected by a proxy, with the account
from --account or CLOUDFLARE_ACCOUNT_ID.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import http.client
import json
import os
import re
import shutil
import struct
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import duckdb

from equity.lake_sync import BUNDLE, COUNTS, DEFAULT_URL, Body, Store
from equity.privacy import _KEY, _KEYS, _MAYBE, NAME_COLUMNS, NO_NAME, strip_private
from equity.r2_store import R2Store

USD_PER_GB = 0.09  # Supabase's price for a downloaded GB (10^9 bytes)
CAP_USD = 19.0
WHOLE_BYTES = 200_000  # a smaller file is read whole: one request instead of three
TAIL_BYTES = 65_536  # the first read of a bigger file: its footer, and usually all of it
GAP_BYTES = 49_152  # unread bytes between two columns that are cheaper read than skipped
BATCH_FILES = 1_000
BATCH_BYTES = 300_000_000  # of stored files in one pack, so a pack stays under R2's 300 MB
SOURCES_AT_ONCE = 12
# Requests in flight: what the weekly match uses. 64, each on a new connection, made the shared
# bucket answer 500 once.
FILES_AT_ONCE = 48
NOTE_FILES, NOTE_BYTES = 500, 50_000_000  # a table this big is not read again after a stop
PACKS_AT_ONCE = 3
MEMORY = "2GB"
R2_SECONDS = 0.26  # between two requests to R2's REST API, which takes 1,200 in 5 minutes
LAKE = "lake/"
MANIFEST = "manifest/"
PARTIAL = "partial/"  # the finished big tables of a source still being copied
SPENT = "spent.json"

# Every column a match run reads, by table (tests/test_match_store.py compares this with the
# matcher's own code). A column not listed is not copied.
COLUMNS: dict[str, tuple[str, ...]] = {
    "address": ("address_id", "line1", "city", "state", "zip5"),
    "party": ("party_id", "raw_name", "party_kind", "org_name_norm", "address_id", "source_id"),
    "instrument": ("row_id", "instrument_uid", "source_id", "jurisdiction", "instrument_number",
                   "book", "page", "doc_type", "doc_type_raw", "recorded_on", "executed_on",
                   "maturity_date",
                   "principal_amount", "consideration", "legal_desc_raw"),
    "instrument_party": ("instrument_uid", "party_id", "role"),
    "instrument_ref": ("row_id", "source_id", "from_uid", "to_uid", "ref_type"),
    "instrument_parcel": ("instrument_uid", "parcel_uid", "method"),
    "instrument_case": ("row_id", "instrument_uid", "instrument_source_id", "case_uid",
                        "recorded_on"),
    "owner_snapshot": ("parcel_uid", "party_id", "source_id", "observed_on"),
    "parcel": ("parcel_uid", "situs_address_id", "source_id", "land_use_code"),
    "parcel_assessment": ("parcel_uid", "tax_year", "appraised_total", "assessed_value",
                          "homestead", "source_id"),
    "parcel_link": ("from_parcel_uid", "to_parcel_uid", "link_type"),
    "title_vesting": ("parcel_uid", "party_id", "share_pct", "share_stated", "valid_from"),
    "business": ("sos_id", "name", "status", "jurisdiction", "formed_on",
                 "principal_address_id"),
    "business_role": ("sos_id", "party_id", "role", "title", "valid_from", "valid_to"),
    "party_identifier": ("party_id", "sos_id", "id_type", "id_value", "issuer"),
    "court_case": ("case_uid", "source_id", "jurisdiction", "court_id", "case_number_norm",
                   "case_type", "nature_of_suit", "filed_on", "closed_on"),
    "case_party": ("case_uid", "party_id", "role"),
    "docket_entry": ("case_uid", "entry_date", "text", "source_id", "jurisdiction"),
    "judgment": ("row_id", "judgment_uid", "case_uid", "source_id", "jurisdiction", "entered_on",
                 "principal", "judgment_type", "lien_instrument_uid"),
    "judgment_detail": ("judgment_uid", "entry_method", "court_level", "service_method",
                        "served_on", "defendant_appeared", "defendant_represented"),
    "judgment_event": ("row_id", "source_id", "judgment_uid", "event", "event_date", "amount"),
    "judgment_obligor": ("judgment_uid", "party_id", "source_id"),
    "judgment_lien_filing": ("row_id", "source_id", "judgment_uid", "county_fips", "venue",
                             "filing_kind", "filed_on", "instrument_uid"),
    "claim_holder": ("claim_uid", "holder_party_id", "attorney_party_id", "held_from", "via",
                     "via_uid"),
    "clock_event": ("row_id", "source_id", "judgment_uid", "event", "event_date"),
    "record_coverage": ("county_fips", "record_class", "covered_from", "covered_to", "complete"),
}  # fmt: skip
# What a match reads besides, of the sources whose court marks a case closed
# (equity.matching.claim_events.closed_case_sources).
CLOSED_CASE_COLUMNS: dict[str, tuple[str, ...]] = {
    "court_case": ("row_id", "status"),
    "case_party": ("source_id",),
    "claim_holder": ("source_id",),
    "judgment_obligor": ("role",),
    "data_issue": ("row_id", "source_id", "issue_code", "detail"),
}
ALWAYS = ("superseded_at",)  # on every table: whether a later row replaced this one


class OverCapError(RuntimeError):
    """The next request could pass the most this copy may spend."""


class ChangedError(RuntimeError):
    """A stored file is not the one that was listed."""


class Bucket(Protocol):
    def upload(self, key: str, data: bytes | Path) -> None: ...
    def download(self, key: str) -> bytes: ...
    def list_all(self, prefix: str) -> dict[str, tuple[int, str]]: ...


@dataclass
class Meter:
    """Bytes received from Supabase, against the most this copy may receive. A request first
    reserves what it asks for, so requests in flight together cannot pass the cap."""

    cap: int
    spent: int = 0
    _reserved: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def reserve(self, n: int) -> None:
        with self._lock:
            if self.spent + self._reserved + n > self.cap:
                raise OverCapError(f"{self.spent:,} bytes received; {n:,} more could pass the cap"
                                   f" of {self.cap:,}")  # fmt: skip
            self._reserved += n

    def received(self, n: int) -> None:
        with self._lock:
            self.spent += n

    def release(self, n: int) -> None:
        with self._lock:
            self._reserved -= n


Reply = tuple[int, str, bytes]  # status, eTag, body


class Wire:
    """HTTPS with one open connection per thread: most of the lake's files are so small that a
    new connection for each takes longer than the file. Every byte read is counted, also those of
    a reply that is cut off."""

    def __init__(self, meter: Meter) -> None:
        self.meter = meter
        self._local = threading.local()

    def _connection(self, host: str) -> http.client.HTTPSConnection:
        con: http.client.HTTPSConnection | None = getattr(self._local, "con", None)
        if con is None:
            from equity.lake_sync import _tls

            proxy = urllib.parse.urlsplit(urllib.request.getproxies().get("https") or "")
            if proxy.hostname:
                con = http.client.HTTPSConnection(
                    proxy.hostname, proxy.port, timeout=120, context=_tls()
                )
                con.set_tunnel(host, 443)
            else:
                con = http.client.HTTPSConnection(host, timeout=120, context=_tls())
            self._local.con = con
        return con

    def __call__(self, method: str, url: str, data: bytes | None, headers: dict[str, str]) -> Reply:
        parts = urllib.parse.urlsplit(url)
        con = self._connection(parts.netloc)
        try:
            con.request(method, parts.path, body=data, headers=headers)
            resp = con.getresponse()
            body = bytearray()
            while chunk := resp.read(1 << 20):
                self.meter.received(len(chunk))
                body += chunk
            wanted = resp.headers.get("Content-Length")
            if wanted is not None and len(body) != int(wanted):
                raise http.client.IncompleteRead(bytes(body))
        except BaseException:
            con.close()
            self._local.con = None
            raise
        return resp.status, (resp.headers.get("ETag") or "").strip('"'), bytes(body)


@dataclass
class Lake:
    """The Supabase lake, read through the meter. Nothing here can write."""

    meter: Meter
    wire: Callable[[str, str, bytes | None, dict[str, str]], Reply]
    base_url: str = DEFAULT_URL
    bucket: str = "lake"
    key: str | None = None
    retries: int = 5
    sleep: Callable[[float], None] = time.sleep

    def _call(self, method: str, url: str, data: bytes | None, headers: dict[str, str],
              room: int) -> Reply:  # fmt: skip
        if self.key:
            headers = {**headers, "apikey": self.key, "Authorization": f"Bearer {self.key}"}
        for attempt in range(self.retries + 1):
            self.meter.reserve(room)
            try:
                status, tag, body = self.wire(method, url, data, headers)
                if status in (200, 206):
                    return status, tag, body
                error: Exception = urllib.error.HTTPError(url, status, "storage", None, None)  # type: ignore[arg-type]
                if status in (400, 401, 403, 404, 416):
                    raise error
            except (OSError, http.client.HTTPException) as exc:
                if isinstance(exc, urllib.error.HTTPError) and exc.code != 429 and exc.code < 500:
                    raise
                error = exc
            finally:
                self.meter.release(room)
            if attempt == self.retries:
                raise error
            self.sleep(2**attempt)
        raise AssertionError("unreachable")  # pragma: no cover

    def get(self, key: str, size: int, tag: str, start: int = 0, end: int | None = None) -> bytes:
        """Bytes start..end of a stored file that is still `size` long and has this eTag."""
        end = size if end is None else end
        part = (start, end) != (0, size)
        headers = {"Range": f"bytes={start}-{end - 1}"} if part else {}
        url = f"{self.base_url}/object/{self.bucket}/{urllib.parse.quote(key, safe='/')}"
        status, now, body = self._call("GET", url, None, headers, end - start)
        if part and status == 200 and len(body) == size:  # the range was ignored
            body = body[start:end]
        if len(body) != end - start or (tag and now and now.removeprefix("W/").strip('"') != tag):
            raise ChangedError(f"{key}: changed since it was listed")
        return body

    def list_tags(self, prefix: str) -> tuple[dict[str, tuple[int, str]], list[str]]:
        """({file name: (size, eTag)}, [sub-folder names]) directly under prefix."""

        def transport(method: str, url: str, data: Body, headers: dict[str, str]) -> bytes:
            assert isinstance(data, bytes)
            return self._call(method, url, data, headers, 1_000_000)[2]

        store = Store(base_url=self.base_url, bucket=self.bucket, transport=transport, retries=0)
        return store.list_tags(prefix)


def _sql(text: object) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def _files(paths: Iterable[Path]) -> str:
    return "[" + ", ".join(_sql(p.as_posix()) for p in paths) + "]"


@functools.cache
def _closed_case_sources() -> frozenset[str]:
    from equity.matching.claim_events import closed_case_sources

    return closed_case_sources()


def columns_of(source: str) -> dict[str, tuple[str, ...]]:
    """The tables and columns copied of one source."""
    if source not in _closed_case_sources():
        return COLUMNS
    more = CLOSED_CASE_COLUMNS
    return {t: (*COLUMNS.get(t, ()), *more.get(t, ())) for t in {**COLUMNS, **more}}


def wanted(table: str, source: str) -> tuple[str, ...]:
    return (*columns_of(source)[table], *ALWAYS)


def fetch(lake: Lake, key: str, size: int, tag: str, columns: Sequence[str], dest: Path) -> None:
    """Write the stored Parquet file to dest. Of a big one only its footer and `columns` are
    downloaded; dest then has its full length with holes, and only those columns can be read."""
    if size <= WHOLE_BYTES:
        dest.write_bytes(lake.get(key, size, tag))
        return
    at = size - TAIL_BYTES
    tail = lake.get(key, size, tag, at)
    footer = struct.unpack("<I", tail[-8:-4])[0] + 8
    if tail[-4:] != b"PAR1" or footer > size:
        raise ValueError(f"{key}: not a Parquet file")
    if footer > len(tail):
        tail = lake.get(key, size, tag, size - footer, at) + tail
        at = size - footer
    with dest.open("wb") as fh:
        fh.write(b"PAR1")
        fh.seek(at)
        fh.write(tail)
    want = set(columns)
    with duckdb.connect() as con:
        chunks = con.execute(
            "SELECT path_in_schema, least(data_page_offset, CASE WHEN dictionary_page_offset > 0"
            " THEN dictionary_page_offset ELSE data_page_offset END), total_compressed_size"
            " FROM parquet_metadata($1) ORDER BY 2",
            [dest.as_posix()],
        ).fetchall()
    spans: list[list[int]] = []
    for name, start, length in chunks:
        end = min(start + length, at)
        if name not in want or start >= end:  # not copied, or already here with the tail
            continue
        if spans and start - spans[-1][1] <= GAP_BYTES:
            spans[-1][1] = max(spans[-1][1], end)
        else:
            spans.append([start, end])
    with dest.open("r+b") as fh:
        for start, end in spans:
            data = lake.get(key, size, tag, start, end)
            fh.seek(start)
            fh.write(data)


def _clean(text: str, name: bool) -> str:
    out = strip_private(text, name=name)
    if name and out != text and not re.search(r"[^\W\d_]", out):
        return NO_NAME
    return out


@dataclass
class Packed:
    rows: int
    rows_source: int
    cleaned: int  # values a Social Security number or birth date was cut from
    left_out: list[str]  # columns stored but not copied


def pack(files: Sequence[Path], table: str, out: Path, source: str) -> Packed:
    """Write the files' rows, with the table's copied columns only, to one file. Raises unless it
    has as many rows, and as many values in each column, as they have."""
    with duckdb.connect() as con:
        con.execute(f"SET memory_limit = '{MEMORY}'")
        con.execute("SET threads = 2")
        con.execute("SET preserve_insertion_order = false")
        con.execute(f"SET temp_directory = {_sql(out.parent / (out.name + '.spill'))}")
        src = f"read_parquet({_files(files)}, union_by_name = true)"
        have = {r[0]: r[1] for r in con.execute(f"DESCRIBE SELECT * FROM {src}").fetchall()}  # noqa: S608
        cols = [c for c in wanted(table, source) if c in have]
        if not cols:
            raise ValueError(f"{table}: none of its copied columns are stored")
        text = {c for c in cols if have[c] == "VARCHAR" and c not in _KEYS and not _KEY.search(c)}
        # The few values that may hold a private number are cleaned here; the rest stay as read.
        sel, joins, fixed = {c: f"s.{c}" for c in cols}, "", []
        for c in sorted(text):
            found = con.execute(
                f"SELECT DISTINCT {c} FROM {src} WHERE regexp_matches({c}, $1)",  # noqa: S608
                ["(?i)" + _MAYBE.pattern],
            )
            fixes = [(v, new) for (v,) in found.fetchall()
                     if (new := _clean(v, c in NAME_COLUMNS)) != v]  # fmt: skip
            if fixes:
                con.execute(f"CREATE TEMP TABLE fix_{c} (old VARCHAR, new VARCHAR)")
                con.executemany(f"INSERT INTO fix_{c} VALUES (?, ?)", fixes)  # noqa: S608
                joins += f" LEFT JOIN fix_{c} ON fix_{c}.old = s.{c}"
                sel[c] = f"coalesce(fix_{c}.new, s.{c})"
                fixed.append(c)
        if "raw_name" in fixed and "org_name_norm" in cols:
            # Its punctuation is gone: a number printed in the raw name stands bare here.
            sel["org_name_norm"] = (
                "CASE WHEN fix_raw_name.old IS NULL THEN " + sel["org_name_norm"]
                + " ELSE trim(regexp_replace(" + sel["org_name_norm"]
                + ", '[0-9][0-9 ]{5,}[0-9]', '', 'g')) END"
            )  # fmt: skip
        picked = ", ".join(f"{expr} AS {c}" for c, expr in sel.items())
        con.execute(f"COPY (SELECT {picked} FROM {src} s{joins}) TO {_sql(out.as_posix())}"  # noqa: S608
                    " (FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip
        counts = ", ".join(["count(*)", *(f"count({c})" for c in cols)])
        before = con.execute(f"SELECT {counts} FROM {src}").fetchone()  # noqa: S608
        after = con.execute(f"SELECT {counts} FROM read_parquet({_sql(out.as_posix())})").fetchone()  # noqa: S608
        footers = con.execute("SELECT sum(num_rows)::BIGINT FROM parquet_file_metadata("  # noqa: S608
                              f"{_files(files)})").fetchone()  # fmt: skip
        flags = " + ".join(f"count(fix_{c}.old)" for c in fixed) or "0"
        cleaned = con.execute(f"SELECT {flags} FROM {src} s{joins}").fetchone()  # noqa: S608
    if not (before and after and footers and cleaned):
        raise RuntimeError(f"{table}: no counts")  # pragma: no cover - a count has one row
    if before != after or before[0] != footers[0]:
        raise RuntimeError(f"{table}: {footers[0]:,} rows stored, {before[0]:,} read, {after[0]:,}"
                           " packed, or a column lost values")  # fmt: skip
    return Packed(after[0], footers[0], cleaned[0], sorted(set(have) - set(cols)))


def _batches(files: dict[str, tuple[int, str]]) -> list[list[str]]:
    out: list[list[str]] = []
    size = 0
    for name in sorted(files):
        if not out or len(out[-1]) >= BATCH_FILES or size + files[name][0] > BATCH_BYTES:
            out.append([])
            size = 0
        out[-1].append(name)
        size += files[name][0]
    return out


def _digest(columns: dict[str, tuple[str, ...]]) -> str:
    return hashlib.sha256(json.dumps([columns, ALWAYS], sort_keys=True).encode()).hexdigest()[:12]


@dataclass
class Copier:
    lake: Lake
    bucket: Bucket
    work: Path
    log: Callable[[str], None] = print
    partial: frozenset[str] = frozenset()  # the notes of sources an earlier run was copying
    _files: ThreadPoolExecutor = field(default_factory=lambda: ThreadPoolExecutor(FILES_AT_ONCE))
    _packing: threading.Semaphore = field(
        default_factory=lambda: threading.Semaphore(PACKS_AT_ONCE)
    )
    _saving: threading.Lock = field(default_factory=threading.Lock)
    _saved: float = 0.0

    def save_spent(self, now: bool = False) -> None:
        """Keep the count of bytes received in the bucket, at most every 20 seconds."""
        with self._saving:
            if now or time.monotonic() - self._saved > 20:
                self._saved = time.monotonic()
                body = {"bytes": self.lake.meter.spent, "usd": usd(self.lake.meter.spent)}
                self.bucket.upload(SPENT, json.dumps(body).encode())

    def listed(self, source: str) -> tuple[dict[str, tuple[int, str]], dict[str, Any]]:
        top, folders = self.lake.list_tags(f"{source}/")
        tables = {}
        for table in sorted(set(folders) & set(columns_of(source))):
            files = {n: v for n, v in self.lake.list_tags(f"{source}/{table}/")[0].items()
                     if n.endswith(".parquet")}  # fmt: skip
            if files:
                tables[table] = files
        return top, tables

    def source(self, source: str, stored: dict[str, Any] | None) -> dict[str, Any]:
        """Copy one source and return its manifest; `stored` itself when nothing has changed."""
        top, tables = self.listed(source)
        # a table of the same stored files, packed with every column it has of those wanted now
        kept = {t for t, f in tables.items() if stored and t in stored["tables"]
                and stored["files"].get(t) == {n: list(v) for n, v in f.items()}
                and not set(stored["tables"][t]["left_out"]) & set(wanted(t, source))}  # fmt: skip
        files = {t: {n: list(v) for n, v in f.items()} for t, f in tables.items()}
        state = list(top[BUNDLE]) if BUNDLE in top else None
        if (stored and stored["files"] == files and stored["state"] == state
                and stored["columns"] == _digest(columns_of(source))):  # fmt: skip
            return stored
        sent: dict[str, tuple[int, str]] = {}
        made: dict[str, Any] = {}
        note = f"{PARTIAL}{source}.json"
        before = json.loads(self.bucket.download(note)) if note in self.partial else {}
        under_way: dict[str, Any] = {}
        work = self.work / source
        shutil.rmtree(work, ignore_errors=True)
        try:
            for table, listing in tables.items():
                key = [_digest(columns_of(source)), files[table]]
                here: dict[str, tuple[int, str]] = {}
                if stored and table in kept:
                    made[table] = stored["tables"][table]
                    sent |= {k: (int(n), str(md5)) for k, (n, md5) in stored["objects"].items()
                             if k.startswith(f"{LAKE}{source}/{table}/")}  # fmt: skip
                    continue
                if (old := before.get(table)) and old["key"] == key:
                    made[table] = old["made"]
                    here = {k: (int(n), str(md5)) for k, (n, md5) in old["sent"].items()}
                else:
                    made[table] = self._table(source, table, listing, work / table, here)
                sent |= here
                if len(listing) >= NOTE_FILES or sum(n for n, _ in listing.values()) >= NOTE_BYTES:
                    under_way[table] = {"key": key, "made": made[table], "sent": here}
                    if key != (before.get(table) or {}).get("key"):
                        self.bucket.upload(note, json.dumps(under_way).encode())
            counts = None
            if BUNDLE in top:
                bundle = json.loads(self.lake.get(f"{source}/{BUNDLE}", *top[BUNDLE]))
                counts = bundle.get(COUNTS)
            if counts is not None:  # the matcher reads a source without it as unfinished
                self._send(f"{LAKE}{source}/{COUNTS}", counts.encode(), sent)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        held = self.bucket.list_all(f"{LAKE}{source}/")
        for name, (size, md5) in sent.items():
            if held.get(name) != (size, md5):
                raise RuntimeError(f"{name}: the bucket holds {held.get(name)}, sent {(size, md5)}")
        manifest = {"source": source, "columns": _digest(columns_of(source)), "state": state,
                    "files": files, "tables": made,
                    "objects": {k: list(v) for k, v in sent.items()},
                    "counts": json.loads(counts) if counts else None}  # fmt: skip
        self.bucket.upload(f"{MANIFEST}{source}.json", json.dumps(manifest).encode())
        self.save_spent()
        return manifest

    def _send(self, key: str, data: bytes | Path, sent: dict[str, tuple[int, str]]) -> None:
        body = data.read_bytes() if isinstance(data, Path) else data
        self.bucket.upload(key, data)
        sent[key] = (len(body), hashlib.md5(body, usedforsecurity=False).hexdigest())

    def _table(self, source: str, table: str, listing: dict[str, tuple[int, str]], work: Path,
               sent: dict[str, tuple[int, str]]) -> dict[str, Any]:  # fmt: skip
        total: dict[str, Any] = {"files": len(listing), "packs": 0, "rows_source": 0, "rows": 0,
                                 "cleaned": 0, "left_out": []}  # fmt: skip
        for batch in _batches(listing):
            work.mkdir(parents=True, exist_ok=True)
            jobs = [self._files.submit(fetch, self.lake, f"{source}/{table}/{n}", *listing[n],
                                       wanted(table, source), work / n) for n in batch]  # fmt: skip
            try:
                for job in jobs:
                    job.result()
                    self.save_spent()
            finally:
                for job in jobs:
                    job.cancel()
                for job in jobs:
                    if not job.cancelled():
                        job.exception()  # wait: it writes to the folder deleted next
            name = f"pack-{total['packs']:05d}.parquet"
            out = work.parent / f"{table}-{name}"
            with self._packing:
                done = pack([work / n for n in batch], table, out, source)
            shutil.rmtree(work)
            self._send(f"{LAKE}{source}/{table}/{name}", out, sent)
            out.unlink()
            total["packs"] += 1
            total["rows"] += done.rows
            total["rows_source"] += done.rows_source
            total["cleaned"] += done.cleaned
            total["left_out"] = sorted({*total["left_out"], *done.left_out})
            self.save_spent()
        return total

    def run(self, sources: Sequence[str]) -> dict[str, str]:
        """Copy every source. Returns {source: why} for those not copied. Raises OverCapError,
        once what was in flight has ended, when the next download could pass the cap."""
        names = self.bucket.list_all(MANIFEST)
        self.partial = frozenset(self.bucket.list_all(PARTIAL))
        failed: dict[str, str] = {}
        over: list[OverCapError] = []
        done = [0]

        def one(source: str) -> None:
            if over:
                return
            try:
                key = f"{MANIFEST}{source}.json"
                old = json.loads(self.bucket.download(key)) if key in names else None
                new = self.source(source, old)
            except OverCapError as exc:
                over.append(exc)
                return
            except Exception as exc:  # the other sources go on; this one is reported
                failed[source] = f"{type(exc).__name__}: {exc}"
                self.log(f"{source}: NOT copied: {failed[source]}")
                return
            done[0] += 1
            spent = self.lake.meter.spent
            self.log(f"{done[0]}/{len(sources)} {source}: {'unchanged' if new is old else 'copied'}"
                     f"; {spent / 1e9:.2f} GB, ${usd(spent):.2f} so far")  # fmt: skip

        try:
            with ThreadPoolExecutor(SOURCES_AT_ONCE) as pool:
                list(pool.map(one, sources))
        finally:
            self.save_spent(now=True)
        if over:
            raise over[0]
        return failed


def usd(n: float) -> float:
    return round(n / 1e9 * USD_PER_GB, 2)


def run_sources() -> list[str]:
    """Every source the match runs read."""
    from equity.matching.resolve import STATES, state_sources

    return sorted({s for run in STATES for s in state_sources(run)})


def size(lake: Lake, sources: Sequence[str]) -> dict[str, Any]:
    """What a copy of these sources would read at most, from the storage listing alone."""
    copier = Copier(lake, _NoBucket(), Path())
    with ThreadPoolExecutor(4) as pool:
        found = list(pool.map(lambda s: copier.listed(s)[1], sources))
    tables: dict[str, list[int]] = {}
    for listing in found:
        for table, files in listing.items():
            total = tables.setdefault(table, [0, 0])
            total[0] += len(files)
            total[1] += sum(n for n, _ in files.values())
    total_bytes = sum(b for _, b in tables.values())
    return {
        "sources": len(sources),
        "stored": sum(1 for f in found if f),
        "files": sum(n for n, _ in tables.values()),
        "bytes": total_bytes,
        "usd_at_most": usd(total_bytes),
        "tables": {t: {"files": n, "bytes": b} for t, (n, b) in sorted(tables.items())},
    }


class _NoBucket:
    def upload(self, key: str, data: bytes | Path) -> None:
        raise AssertionError("size writes nothing")

    def download(self, key: str) -> bytes:
        raise AssertionError("size reads no copy")

    def list_all(self, prefix: str) -> dict[str, tuple[int, str]]:
        raise AssertionError("size reads no copy")


def check(bucket: Bucket, sources: Sequence[str]) -> dict[str, Any]:
    """The copy's rows by table against the files they came from, and every object against the
    size and MD5 it was sent with. Reads R2 only. `counts_differ` lists tables whose rows are not
    what the source's own _counts.json says: that is the lake's difference, not the copy's. `stale`
    lists objects no manifest names, left by a source that has fewer packs now: a reader takes the
    objects its manifest names, never the whole folder."""
    names = bucket.list_all(MANIFEST)
    held = bucket.list_all(LAKE)
    out: dict[str, Any] = {"copied": 0, "missing": [], "broken": [], "unfinished": [], "rows": {},
                           "cleaned": 0, "counts_differ": {}, "stale": []}  # fmt: skip
    listed: set[str] = set()
    for source in sources:
        if f"{MANIFEST}{source}.json" not in names:
            out["missing"].append(source)
            continue
        m = json.loads(bucket.download(f"{MANIFEST}{source}.json"))
        out["copied"] += 1
        listed |= set(m["objects"])
        if any(held.get(k) != tuple(v) for k, v in m["objects"].items()):
            out["broken"].append(source)
        if m["tables"] and m["counts"] is None:
            out["unfinished"].append(source)
        for table, t in m["tables"].items():
            rows = out["rows"].setdefault(table, {"source": 0, "copy": 0})
            rows["source"] += t["rows_source"]
            rows["copy"] += t["rows"]
            out["cleaned"] += t["cleaned"]
            says = (m["counts"] or {}).get(table)
            if says is not None and says != t["rows"]:
                out["counts_differ"][f"{source}/{table}"] = {"_counts.json": says,
                                                             "files": t["rows_source"]}  # fmt: skip
    if not out["missing"]:
        # A copied source this check did not read still has its manifest: its objects are not stale.
        unread = {n[len(MANIFEST) : -len(".json")] for n in names} - set(sources)
        out["stale"] = sorted(k for k in set(held) - listed if k.split("/")[1] not in unread)
    return out


def _account(named: str | None) -> str:
    """The Cloudflare account: as given, or the only one the token can see."""
    if named:
        return named
    from equity.r2_store import API

    token = os.environ.get("CLOUDFLARE_API_TOKEN") or "proxy-injected"
    req = urllib.request.Request(f"{API}/accounts", headers={"Authorization": f"Bearer {token}"})  # noqa: S310
    with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310
        ids = [a["id"] for a in json.load(resp).get("result") or []]
    if len(ids) != 1:
        raise SystemExit(f"the token sees {len(ids)} accounts: give --account")
    return str(ids[0])


def _paced(seconds: float) -> Callable[[], None]:
    lock, due = threading.Lock(), [0.0]

    def wait() -> None:
        with lock:
            at = max(due[0], time.monotonic())
            due[0] = at + seconds
        time.sleep(max(0.0, at - time.monotonic()))

    return wait


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.match_store")
    ap.add_argument("cmd", choices=("size", "copy", "check"))
    ap.add_argument("sources", nargs="*", help="only these (default: all the match runs read)")
    ap.add_argument("--bucket")
    ap.add_argument("--account", default=os.environ.get("CLOUDFLARE_ACCOUNT_ID"))
    ap.add_argument("--cap-usd", type=float, default=CAP_USD,
                    help="the most the whole copy may cost, earlier parts included")  # fmt: skip
    ap.add_argument("--work", type=Path, help="a folder for files being packed")
    args = ap.parse_args(argv)
    sources = args.sources or run_sources()
    meter = Meter(cap=int(args.cap_usd / USD_PER_GB * 1e9))
    lake = Lake(meter, Wire(meter), base_url=os.environ.get("SUPABASE_STORAGE_URL", DEFAULT_URL),
                key=os.environ.get("SUPABASE_SECRET_KEY") or None)  # fmt: skip
    if args.cmd == "size":
        print(json.dumps(size(lake, sources), indent=1))
        return 0
    if not args.bucket:
        ap.error(f"{args.cmd} needs --bucket")
    bucket = R2Store(account=_account(args.account), bucket=args.bucket,
                     token=os.environ.get("CLOUDFLARE_API_TOKEN") or None,
                     pace=_paced(R2_SECONDS))  # fmt: skip
    if args.cmd == "check":
        found = check(bucket, sources)
        print(json.dumps(found, indent=1))
        return 1 if found["missing"] or found["broken"] else 0
    if SPENT in bucket.list_all(SPENT):
        meter.spent = int(json.loads(bucket.download(SPENT))["bytes"])
    with tempfile.TemporaryDirectory(dir=args.work) as tmp:
        try:
            failed = Copier(lake, bucket, Path(tmp), lambda m: print(m, flush=True)).run(sources)
        except OverCapError as exc:
            print(f"stopped at the cap: {exc}", file=sys.stderr)
            return 3
    print(f"{len(sources) - len(failed)} of {len(sources)} sources copied, "
          f"${usd(meter.spent):.2f} of Supabase downloads in all")  # fmt: skip
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
