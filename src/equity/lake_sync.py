"""Keep the parcel lake in object storage (a Supabase Storage bucket), so a build can stop on one
machine and continue on another.

    uv run python -m equity.lake_sync push                  # upload new or changed lake files
    uv run python -m equity.lake_sync push --prune-finished # ...then drop local Parquet of
                                                            #    finished sources once stored
    uv run python -m equity.lake_sync push --watch 300      # keep pushing every 5 minutes
    uv run python -m equity.lake_sync pull-state            # fetch plans and part markers only

`pull-state` is all a fresh machine needs to resume: a source's plan and its finished-part
markers say what is left to build. Parquet parts stay in storage until something reads them.

What storage has finished is what a source's _state.json says, plus any marker beside it whose
files are stored (stored_state). push keeps that true at every moment, so it can be stopped
anywhere: data first, then the marker that calls it finished, then the state. It refuses a copy
that lacks something storage has finished (PushReport.behind), and pull-state always makes such a
copy level again; what the copy held instead is moved to data/set_aside, not deleted.
tests/test_loader_simulation.py runs made-up machines against these rules.

With LAKE_LOCKS=1, push takes a source's lock (equity.source_lock) before it changes anything
stored of it, so of two loaders of one source the second is refused and told who holds it.

Credentials: the bucket's secret key comes from SUPABASE_SECRET_KEY. When it is unset, requests
go out without one (a proxy that injects the key, as in the cloud session, still works).
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import re
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import IO, Any

from equity import lake_pack

DEFAULT_URL = "https://xxdygfwpeijrrpggqpbi.supabase.co/storage/v1"
BUCKET = "lake"
# The project's global file size limit is 5 GB (5,368,709,120 bytes), the most a standard
# (non-resumable) upload takes. Larger files are reported, not sent.
MAX_BYTES = 4_900_000_000
# Small files that describe a source's build state; push also bundles them, with every
# finished-part marker, into one _state.json per source so a fresh machine needs one download.
# A hosted recorder the county's site refused (equity.lake.note_refusal): not built again until
# the owner says so. Stored with the state, so every machine sees it.
STOPPED = "_stopped.json"
STATE_FILES = (
    STOPPED,
    "_plan.json",
    "_counts.json",
    "_offloaded",
    "_refreshed.json",
    "_change_marker.json",  # equity.change_gate: the last build's edit markers
    "_refresh_failed.json",  # equity.refresh: tries since the last accepted build
    "_withdrawn.json",  # WITHDRAWN
)
BUNDLE = "_state.json"
# Local only, never stored: this folder's Parquet was downloaded, not built whole here, so what
# is missing locally says nothing about what storage should hold (push --mirror skips it).
PULLED = "_pulled"
# Set by refresh when a source could not be prepared, read by refresh.finish.
START_FAILED = "_start_failed"
# Set by refresh.start when it resets a finished source, cleared when refresh.finish accepts the
# new build: until then push stores nothing of it, so storage keeps the last good one whole. A
# poll (its text is ADDS) only adds rows: once built it is stored even if finish never ran.
UNACCEPTED = "_unaccepted"
ADDS = "poll"
FAILED = "_refresh_failed.json"
# The lock this folder's loader holds on its source (equity.source_lock), so each push of a
# --watch, and the last push after it, is known to be the same loader's.
LOCK = "_lock.json"
# The lock it was asking storage for: a loader stopped before the answer finds out here whether
# it got it.
ASKED = "_lock_asked.json"
# The stored state this copy was last level with (note_level). While storage still holds that
# state, whatever changed here since was done to it on purpose, and may be stored.
BASE = "_base.json"
LOCAL_ONLY = (PULLED, START_FAILED, UNACCEPTED, LOCK, ASKED, BASE)
PLAN = "_plan.json"
COUNTS = "_counts.json"
REFRESHED = "_refreshed.json"
# In the stored state from the moment a rebuild starts to replace a finished build until it has:
# the old build's counts. A source with it and no counts is a refresh whose upload stopped, not a
# first load that is still going on.
WITHDRAWN = "_withdrawn.json"
PARTS = "_parts/"
# Requests in flight at once. Storage answers 429 now and then; each call retries with backoff.
WORKERS = 12
# A match run's thousands of small parts: GitHub's runners took about 10 seconds a file, so New
# York's 14,264 files took 3.5 hours at 12 at a time. Files are up to 34 MB, held in memory.
PULL_WORKERS = 48
OFFLOADED_NOTE = "parquet parts are in object storage under this source id\n"

# A request body is bytes, or a Path whose file is streamed from disk (opened afresh on each
# attempt, so a retry resends it whole).
Body = bytes | Path | None
Transport = Callable[[str, str, Body, dict[str, str]], bytes]


def urllib_transport(method: str, url: str, data: Body, headers: dict[str, str]) -> bytes:
    if isinstance(data, Path):
        with data.open("rb") as fh:
            sized = {**headers, "Content-Length": str(data.stat().st_size)}
            req = urllib.request.Request(url, data=fh, method=method, headers=sized)  # noqa: S310
            return _send(req)
    return _send(urllib.request.Request(url, data=data, method=method, headers=headers))  # noqa: S310


@cache
def _tls() -> ssl.SSLContext:
    """One TLS context for every request: loading the CA bundle each time costs more CPU than
    a small download."""
    return ssl.create_default_context()


def _send(req: urllib.request.Request) -> bytes:
    with urllib.request.urlopen(req, timeout=600, context=_tls()) as resp:  # noqa: S310
        body: bytes = resp.read()
        return body


@dataclass
class Store:
    base_url: str = DEFAULT_URL
    bucket: str = BUCKET
    key: str | None = None
    transport: Transport = urllib_transport
    retries: int = 5
    sleep: Callable[[float], None] = time.sleep
    log: Callable[[str], None] = field(default=print)

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        h = dict(extra or {})
        if self.key:
            h["apikey"] = self.key
            h["Authorization"] = f"Bearer {self.key}"
        return h

    def _call(self, method: str, url: str, data: Body, headers: dict[str, str]) -> bytes:
        for attempt in range(self.retries + 1):
            try:
                return self.transport(method, url, data, self._headers(headers))
            # HTTPException: a connection cut off partway through a file (IncompleteRead) is
            # not an OSError.
            except (OSError, http.client.HTTPException) as exc:
                if attempt == self.retries:
                    raise
                self.log(f"retry {method} {url}: {exc}")
                self.sleep(2**attempt)
        raise AssertionError("unreachable")  # pragma: no cover

    def list_dir(self, prefix: str) -> tuple[dict[str, int], list[str]]:
        """({file name: size}, [sub-folder names]) directly under prefix."""
        files, dirs = self.list_files(prefix)
        return {name: size for name, (size, _) in files.items()}, dirs

    def list_files(self, prefix: str) -> tuple[dict[str, tuple[int, str | None]], list[str]]:
        """list_dir with each file's MD5 beside its size (None when storage gives none: the
        eTag of a file sent in several pieces is not an MD5)."""
        files, dirs = self.list_tags(prefix)
        return {n: (size, tag if re.fullmatch(r"[0-9a-f]{32}", tag) else None)
                for n, (size, tag) in files.items()}, dirs  # fmt: skip

    def list_tags(self, prefix: str) -> tuple[dict[str, tuple[int, str]], list[str]]:
        """list_dir with each file's eTag beside its size ('' when storage gives none): it
        changes whenever the file's content does."""
        files: dict[str, tuple[int, str]] = {}
        dirs: list[str] = []
        offset = 0
        while True:
            body = json.dumps({"prefix": prefix, "limit": 1000, "offset": offset}).encode()
            rows = json.loads(self._call("POST", f"{self.base_url}/object/list/{self.bucket}",
                                         body, {"Content-Type": "application/json"}))  # fmt: skip
            for r in rows:
                meta = r.get("metadata")
                if meta:
                    etag = str(meta.get("eTag") or "").strip('"')
                    files[r["name"]] = (int(meta.get("size") or 0), etag)
                else:
                    dirs.append(r["name"])
            if len(rows) < 1000:
                return files, dirs
            offset += 1000

    def upload(self, key: str, data: bytes | Path) -> None:
        """Store data under key. A Path is streamed from disk, never read whole into memory."""
        self._call("POST", f"{self.base_url}/object/{self.bucket}/{key}", data,
                   {"Content-Type": "application/octet-stream", "x-upsert": "true"})  # fmt: skip

    def download(self, key: str) -> bytes:
        return self._call("GET", f"{self.base_url}/object/{self.bucket}/{key}", None, {})

    def delete(self, keys: list[str]) -> None:
        for i in range(0, len(keys), 1000):
            body = json.dumps({"prefixes": keys[i : i + 1000]}).encode()
            self._call("DELETE", f"{self.base_url}/object/{self.bucket}", body,
                       {"Content-Type": "application/json"})  # fmt: skip


# Seconds the last push of a load waits before it asks again for a source another loader holds.
LOCK_WAITS = (15.0, 45.0, 120.0)


