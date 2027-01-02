"""Add sources to the shared search index without rebuilding it.

`search_index refresh` takes a machine that holds the whole index (about 200 GB of disk), pulls
34 GB, works every stored table out again and uploads it all. This reads only the sources asked
for from the lake into a small index of their own and publishes that beside the export, as an
*addition*: a folder of its own, named in the shared manifest. The export's parts are not
touched, moved or downloaded.

A `pull` loads the export, then each addition in order: a source the addition read replaces the
one from before, and addresses and words the index has are not stored twice. The leads and the
other stored tables are worked out by the pull, as always, so they cover the added sources. The
matcher's output is not in an addition. The next full export of an index pulled this way holds
them all, and starts again with no additions.

    python -m equity.index_additions plan --judgments           # what is new, its size and cost
    python -m equity.index_additions build --judgments          # read it into a local file
    python -m equity.index_additions publish                    # the owner's yes, each time
    python -m equity.index_additions undo                       # take the last addition back

`--judgments`: every source with court judgments that changed or is missing (config/debt_kinds
.yaml); or name them with `--only`. Unlike a build, nothing means nothing."""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import shutil
import sys
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb

DEFAULT_DB = Path("data/index_additions.duckdb")
EGRESS_USD_PER_GB = 0.09  # the lake bucket's list price past the monthly allowance
# What one run reads at most (`take`); the rest is left for the next. 1,000 to 1,570 files a
# minute were read in two county builds on 2026-12-30: 200,000 is 2 to 3.5 hours, and a run that
# is cut off has to start over.
MAX_GB = 6.0
MAX_FILES = 200_000
# Tables whose rows several sources share, and what tells two rows apart. word_edits is worked
# out from the word alone, so a word the index has brings nothing.
SHARED = {"addresses": "address_id", "word_sounds": "word", "word_edits": "word"}
IN_FLIGHT = 8  # downloads at once: the bucket is shared, and answers 429 and 500 when crowded
BEFORE = "manifest.before.json"  # in an addition's folder: the shared manifest it was added to


class AdditionError(RuntimeError):
    """An addition that must not be published (or taken back)."""


def tables() -> tuple[str, ...]:
    """The exported tables an addition carries: all but the matcher's."""
    from equity.search_index import TABLES

    return tuple(t for t in TABLES if t != "matcher_runs" and not t.startswith("m_"))


# --- reading a manifest (pull) -------------------------------------------------------------


