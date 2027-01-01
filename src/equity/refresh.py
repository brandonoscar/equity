"""Recurring refreshes of loaded sources, with a dated snapshot of each refresh.

    uv run python -m equity.refresh due --limit 8        # sources whose refresh is due
    uv run python -m equity.refresh gate <ids...>        # of those, the ones that changed
    uv run python -m equity.refresh pull <ids...>        # what polled feeds are compared with
    uv run python -m equity.refresh start <ids...>       # reset them so `lake run` rebuilds
    uv run python -m equity.lake run --only <ids...>
    uv run python -m equity.refresh finish <ids...>      # record the refresh and snapshot
    uv run python -m equity.refresh listings             # sale-listing history from snapshots

Cadence and mode per source come from config/refresh.yaml. `start` prepares a source:
  rebuild / listing  the partition plan is made again from the adapter (keeping any extra
                     parameters every old partition shared, e.g. a doc-code filter) and every
                     finished part is cleared;
  append             a new poll partition is added to the plan; finished parts stay, and the
                     build drops rows already stored (equity.lake.drop_known), read from the
                     small key files `pull` downloads (equity.poll_index), not every old part;
  extend             (switched off) a finished recorder or court index: the days since its last
                     read are added to the plan, finished parts stay, and the newest finished
                     days are read a second time to a version set aside (equity.extend).
                     Once on, for the sources refresh.yaml lists under `first` alone.
A source that cannot be prepared is logged and skipped; `finish` does not record it.
Until `finish` accepts the new build, `lake_sync push` stores nothing of it and storage keeps the
last good one (lake_sync.UNACCEPTED). `finish` refuses a build that did not complete, whose main
table (or any other of 50 rows or more) came back empty, or (rebuild mode) with fewer than half
its rows; see `refusal`. It also refuses one in which a column that was filled came back
blank or mostly blank (equity.quality.fill), or whose files do not hold the rows it counted. A
column the source stopped publishing for good is accepted by naming it in refresh.yaml under
`may_blank`, as "<source id>:<table>.<column>" (patterns allowed). A refused source is tried
again after a growing wait (retry_at), and _refresh_failed.json counts the tries.
`finish` writes, for a source whose build completed:
  _refreshed.json              when and how it was last refreshed, with the counts before
                               ("previous") and how full each column is ("filled"); synced with
                               the state, read by health_history
  _snapshots/<date>.json       row counts per table that day: the source's history
  _snapshots/<date>/<t>.parquet  listing mode only: the listing table as it stood that day
  _snapshots/<date>/tax_balance.parquet  other delinquent-tax and tax-lien sources: each open
                               listing's amount that day (equity.tax_balances)
  _snapshots/<date>/business_role.parquet + role_party.parquet  business registries: the
                               roles and their holders that day; the registry's
                               role_history.parquet is then rewritten (equity.registry_history)
`gate` (equity.change_gate) reads each due source's published edit marker first: a source
whose markers all equal those of its last build (made within REBUILD_AT_LEAST, 28 days) is
not rebuilt but carried: the refresh is
recorded with the counts unchanged ("unchanged": true, the markers in "change_check") and, in
listing mode, the latest earlier listing copy becomes that day's copy ("listing_copied_from"),
so rows keep the date of the build they were read in. It prints the ids that must be built.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import shutil
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb

from equity import change_gate, extend, poll_index, site_lease, tax_balances
from equity.config import _load
from equity.lake_sync import (
    ADDS,
    BASE,
    DEFAULT_URL,
    FAILED,
    PULLED,
    START_FAILED,
    STOPPED,
    UNACCEPTED,
    Store,
    pull_parts,
    write_whole,
)
from equity.paused import paused
from equity.quality import fill
from equity.quality.footers import StoredTail, Tail
from equity.schema.catalog import FACT_TABLES

LAKE = Path("data") / "lake"
DERIVED = Path("data") / "derived"
MODES = ("rebuild", "listing", "append", extend.MODE)
CATCH_UP = timedelta(hours=24)  # until a source that still has days to add is due again
ONLY_ADD = ("append", extend.MODE)  # the finished parts stay as they are
REFRESHED = "_refreshed.json"
BEFORE = "_before_refresh.json"  # counts as they stood when the refresh started
SNAPSHOTS = "_snapshots"
# The change gate carries an unchanged source at most this long after its last full build.
REBUILD_AT_LEAST = timedelta(days=28)
# A rebuilt source's main table may fall to this share of its rows, not lower (from MIN_ROWS up).
KEEP_SHARE = 0.5
MIN_ROWS = 50
# A sale list can truly be empty. It is believed once it has come back empty this many times in a
# row over at least this long; its dated copies are kept whatever happens.
EMPTY_TRIES = 3
EMPTY_FOR = timedelta(hours=48)
# A part read from one named file (or one year of a list) that had this many rows must not come
# back with none: the totals of a many-file list hide it. Parts cut by site, date window or row
# range can truly empty, so they are not checked.
FILE_KEYS = ("file", "url", "year")
FILE_ROWS = 5
FIRST_RETRY = timedelta(hours=5)  # then doubled each time, up to the source's own cadence


@dataclass(frozen=True)
class Rule:
    match: tuple[str, ...]
    exclude: tuple[str, ...]
    every: timedelta
    mode: str
    listing_table: str | None = None
    max_new: int = 0  # extend: partitions added in one run at most
    reread_days: int = 0  # extend: how far back the finished days are read a second time

    def covers(self, source_id: str) -> bool:
        return any(fnmatch.fnmatchcase(source_id, p) for p in self.match) and not any(
            fnmatch.fnmatchcase(source_id, p) for p in self.exclude
        )


def rules(config_dir: Path | None = None, trial: bool = False) -> list[Rule]:
    """The refresh rules, first match first. Those of `extend` count once it is switched on, for
    its `first` sources alone, or with `trial`, for a run by hand."""
    out: list[Rule] = []
    for i, r in enumerate(_load("refresh.yaml", config_dir)["rules"]):
        mode = r.get("mode", "rebuild")
        if mode not in MODES:
            raise ValueError(f"refresh.yaml rule {i}: mode must be one of {MODES}")
        if mode == "listing" and not r.get("listing_table"):
            raise ValueError(f"refresh.yaml rule {i}: listing mode needs listing_table")
        hours = float(r["every_hours"])
        if hours <= 0:
            raise ValueError(f"refresh.yaml rule {i}: every_hours must be positive")
        out.append(Rule(tuple(r["match"]), tuple(r.get("exclude") or ()),
                        timedelta(hours=hours), mode, r.get("listing_table")))  # fmt: skip
    ext = _load("refresh.yaml", config_dir).get(extend.MODE) or {}
    # YAML reads a bare `on` as true, so `on: true` arrives as {True: True}: read for the word "on"
    # alone, the switch did nothing.
    if ext.get("on", ext.get(True)) is True or (trial and ext):
        out.append(
            Rule(
                match=tuple(ext["match"] if trial else _first(ext)),
                exclude=tuple(ext.get("exclude") or ()),
                every=timedelta(hours=float(ext["every_hours"])),
                mode=extend.MODE,
                max_new=int(ext["max_new"]),
                reread_days=int(ext["reread_days"]),
            )
        )
    return out


ALL = "all"  # extend: `first: {sources: all}` adds days to every index it covers


def _first(ext: Mapping[str, Any]) -> list[str]:
    """The sources `extend` starts with: source ids it covers, or its own patterns for `all`. No
    list, or an empty one, is no source: a line lost in an edit must not mean every index."""
    sources = (ext.get("first") or {}).get("sources") or []
    if sources == ALL:
        return [str(p) for p in ext["match"]]
    for sid in (out := [str(s) for s in sources]):
        covered = any(fnmatch.fnmatchcase(sid, p) for p in ext["match"])
        if set(sid) & set("*?[") or not covered or sid in (ext.get("exclude") or ()):
            raise ValueError(f"refresh.yaml extend: first names {sid}: source ids it covers, "
                             f"or {ALL!r}")  # fmt: skip
    return out


def places(config_dir: Path | None = None) -> int:
    """How many finished indexes one run of the refresh workflow adds new days to at most."""
    ext = _load("refresh.yaml", config_dir)[extend.MODE]
    first = ext.get("first") or {}
    return int(ext["per_run"] if first.get("sources") == ALL
               else first.get("per_run") or ext["per_run"])  # fmt: skip


FIXED = "fixed"  # publisher_updates value: a closed extract the publisher does not add to


def publisher_updates(config_dir: Path | None = None) -> dict[str, float | str | None]:
    """refresh.yaml `publisher_updates`: how often the publisher adds to each listed source,
    in hours, FIXED for a closed extract, or None when no cadence is stated. Read for reports
    only; `due` never schedules from it."""
    raw = _load("refresh.yaml", config_dir).get("publisher_updates") or {}
    out: dict[str, float | str | None] = {}
    for sid, value in raw.items():
        if value is None or value == FIXED:
            out[str(sid)] = value
        elif isinstance(value, int | float) and not isinstance(value, bool) and value > 0:
            out[str(sid)] = float(value)
        else:
            raise ValueError(
                f"refresh.yaml publisher_updates {sid}: hours > 0, {FIXED!r} or null, not {value!r}"
            )
    return out


def rule_for(source_id: str, rule_list: list[Rule]) -> Rule | None:
    return next((r for r in rule_list if r.covers(source_id)), None)


def registered() -> list[str]:
    from equity.adapters.registry import REGISTRY

    return sorted({c.source_id for c in REGISTRY})


def last_refresh(src: Path) -> datetime | None:
    f = src / REFRESHED
    if not f.exists():
        return None
    return datetime.fromisoformat(json.loads(f.read_text())["at"])


def failed_try(src: Path) -> dict[str, Any] | None:
    """The record of tries since the last good build. An unreadable one counts as none: it only
    sets when to try again, and must not stop the other sources. One that only says when the
    site was busy (record_busy) is no failed try."""
    try:
        rec: dict[str, Any] = json.loads((src / FAILED).read_text())
    except (FileNotFoundError, ValueError):
        return None
    return rec if rec.get("tries") else None


def record_busy(src: Path, now: datetime) -> None:
    """Another loader was reading the site: nothing failed, but the sources that did not have
    their turn yet go first in the next run (due)."""
    if not src.is_dir():  # a feed that was never polled: it has no record to keep
        return
    at = now.astimezone(UTC).isoformat(timespec="seconds")
    write_whole(src / FAILED, json.dumps({**(failed_try(src) or {}), "busy_at": at}))


def _busy_at(src: Path) -> datetime | None:
    try:
        return datetime.fromisoformat(json.loads((src / FAILED).read_text())["busy_at"])
    except (FileNotFoundError, ValueError, KeyError):
        return None


def record_failure(
    src: Path, now: datetime, reason: str, detail: str,
    tried: list[dict[str, str]] | None = None, room: int | None = None,
) -> dict[str, Any]:  # fmt: skip
    """Count a refresh that was not accepted. `since` is when this same reason was first seen
    in a row and `same` how often; `tries` counts every failure since the last good build."""
    at = now.astimezone(UTC).isoformat(timespec="seconds")
    old = failed_try(src) or {}
    again = old.get("reason") == reason
    rec = {"at": at, "reason": reason, "detail": detail, "tries": old.get("tries", 0) + 1,
           "since": old["since"] if again else at,
           "same": old["same"] + 1 if again else 1}  # fmt: skip
    # For equity.extend: days asked for in vain, and how many days to ask for at most.
    if tried := old.get("tried") if tried is None else tried:
        rec["tried"] = tried
    if room:
        rec["room"] = room
    write_whole(src / FAILED, json.dumps(rec, sort_keys=True))
    return rec


def retry_at(rec: dict[str, Any], rule: Rule) -> datetime:
    doublings: int = min(rec["tries"] - 1, 10)
    return datetime.fromisoformat(rec["at"]) + min(FIRST_RETRY * (1 << doublings), rule.every)


def held(config_dir: Path | None = None) -> frozenset[str]:
    """refresh.yaml `held`: sources the schedule leaves alone until the owner says otherwise."""
    return frozenset(str(s) for s in _load("refresh.yaml", config_dir).get("held") or [])


def may_shrink(source_id: str, config_dir: Path | None = None) -> bool:
    """refresh.yaml `may_shrink`: sources whose smaller or empty rebuild the owner accepts."""
    patterns = _load("refresh.yaml", config_dir).get("may_shrink") or []
    return any(fnmatch.fnmatchcase(source_id, str(p)) for p in patterns)


def refusal(
    source_id: str, rule: Rule, before: dict[str, int], after: dict[str, int]
) -> tuple[str, str] | None:
    """(reason, detail) when a completed rebuild must not replace the last good one: its main
    table (the listing table, or else the fact table that had most rows) or any fact table of
    MIN_ROWS or more came back empty, or, in rebuild mode, under KEEP_SHARE of its rows. A poll
    only adds rows, so it is never refused; nor is a listing that shrinks (sales are held and
    drop off)."""
    facts = {t: n for t, n in before.items() if t in FACT_TABLES and t != "data_issue" and n}
    if rule.mode in ONLY_ADD or not facts:
        return None
    order = sorted(facts, key=lambda t: (t != rule.listing_table, -facts[t], t))
    checked = [t for t in order if t == order[0] or facts[t] >= MIN_ROWS]
    empty = [t for t in checked if not after.get(t)]
    shrank = [t for t in checked if rule.mode == "rebuild" and facts[t] >= MIN_ROWS
              and after.get(t, 0) < facts[t] * KEEP_SHARE]  # fmt: skip
    bad = empty or shrank
    if not bad or may_shrink(source_id):
        return None
    detail = f"{bad[0]}: {facts[bad[0]]:,} -> {after.get(bad[0], 0):,} rows"
    return "empty" if empty else "shrank", detail


def file_rows(src: Path) -> dict[str, dict[str, int]]:
    """Rows per fact table of each part read from one named file, by the part's parameters."""
    out: dict[str, dict[str, int]] = {}
    plan_path = src / "_plan.json"
    for i, params in enumerate(json.loads(plan_path.read_text()) if plan_path.exists() else []):
        marker = src / "_parts" / f"{i:05d}.json"
        if not any(k in params for k in FILE_KEYS) or not marker.exists():
            continue
        counts = json.loads(marker.read_text()).get("counts") or {}
        facts = {t: n for t, n in counts.items() if t in FACT_TABLES and t != "data_issue" and n}
        out[json.dumps(params, sort_keys=True)] = facts
    return out


