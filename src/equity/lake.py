"""The parcel lake: one Parquet folder per source, one DuckDB catalog of views over all of it.

    uv run python -m equity.lake build wv.statewide.parcels      # ingest + export one source
    uv run python -m equity.lake run --max-parallel 6            # every source, by priority
    uv run python -m equity.lake catalog                         # (re)build catalog views
    uv run python -m equity.lake status                          # rows per source
    uv run python -m equity.lake plan ny.nyc.acris.real --set codes='JUDG|TLS'   # subset plan

Each source is ingested into a scratch DuckDB, exported to zstd Parquet under
data/lake/<source_id>/<table>.parquet, and the scratch file is deleted. Raw responses stay
gzipped under data/raw/. The catalog (data/catalog.duckdb) holds only views, so it is rebuilt
in seconds and every query sees all loaded sources.
"""

from __future__ import annotations

import argparse
import errno
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
import urllib.parse
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import duckdb
import yaml

from equity import site_lease
from equity.build_report import describe, failure_in, failure_line, left_summary
from equity.config import CONFIG_DIR
from equity.lake_sync import DEFAULT_URL, START_FAILED, STOPPED, write_whole
from equity.paused import paused, refuse_paused
from equity.quality.gaps import note_gaps
from equity.schema.catalog import FACT_TABLES, all_tables
from equity.schema.clock import system_clock
from equity.schema.migrate import connect, migrate

if TYPE_CHECKING:
    from equity.lake_sync import Store

DATA = Path("data")
LAKE = DATA / "lake"
WORK = DATA / "work"
CATALOG = DATA / "catalog.duckdb"
# Highest value first: pilot state, then states where judgments are enforced, then the rest.
PRIORITY = ("wv.", "fl.", "nc.", "oh.", "pa.", "ga.", "al.", "la.", "sc.", "mi.", "il.", "ny.",
            "in.", "tx.", "ca.", "nj.")  # fmt: skip


# Object storage takes files up to lake_sync.MAX_BYTES (4.9 GB). A table file bigger than
# SPLIT_BYTES is rewritten as several files of about CHUNK_BYTES: <part>.parquet,
# <part>_1.parquet, ... Readers glob */<table>/*.parquet, so the split is invisible to them.
SPLIT_BYTES = 40_000_000
CHUNK_BYTES = 30_000_000


def _part_files(table_dir: Path, part: str) -> list[Path]:
    return sorted(table_dir.glob(f"{part}.parquet")) + sorted(table_dir.glob(f"{part}_*.parquet"))


class QualityError(RuntimeError):
    """A built part broke a provenance rule; it is not exported or marked finished."""


def check_part(con: duckdb.DuckDBPyConnection, out_dir: Path, part: str) -> None:
    """Run the quality gates on a scratch DB before its part is exported. Provenance
    violations (a fact row that does not trace to its source record, fetch and source) fail
    the part. Invariant violations are written to out_dir/_quality/<part>.json and logged,
    so real data that breaks one is visible without stopping every build."""
    from equity.config import doc_types
    from equity.quality.gates import (
        filled_tables,
        invariant_violations,
        provenance_violations,
    )

    names = {str(r[0]) for r in con.execute(
        "SELECT table_name FROM information_schema.tables").fetchall()}  # fmt: skip
    present = sorted(filled_tables(con, sorted(set(FACT_TABLES) & names)))
    hard = provenance_violations(con, present)
    soft = invariant_violations(con, doc_types())
    if soft or hard:
        qdir = out_dir / "_quality"
        qdir.mkdir(parents=True, exist_ok=True)
        (qdir / f"{part}.json").write_text(json.dumps(
            {"provenance": [str(v) for v in hard], "invariants": [str(v) for v in soft]},
            indent=1))  # fmt: skip
        for v in soft:
            print(f"quality warning {out_dir.name} {part}: {v}", flush=True)
    if hard:
        raise QualityError(f"{out_dir.name} {part}: " + "; ".join(str(v) for v in hard))


