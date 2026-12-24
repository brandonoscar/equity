"""What a polled feed has already stored, in one small file per fact table.

A polled source (refresh mode `append`) adds a part at every poll, and lake.drop_known drops the
rows an earlier part already holds. Reading every earlier part for that meant downloading all of
them on every refresh (19,273 files, 75 minutes, on 2026-12-17). Instead <source>/_known/ keeps
the only columns drop_known compares (source_id, the domain key, fact_hash, and when that version
was last read, so the newest one of a key is known):

    _known/<table>.parquet   distinct versions of that fact table's rows, over the parts covered
                             (seen: null in files made before 2026-12-23, and for a version its
                             own poll superseded; it then counts as older than any that has one)
    _known/_meta.json        {"parts": {part: digest of its marker}, "columns": {table: [...]},
                              "lost": [parts whose files storage does not hold]}

`pull` downloads these plus any part they do not cover yet; `update` (refresh.finish) adds the
parts built since. The stored parts themselves are never changed. If the columns differ from the
schema's, or a covered part's marker changed (a replay or a renumbered plan), the keys are thrown
away and made again from the parts. _meta.json is stored last (lake_sync.push), so an interrupted
push leaves a part uncovered, which is only read again.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import duckdb

from equity.lake_sync import PULLED, START_FAILED, Store, download_all
from equity.schema.catalog import FACT_TABLES

KNOWN = "_known"
META = "_meta.json"


def key_columns(table: str) -> list[str]:
    return ["source_id", *FACT_TABLES[table].domain_key, "fact_hash"]


def _markers(src: Path) -> dict[str, tuple[str, dict[str, int]]]:
    """{part: (digest of its marker, rows per table)} for every finished part."""
    out = {}
    for m in sorted((src / "_parts").glob("*.json")):
        text = m.read_text()
        out[m.stem] = (hashlib.sha256(text.encode()).hexdigest(), json.loads(text)["counts"])
    return out


def _fact_tables(counts: dict[str, int]) -> list[str]:
    return sorted(t for t, n in counts.items() if n and t in FACT_TABLES)


def _part_of(name: str) -> str:
    """'00012.parquet' and its split chunk '00012_1.parquet' are both part '00012'."""
    return name.split(".")[0].split("_")[0]


def _valid(meta: dict[str, Any], markers: dict[str, tuple[str, dict[str, int]]]) -> bool:
    return all(p in markers and markers[p][0] == d for p, d in meta["parts"].items()) and all(
        t in FACT_TABLES and key_columns(t) == cols for t, cols in meta["columns"].items()
    )


def _load(src: Path) -> dict[str, Any]:
    f = src / KNOWN / META
    if f.exists():
        meta: dict[str, Any] = json.loads(f.read_text())
        return meta
    return {"parts": {}, "columns": {}, "lost": []}


def _local(src: Path, part: str, table: str) -> list[Path]:
    return sorted((src / table).glob(f"{part}.parquet")) + sorted(
        (src / table).glob(f"{part}_*.parquet")
    )


def known_file(src: Path, table: str) -> Path | None:
    f = src / KNOWN / f"{table}.parquet"
    return f if f.exists() else None


def versions(con: duckdb.DuckDBPyConnection, table: str, files: list[Path]) -> str:
    """SQL for every stored version in these files (parts, or a _known file): key_columns and
    `seen`, when the feed last gave it."""
    cols = ", ".join(key_columns(table))
    out = []
    for known in (True, False):
        some = [f for f in files if (f.parent.name == KNOWN) is known]
        if not some:
            continue
        read = (
            f"read_parquet([{', '.join(f"'{f.as_posix()}'" for f in some)}], union_by_name = true)"
        )
        described = con.execute(f"DESCRIBE SELECT * FROM {read}").fetchall()  # noqa: S608
        have = {str(r[0]) for r in described}
        seen = (
            "seen" if "seen" in have
            else "CAST(NULL AS TIMESTAMPTZ)" if known
            else "CASE WHEN superseded_at IS NULL THEN retrieved_at END"
        )  # fmt: skip
        out.append(f"SELECT {cols}, {seen} AS seen FROM {read}")  # noqa: S608
    return " UNION ALL ".join(out)


def pull(store: Store, lake: Path, source_id: str) -> tuple[int, list[str]]:
    """Make everything the source's next poll is compared with local (its state must already
    be: pull-state). Returns (files downloaded, finished parts storage has no files for)."""
    src = lake / source_id
    markers = _markers(src)
    src.mkdir(parents=True, exist_ok=True)
    (src / PULLED).write_text("not a whole build: never mirror\n")
    n = 0
    stored, _ = store.list_dir(f"{source_id}/{KNOWN}/")
    if META in stored:
        shutil.rmtree(src / KNOWN, ignore_errors=True)
        meta = json.loads(store.download(f"{source_id}/{KNOWN}/{META}"))
        if _valid(meta, markers):
            jobs = [(f"{source_id}/{KNOWN}/{t}.parquet", src / KNOWN / f"{t}.parquet")
                    for t in sorted(meta["columns"])]  # fmt: skip
            n += download_all(store, jobs)
            (src / KNOWN / META).write_text(json.dumps(meta, sort_keys=True))
    covered = _load(src)["parts"]
    need = {p: _fact_tables(c) for p, (_, c) in markers.items() if p not in covered}
    lost: set[str] = set()
    jobs = []
    for table in sorted({t for ts in need.values() for t in ts}):
        by_part: dict[str, list[tuple[str, int]]] = {}
        for name, size in store.list_dir(f"{source_id}/{table}/")[0].items():
            if name.endswith(".parquet"):
                by_part.setdefault(_part_of(name), []).append((name, size))
        for part in (p for p, ts in need.items() if table in ts):
            if part not in by_part:
                if not _local(src, part, table):
                    lost.add(part)
                continue
            for name, size in by_part[part]:
                dest = src / table / name
                if not dest.exists() or dest.stat().st_size != size:
                    jobs.append((f"{source_id}/{table}/{name}", dest))
    n += download_all(store, jobs)
    (src / "_offloaded").unlink(missing_ok=True)  # what a poll needs is local now
    if lost:
        (src / KNOWN).mkdir(exist_ok=True)
        meta = _load(src)
        meta["lost"] = sorted({*meta["lost"], *lost})
        (src / KNOWN / META).write_text(json.dumps(meta, sort_keys=True))
    return n, sorted(lost)


def missing(src: Path) -> list[str]:
    """Finished parts a poll cannot be compared with: neither covered by _known, nor local, nor
    recorded as lost from storage."""
    meta = _load(src)
    out = []
    for m in sorted((src / "_parts").glob("*.json")):
        counts = json.loads(m.read_text()).get("counts")
        if m.stem in meta["parts"] or m.stem in meta["lost"]:
            continue
        if counts is None or any(not _local(src, m.stem, t) for t in _fact_tables(counts)):
            out.append(m.stem)
    return out


def update(src: Path) -> int:
    """Add the keys of every finished part not covered yet. Returns parts added."""
    markers = _markers(src)
    meta = _load(src)
    if not _valid(meta, markers):  # replayed or renumbered here: start again from the parts
        shutil.rmtree(src / KNOWN)
        meta = _load(src)
    if gone := missing(src):
        raise RuntimeError(f"{src.name}: parts {gone[:3]} are not local; pull them first")
    new = [p for p in markers if p not in meta["parts"]]
    if not new:
        return 0
    known = src / KNOWN
    known.mkdir(exist_ok=True)
    con = duckdb.connect()
    for table in sorted({t for p in new for t in _fact_tables(markers[p][1])}):
        files = [f for p in new for f in _local(src, p, table)]
        if (old := known_file(src, table)) is not None:
            files.append(old)
        if not files:
            continue  # only lost parts had this table
        cols = key_columns(table)
        tmp = known / f"{table}.parquet.tmp"
        con.execute(
            f"COPY (SELECT {', '.join(cols)}, max(seen) AS seen FROM "  # noqa: S608
            f"({versions(con, table, files)}) GROUP BY ALL ORDER BY ALL) "
            f"TO '{tmp.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)"
        )
        tmp.replace(known / f"{table}.parquet")
        meta["columns"][table] = cols
    con.close()
    meta["parts"].update({p: markers[p][0] for p in new})
    (known / META).write_text(json.dumps(meta, sort_keys=True))
    return len(new)


def pull_polls(
    store: Store, lake: Path, source_ids: list[str], log: Callable[[str], None] = print
) -> list[str]:
    """`pull` for each source. One that fails is logged and left out of the returned ids, so
    it cannot stop the others."""
    ok = []
    total = 0
    for sid in source_ids:
        try:
            n, lost = pull(store, lake, sid)
        except Exception as exc:  # any fault in one feed must not stop the rest
            log(f"::warning::{sid}: pull failed, not polled this run: {exc}")
            if (lake / sid).is_dir():
                (lake / sid / START_FAILED).write_text(f"{exc}\n")
            continue
        total += n
        ok.append(sid)
        if lost:
            log(f"::warning::{sid}: storage has no files for finished parts {lost}")
    log(f"pulled {total} files for {len(ok)} polled sources")
    return ok