def emptied(
    source_id: str, rule: Rule, before: dict[str, dict[str, int]], after: dict[str, dict[str, int]]
) -> tuple[str, str] | None:
    """(reason, detail) when a file that gave FILE_ROWS rows or more in the last good build gave
    none in this one: the publisher put a blank file in its place, or what came was not the file.
    A file no longer in the plan is not judged here."""
    if rule.mode in ONLY_ADD or may_shrink(source_id):
        return None
    gone = [(p, max(n.values())) for p, n in sorted(before.items())
            if n and max(n.values()) >= FILE_ROWS and p in after and not after[p]]  # fmt: skip
    if not gone:
        return None
    more = f" and {len(gone) - 3} more" if len(gone) > 3 else ""
    return "file emptied", "; ".join(f"{p}: {n:,} -> 0 rows" for p, n in gone[:3]) + more


def may_blank(source_id: str, column: fill.Lost, config_dir: Path | None = None) -> bool:
    """refresh.yaml `may_blank`: "<source id>:<table>.<column>" patterns the owner accepts blank."""
    name = f"{source_id}:{column.table}.{column.column}"
    patterns = _load("refresh.yaml", config_dir).get("may_blank") or []
    return any(fnmatch.fnmatchcase(name, str(p)) for p in patterns)


def last_fill(src: Path, counts: dict[str, int], tail: Tail | None) -> fill.Profile | None:
    """How full the columns of the last good build are: as its refresh recorded them, else read
    from its files here, else from storage (`tail`). None when there is nothing to read."""
    if (src / REFRESHED).exists():
        rec = json.loads((src / REFRESHED).read_text())
        if rec.get("filled") and rec.get("counts") == counts:  # else rebuilt since, by hand
            found: fill.Profile = rec["filled"]
            return found
    try:
        return fill.of_build(src, counts)
    except fill.DamagedBuild:
        return fill.of_stored(src, tail) if tail is not None else None