def export_part(work_db: Path, out_dir: Path, part: str) -> dict[str, int]:
    """Copy every non-empty table of a scratch DB to out_dir/<table>/<part>.parquet (zstd),
    split into <part>_<i>.parquet chunks when one file would exceed SPLIT_BYTES. The quality
    gates run first (check_part)."""
    con = duckdb.connect(str(work_db), read_only=True)
    counts: dict[str, int] = {}
    try:
        check_part(con, out_dir, part)
        for table in all_tables():
            row = con.execute(f"SELECT count(*) FROM {table}").fetchone()  # noqa: S608
            n = 0 if row is None else int(row[0])
            table_dir = out_dir / table
            for old in _part_files(table_dir, part):  # an earlier export of this part
                old.unlink()
            if n == 0:
                continue
            table_dir.mkdir(parents=True, exist_ok=True)
            # Write under a temporary name and rename when complete, so a build stopped
            # mid-write never leaves a truncated part for the catalog or the storage sync.
            whole = table_dir / f"{part}.parquet.tmp"
            con.execute(
                f"COPY (SELECT * FROM {table}) TO '{whole.as_posix()}' "  # noqa: S608
                "(FORMAT PARQUET, COMPRESSION ZSTD)"
            )
            size = whole.stat().st_size
            if size <= SPLIT_BYTES:
                whole.replace(table_dir / f"{part}.parquet")
            else:
                chunks = -(-size // CHUNK_BYTES)
                step = -(-n // chunks)
                tmps = []
                for i in range(chunks):
                    tmp = table_dir / f"{part}_{i}.parquet.tmp"
                    con.execute(
                        f"COPY (SELECT * FROM {table} ORDER BY rowid LIMIT {step} "  # noqa: S608
                        f"OFFSET {i * step}) TO '{tmp.as_posix()}' "
                        "(FORMAT PARQUET, COMPRESSION ZSTD)"
                    )
                    tmps.append(tmp)
                for i, tmp in enumerate(tmps):
                    tmp.replace(
                        table_dir / (f"{part}.parquet" if i == 0 else f"{part}_{i}.parquet")
                    )
                whole.unlink()
            counts[table] = n
    finally:
        con.close()
    return counts


def drop_known(work_db: Path, out_dir: Path) -> dict[str, int]:
    """For a polled feed (append_polls: each poll is a new part of the same source): delete
    from the new poll's scratch DB every fact row that is still what the feed last said of its
    domain key (the newest stored version has the same fact_hash), then the source records
    nothing points at any more. A value that changed and changed back is kept: its newest stored
    version is another. Stored versions come from the parts themselves or, for parts not local,
    from equity.poll_index's keys. The fetch_log row stays, so every poll is on record. Returns
    rows dropped per table."""
    from equity.poll_index import known_file, versions

    con = duckdb.connect(str(work_db))
    dropped: dict[str, int] = {}
    try:
        kept_records: list[str] = []
        for table, spec in sorted(FACT_TABLES.items()):
            exists = con.execute(
                "SELECT count(*) FROM information_schema.tables WHERE table_name = ?", [table]
            ).fetchone()
            if not exists or not exists[0]:
                continue
            kept_records.append(f"SELECT source_record_id FROM {table}")  # noqa: S608
            prior = (
                sorted((out_dir / table).glob("*.parquet")) if (out_dir / table).is_dir() else []
            )
            if (known := known_file(out_dir, table)) is not None:
                prior.append(known)  # the keys of parts that need not be local
            if not prior:
                continue
            key = ["source_id", *spec.domain_key]
            same = " AND ".join(f"p.{c} IS NOT DISTINCT FROM t.{c}" for c in [*key, "fact_hash"])
            # Catalog table/column names and lake paths only. A row the new poll itself already
            # superseded is no current value: any stored copy of it will do.
            delete = (
                f"DELETE FROM {table} t WHERE EXISTS (SELECT 1 FROM "  # noqa: S608
                f"(SELECT *, max(seen) OVER (PARTITION BY {', '.join(key)}) AS latest "
                f"FROM ({versions(con, table, prior)})) p WHERE {same} "
                "AND (t.superseded_at IS NOT NULL OR p.seen IS NOT DISTINCT FROM p.latest))"
            )
            row = con.execute(delete).fetchone()
            if row and row[0]:
                dropped[table] = int(row[0])
        if kept_records:
            row = con.execute(
                "DELETE FROM source_record WHERE source_record_id NOT IN "  # noqa: S608
                f"({' UNION '.join(kept_records)})"
            ).fetchone()
            if row and row[0]:
                dropped["source_record"] = int(row[0])
    finally:
        con.close()
    return dropped


def export_source(work_db: Path, out_dir: Path) -> dict[str, int]:
    """Export a whole scratch DB as one part and write the source's _counts.json."""
    counts = export_part(work_db, out_dir, "00000")
    (out_dir / "_counts.json").write_text(json.dumps(counts, indent=2, sort_keys=True))
    return counts


# After this many neighbouring partitions fail, the build tries the last unfinished one of the
# plan: if that one loads, the site answers and only these partitions are bad; if not, it stops.
MAX_SKIPS_IN_A_ROW = 3
# A build with this many bad partitions stops: something is wrong with more than a few of them.
# Failures an adapter expects (its skip_errors) do not count, or a site with many days it never
# answers for would hide the days after them.
MAX_LEFT = 50
LEFT = "left.json"  # in _quality/: the partitions the last build left, and why (no messages)
FAILED_BUILDS = "failed_builds.txt"  # in data/logs/: read by lake.yml, which fails the job


class PartitionsLeft(RuntimeError):
    """The build read every partition it could; the ones named here failed and are asked again
    by the next build."""


def mark_part(
    out: Path, part: str, params: dict[str, str], counts: dict[str, int], build: str | None = ""
) -> None:
    """Write the marker that calls a part finished, once its files are all in place. `build` is
    the id of this fetch of the part (a new one by default), so that two machines' fetches of one
    day are never taken for each other (lake_sync.another_fetch)."""
    marker: dict[str, Any] = {"params": params, "counts": counts}
    if build is not None:
        marker["build"] = build or uuid.uuid4().hex
    (out / "_parts").mkdir(exist_ok=True)
    write_whole(out / "_parts" / f"{part}.json", json.dumps(marker, sort_keys=True))


def _drop_db(work_db: Path) -> None:
    work_db.unlink(missing_ok=True)
    Path(str(work_db) + ".wal").unlink(missing_ok=True)


def _note_left(out: Path, left: list[dict[str, Any]]) -> None:
    path = out / "_quality" / LEFT
    if left:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(left, indent=1))
    else:
        path.unlink(missing_ok=True)


def refused(error: BaseException) -> bool:
    """The site said no (a CAPTCHA, a challenge, a login, HTTP 401 or 403, or its robots.txt):
    nothing more is asked of it."""
    from equity.adapters.http import AccessDenied
    from equity.adapters.recorder_platform import ChallengeError

    return isinstance(error, ChallengeError | AccessDenied) or bool(_REFUSED.search(str(error)))


def _leaves_the_rest(adapter: Any, error: Exception) -> bool:
    """Whether a partition's failure is its own, so the build goes on with the others. Not when
    the site refused, when this machine is out of disk or memory, or for a polled feed, whose
    polls are only right in order (an adapter's skip_errors are its own word that they are)."""
    if isinstance(error, getattr(adapter, "skip_errors", ())):
        return True
    machine = (MemoryError, duckdb.IOException, duckdb.OutOfMemoryException)
    disk = isinstance(error, OSError) and error.errno in (errno.ENOSPC, errno.EDQUOT, errno.EROFS)
    polls = getattr(adapter, "append_polls", False)
    return not (refused(error) or isinstance(error, machine) or disk or polls)


def build(source_id: str, raw_dir: Path = DATA / "raw", lake: Path | None = None) -> dict[str, int]:
    """Ingest one source partition by partition. Each partition gets a small scratch DB,
    is exported to its own Parquet part and marked done, so disk stays bounded and an
    interrupted build resumes where it stopped. (First-load semantics: partitions of one
    source never share domain keys, so per-partition loading equals a whole-source load.)

    A partition that fails (_leaves_the_rest) is left unfinished, noted in _quality/left.json,
    and the build goes on, so one bad file or day does not keep the rest out. After
    MAX_SKIPS_IN_A_ROW neighbouring failures the last unfinished partition is tried: if it
    fails too, the site is down and the build stops (days left by earlier builds, with finished
    days between them, do not add up, or the days after them would never be reached). A build
    with partitions left ends in PartitionsLeft and writes no _counts.json, so it is never
    taken for a finished source, and the next build asks for them again."""
    from equity.adapters.registry import by_source_id
    from equity.extend import resume
    from equity.ingest import partitions, run

    refuse_paused(source_id)
    WORK.mkdir(parents=True, exist_ok=True)
    out = (lake or LAKE) / source_id
    resume(out)  # new days that a stopped `refresh finish` had begun to put in place
    done_dir = out / "_parts"
    done_dir.mkdir(parents=True, exist_ok=True)
    adapter = by_source_id(source_id)()
    plan_path = out / "_plan.json"
    if plan_path.exists():
        requests = json.loads(plan_path.read_text())
        if getattr(adapter, "rolling_plan", False):
            # A source that lists only its current partitions (a weekly file kept two weeks):
            # partitions listed now and not yet planned are appended, so finished parts keep
            # their numbers and a later build reads the new ones.
            new = [p for p in partitions(adapter) if p not in requests]
            if new:
                requests += new
                plan_path.write_text(json.dumps(requests, indent=1))
    else:
        requests = list(partitions(adapter))
        plan_path.write_text(json.dumps(requests, indent=1))
    if getattr(adapter, "single_store", False):
        return _build_single_store(source_id, adapter, requests, out, raw_dir)
    # Every partition starts from a copy of one migrated, empty database: running all the
    # migrations again cost 0.5 s of CPU a partition, a copy costs 0.04 s (run() still checks
    # the migration checksums).
    template = WORK / f"{source_id}-template.duckdb"
    template.unlink(missing_ok=True)
    empty = connect(str(template))
    migrate(empty, system_clock)
    empty.close()
    left: list[dict[str, Any]] = []
    in_a_row = unexpected = 0

    def load(i: int) -> Exception | None:
        """Build one partition; the error of one that is left for the next build."""
        nonlocal unexpected
        part, params = f"{i:05d}", requests[i]
        work_db = WORK / f"{source_id}-{part}.duckdb"
        _drop_db(work_db)  # left by a build killed mid-part
        shutil.copyfile(template, work_db)
        try:
            run(adapter, str(work_db), raw_dir, [params])
            if getattr(adapter, "append_polls", False):
                drop_known(work_db, out)
            counts = export_part(work_db, out, part)
        except Exception as e:
            if not _leaves_the_rest(adapter, e):
                raise
            left.append({"part": part, "error": describe(e)})
            traceback.clear_frames(e.__traceback__)  # they hold the part's open database
            _drop_db(work_db)
            print(f"left {source_id} {part} {params}: {e}", flush=True)
            _note_left(out, left)
            unexpected += not isinstance(e, getattr(adapter, "skip_errors", ()))
            if unexpected >= MAX_LEFT:
                raise PartitionsLeft(f"{source_id}: {left_summary(left)}") from e
            return e
        mark_part(out, part, params, counts)
        _drop_db(work_db)
        return None

    for i, params in enumerate(requests):
        part = f"{i:05d}"
        marker = done_dir / f"{part}.json"
        if marker.exists():
            made_for = json.loads(marker.read_text()).get("params", params)
            if made_for != params:
                raise RuntimeError(
                    f"{source_id} {part}: finished as {made_for}, but the plan here has {params}. "
                    "This plan is not the one the stored parts were built from: skipping by "
                    "number would leave a partition unread"
                )
            in_a_row = 0  # a finished partition between two failures: not in a row
            continue
        error = load(i)
        in_a_row = 0 if error is None else in_a_row + 1
        if error is not None and in_a_row >= MAX_SKIPS_IN_A_ROW:
            later = [n for n in range(i + 1, len(requests))
                     if not (done_dir / f"{n:05d}.json").exists()]  # fmt: skip
            if later and load(later[-1]) is not None:
                raise error
            in_a_row = 0
    template.unlink(missing_ok=True)
    if left:
        raise PartitionsLeft(f"{source_id}: {left_summary(left)}")
    _note_left(out, [])
    total: dict[str, int] = defaultdict(int)
    for m in done_dir.glob("*.json"):
        for t, n in json.loads(m.read_text())["counts"].items():
            total[t] += n
    if not getattr(adapter, "append_polls", False):
        note_repeats(out)
    note_gaps(out)
    (out / "_counts.json").write_text(json.dumps(dict(total), indent=2, sort_keys=True))
    return dict(total)


def build_reread(source_id: str) -> None:
    """Read the newest finished days a second time, when a refresh asked for it (equity.extend),
    into the folder beside the lake that its `finish` compares with the stored parts. Read after the
    new days: where a finished day still shows its documents, the site answered to the end."""
    from equity.extend import reread_folder

    aside = reread_folder(LAKE, source_id)
    if (aside / "_plan.json").exists() and not (aside / "_counts.json").exists():
        try:
            build(source_id, aside.parent / "_raw", aside.parent)
        except PartitionsLeft as e:  # `finish` compares the others, and counts these
            print(f"second reading: {e}", file=sys.stderr)


# Rows of one table that note_repeats compares: a hosted runner has 16 GB of memory.
MAX_COMPARED_ROWS = 20_000_000


def note_repeats(out: Path) -> dict[str, int]:
    """Records stored by more than one part of a source, per fact table, written to
    _quality/repeats.json with examples and logged (nothing is removed: which copy is right is
    not known here). Each part is checked on its own as it is built, so only this sees a
    document that two partitions both returned. Compares the parts on this machine; those a
    resumed build left in storage are not read."""
    report: dict[str, dict[str, Any]] = {}
    con = duckdb.connect()
    for table, spec in sorted(FACT_TABLES.items()):
        files = sorted((out / table).glob("*.parquet"))
        if table == "data_issue" or len({f.stem.split("_")[0] for f in files}) < 2:
            continue
        paths = ", ".join(f"'{f.as_posix()}'" for f in files)
        source = f"read_parquet([{paths}], union_by_name = true, filename = true)"
        rows = con.execute(f"SELECT count(*) FROM {source}").fetchall()[0][0]  # noqa: S608
        if rows > MAX_COMPARED_ROWS:
            print(f"repeats not checked {out.name} {table}: {rows:,} rows", flush=True)
            continue
        key = ", ".join(["source_id", *spec.domain_key])
        found = con.execute(
            "SELECT count(*) OVER (), * FROM (SELECT list(DISTINCT "  # noqa: S608
            r"regexp_extract(filename, '(\d+)(_\d+)?\.parquet$', 1)) AS parts, "
            f"{key} FROM {source} WHERE superseded_at IS NULL GROUP BY {key} "
            "HAVING len(parts) > 1) ORDER BY parts LIMIT 5"
        ).fetchall()
        if found:
            n = int(found[0][0])
            examples = [{"parts": sorted(r[1]), "key": [str(v) for v in r[2:]]} for r in found]
            report[table] = {"records": n, "examples": examples}
            where = ", ".join(examples[0]["parts"])
            print(
                f"quality warning {out.name}: {n:,} {table} records are in more than one part, "
                f"e.g. parts {where}",
                flush=True,
            )
    con.close()
    path = out / "_quality" / "repeats.json"
    path.unlink(missing_ok=True)
    if report:
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(report, indent=1))
    return {t: r["records"] for t, r in report.items()}


