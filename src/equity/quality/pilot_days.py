"""Is every day of the pilot counties' indexes stored whole? Read-only.

    uv run python -m equity.quality.pilot_days --to docs/pilot_days.csv

For each source in SOURCES this reads the build record (`_state.json`), lists the stored files and
reads the loaders' stored warnings. Files are kept under data/work/pilot_days, so a stopped run goes
on where it was. The CSV has one row per finding, dates and counts only:

  cut_short       the site counted more rows than the loader read
  counted_twice   the same warning, where a later re-read found only an entry the site lists twice
  not_opened      the site listed a paper we did not store: it would not open, or had no number,
                  type or date
  empty_day       a working day stored with nothing, where that weekday usually has USUAL or more
  low_day         a working day under a third of what that weekday usually has
  likely_closure  a day like either of these with a reason: storm, Covid, the county's other index
                  empty too
  quiet_day       a working day with nothing, in weeks when the source has little anyway
  not_finished, day_not_planned, file_absent     holes in our own copy

An empty holiday is not listed when the county's other index is empty too, or when the source is
usually empty on that holiday. `site_count` and `stored` of a cut day are the site's
rows, most often one per party, not papers.
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from collections import Counter
from collections.abc import Collection, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any

import duckdb

from equity.lake_sync import BUNDLE, DEFAULT_URL, Store, part_of
from equity.quality.stored import holidays

WORK = Path("data") / "work" / "pilot_days"
CONNECTIONS = 2  # the bucket answered 429 to three on 2026-12-30
USUAL = 8  # a weekday that normally has fewer says nothing when it has none
LOW = 3  # a day under a third of the usual
WEEKS = 6  # each side, to tell what a weekday usually has
UNKNOWN = "can't tell"
COVID = (date(2020, 3, 16), date(2020, 6, 30))
CUT = ("search_capped", "search_rows_missing", "search_too_large", "day_rows_missing",
       "search_unanswered", "result_count_mismatch")  # fmt: skip
_UNREAD = (UNKNOWN, "listed by the site, not stored: it would not open or gave no date")
_DROPPED = ("no", "listed by the site, not stored: its entry has no number, type or date, and the "
                  "loader drops such a paper each time")  # fmt: skip
NOT_OPENED = {"judgment_unreadable": _UNREAD, "judgment_date_missing": _UNREAD,
              "missing_instrument_number": _DROPPED,
              "missing_doc_type_or_recorded_date": _DROPPED}  # fmt: skip


@dataclass(frozen=True)
class Source:
    county: str
    table: str  # its records
    compares: bool  # the loader warns whenever it reads fewer rows than the site counted
    step: int = 1  # days in one part


# What is known of the cut days someone looked at: (would a re-read fix it, why). Any other warning,
# such as one stored after 2026-12-30, is "can't tell".
Verdict = tuple[str, str]


def _days(text: str) -> tuple[str, ...]:
    return tuple(text.split())


_LAND = ("yes", "party rows; main cuts it again, PR 427 should read each side of a full group; "
                "still cut if one side alone passes 1,000")  # fmt: skip
_ERIE = ("yes", "party rows; main cuts it again, PR 427 should split the search by name")
_TWICE = ("no", "one entry the site lists twice; PR 427 read the day again, nothing is missing")
_LAND_DAYS = _days("""
    2017-06-09 2017-11-06 2020-07-06 2020-09-21 2020-09-28 2020-10-14 2020-12-23 2021-01-08
    2021-02-03 2021-02-23 2021-03-08 2021-03-15 2021-03-19 2021-07-22 2021-08-03 2021-08-19
    2021-08-24 2021-12-06 2021-12-20
""")
_ERIE_DAYS = _days("""
    2017-02-15 2017-05-10 2017-08-09 2017-11-15 2018-06-06 2018-07-11 2018-10-10 2019-07-17
    2019-07-24 2019-07-31 2019-10-02 2019-10-28 2019-12-11 2019-12-18 2020-01-08 2022-10-10
    2023-04-13 2024-06-17 2024-10-14 2024-10-15 2024-12-09 2025-09-10 2025-09-15 2026-06-25
    2026-10-30 2026-11-19