def due(
    lake: Path, now: datetime, rule_list: list[Rule], source_ids: list[str] | None = None
) -> list[str]:
    """Sources whose refresh is due, never-refreshed first, then oldest refresh first.
    A rebuild/listing source that has not finished its first load is left to `lake run`;
    a polled feed is due from the start (its first poll is its first load), unless the hosted
    loader is loading it (lake.hosted_sources): two loaders of one source at once each find the
    other's parts in storage, and the push is refused. A source whose last
    try was refused waits until retry_at and is ordered by that try, so one that can never
    finish does not take a place in every run."""
    from equity.lake import hosted_sources

    hosted = hosted_sources()
    found: list[tuple[datetime, str]] = []
    floor = datetime.min.replace(tzinfo=UTC)
    for sid in source_ids if source_ids is not None else registered():
        rule = rule_for(sid, rule_list)
        if rule is None:
            continue
        if rule.mode == "append" and sid in hosted and not (lake / sid / "_counts.json").exists():
            continue
        src = lake / sid
        built = (src / "_counts.json").exists()
        if rule.mode == extend.MODE and (src / STOPPED).exists():
            continue  # its site refused the loader: not asked again until the owner says so
        if rule.mode != "append" and not built and not _is_extending(rule, src):
            continue
        last = last_refresh(src)
        every = min(rule.every, CATCH_UP) if _days_left(src) else rule.every
        if last is None or now - last >= every or (rule.mode == "append" and not built):
            if rule.mode != "append" and (rec := failed_try(src)) is not None:
                if now < retry_at(rec, rule):
                    continue
                last = max(last or floor, datetime.fromisoformat(rec["at"]))
            last = max(last or floor, _busy_at(src) or floor)
            found.append((last or floor, sid))
    return [sid for _, sid in sorted(found)]