def replay(source_id: str, raw_dir: Path = DATA / "raw") -> dict[str, int]:
    """Re-normalize a built source from its stored raw responses, part by part, with the
    current adapter code (after a normalization fix) and without fetching anything. Each
    part's fetch_log names its raw files; a part whose raw files are missing is refused, so
    a replay never half-rebuilds a part. Exports go through the quality gates as in build."""
    import gzip

    from equity.adapters.base import Fetched
    from equity.adapters.registry import by_source_id
    from equity.ingest import load_fetched

    out = LAKE / source_id
    adapter = by_source_id(source_id)()
    parts = sorted(m.stem for m in (out / "_parts").glob("*.json"))
    plans: dict[str, list[Path]] = {}
    for part in parts:
        logs = _part_files(out / "fetch_log", part)
        if not logs:
            raise RuntimeError(f"{source_id} {part}: no fetch_log to replay")
        paths = ", ".join(f"'{p.as_posix()}'" for p in logs)
        q = duckdb.connect()
        sql = f"SELECT raw_path FROM read_parquet([{paths}]) ORDER BY retrieved_at"  # noqa: S608
        raws = [Path(str(r[0])) for r in q.execute(sql).fetchall()]
        q.close()
        missing = [r for r in raws if not r.exists() or not r.with_suffix(".json").exists()]
        if missing:
            raise RuntimeError(f"{source_id} {part}: raw responses missing: {missing[:3]}")
        plans[part] = raws
    WORK.mkdir(parents=True, exist_ok=True)
    template = WORK / f"{source_id}-replay-template.duckdb"  # as in build(): migrate once
    template.unlink(missing_ok=True)
    empty = connect(str(template))
    migrate(empty, system_clock)
    empty.close()
    for part, raws in plans.items():
        work_db = WORK / f"{source_id}-{part}.duckdb"
        work_db.unlink(missing_ok=True)
        Path(str(work_db) + ".wal").unlink(missing_ok=True)
        shutil.copyfile(template, work_db)
        con = connect(str(work_db))
        for raw in raws:
            meta = json.loads(raw.with_suffix(".json").read_text())
            with gzip.open(raw, "rb") as fh:
                content = fh.read()
            when = datetime.fromisoformat(meta["retrieved_at"])
            fetched = Fetched(source_id, meta["request"], when, int(meta["http_status"]),
                              content, meta.get("content_type") or "")  # fmt: skip
            load_fetched(con, adapter, fetched, raw, system_clock)
        con.close()
        counts = export_part(work_db, out, part)
        marker = out / "_parts" / f"{part}.json"
        was = json.loads(marker.read_text())
        mark_part(out, part, was.get("params", {}), counts, was.get("build"))  # the same fetch
        work_db.unlink(missing_ok=True)
        Path(str(work_db) + ".wal").unlink(missing_ok=True)
        print(f"replayed {source_id} {part}", flush=True)
    template.unlink(missing_ok=True)
    planned = json.loads((out / "_plan.json").read_text()) if (out / "_plan.json").exists() else []
    if len(planned) > len(parts):  # still being built: _counts.json would call it finished
        return {}
    total: dict[str, int] = defaultdict(int)
    for m in (out / "_parts").glob("*.json"):
        for t, n in json.loads(m.read_text())["counts"].items():
            total[t] += n
    (out / "_counts.json").write_text(json.dumps(dict(total), indent=2, sort_keys=True))
    return dict(total)