class LockedError(RuntimeError):
    """Another loader holds the source."""


class BehindError(RuntimeError):
    """Storage has finished something this copy lacks: the files that say so."""

    def __init__(self, names: list[str]) -> None:
        super().__init__(", ".join(names))
        self.names = names


@dataclass
class Guard:
    """This loader's lock on one source: taken at its first change, checked and pushed forward
    as the push goes on, and remembered in the source's folder between pushes."""

    store: Store
    src: Path
    holder: str
    checked: datetime | None = None

    def hold(self) -> None:
        from equity import source_lock

        # By the wall clock, as the lock lapses: a machine that was suspended must look again.
        now = source_lock._now()
        if self.checked and (now - self.checked).total_seconds() < source_lock.RECHECK:
            return
        note = self.src / LOCK
        asked = self.src / ASKED
        # The last loader here may have been stopped before it could note a lock it did get.
        if asked.exists():
            ours = asked.read_text()
            last = source_lock.current(self.store, self.src.name)
            if last and last.token == json.loads(ours)["token"]:
                write_whole(note, ours)
        mine = source_lock.Lock(**json.loads(note.read_text())) if note.exists() else None
        try:
            lock = source_lock.keep(
                self.store, self.src.name, self.holder, mine,
                lambda k: write_whole(asked, k.dump().decode()),
            )  # fmt: skip
        except LockedError:
            asked.unlink(missing_ok=True)
            raise
        write_whole(note, lock.dump().decode())
        asked.unlink(missing_ok=True)
        self.checked = now

    def release(self) -> None:
        from equity import source_lock

        note = self.src / LOCK
        if note.exists():
            source_lock.release(self.store, source_lock.Lock(**json.loads(note.read_text())))
            note.unlink()


@dataclass
class PushReport:
    uploaded: int = 0
    unchanged: int = 0
    deleted: list[str] = field(default_factory=list)
    held: list[str] = field(default_factory=list)  # refresh not accepted: stored build kept
    too_big: list[str] = field(default_factory=list)
    pruned: list[str] = field(default_factory=list)
    # Storage has finished parts this copy lacks: no stored part of the source was replaced.
    behind: dict[str, list[str]] = field(default_factory=dict)
    locked: list[str] = field(default_factory=list)  # another loader holds these: not stored
    refused: list[str] = field(default_factory=list)  # the names of those sources


def _same(path: Path, size: int, stored: tuple[int, str | None] | None) -> bool:
    """Whether storage holds this very file. Size alone is not enough: a state file with a new
    date in it is as long as the old one."""
    if stored is None or stored[0] != size:
        return False
    if stored[1] is None:
        return True
    with path.open("rb") as fh:
        return (
            hashlib.file_digest(fh, lambda: hashlib.md5(usedforsecurity=False)).hexdigest()
            == (stored[1])
        )


def _data_folders(src: Path) -> tuple[list[Path], list[Path]]:
    """A source's folders of data, and those of the index of known rows (equity.poll_index),
    which is stored after the state so that it never knows a part storage does not hold."""
    folders = sorted({p.parent for p in src.rglob("*") if p.is_file()} - {src, src / "_parts"})
    known = [d for d in folders if d.relative_to(src).parts[0] == "_known"]
    return [d for d in folders if d not in known], known


def download_all(store: Store, jobs: Iterable[tuple[str, Path]], workers: int | None = None) -> int:
    """Download (key, destination) pairs, several at a time. Each file appears under its name
    only when complete. Returns files written; the first failure is raised."""

    def one(job: tuple[str, Path]) -> None:
        key, dest = job
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".tmp")
        tmp.write_bytes(store.download(key))
        tmp.replace(dest)

    with ThreadPoolExecutor(workers or WORKERS) as pool:
        return sum(1 for _ in pool.map(one, list(jobs)))


def oversized_parts(src: Path) -> set[str]:
    """Part numbers with a Parquet file storage will not take (built before parts were split
    on export). Their markers stay out of the bundle, so another machine rebuilds them."""
    return {p.name.split(".")[0].split("_")[0]
            for p in src.glob("*/*.parquet") if p.stat().st_size > MAX_BYTES}  # fmt: skip


def write_whole(path: Path, text: str) -> None:
    """Write a file so that a stop at any moment leaves the old one or the new one."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text)
    tmp.replace(path)


def is_held(src: Path) -> bool:
    """Whether this is a refresh not yet accepted, which push must not store."""
    f = src / UNACCEPTED
    return f.exists() and not (f.read_text() == ADDS and (src / "_counts.json").exists())


def part_of(name: str) -> str:
    """'00012.parquet', its split chunk '00012_1.parquet' and '00012.json' are all part '00012'."""
    return name.split(".")[0].split("_")[0]


def _digest(text: str) -> str:
    return hashlib.md5(text.encode(), usedforsecurity=False).hexdigest()


def _json(text: str | None) -> Any:
    """What a state file says; None for one that is missing or cannot be read."""
    try:
        return json.loads(text) if text else None
    except ValueError:
        return None


@dataclass(frozen=True)
class Stored:
    """What storage has finished of a source."""

    tag: str | None  # the MD5 of its _state.json; None when it has none
    files: dict[str, str]  # state files and finished-part markers, by path in the folder
    beside: frozenset[str] = frozenset()  # markers the state does not name yet

    @property
    def markers(self) -> dict[str, str]:
        return {k.removeprefix(PARTS): v for k, v in self.files.items() if k.startswith(PARTS)}

    @property
    def made(self) -> str:
        """Changes when the source was built or refreshed again, for one without markers."""
        return _digest(self.files.get(COUNTS, "") + self.files.get(REFRESHED, ""))


def stored_state(store: Store, source: str) -> Stored:
    """The source's stored _state.json, and the markers stored beside it that it does not name:
    those of a push that was stopped before its state, or whose state another push wrote over.
    Such a marker counts only if it is for the plan's part of that number and that part's files
    are stored; an older push stored markers first, and a rebuild with fewer parts left some."""
    top, _ = store.list_dir(f"{source}/")
    files: dict[str, str] = {}
    tag = None
    if BUNDLE in top:
        text = store.download(f"{source}/{BUNDLE}").decode()
        files, tag = json.loads(text), _digest(text)  # of what was read: the listing is older
    elif PLAN in top:  # the first push was stopped before its state
        files = {PLAN: store.download(f"{source}/{PLAN}").decode()}
    plan = _json(files.get(PLAN)) or []
    longer = _with_parts_past_the_end(plan, files)
    if len(longer) > len(plan):
        plan, files[PLAN] = longer, json.dumps(longer, indent=1)
    names = [n for n in store.list_dir(f"{source}/{PARTS}")[0]
             if re.fullmatch(r"\d+\.json", n) and int(n[:-5]) < len(plan)
             and PARTS + n not in files]  # fmt: skip
    tables: dict[str, set[str]] = {}
    beside = set()
    for name in sorted(names):
        text = store.download(f"{source}/{PARTS}{name}").decode()
        marker = _json(text)
        if marker is None or marker.get("params", plan[int(name[:-5])]) != plan[int(name[:-5])]:
            continue
        if all(name[:-5] in _stored_parts(store, source, t, tables)
               for t, n in marker.get("counts", {}).items() if n):  # fmt: skip
            files[PARTS + name] = text
            beside.add(name)
    return Stored(tag, files, frozenset(beside))


def _with_parts_past_the_end(plan: list[Any], files: dict[str, str]) -> list[Any]:
    """The plan, with the days of the finished parts numbered just past its end. A state stored
    before pushes refused a shorter plan can have some; without this, the next days added to the
    plan take their numbers and their data."""
    out = list(plan)
    while plan and (day := (_json(files.get(f"{PARTS}{len(out):05d}.json")) or {}).get("params")):
        out.append(day)
    return out


def _stored_parts(store: Store, source: str, table: str, seen: dict[str, set[str]]) -> set[str]:
    if table not in seen:
        files = store.list_dir(f"{source}/{table}/")[0]
        seen[table] = {part_of(n) for n in files if n.endswith(".parquet")}
    return seen[table]


def another_fetch(marker: str, other: str) -> bool:
    """Whether two markers of one part are of two separate fetches of it (equity.lake.mark_part
    gives each fetch an id). Markers from before the ids are taken for the same fetch."""
    a, b = _json(marker) or {}, _json(other) or {}
    return bool(a.get("build") != b.get("build"))


def _try_lock(fh: IO[str]) -> None:
    """Take the system's lock on an open file; OSError when another program holds it. The matcher
    imports this module on Windows too, which has no fcntl."""
    if sys.platform == "win32":
        import msvcrt

        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def _folder(store: Store, src: Path) -> Iterator[None]:
    """One push or pull-state of a source at a time on this machine: each reads the folder and
    storage and then acts on both. The lock is the system's own, so it ends with its holder."""
    src.parent.mkdir(parents=True, exist_ok=True)
    with (src.parent / f".{src.name}.lock").open("w") as fh:
        while True:
            try:
                _try_lock(fh)
                break
            except (BlockingIOError, PermissionError):  # Linux's answer, Windows's
                store.sleep(1)
        yield