def _days_left(src: Path) -> bool:
    """Whether the last run added some new days and did not come to others. A day it asked for in
    vain, or that the index had not come to, is asked for with the next week's, not every day."""
    rec = json.loads((src / REFRESHED).read_text()) if (src / REFRESHED).exists() else {}
    wait = [*(rec.get("tried") or []), *(rec.get("early") or [])]
    return rec.get("mode") == extend.MODE and any(p not in wait for p in rec.get("left") or [])


def _is_extending(rule: Rule, src: Path) -> bool:
    return rule.mode == extend.MODE and extend.is_extending(src) is not None


def lanes(lake: Path, source_ids: list[str]) -> tuple[list[str], list[str]]:
    """The sources to build, as (first, retry): those whose last try did not finish go in the
    second lane. `lake run` orders by source kind, not by how a source behaves, and builds a
    few at a time, so four lists that never finish once held every slot for the whole run
    (2026-12-26 and 27: 2, 1 and 0 of about 300 sources refreshed). The workflow builds the
    first lane, then gives what time is left to the second. A court feed is always in the first:
    in the second it could wait for a list that takes all the time there is."""
    from equity.lake import is_court_feed

    tries = {s: failed_try(lake / s) or {} for s in source_ids}
    slow = {s for s, rec in tries.items() if not is_court_feed(s)
            and (rec.get("reason") == "build not finished" or _days_left(lake / s))}  # fmt: skip
    return [s for s in source_ids if s not in slow], [s for s in source_ids if s in slow]


def _clear_parts(src: Path) -> None:
    for marker in (src / "_parts").glob("*.json"):
        marker.unlink()
    for table_dir in src.iterdir():
        if table_dir.is_dir() and not table_dir.name.startswith("_"):
            shutil.rmtree(table_dir)
    for name in ("_counts.json", "_offloaded", PULLED):
        (src / name).unlink(missing_ok=True)


def shared_extra(old: list[dict[str, str]], fresh: list[dict[str, str]]) -> dict[str, str]:
    """Parameters every old partition carried that the adapter's own plan never sets: a
    subset filter written by `lake plan --set`, kept across a re-plan."""
    if not old:
        return {}
    own = {k for p in fresh for k in p}
    common = {k: v for k, v in old[0].items() if k not in own}
    return {k: v for k, v in common.items() if all(p.get(k) == v for p in old[1:])}


def start(source_id: str, lake: Path, now: datetime, rule: Rule, tail: Tail | None = None) -> str:
    """Prepare one source for its refresh build. Returns what was done. `tail` reads the ends of
    stored files: without it, a build that is only in storage is not compared column by column."""
    src = lake / source_id
    plan_path = src / "_plan.json"
    built = (src / "_counts.json").exists()
    if built and not (src / BEFORE).exists():  # what finish() compares the new counts with
        last = last_refresh(src)
        counts = json.loads((src / "_counts.json").read_text())
        write_whole(src / BEFORE, json.dumps({
            "at": last.isoformat() if last else None, "counts": counts,
            "filled": last_fill(src, counts, tail) if rule.mode not in ONLY_ADD else None,
            "files": file_rows(src) if rule.mode not in ONLY_ADD else {},
        }, sort_keys=True))  # fmt: skip
    if rule.mode == "append":
        if not plan_path.exists():
            return "first poll"  # build writes the adapter's plan
        if poll_index.missing(src):
            raise RuntimeError(
                f"{source_id}: stored parts are not local; pull them first "
                "(equity.refresh pull) so the new poll can drop rows already kept"
            )
        if not built:
            return "poll pending"
        write_whole(src / UNACCEPTED, ADDS)
        plan = json.loads(plan_path.read_text())
        plan.append({"poll": now.astimezone(UTC).isoformat(timespec="seconds")})
        plan_path.write_text(json.dumps(plan, indent=1))
        (src / "_counts.json").unlink()
        return f"poll {len(plan) - 1} added"
    if not built:
        return "new days pending" if _is_extending(rule, src) else "not built yet"
    from equity.adapters.registry import by_source_id
    from equity.ingest import partitions

    if rule.mode == extend.MODE:
        if (src / STOPPED).exists():
            raise RuntimeError(
                "its site refused the loader; not asked again until the owner says so"
            )
        if (src / UNACCEPTED).exists() and extend.is_extending(src) is None:
            raise RuntimeError("a rebuild made here was never accepted: finish it, or start afresh")
        base = json.loads((src / BASE).read_text()) if (src / BASE).exists() else {}
        kept = json.loads((src / REFRESHED).read_text()) if (src / REFRESHED).exists() else {}
        if kept.get("mode", extend.MODE) != extend.MODE and kept["at"] != base.get("refreshed"):
            raise RuntimeError("a rebuild made here is not stored yet: push it first")
        adapter = by_source_id(source_id)()
        for kind in ("single_store", "append_polls", "rolling_plan"):
            if getattr(adapter, kind, False):
                raise RuntimeError(f"cannot be kept up to date by adding days: {kind}")
        return extend.start(source_id, lake, list(partitions(adapter)), now, rule.max_new,
                            rule.reread_days)  # fmt: skip

    old = json.loads(plan_path.read_text()) if plan_path.exists() else []
    fresh = list(partitions(by_source_id(source_id)()))
    extra = shared_extra(old, fresh)
    write_whole(src / UNACCEPTED, rule.mode)
    _clear_parts(src)
    plan_path.write_text(json.dumps([{**p, **extra} for p in fresh], indent=1))
    return f"re-planned {len(fresh)} partitions"


