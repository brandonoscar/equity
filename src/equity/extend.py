"""Keep a finished county index up to date: read its new days, leave its finished parts alone.

A recorder or court index is loaded once, day by day, from 2016 on. Reading it all again each
week would take days a county, so a refresh in mode `extend` (equity.refresh, refresh.yaml
`extend`) adds partitions for the days since and nothing else:

  start   the adapter's plan of today is compared with the finished one by the days each
          partition covers. Days that no finished partition covers become new partitions at the
          end, at most `max_new` a run, oldest first. Finished parts keep their numbers and are
          not read again. A last window that was cut short by the date of the first load goes on
          the day after it ended.
  build   equity.lake.build reads the new partitions, then the re-read (below).
  finish  the source is accepted with the new parts that were read. A new day that failed is
          left out of the plan, and is new again at the next run. Until then storage keeps the
          finished source as it was.

Counties also index late, correct a record, or take one off. So the partitions that end in the
last `reread_days` of the finished plan are read a second time, to data/reread/<source>, and
compared with what is stored. Stored parts are never changed: rows that are new or differ are set
aside in <source>/_reread/<time>/<table>.parquet, and <source>/_reread/<time>.json counts them and
lists the keys that are gone. Nothing reads that folder yet. A re-read that finds the same as the
last one writes nothing.

Only plans made of dated windows can be extended (`extension` says why not otherwise). A window
still open on the day it is read (this year, this month) would never be read to its end, so such a
source is refused.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any

import duckdb

from equity.lake_sync import (
    COUNTS,
    PLAN,
    UNACCEPTED,
    Store,
    download_all,
    set_aside,
    write_whole,
)
from equity.schema.catalog import FACT_TABLES

REREAD = "_reread"
MODE = "extend"
DAY = re.compile(r"\d{4}-\d\d-\d\d")
MONTH = re.compile(r"\d{4}-\d\d")
ONE_DAY = timedelta(days=1)
# New partitions with no document at all are refused when the parts before them say there should
# have been this many: the site answered, but not with its index.
EXPECTED = 20
LOOK_BACK = 60  # finished parts that say how many documents a partition usually has


@dataclass(frozen=True)
class Window:
    """The days one partition reads, first to last, and what else it is limited to."""

    first: date
    last: date
    keys: tuple[str, ...]  # its date parameters: ("day",), ("from", "to"), ("month",)
    rest: tuple[tuple[str, str], ...]  # its other parameters, e.g. (("group", "land"),)
    open_end: bool = False  # `to` is the day after the last one


def window(params: dict[str, str]) -> Window | None:
    """The days of a partition, a `to` taken as the last one read. None when it has no dates."""
    days = {k: v for k, v in params.items() if DAY.fullmatch(str(v))}
    months = {k: v for k, v in params.items() if MONTH.fullmatch(str(v))}
    rest = tuple(sorted((k, v) for k, v in params.items() if k not in days and k not in months))
    if len(months) == 1 and not days:
        ((key, value),) = months.items()
        first = date.fromisoformat(f"{value}-01")
        after = (first + timedelta(days=32)).replace(day=1)
        return Window(first, after - ONE_DAY, (key,), rest)
    if months or not 1 <= len(days) <= 2:
        return None
    if len(days) == 1:
        ((key, value),) = days.items()
        day = date.fromisoformat(value)
        return Window(day, day, (key,), rest) if key != "to" else None
    if "to" not in days:
        return None
    first_key = next(k for k in days if k != "to")
    first, last = date.fromisoformat(days[first_key]), date.fromisoformat(days["to"])
    return Window(first, last, (first_key, "to"), rest) if first <= last else None


def windows(plan: list[dict[str, str]]) -> list[Window] | str:
    """Every partition's days, or why they cannot be told."""
    out = []
    for params in plan:
        if (w := window(params)) is None:
            return f"partition {params} is not a window of days"
        out.append(w)
    if len({w.keys for w in out}) > 1:
        kinds = sorted({w.keys for w in out})
        # Months first and then days is one plan (day_index `months_through`).
        if kinds != [("day",), ("month",)]:
            return f"its partitions are cut in more than one way: {kinds}"
    ranged = [w for w in out if len(w.keys) == 2]
    if not ranged:
        return out
    by_rest: dict[tuple[tuple[str, str], ...], list[Window]] = defaultdict(list)
    for w in ranged:
        by_rest[w.rest].append(w)
    touch = apart = 0
    for group in by_rest.values():
        group.sort(key=lambda w: w.first)
        for a, b in pairwise(group):
            touch += b.first == a.last
            apart += b.first == a.last + ONE_DAY
    if touch and apart:
        return "some windows share a day with the next one and others do not"
    if not touch and not apart:
        return "it cannot be told whether `to` is the last day read or the day after it"
    if touch:
        return [Window(w.first, w.last - ONE_DAY, w.keys, w.rest, True) for w in out]
    return out