""")
_TWICE_DAYS = _days("""
    2017-02-14 2022-01-21 2022-03-30 2022-05-06 2022-05-11 2022-08-11 2022-08-24 2022-11-02
    2022-11-30 2022-12-28 2024-04-26 2026-06-17 2026-10-23
""")
LOOKED_AT: dict[str, dict[str, Verdict]] = {
    "ny.westchester.clerk_index": dict.fromkeys(_LAND_DAYS, _LAND),
    "ny.erie.clerk_index": {
        **dict.fromkeys(_ERIE_DAYS, _ERIE),
        "2019-10-28": ("partly", "party rows; PR 427 read 588 papers and still warns: one deed "
                       "names one city 1,476 times and the site shows 1,000 of those rows"),
    },
    "pa.dauphin.recorder_index": dict.fromkeys(_TWICE_DAYS, _TWICE),
    "ny.westchester.civil_judgments": {
        "2017-04-26": ("no", "rows of this day and the next; under names no letter search reaches "
                       "(PR 427)"),
    },
}  # fmt: skip

SOURCES: dict[str, Source] = {
    "pa.dauphin.recorder_index": Source("Dauphin PA", "instrument", True),
    "pa.dauphin.civil_judgments": Source("Dauphin PA", "judgment", False),
    "pa.butler.recorder_index": Source("Butler PA", "instrument", True),
    "pa.butler.civil_judgments": Source("Butler PA", "judgment", False),
    "ny.westchester.clerk_index": Source("Westchester NY", "instrument", True),
    "ny.westchester.civil_judgments": Source("Westchester NY", "judgment", True),
    "ny.westchester.notices_of_pendency": Source("Westchester NY", "instrument", True, step=7),
    "ny.erie.clerk_index": Source("Erie NY", "instrument", True),
}

# Likely reasons, from general knowledge of the date, not from a notice of the county.
CLOSURES: dict[str, dict[str, str]] = {
    "Erie NY": {
        "2019-01-30": "blizzard", "2019-01-31": "blizzard", "2022-11-18": "lake-effect storm",
        "2022-11-21": "lake-effect storm", "2022-12-23": "blizzard",
        "2022-12-27": "blizzard", "2022-12-28": "blizzard",
        "2024-01-17": "lake-effect storm", "2024-01-18": "lake-effect storm",
        "2024-04-08": "solar eclipse", "2025-01-09": "national day of mourning",
    },
    "Westchester NY": {"2021-08-23": "tropical storm", "2026-02-23": "blizzard"},
}  # fmt: skip

# Days asked again of the county's own site on 2026-12-30: the site's rows, our rows then.
ASKED_AGAIN: dict[tuple[str, str], str] = {
    ("pa.dauphin.recorder_index", "2026-10-28"): "the site still counts 0",
    ("pa.dauphin.recorder_index", "2024-06-12"): "the site still counts 34",
    ("pa.dauphin.civil_judgments", "2026-10-16"): "the site still counts 0",
    ("pa.dauphin.civil_judgments", "2024-03-01"): "the site still counts 0",
    ("pa.dauphin.civil_judgments", "2025-12-18"): "the site still counts 1 case",
    ("pa.butler.recorder_index", "2025-12-02"): "the site still counts 32",
    ("pa.butler.civil_judgments", "2026-12-14"): "the site still counts 0",
    ("pa.butler.civil_judgments", "2026-04-22"): "the site lists 2 cases of kinds we leave out",
    ("pa.butler.civil_judgments", "2024-10-07"): "the site still counts 0",
    ("pa.butler.civil_judgments", "2021-05-06"): "the site still counts 0",
    ("ny.westchester.clerk_index", "2026-10-15"): "the site still counts 0",
    ("ny.westchester.clerk_index", "2023-10-10"): "the site still counts 0",
    ("ny.westchester.clerk_index", "2024-07-18"): "the site still counts 0",
    ("ny.westchester.civil_judgments", "2026-08-17"): "the site has rows of the next day only",
    ("ny.westchester.civil_judgments", "2021-10-01"): "the site has 68 criminal fines, left out",
    ("ny.erie.clerk_index", "2024-04-08"): "the site still shows none",
    ("ny.erie.clerk_index", "2025-01-09"): "the site still shows none",
    ("ny.erie.clerk_index", "2022-11-21"): "the site still shows none",
    ("ny.erie.clerk_index", "2025-12-29"): "the same 123 papers",
}  # fmt: skip


@dataclass(frozen=True)
class Finding:
    source_id: str
    day: str
    problem: str
    site_count: int | None = None
    stored: int | None = None
    missing: int | None = None  # None: can't tell
    reread_fixes: str = UNKNOWN
    note: str = ""


@dataclass
class Copy:
    """What storage holds of one source."""

    planned: list[dict[str, str]]
    parts: dict[str, tuple[date, dict[str, int]]]  # finished parts: first day, rows per table
    files: dict[str, set[str]] = field(default_factory=dict)  # table: parts with a file
    issues: list[tuple[str, str, dict[str, Any]]] = field(default_factory=list)  # part, code

    def held(self, table: str) -> dict[date, int]:
        return {d: c.get(table, 0) for d, c in self.parts.values()}


def read_state(state: Mapping[str, str]) -> Copy:
    planned = json.loads(state["_plan.json"])
    parts = {}
    for name, text in state.items():
        if name.startswith("_parts/"):
            mark = json.loads(text)
            parts[Path(name).stem] = (date.fromisoformat(mark["params"]["day"]), mark["counts"])
    return Copy(planned, parts)


def _name(day: date) -> str:
    """Which of the shared list's holidays this is, so that it can be found in other years."""
    if day.month == 12 and day.day < 27:
        kept = {5: 24, 6: 26}.get(date(day.year, 12, 25).weekday(), 25)
        return "Christmas" if day.day in (25, kept) else "Dec 24"
    if day.month == 12:
        return "New Year" if day.day == 31 and day.weekday() == 4 else "Dec 31"
    if day.month == 1:
        return "New Year" if day.day < 3 else "January Monday"
    if day.month == 11:
        return "Veterans" if day.day < 13 else f"Thanksgiving {day.weekday()}"
    return "Good Friday" if day.month in (3, 4) else str(day.month)