def blanked(source_id: str, before: dict[str, Any], after: fill.Profile) -> tuple[str, str] | None:
    """(reason, detail) when the new build lost columns the last good one (BEFORE) filled."""
    if not before.get("filled"):
        print(f"::warning::{source_id}: no record of how full the last build was: a column that "
              "went blank in this one would not be noticed")  # fmt: skip
        return None
    gone = [x for x in fill.lost(before["filled"], after, before["counts"])
            if not may_blank(source_id, x)]  # fmt: skip
    if not gone:
        return None
    more = f" and {len(gone) - 3} more" if len(gone) > 3 else ""
    return "blank", "; ".join(str(x) for x in gone[:3]) + more


def _listing_tables(listing_table: str) -> list[str]:
    return (
        [listing_table, "instrument_parcel"] if listing_table == "instrument" else [listing_table]
    )


def snapshot_table(src: Path, table: str, dest: Path) -> None:
    """Copy one table of a list as it stands to one file. A table with no files (an empty list,
    or a list with no parcel links) gives a file with no rows and only the two link columns."""
    files = sorted((src / table).glob("*.parquet"))
    dest.parent.mkdir(parents=True, exist_ok=True)
    paths = ", ".join(f"'{p.as_posix()}'" for p in files)
    query = (f"SELECT * FROM read_parquet([{paths}], union_by_name = true)" if files  # noqa: S608
             else "SELECT NULL::VARCHAR AS instrument_uid, NULL::VARCHAR AS parcel_uid "
             "WHERE false")  # fmt: skip
    duckdb.connect().execute(
        f"COPY ({query}) TO '{dest.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)"
    )


def finish(source_id: str, lake: Path, now: datetime, rule: Rule) -> dict[str, Any] | None:
    """Record a completed refresh build. None when it is not accepted: the build has not
    finished, or `refusal` holds (why is in _refresh_failed.json)."""
    src = lake / source_id
    counts_path = src / "_counts.json"
    if (src / START_FAILED).exists():
        record_failure(src, now, "not started", (src / START_FAILED).read_text().strip())
        return None
    note = site_lease.busy_note(lake, source_id)
    busy = note.exists()
    note.unlink(missing_ok=True)  # it says how this run went, not the next one on this machine
    reread: dict[str, Any] | None = None
    settled: extend.Settled | None = None
    if (
        rule.mode == extend.MODE
        and (settled := extend.settle(src, extend.today_in(source_id, now))) is not None
    ):
        if settled.refused is not None:
            # Another loader has the site: days that were not read say nothing about it. Days that
            # were read and have no document do.
            if busy and settled.refused[0] == "build not finished":
                record_busy(src, now)
            elif settled.began:  # else it had no turn, and has the first one in the next run
                record_failure(src, now, *settled.refused, settled.tried, settled.room)
            (src / BEFORE).unlink(missing_ok=True)  # the source is as it was: nothing to compare
            return None
        reread = extend.compare(src, extend.reread_folder(lake, source_id),
                                now.astimezone(UTC).strftime("%Y-%m-%dT%H%M%SZ"))  # fmt: skip
    idle = extend.nothing_new(lake, source_id)
    if (rule.mode == extend.MODE and settled is None and counts_path.exists()
            and not (src / UNACCEPTED).exists() and not idle.exists()):  # fmt: skip
        return None  # `finish` run a second time: what it found the first time stands
    if not counts_path.exists():
        if busy:
            record_busy(src, now)  # due again in the next run, after those that had no turn
            return None
        if (src / UNACCEPTED).exists():
            done = len(list((src / "_parts").glob("*.json")))
            planned = len(json.loads((src / "_plan.json").read_text()))
            record_failure(src, now, "build not finished", f"{done:,} of {planned:,} parts built")
        return None
    counts = json.loads(counts_path.read_text())
    filled: fill.Profile | None = None
    if rule.mode not in ONLY_ADD and (src / UNACCEPTED).exists():
        try:
            filled = fill.of_build(src, counts)
        except fill.DamagedBuild as exc:
            record_failure(src, now, "damaged", str(exc))
            return None
    if (src / BEFORE).exists():
        old_build = json.loads((src / BEFORE).read_text())
        before = old_build["counts"]
        no = refusal(source_id, rule, before, counts)
        if no is None:
            no = emptied(source_id, rule, old_build.get("files") or {}, file_rows(src))
        if no is None and filled is not None:
            no = blanked(source_id, old_build, filled)
        if no is not None:
            rec = record_failure(src, now, *no)
            # An emptied file is believed only when a dated copy already holds what it said.
            copied = any((src / SNAPSHOTS).glob("*/*.parquet"))
            believed = (rule.mode == "listing" and rec["same"] >= EMPTY_TRIES
                        and (no[0] == "empty" or (no[0] == "file emptied" and copied))
                        and now - datetime.fromisoformat(rec["since"]) >= EMPTY_FOR)  # fmt: skip
            if not believed:
                return None
    if rule.mode == "append":
        (src / UNACCEPTED).unlink(missing_ok=True)  # a finished poll only adds rows: store it
        poll_index.update(src)
    day = now.astimezone(UTC).date().isoformat()
    record: dict[str, Any] = {
        "at": now.astimezone(UTC).isoformat(timespec="seconds"), "mode": rule.mode,
        "parts": len(list((src / "_parts").glob("*.json"))), "counts": counts}  # fmt: skip
    if filled is not None:
        record["filled"] = filled
    if reread is not None:
        record["reread"] = {t: {k: n for k, n in found.items() if k != "gone_keys"}
                            for t, found in reread["tables"].items()}  # fmt: skip
        if reread["not_read"]:
            record["reread"]["not_read"] = reread["not_read"]
    if settled is not None and settled.left:
        record["left"] = settled.left  # source_dates: read only up to the day before these
        if settled.tried:
            record["tried"] = settled.tried
        if settled.early:
            record["early"] = settled.early
    if (src / BEFORE).exists():
        was = json.loads((src / BEFORE).read_text())
        record["previous"] = {"at": was.get("at"), "counts": was["counts"]}
    elif (src / REFRESHED).exists():
        old = json.loads((src / REFRESHED).read_text())
        record["previous"] = {"at": old.get("at"), "counts": old.get("counts", {})}
    check = change_gate.promote(src)  # the markers this build was made from, if read
    if check is not None:
        record["change_check"] = check
    snaps = src / SNAPSHOTS
    snaps.mkdir(parents=True, exist_ok=True)
    (snaps / f"{day}.json").write_text(json.dumps(record, indent=1, sort_keys=True))
    if rule.mode == "listing" and rule.listing_table:
        for table in _listing_tables(rule.listing_table):
            snapshot_table(src, table, snaps / day / f"{table}.parquet")
    elif source_id in tax_balances.tax_sources():  # amounts per snapshot (equity.tax_balances)
        tax_balances.snapshot(src, day)
    else:
        from equity import registry_history

        if source_id in registry_history.registry_sources():  # roles per snapshot
            registry_history.snapshot(src, day)
            registry_history.write_lake(src)
    (src / REFRESHED).write_text(json.dumps(record, indent=1, sort_keys=True))
    for name in (BEFORE, FAILED, UNACCEPTED):
        (src / name).unlink(missing_ok=True)
    idle.unlink(missing_ok=True)
    return record