def params_of(w: Window) -> dict[str, str]:
    """The partition that reads these days."""
    if w.keys == ("month",):
        return {**dict(w.rest), "month": w.first.isoformat()[:7]}
    if len(w.keys) == 1:
        return {**dict(w.rest), w.keys[0]: w.first.isoformat()}
    end = w.last + ONE_DAY if w.open_end else w.last
    return {**dict(w.rest), w.keys[0]: w.first.isoformat(), "to": end.isoformat()}


@dataclass(frozen=True)
class Extension:
    new: list[dict[str, str]]  # partitions to add, oldest first
    refused: str = ""  # why this source cannot be kept up to date this way


def extension(old: list[dict[str, str]], fresh: list[dict[str, str]], today: date) -> Extension:
    """The partitions to add to a finished plan so that it covers what the adapter plans today.
    Days before the first finished one are not added: a longer history is a new load."""
    if not old:
        return Extension([], "it has no finished plan")
    both = windows([*old, *[p for p in fresh if p not in old]])
    if isinstance(both, str):
        return Extension([], both)
    known, wanted = both[: len(old)], both[len(old) :]
    if open_ones := [w for w in [*known, *wanted] if w.last >= today]:
        return Extension([], f"{params_of(open_ones[0])} was not over yet when it was read")
    covered: dict[tuple[tuple[str, str], ...], set[date]] = defaultdict(set)
    for w in known:
        covered[w.rest].update(_days(w))
    new = []
    for w in wanted:
        if w.rest not in covered:
            return Extension([], f"{params_of(w)} is of a kind the finished plan does not have")
        start = min(covered[w.rest])
        todo = [d for d in _days(w) if d not in covered[w.rest] and d >= start]
        for first, last in _runs(todo):
            if (first, last) != (w.first, w.last) and w.keys == ("month",):
                return Extension([], f"{params_of(w)} is partly read, and cannot be cut by days")
            new.append(Window(first, last, w.keys, w.rest, w.open_end))
        covered[w.rest].update(todo)
    new.sort(key=lambda w: (w.first, w.rest))
    return Extension([params_of(w) for w in new])


def _days(w: Window) -> list[date]:
    return [w.first + timedelta(days=n) for n in range((w.last - w.first).days + 1)]


def _runs(days: list[date]) -> list[tuple[date, date]]:
    """Consecutive days as (first, last)."""
    out: list[tuple[date, date]] = []
    for d in days:
        if out and d == out[-1][1] + ONE_DAY:
            out[-1] = (out[-1][0], d)
        else:
            out.append((d, d))
    return out


def tail(plan: list[dict[str, str]], reread_days: int) -> list[int]:
    """The numbers of the partitions that end in the plan's last `reread_days` days."""
    found = windows(plan)
    if isinstance(found, str) or reread_days <= 0 or not found:
        return []
    since = max(w.last for w in found) - timedelta(days=reread_days)
    return [i for i, w in enumerate(found) if w.last > since]