def _build_single_store(
    source_id: str, adapter: Any, requests: list[dict[str, str]], out: Path, raw_dir: Path
) -> dict[str, int]:
    """Snapshot series (weekly lists, daily files with corrections): one key can come back in
    a later partition, so every partition is loaded in order into ONE store, where the loader
    supersedes or keeps rows, and exported as one part. Rebuilt whole each time. The new part is
    made and checked aside; only then does it take the place of the last build."""
    from equity.ingest import run

    work_db = WORK / f"{source_id}-all.duckdb"
    work_db.unlink(missing_ok=True)
    run(adapter, str(work_db), raw_dir, requests)
    aside = WORK / f"{source_id}-new" / source_id
    shutil.rmtree(aside.parent, ignore_errors=True)
    aside.mkdir(parents=True)
    try:
        counts = export_part(work_db, aside, "00000")
    finally:
        shutil.rmtree(out / "_quality", ignore_errors=True)
        if (aside / "_quality").exists():
            shutil.copytree(aside / "_quality", out / "_quality")
    # Unfinished while the files change places: a stop here must not pass for a whole build.
    (out / "_counts.json").unlink(missing_ok=True)
    for old in out.glob("*/*.parquet"):
        old.unlink()
    for new in sorted(aside.glob("*/*.parquet")):
        (out / new.parent.name).mkdir(exist_ok=True)
        shutil.move(new, out / new.parent.name / new.name)
    shutil.rmtree(aside.parent, ignore_errors=True)
    work_db.unlink(missing_ok=True)
    Path(str(work_db) + ".wal").unlink(missing_ok=True)
    (out / "_counts.json").write_text(json.dumps(counts, indent=2, sort_keys=True))
    return counts


