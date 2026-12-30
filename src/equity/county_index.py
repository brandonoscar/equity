"""One county's search index, built from storage in one command, without the 34 GB pull.

    uv run python -m equity.county_index plan "Butler, PA"      # what it would read, and how much
    uv run python -m equity.county_index build "Butler, PA"     # or 42019, or pa.butler
    uv run python -m equity.search --db data/county/pa.butler.duckdb "NAME"

It is the same index as `equity.search_index` builds (same tables, keys, rules and leads), with
only this county's sources: every registered source placed in the county or one of its cities,
and the county's own parts of the statewide sources whose builds are cut by county
(`ny.statewide.parcels`). Other statewide and national sources are left out and listed, as is
every source of the county that storage does not hold: the `county_index` table keeps that list
in the index, and `build` prints it. `--with <source>` adds one whole.

The parts are downloaded a table at a time, REQUESTS at once (the bucket is shared, and answers
429 and 500 to a burst), cut to the columns the index reads and joined into one file per table,
so the disk holds one table's parts at most. A county is 25,000 to 35,000 small files: about
an hour while other sessions use the bucket. A build that was cut off goes
on where it stopped, and a later one reads only the sources that changed. `--max-gb` (2) refuses
a larger download before it starts. No matcher output is loaded: the leads come from the index's
own rules.

A county index is private (it holds names) and is never the shared index: `search_index export`
refuses one.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from equity import search_index
from equity.geo import County, counties
from equity.lake_sync import download_all, part_of
from equity.search_coverage import Registered, _letters, registered
from equity.search_index import (
    LAKE_TABLES,
    NEEDED,
    RULE_TABLES,
    SUPPLEMENT_FILES,
    SUPPLEMENT_SOURCES,
    SUPPLEMENT_WHERE,
    SUPPLEMENTS,
    FileSource,
    RemoteSource,
    _columns,
    _supplement_versions,
    compact,
    connect,
    drop_source,
    index_supplements,
)

PENDING = "_county_pending"
FOLDER = Path("data/county")
WORK = Path("data/work/county_index")
REQUESTS = 8  # requests at once: 64 made the shared bucket fail every session's reads
MAX_GB = 2.0
EARLIER = "an earlier copy: "
SHORT = "its files in storage do not hold what its build counted"
UNREAD = "in storage, but its build is unfinished or could not be read"


class TooLargeError(RuntimeError):
    """The county's files are more than --max-gb."""


def find_county(text: str) -> County:
    """The county named by its FIPS code (42019), its source ids (pa.butler), or "Butler, PA"."""
    t = text.strip()
    if t.isdigit():
        hits = [c for c in counties() if c.fips5 == t]
    else:
        state, name = t.split(".", 1) if "." in t and "," not in t else reversed(
            [x.strip() for x in t.rsplit(",", 1)]) if "," in t else ("", t)  # fmt: skip
        there = [c for c in counties() if c.state == state.upper()]
        hits = [c for c in there if c.name.lower() == name.lower()] or [
            c for c in there if _letters(c.name) == _letters(name)]  # fmt: skip
    if len(hits) != 1:
        raise LookupError(f"{len(hits)} counties match {text!r}: give it as 42019 or 'Butler, PA'")
    return hits[0]


@dataclass
class Piece:
    """What is read of one source: {table: {file name: bytes}}, from all its parts or `parts`."""

    source_id: str
    parts: frozenset[str] | None = None
    files: dict[str, dict[str, int]] = field(default_factory=dict)

    @property
    def size(self) -> int:
        return sum(n for files in self.files.values() for n in files.values())


@dataclass
class Plan:
    county: County
    pieces: list[Piece]
    left_out: dict[str, str]  # source: why it is not in this index

    @property
    def size(self) -> int:
        return sum(p.size for p in self.pieces)


def lake_columns(source_id: str) -> dict[str, set[str]]:
    """{lake table: the columns the index and its supplements read of it} for one source."""
    out = {t: set(NEEDED[t]) for t in LAKE_TABLES}
    for name, (table, cols, _keep) in SUPPLEMENTS.items():
        only = SUPPLEMENT_SOURCES.get(name)
        if only is not None and not only(source_id):
            continue
        where = SUPPLEMENT_WHERE.get(name, ("", ""))[0]
        out.setdefault(table, set()).update({*cols, "superseded_at", where} - {""})
    return out