# The three steps ----------------------------------------------------------------------------------


def reread_folder(lake: Path, source_id: str) -> Path:
    """Where the second reading is built: beside the lake, so that no push ever stores it."""
    return lake.parent / "reread" / source_id


def pull_tail(store: Store, lake: Path, source_id: str, reread_days: int) -> int:
    """Download the stored fact tables of the parts to be read again, to compare them, and what
    the last second reading found, so that the same is not reported twice."""
    src = lake / source_id
    plan = json.loads((src / PLAN).read_text()) if (src / PLAN).exists() else []
    wanted = {f"{i:05d}" for i in tail(plan, reread_days)}
    jobs = []
    if wanted and (found := [n for n in store.list_dir(f"{source_id}/{REREAD}/")[0]
                             if n.endswith(".json")]):  # fmt: skip
        jobs.append((f"{source_id}/{REREAD}/{max(found)}", src / REREAD / max(found)))
    for table in sorted(store.list_dir(f"{source_id}/")[1]) if wanted else ():
        if table not in FACT_TABLES:
            continue
        for name, size in sorted(store.list_dir(f"{source_id}/{table}/")[0].items()):
            dest = src / table / name
            here = dest.exists() and dest.stat().st_size == size
            if name.endswith(".parquet") and re.split(r"[._]", name)[0] in wanted and not here:
                jobs.append((f"{source_id}/{table}/{name}", dest))
    return download_all(store, jobs)


def start(source_id: str, lake: Path, fresh: list[dict[str, str]], now: datetime,
          max_new: int, reread_days: int) -> str:  # fmt: skip
    """Add the new days to a finished source's plan. The caller (refresh.start) has kept its
    counts. Raises when the plan is not one that can be extended."""
    src = lake / source_id
    aside = reread_folder(lake, source_id)
    shutil.rmtree(aside, ignore_errors=True)
    old = json.loads((src / PLAN).read_text()) if (src / PLAN).exists() else []
    unread = [i for i in range(len(old)) if not (src / "_parts" / f"{i:05d}.json").exists()]
    if unread:  # the build would read them again
        raise RuntimeError(f"{len(unread)} finished parts have no marker here, first {unread[0]}")
    found = extension(old, fresh, now.date())
    if found.refused:
        raise RuntimeError(f"cannot be kept up to date by adding days: {found.refused}")
    if not found.new:
        return "no new days"
    new = found.new[:max_new]
    write_whole(src / UNACCEPTED, json.dumps({"mode": MODE, "parts": len(old)}))
    again = [i for i in tail(old, reread_days) if _is_here(src, i)]
    if again:
        aside.mkdir(parents=True)
        write_whole(aside / "_of.json", json.dumps(again))
        write_whole(aside / PLAN, json.dumps([old[i] for i in again], indent=1))
    # In this order: a source called finished always has a plan that is finished.
    (src / COUNTS).unlink()
    write_whole(src / PLAN, json.dumps([*old, *new], indent=1))
    more = f", {len(found.new) - len(new)} left for later runs" if len(found.new) > len(new) else ""
    return f"{len(new)} new partitions{more}, {len(again)} read again"


def _is_here(src: Path, i: int) -> bool:
    """Whether a finished part's fact tables are on this machine."""
    marker = src / "_parts" / f"{i:05d}.json"
    counts = json.loads(marker.read_text())["counts"] if marker.exists() else {"?": 1}
    return all(_files(src, t, i) for t, n in counts.items() if n and (t in FACT_TABLES or t == "?"))


def _files(src: Path, table: str, i: int) -> list[Path]:
    return sorted(
        [*(src / table).glob(f"{i:05d}.parquet"), *(src / table).glob(f"{i:05d}_*.parquet")]
    )