def write_plan(source_id: str, extra: dict[str, str], lake: Path | None = None) -> int:
    """Write a source's partition plan with `extra` params added to every partition (e.g. a
    doc-code filter), so a later `build` loads that subset. Refuses once building started:
    finished parts were made under the old plan."""
    from equity.adapters.registry import by_source_id
    from equity.ingest import partitions

    refuse_paused(source_id)
    out = (lake or LAKE) / source_id
    if any((out / "_parts").glob("*.json")):
        raise RuntimeError(f"{source_id}: parts already built; remove {out} to re-plan")
    out.mkdir(parents=True, exist_ok=True)
    adapter = by_source_id(source_id)()
    requests = [{**params, **extra} for params in partitions(adapter)]
    (out / "_plan.json").write_text(json.dumps(requests, indent=1))
    return len(requests)


def replan(source_id: str, lake: Path | None = None) -> tuple[int, int]:
    """Re-cut the unfinished partitions of a source that is part-way built, keeping every
    finished part. Finished parts are renumbered to the front of the new plan (Parquet files
    and markers renamed to match); each unfinished partition is replaced by the adapter's
    split_partition() pieces. Returns (kept, new partitions). Refuses when a finished part's
    Parquet is not on this machine: storage would keep it under the number a new part takes."""
    from equity.adapters.registry import by_source_id

    out = (lake or LAKE) / source_id
    plan = json.loads((out / "_plan.json").read_text())
    done_dir = out / "_parts"
    done = {int(m.stem) for m in done_dir.glob("*.json")}
    adapter = by_source_id(source_id)()
    split = getattr(adapter, "split_partition", None)
    kept = [i for i in range(len(plan)) if i in done]
    absent = [
        f"{i:05d}" for i in kept
        for t, n in json.loads((done_dir / f"{i:05d}.json").read_text()).get("counts", {}).items()
        if n and not _part_files(out / t, f"{i:05d}")
    ]  # fmt: skip
    if absent:
        raise RuntimeError(
            f"{source_id}: finished parts {sorted(set(absent))[:3]} are not on this machine, and "
            f"renumbering them would lose them; run `equity.lake_sync pull-parts {source_id}` first"
        )
    # Windows from an earlier replan are folded back into their county first, so replanning
    # again re-cuts them instead of keeping the old cut.
    todo: list[dict[str, str]] = []
    for i, params in enumerate(plan):
        if i in done:
            continue
        base = params
        if split and "county_fips" in params:
            base = {k: v for k, v in params.items() if k not in ("oid_min", "oid_max")}
        if base not in todo:
            todo.append(base)
    pending: list[dict[str, str]] = []
    for params in todo:
        pending.extend(split(params) if split else [params])
    # Two-phase rename so old and new part numbers never collide.
    moves = {old: new for new, old in enumerate(kept)}
    for stage in ("tmp", "final"):
        for old, new in moves.items():
            src_name = f"{old:05d}" if stage == "tmp" else f"tmp{old:05d}"
            dst_name = f"tmp{old:05d}" if stage == "tmp" else f"{new:05d}"
            for f in [*out.glob(f"*/{src_name}.parquet"), *out.glob(f"*/{src_name}_*.parquet")]:
                f.rename(f.with_name(dst_name + f.name[len(src_name) :]))
            (done_dir / f"{src_name}.json").rename(done_dir / f"{dst_name}.json")
    new_plan = [plan[i] for i in kept] + pending
    (out / "_plan.json").write_text(json.dumps(new_plan, indent=1))
    for w in WORK.glob(f"{source_id}-*.duckdb*"):
        w.unlink()
    return len(kept), len(pending)


def build_catalog(lake: Path = LAKE, catalog: Path = CATALOG) -> list[str]:
    """Views named like the schema tables, each reading that table's Parquet parts from every
    source folder. Tables without any Parquet yet stay as empty migrated tables."""
    catalog.unlink(missing_ok=True)
    con = connect(str(catalog))
    migrate(con, system_clock)
    made: list[str] = []
    for table in all_tables():
        files = sorted(lake.glob(f"*/{table}/*.parquet"))
        if not files:
            continue
        paths = ", ".join(f"'{p.as_posix()}'" for p in files)
        # Lookup/provenance rows (source, address, ...) repeat across parts: dedupe them.
        distinct = "" if table in FACT_TABLES else "DISTINCT "
        con.execute(f"DROP TABLE {table}")
        con.execute(
            f"CREATE VIEW {table} AS SELECT {distinct}* FROM "  # noqa: S608
            f"read_parquet([{paths}], union_by_name = true)"
        )
        made.append(table)
    con.close()
    return made


def _host(source_id: str) -> str:
    from equity.adapters.registry import by_source_id

    cls = by_source_id(source_id)
    url = getattr(cls, "layer_url", "") or getattr(cls, "url", "")
    if url and not isinstance(url, str):  # worked out by the adapter itself
        url = getattr(cls(), "url", "")
    if not url:
        # Adapters without a URL attribute name their endpoint in the source row.
        url = cls().source_row().get("base_url", "")
    return urllib.parse.urlsplit(str(url)).netloc or source_id


def manual_sources() -> set[str]:
    """Lists no script may download: their file is saved by hand on one machine, never on a
    hosted one, which used to try them every six hours."""
    from equity.adapters.registry import REGISTRY

    return {c.source_id for c in REGISTRY if c.access_method == "manual"}


def hosted_sources() -> set[str]:
    """Every source the hosted loader builds until it is finished (host_groups)."""
    by_hand = manual_sources() | paused().keys()
    return {*parcel_sources(), *hosted_recorders().sources} - by_hand