def _local_markers(src: Path) -> dict[str, str]:
    return {m.name: m.read_text() for m in sorted((src / "_parts").glob("*.json"))}


def _read(path: Path) -> str | None:
    return path.read_text() if path.exists() else None


def _base(src: Path) -> dict[str, Any]:
    base: dict[str, Any] = _json(_read(src / BASE)) or {}
    return base


def note_level(src: Path, stored: Stored) -> None:
    """Remember the stored state this copy now holds everything of."""
    if stored.tag:
        write_whole(src / BASE, json.dumps({
            "state": stored.tag, "plan": _digest(stored.files.get(PLAN, "")),
            "made": stored.made, "refreshed": _refreshed_at(stored.files),
            "parts": sorted(stored.markers), "stopped": STOPPED in stored.files,
        }, sort_keys=True))  # fmt: skip


@dataclass(frozen=True)
class Copy:
    """A local copy's state files and markers, and the stored state it was made from, as they
    were at one moment: a build or a pull-state may be writing the folder beside us."""

    files: dict[str, str]
    base: dict[str, Any]


def local_copy(src: Path) -> Copy:
    base = _base(src)  # read first: pull-state writes it last
    return Copy(state_files(src), base)


def _missing(copy: Copy, stored: Stored) -> list[str]:
    """The state files and markers of `stored` that a copy lacks, or has of another fetch.

    A copy that lacks some is partial (a new machine, a queue restarted after a stop) or was
    overtaken. Built and pushed, it would upload its own fetch of those days over the stored
    ones: six sources lost their earlier fetches that way on 2026-12-25."""
    mine, base = copy.files, copy.base
    if base and base["state"] == stored.tag:  # made from it: only what was stored since counts
        return sorted(n for n in stored.beside if PARTS + n not in mine
                      or another_fetch(stored.files[PARTS + n], mine[PARTS + n]))  # fmt: skip
    lacks = sorted(n for n, text in stored.markers.items()
                   if PARTS + n not in mine or another_fetch(text, mine[PARTS + n]))  # fmt: skip
    if stored.markers or base:
        plan, theirs = _json(mine.get(PLAN)), _json(stored.files.get(PLAN))
        # Storage's plan as it was, unchanged here: what it no longer has was given up on purpose.
        recut = bool(base) and base["plan"] == _digest(mine.get(PLAN, "")) and plan != theirs
        if plan is not None and theirs is not None and (recut or plan[: len(theirs)] != theirs):
            lacks.append(PLAN)
        elif plan == theirs and COUNTS in stored.files and COUNTS not in mine:
            lacks.append(COUNTS)  # finished since: this copy would store it as unfinished
    if _refreshed_at(stored.files) > _refreshed_at(mine) and not _built_longer(copy, stored):
        lacks.append(REFRESHED)
    if base and not stored.markers and COUNTS in stored.files and base["made"] != stored.made:
        lacks.append(COUNTS)
    if (not base and not stored.markers and COUNTS in stored.files and COUNTS in mine
            and stored.files[COUNTS] != mine[COUNTS]):  # fmt: skip
        lacks.append(COUNTS)  # nothing says which of the two is the older
    return list(dict.fromkeys(lacks))


def _built_longer(copy: Copy, stored: Stored) -> bool:
    """Whether a copy never level with storage is a finished build of every planned day there and
    more. No older copy of a source has more days than its last refresh, so this one was built by
    hand since."""
    plan, theirs = (_json(f.get(PLAN)) or [] for f in (copy.files, stored.files))
    return (not copy.base and COUNTS in copy.files and bool(theirs)
            and len(plan) > len(theirs) and plan[: len(theirs)] == theirs)  # fmt: skip


def _dropped(copy: Copy, stored: Stored) -> list[str]:
    """[PLAN] when the plan here gives the number of a stored part to another day, and that part's
    day is finished under no other number in this copy: storing it would delete the only copy of
    that day. A re-cut plan (equity.lake.replan) has every finished part, renumbered."""
    plan = _json(copy.files.get(PLAN))
    if plan is None:
        return []
    here = {k: v for k, v in copy.files.items() if k.startswith(PARTS)}
    for name, text in stored.markers.items():
        i, was = int(part_of(name)), _json(text) or {}
        day = was.get("params")
        if i < len(plan) and (day is None or day == plan[i]):
            continue
        # An old marker that says no day is known by its text.
        kept = any(v == text if day is None else (_json(v) or {}).get("params") == day
                   for k, v in here.items() if k != PARTS + name)  # fmt: skip
        if any(was.get("counts", {}).values()) and not kept:
            return [PLAN]
    return []


def stored_ahead(store: Store, src: Path) -> list[str]:
    """What storage has finished of this source that the local copy lacks (_missing).
    `pull-state --only <id>` brings it, after which a build skips those days."""
    copy = local_copy(src)
    if copy.base:  # the usual case: storage is as this copy left it, and nothing need be read
        top, _ = store.list_tags(f"{src.name}/")
        if (BUNDLE in top and top[BUNDLE][1] == copy.base["state"]
                and all(PARTS + n in copy.files
                        for n in store.list_dir(f"{src.name}/{PARTS}")[0])):  # fmt: skip
            return []
    stored = stored_state(store, src.name)
    if _newer_rebuild(src, copy, stored):
        return []  # it is to replace what storage has
    return _missing(copy, stored)


def state_files(src: Path) -> dict[str, str]:
    """Every state file and _parts marker as they are now, by relative path. A part with a file
    too big for storage is left out, as if unfinished."""
    files = {n: (src / n).read_text() for n in STATE_FILES if (src / n).exists()}
    if COUNTS in files:
        files.pop(WITHDRAWN, None)  # finished since
    skip = oversized_parts(src)
    return files | {PARTS + n: text for n, text in _local_markers(src).items()
                    if n.removesuffix(".json") not in skip}  # fmt: skip


def _dump(files: dict[str, Any]) -> str:
    return json.dumps(files, sort_keys=True)


def write_bundle(src: Path) -> None:
    """Write src/_state.json from the state files and markers here."""
    if files := state_files(src):
        (src / BUNDLE).write_text(_dump(files))


def _delete_stale(store: Store, src: Path) -> list[str]:
    """Delete the stored table Parquet that is not in this whole local build."""
    _, folders = store.list_dir(f"{src.name}/")
    stale = [
        f"{src.name}/{table}/{name}"
        for table in sorted(folders) if not table.startswith("_")
        for name in sorted(store.list_dir(f"{src.name}/{table}/")[0])
        if name.endswith(".parquet") and not (src / table / name).exists()
    ]  # fmt: skip
    if stale:
        store.delete(stale)
    return stale


def _store_failure(store: Store, src: Path) -> None:
    """Add a held source's record of failed tries to its stored state, whatever that is now."""
    if not (src / FAILED).exists() or BUNDLE not in store.list_dir(f"{src.name}/")[0]:
        return
    old = store.download(f"{src.name}/{BUNDLE}").decode()
    kept: dict[str, str] = json.loads(old)
    kept[FAILED] = (src / FAILED).read_text()
    store.upload(f"{src.name}/{BUNDLE}", _dump(kept).encode())
    if _base(src).get("state") == _digest(old):  # our own change: still level with storage
        note_level(src, Stored(_digest(_dump(kept)), kept))


OVERTAKEN = "health/overtaken/"  # <source>.json: how many refreshes running were skipped


def count_overtaken(store: Store, stored: Iterable[str], skipped: Iterable[str]) -> None:
    """After a refresh's push: count one more for a source it skipped because another loader had
    taken it further, and start again from none for one it stored. equity.alarms reports a source
    skipped several times running. Kept apart from the source's own state: that is being written
    by the other loader at this very moment, whose push would fail or lose what it stored."""
    noted = store.list_dir(OVERTAKEN)[0]
    today = datetime.now(UTC).date().isoformat()
    for name, more in [*((n, 0) for n in sorted(stored)), *((n, 1) for n in sorted(skipped))]:
        key = f"{OVERTAKEN}{name}.json"
        old = _json(store.download(key).decode()) if f"{name}.json" in noted else None
        times = (old or {}).get("times", 0)
        if more or times:
            since = old["since"] if old and times else today
            new = {"times": times + 1 if more else 0, "since": since, "on": today}
            store.upload(key, _dump(new).encode())


def _is_whole(src: Path) -> bool:
    """Whether this folder is a finished build with every file of it here, so that what is not
    here is not part of it: not one whose Parquet was offloaded, pulled, or partly built
    elsewhere, nor a polled feed or an extended index, whose refreshes only add rows."""
    if any((src / n).exists() for n in ("_offloaded", PULLED)) or not (src / COUNTS).exists():
        return False
    if (_json(_read(src / REFRESHED)) or {}).get("mode") in ("append", "extend"):
        return False
    return not _files_missing(src) and any(src.glob("*/*.parquet"))


