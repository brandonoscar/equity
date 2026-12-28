"""Keep the parcel lake in object storage (a Supabase Storage bucket), so a build can stop on one
machine and continue on another.

    uv run python -m equity.lake_sync push                  # upload new or changed lake files
    uv run python -m equity.lake_sync push --prune-finished # ...then drop local Parquet of
                                                            #    finished sources once stored
    uv run python -m equity.lake_sync push --watch 300      # keep pushing every 5 minutes
    uv run python -m equity.lake_sync pull-state            # fetch plans and part markers only

`pull-state` is all a fresh machine needs to resume: a source's plan and its finished-part
markers say what is left to build. Parquet parts stay in storage until something reads them.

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
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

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
LOCAL_ONLY = (PULLED, START_FAILED, UNACCEPTED, LOCK)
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


class LockedError(RuntimeError):
    """Another loader holds the source."""


@dataclass
class Guard:
    """This loader's lock on one source: taken at its first change, checked and pushed forward
    as the push goes on, and remembered in the source's folder between pushes."""

    store: Store
    src: Path
    holder: str
    checked: float = float("-inf")
    clock: Callable[[], float] = time.monotonic

    def hold(self) -> None:
        from equity import source_lock

        if self.clock() - self.checked < source_lock.RECHECK:
            return
        note = self.src / LOCK
        mine = source_lock.Lock(**json.loads(note.read_text())) if note.exists() else None
        lock = source_lock.keep(self.store, self.src.name, self.holder, mine)
        write_whole(note, lock.dump().decode())
        self.checked = self.clock()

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
    # Storage holds finished parts this copy lacks: nothing of the source was uploaded.
    behind: dict[str, list[str]] = field(default_factory=dict)
    locked: list[str] = field(default_factory=list)  # another loader holds these: not stored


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


def _upload_order(src: Path) -> Iterator[tuple[Path, list[Path]]]:
    """A source's files, folder by folder, in an order that is safe to stop anywhere: the data,
    then the state that calls it finished (the bundle last), then the index of known rows
    (equity.poll_index), its own _meta.json last. Storage never says a part is done, or known,
    before it holds that part."""

    def rank(folder: Path) -> int:
        top = folder.relative_to(src).parts[:1]
        return 2 if top == ("_known",) else 1 if not top else 0

    last = {BUNDLE: 1, "_meta.json": 1}
    for folder in sorted({p.parent for p in src.rglob("*") if p.is_file()},
                         key=lambda d: (rank(d), d)):  # fmt: skip
        yield folder, sorted((p for p in folder.iterdir() if p.is_file()),
                             key=lambda p: (last.get(p.name, 0), p.name))  # fmt: skip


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


def stored_ahead(store: Store, src: Path) -> list[str]:
    """The finished-part markers storage holds for this source that the local copy lacks.

    A copy that lacks them is partial (a new machine, a queue restarted after a stop). Built
    and pushed, it would fetch those days again and upload them over the fuller stored build:
    six sources lost their earlier fetches that way on 2026-12-25. `pull-state --only <id>`
    brings the markers, after which the build skips those days."""
    stored, _ = store.list_files(f"{src.name}/_parts/")
    local = {m.name for m in (src / "_parts").glob("*.json")}
    return sorted(n for n in stored if n.endswith(".json") and n not in local)