def carry(
    source_id: str, lake: Path, now: datetime, rule: Rule, check: dict[str, Any]
) -> dict[str, Any] | None:
    """Record a due refresh of a source whose published markers have not moved since its last
    build, without rebuilding it. None when it cannot be carried and must be built: never
    built here, or a listing with no earlier listing copy on this machine to carry forward."""
    src = lake / source_id
    counts_path = src / "_counts.json"
    if not counts_path.exists():
        return None
    day = now.astimezone(UTC).date().isoformat()
    snaps = src / SNAPSHOTS
    copied_from: str | None = None
    if rule.mode == "listing" and rule.listing_table and not (snaps / day).is_dir():
        tables = _listing_tables(rule.listing_table)
        earlier = sorted(d for d in snaps.iterdir() if d.is_dir() and d.name < day
                         and all((d / f"{t}.parquet").exists() for t in tables)
                         ) if snaps.is_dir() else []  # fmt: skip
        if not earlier:
            return None
        copied_from = earlier[-1].name
        (snaps / day).mkdir(parents=True)
        for t in tables:
            shutil.copy2(earlier[-1] / f"{t}.parquet", snaps / day / f"{t}.parquet")
    record: dict[str, Any] = {
        "at": now.astimezone(UTC).isoformat(timespec="seconds"), "mode": rule.mode,
        "parts": len(list((src / "_parts").glob("*.json"))),
        "counts": json.loads(counts_path.read_text()), "unchanged": True,
        "change_check": check}  # fmt: skip
    if copied_from:
        record["listing_copied_from"] = copied_from
    if (src / REFRESHED).exists():
        old = json.loads((src / REFRESHED).read_text())
        record["previous"] = {"at": old.get("at"), "counts": old.get("counts", {})}
        if old.get("filled") and old.get("counts") == record["counts"]:
            record["filled"] = old["filled"]
        # What was not read then, and is not now.
        record |= {k: old[k] for k in ("left", "tried", "early") if old.get(k)}
    snaps.mkdir(parents=True, exist_ok=True)
    (snaps / f"{day}.json").write_text(json.dumps(record, indent=1, sort_keys=True))
    (src / REFRESHED).write_text(json.dumps(record, indent=1, sort_keys=True))
    (src / FAILED).unlink(missing_ok=True)
    return record  # _change_marker.json keeps the last build's markers and read time


def gate(
    source_ids: list[str], lake: Path, now: datetime, rule_list: list[Rule],
    fetch: change_gate.Fetch, log: Any = print,
) -> list[str]:  # fmt: skip
    """The due sources that must be built, in order: every one without published markers,
    with a marker that moved or could not be read, or that cannot be carried. The others are
    carried (recorded as refreshed and unchanged). Logs one line per source."""
    build: list[str] = []
    for sid in source_ids:
        rule = rule_for(sid, rule_list)
        if rule is None:
            log(f"{sid}: no refresh rule")
            continue
        src = lake / sid
        decision = change_gate.decide(sid, change_gate.targets_for(sid), src, fetch, now,
                                      REBUILD_AT_LEAST)  # fmt: skip
        if not decision.build:
            if carry(sid, lake, now, rule, decision.record(now)) is not None:
                log(f"{sid}: unchanged, carried")
                continue
            log(f"{sid}: unchanged but cannot be carried here: build")
        else:
            log(f"{sid}: {decision.reason}: build")
        if decision.markers:
            change_gate.write_pending(src, decision, now)
        build.append(sid)
    return build


def metadata_fetch() -> change_gate.Fetch:
    """One polite client for every marker read in a run (robots.txt read once per host)."""
    from equity.adapters.arcgis import get_json
    from equity.adapters.http import PoliteClient

    client = PoliteClient(min_interval_s=1.0, timeout_s=60.0)
    return lambda url, params: get_json(client, url, params)


# One row per listing per snapshot day, whatever table the source lists in.
LISTING_SELECT = {
    "instrument": """
        SELECT i.source_id, i.instrument_uid AS listing_key, min(p.parcel_uid) AS parcel_uid,
               i.recorded_on AS listed_date, i.principal_amount AS amount,
               i.doc_type_raw AS status
        FROM read_parquet('{dir}/instrument.parquet') i
        LEFT JOIN read_parquet('{dir}/instrument_parcel.parquet') p USING (instrument_uid)
        WHERE i.superseded_at IS NULL GROUP BY ALL""",
    "tax_delinquency_snapshot": """
        SELECT source_id, parcel_uid || '|' || certificate_no AS listing_key, parcel_uid,
               observed_on AS listed_date, CAST(NULL AS DECIMAL(14,2)) AS amount,
               status_raw AS status
        FROM read_parquet('{dir}/tax_delinquency_snapshot.parquet')
        WHERE superseded_at IS NULL""",
}