def _newer_rebuild(src: Path, copy: Copy, stored: Stored) -> bool:
    """Whether this copy is an accepted rebuild that is not stored yet, refreshed later than what
    storage holds. It is stored as a mirror push would, whatever the command says, so that no day
    of the old build is left among the new. A copy that was never level with storage (no base) may
    be an old one, whatever its date: only --mirror stores that over another build."""
    at = _refreshed_at(copy.files)
    if _carried(copy.files) and copy.base.get("state") != stored.tag:
        return False  # what storage holds more may be days added since
    return (bool(copy.base) and at != copy.base.get("refreshed", "")
            and at > _refreshed_at(stored.files) and _is_whole(src))  # fmt: skip


def _carried(files: dict[str, str]) -> bool:
    """Whether the last refresh found nothing new and only dated the build again
    (equity.refresh.carry), so that its date says nothing of a rebuild here."""
    return bool((_json(files.get(REFRESHED)) or {}).get("unchanged"))


def _files_missing(src: Path) -> list[str]:
    """The markers of parts here that count rows in a table and have no file of it here."""
    held = {d.name: {part_of(p.name) for p in d.glob("*.parquet")} for d in src.glob("[!_]*/")}
    return [PARTS + name for name, text in _local_markers(src).items()
            if any(n and part_of(name) not in held.get(table, ())
                   for table, n in (_json(text) or {}).get("counts", {}).items())]  # fmt: skip


def _refreshed_at(files: dict[str, str]) -> str:
    return str((_json(files.get(REFRESHED)) or {}).get("at") or "")


def push(
    store: Store,
    lake: Path,
    prune_finished: bool = False,
    only: frozenset[str] | None = None,
    mirror: bool = False,
    holder: str | None = None,
    keep_locks: bool = False,
) -> PushReport:
    """Upload every lake file that storage lacks or holds with other content. With
    prune_finished, a finished source (has _counts.json) whose Parquet parts are all stored
    loses its local Parquet and gets an _offloaded marker. `only` limits the push to those
    sources, so parallel loaders never upload another loader's (stale) state. With mirror
    (needs `only`), a finished source's stored table Parquet that is not in the local lake is
    deleted, after its data is stored and before its state is: for a source rebuilt whole here
    (equity.refresh), so storage holds no part the new build did not make. A source that is not
    all here (_is_whole) is never mirrored: a file missing locally may only not have been
    downloaded. A source whose refresh has not been accepted (is_held) keeps its stored build:
    only the record of the failed try is stored. A source whose stored build has finished
    parts the local copy lacks (stored_ahead) is not pushed at all, so a partial copy never
    replaces a fuller stored one; a mirror push is exempt, being a whole rebuild by design,
    unless storage has changed since this copy was level with it and this is no later refresh.
    With holder (who is loading, for others to read), each source is changed only under its lock:
    one that another loader holds is left as it is and reported. keep_locks holds the locks after
    an unfinished source's push, for a loader that will push it again (--watch)."""
    if mirror and only is None:
        raise ValueError("mirror needs `only`: it deletes stored parts missing locally")
    report = PushReport()
    sources = [d for d in sorted(lake.iterdir()) if d.is_dir() and (only is None or d.name in only)]
    # Its files here are packs of the stored ones (equity.lake_pack): storing them would store
    # every row twice.
    sources = [d for d in sources if not (d / lake_pack.PACKED).exists()]
    held = [d for d in sources if is_held(d)]
    report.held = [d.name for d in held]
    sources = [d for d in sources if d not in held]
    sent: dict[Path, int] = {}

    def push_source(src: Path) -> PushReport:
        done = PushReport()
        guard = Guard(store, src, holder) if holder else None
        remote: dict[Path, dict[str, int]] = {}
        for attempt in range(3):
            try:
                with _folder(store, src):
                    _SourcePush(store, src, mirror, guard, done, remote, sent).run()
            except LockedError as exc:
                done.locked.append(str(exc))
                done.refused.append(src.name)
                return done
            except BehindError as exc:
                done.behind[src.name] = exc.names
            except FileNotFoundError:  # a build or a pull-state moved files meanwhile: look again
                if attempt == 2:
                    raise
                continue
            break
        if guard and (done.behind or not keep_locks or (src / COUNTS).exists()):
            guard.release()
        return done

    with ThreadPoolExecutor(WORKERS) as pool:
        # Not pool.map: when one source fails it cancels the sources not yet started.
        pushes = [pool.submit(push_source, src) for src in sources]
        wait(pushes)
        done_of = {src: p.result() for src, p in zip(sources, pushes, strict=True)}
        for done in done_of.values():
            report.uploaded += done.uploaded
            report.unchanged += done.unchanged
            report.too_big.extend(done.too_big)
            report.deleted.extend(done.deleted)
            report.behind |= done.behind
            report.locked.extend(done.locked)
            report.refused.extend(done.refused)
    for src in held:
        _store_failure(store, src)
    if prune_finished:
        for src in (d for d in sources if (d / COUNTS).exists()
                    and not done_of[d].locked and not done_of[d].behind):  # fmt: skip
            parts = list(src.glob("*/*.parquet"))
            # Only what this push saw stored or stored itself: a build beside it may have finished
            # more parts since, and storage may hold another build's file of that name and size.
            if parts and all(sent.get(p) == p.stat().st_mtime_ns for p in parts):
                for p in parts:
                    p.unlink()
                (src / "_offloaded").write_text(OFFLOADED_NOTE)
                store.upload(f"{src.name}/_offloaded", OFFLOADED_NOTE.encode())
                report.pruned.append(src.name)
    return report


# While it uploads, a push looks this often whether another one has stored its state meanwhile.
LOOK_AGAIN_S = 5.0