def is_extending(src: Path) -> int | None:
    """How many parts were finished before the extension under way here. None when there is none."""
    f = src / UNACCEPTED
    if not f.exists():
        return None
    try:
        note = json.loads(f.read_text())
    except ValueError:
        return None
    return int(note["parts"]) if isinstance(note, dict) and note.get("mode") == MODE else None


def settle(src: Path) -> tuple[str, str] | None:
    """Keep the new parts that were read and drop the days that were not from the plan, so the
    source is finished again. Returns (reason, detail) when nothing can be kept: the source is
    then as it was before the run, and any new parts are set aside."""
    old = is_extending(src)
    if old is None:
        return None
    plan = json.loads((src / PLAN).read_text())
    read = [i for i in range(old, len(plan)) if (src / "_parts" / f"{i:05d}.json").exists()]
    left = [plan[i] for i in range(old, len(plan)) if i not in read]
    no: tuple[str, str] | None = None
    if len(plan) <= old:  # stopped before the new days were planned
        no = ("build not finished", "no new partition was planned")
    elif not read:
        no = ("build not finished", f"0 of {len(plan) - old} new partitions built")
    elif (usual := _expected(src, old, len(read))) >= EXPECTED and _rows(src, read) == 0:
        no = ("empty", f"{len(read)} new partitions have no document; about {usual:.0f} expected")
    if no is not None:
        files = [p for i in read for t in _tables(src) for p in _files(src, t, i)]
        if files := files + [src / "_parts" / f"{i:05d}.json" for i in read]:
            set_aside(src, files)
        read = []
    for new, i in enumerate(read, start=old):
        if new != i:  # none of these is stored yet, so their numbers are free to change
            for p in [p for t in _tables(src) for p in _files(src, t, i)]:
                p.rename(p.with_name(f"{new:05d}{p.name[5:]}"))
            (src / "_parts" / f"{i:05d}.json").rename(src / "_parts" / f"{new:05d}.json")
    for p in [p for i in range(old + len(read), len(plan)) for t in _tables(src)
              for p in _files(src, t, i)]:  # fmt: skip
        p.unlink()  # a part whose reading stopped half way
    write_whole(src / PLAN, json.dumps([*plan[:old], *(plan[i] for i in read)], indent=1))
    counts: dict[str, int] = {}
    for n in range(old + len(read)):
        for t, rows in json.loads((src / "_parts" / f"{n:05d}.json").read_text())["counts"].items():
            counts[t] = counts.get(t, 0) + rows
    # What this build left unread is no longer in the plan: it is not missing from the source.
    (src / "_quality" / "left.json").unlink(missing_ok=True)
    write_whole(src / COUNTS, json.dumps(counts, indent=2, sort_keys=True))
    if left and no is None:
        print(f"{src.name}: {len(left)} new partitions were not read, first {left[0]}; they are "
              "new again at the next run", flush=True)  # fmt: skip
    if no is not None:
        (src / UNACCEPTED).unlink()  # what is here is what storage has
    return no


def _tables(src: Path) -> list[str]:
    return sorted(d.name for d in src.glob("[!_]*/"))


def _marker_rows(src: Path, i: int) -> int:
    counts = json.loads((src / "_parts" / f"{i:05d}.json").read_text())["counts"]
    return sum(n for t, n in counts.items() if t in FACT_TABLES and t != "data_issue")


def _rows(src: Path, parts: Iterable[int]) -> int:
    return sum(_marker_rows(src, i) for i in parts)


def _expected(src: Path, old: int, new: int) -> float:
    before = range(max(0, old - LOOK_BACK), old)
    return _rows(src, before) / len(before) * new if len(before) else 0.0


# The second reading -------------------------------------------------------------------------------