def closed_days(county: str, year: int) -> dict[date, str]:
    """The county's ordinary holidays and their names: the shared list, New York's Election Day,
    and the Flag Day Butler keeps (both its indexes are empty on it, or on the nearest working
    day, every year)."""
    names = {d: _name(d) for d in holidays(year) - {date(year, 12, 23), date(year, 12, 26)}}
    if date(year, 12, 25).weekday() == 6:
        names[date(year, 12, 26)] = "Christmas"
    if county.endswith(" NY"):
        first = date(year, 11, 1)
        names[first + timedelta((0 - first.weekday()) % 7 + 1)] = "Election Day"
    if county == "Butler PA":
        flag = date(year, 6, 14)
        names[flag + timedelta({5: -1, 6: 1}.get(flag.weekday(), 0))] = "Flag Day"
    return names


def keeps(day: date, held: Mapping[date, int], closed: Mapping[date, str]) -> bool:
    """Whether the source is empty on this holiday in at least half of the nearest years."""
    same = [d for d in held if d != day and closed.get(d) == closed[day] and d.weekday() < 5]
    near = sorted(same, key=lambda d: abs(d - day))[:4]
    return sum(not held[d] for d in near) * 2 >= len(near)


def usual(day: date, held: Mapping[date, int], closed: Collection[date]) -> float:
    """The median of the same weekday in the WEEKS before and after."""
    near = [day + timedelta(7 * i) for i in range(-WEEKS, WEEKS + 1) if i]
    seen = [held[d] for d in near if d in held and d not in closed]
    return statistics.median(seen) if seen else 0


def holes(sid: str, copy: Copy, step: int = 1) -> list[Finding]:
    """Planned days without a marker, days never planned, and counted rows without a file."""
    done = {d.isoformat() for d, _ in copy.parts.values()}
    out = [Finding(sid, p["day"], "not_finished", reread_fixes="yes", note="planned, never read")
           for p in copy.planned if p["day"] not in done]  # fmt: skip
    days = sorted(date.fromisoformat(p["day"]) for p in copy.planned)
    for a, b in pairwise(days):
        while (a := a + timedelta(step)) < b:
            out.append(Finding(sid, a.isoformat(), "day_not_planned", reread_fixes="yes"))
    for part, (day, counts) in copy.parts.items():
        gone = sorted(t for t, n in counts.items() if n and part not in copy.files.get(t, set()))
        if gone:
            out.append(Finding(sid, day.isoformat(), "file_absent", stored=0, reread_fixes="yes",
                               note="no file: " + ", ".join(gone)))  # fmt: skip
    return out