def layers(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """What a pull loads, in order: the export, then the additions, less those whose every
    source a later one read again."""
    kept: list[dict[str, Any]] = []
    later: set[str] = set()
    for a in reversed(manifest.get("additions") or []):
        if set(a["sources"]) - later:
            kept.append(a)
            later |= set(a["sources"])
    return [manifest, *reversed(kept)]


def holds(db: Path, additions: Iterable[Mapping[str, Any]]) -> bool:
    """Whether the index at db has the additions' sources, in their latest versions."""
    want = {s: v for a in additions for s, v in a["sources"].items()}
    if not want:
        return True
    con = duckdb.connect(str(db), read_only=True)
    try:
        have = dict(con.execute("SELECT source_id, version FROM sources").fetchall())
    finally:
        con.close()
    # a blank version: this index asks for the source to be read again (_sync_restricted_docs)
    return all(have.get(s) in (v, "") for s, v in want.items())


def load(con: duckdb.DuckDBPyConnection, table: str, parts: list[str],
         addition: Mapping[str, Any]) -> None:  # fmt: skip
    """Load one table of an addition into an index that holds what came before it, inside the
    caller's transaction."""
    from equity.search_index import add_missing_columns

    if table not in addition["tables"]:
        return  # the addition says nothing about it (the matcher's)
    if table not in SHARED:
        con.execute(f"DELETE FROM {table} WHERE source_id IN (SELECT unnest(?::VARCHAR[]))",  # noqa: S608
                    [sorted(addition["sources"])])  # fmt: skip
    if not parts:
        return
    add_missing_columns(con, table, parts)
    new = "read_parquet(?)"
    got = con.execute(f"SELECT count(*) FROM {new}", [parts]).fetchone()  # noqa: S608
    want = addition["rows"][table]
    if got != (want,):
        con.execute("ROLLBACK")
        raise ValueError(f"{table}: {got[0] if got else 0:,} rows in the addition's parts, "
                         f"{want:,} said")  # fmt: skip
    where, args = "", [parts]
    if key := SHARED.get(table):
        # the few keys both have, found from the addition's side: the index has 100M+ addresses
        con.execute(f"CREATE OR REPLACE TEMP TABLE _had AS SELECT DISTINCT {key} FROM {table} "  # noqa: S608
                    f"SEMI JOIN {new} USING ({key})", [parts])  # fmt: skip
        where = f" WHERE {key} NOT IN (SELECT {key} FROM _had)"  # noqa: S608
    con.execute(f"INSERT INTO {table} BY NAME SELECT * FROM {new}{where}", args)  # noqa: S608
    con.execute("DROP TABLE IF EXISTS _had")


# --- making one ----------------------------------------------------------------------------


def judgment_ids(source: Any) -> tuple[list[str], list[str]]:
    """(sources with stored court judgments, judgment sources the lake holds no finished build
    of or could not be read just now), of those config/debt_kinds.yaml names."""
    from equity.judgment_coverage import judgment_sources, load_kinds

    ids = judgment_sources(load_kinds()[0])
    built = source.sources(ids)
    return ([s for s in built if source.counts(s).get("judgment")], sorted(set(ids) - set(built)))


def named_ids(source: Any, named: Iterable[str]) -> tuple[list[str], list[str]]:
    """(sources of those named that the lake holds a finished build of, the rest). One being read
    again holds old files and new ones. Each is asked for with all the store's retries."""
    ids: list[str] = []
    unread: list[str] = []
    for sid in dict.fromkeys(named):
        try:
            (ids if source.counts(sid) else unread).append(sid)
        except (OSError, http.client.HTTPException):
            unread.append(sid)
    return ids, unread


def plan(source: Any, manifest: Mapping[str, Any], ids: Iterable[str]) -> list[dict[str, Any]]:
    """The sources of ids that the shared index lacks (most judgments first), then those it has
    an older version of (longest unread first), with what reading each one takes. A source whose
    supplement tables are behind (a rule's table written again, or a table the shared export is
    too old to have, as the courts' endings) is changed too. Lists files; downloads none."""
    from equity.search_index import SUPPLEMENTS, _supplement_versions, versions_stamp

    read = lake_tables()
    have, when = manifest.get("sources") or {}, manifest.get("indexed") or {}
    stamps = manifest.get("supplements") or {}
    lacks = {lake for t, (lake, _c, _f) in SUPPLEMENTS.items()
             if t not in (manifest.get("tables") or {})}  # fmt: skip

    def current(sid: str, version: str) -> bool:
        if version != have.get(sid):
            return False
        if sid in stamps:
            return bool(stamps[sid] == versions_stamp(_supplement_versions(source, sid)))
        return not lacks & source.tables(sid)  # an export from before the stamps

    out = []
    for sid in ids:
        if current(sid, version := source.version(sid)):
            continue
        counts = source.counts(sid)
        sizes = [n for t in sorted(read & set(counts)) for n in source.sizes(sid, t)]
        out.append({"source_id": sid, "version": version, "is": "changed" if sid in have else "new",
                    "judgments": counts.get("judgment", 0), "files": len(sizes),
                    "gb": sum(sizes) / 1e9, "read": when.get(sid, 0)})  # fmt: skip
    return sorted(out, key=lambda r: (r["is"] == "changed", r["read"], -r["judgments"],
                                      r["source_id"]))  # fmt: skip


def take(todo: list[dict[str, Any]], max_files: int = MAX_FILES,
         max_gb: float = MAX_GB) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:  # fmt: skip
    """(what one run reads, what it leaves), in the plan's order: each source that still fits.
    One that is over the limit by itself is always left: it needs a higher one."""
    now, left, files, gb = [], [], 0, 0.0
    for r in todo:
        if files + r["files"] <= max_files and gb + r["gb"] <= max_gb:
            now.append(r)
            files, gb = files + r["files"], gb + r["gb"]
        else:
            left.append(r)
    return now, left


def report(todo: list[dict[str, Any]], unread: Iterable[str] = ()) -> str:
    gb = sum(r["gb"] for r in todo)
    lines = [f"{r['source_id']}: {r['is']}, {r['judgments']:,} judgments, {r['files']:,} files, "
             f"{r['gb']:.3f} GB" for r in todo]  # fmt: skip
    lines += [f"{sid}: no finished build in the lake, or not readable now" for sid in unread]
    lines.append(f"{len(todo)} sources to add, {sum(r['judgments'] for r in todo):,} judgments, "
                 f"{sum(r['files'] for r in todo):,} files, {gb:.2f} GB to download "
                 f"(${gb * EGRESS_USD_PER_GB:.2f} past the monthly allowance)")  # fmt: skip
    return "\n".join(lines)


def lake_tables() -> set[str]:
    """The lake tables an index is read from."""
    from equity.search_index import LAKE_TABLES, SUPPLEMENTS

    return {*LAKE_TABLES, *(lake for lake, _c, _f in SUPPLEMENTS.values())}


class Fetched:
    """Stored sources whose files are downloaded before they are read, each with the store's
    retries. Read over the network instead, one refused file of thousands ends the whole build.
    The versions are storage's as of the listing. A download that stopped goes on where it was."""

    def __init__(self, remote: Any, home: Path) -> None:
        self.remote, self.home = remote, home
        self._files: dict[tuple[str, str], list[str]] = {}
        self._have: set[str] = set()
        self._sizes: dict[tuple[str, str], dict[str, int]] = {}

    def __getattr__(self, name: str) -> Any:  # version, counts, tables
        return getattr(self.remote, name)

    def fetch(self, ids: Iterable[str], in_flight: int = IN_FLIGHT, log: Any = print) -> None:
        from equity.lake_sync import _same, download_all
        from equity.search_index import LAKE_TABLES, RULE_TABLES

        for sid in ids:
            try:
                jobs, files, sized = [], {}, {}
                read = {*LAKE_TABLES, *RULE_TABLES, *self.remote.tables(sid)}
                for table in sorted(lake_tables() & read):
                    listed, _ = self.remote.store.list_files(f"{sid}/{table}/")
                    sizes = {n: has for n, has in listed.items() if n.endswith(".parquet")}
                    files[sid, table] = [str(self.home / sid / table / n) for n in sorted(sizes)]
                    sized[sid, table] = {n: size for n, (size, _tag) in sizes.items()}
                    for n, has in sizes.items():
                        dest = self.home / sid / table / n
                        if not (dest.exists() and _same(dest, dest.stat().st_size, has)):
                            jobs.append((f"{sid}/{table}/{n}", dest))
                download_all(self.remote.store, jobs, in_flight)
                if not self.remote.same_build(sid):
                    log(f"{sid}: not read, its build changed while it was downloaded")
                    continue
            # after every retry; the other sources go on
            except (OSError, http.client.HTTPException) as exc:
                log(f"{sid}: not downloaded ({exc})")
                continue
            self._files |= files
            self._sizes |= sized
            self._have.add(sid)
            log(f"downloaded {sid}: {len(jobs):,} files")

    def stamp(self, source_id: str, table: str, name: str | None = None) -> str:
        """RemoteSource.stamp of the files downloaded: one rewritten since is read next time."""
        h = hashlib.sha256()
        for n, size in sorted(self._sizes.get((source_id, table), {}).items()):
            if name is None or n == name:
                h.update(f"{n}:{size};".encode())
        return h.hexdigest()[:12]

    def sources(self, only: Iterable[str] | None = None) -> list[str]:
        return sorted(self._have if only is None else self._have & set(only))

    def files(self, source_id: str, table: str) -> list[str]:
        return self._files.get((source_id, table), [])


def build(source: Any, db: Path, todo: list[dict[str, Any]], workers: int = 6,
          log: Any = print) -> dict[str, tuple[int, int]]:  # fmt: skip
    """Read the planned sources into a new index at db. Returns the judgments in it and stored,
    per source. A source that was not read whole is left out, and said: one with under half its
    stored judgments, or without a table its build wrote (the courts' endings, say, without
    which a paid judgment looks open). Raises when none is left. db appears only once all of
    that is checked, so a build that stopped cannot be published."""
    from equity import search_index

    part = db.with_suffix(".part.duckdb")
    for old in (db, Path(f"{db}.wal"), part, Path(f"{part}.wal")):
        old.unlink(missing_ok=True)
    db.parent.mkdir(parents=True, exist_ok=True)
    ids = [r["source_id"] for r in todo]
    if not ids:
        return {}
    con = search_index.connect(part)
    try:
        done = search_index.build(con, source, only=ids, workers=workers, log=log,
                                  scratch=db.parent / "work" / "extract")  # fmt: skip
        search_index.index_supplements(con, source, only=done, log=log)
        runs = con.execute("SELECT source_id, counts FROM supplement_runs").fetchall()
        every = set(search_index.SUPPLEMENTS)
        whole = {s for s, c in runs if every <= set(json.loads(c).get("_versions", {}))}
        got = dict(con.execute(
            "SELECT source_id, count(*) FROM judgments GROUP BY 1").fetchall())  # fmt: skip
        out, bad = {}, []
        for r in todo:
            sid, stored = str(r["source_id"]), int(r["judgments"])
            n = int(got.get(sid, 0))
            if sid in done and sid in whole and (not stored or n * 2 >= stored):
                out[sid] = (n, stored)
            else:
                bad.append(sid)
                log(f"{sid}: left out, not read whole ({n:,} of {stored:,} judgments)")
        for t in tables():
            if t not in SHARED and bad:
                con.execute(f"DELETE FROM {t} WHERE source_id IN (SELECT unnest(?::VARCHAR[]))",  # noqa: S608
                            [bad])  # fmt: skip
    finally:
        con.close()
    if not out:
        raise AdditionError(f"not read whole: {', '.join(sorted(bad))}")
    part.replace(db)
    return out


def refuse_older(about: Mapping[str, Any], manifest: Mapping[str, Any]) -> None:
    """Raise when the shared index has read one of these sources since this file did, or dropped
    it since: publishing would put the older rows back."""
    have, when = manifest.get("sources") or {}, manifest.get("indexed") or {}
    stamps = manifest.get("supplements") or {}
    dropped = manifest.get("dropped") or {}
    old = []
    for sid, at in about["indexed"].items():
        same = (have.get(sid), stamps.get(sid)) == (about["sources"][sid],
                                                    about["supplements"].get(sid))  # fmt: skip
        if (not same and when.get(sid, 0) > at) or (
                sid in dropped and _epoch(dropped[sid]) > at):  # fmt: skip
            old.append(sid)
    if old:
        raise AdditionError("the shared index has read or dropped since this was built: "
                            f"{', '.join(sorted(old))}; build it again")  # fmt: skip


def _epoch(when: str) -> float:
    at = datetime.fromisoformat(when)
    return (at if at.tzinfo else at.replace(tzinfo=UTC)).timestamp()


def publish(db: Path, share: Any, work: Path, log: Any = print) -> str:
    """Upload the index at db as an addition to the shared one and name it in the manifest,
    which goes last: until then, and if this stops anywhere, a pull gets the shared index as it
    was. The owner's yes, each time. Returns the addition's folder."""
    from equity import search_index
    from equity.search_index import SHARE_PREFIX

    con = search_index.connect(db, read_only=True)
    try:
        about = search_index.source_words(con)
        if not about["sources"]:
            raise AdditionError("nothing to publish")
        if (raw := search_index.stored_manifest(share)) is None:
            raise AdditionError("there is no shared index to add to: export one first")
        refuse_older(about, json.loads(raw))
        at = datetime.now(UTC)
        folder = f"add-{at:%Y%m%dT%H%M%S%fZ}"
        addition: dict[str, Any] = {
            "folder": folder, "added_at": at.isoformat(), "sources": about["sources"],
            **search_index.upload_tables(con, share, folder, tables(), work, log),
        }  # fmt: skip
    finally:
        con.close()
    # read only now: another machine may have published during the upload
    raw = search_index.stored_manifest(share) or b"{}"
    manifest = json.loads(raw)
    refuse_older(about, manifest)
    dropped, states = manifest.get("dropped") or {}, manifest.get("dropped_states") or {}
    again: set[str] = set()
    for sid in about["sources"]:  # back after a drop
        dropped.pop(sid, None)
        again |= {s for s in (states.pop(sid, None) or "").split(",") if s}
    addition["matcher_again"] = sorted(again)
    for key in about:  # what the shared index holds now
        manifest[key] = (manifest.get(key) or {}) | about[key]
    manifest["additions"] = [*(manifest.get("additions") or []), addition]
    share.upload(f"{SHARE_PREFIX}/{folder}/{BEFORE}", raw)
    share.upload(f"{SHARE_PREFIX}/manifest.json",
                 json.dumps(manifest, indent=1, sort_keys=True).encode())  # fmt: skip
    log(f"added {len(about['sources'])} sources as {folder}")
    return folder


def undo(share: Any, log: Any = print) -> str:
    """Take the last addition out of the shared manifest: back to the one it was added to. Its
    parts stay stored. The owner's yes. Refused when something else was published since."""
    from equity.search_index import SHARE_PREFIX, stored_manifest

    manifest = json.loads(stored_manifest(share) or b"{}")
    if not (additions := manifest.get("additions")):
        raise AdditionError("the shared index has no addition to take back")
    folder = str(additions[-1]["folder"])
    raw = share.download(f"{SHARE_PREFIX}/{folder}/{BEFORE}")
    before = json.loads(raw)
    if (before.get("folder"), before.get("additions") or []) != (
            manifest.get("folder"), additions[:-1]):  # fmt: skip
        raise AdditionError(f"the manifest saved with {folder} is not the one before it")
    share.upload(f"{SHARE_PREFIX}/manifest.json", raw)
    log(f"took back {folder}: {len(additions[-1]['sources'])} sources")
    return folder


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI over the network
    from equity import search_index

    ap = argparse.ArgumentParser(prog="equity.index_additions", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)  # fmt: skip
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "build"):
        p = sub.add_parser(name)
        which = p.add_mutually_exclusive_group(required=True)
        which.add_argument("--judgments", action="store_true")
        which.add_argument("--only", nargs="+", metavar="SOURCE")
        p.add_argument("--max-gb", type=float, default=MAX_GB)
        p.add_argument("--max-files", type=int, default=MAX_FILES)
        p.add_argument("--workers", type=int, default=4)
        p.add_argument("--in-flight", type=int, default=IN_FLIGHT, help="downloads at once")
    sub.add_parser("publish")
    sub.add_parser("undo")
    args = ap.parse_args(argv)
    share = search_index._index_store()
    try:
        if args.cmd == "undo":
            undo(share)
            return 0
        if args.cmd == "publish":
            if not args.db.exists():
                print("nothing to publish")
                return 0
            publish(args.db, share, Path("data/work/index_additions"))
            return 0
        source = search_index.RemoteSource(search_index._store())
        ids, unread = judgment_ids(source) if args.judgments else named_ids(source, args.only)
        todo = plan(source, json.loads(search_index.stored_manifest(share) or b"{}"), ids)
        now, left = take(todo, args.max_files, args.max_gb)
        print(report(now, unread))
        if left:
            print("\nLeft for the next run (over --max-files or --max-gb):\n" + report(left))
        if args.only and not ids:
            raise AdditionError("none of the sources named has a finished build to read")
        if args.cmd == "plan":
            return 0
        args.db.unlink(missing_ok=True)  # a build that stops while downloading leaves none
        home = args.db.parent / "work" / f"additions-{args.db.stem}"
        local = Fetched(source, home)
        local.fetch([r["source_id"] for r in now], args.in_flight)
        read = build(local, args.db, now, args.workers)
        shutil.rmtree(home, ignore_errors=True)
        for sid, (n, stored) in read.items():
            print(f"{sid}: {n:,} judgments, {stored:,} stored")
        for sid in sorted(
            {r["source_id"] for r in now} - set(read) | {*(unread if args.only else ())}
        ):
            print(f"::warning::{sid} was left out: it was not read whole")
    except AdditionError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