def compare(src: Path, aside: Path, at: str) -> dict[str, Any] | None:
    """Compare a finished second reading with the stored parts it read again, and set the
    difference aside under src/_reread. None when there is no finished second reading."""
    if not (aside / COUNTS).exists():
        return None
    numbers = json.loads((aside / "_of.json").read_text())
    plan = json.loads((aside / PLAN).read_text())
    tables = sorted(t for t in {*_tables(src), *_tables(aside)}
                    if t in FACT_TABLES and t != "data_issue")  # fmt: skip
    con = duckdb.connect()
    report: dict[str, Any] = {}
    try:
        for table in tables:
            key = ["source_id", *FACT_TABLES[table].domain_key]
            ours = _read(con, "was", [p for i in numbers for p in _files(src, table, i)], key)
            theirs = _read(con, "again", sorted((aside / table).glob("*.parquet")), key)
            if not ours and not theirs:
                continue
            on = " AND ".join(f"w.{c} IS NOT DISTINCT FROM a.{c}" for c in key)
            differ = f"SELECT a.* FROM again a WHERE NOT EXISTS (SELECT 1 FROM was w WHERE {on}"  # noqa: S608
            added = _count(con, f"{differ})")
            changed = _count(con, f"{differ} AND w.fact_hash = a.fact_hash)") - added
            cols = ", ".join(f"w.{c}" for c in key[1:])
            gone = con.execute(
                f"SELECT DISTINCT {cols} FROM was w WHERE NOT EXISTS "  # noqa: S608
                f"(SELECT 1 FROM again a WHERE {on}) ORDER BY ALL"
            ).fetchall()
            if not (added or changed or gone):
                continue
            report[table] = {"added": added, "changed": changed, "gone": len(gone),
                             "gone_keys": [[str(v) for v in r] for r in gone]}  # fmt: skip
            con.execute(f"CREATE TABLE out_{table} AS {differ} "
                        "AND w.fact_hash = a.fact_hash) ORDER BY ALL")  # fmt: skip
        found = _fingerprint(con, report)
        result = {"at": at, "partitions": plan, "tables": report, "digest": found}
        last = max((src / REREAD).glob("*.json"), default=None)
        if last is not None and json.loads(last.read_text())["digest"] == found:
            return {**result, "same_as": last.stem}
        if report or last is not None:
            for table in report:
                dest = src / REREAD / at / f"{table}.parquet"
                dest.parent.mkdir(parents=True, exist_ok=True)
                con.execute(f"COPY out_{table} TO '{dest.as_posix()}' (FORMAT parquet)")
            (src / REREAD).mkdir(exist_ok=True)
            write_whole(src / REREAD / f"{at}.json", json.dumps(result, indent=1, sort_keys=True))
        return result
    finally:
        con.close()


def _read(con: duckdb.DuckDBPyConnection, name: str, files: list[Path], key: list[str]) -> bool:
    if files:
        paths = ", ".join(f"'{p.as_posix()}'" for p in files)
        con.execute(
            f"CREATE OR REPLACE VIEW {name} AS SELECT * FROM "  # noqa: S608
            f"read_parquet([{paths}], union_by_name = true) WHERE superseded_at IS NULL"
        )
    else:
        cols = ", ".join(f"NULL AS {c}" for c in [*key, "fact_hash"])
        con.execute(f"CREATE OR REPLACE VIEW {name} AS SELECT {cols} WHERE false")
    return bool(files)


def _count(con: duckdb.DuckDBPyConnection, sql: str) -> int:
    row = con.execute(f"SELECT count(*) FROM ({sql})").fetchone()  # noqa: S608
    return int(row[0]) if row else 0


def _fingerprint(con: duckdb.DuckDBPyConnection, report: dict[str, Any]) -> str:
    """The same for two readings that found the same differences, whenever they were made."""
    digest = hashlib.sha256()
    for table, found in sorted(report.items()):
        cols = ", ".join(["source_id", *FACT_TABLES[table].domain_key, "fact_hash"])
        rows = con.execute(f"SELECT {cols} FROM out_{table} ORDER BY ALL").fetchall()  # noqa: S608
        digest.update(json.dumps([table, [[str(v) for v in r] for r in rows],
                                  found["gone_keys"]]).encode())  # fmt: skip
    return digest.hexdigest()
