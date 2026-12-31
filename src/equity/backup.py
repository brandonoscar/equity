"""A second copy of the data lake that can be put back as it was on a given day.

    uv run python -m equity.backup plan    [--vault ...]                 # what a run would copy
    uv run python -m equity.backup run     --vault <where> [--only ID ...]
    uv run python -m equity.backup verify  --vault <where> [--only ID ...] [--read]
    uv run python -m equity.backup restore --vault <where> --source ID [--on YYYY-MM-DD] --to DIR
    uv run python -m equity.backup prune   --vault <where> [--yes]

`<where>` is a folder, or s3://<bucket> for any S3-compatible store (Cloudflare R2, Backblaze
B2) with BACKUP_S3_ENDPOINT, BACKUP_S3_KEY_ID and BACKUP_S3_SECRET in the environment. The GitHub
workflow `backup` runs this.

The lake (equity.lake_sync) is only ever read: nothing here writes to it or deletes from it.
Its downloads are billed, so all runs into one vault together may read READ_LIMIT bytes, ever:
listings, failed tries and a run that died count too. The count is kept in the vault (_reads/) and
raised before the bytes are read; no option lifts it, only a change to this file. --max-gb is a
lower limit for one run. A run that was stopped goes on without reading again what the vault
already holds. --shard 2/4 takes a quarter of the sources, so four machines can share the work.
A restore writes to a new local folder, never to the lake.

In the vault, per source (a top-level folder of the lake):

    <source>/objects/<sha256>          a file's bytes, named by their digest, so a copy never
                                       replaces another and one that is damaged shows
    <source>/manifests/<UTC time>.json the source as it was then: each path, its size, digests and
                                       eTag

A manifest is written last, after storage lists every object it names at the right size (and md5,
where the store gives one). So a manifest that exists is a whole copy, and a run that stops half
way leaves only objects the next run uses. A source that did not change gets no new manifest. A
source that changes while it is read is read again; one that will not hold still is reported as
failed and keeps its last manifest.

Kept versions (KEEP_DAYS): every manifest of the last 30 days, and the newest one older than that,
so any day of the last 30 can be put back. The newest manifest of a source is never pruned, however
old: a source that vanished from the lake is reported and stays in the vault until a person
removes it. Only one run or prune may use a source's vault folder at a time.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import uuid
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Protocol

from equity.lake_sync import DEFAULT_URL, Body, Store, Transport, urllib_transport

KEEP_DAYS = 30
# The search index can be rebuilt from the lake and locks lapse: left out unless named.
REBUILDABLE = ("_search_index", "_locks")
# What the owner approved, once and for all runs: $35 at the storage provider's $0.09 per GB.
READ_LIMIT = 388_000_000_000
READS = "_reads"  # the vault's folder with one record per run: the bytes it may have read
BLOCK = 256_000_000  # bytes set aside in the vault at a time
OVERHEAD = 1_000  # counted for each request, for its headers
LISTING = 1_000_000  # set aside for a page of a listing before its size is known
UNKNOWN = 500_000_000  # for a file no listing gave the size of: the lake's largest
TRIES = 3  # reads of a source that keeps changing
WORKERS = 24
BIG = 200_000_000  # files over this are copied one at a time: each is held in memory
STAMP = "%Y-%m-%dT%H%M%SZ"
MANIFEST = re.compile(r"\d{4}-\d\d-\d\dT\d{6}Z\.json")
MD5 = re.compile(r"[0-9a-f]{32}")
SOURCE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")

Listing = dict[str, tuple[int, str | None]]  # key: (size, md5 where the store gives one)
Tags = dict[str, tuple[int, str]]  # key: (size, the lake's eTag, which changes with the content)


class BackupError(RuntimeError):
    """A copy that is missing, damaged or cannot be told apart from a good one."""


class LimitError(BackupError):
    """As much of the lake has been read as may be."""


class Vault(Protocol):
    def files(self, prefix: str) -> Listing: ...
    def folders(self) -> list[str]: ...
    def get(self, key: str) -> bytes: ...
    def put(self, key: str, data: bytes) -> None: ...
    def delete(self, keys: list[str]) -> None: ...


@dataclass
class FolderVault:
    """A vault in a local folder."""

    root: Path

    def files(self, prefix: str) -> Listing:
        base = self.root / prefix
        return {
            p.relative_to(self.root).as_posix(): (p.stat().st_size, _md5(p.read_bytes()))
            for p in sorted(base.rglob("*")) if p.is_file() and p.suffix != ".tmp"
        }  # fmt: skip

    def folders(self) -> list[str]:
        return sorted(p.name for p in self.root.iterdir()) if self.root.is_dir() else []

    def get(self, key: str) -> bytes:
        return (self.root / key).read_bytes()

    def put(self, key: str, data: bytes) -> None:
        dest = self.root / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(f"{dest.name}.{uuid.uuid4().hex}.tmp")
        tmp.write_bytes(data)
        tmp.replace(dest)

    def delete(self, keys: list[str]) -> None:
        for k in keys:
            (self.root / k).unlink(missing_ok=True)


def sign(
    method: str, url: str, headers: dict[str, str], payload_sha256: str, when: datetime,
    key_id: str, secret: str, region: str = "auto",
) -> dict[str, str]:  # fmt: skip
    """headers with an AWS Signature Version 4 for S3 (the scheme R2 and B2 take). The url's
    path and query must already be percent-encoded, the query sorted."""
    u = urllib.parse.urlsplit(url)
    stamp = when.strftime("%Y%m%dT%H%M%SZ")
    scope = f"{stamp[:8]}/{region}/s3/aws4_request"
    signed = {**{k.lower(): v.strip() for k, v in headers.items()}, "host": u.netloc,
              "x-amz-content-sha256": payload_sha256, "x-amz-date": stamp}  # fmt: skip
    names = ";".join(sorted(signed))
    canonical = "\n".join([method, u.path or "/", u.query,
                           *(f"{k}:{signed[k]}" for k in sorted(signed)), "", names,
                           payload_sha256])  # fmt: skip
    text = "\n".join(["AWS4-HMAC-SHA256", stamp, scope, _sha256(canonical.encode())])
    key = f"AWS4{secret}".encode()
    for part in (stamp[:8], region, "s3", "aws4_request"):
        key = hmac.new(key, part.encode(), hashlib.sha256).digest()
    mark = hmac.new(key, text.encode(), hashlib.sha256).hexdigest()
    signed["authorization"] = (f"AWS4-HMAC-SHA256 Credential={key_id}/{scope},"
                               f"SignedHeaders={names},Signature={mark}")  # fmt: skip
    return signed


@dataclass
class S3Vault:
    """A vault in an S3-compatible bucket. One PUT takes at most 5 GB, more than the lake's
    own limit on a file (lake_sync.MAX_BYTES)."""

    endpoint: str
    bucket: str
    key_id: str
    secret: str
    region: str = "auto"
    transport: Transport = urllib_transport
    retries: int = 5
    sleep: Callable[[float], None] = time.sleep
    now: Callable[[], datetime] = lambda: datetime.now(UTC)
    log: Callable[[str], None] = field(default=print)

    def _call(self, method: str, key: str, query: dict[str, str], data: bytes | None = None,
              headers: dict[str, str] | None = None) -> bytes:  # fmt: skip
        path = urllib.parse.quote(f"/{self.bucket}/{key}" if key else f"/{self.bucket}", safe="/~")
        q = urllib.parse.urlencode(sorted(query.items()), quote_via=urllib.parse.quote, safe="~")
        url = f"{self.endpoint.rstrip('/')}{path}" + (f"?{q}" if q else "")
        digest = _sha256(data or b"")
        for attempt in range(self.retries + 1):
            signed = sign(method, url, headers or {}, digest, self.now(), self.key_id, self.secret,
                          self.region)  # fmt: skip
            signed.pop("host")  # the client sends it
            try:
                body: Body = data
                return self.transport(method, url, body, signed)
            except urllib.error.HTTPError as exc:
                if exc.code in (400, 401, 403, 404) or attempt == self.retries:
                    raise
                self.log(f"retry {method} {key}: HTTP {exc.code}")
            except OSError as exc:
                if attempt == self.retries:
                    raise
                self.log(f"retry {method} {key}: {exc}")
            self.sleep(2**attempt)
        raise AssertionError("unreachable")  # pragma: no cover

    def _pages(self, query: dict[str, str]) -> Iterable[ET.Element]:
        token = ""
        while True:
            q = {"list-type": "2", **query, **({"continuation-token": token} if token else {})}
            root = ET.fromstring(self._call("GET", "", q))  # noqa: S314 - our own store's answer
            for el in root.iter():
                el.tag = el.tag.rpartition("}")[2]
            yield root
            token = root.findtext("NextContinuationToken") or ""
            if root.findtext("IsTruncated") != "true":
                return
            if not token:
                raise BackupError("the store cut a listing short and gave no next page")

    def files(self, prefix: str) -> Listing:
        out: Listing = {}
        for page in self._pages({"prefix": prefix}):
            for c in page.findall("Contents"):
                tag = (c.findtext("ETag") or "").strip('"')
                md5 = tag if re.fullmatch(r"[0-9a-f]{32}", tag) else None
                out[c.findtext("Key") or ""] = (int(c.findtext("Size") or 0), md5)
        return out

    def folders(self) -> list[str]:
        return sorted((p.findtext("Prefix") or "").rstrip("/")
                      for page in self._pages({"delimiter": "/"})
                      for p in page.findall("CommonPrefixes"))  # fmt: skip

    def get(self, key: str) -> bytes:
        return self._call("GET", key, {})

    def put(self, key: str, data: bytes) -> None:
        self._call("PUT", key, {}, data, {"content-type": "application/octet-stream"})

    def delete(self, keys: list[str]) -> None:
        for k in keys:
            self._call("DELETE", k, {})


def _md5(data: bytes) -> str:
    return hashlib.md5(data, usedforsecurity=False).hexdigest()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class Entry:
    """One file of a source, as a manifest names it."""

    path: str
    size: int
    md5: str
    sha256: str
    tag: str  # the lake's eTag when it was copied: the same one means the same file


@dataclass(frozen=True)
class Manifest:
    source: str
    taken_at: str  # STAMP
    files: tuple[Entry, ...]

    def dump(self) -> bytes:
        rows = [[f.path, f.size, f.md5, f.sha256, f.tag] for f in self.files]
        body = {"source": self.source, "taken_at": self.taken_at, "files": rows}
        text = json.dumps(body, sort_keys=True)
        return json.dumps({**body, "digest": _sha256(text.encode())}, sort_keys=True).encode()

    @staticmethod
    def load(data: bytes) -> Manifest:
        try:
            body = json.loads(data)
            digest = body.pop("digest")
            if digest != _sha256(json.dumps(body, sort_keys=True).encode()):
                raise ValueError("digest differs")
            return Manifest(body["source"], body["taken_at"],
                            tuple(Entry(*row) for row in body["files"]))  # fmt: skip
        except (ValueError, KeyError, TypeError) as exc:
            raise BackupError(f"a manifest cannot be read: {exc}") from exc


@dataclass
class Meter:
    """The lake's transport, counting what it downloads. Bytes are set aside in the vault before
    they are read, then checked against what every run set aside: two runs at once can both stop
    early, never both go over. A run that dies leaves its last block counted in full."""

    transport: Transport
    vault: Vault
    limit: int = READ_LIMIT
    run_limit: int | None = None
    used: int = 0
    held: int = 0  # set aside in the vault
    record: str = field(default_factory=lambda: f"{READS}/{uuid.uuid4().hex}.json")
    sizes: dict[str, int] = field(default_factory=dict)  # file: size, from the listings read
    lock: threading.Lock = field(default_factory=threading.Lock)

    def __call__(self, method: str, url: str, data: Body, headers: dict[str, str]) -> bytes:
        listing = "/object/list/" in url
        size = LISTING if listing else self.sizes.get(url.partition("/object/")[2], UNKNOWN)
        self.charge(size + OVERHEAD)
        try:
            got = self.transport(method, url, data, headers)
        except urllib.error.HTTPError:  # an answer without the file; a cut connection counts whole
            self.charge(-size)
            raise
        self.charge(len(got) - size)
        if listing and isinstance(data, bytes):
            at = f"{url.rpartition('/')[2]}/{json.loads(data)['prefix']}"
            self.sizes |= {at + r["name"]: int(r["metadata"].get("size") or 0)
                           for r in json.loads(got) if r.get("metadata")}  # fmt: skip
        return got

    def charge(self, size: int) -> None:
        with self.lock:
            used = self.used + size
            if self.run_limit is not None and used > self.run_limit:
                raise LimitError(f"this run's limit of {self.run_limit:,} bytes read is reached")
            if used > self.held:
                self._hold(used)
            self.used = used

    def _hold(self, used: int) -> None:
        before = self.held
        for want in (used + BLOCK, used):
            self._write(want)
            if self.total() <= self.limit:
                return
        self._write(before)
        raise LimitError(f"all runs together have read the {self.limit:,} bytes they may")

    def _write(self, held: int) -> None:
        self.vault.put(self.record, json.dumps({"bytes": held}).encode())
        self.held = held

    def total(self) -> int:
        """What every run into this vault has read or set aside."""
        try:
            counts = [json.loads(self.vault.get(k))["bytes"] for k in self.vault.files(f"{READS}/")]
        except (ValueError, KeyError, TypeError) as exc:
            raise BackupError(f"the count of bytes read cannot be read: {exc}") from exc
        if not all(type(n) is int and n >= 0 for n in counts):
            raise BackupError("the count of bytes read holds something else than sizes")
        return sum(counts)

    def close(self) -> None:
        """Give back what was set aside and not read."""
        with self.lock:
            if self.held > self.used:
                self._write(self.used)


@dataclass
class Report:
    read_bytes: int = 0  # downloaded from the lake, which bills them
    all_read_bytes: int = 0  # by every run into this vault
    copied: int = 0
    copied_bytes: int = 0
    unchanged: list[str] = field(default_factory=list)
    saved: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    vanished: list[str] = field(default_factory=list)  # in the vault, no longer in the lake
    lost_files: dict[str, int] = field(default_factory=dict)  # files gone since the last manifest
    left: list[str] = field(default_factory=list)  # not reached before a read limit
    lock: threading.Lock = field(default_factory=threading.Lock)


def lake_files(store: Store, source: str) -> Tags:
    """Every stored file of a source, by path inside it."""
    out: Tags = {}
    todo = [""]
    with ThreadPoolExecutor(WORKERS) as pool:
        while todo:
            found = list(pool.map(lambda at: (at, *store.list_tags(f"{source}/{at}")), todo))
            out.update({at + n: meta for at, files, _ in found for n, meta in files.items()})
            todo = [f"{at}{d}/" for at, _, dirs in found for d in dirs]
    return out


def stamps(vault: Vault, source: str) -> list[str]:
    """The times a source was saved, oldest first."""
    names = (k.rpartition("/")[2] for k in vault.files(f"{source}/manifests/"))
    return sorted(n.removesuffix(".json") for n in names if MANIFEST.fullmatch(n))


def read_manifest(vault: Vault, source: str, stamp: str) -> Manifest:
    m = Manifest.load(vault.get(f"{source}/manifests/{stamp}.json"))
    if (m.source, m.taken_at) != (source, stamp):
        raise BackupError(f"{source} {stamp}: the manifest is for {m.source} {m.taken_at}")
    return m


def latest(vault: Vault, source: str) -> Manifest | None:
    found = stamps(vault, source)
    return read_manifest(vault, source, found[-1]) if found else None


def _known(now: Tags, last: Manifest | None) -> dict[str, Entry]:
    """The files the last manifest already holds as they are now. Without an eTag from the lake a
    file is read again: the same size does not make it the same file."""
    old = {f.path: f for f in last.files} if last else {}
    return {p: old[p] for p, (size, tag) in now.items()
            if p in old and tag and (old[p].size, old[p].tag) == (size, tag)}  # fmt: skip


def missing(vault: Vault, source: str, files: Iterable[Entry]) -> list[Entry]:
    """The entries whose object the vault lacks, or lists with another size or md5."""
    have = vault.files(f"{source}/objects/")
    bad = []
    for f in files:
        size, md5 = have.get(f"{source}/objects/{f.sha256}", (-1, None))
        if size != f.size or (md5 is not None and md5 != f.md5):
            bad.append(f)
    return bad


def save_source(store: Store, vault: Vault, source: str, now: datetime, report: Report) -> None:
    """Copy one source and write its manifest, or raise and leave its last one as it was."""
    last = latest(vault, source)
    listing = lake_files(store, source)
    for _ in range(TRIES):
        entries = _known(listing, last)
        # An object the vault lost or damaged is copied again, though the lake did not change.
        for f in missing(vault, source, entries.values()) if entries else []:
            del entries[f.path]
        todo = [p for p in listing if p not in entries]
        if not todo and last and set(entries) == {f.path for f in last.files}:
            report.unchanged.append(source)
            return
        have = vault.files(f"{source}/objects/")
        # What the vault holds, by content: a file it has (from a run that stopped, or another
        # file with the same bytes) is not downloaded again.
        held = {(size, md5): key.rpartition("/")[2] for key, (size, md5) in have.items() if md5}

        def copy(
            path: str,
            have: Listing = have,
            held: dict[tuple[int, str], str] = held,
            listing: Tags = listing,
        ) -> Entry:
            size, tag = listing[path]
            if MD5.fullmatch(tag) and (size, tag) in held:
                return Entry(path, size, tag, held[size, tag], tag)
            data = store.download(f"{source}/{path}")
            f = Entry(path, len(data), _md5(data), _sha256(data), listing[path][1])
            key = f"{source}/objects/{f.sha256}"
            if have.get(key, (-1, None))[0] != f.size or have[key][1] not in (None, f.md5):
                vault.put(key, data)
                with report.lock:
                    report.copied += 1
                    report.copied_bytes += f.size
            return f

        first: dict[tuple[int, str], str] = {}  # of files with the same bytes, one is downloaded
        for p in todo:
            if MD5.fullmatch(listing[p][1]):
                first.setdefault(listing[p], p)
        twins = [p for p in todo if first.get(listing[p], p) != p]
        todo = sorted(set(todo) - set(twins))
        small = [p for p in todo if listing[p][0] <= BIG]
        gone = False
        try:
            with ThreadPoolExecutor(WORKERS) as pool:
                done = list(pool.map(copy, small))
            done += [copy(p) for p in todo if listing[p][0] > BIG]
            held |= {(f.size, f.md5): f.sha256 for f in done}
            done += [copy(p) for p in twins]  # held now, unless its twin changed as it was read
        except urllib.error.HTTPError as exc:
            if exc.code not in (400, 404):  # Supabase answers 400 for a file that is not there
                raise
            done, gone = [], True  # deleted while it was read: list again
        entries |= {f.path: f for f in done}
        after = lake_files(store, source)
        steady = not gone and after == listing and all(
            entries[p].size == size and (entries[p].md5 == tag or not MD5.fullmatch(tag))
            for p, (size, tag) in listing.items())  # fmt: skip
        if steady:
            files = tuple(entries[p] for p in sorted(entries))
            if bad := missing(vault, source, files):
                raise BackupError(f"{len(bad)} copied files are not in the vault as sent")
            stamp = now.strftime(STAMP)
            if last and stamp <= last.taken_at:
                raise BackupError(f"the clock says {stamp}, the last copy {last.taken_at}")
            old = {f.path: f for f in last.files} if last else {}
            if (
                last
                and set(old) == set(entries)
                and all(
                    f.sha256 == old[f.path].sha256 and f.tag in ("", old[f.path].tag) for f in files
                )
            ):  # read again for want of an eTag, and the same
                report.unchanged.append(source)
                return
            vault.put(f"{source}/manifests/{stamp}.json", Manifest(source, stamp, files).dump())
            report.saved.append(source)
            if last and (n := len({f.path for f in last.files} - set(entries))):
                report.lost_files[source] = n
            return
        listing = after
    raise BackupError(f"the source kept changing over {TRIES} reads")


def in_shard(source: str, shard: tuple[int, int]) -> bool:
    part, of = shard
    return int(_sha256(source.encode())[:8], 16) % of == part - 1


def vault_sources(vault: Vault) -> list[str]:
    return [s for s in vault.folders() if s != READS]


def lake_sources(store: Store) -> list[str]:
    return sorted(store.list_dir("")[1])


def run(
    store: Store, vault: Vault, now: datetime, only: Iterable[str] | None = None,
    log: Callable[[str], None] = print, shard: tuple[int, int] = (1, 1),
    max_bytes: int | None = None, limit: int = READ_LIMIT,
) -> Report:  # fmt: skip
    """Copy what is new or changed. One source's failure does not stop the others; reaching
    max_bytes in this run, or limit in all runs, does."""
    meter = Meter(store.transport, vault, limit, max_bytes)
    report = Report()
    try:
        _run(replace(store, transport=meter), vault, now, only, log, shard, report)
    finally:
        meter.close()
        report.read_bytes, report.all_read_bytes = meter.used, meter.total()
    return report


def _run(
    store: Store, vault: Vault, now: datetime, only: Iterable[str] | None,
    log: Callable[[str], None], shard: tuple[int, int], report: Report,
) -> None:  # fmt: skip
    names = lake_sources(store)
    if not names:
        raise BackupError("the lake lists no sources: nothing was copied")
    wanted = sorted(set(only)) if only else [s for s in names if s not in REBUILDABLE]
    if absent := [s for s in wanted if s not in names]:
        raise BackupError(f"not in the lake: {' '.join(absent)}")
    wanted = [s for s in wanted if in_shard(s, shard)]
    if not only:
        report.vanished = [s for s in vault_sources(vault) if s not in names]
    for n, s in enumerate(wanted):
        try:
            save_source(store, vault, s, now, report)
        except LimitError as exc:
            report.left = wanted[n:]
            log(f"stopped: {exc}")
            break
        except (BackupError, OSError) as exc:
            report.failed[s] = f"{type(exc).__name__}: {exc}"
            log(f"{s}: not saved ({report.failed[s]})")


def verify(vault: Vault, sources: Iterable[str], read: bool = False) -> dict[str, list[str]]:
    """What is wrong with each source's kept copies: every manifest must read, and every object
    it names must be there. read downloads each object and checks its digest."""
    bad: dict[str, list[str]] = {}
    for s in sources:
        wrong: list[str] = []
        files: dict[str, Entry] = {}
        for stamp in stamps(vault, s):
            try:
                files |= {f.sha256: f for f in read_manifest(vault, s, stamp).files}
            except BackupError as exc:
                wrong.append(f"{stamp}: {exc}")
        lost = {f.sha256 for f in missing(vault, s, files.values())}
        if read:
            lost |= {h for h in files if h not in lost
                     and _sha256(vault.get(f"{s}/objects/{h}")) != h}  # fmt: skip
        wrong += [f"{files[h].path}: missing or damaged" for h in sorted(lost)]
        if wrong or not files:
            bad[s] = wrong or ["no copy"]
    return bad


def restore(vault: Vault, source: str, dest: Path, on: date | None = None) -> Manifest:
    """Write a source as it was at the end of `on` (UTC; default: its last copy) into dest, which
    must be missing or empty. Every file is checked by its digest; dest appears only when whole."""
    if not SOURCE.fullmatch(source):
        raise BackupError(f"bad source name {source!r}")
    if dest.exists() and any(dest.iterdir()):
        raise BackupError(f"{dest} is not empty: restore to a new folder")
    found = [s for s in stamps(vault, source) if on is None or s[:10] <= on.isoformat()]
    if not found:
        raise BackupError(f"{source}: no copy" + (f" from {on} or before" if on else ""))
    manifest = read_manifest(vault, source, found[-1])
    tmp = dest.with_name(dest.name + ".restoring")
    if tmp.exists():
        raise BackupError(f"{tmp} is left from a restore that stopped: remove it first")

    def one(f: Entry) -> None:
        out = tmp / f.path
        if not out.resolve().is_relative_to(tmp.resolve()):
            raise BackupError(f"{f.path!r} would be written outside the folder")
        data = vault.get(f"{source}/objects/{f.sha256}")
        if _sha256(data) != f.sha256:
            raise BackupError(f"{f.path}: the copy is damaged")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)

    tmp.mkdir(parents=True)
    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(one, [f for f in manifest.files if f.size <= BIG]))
    for f in manifest.files:
        if f.size > BIG:
            one(f)
    if dest.exists():
        dest.rmdir()
    tmp.replace(dest)
    return manifest


def prunable(vault: Vault, source: str, now: datetime, keep_days: int = KEEP_DAYS) -> list[str]:
    """The keys no kept day needs, manifests first: a stop half way leaves spare objects, never
    a manifest without them. An unreadable manifest stops the prune: what it needs is unknown."""
    found = stamps(vault, source)
    cutoff = (now - timedelta(days=keep_days)).strftime(STAMP)
    before = [s for s in found if s < cutoff]
    drop = before[:-1]  # the newest older one is how the source stood on the first kept day
    kept = {f.sha256 for s in found if s not in drop for f in read_manifest(vault, source, s).files}
    if not found:
        return []  # objects of a first copy that has not finished
    spare = [k for k in vault.files(f"{source}/objects/") if k.rpartition("/")[2] not in kept]
    return [f"{source}/manifests/{s}.json" for s in drop] + sorted(spare)


def region_of(endpoint: str) -> str:
    """The region a signature names: in B2's and Amazon's host names (s3.us-west-004....), 'auto'
    for R2."""
    m = re.match(r"https://s3\.([a-z0-9-]+)\.", endpoint)
    return m.group(1) if m else "auto"


def _shard(text: str) -> tuple[int, int]:
    part, of = (int(x) for x in text.split("/"))
    if not 1 <= part <= of:
        raise ValueError(text)
    return part, of


def open_vault(where: str) -> Vault:
    if where.startswith("s3://"):
        env = {k: os.environ.get(k, "") for k in ("BACKUP_S3_ENDPOINT", "BACKUP_S3_KEY_ID",
                                                  "BACKUP_S3_SECRET")}  # fmt: skip
        if unset := [k for k, v in env.items() if not v]:
            raise BackupError(f"set {', '.join(unset)}")
        return S3Vault(env["BACKUP_S3_ENDPOINT"], where.removeprefix("s3://").strip("/"),
                       env["BACKUP_S3_KEY_ID"], env["BACKUP_S3_SECRET"],
                       region_of(env["BACKUP_S3_ENDPOINT"]))  # fmt: skip
    return FolderVault(Path(where))


def plan(store: Store, vault: Vault | None, only: Iterable[str] | None = None) -> dict[str, int]:
    """What a run would read from the lake, from listings alone."""
    names = sorted(only) if only else [s for s in lake_sources(store) if s not in REBUILDABLE]
    total = {"sources": len(names), "files": 0, "bytes": 0, "to_copy": 0, "to_copy_bytes": 0}
    for s in names:
        now = lake_files(store, s)
        same = _known(now, latest(vault, s) if vault else None)
        total["files"] += len(now)
        total["bytes"] += sum(size for size, _ in now.values())
        total["to_copy"] += len(now) - len(same)
        total["to_copy_bytes"] += sum(size for p, (size, _) in now.items() if p not in same)
    return total


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.backup")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "run", "verify", "restore", "prune"):
        p = sub.add_parser(name)
        p.add_argument("--vault", required=name != "plan", help="a folder, or s3://<bucket>")
        if name in ("plan", "run", "verify", "prune"):
            p.add_argument("--only", nargs="*", help="limit to these source ids")
        if name == "run":
            p.add_argument("--shard", type=_shard, default=(1, 1), help="e.g. 2/4")
            p.add_argument("--max-gb", type=float, help="stop before reading more than this")
        if name == "verify":
            p.add_argument(
                "--read", action="store_true", help="read every object, not only list it"
            )
        if name == "restore":
            p.add_argument("--source", required=True)
            p.add_argument(
                "--on", type=date.fromisoformat, help="a UTC day (default: the last copy)"
            )
            p.add_argument("--to", type=Path, required=True, help="a new folder")
        if name == "prune":
            p.add_argument("--yes", action="store_true", help="delete (default: only count)")
    args = ap.parse_args(argv)
    now = datetime.now(UTC)
    try:
        vault = open_vault(args.vault) if args.vault else None
        if args.cmd in ("plan", "run"):
            store = Store(base_url=os.environ.get("SUPABASE_STORAGE_URL", DEFAULT_URL),
                          key=os.environ.get("SUPABASE_SECRET_KEY") or None)  # fmt: skip
            if args.cmd == "plan":
                if vault is None:
                    print(json.dumps(plan(store, None, args.only)))
                    return 0
                meter = Meter(store.transport, vault)
                try:
                    print(json.dumps(plan(replace(store, transport=meter), vault, args.only)))
                finally:
                    meter.close()
                return 0
            assert vault is not None
            limit = None if args.max_gb is None else int(args.max_gb * 1e9)
            r = run(store, vault, now, args.only, shard=args.shard, max_bytes=limit)
            print(f"read {r.read_bytes:,} bytes of the lake; all runs so far {r.all_read_bytes:,} "
                  f"of the {READ_LIMIT:,} allowed")  # fmt: skip
            print(f"copied {r.copied} files, {r.copied_bytes:,} bytes; saved {len(r.saved)}, "
                  f"unchanged {len(r.unchanged)}, failed {len(r.failed)}")  # fmt: skip
            for s, n in r.lost_files.items():
                print(f"{s}: {n} files are gone since the last copy (kept for {KEEP_DAYS} days)")
            for s in r.vanished:
                print(f"{s}: no longer in the lake (its last copy is kept)")
            if r.left:
                print(f"{len(r.left)} sources left for another run: the read limit is reached")
            return 1 if r.failed or r.left else 0
        assert vault is not None
        if args.cmd == "restore":
            m = restore(vault, args.source, args.to, args.on)
            print(f"{m.source} as saved {m.taken_at}: {len(m.files)} files, all checked, "
                  f"in {args.to}")  # fmt: skip
            return 0
        names = args.only or vault_sources(vault)
        if args.cmd == "verify":
            bad = verify(vault, names, args.read)
            for s, wrong in bad.items():
                print(f"{s}: {len(wrong)} problems, first: {wrong[0]}")
            print(f"checked {len(names)} sources, {len(bad)} with problems")
            return 1 if bad or not names else 0
        count = 0
        for s in names:
            keys = prunable(vault, s, now)
            count += len(keys)
            if args.yes:
                vault.delete(keys)
        print(f"{'deleted' if args.yes else 'would delete'} {count} old files")
        return 0
    except BackupError as exc:
        print(f"backup: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