def county_parts(bundle: dict[str, str], county: County) -> frozenset[str]:
    """The parts of a statewide build whose plan says they are of this county."""
    mine = {county.county_fips, county.fips5}
    out = set()
    for name, text in bundle.items():
        if name.startswith("_parts/"):
            params = json.loads(text or "{}").get("params") or {}
            if str(params.get("county_fips")) in mine:
                out.add(part_of(name.removeprefix("_parts/")))
    return frozenset(out)


def make_plan(source: RemoteSource, county: County, extra: Iterable[str] = (),
              known: dict[str, Registered] | None = None) -> Plan:  # fmt: skip
    """The sources of a county and their files in storage, with sizes. A source that cannot be
    read raises or is named in left_out: it is never quietly missing."""
    known = known if known is not None else registered()
    hidden = search_index.restricted_sources()
    here = {s for s, r in known.items() if r.fips == county.fips5} | set(extra)
    state = {s for s, r in known.items() if r.state == county.state and not r.fips} - here
    found = set(source.sources(sorted(here | state)))
    pieces, left = [], {}
    for sid in sorted(here - found):
        left[sid] = "not in storage" if source.gone(sid) else UNREAD
    for sid in sorted((here | state) & found):
        parts = None if sid in here else county_parts(json.loads(source.bundle(sid)), county)
        if parts is not None and not parts:
            left[sid] = "statewide, not cut by county (add it whole with --with)"
        else:
            pieces.append(Piece(sid, parts))
    for sid in sorted(state - found):
        left[sid] = "statewide, not read"
    left |= {p.source_id: "kept out of searches (restricted)"
             for p in pieces if p.source_id in hidden}  # fmt: skip
    pieces = [p for p in pieces if p.source_id not in hidden]
    jobs = [(p, t) for p in pieces
            for t in sorted(set(lake_columns(p.source_id)) & (source.tables(p.source_id)
                                                              | RULE_TABLES))]  # fmt: skip

    def listed(job: tuple[Piece, str]) -> dict[str, int]:
        piece, table = job
        files, _ = source.store.list_dir(f"{piece.source_id}/{table}/")
        named = set(SUPPLEMENT_FILES.values()) if table == "rule_output" else None
        return {n: size for n, size in files.items() if n.endswith(".parquet")
                and (named is None or n in named)
                and (piece.parts is None or part_of(n) in piece.parts)}  # fmt: skip

    with ThreadPoolExecutor(REQUESTS) as pool:
        for (piece, table), files in zip(jobs, pool.map(listed, jobs), strict=True):
            if files:
                piece.files[table] = files
    return Plan(county, pieces, left)


class Fetched(FileSource):
    """One planned source, downloaded: the local files of its needed columns, under the version
    and the counts storage gives it."""

    def __init__(self, lake: Path, remote: RemoteSource, piece: Piece) -> None:
        super().__init__(lake)
        self.remote, self.piece = remote, piece

    def sources(self, only: Iterable[str] | None = None) -> list[str]:
        return [self.piece.source_id]

    def version(self, source_id: str) -> str:
        whole = self.remote.version(source_id)
        if self.piece.parts is None:
            return whole
        text = whole + ",".join(sorted(self.piece.parts))
        return hashlib.sha256(text.encode()).hexdigest()[:16]

    def tables(self, source_id: str) -> set[str]:
        built = self.remote.tables(source_id)
        # A county's parts may hold no row of a table the state's others do.
        return built if self.piece.parts is None else built & set(self.piece.files)

    def stamp(self, source_id: str, table: str, name: str | None = None) -> str:
        return self.remote.stamp(source_id, table, name)

    def offloaded(self, source_id: str) -> bool:
        return False