def _number(detail: Mapping[str, Any], *names: str) -> int | None:
    return next((int(detail[n]) for n in names if isinstance(detail.get(n), int)), None)


def short(sid: str, copy: Copy, src: Source) -> list[Finding]:
    """The days the loader itself warned of. A search in pieces has its pieces added up; a day
    with two warnings of one gap counts once."""
    sums: dict[tuple[date, str], list[int | None]] = {}
    opened: Counter[tuple[date, Verdict]] = Counter()
    for part, code, detail in copy.issues:
        day, _ = copy.parts[part]
        if code in NOT_OPENED:
            opened[day, NOT_OPENED[code]] += 1
        elif code in CUT:
            site = _number(detail, "total")
            read = _number(detail, "read", "listed", "rows")
            if read is None and site is not None and (gap := _number(detail, "missing")):
                read = site - gap
            had = sums.setdefault((day, code), [0, 0])
            for i, n in enumerate((site, read)):
                old = had[i]
                had[i] = None if n is None or old is None else old + n
    out = []
    papers = copy.held(src.table)
    known = LOOKED_AT.get(sid, {})
    for day in sorted({d for d, _ in sums}):
        site, read = max((v for (d, _), v in sums.items() if d == day),
                         key=lambda v: (v[0] or 0) - (v[1] or 0))  # fmt: skip
        gap = None if site is None or read is None else max(0, site - read)
        fixes, why = known.get(day.isoformat(), (UNKNOWN, "not looked at"))
        twice = why == _TWICE[1]
        note = "; ".join(x for x in (f"{papers[day]} papers stored", why) if x)
        out.append(Finding(sid, day.isoformat(), "counted_twice" if twice else "cut_short", site,
                           read, 0 if twice else gap, fixes, note))  # fmt: skip
    out += [Finding(sid, d.isoformat(), "not_opened", None, papers[d], n, fixes, why)
            for (d, (fixes, why)), n in sorted(opened.items())]  # fmt: skip
    return out


def thin(sid: str, copy: Copy, src: Source, others: Iterable[Mapping[date, int]]) -> list[Finding]:
    """Working days with nothing or with far less than usual. `others`: the county's other
    day-by-day indexes."""
    held, others = copy.held(src.table), list(others)
    weekly = src.step > 1
    closed: dict[date, str] = {}
    if not weekly:
        for year in {d.year for d in held}:
            closed |= closed_days(src.county, year)
    out = []
    for day in sorted(held):
        n = held[day]
        if day.weekday() > 4:
            continue
        both = not weekly and not n and any(o.get(day) == 0 for o in others)
        if day in closed and (n or both or keeps(day, held, closed)):
            continue
        normal = usual(day, held, closed)
        if n and (normal < USUAL or n * LOW >= normal):
            continue
        iso = day.isoformat()
        why = CLOSURES.get(src.county, {}).get(iso, "")
        if not why and both:
            why = "the county's other index is empty too"
        if not why and COVID[0] <= day <= COVID[1]:
            why = "Covid closures"
        problem = ("likely_closure" if why else "low_day" if n
                   else "empty_day" if normal >= USUAL else "quiet_day")  # fmt: skip
        notes = [f"usual {normal:.1f}"] + [why] * bool(why)
        fixes, missing = UNKNOWN, None
        asked = ASKED_AGAIN.get((sid, iso))
        if asked:
            fixes, missing = "no", 0
            notes.append(f"asked again 2026-12-30: {asked}")
        elif n and src.compares:
            fixes, missing = "no", 0
            notes.append("the loader read all the site counted")
        out.append(Finding(sid, iso, problem, None, n, missing, fixes, "; ".join(notes)))
    return out


def check(copies: Mapping[str, Copy]) -> list[Finding]:
    out: list[Finding] = []
    for sid, copy in copies.items():
        src = SOURCES[sid]
        others = [
            c.held(SOURCES[s].table)
            for s, c in copies.items()
            if s != sid and SOURCES[s].county == src.county and SOURCES[s].step == 1
        ]
        found = holes(sid, copy, src.step) + short(sid, copy, src) + thin(sid, copy, src, others)
        out += sorted(found, key=lambda f: (f.day, f.problem))
    return out