HISTORY_SQL = """
WITH s AS (SELECT * FROM sale_listing_snapshot),
latest AS (SELECT source_id, max(snapshot_date) AS d FROM snapshot_day GROUP BY 1)
SELECT s.source_id, s.listing_key, any_value(s.parcel_uid) AS parcel_uid,
       min(s.snapshot_date) AS first_seen, max(s.snapshot_date) AS last_seen,
       count(*) AS days_seen, max(s.snapshot_date) = any_value(l.d) AS on_latest,
       arg_max(s.amount, s.snapshot_date) AS latest_amount,
       arg_max(s.status, s.snapshot_date) AS latest_status,
       count(DISTINCT coalesce(CAST(s.amount AS VARCHAR), '') || '|'
             || coalesce(s.status, '')) - 1 AS changes
FROM s JOIN latest l USING (source_id)
GROUP BY s.source_id, s.listing_key
ORDER BY s.source_id, s.listing_key
"""


def listings(lake: Path, rule_list: list[Rule], out: Path) -> dict[str, Any]:
    """Union every listing snapshot into sale_listing_snapshot (one row per listing per day)
    and sale_listing_history (first/last seen, on the latest list, changes), and count, per
    source, what appeared and dropped between its last two snapshot days. A day whose list was
    empty has no rows but is still a day: everything listed before it has dropped."""
    con = duckdb.connect()
    con.execute("CREATE TABLE snapshot_day (source_id VARCHAR, snapshot_date DATE)")
    con.execute("CREATE TABLE sale_listing_snapshot (snapshot_date DATE, source_id VARCHAR, "
                "listing_key VARCHAR, parcel_uid VARCHAR, listed_date DATE, "
                "amount DECIMAL(14,2), status VARCHAR)")  # fmt: skip
    days: list[list[str]] = []
    parts: list[str] = []
    for src in sorted(p for p in lake.iterdir() if (p / SNAPSHOTS).is_dir()):
        rule = rule_for(src.name, rule_list)
        if rule is None or rule.mode != "listing" or rule.listing_table not in LISTING_SELECT:
            continue
        for day_dir in sorted(d for d in (src / SNAPSHOTS).iterdir() if d.is_dir()):
            file = day_dir / f"{rule.listing_table}.parquet"
            if not file.exists():
                continue
            days.append([src.name, day_dir.name])
            rows_ = con.execute("SELECT count(*) FROM read_parquet(?)", [file.as_posix()])
            if not rows_.fetchall()[0][0]:  # an empty list: its file lacks the table's columns
                continue
            sql = LISTING_SELECT[rule.listing_table].format(dir=day_dir.as_posix())
            day = day_dir.name  # a YYYY-MM-DD folder written by finish()
            parts.append(f"SELECT DATE '{day}' AS snapshot_date, * FROM ({sql})")  # noqa: S608
    if not days:
        return {"snapshots": 0}
    con.executemany("INSERT INTO snapshot_day VALUES (?, ?)", days)
    if parts:
        con.execute("INSERT INTO sale_listing_snapshot BY NAME "
                    + " UNION ALL BY NAME ".join(parts))  # fmt: skip
    con.execute(f"CREATE TABLE sale_listing_history AS {HISTORY_SQL}")
    out.mkdir(parents=True, exist_ok=True)
    for t in ("sale_listing_snapshot", "sale_listing_history"):
        con.execute(f"COPY {t} TO '{(out / t).as_posix()}.parquet' (FORMAT PARQUET)")
    by_source: dict[str, Any] = {}
    rows = con.execute("""
        WITH d AS (SELECT source_id, snapshot_date,
                          dense_rank() OVER (PARTITION BY source_id
                                             ORDER BY snapshot_date DESC) AS r
                   FROM snapshot_day),
        k AS (SELECT s.source_id, s.listing_key, bool_or(d.r = 1) AS now, bool_or(d.r = 2) AS was
              FROM sale_listing_snapshot s JOIN d USING (source_id, snapshot_date)
              WHERE d.r <= 2 GROUP BY ALL),
        n AS (SELECT s.source_id, count(*) AS listed FROM sale_listing_snapshot s
              JOIN d USING (source_id, snapshot_date) WHERE d.r = 1 GROUP BY ALL)
        SELECT d.source_id, max(d.snapshot_date), coalesce(any_value(n.listed), 0),
               CASE WHEN max(d.r) > 1  -- the first day read is not news
                    THEN count(DISTINCT k.listing_key) FILTER (WHERE k.now AND NOT k.was)
                    ELSE 0 END,
               count(DISTINCT k.listing_key) FILTER (WHERE k.was AND NOT k.now)
        FROM d LEFT JOIN k USING (source_id) LEFT JOIN n USING (source_id)
        GROUP BY d.source_id ORDER BY d.source_id""").fetchall()
    for sid, latest, listed, appeared, dropped in rows:
        by_source[sid] = {"latest": str(latest), "listed": listed, "appeared": appeared,
                          "dropped": dropped}  # fmt: skip
    row = con.execute("SELECT count(*) FROM sale_listing_snapshot").fetchone()
    summary = {"snapshots": row[0] if row else 0, "sources": by_source}
    (out / "summary.json").write_text(json.dumps(summary, indent=1, sort_keys=True))
    return summary


def pull(store: Store, lake: Path, source_ids: list[str]) -> None:
    """Download what each polled source's next poll is compared with: its key files, or every
    part for a source whose dated snapshot reads the whole table."""
    from equity.registry_history import registry_sources

    whole = (tax_balances.tax_sources() | registry_sources()) & set(source_ids)
    ready = [s for s in source_ids if s not in whole]
    for sid in sorted(whole):
        try:
            pull_parts(store, lake, [sid])
            ready.append(sid)
        except Exception as exc:  # its snapshot would be partial: leave it for the next run
            print(f"::warning::{sid}: pull failed, not polled this run: {exc}")
            if (lake / sid).is_dir():
                (lake / sid / START_FAILED).write_text(f"{exc}\n")
    poll_index.pull_polls(store, lake, ready)


