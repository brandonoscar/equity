"""One county's search index, built from storage in one command, without the 34 GB pull.

    uv run python -m equity.county_index plan "Butler, PA"      # what it would read, and how much
    uv run python -m equity.county_index build "Butler, PA"     # or 42019, or pa.butler
    uv run python -m equity.search --db data/county/pa.butler.duckdb "NAME"

It is the same index as `equity.search_index` builds (same tables, keys, rules and leads), with
only this county's sources: every registered source placed in the county or one of its cities,
and the county's own parts of the statewide sources whose builds are cut by county
(`ny.statewide.parcels`). Other statewide and national sources are left out and listed, as is
every source of the county that storage does not hold: the `county_index` table keeps that list
in the index, and `build` prints it. `--with <source>` adds one whole. A source storage holds
less of than its build counted, or whose county parts hold another county's parcels, is noted as
NOT WHOLE. The command ends with 1 when a source it should hold is missing or not whole.

The parts are downloaded a table at a time, REQUESTS at once (the bucket is shared, and answers
429 and 500 to a burst), cut to the columns the index reads and joined into one file per table,
so the disk holds one table's parts at most. A county is 25,000 to 35,000 small files: 10 to 60
minutes, by how busy the bucket is. A build that was cut off goes on where it stopped, and a
later one reads only the sources that changed. `--max-gb` (2) refuses a larger download before it
starts. No matcher output is loaded: the leads come from the index's
own rules.

A county index is private (it holds names) and is never the shared index: `search_index export`
refuses one.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import unicodedata
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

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
ABSENT = "not in storage"
EMPTY = "its build holds no rows the index reads"
UNCUT = "statewide, with no parts marked as this county's (add it whole with --with)"
NATIONAL = "national (add it whole with --with)"
WAITING = "not read yet: the build was cut off"
PARTLY = "NOT WHOLE: "
NAMED = 12  # sources a plan names of one kind before it only counts them


class ChangedError(RuntimeError):
    """A source was written again between the plan and the download."""


class TooLargeError(RuntimeError):
    """The county's files are more than --max-gb."""


def _plain(name: str) -> str:
    """A county's name for comparing: "Doña Ana County" and "Dona Ana" are donaana, and "James
    City County" is jamescity."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower().strip()
    text = re.sub(r" (county|parish|city and borough|borough|census area|municipality)$", "", text)
    return re.sub(r"[^a-z]", "", re.sub(r"^saint ", "st ", text))


def find_county(text: str) -> County:
    """The county named by its FIPS code (42019), its source ids (pa.butler), or "Butler, PA"."""
    t = text.strip()
    if t.isdigit():
        hits = [c for c in counties() if c.fips5 == t]
    else:
        state, name = t.split(".", 1) if "." in t and "," not in t else reversed(
            [x.strip() for x in t.rsplit(",", 1)]) if "," in t else ("", t)  # fmt: skip
        there = [c for c in counties() if c.state == state.upper()]
        by_letters = {c.fips5 for c in there if _letters(c.name) == _letters(name)}
        plain = {c.fips5 for c in there if _plain(c.name) == _plain(name)}
        exact = {c.fips5 for c in there if c.name.lower() == name.lower()}
        # "Charles City, VA" is Charles City County; "Baltimore, MD" may be the county or the city
        both = plain | by_letters if not name.lower().endswith(" city") else plain
        hits = [c for c in there if c.fips5 in (exact or both or by_letters)]
    if len(hits) != 1:
        raise LookupError(f"{len(hits)} counties match {text!r}: give it as 42019 or 'Butler, PA'")
    return hits[0]


@dataclass
class Piece:
    """What is read of one source: {table: {file name: bytes}}, from all its parts or `parts`."""

    source_id: str
    parts: frozenset[str] | None = None
    files: dict[str, dict[str, int]] = field(default_factory=dict)
    short: list[str] = field(default_factory=list)  # what of it is known not to be read

    @property
    def size(self) -> int:
        return sum(n for files in self.files.values() for n in files.values())


@dataclass
class Plan:
    county: County
    pieces: list[Piece]
    left_out: dict[str, str]  # source: why it is not in this index
    asked: frozenset[str] = frozenset()  # sources named with --with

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


def _markers(bundle: dict[str, str]) -> dict[str, dict[str, Any]]:
    """{part: what its build noted of it} of one source's state bundle."""
    return {part_of(name.removeprefix("_parts/")): dict(json.loads(text or "{}"))
            for name, text in bundle.items() if name.startswith("_parts/")}  # fmt: skip