@dataclass
class _SourcePush:
    """One source's push, in an order that is safe to stop anywhere (run)."""

    store: Store
    src: Path
    mirror: bool
    guard: Guard | None
    done: PushReport
    remote: dict[Path, dict[str, int]]  # this source's: {folder: {stored file: size}}
    # shared by the push: {file storage holds as it is here: when it was written}
    sent: dict[Path, int]
    whole: bool = False  # whether this copy replaces all of the source
    # the markers beside the state when this push began, with their tags
    began: dict[str, tuple[int, str]] = field(default_factory=dict)
    looked: float = 0.0  # when _not_overtaken last asked storage

    def run(self) -> None:
        src, store = self.src, self.store
        # The state as it is now: a build running beside this push may finish more parts
        # meanwhile, whose files the listing below would not have seen.
        copy = local_copy(src)
        state = dict(copy.files)
        if state:
            (src / BUNDLE).write_text(_dump(state))
        whole = self.whole = self._replaces(copy)
        folders, known = _data_folders(src)
        changed = [p for folder in folders for p in self._changed(folder)]
        top, parts = self._listing()
        if self.guard and (whole or changed or self._state_differs(state, top, parts)):
            self.guard.hold()
            top, parts = self._listing()  # another loader may have stored something since
        self.began = dict(parts)
        tag = top[BUNDLE][1] if BUNDLE in top else None
        numbers = {part_of(p.name) for p in changed if p.suffix == ".parquet"}
        stale, stored = self._make_room(copy, whole, tag, parts, numbers)
        # Parts past the end of a rebuild that is cut like the old one stand in no file's way:
        # storage keeps all of the old build until the new one's data is there.
        past = whole and bool(stale) and all(int(n) >= self._planned(state) for n in stale)
        if stale and not past:
            stored = self._withdraw(state, stored, parts, numbers, stale)
        elif left_over := self._left_over(stored, parts, numbers, []):
            self._delete_markers(left_over, parts)
        changed, left_out = self._store_data(changed, state, stored)
        for number in self._settle(changed, stored):
            state.pop(f"{PARTS}{number}.json", None)
        if whole or left_out:
            self._not_overtaken(state, stored.tag, changed)
        if whole:  # the data is stored, the state that names it is not yet
            self._hold()
            if past:
                self._delete_markers([f"{n}.json" for n in stale if f"{n}.json" in parts], parts)
                stored = self._withdraw(state, stored, parts, numbers, stale)
            self.done.deleted = _delete_stale(store, src)
        elif stale:
            self._hold()
            self._delete_parts(stale)
        if STOPPED in stored.files and STOPPED not in state and not copy.base.get("stopped"):
            state[STOPPED] = stored.files[STOPPED]  # refused elsewhere, which this copy never knew
            write_whole(src / STOPPED, state[STOPPED])
        # Never call a part finished before its data, nor one storage has given up since.
        for name in self._unstored(state, stored):
            del state[name]
            state.pop(COUNTS, None)
        # The plan first: the first push of a source may be stopped before its state.
        for name in (PLAN, *sorted(n for n in state if n.startswith(PARTS))):
            if name in state:
                there = parts.get(name[len(PARTS) :]) if name != PLAN else top.get(PLAN)
                self._upload_text(name, state[name], there)
        for p in sorted(p for p in src.iterdir() if p.is_file()):
            if p.name in (PLAN, BUNDLE, *LOCAL_ONLY) or p.suffix in (".tmp", ".part"):
                continue
            if p.name in state:
                self._upload_text(p.name, state[p.name], top.get(p.name))
            elif p.name not in STATE_FILES:
                size, md5 = top.get(p.name, (-1, ""))
                self._upload(p, (size, md5) if size >= 0 else None)
        if changed:
            self._settle(changed, stored, state)
        if state:
            self._store_state(state, stored.tag, changed)
        if whole:
            old = [f"{src.name}/{PARTS}{n}" for n in sorted(parts) if PARTS + n not in state]
            if old:
                store.delete(old)
        for folder in known:
            for p in self._changed(folder):
                self._upload(p)

    def _replaces(self, copy: Copy) -> bool:
        """Whether this push is to leave storage with this build and nothing else."""
        if self.mirror:
            return _is_whole(self.src)
        if _refreshed_at(copy.files) == copy.base.get("refreshed", ""):
            return False  # nothing need be read
        return _newer_rebuild(self.src, copy, stored_state(self.store, self.src.name))

    def _listing(self) -> tuple[dict[str, tuple[int, str]], dict[str, tuple[int, str]]]:
        """Storage's files at the top of the source, and its markers, with their tags."""
        name = self.src.name
        return self._top(), self.store.list_tags(f"{name}/{PARTS}")[0]

    def _top(self) -> dict[str, tuple[int, str]]:
        """Storage's files at the top of the source. A file sent in several pieces has a tag that
        is no MD5, so the two that can be that large, and are compared by it, are read."""
        top, _ = self.store.list_tags(f"{self.src.name}/")
        for name in (BUNDLE, PLAN):
            if name in top and not re.fullmatch(r"[0-9a-f]{32}", top[name][1]):
                text = self.store.download(f"{self.src.name}/{name}").decode()
                top[name] = (top[name][0], _digest(text))
        return top

    def _store_data(self, changed: list[Path], state: dict[str, str], stored: Stored
                    ) -> tuple[list[Path], bool]:  # fmt: skip
        """Upload the changed files, looking now and then whether another push has stored its state
        meanwhile. From then on the parts it stored anew are left to it, except those begun here:
        they are finished, for a part must not be half one fetch and half another. Returns the
        files that are now this push's, and whether any was left out."""
        theirs: dict[str, str] | None = None
        begun = {part_of(p.name) for p in self._ours(changed)}
        kept = []
        for p in changed:
            if stored.tag is not None and time.monotonic() - self.looked >= LOOK_AGAIN_S:
                self.looked = time.monotonic()
                now = self._top().get(BUNDLE)
                if now is not None and now[1] != stored.tag:
                    theirs = json.loads(self.store.download(f"{self.src.name}/{BUNDLE}"))
            number = part_of(p.name)
            if (theirs is not None and p.parent.parent == self.src and number not in begun
                    and self._taken(number, theirs, state.get(PLAN), stored)):  # fmt: skip
                continue
            self._upload(p)
            begun.add(number)
            kept.append(p)
        return kept, len(kept) < len(changed)

    def _ours(self, changed: list[Path]) -> list[Path]:
        """The files of the parts of `changed` that this push stored, or found stored as they are
        here: an earlier try of it may have stored some."""
        touched = {part_of(p.name) for p in changed if p.parent.parent == self.src}
        return [p for d in self.remote if d.parent == self.src and d.is_dir()
                for p in d.iterdir() if part_of(p.name) in touched and p in self.sent]  # fmt: skip

    def _taken(self, number: str, theirs: dict[str, str], plan: str | None, was: Stored) -> bool:
        """Whether the state another push stored meanwhile (`theirs`) gives this part to another
        day than the plan here, or names a fetch of it that was not stored when we began."""
        name = f"{PARTS}{number}.json"
        i = int(number) if number.isdigit() else 0
        ours, now = (_json(text) or [] for text in (plan, theirs.get(PLAN)))
        if ours[i : i + 1] and now[i : i + 1] and ours[i] != now[i]:
            return True
        return (name in theirs and theirs[name] != was.files.get(name)
                and not _same_text(theirs[name], self.began.get(name[len(PARTS) :])))  # fmt: skip

    def _overtaken(self, tag: str | None) -> bool:
        """Whether another push has stored its state since this one looked. Two first loads (no
        tag) may each bring days of one plan, and are told apart at the end."""
        now = self._top().get(BUNDLE) if tag is not None else None
        return now is not None and now[1] != tag

    def _not_overtaken(self, state: dict[str, str], tag: str | None, changed: list[Path]) -> None:
        """Stop when overtaken: what this push would still delete is the other's."""
        if self._overtaken(tag):
            self._give_way(state, changed)
            raise BehindError([BUNDLE])

    def _settle(self, changed: list[Path], was: Stored,
                state: dict[str, str] | None = None) -> set[str]:  # fmt: skip
        """Look again once the data is stored, and once more when its markers are (`state`):
        without the locks, another push may have stored its own files of the same parts meanwhile,
        and a part must not be half one fetch and half another. The parts stored from here are
        made whole again, data first. Nothing is deleted: a file of theirs that has no counterpart
        here (a table or a chunk this fetch has no rows for) stays beside ours, for a file deleted
        while others push may be one that a stored state names. A push that writes after the last
        look is not seen: only the locks (LAKE_LOCKS=1) stop that one. A part of which no file is
        ours any more stays theirs, once their state names it. Returns the numbers of those."""
        ours, left_out = self._ours(changed), set[str]()
        plan = _read(self.src / PLAN)
        for _ in range(3):
            # A file that a build here has written since belongs to a later push.
            mine = [p for p in ours if p.exists()
                    and p.stat().st_mtime_ns == self.sent[p]]  # fmt: skip
            again = []
            for folder in sorted({p.parent for p in mine}):
                there, _ = self.store.list_files(f"{self.src.name}/{folder.name}/")
                self.remote[folder] = {n: size for n, (size, _) in there.items()}
                again += [p for p in mine if p.parent == folder
                          and not _same(p, p.stat().st_size, there.get(p.name))]  # fmt: skip
            lost = {part_of(p.name) for p in again} - {
                part_of(p.name) for p in mine if p not in again}  # fmt: skip
            if lost and self._overtaken(was.tag):
                theirs = json.loads(self.store.download(f"{self.src.name}/{BUNDLE}"))
                left_out |= {n for n in lost if self._taken(n, theirs, plan, was)}
                ours, mine, again = ([p for p in ps if part_of(p.name) not in left_out]
                                     for ps in (ours, mine, again))  # fmt: skip
            for p in again:
                self._upload(p)
            marked = False
            if state is not None:
                _, there_now = self._listing()
                for number in sorted({part_of(p.name) for p in mine}):
                    name = f"{PARTS}{number}.json"
                    if name in state and not _same_text(state[name], there_now.get(name[7:])):
                        self._upload_text(name, state[name], None)
                        marked = True
            if state is None or not (again or marked):  # before the markers one look will do
                break
        # Still at it after three looks: whoever stores its state first stands.
        return left_out

    def _changed(self, folder: Path) -> list[Path]:
        """The files of a folder that storage lacks or holds with other content."""
        rel = f"{self.src.name}/{folder.relative_to(self.src).as_posix()}"
        stored, _ = self.store.list_files(rel + "/")
        self.remote[folder] = {name: size for name, (size, _) in stored.items()}
        out = []
        for p in sorted((p for p in folder.iterdir() if p.is_file()),
                        key=lambda p: (p.name == "_meta.json", p.name)):  # fmt: skip
            if p.suffix in (".tmp", ".part"):
                continue
            size, written = p.stat().st_size, p.stat().st_mtime_ns
            if _same(p, size, stored.get(p.name)):
                self.done.unchanged += 1
                self.sent[p] = written
            elif size > MAX_BYTES:
                self.done.too_big.append(f"{rel}/{p.name}")
            else:
                out.append(p)
        return out

    def _state_differs(self, state: dict[str, str], top: dict[str, tuple[int, str]],
                       parts: dict[str, tuple[int, str]]) -> bool:  # fmt: skip
        stored = {**top, **{PARTS + n: tag for n, tag in parts.items()}}
        texts = {**state, BUNDLE: _dump(state)} if state else {}
        return any(not _same_text(text, stored.get(name)) for name, text in texts.items())

    def _make_room(self, copy: Copy, whole: bool, tag: str | None,
                   parts: dict[str, tuple[int, str]], numbers: set[str],
                   ) -> tuple[list[str], Stored]:  # fmt: skip
        """Refuse a copy that lacks something storage has finished. When this one is there to
        replace parts by others (a rebuild cut otherwise or without some table, a re-cut plan),
        returns those parts' numbers, for _withdraw, and what storage has."""
        src, base, state = self.src, copy.base, copy.files
        if "parts" in base and base["state"] == tag and not whole:
            # Storage as we left it: nothing need be read. A marker that a push stopped half way
            # has deleted since is still in the state, and its data is still there.
            names = {*base["parts"], *parts}
            if (all(PARTS + n in state for n in names)
                    and base["plan"] == _digest(state.get(PLAN, ""))):  # fmt: skip
                return [], Stored(tag, {PARTS + n: state[PARTS + n] for n in names})
        stored = stored_state(self.store, src.name)
        if whole:
            ours, theirs = _refreshed_at(state), _refreshed_at(stored.files)
            # What another machine stored beside the state, stopped before it named it there.
            overtaken = bool(base) and (base["state"] != stored.tag or bool(_missing(copy, stored)))
            # No rebuild made here since it was level.
            old = _carried(state) or ours in (theirs, base.get("refreshed", ""))
            if ((base or ours) and ours < theirs) or (overtaken and old):
                raise BehindError(_missing(copy, stored) or [BUNDLE])
        elif lacks := _missing(copy, stored) or _dropped(copy, stored):
            raise BehindError(lacks)
        plan = _json(state.get(PLAN)) or []
        gone = []
        for name, text in stored.markers.items():
            i, was = int(part_of(name)), _json(text) or {}
            now = _json(state.get(PARTS + name)) or {}
            emptied = whole and any(n and not now.get("counts", {}).get(t)
                                    for t, n in was.get("counts", {}).items())  # fmt: skip
            if i >= len(plan) or was.get("params", plan[i]) != plan[i] or emptied:
                gone.append(name)
        return [part_of(n) for n in gone], stored

    @staticmethod
    def _planned(state: dict[str, str]) -> int:
        return len(_json(state.get(PLAN)) or [])

    def _withdraw(self, state: dict[str, str], stored: Stored, parts: dict[str, tuple[int, str]],
                  numbers: set[str], gone: list[str]) -> Stored:  # fmt: skip
        """Store a state that no longer calls these parts finished, and delete their markers:
        stopped half way, the source is unfinished and is read again, and no part passes for
        another. Returns what storage has now."""
        names = {f"{n}.json" for n in gone}
        left = {k: v for k, v in stored.files.items() if k not in (COUNTS, "_offloaded")
                and k.removeprefix(PARTS) not in names} | {PLAN: state[PLAN]}  # fmt: skip
        if COUNTS in stored.files and COUNTS in state:  # a finished build gives way to another
            left[WITHDRAWN] = stored.files[COUNTS]
        self._hold()
        self.store.upload(f"{self.src.name}/{BUNDLE}", _dump(left).encode())
        stored = Stored(_digest(_dump(left)), left)
        note_level(self.src, stored)
        self._delete_markers(self._left_over(stored, parts, numbers, gone), parts)
        return stored

    @staticmethod
    def _left_over(stored: Stored, parts: dict[str, tuple[int, str]], numbers: set[str],
                   gone: list[str]) -> list[str]:  # fmt: skip
        """Stored markers that no state names, of the parts given up or of a number this push
        stores a part of (`numbers`): an older push left them."""
        return [n for n in parts if PARTS + n not in stored.files
                and (part_of(n) in gone or part_of(n) in numbers)]  # fmt: skip

    def _delete_markers(self, names: list[str], parts: dict[str, tuple[int, str]]) -> None:
        if names:
            self._hold()
            self.store.delete([f"{self.src.name}/{PARTS}{n}" for n in sorted(names)])
            for n in names:
                del parts[n]

    def _delete_parts(self, numbers: list[str]) -> None:
        """Delete stored files of these part numbers that are not here: what they held is
        stored under other numbers now (equity.lake.replan needs every finished part local)."""
        old = [f"{self.src.name}/{folder.name}/{name}"
               for folder in sorted(self.remote) if folder.parent == self.src
               and not folder.name.startswith("_")
               for name in sorted(self.remote[folder])
               if name.endswith(".parquet") and part_of(name) in numbers
               and not (folder / name).exists()]  # fmt: skip
        if old:
            self.store.delete(old)
            self.done.deleted.extend(old)

    def _unstored(self, state: dict[str, str], stored: Stored) -> list[str]:
        """The markers here that storage does not have, and whose files this push did not find
        both here and stored. A stored file of that number alone may be another build's."""
        both = {
            folder.name: {part_of(n) for n in names if (folder / n).exists()}
            for folder, names in self.remote.items()
            if folder.parent == self.src
        }

        def is_stored(name: str, text: str) -> bool:
            counts = (_json(text) or {}).get("counts", {})
            return all(part_of(name) in both.get(table, set()) for table, n in counts.items() if n)

        return [
            name
            for name, text in state.items()
            if name.startswith(PARTS)
            and name not in stored.files
            and not is_stored(name.removeprefix(PARTS), text)
        ]

    def _hold(self) -> None:
        if self.guard:
            self.guard.hold()

    def _upload(self, p: Path, stored: tuple[int, str] | None = None) -> None:
        size, written = p.stat().st_size, p.stat().st_mtime_ns
        if stored and _same(p, size, (stored[0], stored[1] or None)):
            self.done.unchanged += 1
            return
        self._hold()
        self.store.upload(f"{self.src.name}/{p.relative_to(self.src).as_posix()}", p)
        if p.parent != self.src:
            self.remote[p.parent][p.name] = size
            self.sent[p] = written
        self.done.uploaded += 1

    def _upload_text(self, name: str, text: str, stored: tuple[int, str] | None) -> bool:
        """Store a state file as it was when the push began. False when it is too big."""
        if _same_text(text, stored):
            self.done.unchanged += 1
            return True
        data = text.encode()
        if len(data) > MAX_BYTES:
            self.done.too_big.append(f"{self.src.name}/{name}")
            return False
        self._hold()
        path = self.src / name  # the file itself, unless a build has changed it since
        self.store.upload(f"{self.src.name}/{name}", path if _read(path) == text else data)
        self.done.uploaded += 1
        return True

    def _store_state(self, state: dict[str, str], tag: str | None, changed: list[Path]) -> None:
        """Store the state last, unless another push stored its own since this one looked."""
        text = _dump(state)
        now = self._top().get(BUNDLE)
        if now is not None and now[1] != tag:
            self._give_way(state, changed)
            raise BehindError([BUNDLE])
        (self.src / BUNDLE).write_text(text)
        if self._upload_text(BUNDLE, text, now):
            note_level(self.src, Stored(_digest(text), state))

    def _give_way(self, state: dict[str, str], changed: list[Path]) -> None:
        """Another push stored its state meanwhile, and that stands. Only a part whose stored
        files are still those this push wrote (`changed`) is named in it as what it now is."""
        key = f"{self.src.name}/{BUNDLE}"
        theirs: dict[str, str] = json.loads(self.store.download(key))
        if self.whole and WITHDRAWN in theirs and COUNTS not in theirs and not self.done.deleted:
            return  # another rebuild on its way: it stores its state over this one's
        new = dict(theirs)
        ours, plan = _json(state.get(PLAN)) or [], _json(theirs.get(PLAN)) or []
        files: dict[str, list[Path]] = {}
        for p in self._ours(changed):
            # A file stored by an earlier try, that a build here has written since, says nothing.
            if p in changed or p.stat().st_mtime_ns == self.sent[p]:
                files.setdefault(part_of(p.name), []).append(p)
        now = {
            t: self.store.list_files(f"{self.src.name}/{t}/")[0]
            for t in self.store.list_dir(f"{self.src.name}/")[1]
            if not t.startswith("_")
        }
        stored = {t: {part_of(n) for n in names} for t, names in now.items()}
        for number, wrote in sorted(files.items()):
            name = f"{PARTS}{number}.json"
            left = [p for p in wrote if p.exists() and _same(
                p, p.stat().st_size, now.get(p.parent.name, {}).get(p.name))]  # fmt: skip
            if not left or not number.isdigit():
                continue
            same_day = ours[int(number) : int(number) + 1] == plan[int(number) : int(number) + 1]
            if not same_day:
                if name in new:  # a file of it is of another day now: it is to be read again
                    del new[name]
                    if COUNTS in new:
                        new[WITHDRAWN] = new.pop(COUNTS)
            elif name in state and len(left) == len(wrote) and all(
                number in stored.get(t, ())
                for t, n in (_json(state[name]) or {}).get("counts", {}).items() if n
            ):  # fmt: skip
                new[name] = state[name]
        for name in [n for n in new if n.startswith(PARTS)]:  # a file of it deleted meanwhile
            counts = (_json(new[name]) or {}).get("counts", {})
            if any(n and part_of(name[len(PARTS) :]) not in stored.get(t, ())
                   for t, n in counts.items()):  # fmt: skip
                del new[name]
                if COUNTS in new:
                    new[WITHDRAWN] = new.pop(COUNTS)
        if new != theirs:
            self._hold()
            self.store.upload(key, _dump(new).encode())


