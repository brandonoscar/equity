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
          left out of the plan, and is new again at the next run; the refresh record names it
          (`left`), so that "checked through" stops the day before it (`read_to`). Until then
          storage keeps the finished source as it was.

Counties also index late, correct a record, or take one off. So the partitions that end in the
last `reread_days` of the finished plan are read a second time, to data/reread/<source>, and
compared with what is stored. Stored parts are never changed: rows that are new or differ are set
aside in <source>/_reread/<time>/<table>.parquet, and <source>/_reread/<time>.json counts them and
lists the keys that are gone. Nothing reads that folder yet. A re-read that finds the same as the
last one writes nothing.

Only plans made of dated windows can be extended (`extension` says why not otherwise). A day is
read once it is over in the county (`today_in`). A finished window that may have been open
when it was read (this month) was never read to its end, so such a source is refused.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
import shutil
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any

import duckdb

from equity.lake_sync import (
    COUNTS,
    FAILED,
    PLAN,
    REFRESHED,
    UNACCEPTED,
    Store,
    download_all,
    set_aside,
    write_whole,
)
from equity.schema.catalog import FACT_TABLES, LOADER_COLUMNS, PROVENANCE_COLUMNS

REREAD = "_reread"
MODE = "extend"
DAY = re.compile(r"\d{4}-\d\d-\d\d")
MONTH = re.compile(r"\d{4}-\d\d")
ONE_DAY = timedelta(days=1)
A_MONTH = timedelta(days=31)
# New partitions with no document at all are refused when the parts before them say there should
# have been this many: the site answered, but not with its index.
EXPECTED = 20
BELIEVED = timedelta(days=14)  # the age at which empty days are no index that is behind
LOOKS = 3  # finished parts with documents to read again, at least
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
    if not ranged or any(w.first == w.last for w in ranged):
        return out  # from a day to the same day: `to` is the last day read
    by_rest: dict[tuple[tuple[str, str], ...], list[Window]] = defaultdict(list)
    for w in ranged:
        by_rest[w.rest].append(w)
    touch = apart = 0
    for group in by_rest.values():
        group.sort(key=lambda w: (w.first, w.last))
        for a, b in pairwise(group):
            touch += b.first == a.last and b.first > a.first  # not one window in two plans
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


def today_in(source_id: str, now: datetime) -> date:
    """The day it is in the source's county: the days before it are over there. At 00:47 UTC, when
    one of the daily runs starts, it is still the day before in Ohio. By Pacific standard time, the
    latest of the lower 48 states, or that of the Aleutians and Hawaii."""
    hours = 10 if source_id.startswith(("hi.", "ak.")) else 8
    return (now.astimezone(UTC) - timedelta(hours=hours)).date()


def extension(old: list[dict[str, str]], fresh: list[dict[str, str]], today: date,
              read: date | None = None) -> Extension:  # fmt: skip
    """The partitions to add to a finished plan so that it covers what the adapter plans today.
    Days before the first finished one are not added: a longer history is a new load. Of the new
    ones only what is over before `today` (today_in). `read` is the day of the last
    extension: what ended before it was read whole."""
    if not old:
        return Extension([], "it has no finished plan")
    both = windows([*old, *[p for p in fresh if p not in old]])
    if isinstance(both, str):
        return Extension([], both)
    known, wanted = both[: len(old)], both[len(old) :]
    if open_ones := [w for w in known if w.last >= today or (
            w.keys == ("month",) and w.last >= (read or today - A_MONTH))]:  # fmt: skip
        return Extension([], f"{params_of(open_ones[0])} was not over yet when it was read, "
                             "or that cannot be told")  # fmt: skip
    covered: dict[tuple[tuple[str, str], ...], set[date]] = defaultdict(set)
    for w in known:
        covered[w.rest].update(_days(w))
    new = []
    for w in wanted:
        if w.rest not in covered:
            return Extension([], f"{params_of(w)} is of a kind the finished plan does not have")
        start = min(covered[w.rest])
        if w.last >= today and w.keys == ("month",):
            continue
        todo = [d for d in _days(w) if d not in covered[w.rest] and start <= d < today]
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