def host_groups(lake: Path = LAKE) -> list[dict[str, str]]:
    """Unfinished sources grouped by the host they load from, in priority order: one group
    per parallel loader, so each host still sees one build at a time. The hosted recorders
    (hosted_recorders) are slow sites that need little of a machine, so they share a few jobs."""
    recorders = hosted_recorders()
    by_hand = manual_sources() | paused().keys()
    groups: dict[str, list[str]] = defaultdict(list)
    for sid in plan([*parcel_sources(), *sorted(recorders.sources)]):
        if sid in by_hand:
            continue
        if (lake / sid / "_counts.json").exists() or (lake / sid / STOPPED).exists():
            continue
        if sid not in groups[_host(sid)]:
            groups[_host(sid)].append(sid)
    out, packed = [], []
    for host, sids in groups.items():
        if sids and recorders.sources.issuperset(sids):
            packed.append(sids)
        elif sids:
            out.append({"host": host, "sources": " ".join(sids), "parallel": "1",
                        "push_every": "600"})  # fmt: skip
    for n in range(min(recorders.jobs, len(packed))):
        sids = [s for host_sids in packed[n :: recorders.jobs] for s in host_sids]
        out.append({"host": f"recorders {n + 1}", "sources": " ".join(sids),
                    "parallel": str(recorders.parallel),
                    "push_every": str(recorders.push_every_s)})  # fmt: skip
    return out


@dataclass(frozen=True)
class HostedRecorders:
    sources: frozenset[str]
    jobs: int
    parallel: int
    push_every_s: int


def hosted_recorders() -> HostedRecorders:
    """The recorder and docket backfills the hosted loader builds (config/hosted_recorders.yaml)."""
    cfg = yaml.safe_load((CONFIG_DIR / "hosted_recorders.yaml").read_text())
    return HostedRecorders(frozenset(cfg["sources"]), cfg["jobs"], cfg["parallel"],
                           cfg["push_every_s"])  # fmt: skip


BUSY_WAIT_S = 300.0  # before a site that another machine is reading is asked for again
MAX_WAITS = 5  # leases of builds that ended here without giving them back, for one site
LAPSE_S = site_lease.HOURS * 3600 + BUSY_WAIT_S  # a killed build's site is free by then
_REFUSED = re.compile(r"\bHTTP 40[13]\b|captcha", re.I)


def note_refusal(source_id: str, error: Exception, lake: Path) -> None:
    """Mark a hosted recorder, or any county recorder index, stopped when its site refused us
    (a CAPTCHA, a challenge, a login, HTTP 401 or 403), so no later run tries it again until the
    owner says so. A site that is down or a robots.txt that forbids the page leaves no mark: the
    first is worth retrying, and the second is checked before any page is read."""
    from equity.adapters.http import AccessDenied

    if source_id not in hosted_recorders().sources and not source_id.endswith(".recorder_index"):
        return
    if isinstance(error, AccessDenied) or not refused(error):
        return
    note = {"at": system_clock().isoformat(), "error": type(error).__name__,
            "message": str(error)[:300]}  # fmt: skip
    (lake / source_id / STOPPED).write_text(json.dumps(note, sort_keys=True))
    print(f"stopped {source_id}: the site refused; not tried again", flush=True)


FEED_LIMIT_S = 270  # a feed is one small file: four tries of 60 seconds each and their waits
DEAD_FEEDS = 6  # so many stopped in one run: the courts' system is down, not one court


def is_court_feed(source_id: str) -> bool:
    """A federal court's RSS feed. It lists about one day of filings: what no run reads in that
    time is gone, while every other source still has it tomorrow."""
    return source_id.endswith(".rss")


def plan(source_ids: list[str]) -> list[str]:
    """The order to build in: court feeds, then by PRIORITY. A feed takes seconds and a slow list
    hours, so four lists started first left 103 of 104 feeds unread (2026-12-30)."""

    def rank(sid: str) -> tuple[int, str]:
        if is_court_feed(sid):
            return -1, sid
        for i, prefix in enumerate(PRIORITY):
            if sid.startswith(prefix):
                return i, sid
        return len(PRIORITY), sid

    return sorted(source_ids, key=rank)


# Sources `run` builds besides parcels, zoning and lien configs. ny.nyc.acris.real is loaded
# under a doc-code plan (deeds, mortgages, satisfactions, liens) written by `lake plan --set`;
# the plan is synced with the lake, so the hosted loader resumes it as planned.
EXTRA_SOURCES = ("wv.statewide.delinquent", "ny.nyc.acris.real", "ny.nyc.dof.condo_units",
                 "pa.allegheny.assessments", "hi.honolulu.owners", "co.sos.ucc",
                 "dc.dlcp.business", "pa.dos.business", "ny.sos.business", "ct.sos.business",
                 "co.sos.business", "or.sos.business", "ia.sos.business", "ri.sos.business",
                 "md.baltimore_city.citation_liens", "tx.harris.jp.judgments",
                 "tx.travis.tax_delinquent", "vt.tax.property_transfers_archive",
                 "mi.detroit.blight_judgments",
                 "ne.douglas.tax_liens", "us.hud.fha_reo", "us.federalregister.realty_notices",
                 "us.federalregister.loan_sales", "us.fhfa.hpi_zip5", "us.fhfa.hpi_tract",
                 "ny.orpts.residential_assessment_ratios", "ny.orpts.equalization_rates",
                 "ct.opm.equalized_grand_list",
                 "us.sba.chargeoffs", "ny.sos.name_history", "co.sos.name_changes",
                 "co.sos.charity_people", "ct.sos.name_changes")  # fmt: skip


def match_run_sources() -> set[str]:
    """Every source a match run reads (equity.matching.resolve STATES, courts and writs
    included), so a source wired into a run is built by the hosted loader without being listed
    by hand. Left out: court RSS feeds, which config/refresh polls in append mode, a source
    whose config says `enabled: false`, which waits for an owner ruling and plans nothing, and
    a source a run names before it is registered, which nothing here can build yet."""
    from equity.adapters.registry import REGISTRY
    from equity.matching.resolve import STATES, state_sources

    found = {s for state, spec in STATES.items()
             for s in [*state_sources(state), *(spec.get("courts") or []),
                       *(spec.get("writs") or [])]}  # fmt: skip
    return {c.source_id for c in REGISTRY
            if c.source_id in found and not c.source_id.endswith(".rss")
            and getattr(getattr(c(), "config", None), "enabled", True)}  # fmt: skip


# Config-driven families the hosted loader also builds: recorded sales and transfers
# (config/deeds), licences (config/licenses), published person lists such as unclaimed property
# (config/person_lists), and Cook County Medical Examiner lists. Before 2026-12-09 these were
# built only by hand from a session, so 100+ registered sources were never loaded.
HOSTED_FAMILIES = ("equity.adapters.deeds.DeedAdapter", "equity.adapters.licenses.LicenseAdapter",
                   "equity.adapters.person_lists.PersonListAdapter",
                   "equity.adapters.death_records._CookMEList")  # fmt: skip
