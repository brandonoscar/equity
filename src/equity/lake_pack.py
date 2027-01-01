"""Pack a downloaded table's thousands of small Parquet files into a few, before a match run.

A court index stores one small file a day for each table: Ohio's match reads 308,238 files,
Pennsylvania's 219,335. The matcher reads each table several times and each read opens every file
again, until the run is out of memory (Ohio and Pennsylvania at 13 GB, 2026-12-31). The same rows
in one file per BATCH finished.

    python -m equity.lake_pack --lake data/lake SOURCE ...

Only folders that lake_sync pull-parts downloaded are packed, and only here: storage is not
touched, and lake_sync push leaves a packed source out. `_packed.json` in the source's folder
keeps the names and sizes of the files packed, so pull-parts does not download them again for the
next run. A table is left as it is unless it has MIN_FILES small files.

A pack stopped half way loses no row silently: the packs are written beside the table and checked
against the row count of the files they replace; the files are deleted only then, and the packs
moved in last. `unpacked` finds a table left between those two and has it downloaded again.
"""

from __future__ import annotations

import argparse
import json
import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import duckdb

PACKED = "_packed.json"
WORK = "_packing"  # packs not yet moved in; the matcher reads only the table folders
MIN_FILES = 100
SMALL_BYTES = 1_000_000  # the mean file; bigger ones are read well as they are
BATCH = 1_000  # files open at once, and in one pack
MEMORY = "4GB"


def _q(path: Path) -> str:
    return "'" + path.as_posix().replace("'", "''") + "'"


def _rows(con: duckdb.DuckDBPyConnection, files: str) -> int:
    row = con.execute(f"SELECT count(*) FROM read_parquet({files})").fetchone()  # noqa: S608
    return int(row[0]) if row else 0


def _record(src: Path) -> dict[str, Any]:
    path = src / PACKED
    return dict(json.loads(path.read_text())) if path.exists() else {}


def _save(src: Path, record: dict[str, Any]) -> None:
    path = src / PACKED
    if not record:
        path.unlink(missing_ok=True)
        return
    tmp = src / (PACKED + ".tmp")
    tmp.write_text(json.dumps(record, sort_keys=True))
    tmp.replace(path)


def unpacked(src: Path, table: str, stored: dict[str, int]) -> dict[str, int]:
    """The files of `stored` ({name: size}) that this folder's packs do not hold. When a packed
    file is stored with another size now, or a pack is gone, the packs are dropped and every file
    is returned: the table is downloaded again, never read twice or short."""
    record = _record(src)
    if table not in record:
        return stored
    parts, packs = record[table]["parts"], record[table]["packs"]
    whole = all((src / table / p).exists() for p in packs)
    if whole and all(stored.get(name, size) == size for name, size in parts.items()):
        return {n: size for n, size in stored.items() if n not in parts}
    for p in packs:
        (src / table / p).unlink(missing_ok=True)
    del record[table]
    _save(src, record)
    return stored


def pack_table(src: Path, table: str) -> int:
    """Pack one table's small files. Returns how many files it replaced."""
    folder = src / table
    record = _record(src)
    before = record.get(table, {"parts": {}, "packs": []})
    files = sorted(p for p in folder.glob("*.parquet") if p.name not in before["packs"])
    sizes = {p.name: p.stat().st_size for p in files}
    if len(files) < MIN_FILES or sum(sizes.values()) > SMALL_BYTES * len(files):
        return 0
    work = src / WORK / table
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    names: list[str] = []
    con = duckdb.connect()
    try:
        con.execute(f"SET memory_limit = '{MEMORY}'")
        for i in range(0, len(files), BATCH):
            batch = "[" + ", ".join(_q(p) for p in files[i : i + BATCH]) + "]"
            name = f"pack-{len(before['packs']) + len(names):05d}.parquet"
            con.execute(
                f"COPY (SELECT * FROM read_parquet({batch}, union_by_name = true))"  # noqa: S608
                f" TO {_q(work / name)} (FORMAT PARQUET, COMPRESSION ZSTD)"
            )
            was, now = _rows(con, batch), _rows(con, _q(work / name))
            if was != now:
                raise RuntimeError(f"{src.name}/{table}: {was:,} rows packed as {now:,}")
            names.append(name)
    finally:
        con.close()
    record[table] = {"parts": before["parts"] | sizes, "packs": [*before["packs"], *names]}
    _save(src, record)
    for p in files:
        p.unlink()
    for name in names:
        (work / name).replace(folder / name)
    return len(files)


def pack(lake: Path, sources: Sequence[str]) -> int:
    """Pack the downloaded sources' tables. Returns how many files were replaced."""
    from equity.lake_sync import PULLED

    n = 0
    for source in sources:
        src = lake / source
        if not (src / PULLED).exists():  # built here: its files must stay what storage holds
            continue
        for folder in sorted(p for p in src.iterdir() if p.is_dir() and p.name[0] != "_"):
            n += pack_table(src, folder.name)
        shutil.rmtree(src / WORK, ignore_errors=True)
    return n


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.lake_pack")
    ap.add_argument("--lake", type=Path, default=Path("data/lake"))
    ap.add_argument("sources", nargs="+")
    args = ap.parse_args(argv)
    print(f"packed {pack(args.lake, args.sources):,} small files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