def county_parts(bundle: dict[str, str], county: County) -> frozenset[str]:
    """The parts of a statewide build whose plan says they are of this county."""
    return frozenset(part for part, m in _markers(bundle).items()
                     if (code := str((m.get("params") or {}).get("county_fips") or ""))
                     and code.zfill(3) in (county.county_fips, county.fips5))  # fmt: skip


def _shortfalls(piece: Piece, bundle: dict[str, str], tables: set[str],
                listed: dict[str, dict[str, int]]) -> list[str]:  # fmt: skip
    """What of a source its build counted and storage lists no file for, table by table, and what
    a statewide source holds that its plan ties to no county. `listed`: every file of each table
    read, whatever its part."""
    markers = _markers(bundle)
    out = []
    for table in sorted(tables):
        files = {part_of(n) for n in listed.get(table, {})}
        want = {part for part, m in markers.items() if (m.get("counts") or {}).get(table)
                and (piece.parts is None or part in piece.parts)}  # fmt: skip
        if lost := want - files:
            out.append(f"storage lacks {len(lost)} of the {len(want)} files of {table}")
        elif piece.parts is None and not files:
            out.append(f"storage lacks every file of {table}")
    if piece.parts is not None:
        loose = {part_of(n) for t in tables for n in listed.get(t, {})} - set(markers)
        uncut = {p for p, m in markers.items() if not (m.get("params") or {}).get("county_fips")}
        if loose:
            out.append(f"{len(loose)} parts of the state are in no plan and are not read")
        if uncut:
            out.append(f"{len(uncut)} parts of the state are not cut by county and are not read")
        if any(listed.get(t) for t in RULE_TABLES):
            out.append("its rule results are the whole state's and are not read")
    return out


def make_plan(source: RemoteSource, county: County, extra: Iterable[str] = (),
              known: dict[str, Registered] | None = None) -> Plan:  # fmt: skip
    """The sources of a county and their files in storage, with sizes. A source that cannot be
    read raises or is named in left_out: it is never quietly missing."""
    known = known if known is not None else registered()
    hidden, asked = search_index.restricted_sources(), frozenset(extra)
    here = {s for s, r in known.items() if r.fips == county.fips5} | asked
    state = {s for s, r in known.items() if r.state == county.state and not r.fips} - here
    found = set(source.sources(sorted(here | state)))
    left = {s: NATIONAL for s, r in known.items() if r.state == "US" and s not in here}
    pieces = []
    for sid in sorted((here | state) - found):
        left[sid] = ABSENT if source.gone(sid) else UNREAD
    for sid in sorted((here | state) & found):
        parts = None if sid in here else county_parts(json.loads(source.bundle(sid)), county)
        if parts is not None and not parts:
            left[sid] = UNCUT
        else:
            pieces.append(Piece(sid, parts))
    left |= {p.source_id: "kept out of searches (restricted)"
             for p in pieces if p.source_id in hidden}  # fmt: skip
    pieces = [p for p in pieces if p.source_id not in hidden]
    jobs = [(p, t) for p in pieces
            for t in sorted(set(lake_columns(p.source_id)) & (source.tables(p.source_id)
                                                              | RULE_TABLES))]  # fmt: skip

    def listing(job: tuple[Piece, str]) -> dict[str, int]:
        piece, table = job
        files, _ = source.store.list_dir(f"{piece.source_id}/{table}/")
        named = set(SUPPLEMENT_FILES.values()) if table == "rule_output" else None
        return {n: size for n, size in files.items() if n.endswith(".parquet")
                and (named is None or n in named)}  # fmt: skip

    listed: dict[str, dict[str, dict[str, int]]] = {p.source_id: {} for p in pieces}
    with ThreadPoolExecutor(REQUESTS) as pool:
        for (piece, table), files in zip(jobs, pool.map(listing, jobs), strict=True):
            listed[piece.source_id][table] = files
            mine = {n: size for n, size in files.items()
                    if piece.parts is None or part_of(n) in piece.parts}  # fmt: skip
            if mine:
                piece.files[table] = mine
    for piece in pieces:
        reads = set(lake_columns(piece.source_id)) & source.tables(piece.source_id)
        piece.short = _shortfalls(piece, json.loads(source.bundle(piece.source_id)), reads,
                                  listed[piece.source_id])  # fmt: skip
    return Plan(county, pieces, left, asked)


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
        built, have = self.remote.tables(source_id), set(self.piece.files)
        # A county's parts may hold no row of a table the state's others do. A core table with no
        # file refuses the source (require_files); a supplement's is noted (Piece.short).
        return built & (have | set(LAKE_TABLES) if self.piece.parts is None else have)

    def stamp(self, source_id: str, table: str, name: str | None = None) -> str:
        """RemoteSource.stamp, of the files as they were listed and read, not as they are now."""
        h = hashlib.sha256()
        for n, size in sorted(self.piece.files.get(table, {}).items()):
            if name is None or n == name:
                h.update(f"{n}:{size};".encode())
        return h.hexdigest()[:12]

    def offloaded(self, source_id: str) -> bool:
        return False