def to_reread(src: Path, plan: list[dict[str, str]], reread_days: int) -> list[int]:
    """The finished parts to read a second time: the last days', and older ones until LOOKS of
    them have documents, for one day may never answer again. One with a usual number of documents
    comes first: a run that has time for only one learns from it whether the site still answers."""
    parts = tail(plan, reread_days)
    found = windows(plan)
    if not parts or isinstance(found, str):
        return parts
    newest = sorted((i for i in range(len(plan)) if (src / "_parts" / f"{i:05d}.json").exists()),
                    key=lambda i: found[i].last, reverse=True)  # fmt: skip
    full = [i for i in newest if i in set(parts) and _marker_rows(src, i)]
    for i in newest:
        if len(full) >= LOOKS:
            break
        if i not in full and _marker_rows(src, i):
            full.append(i)
    by_size = sorted(full, key=lambda i: _marker_rows(src, i))
    first = by_size[len(full) // 2 : len(full) // 2 + 1]
    return [*first, *(i for i in full if i not in first), *(i for i in parts if i not in full)]


# The three steps ----------------------------------------------------------------------------------


def reread_folder(lake: Path, source_id: str) -> Path:
    """Where the second reading is built: beside the lake, so that no push ever stores it."""
    return lake.parent / "reread" / source_id


def pull_tail(store: Store, lake: Path, source_id: str, reread_days: int) -> int:
    """Download the stored fact tables of the parts to be read again, to compare them, and what
    the last second reading found, so that the same is not reported twice."""
    src = lake / source_id
    plan = json.loads((src / PLAN).read_text()) if (src / PLAN).exists() else []
    wanted = {f"{i:05d}" for i in to_reread(src, plan, reread_days)}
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
    resume(src)
    aside = reread_folder(lake, source_id)
    shutil.rmtree(aside, ignore_errors=True)
    old = json.loads((src / PLAN).read_text()) if (src / PLAN).exists() else []
    unread = [i for i in range(len(old)) if not (src / "_parts" / f"{i:05d}.json").exists()]
    if unread:  # the build would read them again
        raise RuntimeError(f"{len(unread)} finished parts have no marker here, first {unread[0]}")
    rec = json.loads((src / REFRESHED).read_text()) if (src / REFRESHED).exists() else {}
    read = (
        today_in(source_id, datetime.fromisoformat(rec["at"])) if rec.get("mode") == MODE else None
    )
    found = extension(old, fresh, today_in(source_id, now), read)
    if found.refused:
        raise RuntimeError(f"cannot be kept up to date by adding days: {found.refused}")
    nothing_new(lake, source_id).unlink(missing_ok=True)
    if not found.new:
        nothing_new(lake, source_id).touch()
        return "no new days"
    # A day that failed before goes last: at the front it would keep out every day after it.
    tried = _tried(src)
    new = [*(p for p in found.new if p not in tried), *(p for p in tried if p in found.new)]
    new = new[: min(max_new, _room(src) or max_new)]
    wanted = to_reread(src, old, reread_days)
    look = any(_marker_rows(src, i) for i in wanted)
    _note(src, len(old), [p for p in found.new if p not in new], look)
    began(lake, source_id).unlink(missing_ok=True)
    again = [i for i in wanted if _is_here(src, i)]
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


def _note(src: Path, finished: int, left: list[dict[str, str]], look: bool) -> None:
    """`look`: finished days with documents are to be read after the new ones (_believed)."""
    note = {"mode": MODE, "parts": finished, "left": left, "look": look}
    write_whole(src / UNACCEPTED, json.dumps(note))


def began(lake: Path, source_id: str) -> Path:
    """There once a build of the source has started here (a run may end before its turn)."""
    return lake / f".{source_id}.began"


def nothing_new(lake: Path, source_id: str) -> Path:
    """There when a refresh found no new day to ask for: its `finish` has only the date to note."""
    return lake / f".{source_id}.nothing_new"


def _tried(src: Path) -> list[dict[str, str]]:
    """The days that were asked for and not read since, the one waiting longest first: days that
    never answer must not keep each other's turn (three in a row end a build)."""
    out: list[dict[str, str]] = []
    for name in (REFRESHED, FAILED):
        with contextlib.suppress(FileNotFoundError, ValueError):
            later = json.loads((src / name).read_text()).get("tried") or []
            out = [*(p for p in out if p not in later), *later]
    return out


def _room(src: Path) -> int | None:
    """How many new days the next run may ask for, when the last one saw only empty days and had
    no time to see whether the site still answered."""
    with contextlib.suppress(FileNotFoundError, ValueError):
        room: int | None = json.loads((src / FAILED).read_text()).get("room")
        return room
    return None


def _tried_now(
    src: Path, plan: list[dict[str, str]], unread: list[int], read: list[int]
) -> list[dict[str, str]]:
    """Of the unread new days those this build asked for in vain: the ones it noted, and the one
    it was at when it ended without having read any. (After others it may only have run out of
    time: that day is the first of the next run.)"""
    if not unread or not began(src.parent, src.name).exists():
        return []
    noted: set[int] = set()
    with contextlib.suppress(FileNotFoundError, ValueError):
        noted = {int(x["part"]) for x in json.loads((src / "_quality" / "left.json").read_text())}
    never = [i for i in unread if i not in noted]
    blocked = [] if read else never[:1]
    return [plan[i] for i in unread if i in noted or i in blocked]


def _left_before(src: Path) -> list[dict[str, str]]:
    """The days an earlier, stopped `settle` dropped from the plan because they were not read."""
    note = json.loads((src / UNACCEPTED).read_text()) if is_extending(src) is not None else {}
    left: list[dict[str, str]] = note.get("left") or []
    return left


@dataclass(frozen=True)
class Settled:
    left: list[dict[str, str]]  # the new days that were not read
    refused: tuple[str, str] | None = None  # (reason, detail) when nothing can be kept
    tried: list[dict[str, str]] = field(default_factory=list)  # of `left`: asked for in vain
    began: bool = True  # False: the run was over before this source had its turn
    room: int | None = None  # see _room
    early: list[dict[str, str]] = field(default_factory=list)  # of `left`: the index is behind them


def settle(src: Path, today: date) -> Settled | None:
    """Keep the new parts that were read and drop the days that were not from the plan, so the
    source is finished again. When it says `refused`, the source is as it was before the run,
    and any new parts are set aside. None when no extension is under way here."""
    resume(src)
    old = is_extending(src)
    if old is None:
        return None
    plan = json.loads((src / PLAN).read_text())
    read = [i for i in range(old, len(plan)) if (src / "_parts" / f"{i:05d}.json").exists()]
    left = [plan[i] for i in range(old, len(plan)) if i not in read]
    asked = _tried_now(src, plan, [i for i in range(old, len(plan)) if i not in read], read)
    left += [p for p in _left_before(src) if p not in plan]
    had_a_turn = began(src.parent, src.name).exists()
    no: tuple[str, str] | None = None
    room: int | None = None
    keep: list[int] = []
    early: list[int] = []
    if len(plan) <= old:  # stopped before the new days were planned
        no = ("build not finished", "no new partition was planned")
    elif not read:
        no = ("build not finished", f"0 of {len(plan) - old} new partitions built")
    else:
        keep, early, no, unsure = _believed(src, plan, old, read, today)
        left += [plan[i] for i in read if i not in keep]
        if no is not None and unsure:
            room = max(1, len(read) - 1)
            asked += [plan[i] for i in read] if len(read) == 1 else []
    tried = [*(p for p in _tried(src) if p in left and p not in asked), *asked]
    look = json.loads((src / UNACCEPTED).read_text()).get("look", False)
    _note(src, old, left, look)  # once they are out of the plan, only this names them
    _stage(src, old, keep, [*plan[:old], *(plan[i] for i in keep)])
    if no is not None:  # after the stage is whole: a stop here cannot leave half a source
        files = [p for i in read for t in _tables(src) for p in _files(src, t, i)]
        if files := files + [src / "_parts" / f"{i:05d}.json" for i in read]:
            set_aside(src, files)
    resume(src)
    if left and no is None:
        print(f"{src.name}: {len(left)} new partitions do not count as read, first {left[0]}; they "
              "are new again at the next run", flush=True)  # fmt: skip
    if no is not None:
        (src / UNACCEPTED).unlink()  # what is here is what storage has
    return Settled(left, no, tried, had_a_turn, room, [plan[i] for i in early])


def _believed(
    src: Path, plan: list[dict[str, str]], old: int, read: list[int], today: date
) -> tuple[list[int], list[int], tuple[str, str] | None, bool]:
    """Which of the new parts count as read; which are left because the index has not come to them
    yet; why, when none counts; and whether that was only for want of a second reading.

    A page that broke, or a site that has had enough, often still answers, with no rows, and an
    index some days behind has no rows for its newest days. So a part without a document counts
    only when
    - the site showed documents after it was asked for that part: a new part's, or a finished
      one's in the second reading; and
    - a later day has documents, or it is two weeks old, or such days seldom have any."""
    found = windows(plan)
    assert not isinstance(found, str)  # `extension` refuses such a plan
    at = {i: _read_at(src, i) for i in read}
    full = [i for i in read if _marker_rows(src, i)]
    aside = reread_folder(src.parent, src.name)
    pairs = _read_again(aside)
    shown = max([*(at[i] for i in full),
                 *(_read_at(aside, n) for n, _ in pairs if _marker_rows(aside, n))],
                default=-1)  # fmt: skip
    blank = [i for i in read if i not in full]
    unsure = [i for i in blank if at[i] >= shown]
    look = json.loads((src / UNACCEPTED).read_text()).get("look", False)
    if not look and _expected(src, found, old, unsure) < EXPECTED:
        unsure = []  # no finished day to go by
    reached = max((found[i].last for i in full), default=date.min)
    early = [i for i in blank if i not in unsure
             and found[i].last > max(reached, today - BELIEVED - ONE_DAY)]  # fmt: skip
    usual = _expected(src, found, old, early or unsure)
    if early and usual < EXPECTED:
        early = []
    keep = [i for i in read if i not in unsure and i not in early]
    if keep:
        return keep, early, None, False
    why = f"about {usual:.0f} expected"
    if unsure and (had := _rows(src, [i for _, i in pairs])):
        why = f"nor have the finished ones read again, which had {had}"
    elif unsure and look:
        why += ", and no finished one was read after them"
    return [], [], ("empty", f"{len(read)} new partitions have no document, {why}"), bool(
        unsure and look and not pairs)  # fmt: skip


def _read_at(src: Path, i: int) -> int:
    """When a part was read. Not the order of the plan: a build that is stopped, or meets three
    failures in a row, goes on in another."""
    return (src / "_parts" / f"{i:05d}.json").stat().st_mtime_ns


def _stage(src: Path, old: int, read: list[int], plan: list[dict[str, str]]) -> None:
    """Copy the new parts that were read, under the numbers they are to have, beside the lake. The
    plan is written last: with it there, `resume` puts them in place, as often as it takes.
    (Renamed in place, a day's file could be left under the next day's number.)"""
    stage = _stage_of(src)
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    for new, i in enumerate(read, start=old):
        marker = src / "_parts" / f"{i:05d}.json"
        for p in [marker, *(p for t in _tables(src) for p in _files(src, t, i))]:
            to = stage / p.parent.name / f"{new:05d}{p.name[5:]}"
            to.parent.mkdir(exist_ok=True)
            shutil.copy2(p, to)
    write_whole(stage / "_first_new", str(old))
    write_whole(stage / PLAN, json.dumps(plan, indent=1))


def _stage_of(src: Path) -> Path:
    # By the name of its folder too: the second reading of a source is built under the same name.
    return src.parent.parent / "settle" / src.parent.name / src.name


def resume(src: Path) -> None:
    """Put staged parts in place and finish the source's plan and counts. Safe to stop anywhere
    and to run again; nothing is done when nothing is staged."""
    stage = _stage_of(src)
    if not (stage / PLAN).exists():
        return
    old = int((stage / "_first_new").read_text())
    if is_extending(src) != old:  # made for a copy that is no longer here
        shutil.rmtree(stage)
        return
    plan = json.loads((stage / PLAN).read_text())
    staged = {p.relative_to(stage) for p in stage.glob("*/*")}
    for rel in sorted(staged):
        (src / rel.parent).mkdir(exist_ok=True)
        whole = (src / rel).with_suffix(".tmp")
        shutil.copy2(stage / rel, whole)
        whole.replace(src / rel)
    for folder in ("_parts", *_tables(src)):
        for p in sorted((src / folder).iterdir()):  # the old numbers, and parts read half way
            number = re.match(r"\d{5}(?=[._])", p.name)
            if number and int(number[0]) >= old and p.relative_to(src) not in staged:
                p.unlink()
    write_whole(src / PLAN, json.dumps(plan, indent=1))
    counts: dict[str, int] = {}
    for n in range(len(plan)):
        for t, rows in json.loads((src / "_parts" / f"{n:05d}.json").read_text())["counts"].items():
            counts[t] = counts.get(t, 0) + rows
    # What this build left unread is no longer in the plan: it is not missing from the source.
    (src / "_quality" / "left.json").unlink(missing_ok=True)
    write_whole(src / COUNTS, json.dumps(counts, indent=2, sort_keys=True))
    (stage / PLAN).unlink()
    shutil.rmtree(stage, ignore_errors=True)


def read_to(
    plan: list[dict[str, str]], left: list[dict[str, str]], since: date
) -> date | None:  # fmt: skip
    """The last day up to which an extended source has been read from `since` on: the last one of
    its plan, or the day before the first one that failed. None when the days cannot be told."""
    found = windows([*plan, *left])
    if isinstance(found, str) or not found:
        return None
    last: dict[tuple[tuple[str, str], ...], date] = {}
    for w in found[: len(plan)]:
        last[w.rest] = max(w.last, last.get(w.rest, w.last))
    return min(
        [*last.values(), *(w.first - ONE_DAY for w in found[len(plan) :] if w.last >= since)]
    )


def _tables(src: Path) -> list[str]:
    return sorted(d.name for d in src.glob("[!_]*/"))


def _marker_rows(src: Path, i: int) -> int:
    counts = json.loads((src / "_parts" / f"{i:05d}.json").read_text())["counts"]
    return sum(n for t, n in counts.items() if t in FACT_TABLES and t != "data_issue")


def _rows(src: Path, parts: Iterable[int]) -> int:
    return sum(_marker_rows(src, i) for i in parts)


def _documents(src: Path, i: int) -> int:
    """A finished part's documents. A judgment fills some ten tables; what counts is how many
    there are of the thing itself."""
    counts = json.loads((src / "_parts" / f"{i:05d}.json").read_text())["counts"]
    return max((counts.get(t, 0) for t in ("instrument", "judgment", "court_case")), default=0) or (
        _marker_rows(src, i))  # fmt: skip


def _expected(src: Path, found: list[Window], finished: int, wanted: list[int]) -> float:
    """The documents these new partitions usually have, going by the newest finished ones (some
    plans list the newest first); for single days by those of the same weekday."""
    newest = sorted(range(finished), key=lambda i: found[i].last)[-LOOK_BACK:]
    if not newest:
        return 0.0
    by_day: dict[int | None, list[int]] = defaultdict(list)
    for i in newest:
        n = _documents(src, i)
        by_day[None].append(n)
        if found[i].first == found[i].last:
            by_day[found[i].last.weekday()].append(n)
    total = 0.0
    for w in (found[i] for i in wanted):
        alike = by_day.get(w.last.weekday() if w.first == w.last else None) or by_day[None]
        total += sum(alike) / len(alike)
    return total


def _read_again(aside: Path) -> list[tuple[int, int]]:
    """(its number in the second reading, its number in the source) of each part read again."""
    if not (aside / "_of.json").exists():
        return []
    of: list[int] = json.loads((aside / "_of.json").read_text())
    return [(n, i) for n, i in enumerate(of) if (aside / "_parts" / f"{n:05d}.json").exists()]


# The second reading -------------------------------------------------------------------------------


def compare(src: Path, aside: Path, at: str) -> dict[str, Any] | None:
    """Compare the second reading with the stored parts it read again, and set the difference
    aside under src/_reread. A part that could not be read again is not compared, and counted
    (`not_read`). None when no second reading was asked for."""
    if not (aside / "_of.json").exists():
        return None
    pairs = _read_again(aside)
    asked = json.loads((aside / PLAN).read_text())
    not_read = len(asked) - len(pairs)
    if not_read:
        print(f"{src.name}: {not_read} of {len(asked)} finished partitions could not be read a "
              "second time and were not compared", flush=True)  # fmt: skip
    if not pairs:
        return {"at": at, "partitions": [], "tables": {}, "not_read": not_read}
    numbers = [i for _, i in pairs]
    plan = [asked[n] for n, _ in pairs]
    tables = sorted(t for t in {*_tables(src), *_tables(aside)}
                    if t in FACT_TABLES and t != "data_issue")  # fmt: skip
    con = duckdb.connect()
    report: dict[str, Any] = {}
    try:
        for table in tables:
            key = ["source_id", *FACT_TABLES[table].domain_key]
            ours = _read(con, "was", [p for i in numbers for p in _files(src, table, i)], key)
            theirs = _read(
                con, "again", [p for n, _ in pairs for p in _files(aside, table, n)], key
            )
            if not ours and not theirs:
                continue
            on = " AND ".join(f"w.{c} IS NOT DISTINCT FROM a.{c}" for c in key)
            differ = f"SELECT a.* FROM again a WHERE NOT EXISTS (SELECT 1 FROM was w WHERE {on}"  # noqa: S608
            added = _count(con, f"{differ})")
            same = _same_facts(con, table)
            changed = _count(con, f"{differ} AND {same})") - added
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
                        f"AND {same}) ORDER BY ALL")  # fmt: skip
        found = _fingerprint(con, report)
        result = {"at": at, "partitions": plan, "tables": report, "digest": found,
                  "not_read": not_read}  # fmt: skip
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


def _same_facts(con: duckdb.DuckDBPyConnection, table: str) -> str:
    """The condition that two readings of a record say the same. fact_hash alone does not tell:
    it covers the table's columns, so once a table gains one, every row stored before has another
    (Dauphin's and Westchester's judgment_lien_filing, 2026-12-30). A column only one reading
    has must be empty there."""
    skip = {*LOADER_COLUMNS, *PROVENANCE_COLUMNS, *FACT_TABLES[table].unhashed,
            *FACT_TABLES[table].domain_key}  # fmt: skip
    was, again = ({str(r[0]) for r in con.execute(f"DESCRIBE {v}").fetchall()} - skip
                  for v in ("was", "again"))  # fmt: skip
    facts = [f"w.{c}::VARCHAR IS NOT DISTINCT FROM a.{c}::VARCHAR" for c in sorted(was & again)]
    facts += [f"w.{c} IS NULL" for c in sorted(was - again)]
    facts += [f"a.{c} IS NULL" for c in sorted(again - was)]
    return f"(w.fact_hash = a.fact_hash OR ({' AND '.join(facts) or 'true'}))"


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