def fetch(remote: RemoteSource, source: Fetched, work: Path, requests: int = REQUESTS) -> None:
    """Download a source's files a table at a time and join each table into one file of the
    columns the index reads, in `source.lake`. A county is some 30,000 small files, so a stop
    loses nothing: tables already joined and parts already whole are not downloaded again,
    unless the source changed since."""
    piece = source.piece
    sid = piece.source_id
    columns = lake_columns(sid)
    raw, mark = work / "parts", work / "version"
    # the columns too: what an older version of this code joined may lack one read now
    wants = sorted(f"{table}.{c}" for table in piece.files for c in columns.get(table, ()))
    version = f"{sid} {source.version(sid)} {' '.join(wants)}"
    if not mark.exists() or mark.read_text() != version:
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        mark.write_text(version)
    con = duckdb.connect()
    try:
        for table, files in piece.files.items():
            out = source.lake / sid / table
            if out.exists():
                continue
            here = {n: raw / table / n for n in sorted(files)}
            download_all(remote.store, [(f"{sid}/{table}/{n}", to) for n, to in here.items()
                                        if not to.exists() or to.stat().st_size != files[n]],
                         workers=requests)  # fmt: skip
            joined = work / "joined"
            shutil.rmtree(joined, ignore_errors=True)
            joined.mkdir()
            if table == "rule_output":  # read by file name
                for n, part in here.items():
                    part.replace(joined / n)
            else:
                parts = [str(p) for p in here.values()]
                cols = sorted(columns[table] & _columns(con, parts))
                con.execute(f"COPY (SELECT {', '.join(cols)} FROM "  # noqa: S608
                            "read_parquet(?, union_by_name = true)) "
                            f"TO '{joined / '00000.parquet'}' "
                            "(FORMAT parquet, COMPRESSION zstd)", [parts])  # fmt: skip
            out.parent.mkdir(parents=True, exist_ok=True)
            joined.replace(out)
            shutil.rmtree(raw / table)
    finally:
        con.close()


def _current(con: duckdb.DuckDBPyConnection, source: Fetched) -> bool:
    """Whether the index already holds this source as storage has it now."""
    sid = source.piece.source_id
    version = source.version(sid)
    core = con.execute("SELECT version FROM sources WHERE source_id = ?", [sid]).fetchall()
    extra = con.execute("SELECT version, counts FROM supplement_runs WHERE source_id = ?",
                        [sid]).fetchall()  # fmt: skip
    if core != [(version,)] or [str(r[0]) for r in extra] != [version]:
        return False
    kept = json.loads(extra[0][1]).get("_versions")
    return bool(kept == _supplement_versions(source, sid))


def build(con: duckdb.DuckDBPyConnection, remote: RemoteSource, plan: Plan, work: Path = WORK,
          max_gb: float = MAX_GB, requests: int = REQUESTS,
          log: Callable[[str], None] = print) -> list[str]:  # fmt: skip
    """Build or bring up to date one county's index. Returns the sources read."""
    if (gb := plan.size / 1e9) > max_gb:
        big = sorted(plan.pieces, key=lambda p: -p.size)[:3]
        raise TooLargeError(
            f"{gb:.2f} GB to download, over the {max_gb:g} GB allowed: "
            + ", ".join(f"{p.source_id} {p.size / 1e9:.2f}" for p in big)
        )
    was = {str(r[0]) for r in con.execute("SELECT DISTINCT fips FROM county_index").fetchall()}
    if was - {plan.county.fips5}:
        raise ValueError(f"this file is the index of {', '.join(sorted(was))}")
    left, done = dict(plan.left_out), []
    # Until compact has run, PENDING says so: a build cut off before it still owes it.
    owed = PENDING in search_index._tables(con)
    for piece in plan.pieces:
        sid = piece.source_id
        source = Fetched(work / "lake", remote, piece)
        if _current(con, source):
            continue
        if not piece.files:
            left[sid] = "its build holds no rows the index reads"
            continue
        fetch(remote, source, work, requests)
        con.execute(f"CREATE TABLE IF NOT EXISTS {PENDING} (sources INTEGER)")
        if not search_index.build(con, source, [sid], force=True, log=log):
            left[sid] = SHORT
            continue
        index_supplements(con, source, force=True, log=log)
        done.append(sid)
        note(con, plan, left)
        shutil.rmtree(work, ignore_errors=True)
    gone = {str(r[0]) for r in con.execute("SELECT source_id FROM sources").fetchall()} - {
        p.source_id for p in plan.pieces}  # fmt: skip
    for sid in sorted(s for s in gone if remote.gone(s)):  # an unreadable one keeps its rows
        drop_source(con, sid)
        done.append(sid)
    note(con, plan, left)
    if done or owed:
        compact(con)
    con.execute(f"DROP TABLE IF EXISTS {PENDING}")
    return done