def _same_text(text: str, stored: tuple[int, str] | None) -> bool:
    if stored is None or stored[0] != len(data := text.encode()):
        return False
    return not re.fullmatch(r"[0-9a-f]{32}", stored[1]) or (
        stored[1] == hashlib.md5(data, usedforsecurity=False).hexdigest())  # fmt: skip


def set_aside(src: Path, paths: Iterable[Path] | None = None) -> Path:
    """Move a source's folder (or some of its files) out of the lake, to set_aside/ beside it."""
    root = src.parent.parent / "set_aside"
    n = 1
    while (dest := root / f"{src.name}-{n}").exists():
        n += 1
    if paths is None:
        root.mkdir(parents=True, exist_ok=True)
        src.rename(dest)
        return dest
    for p in paths:
        to = dest / p.relative_to(src)
        to.parent.mkdir(parents=True, exist_ok=True)
        p.rename(to)
    return dest


def pull_state(store: Store, lake: Path, only: frozenset[str] | None = None) -> int:
    """Unpack each stored source's state (stored_state: plan, counts, finished-part markers) into
    the local lake, so that this copy lacks nothing storage has finished. Returns the number of
    files written.

    A local file is replaced only where storage has gone past it: a part another machine stored,
    a plan with partitions added, a source rebuilt whole since. What the copy held instead goes to
    data/set_aside. A refresh under way here (is_held), or accepted and not stored yet, is left
    alone: it is to replace what storage has, and the old markers would pass for its own."""
    _, sources = store.list_dir("")

    def one(name: str) -> int:
        src = lake / name
        with _folder(store, src):
            if is_held(src):
                return 0
            stored = stored_state(store, name)
            if not stored.files:
                return 0
            if _newer_rebuild(src, local_copy(src), stored):
                _drop_lost_lock(store, src)
                return 0
            return _merge(store, src, stored)

    with ThreadPoolExecutor(WORKERS) as pool:
        return sum(pool.map(one, sorted(s for s in sources if only is None or s in only)))