def write_csv(found: Iterable[Finding], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["source_id", "day", "problem", "site_count", "stored", "missing",
                    "reread_fixes", "note"])  # fmt: skip
        for f in found:
            site, stored = ("" if n is None else n for n in (f.site_count, f.stored))
            missing = UNKNOWN if f.missing is None else f.missing
            w.writerow([f.source_id, f.day, f.problem, site, stored, missing, f.reread_fixes,
                        f.note])  # fmt: skip


def summary(copies: Mapping[str, Copy], found: Iterable[Finding]) -> str:
    """One Markdown row per source: planned, read, first and last day, findings of each kind, and
    the rows known missing."""
    found = list(found)
    kinds = ("cut_short", "not_opened", "empty_day", "low_day", "likely_closure", "quiet_day",
             "counted_twice", "not_finished", "day_not_planned", "file_absent")  # fmt: skip
    head = ("Source", "Planned", "Read", "First", "Last", "Rows missing", *kinds)
    lines = ["| " + " | ".join(head) + " |",
             "|---|" + "---:|" * (len(kinds) + 5)]  # fmt: skip
    for sid, copy in copies.items():
        mine = [f for f in found if f.source_id == sid]
        by = Counter(f.problem for f in mine)
        cut = [f.missing for f in mine if f.problem == "cut_short"]
        known = SOURCES[sid].compares and None not in cut
        gone = sum(n or 0 for n in cut) if known else UNKNOWN
        days = sorted(d for d, _ in copy.parts.values())
        cells = [len(copy.planned), len(copy.parts), days[0], days[-1], gone]
        lines.append(f"| `{sid}` | " + " | ".join(str(x) for x in [*cells, *(by[k] for k in kinds)])
                     + " |")  # fmt: skip
    return "\n".join(lines)


def load(store: Store, sid: str, work: Path) -> Copy:
    """One source's state, file names and warnings; downloads are kept under `work`."""
    copy = read_state(json.loads(store.download(f"{sid}/{BUNDLE}")))
    tables = sorted({t for _, c in copy.parts.values() for t, n in c.items() if n})
    with ThreadPoolExecutor(CONNECTIONS) as pool:
        listed = pool.map(lambda t: store.list_files(f"{sid}/{t}")[0], tables)
        names = {t: set(f) for t, f in zip(tables, listed, strict=True)}
        copy.files = {t: {part_of(n) for n in f} for t, f in names.items()}
        folder = work / sid / "data_issue"
        folder.mkdir(parents=True, exist_ok=True)

        def fetch(name: str) -> None:
            to = folder / name
            if not to.exists():
                tmp = to.with_suffix(".tmp")
                tmp.write_bytes(store.download(f"{sid}/data_issue/{name}"))
                tmp.replace(to)

        wanted = sorted(n for n in names.get("data_issue", ()) if part_of(n) in copy.parts)
        list(pool.map(fetch, wanted))
    if wanted:
        paths = [str(folder / n) for n in wanted]
        rows = duckdb.connect().execute(
            "SELECT parse_filename(filename, true), issue_code, CAST(detail AS VARCHAR) "
            "FROM read_parquet(?, filename = true, union_by_name = true) "
            "WHERE superseded_at IS NULL AND list_contains(?, issue_code) ORDER BY ALL",
            [paths, [*CUT, *NOT_OPENED]]).fetchall()  # fmt: skip
        copy.issues = [(part_of(n), code, json.loads(detail or "{}")) for n, code, detail in rows]
    return copy


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.quality.pilot_days")
    ap.add_argument("--to", type=Path, required=True, help="the CSV to write")
    ap.add_argument("--work", type=Path, default=WORK, help="where downloads are kept")
    args = ap.parse_args(argv)
    store = Store(base_url=DEFAULT_URL, log=lambda m: print(m, file=sys.stderr))
    copies = {sid: load(store, sid, args.work) for sid in SOURCES}
    found = check(copies)
    write_csv(found, args.to)
    print(summary(copies, found))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