def note(con: duckdb.DuckDBPyConnection, plan: Plan, left: dict[str, str]) -> None:
    """Keep in the index which county it is, what it holds and what it does not, and why."""
    held = {str(r[0]) for r in con.execute("SELECT source_id FROM sources").fetchall()}
    whole = {p.source_id: "whole" if p.parts is None else f"this county's {len(p.parts)} parts"
             for p in plan.pieces}  # fmt: skip
    now = datetime.now(UTC)
    rows = []
    for sid in sorted(held | set(left)):
        why = left.get(sid, "")
        if sid in held:
            why = f"{EARLIER}{why}" if why else whole.get(sid, f"{EARLIER}not asked for now")
        rows.append([plan.county.fips5, sid, sid in held, why, now])
    con.execute("DELETE FROM county_index")
    if rows:
        con.executemany("INSERT INTO county_index VALUES (?, ?, ?, ?, ?)", rows)


def render(plan: Plan) -> str:
    c = plan.county
    lines = [f"{c.name}, {c.state} ({c.fips5}): {len(plan.pieces)} sources, "
             f"{plan.size / 1e9:.2f} GB in "
             f"{sum(len(f) for p in plan.pieces for f in p.files.values()):,} files"]  # fmt: skip
    for p in sorted(plan.pieces, key=lambda p: -p.size):
        part = "" if p.parts is None else f" (this county's {len(p.parts)} parts)"
        lines.append(f"  {p.size / 1e6:8,.1f} MB  {p.source_id}{part}")
    if plan.left_out:
        lines.append("Not in it (a search here cannot tell what these hold):")
        for why in sorted(set(plan.left_out.values())):
            named = [s for s, w in sorted(plan.left_out.items()) if w == why]
            lines.append(f"  {why}: {', '.join(named)}")
    return "\n".join(lines)


def path_of(county: County, folder: Path = FOLDER) -> Path:
    return folder / f"{county.state.lower()}.{_letters(county.name)}.duckdb"


def main(argv: list[str] | None = None, remote: RemoteSource | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.county_index")
    ap.add_argument("cmd", choices=("plan", "build"))
    ap.add_argument("county", help="42019, pa.butler or 'Butler, PA'")
    ap.add_argument("--with", dest="extra", nargs="*", default=[], metavar="SOURCE",
                    help="add these sources whole (a statewide one, a neighbour's)")  # fmt: skip
    ap.add_argument("--max-gb", type=float, default=MAX_GB)
    ap.add_argument("--requests", type=int, default=REQUESTS, help="downloads at once")
    ap.add_argument("--db", type=Path)
    ap.add_argument("--work", type=Path, default=WORK)
    args = ap.parse_args(argv)
    county = find_county(args.county)
    db = args.db or path_of(county)
    source = remote or RemoteSource(search_index._store())
    plan = make_plan(source, county, args.extra)
    print(render(plan))
    if args.cmd == "plan":
        return 0
    if not plan.pieces:
        print("nothing to build")
        return 1
    con = connect(db)
    done = build(con, source, plan, args.work, args.max_gb, args.requests)
    missed = con.execute("SELECT source, note FROM county_index WHERE source = ANY(?) "
                         "AND (NOT held OR starts_with(note, ?)) ORDER BY 1",
                         [[p.source_id for p in plan.pieces], EARLIER]).fetchall()  # fmt: skip
    print(f"{len(done)} sources read into {db}")
    for sid, why in missed:
        print(f"MISSING {sid}: {why}")
    print(f'search it: uv run python -m equity.search --db {db} "NAME"')
    return 1 if missed else 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