def fetch(remote: RemoteSource, source: Fetched, work: Path, requests: int = REQUESTS) -> None:
    """Download a source's files a table at a time and join each table into one file of the
    columns the index reads, in `source.lake`. A county is some 30,000 small files, so a stop
    loses nothing: tables already joined and parts already whole are not downloaded again,
    unless the source, one of its files or the columns wanted changed since."""
    piece = source.piece
    sid = piece.source_id
    columns = lake_columns(sid)
    raw, mark = work / "parts", work / "version"
    wants = {table: [sorted(columns.get(table, ())), sorted(files.items())]
             for table, files in piece.files.items()}  # fmt: skip
    digest = hashlib.sha256(json.dumps(wants, sort_keys=True).encode()).hexdigest()
    version = f"{sid} {source.version(sid)} {digest}"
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
            if moved := [n for n, to in here.items() if to.stat().st_size != files[n]]:
                raise ChangedError(f"{sid}/{table}/{moved[0]} changed while it was read: run again")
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


def _county_of_rows(source: Fetched, county: County) -> list[str]:
    """What is wrong with the parcels a statewide source's county parts hold: another county's,
    or fewer than its plan counted. A build's part numbers may not be its files' (parcels of AR,
    MN, MA and NY were stored by several builds)."""
    sid, parts = source.piece.source_id, source.piece.parts
    files = source.files(sid, "parcel") if parts is not None else []
    if not files or parts is None:
        return []
    with duckdb.connect() as con:
        row = con.execute("SELECT count(*), count(*) FILTER (starts_with(parcel_uid, ?)) "
                          "FROM read_parquet(?)", [county.fips5, files]).fetchone()  # fmt: skip
    total, mine = row if row else (0, 0)
    markers = _markers(json.loads(source.remote.bundle(sid)))
    counted = sum(int((markers[p].get("counts") or {}).get("parcel") or 0) for p in parts)
    out = []
    if total > mine:
        out.append(f"{total - mine:,} of the {total:,} parcels in its parts are another county's")
    if mine < counted:
        out.append(f"it holds {mine:,} of the {counted:,} parcels its plan counted here")
    return out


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
    """Build or bring up to date one county's index. Returns the sources read or dropped."""
    fips, tables = plan.county.fips5, search_index._tables(con)
    was = {str(r[0]) for r in con.execute("SELECT DISTINCT fips FROM county_index").fetchall()}
    if was - {fips}:
        raise ValueError(f"this file is the index of {', '.join(sorted(was))}")
    if not was and con.execute("SELECT 1 FROM sources LIMIT 1").fetchone():
        raise ValueError("this file is not a county's index: name another with --db")
    work = work / fips  # two counties may be built at once
    fetched = {p.source_id: Fetched(work / "lake", remote, p) for p in plan.pieces}
    todo = [p for p in plan.pieces if not _current(con, fetched[p.source_id])]
    if (gb := sum(p.size for p in todo) / 1e9) > max_gb:
        big = sorted(todo, key=lambda p: -p.size)[:3]
        raise TooLargeError(
            f"{gb:.2f} GB to download, over the {max_gb:g} GB allowed: "
            + ", ".join(f"{p.source_id} {p.size / 1e9:.2f}" for p in big)
        )
    left, done = dict(plan.left_out), []
    short = _noted_short(con) | {p.source_id: p.short for p in todo}
    waiting = {p.source_id for p in todo}
    # Until compact has run, PENDING says so: a build cut off before it still owes it. The note
    # comes before the first row, so the file is never taken for the shared index.
    owed = PENDING in tables

    def noted() -> None:
        note(con, plan, left | dict.fromkeys(waiting, WAITING), short)

    def owe() -> None:
        con.execute(f"CREATE TABLE IF NOT EXISTS {PENDING} (sources INTEGER)")

    noted()
    for piece in todo:
        sid = piece.source_id
        source = fetched[sid]
        waiting.discard(sid)
        if not piece.files and not source.tables(sid) & set(lake_columns(sid)):
            left[sid] = EMPTY
            owe()
            if any(drop_source(con, sid).values()):
                done.append(sid)
            continue
        if source.tables(sid) & set(LAKE_TABLES) - set(piece.files):  # nothing to download for
            left[sid] = SHORT
            continue
        fetch(remote, source, work, requests)
        owe()
        if not search_index.build(con, source, [sid], force=True, log=log):
            left[sid] = SHORT
            continue
        index_supplements(con, source, force=True, log=log)
        short[sid] = [*piece.short, *_county_of_rows(source, plan.county)]
        done.append(sid)
        noted()
        shutil.rmtree(work, ignore_errors=True)
    held = {str(r[0]) for r in con.execute("SELECT source_id FROM sources").fetchall()}
    for sid in sorted(held - {p.source_id for p in plan.pieces}):
        if remote.gone(sid):  # an unreadable one keeps its rows
            owe()
            drop_source(con, sid)
            done.append(sid)
    noted()
    if done or owed:
        compact(con)
    con.execute(f"DROP TABLE IF EXISTS {PENDING}")
    return done