def write_bundle(src: Path) -> None:
    """Write src/_state.json: every state file and _parts marker, by relative path. A part
    with a file too big for storage is left out, as if unfinished."""
    files = {n: (src / n).read_text() for n in STATE_FILES if (src / n).exists()}
    skip = oversized_parts(src)
    files |= {f"_parts/{m.name}": m.read_text() for m in sorted((src / "_parts").glob("*.json"))
              if m.stem not in skip}  # fmt: skip
    if files:
        (src / BUNDLE).write_text(json.dumps(files, sort_keys=True))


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
    kept: dict[str, str] = json.loads(store.download(f"{src.name}/{BUNDLE}"))
    kept[FAILED] = (src / FAILED).read_text()
    store.upload(f"{src.name}/{BUNDLE}", json.dumps(kept, sort_keys=True).encode())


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
    (equity.refresh), so storage holds no part the new build did not make. A source whose
    Parquet was pulled (PULLED) is never mirrored: a file missing locally may only not have been
    downloaded. A source whose refresh has not been accepted (is_held) keeps its stored build:
    only the record of the failed try is stored. A source whose stored build has finished
    parts the local copy lacks (stored_ahead) is not pushed at all, so a partial copy never
    replaces a fuller stored one; a mirror push is exempt, being a whole rebuild by design.
    With holder (who is loading, for others to read),
    each source is changed only under its lock: one that another loader holds is left as it is and
    reported. keep_locks holds the locks after an unfinished source's push, for a loader that will
    push it again (--watch)."""
    if mirror and only is None:
        raise ValueError("mirror needs `only`: it deletes stored parts missing locally")
    report = PushReport()
    sources = [d for d in sorted(lake.iterdir()) if d.is_dir() and (only is None or d.name in only)]
    held = [d for d in sources if is_held(d)]
    report.held = [d.name for d in held]
    sources = [d for d in sources if d not in held]
    for src in sources:
        write_bundle(src)
    remote: dict[Path, dict[str, int]] = {}

    def push_source(src: Path) -> PushReport:
        done = PushReport()
        if not mirror and (ahead := stored_ahead(store, src)):
            done.behind[src.name] = ahead
            return done
        guard = Guard(store, src, holder) if holder else None
        try:
            _push_source(src, done, guard)
        except LockedError as exc:
            done.locked.append(str(exc))
        else:
            if guard and not (keep_locks and not (src / "_counts.json").exists()):
                guard.release()
        return done

    def _push_source(src: Path, done: PushReport, guard: Guard | None) -> None:
        # Offloaded or Parquet-less local copies are not a full build: never mirror those.
        whole = (mirror and (src / "_counts.json").exists() and any(src.glob("*/*.parquet"))
                 and not (src / "_offloaded").exists() and not (src / PULLED).exists())  # fmt: skip
        for folder, files in _upload_order(src):
            if whole and folder == src:  # the data is stored, the state that names it is not yet
                if guard:
                    guard.hold()
                done.deleted = _delete_stale(store, src)
            rel = folder.relative_to(lake).as_posix()
            stored, _ = store.list_files(rel + "/")
            have = remote[folder] = {name: size for name, (size, _) in stored.items()}
            for p in files:
                if p.suffix in (".tmp", ".part") or p.name in LOCAL_ONLY:
                    continue
                size = p.stat().st_size
                if _same(p, size, stored.get(p.name)):
                    done.unchanged += 1
                    continue
                if size > MAX_BYTES:
                    done.too_big.append(f"{rel}/{p.name}")
                    continue
                if guard:
                    guard.hold()
                store.upload(f"{rel}/{p.name}", p)
                have[p.name] = size
                done.uploaded += 1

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
    for src in held:
        _store_failure(store, src)
    if prune_finished:
        for src in (d for d in sources if (d / "_counts.json").exists()
                    and not done_of[d].locked):  # fmt: skip
            parts = list(src.glob("*/*.parquet"))
            if parts and all(remote.get(p.parent, {}).get(p.name) == p.stat().st_size
                             for p in parts):  # fmt: skip
                for p in parts:
                    p.unlink()
                (src / "_offloaded").write_text(OFFLOADED_NOTE)
                store.upload(f"{src.name}/_offloaded", OFFLOADED_NOTE.encode())
                report.pruned.append(src.name)
    return report


def pull_state(store: Store, lake: Path, only: frozenset[str] | None = None) -> int:
    """Unpack each stored source's _state.json (plan, counts, finished-part markers) into the
    local lake. Returns the number of files written. Never overwrites a local file."""
    _, sources = store.list_dir("")

    def one(src: str) -> int:
        written = 0
        files, _ = store.list_dir(f"{src}/")
        if BUNDLE not in files:
            return 0
        bundle: dict[str, str] = json.loads(store.download(f"{src}/{BUNDLE}"))
        for rel, text in bundle.items():
            dest = lake / src / rel
            if dest.exists():
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text)
            written += 1
        return written

    with ThreadPoolExecutor(WORKERS) as pool:
        return sum(pool.map(one, sorted(s for s in sources if only is None or s in only)))


def pull_parts(
    store: Store, lake: Path, sources: list[str], tables: list[str] | None = None
) -> int:
    """Download a source's stored Parquet parts that are missing locally (or differ in size),
    for analysis on a machine that did not build them. Returns files written.

    Every stored file is taken, whatever its part's marker counts: a marker can be of an older
    build and count no rows in a table whose files are current (the addresses of az.pima,
    az.pinal and nh.statewide parcels, 2026-12-25). The price: a part made again with no rows
    in a table still brings its old file, which storage keeps."""
    jobs: list[tuple[str, Path]] = []
    for src in sources:
        top, folders = store.list_dir(f"{src}/")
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
        for table in sorted(folders):
            if table.startswith("_") or (tables and table not in tables):
                continue
            remote, _ = store.list_dir(f"{src}/{table}/")
            for name, size in sorted(remote.items()):
                dest = lake / src / table / name
                if not name.endswith(".parquet") or (dest.exists() and dest.stat().st_size == size):
                    continue
                jobs.append((f"{src}/{table}/{name}", dest))
    return download_all(store, jobs, PULL_WORKERS)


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
        run = os.environ.get("GITHUB_RUN_ID")
        holder = f"GitHub run {run}" if run else f"a load on {socket.gethostname()}"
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
    while True:
        r = push(store, lake, args.prune_finished, only, args.mirror, holder, bool(args.watch))
        print(f"uploaded {r.uploaded}, unchanged {r.unchanged}, too big {len(r.too_big)}, "
              f"pruned {r.pruned}, deleted {len(r.deleted)}", flush=True)  # fmt: skip
        for name in r.too_big:
            print(f"too big for storage: {name}", flush=True)
        for name, ahead in sorted(r.behind.items()):
            print(f"not pushed: storage holds {len(ahead)} finished parts of {name} this copy "
                  f"lacks (first {ahead[0]}); run `equity.lake_sync pull-state --only {name}`",
                  flush=True)  # fmt: skip
        if r.held:
            print(f"refresh not accepted, stored build kept: {' '.join(r.held)}", flush=True)
        for why in r.locked:
            print(f"not stored: {why}", flush=True)
        if not args.watch:
            return 3 if r.behind else 1 if r.locked else 0
        time.sleep(args.watch)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