# Federal registries and lists that download themselves (no hand-saved file, no key, no login).
# Left out: court RSS (polled by the refresh workflow), FCC ULS and DOL WHD (read hand-saved
# files), voter files (use limits: the owner decides per state).
HOSTED_FEDERAL = ("us.eia.form860", "us.treasury.qoz_2027", "us.sba.7a_504_loans",
                  "us.sba.ppp_loans", "us.dol.msha_mines", "us.dol.msha_assessed_penalties",
                  "us.hhs_oig.leie", "us.epa.echo.administrative_orders",
                  "us.cms.opt_out_affidavits", "us.cms.revoked_providers", "us.cms.nppes",
                  "us.cms.open_payments", "us.fdic.institutions", "us.fdic.locations",
                  "us.ncua.credit_unions", "us.treasury.ofac_sdn", "us.treasury.ofac_consolidated",
                  "us.sec.form_d", "us.sec.insiders", "us.sec.submissions", "us.sec.iapd_advisers",
                  "us.irs.eo_bmf", "us.irs.990_officers", "us.usaspending.recipients",
                  "us.irs.ptin_holders", "us.dol.form5500", "us.epa.frs.owners_operators",
                  "tx.rrc.p5_organizations",
                  "us.fmcsa.carrier_census", "us.fmcsa.licensing_insurance",
                  "us.fda.drug_establishments",
                  "us.senate.lda_registrants", "us.senate.lda_clients", "us.senate.lda_lobbyists",
                  "fl.dor.sdf")  # fmt: skip


def _family(cls: type) -> str:
    base = cls.__mro__[1]
    return f"{base.__module__}.{base.__name__}"


def parcel_sources() -> list[str]:
    """Every registered parcel, zoning, lien-config, deed, licence, person-list, hosted federal
    and match-run source (what `run` builds when not given --only)."""
    from equity.adapters.registry import REGISTRY

    in_runs = match_run_sources()
    return [
        c.source_id for c in REGISTRY
        if c.source_id.endswith((".parcels", ".zoning")) or c.source_id in EXTRA_SOURCES
        or c.__module__ == "equity.adapters.liens" or c.source_id in in_runs
        or c.source_id in HOSTED_FEDERAL or _family(c) in HOSTED_FAMILIES
    ]  # fmt: skip


def run_all(max_parallel: int, min_free_gb: float, only: list[str] | None = None) -> None:
    """Build sources in priority order, at most one per host at a time and no more of a vendor's
    than config/site_limits.yaml allows, stopping new builds when free disk drops below
    min_free_gb. A source whose site another machine is reading (equity.site_lease) is tried
    again while other builds run, or while the lease of a build killed here may be what keeps it
    out, and left for the next run after that. The end of a failed
    build's log is printed as equity.build_report words it (the hosted loader's log is public),
    and the source is added to data/logs/failed_builds.txt, which is emptied first.
    Court feeds go first (plan). While something else waits they leave it one place, and one
    that takes more than FEED_LIMIT_S is stopped. After DEAD_FEEDS of those they get one place
    only, so that courts that are down hold up nothing."""
    queue = plan(only or parcel_sources())
    if barred := [s for s in queue if s in paused()]:
        print(f"paused, not built: {' '.join(barred)}", flush=True)
    queue = [s for s in queue if s not in paused()
             and not (LAKE / s / "_counts.json").exists()
             and not (LAKE / s / START_FAILED).exists()
             and not (LAKE / s / STOPPED).exists()]  # fmt: skip
    running: dict[str, tuple[subprocess.Popen[bytes], str]] = {}
    started: dict[str, float] = {}
    dead_feeds = 0
    hosts = {s: _host(s) for s in queue}
    needs = {s: site_lease.groups(s) for s in queue}
    in_use: Counter[str] = Counter()
    again: dict[str, float] = {}  # source: when its site may be asked for again
    left_at: dict[str, float] = {}  # site or group: when a build that had it was killed here
    waits: Counter[str] = Counter()
    for note in LAKE.glob(".*.site_kept"):  # a run before this one, here, left a site locked
        ago = time.time() - note.stat().st_mtime
        if ago < LAPSE_S:
            sid = note.name[1 : -len(".site_kept")]
            left_at |= {g.name: time.monotonic() - ago for g in site_lease.groups(sid)}

    def startable(s: str) -> bool:
        return (all(in_use[g.name] < g.at_once for g in needs[s])
                and time.monotonic() >= again.get(s, 0.0))  # fmt: skip

    logs = DATA / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    failed = logs / FAILED_BUILDS
    failed.write_text("")
    while queue or running:
        for sid, (proc, host) in list(running.items()):
            if (is_court_feed(sid) and proc.poll() is None
                    and time.monotonic() - started[sid] > FEED_LIMIT_S):  # fmt: skip
                print(f"stopped {sid}: not read in {FEED_LIMIT_S} seconds", flush=True)
                proc.kill()
                proc.wait()
                dead_feeds += 1
            if proc.poll() is not None:
                print(f"done {sid} rc={proc.returncode}", flush=True)
                if proc.returncode == site_lease.BUSY:
                    print(f"busy {sid}: another loader is reading {host}", flush=True)
                    again[sid] = time.monotonic() + BUSY_WAIT_S
                    queue.insert(0 if is_court_feed(sid) else len(queue), sid)  # feeds go first
                elif proc.returncode:
                    why = f"{sid}: {failure_in(logs / f'lake_{sid}.log')}"
                    print(f"failed {why}", flush=True)
                    with failed.open("a") as fh:
                        fh.write(why + "\n")
                in_use.subtract(g.name for g in needs[sid])
                if proc.returncode < 0 or site_lease.kept_note(LAKE, sid).exists():
                    # It could not give its site back: the lease has to lapse. Waited for so
                    # often and no more, or a run could go on for ever.
                    waits.update(g.name for g in needs[sid])
                    left_at |= {g.name: time.monotonic() for g in needs[sid]
                                if waits[g.name] <= MAX_WAITS}  # fmt: skip
                del running[sid]
        ours = {n for n, at in left_at.items() if time.monotonic() < at + LAPSE_S}
        hopeless = [s for s in queue if s in again and ours.isdisjoint(g.name for g in needs[s])]
        if queue and not running and hopeless == queue:
            print(f"stopping: other loaders are reading the sites of {queue}", flush=True)
            break
        free_gb = shutil.disk_usage(DATA).free / 1e9
        for sid in list(queue):
            if len(running) >= max_parallel or free_gb < min_free_gb:
                break
            if not startable(sid):
                continue
            feeds = sum(map(is_court_feed, running))
            others = any(not is_court_feed(s) and startable(s) for s in queue)
            places = 1 if dead_feeds >= DEAD_FEEDS else max(1, max_parallel - 1)
            if is_court_feed(sid) and others and feeds >= places:
                continue
            log = (logs / f"lake_{sid}.log").open("wb")
            proc = subprocess.Popen(  # noqa: S603
                [sys.executable, "-m", "equity.lake", "build", sid], stdout=log, stderr=log
            )
            running[sid] = (proc, hosts[sid])
            in_use.update(g.name for g in needs[sid])
            started[sid] = time.monotonic()
            queue.remove(sid)
            print(f"start {sid} on {hosts[sid]} (free {free_gb:.1f} GB)", flush=True)
        if free_gb < min_free_gb and not running:
            print(f"stopping: {free_gb:.1f} GB free < {min_free_gb} GB; left: {queue}")
            break
        time.sleep(5)
    build_catalog()