def _noted_short(con: duckdb.DuckDBPyConnection) -> dict[str, list[str]]:
    """What an earlier build noted of the sources it did not find whole."""
    return {str(s): str(n).removeprefix(PARTLY).split("; ") for s, n in con.execute(
        "SELECT source, note FROM county_index WHERE held AND starts_with(note, ?)",
        [PARTLY]).fetchall()}  # fmt: skip


def note(con: duckdb.DuckDBPyConnection, plan: Plan, left: dict[str, str],
         short: dict[str, list[str]]) -> None:  # fmt: skip
    """Keep in the index which county it is, what it holds and what it does not, and why."""
    held = {str(r[0]) for r in con.execute("SELECT source_id FROM sources").fetchall()}
    whole = {p.source_id: "whole" if p.parts is None else f"this county's {len(p.parts)} parts"
             for p in plan.pieces}  # fmt: skip
    now = datetime.now(UTC)
    rows = []
    for sid in sorted(held | set(left) | {p.source_id for p in plan.pieces}):
        why = left.get(sid, "")
        if sid in held:
            why = (f"{EARLIER}{why}" if why else PARTLY + "; ".join(short[sid]) if short.get(sid)
                   else whole.get(sid, f"{EARLIER}not asked for now"))  # fmt: skip
        rows.append([plan.county.fips5, sid, sid in held, why, now])
    con.execute("BEGIN TRANSACTION")
    con.execute("DELETE FROM county_index")
    if rows:
        con.executemany("INSERT INTO county_index VALUES (?, ?, ?, ?, ?)", rows)
    con.execute("COMMIT")


def missed(con: duckdb.DuckDBPyConnection, plan: Plan) -> list[tuple[str, str]]:
    """The sources this index should hold and does not, or not whole, or not as they are now."""
    mine = sorted({p.source_id for p in plan.pieces} | plan.asked)
    return [(str(s), str(n)) for s, n in con.execute("""
        SELECT source, note FROM county_index
        WHERE CASE WHEN held THEN starts_with(note, ?) OR starts_with(note, ?)
              ELSE note = ? OR (source = ANY(?) AND note <> ?) END
        ORDER BY 1""", [EARLIER, PARTLY, UNREAD, mine, EMPTY]).fetchall()]  # fmt: skip


def render(plan: Plan) -> str:
    c = plan.county
    lines = [f"{c.name}, {c.state} ({c.fips5}): {len(plan.pieces)} sources, "
             f"{plan.size / 1e9:.2f} GB in "
             f"{sum(len(f) for p in plan.pieces for f in p.files.values()):,} files"]  # fmt: skip
    for p in sorted(plan.pieces, key=lambda p: -p.size):
        part = "" if p.parts is None else f" (this county's {len(p.parts)} parts)"
        lines.append(f"  {p.size / 1e6:8,.1f} MB  {p.source_id}{part}")
        lines += [f"               {PARTLY}{x}" for x in p.short]
    if plan.left_out:
        lines.append("Not in it (a search here cannot tell what these hold):")
        for why in sorted(set(plan.left_out.values())):
            named = [s for s, w in sorted(plan.left_out.items()) if w == why]
            more = f" and {len(named) - NAMED} more" if len(named) > NAMED else ""
            lines.append(f"  {why}: {', '.join(named[:NAMED])}{more}")
    return "\n".join(lines)


def path_of(county: County, folder: Path = FOLDER) -> Path:
    """data/county/pa.butler.duckdb; with the code too where two share a name (md.baltimore)."""
    name = _letters(county.name)
    twins = [c for c in counties() if c.state == county.state and _letters(c.name) == name]
    code = f".{county.fips5}" if len(twins) > 1 else ""
    return folder / f"{county.state.lower()}.{name}{code}.duckdb"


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
    lacking = missed(con, plan)
    print(f"{len(done)} sources read into {db}")
    for sid, why in lacking:
        print(f"MISSING {sid}: {why}")
    print(f'search it: uv run python -m equity.search --db {db} "NAME"')
    return 1 if lacking else 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
