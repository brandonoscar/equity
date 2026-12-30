"""Read chosen days of a stored source again, compare them with what is stored, and (only when
told to) replace exactly those days.

    uv run python -m equity.quality.repair_days read    fl.osceola.recorder_index
    uv run python -m equity.quality.repair_days report  fl.osceola.recorder_index
    uv run python -m equity.quality.repair_days replace fl.osceola.recorder_index --yes
    uv run python -m equity.quality.repair_days undo    fl.osceola.recorder_index <stamp> --yes

``read`` takes the days from docs/repair_days.csv (``--days`` names others), finds the stored part
of each, downloads those parts, asks the site for the day again with today's adapter and writes the
answer under data/repair/<source>/. Storage is only read. Stopped, it goes on where it was.

``report`` says, for each day, how many rows of each table are stored and how many were read now.
A day is *ready* when nothing it holds would be lost: every stored record is in the new reading,
with every name, creditor, link and amount it had and, unless it was OTHER, its document type. If
the site's count was still not read whole, the day must also have more records than before and
every other stored row; its warning stays with it. The other days stay as they are, with the
reason.

``replace`` works on the ready days alone, and only on a source that has finished loading. It
refuses a day whose stored files changed since ``read``; copies the old files to
derived/repair_backup/<source>/<stamp>/, checks the copies and then lists them in _manifest.json;
stores the new files; and last names the new row counts in the source's state. It deletes nothing:
a table the day no longer has gets a file with no rows. ``undo`` puts the saved files back, once it
has seen that all of them are there and that the days were not stored again since.

Nothing here prints a name or an address, so an error from elsewhere is named by its kind only. What
it said is kept in data/repair/<source>/failed/.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import uuid
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb

from equity.adapters.base import Adapter
from equity.config import CONFIG_DIR
from equity.lake_sync import (
    BUNDLE,
    COUNTS,
    DEFAULT_URL,
    STOPPED,
    Guard,
    LockedError,
    Store,
    _drop_lost_lock,
    download_all,
    part_of,
)
from equity.paused import SourcePaused, refuse_paused
from equity.privacy import scrub
from equity.quality.completeness import SHORT_CODES, UNSURE_CODES
from equity.schema.catalog import FACT_TABLES

ROOT = CONFIG_DIR.parent
DAYS = ROOT / "docs" / "repair_days.csv"
STAGE = ROOT / "data" / "repair"
BACKUP = "derived/repair_backup"
# Issues that say a day is still not whole, or that nobody can tell.
SHORT = frozenset(SHORT_CODES) | frozenset(UNSURE_CODES)
MANIFEST = "_manifest.json"  # of a backup, written last: its files, and those stored over them
# Tables of records, and of the links between them: losing one of their keys stops a day. The keys
# of the others (roles, parties) follow the adapter's and the config's wording, which may have
# changed since: they are counted and shown, and what they say is compared below.
RECORDS = ("instrument", "instrument_year", "judgment", "judgment_event", "judgment_lien_filing",
           "court_case", "bankruptcy", "forced_sale", "surplus_claim", "instrument_ref",
           "instrument_parcel", "instrument_fact")  # fmt: skip
# Where a record names somebody: (table, the record, the party).
NAMES = (
    ("instrument_party", "instrument_uid", "party_id"),
    ("instrument_year_party", "instrument_uid", "party_id"),
    ("case_party", "case_uid", "party_id"),
    ("judgment_obligor", "judgment_uid", "party_id"),
    ("claim_holder", "claim_uid", "holder_party_id"),
    ("claim_holder", "claim_uid", "attorney_party_id"),
    ("forced_sale", "sale_uid", "foreclosing_party_id"),
    ("forced_sale", "sale_uid", "buyer_party_id"),
    ("surplus_claim", "sale_uid", "claimant_party_id"),
)
MAX_FAILURES = 3  # in a row: the site is down or has changed, and is left alone


class RepairError(RuntimeError):
    """The repair stops; what is stored is as it was, or as the message says."""


@dataclass
class Day:
    """One part read again. `before` and `after`: rows per table."""

    part: str
    day: str
    before: dict[str, int] = field(default_factory=dict)
    after: dict[str, int] = field(default_factory=dict)
    lost: dict[str, int] = field(default_factory=dict)  # stored records the new reading lacks
    changed: dict[str, int] = field(default_factory=dict)  # same, of the other tables
    short: list[str] = field(default_factory=list)  # the site's count was not read whole
    tags: dict[str, list[Any]] = field(default_factory=dict)  # stored file: [size, md5]

    @property
    def ready(self) -> bool:
        return not self.lost and (not self.short or (self.gained > 0 and not self.changed))

    @property
    def gained(self) -> int:
        """Records (instruments or judgments, whichever the source has) read and not stored."""
        kinds = [t for t in ("instrument", "judgment") if t in self.before or t in self.after]
        return sum(self.after.get(t, 0) - self.before.get(t, 0) for t in kinds)


def wanted_days(source_id: str, path: Path = DAYS) -> list[str]:
    with path.open(encoding="utf-8", newline="") as fh:
        return sorted({r["day"] for r in csv.DictReader(fh) if r["source_id"] == source_id})


def _state(store: Store, source_id: str) -> dict[str, str]:
    state: dict[str, str] = json.loads(store.download(f"{source_id}/{BUNDLE}"))
    return state


def parts_of(
    state: Mapping[str, str], days: Iterable[str]
) -> dict[str, tuple[str, dict[str, str]]]:
    """{part: (day, params)} of the finished parts these days are in. A month's or a year's part
    is named by its first day. A day with no finished part stops the repair: it was never read."""
    found: dict[str, tuple[str, dict[str, str]]] = {}
    starts: dict[str, list[tuple[str, dict[str, str]]]] = {}
    for name, text in state.items():
        if name.startswith("_parts/"):
            params = json.loads(text).get("params") or {}
            first = params.get("day") or params.get("from") or params.get("month")
            if first:
                whole = f"{first}-01" if len(str(first)) == 7 else str(first)[:10]
                starts.setdefault(whole, []).append((Path(name).stem, params))
    missing = []
    for day in days:
        if day not in starts:
            missing.append(day)
        for part, params in starts.get(day, []):
            found[part] = (day, params)
    if missing:
        raise RepairError(f"no finished part for {len(missing)} days, the first {missing[0]}")
    return dict(sorted(found.items()))


def stored_files(
    store: Store, source_id: str, parts: Iterable[str]
) -> dict[str, dict[str, list[Any]]]:
    """{part: {"<table>/<file>": [size, md5]}} of the stored Parquet files of these parts."""
    out: dict[str, dict[str, list[Any]]] = {p: {} for p in parts}
    for table in sorted(store.list_files(f"{source_id}/")[1]):
        if table.startswith("_"):
            continue
        for name, (size, tag) in store.list_files(f"{source_id}/{table}/")[0].items():
            part = part_of(name)
            if part in out and name.endswith(".parquet"):
                out[part][f"{table}/{name}"] = [size, tag]
    return out


def _files(folder: Path, table: str, part: str) -> list[Path]:
    d = folder / table
    return sorted(d.glob(f"{part}.parquet")) + sorted(d.glob(f"{part}_*.parquet"))


def _tables(folder: Path) -> list[str]:
    return sorted(d.name for d in folder.iterdir() if d.is_dir() and not d.name.startswith("_"))


def compare(old: Path, new: Path, part: str, day: str, tags: dict[str, list[Any]]) -> Day:
    """What one part held and what it holds now, by row counts, by keys and by what the records
    say. Files that cannot be compared (a column one of them lacks) leave the day as it is."""
    out = Day(part, day, tags=tags)
    con = duckdb.connect()
    try:
        for table in sorted({*_tables(old), *_tables(new)}):
            sides = {}
            for side, folder, counts in (("o", old, out.before), ("n", new, out.after)):
                if files := [f.as_posix() for f in _files(folder, table, part)]:
                    sides[side] = f"read_parquet({files!r}, union_by_name=true)"
                    row = con.execute(f"SELECT count(*) FROM {sides[side]}").fetchone()  # noqa: S608
                    counts[table] = int(row[0]) if row else 0
            spec = FACT_TABLES.get(table)
            if spec is None or table == "data_issue" or "o" not in sides:
                continue
            if "n" not in sides:
                lost = out.before[table]
            else:
                same = " AND ".join(f"o.{c} IS NOT DISTINCT FROM n.{c}" for c in spec.domain_key)
                keys = ", ".join(spec.domain_key)
                row = con.execute(
                    f"SELECT count(*) FROM (SELECT DISTINCT {keys} FROM {sides['o']}) o "  # noqa: S608
                    f"WHERE NOT EXISTS (SELECT 1 FROM {sides['n']} n WHERE {same})"
                ).fetchone()
                lost = int(row[0]) if row else 0
            if lost:
                (out.lost if table in RECORDS else out.changed)[table] = lost
            for column, n in _lost_amounts(
                con, sides["o"], sides.get("n"), spec.domain_key
            ).items():
                out.lost[f"{table} {column}"] = n
        out.lost.update(_lost_from_records(con, old, new, part))
        if files := [f.as_posix() for f in _files(new, "data_issue", part)]:
            codes = con.execute(
                "SELECT DISTINCT issue_code FROM read_parquet(?)", [files]).fetchall()  # fmt: skip
            out.short = sorted(str(c) for (c,) in codes if c in SHORT)
    except duckdb.Error:
        out.lost["tables that cannot be compared"] = 1
    finally:
        con.close()
    return out


def _lost_amounts(
    con: duckdb.DuckDBPyConnection, old: str, new: str | None, key: Iterable[str]
) -> dict[str, int]:
    """{column: how many rows had an amount there and have none now}."""
    out: dict[str, int] = {}
    same = " AND ".join(f"o.{c} IS NOT DISTINCT FROM n.{c}" for c in key)

    def columns(table: str) -> dict[str, str]:
        rows = con.execute(f"DESCRIBE SELECT * FROM {table}").fetchall()  # noqa: S608
        return {str(r[0]): str(r[1]) for r in rows}

    now = columns(new) if new else {}
    for column in [c for c, kind in columns(old).items() if kind.startswith("DECIMAL")]:
        kept = f"AND NOT EXISTS (SELECT 1 FROM {new} n WHERE {same} AND n.{column} IS NOT NULL)"  # noqa: S608
        row = con.execute(
            f"SELECT count(*) FROM {old} o WHERE o.{column} IS NOT NULL "  # noqa: S608
            + (kept if column in now else "")
        ).fetchone()
        if row and row[0]:
            out[column] = int(row[0])
    return out


def _public(name: str) -> str:
    """The name as it is stored today, without a private number that an older load let through."""
    row = scrub({"party": [{"raw_name": name}]})["party"][0]
    return str(row["raw_name"])


def _lost_from_records(
    con: duckdb.DuckDBPyConnection, old: Path, new: Path, part: str
) -> dict[str, int]:
    """Names and document types that records read both times had and no longer have. A record is
    not lost when it comes back as another title of the same paper, but what it said may be: a
    substitution of trustee that is also a reconveyance, shown as a substitution alone, has lost
    the release and the borrower."""

    def rows(folder: Path, table: str) -> str | None:
        files = [f.as_posix() for f in _files(folder, table, part)]
        return f"read_parquet({files!r}, union_by_name=true)" if files else None

    out: dict[str, int] = {}

    def named(folder: Path, table: str, uid: str, who: str) -> dict[tuple[str, str], int]:
        """{(record, name): in how many roles}: one name can be on both sides of a deed."""
        links, party = rows(folder, table), rows(folder, "party")
        if not links or not party:
            return {}
        columns = {c[0] for c in con.execute(f"DESCRIBE SELECT * FROM {links}").fetchall()}  # noqa: S608
        if who not in columns:
            return {}
        roles = "count(DISTINCT coalesce(l.role, ''))" if "role" in columns else "1"
        found = con.execute(
            f"SELECT l.{uid}, p.raw_name, {roles} FROM {links} l "  # noqa: S608
            f"JOIN {party} p ON p.party_id = l.{who} WHERE p.raw_name IS NOT NULL GROUP BY ALL"
        ).fetchall()
        return {(u, name): int(n) for u, name, n in found}

    for table, uid, who in NAMES:
        if was := named(old, table, uid, who):
            now = named(new, table, uid, who)
            if gone := sum(
                1 for (u, name), roles in was.items()
                if max(now.get((u, name), 0), now.get((u, _public(name)), 0)) < roles
            ):  # fmt: skip
                out[f"{table} names"] = out.get(f"{table} names", 0) + gone
    o, n = rows(old, "instrument"), rows(new, "instrument")
    if o and n:
        row = con.execute(
            f"SELECT count(*) FROM {o} o JOIN {n} n USING (instrument_uid) "  # noqa: S608
            "WHERE o.doc_type IS DISTINCT FROM n.doc_type AND o.doc_type <> 'OTHER'"
        ).fetchone()
        if row and row[0]:
            out["instrument doc types"] = int(row[0])
    return out


Reader = Callable[[Adapter, dict[str, str], Path, str], dict[str, int]]


def read_part(adapter: Adapter, params: dict[str, str], out: Path, part: str) -> dict[str, int]:
    """Ask the site for one partition and export it as the loader does, gates included."""
    from equity.ingest import run
    from equity.lake import export_part

    work = out.parent / "work" / f"{part}.duckdb"
    work.parent.mkdir(parents=True, exist_ok=True)
    work.unlink(missing_ok=True)
    try:
        run(adapter, str(work), out.parent / "raw", [params], log=lambda _line: None)
        return export_part(work, out, part)
    finally:
        work.unlink(missing_ok=True)
        Path(f"{work}.wal").unlink(missing_ok=True)


def read(
    store: Store, source_id: str, days: list[str], stage: Path = STAGE,
    reader: Reader = read_part, adapter: Adapter | None = None,
    limit: int | None = None, log: Callable[[str], None] = print,
) -> list[Day]:  # fmt: skip
    """Read the days again beside the lake. Only reads storage. `limit`: at most N days now."""
    from equity.lake import refused

    refuse_paused(source_id)
    if not days:
        raise RepairError(f"{source_id}: no days to read again")
    state = _state(store, source_id)
    if STOPPED in state:
        raise RepairError(f"{source_id} is stopped ({STOPPED}): not asked until the owner says so")
    home = stage / source_id
    old, new, done = home / "old", home / "new", home / "days"
    for d in (old, new, done):
        d.mkdir(parents=True, exist_ok=True)
    parts = parts_of(state, days)
    was = {d.part: d.tags for d in results(source_id, stage)}
    files = stored_files(store, source_id, parts)
    for p in parts:
        if (note := _note(home, p)) and not _as_repaired(note, files[p]):
            (home / "stored" / p).unlink()  # undone or stored again since, on another machine
            (done / f"{p}.json").unlink(missing_ok=True)
            was.pop(p, None)
    waiting = [p for p in parts if not (home / "stored" / p).exists()]
    # A day read before is read again when it was stored anew since: what it was compared with
    # is no longer there.
    todo = [p for p in waiting if was.get(p) != files[p]][:limit]
    if adapter is None and todo:
        from equity.adapters.registry import by_source_id

        adapter = by_source_id(source_id)()
    failed = 0
    for n, part in enumerate(todo, 1):
        day, params = parts[part]
        if not files[part]:
            raise RepairError(f"{source_id} {part}: finished, and storage has no file of it")
        (done / f"{part}.json").unlink(missing_ok=True)  # should the site not give it now
        for path in (
            f for side in (old, new) for t in _tables(side) for f in _files(side, t, part)
        ):
            path.unlink()  # of an earlier try
        download_all(store, [(f"{source_id}/{f}", old / f) for f in files[part]])
        assert adapter is not None
        try:
            reader(adapter, params, new, part)
        except Exception as exc:
            if refused(exc):
                raise RepairError(f"{source_id}: the site refused {day} ({_kind(exc)})") from exc
            failed += 1
            (home / "failed").mkdir(exist_ok=True)
            (home / "failed" / f"{part}.txt").write_text(repr(exc))
            log(f"{source_id} {day}: not read ({_kind(exc)})")
            if failed >= MAX_FAILURES:
                raise RepairError(f"{source_id}: {failed} days in a row failed") from exc
            continue
        failed = 0
        result = compare(old, new, part, day, files[part])
        (done / f"{part}.json").write_text(json.dumps(asdict(result), sort_keys=True))
        log(f"{source_id} {n}/{len(todo)} {_line(result)}")
    return results(source_id, stage)


def _note(home: Path, part: str) -> dict[str, Any]:
    """What this machine remembers of the repair of a part; those of 29 December 2026 say only
    the stamp."""
    path = home / "stored" / part
    if not path.exists():
        return {}
    text = path.read_text()
    note: dict[str, Any] = json.loads(text) if text.startswith("{") else {"stamp": text}
    return note


def _as_repaired(note: Mapping[str, Any], files: Mapping[str, list[Any]]) -> bool:
    """Whether storage still holds the files that this repair stored, as far as the note says."""
    mine = note.get("files")
    return mine is None or (
        files.keys() == mine.keys() and all(_is(files[f], mine[f]) for f in mine)
    )


def _kind(exc: BaseException) -> str:
    """What may be printed of an error. Another library's message can quote a name."""
    return str(exc) if isinstance(exc, RepairError | LockedError) else type(exc).__name__