def pull_tails(store: Store, lake: Path, source_ids: list[str], rule_list: list[Rule]) -> None:
    """Download the newest finished parts of each source that new days are added to."""
    for sid in source_ids:
        rule = rule_for(sid, rule_list)
        if rule is None or rule.mode != extend.MODE:
            continue
        try:
            print(f"{sid}: {extend.pull_tail(store, lake, sid, rule.reread_days)} files")
        except Exception as exc:  # its new days can still be read; its old ones are not compared
            print(f"::warning::{sid}: its newest parts were not pulled: {exc}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.refresh")
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--now", type=datetime.fromisoformat, default=None,
                    help="ISO time to act as now (default: the current UTC time)")  # fmt: skip
    ap.add_argument("--trial", action="store_true",
                    help="use the `extend` rules though they are switched off")  # fmt: skip
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("due")
    d.add_argument("--limit", type=int, default=0, help="at most this many (0: all)")
    d.add_argument("--mode", choices=MODES, help="only sources refreshed in this mode; with "
                   "rebuild also those that new days are added to, beyond the limit")  # fmt: skip
    for name in ("pull", "start", "finish"):
        sub.add_parser(name).add_argument("source_ids", nargs="+")
    g = sub.add_parser("gate", help="print the due sources that changed; carry the others")
    g.add_argument("source_ids", nargs="*")
    la = sub.add_parser("lane", help="print the sources of one build lane (see lanes())")
    la.add_argument("lane", choices=("first", "retry"))
    la.add_argument("source_ids", nargs="*")
    li = sub.add_parser("listings")
    li.add_argument("--out", type=Path, default=DERIVED / "sale_listings")
    args = ap.parse_args(argv)
    now = args.now or datetime.now(UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    rule_list = rules(trial=True) if args.trial else rules()
    if args.cmd == "due":
        skip = held() | paused().keys()
        ids = [s for s in due(args.lake, now, rule_list) if s not in skip]
        added = [s for s in ids if (r := rule_for(s, rule_list)) and r.mode == extend.MODE]
        if args.mode:
            ids = [s for s in ids if (r := rule_for(s, rule_list)) and r.mode == args.mode]
        ids = ids[: args.limit] if args.limit else ids
        if args.mode == "rebuild":  # the workflow's weekly lists; these have places of their own
            ids += added[: places()]
        print(" ".join(ids))
        return 0
    if args.cmd == "gate":
        build = gate(args.source_ids, args.lake, now, rule_list, metadata_fetch(),
                     log=lambda m: print(m, file=sys.stderr))  # fmt: skip
        print(" ".join(build))
        return 0
    if args.cmd == "lane":
        first, retry = lanes(args.lake, args.source_ids)
        print(" ".join(first if args.lane == "first" else retry))
        return 0
    if args.cmd == "listings":
        print(json.dumps(listings(args.lake, rule_list, args.out), indent=1, sort_keys=True))
        return 0
    if args.cmd == "pull":
        store = Store(base_url=os.environ.get("SUPABASE_STORAGE_URL", DEFAULT_URL),
                      key=os.environ.get("SUPABASE_SECRET_KEY") or None)  # fmt: skip
        extended = {s for s in args.source_ids
                    if (r := rule_for(s, rule_list)) and r.mode == extend.MODE}  # fmt: skip
        pull(store, args.lake, [s for s in args.source_ids if s not in extended])
        pull_tails(store, args.lake, sorted(extended), rule_list)
        return 0
    refreshed = busy = 0
    tail = StoredTail(Store(base_url=os.environ.get("SUPABASE_STORAGE_URL", DEFAULT_URL),
                            key=os.environ.get("SUPABASE_SECRET_KEY") or None))  # fmt: skip
    for sid in args.source_ids:
        if sid in paused():  # a start would clear its finished parts for a build that is refused
            print(f"{sid}: paused, left as it is")
            continue
        rule = rule_for(sid, rule_list)
        if rule is None:
            print(f"{sid}: no refresh rule", file=sys.stderr)
            continue
        failed = args.lake / sid / START_FAILED
        try:  # one source's fault is reported and must not stop the others
            if args.cmd == "start":
                if failed.exists():
                    print(f"{sid}: skipped, its stored parts could not be pulled")
                    continue
                if rule.mode == extend.MODE:  # the days it reads again are compared with these
                    pull_tails(tail.store, args.lake, [sid], rule_list)
                print(f"{sid}: {start(sid, args.lake, now, rule, tail)}")
            else:
                met = site_lease.busy_note(args.lake, sid).exists() and not failed.exists()
                rec = finish(sid, args.lake, now, rule)
                refreshed += rec is not None
                why = failed_try(args.lake / sid) if rec is None else None
                counted = why is not None and why["at"] == now.astimezone(UTC).isoformat(
                    timespec="seconds")  # fmt: skip
                if rec is None and met and not counted:
                    busy += 1
                    print(f"{sid}: another loader is reading its site, left for the next run")
                elif why:
                    print(f"::warning::{sid}: refresh not accepted, last good build kept: "
                          f"{why['reason']}: {why['detail']} (try {why['tries']})")  # fmt: skip
                else:
                    print(f"{sid}: " + ("build not finished" if rec is None else "refreshed"))
        except Exception as exc:
            if args.cmd == "start" and failed.parent.is_dir():
                failed.write_text(f"{exc}\n")
            elif args.cmd == "finish" and failed.parent.is_dir():
                record_failure(failed.parent, now, "not recorded", str(exc))
            print(f"::warning::{sid}: {args.cmd} failed: {exc}")
    # Skipping one source is fine; a run that refreshed none of them must show as failed.
    return 1 if args.cmd == "finish" and not refreshed and not busy else 0


if __name__ == "__main__":
    raise SystemExit(main())