def _merge(store: Store, src: Path, stored: Stored) -> int:
    copy = local_copy(src)
    base, lacks = copy.base, _missing(copy, stored)
    lacks += [n for n in _dropped(copy, stored) if n not in lacks]
    mine, theirs = _json(_read(src / PLAN)), _json(stored.files.get(PLAN))
    longer = mine is not None and theirs is not None and theirs[: len(mine)] == mine
    # Without markers nothing says which files here are of the older refresh: all go aside.
    adds = (_json(stored.files.get(REFRESHED)) or {}).get("mode") in ("append", "extend")
    old_files = REFRESHED in lacks and not base and not adds and _differs(store, src)
    remade = not stored.markers and (COUNTS in lacks or old_files)
    other = remade or (PLAN in lacks and not longer)  # another build of it altogether
    if (other and not remade and not _local_markers(src)
            and base.get("plan") != _digest(copy.files.get(PLAN, ""))):  # fmt: skip
        # Which days to read was decided here, and nothing is built: not ours to drop. A build
        # then says that the plan is not the stored one, and push refuses it.
        print(f"{src.name}: the plan here is not the one storage was built from; remove "
              f"{src / PLAN} to go on with the stored one", flush=True)  # fmt: skip
        return 0
    if other:
        print(f"{src.name}: storage holds another build; this copy is in {set_aside(src)}",
              flush=True)  # fmt: skip
        base = {}
    written = 0
    files = dict(stored.files)

    def put(rel: str, text: str) -> None:
        nonlocal written
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        write_whole(src / rel, text)
        written += 1

    markers = {k: files.pop(k) for k in sorted(files) if k.startswith(PARTS)}
    # A part renumbered here since (equity.lake.replan), not stored yet: its day is finished here
    # under the new number, and the old one is another day's.
    cut = _json(_read(src / PLAN)) or []
    days = [(_json(text) or {}).get("params") for text in _local_markers(src).values()]
    for k in [k for k in markers if not (src / k).exists()]:
        day, i = (_json(markers[k]) or {}).get("params"), int(part_of(k[len(PARTS) :]))
        if day is not None and day in days and (i >= len(cut) or cut[i] != day):
            del markers[k]
    # Refreshed whole elsewhere since: every file here that storage does not hold is an old one,
    # and markers from before the fetch ids do not say so. A poll or an extension only adds rows.
    refreshed = REFRESHED in lacks and (_json(files.get(REFRESHED)) or {}).get("mode") not in (
        "append", "extend")  # fmt: skip
    take = [k for k in markers if not (src / k).exists() or k[len(PARTS) :] in lacks
            or (refreshed and _read(src / k) != markers[k])]  # fmt: skip
    # Another fetch of those parts, or a build of one that was stopped: moved before the stored
    # marker is written, which would pass them for the stored part's.
    numbers = {part_of(k[len(PARTS) :]) for k in (markers if refreshed else take)}
    old = _not_stored(store, src, numbers)
    if old := old + [src / k for k in take if (src / k).exists()]:
        n = len({part_of(p.name) for p in old})
        print(f"{src.name}: storage holds {n} parts that were also made here; the files made "
              f"here are in {set_aside(src, old)}", flush=True)  # fmt: skip
    for rel in take:
        put(rel, markers[rel])
    overtaken = bool(base) and base["state"] != stored.tag
    if overtaken:  # parts finished when this copy was level, which storage has given up since
        given_up = [src / k for k in _files_missing(src) if k not in markers]
        if given_up:
            set_aside(src, [*given_up, *([src / COUNTS] * (src / COUNTS).exists())])
    if refreshed or old:  # what was said of the files put aside goes with them
        for rel in (COUNTS, REFRESHED, "_change_marker.json"):
            here = _read(src / rel)
            if here is not None and here != files.get(rel) and (rel in files or rel != COUNTS):
                set_aside(src, [src / rel])
    if PLAN in lacks and longer and PLAN in files:
        put(PLAN, files[PLAN])
        if COUNTS not in files:  # finished before the partitions were added
            (src / COUNTS).unlink(missing_ok=True)
    if COUNTS in files and _json(_read(src / PLAN)) not in (None, _json(files.get(PLAN))):
        del files[COUNTS]  # of a shorter plan than the one here
    for rel, text in files.items():
        if _read(src / rel) is None or ((overtaken or rel in lacks) and rel not in (PLAN, COUNTS)
                                        and _read(src / rel) != text):  # fmt: skip
            put(rel, text)
    if WITHDRAWN not in stored.files:
        (src / WITHDRAWN).unlink(missing_ok=True)
    _drop_lost_lock(store, src)
    note_level(src, stored)
    return written


def _differs(store: Store, src: Path) -> bool:
    """Whether storage holds another file by the name of any local Parquet file."""
    for folder in sorted(src.glob("[!_]*/")):
        stored, _ = store.list_files(f"{src.name}/{folder.name}/")
        if any(p.name in stored and not _same(p, p.stat().st_size, stored[p.name])
               for p in folder.glob("*.parquet")):  # fmt: skip
            return True
    return False


def _not_stored(store: Store, src: Path, parts: set[str]) -> list[Path]:
    """The local Parquet of these parts that is not the file storage holds."""
    out = []
    for folder in sorted(src.glob("[!_]*/")):
        if files := [p for p in sorted(folder.glob("*.parquet")) if part_of(p.name) in parts]:
            stored, _ = store.list_files(f"{src.name}/{folder.name}/")
            out += [p for p in files if not _same(p, p.stat().st_size, stored.get(p.name))]
    return out


def _drop_lost_lock(store: Store, src: Path) -> None:
    """Forget a lock another loader has taken since: this copy is level again, so it may ask."""
    from equity import source_lock

    note = src / LOCK
    if note.exists():
        last = source_lock.current(store, src.name)
        if last is None or last.token != json.loads(note.read_text())["token"]:
            note.unlink()


def pull_parts(
    store: Store, lake: Path, sources: list[str], tables: list[str] | None = None
) -> int:
    """Download a source's stored Parquet parts that are missing locally (or differ in size),
    for analysis on a machine that did not build them. Returns files written.

    Every stored file is taken, whatever its part's marker counts: a marker can be of an older
    build and count no rows in a table whose files are current (the addresses of az.pima,
    az.pinal and nh.statewide parcels, 2026-12-25). The price: a part made again with no rows
    in a table still brings its old file, which storage keeps. A part finished here that storage
    does not hold is left alone: the stored files of its number are another fetch's or day's.

    A file already in a pack here (equity.lake_pack) is not downloaded again."""
    jobs: list[tuple[str, Path]] = []
    level: list[tuple[Path, Stored]] = []
    for src in sources:
        fresh = not state_files(lake / src)
        top, folders = store.list_dir(f"{src}/")
        if BUNDLE in top and fresh and tables is None:
            stored = stored_state(store, src)
            if not stored.markers:  # one store: nothing else will say what this copy is made from
                level.append((lake / src, stored))
        counts = lake / src / "_counts.json"
        if BUNDLE in top and not counts.exists():
            # The finished-build marker, from the state bundle: a match run counts a source
            # without it as missing (a build that did not finish).
            bundle: dict[str, str] = json.loads(store.download(f"{src}/{BUNDLE}"))
            if "_counts.json" in bundle:
                counts.parent.mkdir(parents=True, exist_ok=True)
                counts.write_text(bundle["_counts.json"])
        if folders:
            (lake / src).mkdir(parents=True, exist_ok=True)
            (lake / src / PULLED).write_text("not a whole build: never mirror\n")
        ours = _made_here(store, lake / src)
        for table in sorted(folders):
            if table.startswith("_") or (tables and table not in tables):
                continue
            remote, _ = store.list_dir(f"{src}/{table}/")
            parquet = {n: size for n, size in remote.items() if n.endswith(".parquet")}
            for name, size in sorted(lake_pack.unpacked(lake / src, table, parquet).items()):
                dest = lake / src / table / name
                if part_of(name) in ours or (dest.exists() and dest.stat().st_size == size):
                    continue
                jobs.append((f"{src}/{table}/{name}", dest))
    written = download_all(store, jobs, PULL_WORKERS)
    for folder, stored in level:
        note_level(folder, stored)
    return written