def results(source_id: str, stage: Path = STAGE) -> list[Day]:
    return [Day(**json.loads(p.read_text()))
            for p in sorted((stage / source_id / "days").glob("*.json"))]  # fmt: skip


def _line(d: Day) -> str:
    why = [f"would lose {n} {t}" for t, n in d.lost.items()] + [f"still {c}" for c in d.short]
    if d.ready:
        why.insert(0, "ready")
    named = f" ({sum(d.changed.values())} names or links read otherwise)" if d.changed else ""
    return f"{d.day}: {d.gained:+d} records, {', '.join(why)}{named}"


def report(source_id: str, stage: Path = STAGE) -> str:
    found = results(source_id, stage)
    ready = [d for d in found if d.ready]
    lines = [_line(d) for d in found]
    lines.append(f"{source_id}: {len(found)} days read, {len(ready)} ready, "
                 f"{sum(d.gained for d in ready):+d} records in the ready ones")  # fmt: skip
    return "\n".join(lines)


def _empty(old: Path, new: Path) -> None:
    """A Parquet file with the columns of `old` and no rows."""
    new.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    try:
        con.execute(f"COPY (SELECT * FROM read_parquet('{old.as_posix()}') LIMIT 0) "  # noqa: S608
                    f"TO '{new.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip
    finally:
        con.close()


def _put(store: Store, files: Mapping[str, bytes | Path], guard: Guard) -> None:
    """Store files and see, folder by folder, that storage holds every one of them."""
    folders: dict[str, dict[str, tuple[int, str]]] = {}
    for key, data in files.items():
        guard.hold()
        body = data if isinstance(data, bytes) else data.read_bytes()
        store.upload(key, body)
        folder, _, name = key.rpartition("/")
        folders.setdefault(folder, {})[name] = (len(body), _md5(body))
    for folder, sent in folders.items():
        held = store.list_files(folder + "/")[0]
        for name, (size, tag) in sent.items():
            got = held.get(name, (-1, None))
            if got[0] != size or got[1] not in (None, tag):
                raise RepairError(f"{folder}/{name}: storage does not hold what was sent")


def _release(guard: Guard, log: Callable[[str], None]) -> None:
    """Give the lock up. A failure here must not hide what went before; the lock lapses."""
    try:
        guard.release()
    except Exception as exc:
        log(f"{guard.src.name}: the lock was not given up ({_kind(exc)}); it lapses by itself")


def _md5(data: bytes) -> str:
    return hashlib.md5(data, usedforsecurity=False).hexdigest()


def replace(
    store: Store, source_id: str, stamp: str, stage: Path = STAGE,
    log: Callable[[str], None] = print,
) -> int:  # fmt: skip
    """Store the ready days over the stored ones, the old files saved first. Returns how many."""
    if not re.fullmatch(r"[0-9TZ]+", stamp):
        raise RepairError(f"bad stamp {stamp!r}")
    home = stage / source_id
    ready = [
        d for d in results(source_id, stage) if d.ready and not (home / "stored" / d.part).exists()
    ]
    if not ready:
        return 0
    _drop_lost_lock(store, home)  # of a repair stopped here, that another machine ended since
    guard = Guard(store, home, "a repair of short days")
    guard.hold()
    try:
        state = _state(store, source_id)
        if COUNTS not in state:
            raise RepairError(f"{source_id} has not finished loading: a copy that still loads it "
                              "would put the old days back. Finish the load first")  # fmt: skip
        if gone := [d.day for d in ready if f"_parts/{d.part}.json" not in state]:
            raise RepairError(f"{source_id}: {len(gone)} days are no longer finished, the first "
                              f"{gone[0]}")  # fmt: skip
        now = stored_files(store, source_id, [d.part for d in ready])
        changed = [d.day for d in ready if now[d.part] != d.tags]
        if changed:
            raise RepairError(f"{source_id}: {len(changed)} days were stored again since they were "
                              f"read, the first {changed[0]}: read them again")  # fmt: skip
        saved = f"{BACKUP}/{source_id}/{stamp}"
        if any(store.list_files(f"{saved}/")):
            raise RepairError(f"{saved} exists: use another stamp")
        copies: dict[str, bytes | Path] = {}
        for d in ready:
            for f, (size, tag) in d.tags.items():
                data = (home / "old" / f).read_bytes()
                if len(data) != size or (tag is not None and tag != _md5(data)):
                    raise RepairError(f"{source_id}/{f}: the saved copy is not the stored file")
                copies[f"{saved}/{f}"] = home / "old" / f
        copies[f"{saved}/{BUNDLE}"] = store.download(f"{source_id}/{BUNDLE}")
        files = {k: v for d in ready for k, v in _new_files(source_id, home, d).items()}
        _put(store, copies, guard)
        # Last, once every copy was seen in storage: a backup without it may not be whole.
        manifest = {"files": _tags(copies, saved), "stored": _tags(files, source_id)}
        _put(store, {f"{saved}/{MANIFEST}": json.dumps(manifest, sort_keys=True).encode()}, guard)
        log(f"{source_id}: old files saved under {saved}/")
        # Saving takes a while, and a loader looks at no lock unless LAKE_LOCKS=1.
        if stored_files(store, source_id, now) != now:
            raise RepairError(f"{source_id}: a day was stored again while the old files were "
                              "saved; nothing was changed. Read it again")  # fmt: skip
        try:
            _put(store, files, guard)
            _name_counts(store, source_id, ready, guard)
        except Exception as exc:
            raise RepairError(f"{source_id}: stopped part way ({_kind(exc)}), so days are half "
                              f"replaced. Put the old files back: undo {source_id} {stamp} --yes"
                              ) from exc  # fmt: skip
        for d in ready:
            (home / "stored").mkdir(exist_ok=True)
            mine = {
                f: tag for f, tag in manifest["stored"].items() if part_of(Path(f).name) == d.part
            }
            (home / "stored" / d.part).write_text(json.dumps({"stamp": stamp, "files": mine}))
    finally:
        _release(guard, log)
    return len(ready)


def _tags(files: Mapping[str, bytes | Path], folder: str) -> dict[str, list[Any]]:
    """{path under `folder`: [size, md5]}."""
    out: dict[str, list[Any]] = {}
    for key, data in files.items():
        body = data if isinstance(data, bytes) else data.read_bytes()
        out[key.removeprefix(f"{folder}/")] = [len(body), _md5(body)]
    return out


def _new_files(source_id: str, home: Path, d: Day) -> dict[str, bytes | Path]:
    """The day's new files; one it no longer has is stored with no rows, so none is deleted."""
    new = home / "new"
    names = {f.relative_to(new).as_posix() for t in _tables(new) for f in _files(new, t, d.part)}
    for gone in sorted(set(d.tags) - names):
        _empty(home / "old" / gone, new / gone)
        names.add(gone)
    return {f"{source_id}/{f}": new / f for f in sorted(names)}


def _name_counts(
    store: Store, source_id: str, ready: list[Day], guard: Guard,
    old: Mapping[str, str] | None = None,
) -> None:  # fmt: skip
    """The new row counts in the source's state (its marker files, then the bundle).
    Each day is named as another fetch of it (equity.lake.mark_part), so that a machine with the
    days as they were is told to pull the state and can't store its old files over these. An undo
    says in `undone_to` which fetch the files are of again (`old`: the saved state)."""
    state = _state(store, source_id)  # as it is now, not as it was when the days were read
    markers: dict[str, bytes | Path] = {}
    for d in ready:
        name = f"_parts/{d.part}.json"
        marker = {**json.loads(state[name]), "counts": d.after, "build": uuid.uuid4().hex}
        marker.pop("undone_to", None)
        if old is not None:
            marker["undone_to"] = _fetch(json.loads(old[name]))
        state[name] = json.dumps(marker, sort_keys=True)
        markers[f"{source_id}/{name}"] = state[name].encode()
    total: Counter[str] = Counter()
    for name, text in state.items():
        if name.startswith("_parts/"):
            total.update(json.loads(text).get("counts") or {})
    if COUNTS in state:  # else the source is unfinished, and stays so
        state[COUNTS] = json.dumps(dict(total), indent=2, sort_keys=True)
        markers[f"{source_id}/{COUNTS}"] = state[COUNTS].encode()
    _put(store, markers, guard)
    _put(store, {f"{source_id}/{BUNDLE}": json.dumps(state, sort_keys=True).encode()}, guard)


def _fetch(marker: Mapping[str, Any]) -> Any:
    """The id of the fetch that a part's files are of."""
    return marker["undone_to"] if "undone_to" in marker else marker.get("build")


def _rows(path: Path) -> int:
    with duckdb.connect() as con:
        row = con.execute("SELECT count(*) FROM read_parquet(?)", [path.as_posix()]).fetchone()
    return int(row[0]) if row else 0


def _is(held: list[Any], tag: list[Any] | None) -> bool:
    """Whether a stored file is the one meant, by its MD5 or, where storage gives none, size."""
    return tag is not None and held[0] == tag[0] and held[1] in (None, tag[1])


def _backup(
    store: Store, saved: str, here: Path
) -> tuple[dict[str, bytes], dict[str, str], dict[str, list[Any]] | None]:
    """(the saved files, the saved state, what `replace` stored over them), every file checked.
    The backups of 29 December 2026 have no manifest (the last is None for them): their files
    must hold the rows that the saved state counts."""
    top, tables = store.list_files(f"{saved}/")
    if BUNDLE not in top:
        raise RepairError(f"{saved} is no whole copy")
    names = [f"{t}/{n}" for t in tables for n in store.list_files(f"{saved}/{t}/")[0]]
    files = {name: store.download(f"{saved}/{name}") for name in names}
    state = store.download(f"{saved}/{BUNDLE}")
    old: dict[str, str] = json.loads(state)
    if MANIFEST in top:
        manifest = json.loads(store.download(f"{saved}/{MANIFEST}"))
        held = {n: [len(b), _md5(b)] for n, b in {**files, BUNDLE: state}.items()}
        if bad := [n for n, tag in manifest["files"].items() if held.get(n) != tag]:
            raise RepairError(f"{saved} is no whole copy: {len(bad)} files are missing or "
                              f"changed, the first {bad[0]}")  # fmt: skip
        return files, old, dict(manifest["stored"])
    rows: Counter[tuple[str, str]] = Counter()
    here.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        table, _, file = name.partition("/")
        (here / "count.parquet").write_bytes(data)
        rows[part_of(file), table] += _rows(here / "count.parquet")
    for part in sorted({part_of(n.partition("/")[2]) for n in files}):
        counts = json.loads(old.get(f"_parts/{part}.json", "{}")).get("counts")
        if not counts:
            raise RepairError(f"{saved} does not say how many rows part {part} had")
        for table, n in counts.items():
            if rows[part, table] < n:
                raise RepairError(f"{saved} is no whole copy: {table} of part {part} has "
                                  f"{rows[part, table]} of {n} rows")  # fmt: skip
    return files, old, None


def _repaired_beside(old: dict[str, str], state: dict[str, str], parts: list[str]) -> list[str]:
    """Parts a backup without a manifest lacks although they were replaced then: the counts
    changed and the build id did not, as only that `replace` left them."""
    out = []
    for name, text in old.items():
        if name.startswith("_parts/") and name in state and Path(name).stem not in parts:
            was, now = json.loads(text), json.loads(state[name])
            if _fetch(was) == _fetch(now) and was.get("counts") != now.get("counts"):
                out.append(Path(name).stem)
    return sorted(out)


def undo(
    store: Store, source_id: str, stamp: str, stage: Path = STAGE,
    log: Callable[[str], None] = print,
) -> int:  # fmt: skip
    """Put the saved files of one replacement back. A file the old days did not have is left,
    with no rows. The source's counts for those days go back as well. Nothing is changed when the
    backup is not whole, or when a day was stored again since."""
    home = stage / source_id
    guard = Guard(store, home, "undoing a repair of short days")
    home.mkdir(parents=True, exist_ok=True)
    _drop_lost_lock(store, home)
    guard.hold()
    try:
        saved, old, stored = _backup(store, f"{BACKUP}/{source_id}/{stamp}", home / "undo")
        parts = sorted({part_of(name.partition("/")[2]) for name in saved})
        state = _state(store, source_id)
        for p in parts:
            was, now = (json.loads(s.get(f"_parts/{p}.json", "{}")) for s in (old, state))
            # Before the manifests `replace` kept a part's build id: another one is another fetch.
            if was.get("params") != now.get("params") or (
                stored is None and _fetch(was) != _fetch(now)
            ):
                raise RepairError(f"{source_id}: part {p} was loaded again since {stamp}; "
                                  "nothing was changed")  # fmt: skip
        if stored is None and (more := _repaired_beside(old, state, parts)):
            raise RepairError(
                f"{source_id}: the backup {stamp} has no file of {len(more)} days replaced then, "
                f"the first part {more[0]}; nothing was changed"
            )
        back: dict[str, bytes | Path] = {f"{source_id}/{f}": data for f, data in saved.items()}
        for files in stored_files(store, source_id, parts).values():
            for f, tag in files.items():
                known = stored is None or _is(tag, stored.get(f))
                if f not in saved:  # a table or a chunk only the new day has
                    held = home / "undo" / f
                    held.parent.mkdir(parents=True, exist_ok=True)
                    held.write_bytes(store.download(f"{source_id}/{f}"))
                    if not _rows(held):
                        continue
                    _empty(held, home / "undo" / "blank" / f)
                    back[f"{source_id}/{f}"] = home / "undo" / "blank" / f
                elif not known:
                    known = _is(tag, [len(saved[f]), _md5(saved[f])])
                if not known:
                    raise RepairError(f"{source_id}/{f} was stored again since {stamp} (undo a "
                                      "later repair first); nothing was changed")  # fmt: skip
        _put(store, back, guard)
        days = [Day(p, "", after=json.loads(old[f"_parts/{p}.json"]).get("counts") or {})
                for p in parts]  # fmt: skip
        _name_counts(store, source_id, days, guard, old)
    finally:
        _release(guard, log)
    for p in parts:  # these days are as they were: `read` takes them again
        (home / "days" / f"{p}.json").unlink(missing_ok=True)
        if _note(home, p).get("stamp") == stamp:
            (home / "stored" / p).unlink()
    return len(saved)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="equity.quality.repair_days", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)  # fmt: skip
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("read", help="read the days again beside the lake; stores nothing")
    r.add_argument("source_id")
    r.add_argument("--days", nargs="*", help="YYYY-MM-DD ... (default: docs/repair_days.csv)")
    r.add_argument("--limit", type=int, help="at most this many days now")
    sub.add_parser("report", help="what each day held and holds now").add_argument("source_id")
    p = sub.add_parser("replace", help="store the ready days, the old files saved first")
    p.add_argument("source_id")
    p.add_argument("--yes", action="store_true")
    u = sub.add_parser("undo", help="put the files a replacement saved back")
    u.add_argument("source_id")
    u.add_argument("stamp")
    u.add_argument("--yes", action="store_true")
    a = ap.parse_args(argv)
    store = Store(base_url=DEFAULT_URL)
    try:
        if a.cmd == "read":
            read(store, a.source_id, a.days or wanted_days(a.source_id), limit=a.limit)
        if a.cmd in ("read", "report"):
            print(report(a.source_id))
        elif not a.yes:
            print(report(a.source_id) if a.cmd == "replace" else f"would undo {a.stamp}")
            print("Nothing was changed. This changes stored data: add --yes once the owner agreed.")
        elif a.cmd == "replace":
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            print(f"{replace(store, a.source_id, stamp)} days replaced; undo {a.source_id} {stamp}")
        else:
            print(f"{undo(store, a.source_id, a.stamp)} files put back")
    except (RepairError, LockedError, SourcePaused) as exc:
        print(f"stopped: {exc}")
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv[1:]))
