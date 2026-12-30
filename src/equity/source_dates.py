"""How far each source has been read: what stands behind "nothing changed".

An answer from the index covers a source only up to the day the source was last read, and never
past the day the index took it in. For each source this gives one date and one line:

    oh.example.liens: checked through 2026-12-20
    oh.example.recorder_index: not checked since 2026-11-02

The date comes from the source's stored state, never from the newest record in it (a quiet
county and a county nobody read look the same there):
  a source read day by day (each part names its day): the day before the first day still unread,
      or the last day of its plan
  a source kept up to date by adding days (equity.extend): the last day of its plan, or the day
      before the first one the site could not answer
  a source rebuilt or polled on a schedule: its last accepted refresh, or its newest poll
  anything else was loaded once: the day its first or last part was fetched, the earlier one

State is read from data/lake/<source_id>/ when it is there, else from object storage.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from equity import extend
from equity.lake_sync import BUNDLE, Store

LAKE = Path("data") / "lake"
RECORDERS = (".recorder_index", ".archive_land_records")  # a county's recorded documents
STATE_FILES = ("_plan.json", "_refreshed.json", "_counts.json")

FETCHED = "_fetched"  # added by reader(): the day a source loaded once was fetched
NO_RECORDS = "no mortgage or release records held here, so a new one would not be seen"
NO_DATE = "mortgage and release records are held, but how far they were read is not known"
# source id -> its state files by relative path (as in _state.json), {} when there is none
StateReader = Callable[[str], Mapping[str, str]]


def _fetched(
    source_id: str, state: Mapping[str, str], lake: Path, store: Store | None
) -> str | None:
    """When a source loaded once was fetched: the earlier of its first and last finished part,
    from their fetch logs (a few KB each)."""
    parts = sorted(k.removeprefix("_parts/").removesuffix(".json") for k in state
                   if k.startswith("_parts/"))  # fmt: skip
    seen = []
    for part in dict.fromkeys(parts[:1] + parts[-1:]):
        rel = f"{source_id}/fetch_log/{part}.parquet"
        try:
            path = lake / rel
            if not path.exists():
                if store is None:
                    continue
                with TemporaryDirectory() as tmp:
                    path = Path(tmp) / "f.parquet"
                    path.write_bytes(store.download(rel))
                    seen.append(_first_fetch(path))
            else:
                seen.append(_first_fetch(path))
        except (OSError, duckdb.Error):
            continue
    return min((s for s in seen if s), default=None)


def _first_fetch(path: Path) -> str | None:
    row = duckdb.connect().execute(
        "SELECT strftime(min(retrieved_at)::TIMESTAMP, '%Y-%m-%d') FROM read_parquet(?)",
        [path.as_posix()]).fetchone()  # fmt: skip
    return str(row[0]) if row and row[0] else None


def reader(lake: Path = LAKE, store: Store | None = None) -> StateReader:
    """Local state first, then `store` when one is given. A source whose state cannot be read
    has no date: the answer then says so instead of failing. Each source is read once."""

    @cache
    def read(source_id: str) -> Mapping[str, str]:
        src = lake / source_id
        if (src / "_plan.json").exists():
            state = {n: (src / n).read_text() for n in STATE_FILES if (src / n).exists()}
            state |= {f"_parts/{m.name}": "" for m in (src / "_parts").glob("*.json")}
        elif store is None:
            return {}
        else:
            try:
                state = json.loads(store.download(f"{source_id}/{BUNDLE}"))
            except (OSError, ValueError):
                return {}
        if read_through(state, date.min) is None:
            fetched = _fetched(source_id, state, lake, store)
            if fetched:
                state[FETCHED] = fetched
        return state

    return read


def stored_reader() -> StateReader:
    """What the command line uses: local state, then object storage."""
    return reader(store=Store(log=lambda _m: None))


def read_through(state: Mapping[str, str], since: date) -> date | None:
    """The last day up to which everything from `since` on has been read. None: not known."""
    plan: list[dict[str, str]] = json.loads(state.get("_plan.json") or "[]")
    done = {k.removeprefix("_parts/").removesuffix(".json") for k in state
            if k.startswith("_parts/")}  # fmt: skip
    refresh = json.loads(state.get("_refreshed.json") or "{}")
    if refresh.get("mode") == extend.MODE:  # its date is that of the run, not of the days read
        was_read = [p for i, p in enumerate(plan) if f"{i:05d}" in done]
        left = [p for p in [*plan, *(refresh.get("left") or [])] if p not in was_read]
        return extend.read_to(was_read, left, since)
    if plan and all("day" in p for p in plan):
        days = {date.fromisoformat(p["day"]): f"{i:05d}" in done for i, p in enumerate(plan)}
        unread = [d for d, read in days.items() if not read and d >= since]
        if unread:
            return min(unread) - timedelta(days=1)
        read_days = [d for d, read in days.items() if read]
        return max(read_days) if read_days else None
    seen = [datetime.fromisoformat(p["poll"]).date() for i, p in enumerate(plan)
            if "poll" in p and f"{i:05d}" in done]  # fmt: skip
    if refreshed := state.get("_refreshed.json"):
        seen.append(datetime.fromisoformat(json.loads(refreshed)["at"]).date())
    if not seen and (fetched := state.get(FETCHED)):
        seen.append(date.fromisoformat(fetched))
    return max(seen) if seen else None


@dataclass(frozen=True)
class Checked:
    source_id: str
    through: date | None
    covers: bool  # read on or after `since`

    @property
    def line(self) -> str:
        if self.through is None:
            return f"{self.source_id}: not checked since its first load (no read date on record)"
        word = "checked through" if self.covers else "not checked since"
        return f"{self.source_id}: {word} {self.through}"


def checked(
    con: duckdb.DuckDBPyConnection, source_ids: Iterable[str], since: date, read: StateReader
) -> list[Checked]:
    """One Checked per source, in id order. A source counts as checked only as far as the index
    has it: a county read yesterday is not in an index built last week."""
    indexed = {str(s): at.date() for s, at in
               con.execute("SELECT source_id, indexed_at FROM sources").fetchall()}  # fmt: skip
    out = []
    for sid in sorted(set(source_ids)):
        through = read_through(read(sid), since)
        if through is not None and sid in indexed:
            through = min(through, indexed[sid])
        out.append(Checked(sid, through, through is not None and through >= since))
    return out


@cache
def county_records() -> Mapping[str, tuple[str, ...]]:
    """County FIPS code -> the registered sources of documents recorded there."""
    from equity.adapters.registry import REGISTRY

    found: dict[str, list[str]] = {}
    for cls in REGISTRY:
        if cls.source_id.endswith(RECORDERS):
            fips = str(cls().source_row().get("jurisdiction") or "")
            found.setdefault(fips, []).append(cls.source_id)
    return {k: tuple(sorted(v)) for k, v in found.items()}


def behind(
    con: duckdb.DuckDBPyConnection, refs: Iterable[str], parcels: Iterable[str],
    counties: Callable[[], Mapping[str, tuple[str, ...]]] = county_records,
) -> tuple[list[str], list[str]]:  # fmt: skip
    """The sources an answer about these records and parcels rests on: the records' own, those
    with an owner or a document on a parcel, and the recorder index of each parcel's county.
    Also one line per county whose recorded documents have no source here to date: the index
    holds none of its mortgages or releases (recorder_counties), or holds some that no source
    of its own explains."""
    uids = sorted({str(p) for p in parcels})
    found = {r.partition(":")[0] for r in refs}
    if uids:
        marks = ", ".join("?" for _ in uids)
        for table in ("owners", "parcels", "instrument_parcels"):
            rows = con.execute(f"SELECT DISTINCT source_id FROM {table} "  # noqa: S608
                               f"WHERE parcel_uid IN ({marks})", uids).fetchall()  # fmt: skip
            found |= {str(r[0]) for r in rows}
    held = {str(r[0]) for r in con.execute("SELECT source_id FROM sources").fetchall()}
    tables = {str(r[0]) for r in con.execute("SELECT table_name FROM duckdb_tables()").fetchall()}
    covered = ({str(r[0]) for r in con.execute("SELECT fips FROM recorder_counties").fetchall()}
               if "recorder_counties" in tables else set())  # fmt: skip
    notes = []
    for fips in sorted({p[:5] for p in uids}):
        recorders = [s for s in counties().get(fips, ()) if s in held]
        found |= set(recorders)
        if not recorders:
            notes.append(f"county {fips}: " + (NO_DATE if fips in covered else NO_RECORDS))
    return sorted(found), notes


def summary(rows: list[Checked], notes: list[str], since: date) -> list[str]:
    """The lines printed under an answer."""
    lines = [*(c.line for c in rows), *notes]
    if not any(c.covers for c in rows):
        lines.append(f"no source behind this answer has been read since {since}: it cannot say "
                     "that nothing changed")  # fmt: skip
    return lines