def _made_here(store: Store, src: Path) -> set[str]:
    """The numbers of the parts finished here that the stored state does not name."""
    if not (mine := _local_markers(src)):
        return set()
    theirs, known = stored_state(store, src.name).markers, _base(src).get("parts", ())

    def day(text: str) -> Any:
        return (_json(text) or {}).get("params")

    return {
        part_of(n)
        for n, text in mine.items()
        if n not in known  # else storage has it, or had: only the state here is old
        and any(src.glob(f"[!_]*/{part_of(n)}*.parquet"))
        and (n not in theirs or another_fetch(theirs[n], text) or day(theirs[n]) != day(text))
    }


def pull_dir(store: Store, prefix: str, local: Path) -> int:
    """Download every stored file under <prefix>/ missing locally (or differing in size) into
    `local`, sub-folders included: the inverse of push_dir. Returns files written."""
    return download_all(store, _dir_jobs(store, prefix.rstrip("/"), local))


def _dir_jobs(store: Store, prefix: str, local: Path) -> list[tuple[str, Path]]:
    files, dirs = store.list_dir(prefix + "/")
    jobs = [(f"{prefix}/{name}", local / name) for name, size in sorted(files.items())
            if not ((local / name).exists() and (local / name).stat().st_size == size)]  # fmt: skip
    for d in sorted(dirs):
        jobs += _dir_jobs(store, f"{prefix}/{d}", local / d)
    return jobs


def pull_snapshots(store: Store, lake: Path, sources: list[str]) -> int:
    """Download a source's stored _snapshots (daily counts, listing copies) missing locally,
    so a fresh machine can build the listing history (equity.refresh). Returns files written."""
    with ThreadPoolExecutor(WORKERS) as pool:
        found = pool.map(lambda s: _dir_jobs(store, f"{s}/_snapshots", lake / s / "_snapshots"),
                         sources)  # fmt: skip
        return download_all(store, [job for jobs in found for job in jobs])


def push_dir(store: Store, local: Path, prefix: str, too_big: list[str] | None = None) -> int:
    """Upload every file under `local` to <prefix>/<relative path> (match results for a state,
    built on a machine that keeps nothing). Returns files uploaded. A file over MAX_BYTES is
    not sent (storage refuses it): its path is added to `too_big`, as push() reports them."""
    if not re.fullmatch(r"[a-z0-9_]+(/[a-z0-9_-]+)*", prefix):
        raise ValueError(f"bad storage prefix {prefix!r}")
    n = 0
    for path in sorted(p for p in local.rglob("*") if p.is_file()):
        key = f"{prefix}/{path.relative_to(local).as_posix()}"
        if path.stat().st_size > MAX_BYTES:
            if too_big is not None:
                too_big.append(key)
            continue
        store.upload(key, path)
        n += 1
    return n


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="equity.lake_sync")
    ap.add_argument("--lake", default="data/lake")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("push")
    p.add_argument("--prune-finished", action="store_true")
    p.add_argument("--watch", type=int, default=0, help="repeat every N seconds")
    p.add_argument("--only", nargs="*", help="limit to these source ids")
    p.add_argument(
        "--mirror",
        action="store_true",
        help="delete stored parts of these (rebuilt) sources that are not local",
    )
    pp = sub.add_parser("pull-parts", help="download stored Parquet parts for analysis")
    pp.add_argument("sources", nargs="+")
    pp.add_argument("--tables", nargs="*", help="only these tables")
    sn = sub.add_parser("pull-snapshots", help="download stored dated snapshots")
    sn.add_argument("sources", nargs="+")
    pq = sub.add_parser("pull-dir", help="download a stored folder (e.g. health history)")
    pq.add_argument("prefix")
    pq.add_argument("local")
    pd = sub.add_parser("push-dir", help="upload a folder (e.g. a state's match results)")
    pd.add_argument("local")
    pd.add_argument("prefix", help="storage prefix, e.g. derived/tx-travis")
    ps = sub.add_parser("pull-state")
    ps.add_argument("--only", nargs="*", help="limit to these source ids")
    args = ap.parse_args(argv)
    only = frozenset(args.only) if getattr(args, "only", None) else None
    store = Store(base_url=os.environ.get("SUPABASE_STORAGE_URL", DEFAULT_URL),
                  key=os.environ.get("SUPABASE_SECRET_KEY") or None)  # fmt: skip
    lake = Path(args.lake)
    holder = None
    if os.environ.get("LAKE_LOCKS") == "1":
        from equity.source_lock import github_holder

        run = os.environ.get("GITHUB_RUN_ID")
        holder = (
            github_holder(os.environ.get("GITHUB_WORKFLOW", "?"), run,
                          os.environ.get("GITHUB_RUN_ATTEMPT", "1"))
            if run else f"a load on {socket.gethostname()}"
        )  # fmt: skip
    if args.cmd == "pull-parts":
        print(f"pulled {pull_parts(store, lake, args.sources, args.tables)} parquet files")
        return 0
    if args.cmd == "pull-dir":
        print(f"pulled {pull_dir(store, args.prefix, Path(args.local))} files")
        return 0
    if args.cmd == "pull-snapshots":
        print(f"pulled {pull_snapshots(store, lake, args.sources)} snapshot files")
        return 0
    if args.cmd == "push-dir":
        big: list[str] = []
        print(f"uploaded {push_dir(store, Path(args.local), args.prefix, big)} files, "
              f"too big {len(big)}", flush=True)  # fmt: skip
        for name in big:
            print(f"too big for storage: {name}", flush=True)
        return 0
    if args.cmd == "pull-state":
        print(f"pulled {pull_state(store, lake, only)} state files")
        return 0
    waits = [] if args.watch else list(LOCK_WAITS)  # a watch looks again by itself
    asked, behind, held = only, dict[str, list[str]](), set[str]()  # over every try of a push
    while True:
        if args.watch:
            behind.clear()
        r = push(store, lake, args.prune_finished, only, args.mirror, holder, bool(args.watch))
        behind |= r.behind
        held.update(r.held)
        print(f"uploaded {r.uploaded}, unchanged {r.unchanged}, too big {len(r.too_big)}, "
              f"pruned {r.pruned}, deleted {len(r.deleted)}", flush=True)  # fmt: skip
        for name in r.too_big:
            print(f"too big for storage: {name}", flush=True)
        for name, ahead in sorted(r.behind.items()):
            print(f"not pushed: storage holds {len(ahead)} finished parts of {name} this copy "
                  f"lacks (first {ahead[0]}); run `equity.lake_sync pull-state --only {name}`, "
                  f"or, only if it was built whole here to replace storage's, push --mirror",
                  flush=True)  # fmt: skip
        if r.held:
            print(f"refresh not accepted, stored build kept: {' '.join(r.held)}", flush=True)
        if r.refused and waits:  # the other loader may only be adding a file: try those again
            for why in r.locked:
                print(f"waiting: {why}", flush=True)
            only = frozenset(r.refused)
            store.sleep(waits.pop(0))
            continue
        for why in r.locked:
            print(f"not stored: {why}", flush=True)
        # One source that another loader took further meanwhile: storage keeps its parts, and the
        # next run starts from them. More than one, or nothing else stored, is a fault of this run.
        others = {s for s in asked or () if (lake / s).is_dir()}
        others -= behind.keys() | held | {*r.refused}
        skipped = set[str]()
        if args.mirror and len(behind) == 1 and others:
            name = min(behind)
            print(f"::warning::{name}: skipped, another loader stored more of it meanwhile; "
                  "the next run starts from what is stored", flush=True)  # fmt: skip
            skipped = {name}
            behind.clear()
        if args.mirror:
            count_overtaken(store, others, skipped)
        if not args.watch:
            return 3 if behind else 1 if r.locked else 0
        time.sleep(args.watch)


if __name__ == "__main__":
    # Not this copy's main: source_lock imports equity.lake_sync, and its LockedError must be the
    # one that push catches.
    from equity.lake_sync import main as command

    raise SystemExit(command(sys.argv[1:]))