def status(lake: Path = LAKE) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for f in sorted(lake.glob("*/_counts.json")):
        out[f.parent.name] = json.loads(f.read_text())
    return out


def _store() -> Store:
    from equity.lake_sync import Store

    return Store(base_url=os.environ.get("SUPABASE_STORAGE_URL", DEFAULT_URL),
                 key=os.environ.get("SUPABASE_SECRET_KEY") or None)  # fmt: skip


def storage_ahead(source_id: str, lake: Path | None = None) -> list[str]:
    """lake_sync.stored_ahead for one source, from the storage the loaders push to. Storage
    that can't be reached counts as holding nothing: a build here uploads nothing, and push
    makes the same check before it does. A source a refresh is rebuilding whole (it has
    cleared its parts and marked them unaccepted) is not asked: storage is meant to be ahead."""
    from equity.lake_sync import UNACCEPTED, stored_ahead

    src = (lake or LAKE) / source_id
    if (src / UNACCEPTED).exists():
        return []

    try:
        return stored_ahead(_store(), src)
    except Exception as e:  # offline or no access: push checks again
        print(f"{source_id}: could not ask storage what it holds ({e}); building",
              file=sys.stderr)  # fmt: skip
        return []


def build_command(source_id: str, storage_check: bool = True) -> int:
    """`lake build`: returns its exit code."""
    if storage_check and (ahead := storage_ahead(source_id)):
        print(f"{source_id}: storage holds {len(ahead)} finished parts this copy lacks "
              f"(first {ahead[0]}); building would fetch them again and the push would "
              f"replace the stored ones. Run `equity.lake_sync pull-state --only "
              f"{source_id}` first.", file=sys.stderr)  # fmt: skip
        return 3
    from equity.extend import began

    LAKE.mkdir(parents=True, exist_ok=True)
    began(LAKE, source_id).touch()
    try:
        try:
            print(json.dumps(build(source_id), indent=2, sort_keys=True))
        except PartitionsLeft:  # the site answers, only not for some days
            build_reread(source_id)
            raise
        build_reread(source_id)
    except Exception as e:
        note_refusal(source_id, e, LAKE)
        traceback.print_exc()
        mine = isinstance(e, PartitionsLeft)  # its message is build_report's own
        print(failure_line(str(e).partition(": ")[2] if mine else describe(e)), flush=True)
        return 1
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="equity.lake")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("source_id")
    b.add_argument("--no-storage-check", action="store_true",
                   help="build even if storage cannot be asked what it holds")  # fmt: skip
    r = sub.add_parser("run")
    r.add_argument("--max-parallel", type=int, default=6)
    r.add_argument("--min-free-gb", type=float, default=5.0)
    r.add_argument("--only", nargs="*")
    pl = sub.add_parser("plan")
    pl.add_argument("source_id")
    pl.add_argument("--set", nargs="*", default=[], help="key=value added to every partition")
    rpl = sub.add_parser("replay", help="re-normalize a built source from its raw responses")
    rpl.add_argument("source_id")
    rp = sub.add_parser("replan", help="split unfinished partitions, keep finished parts")
    rp.add_argument("source_id")
    sub.add_parser("catalog")
    sub.add_parser("status")
    sub.add_parser("hosts", help="unfinished sources grouped by host, as JSON")
    args = ap.parse_args(argv)
    if args.cmd == "build":
        check = not args.no_storage_check
        note = site_lease.busy_note(LAKE, args.source_id)
        still = site_lease.kept_note(LAKE, args.source_id)
        still.unlink(missing_ok=True)

        def load() -> int:
            note.unlink(missing_ok=True)  # not before: a stop while the site is asked for keeps it
            return build_command(args.source_id, check)

        if not site_lease.is_on():
            return load()
        # The site first: what storage holds may have changed until it is ours.
        rc = site_lease.guarded(_store(), args.source_id, load, still)
        if rc == site_lease.BUSY:
            LAKE.mkdir(parents=True, exist_ok=True)
            note.touch()
        return rc
    if args.cmd == "run":
        run_all(args.max_parallel, args.min_free_gb, args.only)
    elif args.cmd == "plan":
        extra = dict(kv.split("=", 1) for kv in args.set)
        print(f"{args.source_id}: {write_plan(args.source_id, extra)} partitions planned")
    elif args.cmd == "replay":
        print(json.dumps(replay(args.source_id), indent=2, sort_keys=True))
    elif args.cmd == "replan":
        kept, pending = replan(args.source_id)
        print(f"{args.source_id}: kept {kept} finished parts, {pending} partitions to go")
    elif args.cmd == "catalog":
        print(build_catalog())
    elif args.cmd == "hosts":
        print(json.dumps(host_groups(), separators=(",", ":")))
    else:
        st = status()
        total = sum(v.get("parcel", 0) for v in st.values())
        print(json.dumps({"sources": st, "total_parcels": total}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
