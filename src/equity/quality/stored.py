"""Read-only audit of what the lake bucket holds, source by source.

    uv run python -m equity.quality.stored scan                 # every source, resumable
    uv run python -m equity.quality.stored scan --only wa.douglas.recorder_index --every-part
    uv run python -m equity.quality.stored count-dates          # exact wrong-date rows
    uv run python -m equity.quality.stored report --to audit.md  # worst first, and audit.csv

It only lists files and reads the ends of files (equity.quality.footers): nothing is stored,
changed or deleted, and at most footers.CONNECTIONS requests are in flight. Findings go to
data/derived/stored_audit/<source>.json, one file per source, so a stopped scan goes on where it
was; `report` ranks them. What is compared, per source:

  missing parts    a finished part's marker counts rows in a table, but storage has no such file
  other counts     the file is there but holds another number of rows than its marker says: the
                   file and the marker are from different builds
  not Parquet      the file is there but is cut short or is something else
  extra rows       a finished source's files whose part has no marker: left by an older, larger
                   build, or the markers are of another build. The weekly match reads them
  hidden rows      files with rows whose marker counts none in that table: readers that go by
                   the marker skip them
  missing columns  columns of today's schema that a stored file lacks (built before they existed)
  wrong dates      parts planned for a day (or month, or date range) whose documents or
                   judgments carry another date
  impossible dates an event dated before 1700, or after the file was read
  empty days       working days stored with no record, among days that normally have some

Missing parts and empty days use every part. The others read files: every one of a table with up
to SAMPLE files (DATED_SAMPLE for the dated ones), else that many spread evenly over them. With
--every-part, every file of the dated tables: run it for the sources the first pass flags. What
was read is in the result.
"""

from __future__ import annotations

import argparse
import calendar
import csv
import json
import os
import re
import statistics
import sys
import tempfile
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb

from equity.lake_sync import BUNDLE, DEFAULT_URL, Store, write_whole
from equity.quality import footers
from equity.quality.footers import CONNECTIONS, Footer, Tail, spread
from equity.schema.catalog import FACT_TABLES

OUT = Path("data") / "derived" / "stored_audit"
SAMPLE = 12
DATED_SAMPLE = 60
WHOLE = "00000"
# The date each table's partitions are planned by, most telling first.
PLANNED_BY = (("instrument", "recorded_on"), ("judgment", "entered_on"), ("court_case", "filed_on"))
OLDEST = "1700-01-01"
NOT_FACTS = ("source", "fetch_log", "source_record")
USUAL = 5  # a day is expected to hold records when the days around it hold this many or more
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def window(params: Mapping[str, Any]) -> tuple[date, date] | None:
    """The days a partition asked for, when its parameters say so."""

    def day(name: str) -> date | None:
        text = str(params.get(name, ""))
        try:
            return date.fromisoformat(text) if _DAY.fullmatch(text) else None
        except ValueError:
            return None

    first = day("day") or day("from")
    if first is not None:
        last = day("to") or (first if "day" in params else None)
        return (first, last) if last is not None and last >= first else None
    month = re.fullmatch(r"(\d{4})-(\d{2})", str(params.get("month", "")))
    if month and 1 <= int(month[2]) <= 12:
        y, m = int(month[1]), int(month[2])
        return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])
    return None


def part_named(name: str) -> str:
    return re.split(r"[_.]", name)[0]


def holidays(year: int) -> set[date]:
    """Days most county offices are closed: federal holidays (and the working day they are kept
    on), Good Friday, the day after Thanksgiving, Christmas Eve and New Year's Eve."""

    def nth(month: int, weekday: int, n: int) -> date:
        days = [d for d in calendar.Calendar().itermonthdates(year, month)
                if d.month == month and d.weekday() == weekday]  # fmt: skip
        return days[n]

    def kept(d: date) -> date:
        return d + timedelta({5: -1, 6: 1}.get(d.weekday(), 0))

    a, b, c = year % 19, year // 100, year % 100  # Easter (anonymous Gregorian algorithm)
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * k) // 451
    easter = date(year, (h + k - 7 * m + 114) // 31, (h + k - 7 * m + 114) % 31 + 1)
    thanks = nth(11, 3, 3)
    fixed = [(1, 1), (6, 19), (7, 4), (11, 11), (12, 24), (12, 25), (12, 31)]
    return ({kept(date(year, mo, d)) for mo, d in fixed} | {date(year, 12, 26), date(year, 12, 23)}
            | {easter - timedelta(2), thanks, thanks + timedelta(1), nth(1, 0, 2), nth(2, 0, 2),
               nth(5, 0, -1), nth(9, 0, 0), nth(10, 0, 1)})  # fmt: skip


def empty_days(rows: Mapping[date, int], today: date) -> list[date]:
    """Working days with no record whose ten nearest working days hold USUAL or more at the
    median. A county that records little, or stopped publishing, has none."""
    closed = {h for y in {d.year for d in rows} for h in holidays(y)}
    work = sorted(d for d in rows if d.weekday() < 5 and d not in closed and d < today)
    out: list[date] = []
    for i, d in enumerate(work):
        if not rows[d]:
            near = [rows[x] for x in work[max(0, i - 5) : i] + work[i + 1 : i + 6]]
            if near and statistics.median(near) >= USUAL:
                out.append(d)
    return out


def _dates(footer: Footer, column: str) -> tuple[str, str] | None:
    col = footer.columns.get(column)
    return (col.low, col.high) if col and col.low is not None and col.high is not None else None


def _wrong(footer: Footer, column: str, asked: tuple[date, date]) -> bool:
    got = _dates(footer, column)
    return got is not None and (got[0] < asked[0].isoformat() or got[1] > asked[1].isoformat())


def scan_source(
    source_id: str, store: Store, tail: Tail, columns: Mapping[str, list[str]],
    now: datetime, every_part: bool = False,
    workers: int = 1,
) -> dict[str, Any]:  # fmt: skip
    """Everything found in one stored source. `columns` is today's schema."""
    top, folders = store.list_dir(f"{source_id}/")
    out: dict[str, Any] = {"source_id": source_id, "at": now.isoformat(timespec="seconds")}
    names = {t: store.list_dir(f"{source_id}/{t}/")[0]
             for t in sorted(folders) if not t.startswith("_")}  # fmt: skip
    if BUNDLE not in top:
        out["no_state"] = {t: len(f) for t, f in names.items()}
        return out
    # Read after the files were listed, so a part stored in between looks missing: those are
    # listed again below.
    bundle: dict[str, str] = json.loads(store.download(f"{source_id}/{BUNDLE}"))
    plan: list[dict[str, Any]] = json.loads(bundle.get("_plan.json", "[]"))
    marks = {Path(k).stem: json.loads(v) for k, v in bundle.items() if k.startswith("_parts/")}
    one = not marks and "_counts.json" in bundle  # built whole: its files are one part
    if one:
        marks = {WHOLE: {"counts": json.loads(bundle["_counts.json"])}}

    def part_of(name: str) -> str:
        return WHOLE if one and name[:1].isdigit() else part_named(name)

    out |= {"finished": "_counts.json" in bundle, "planned": len(plan), "parts": len(marks)}
    if out["finished"]:
        out["unbuilt"] = max(0, len(plan) - len(marks)) if any(
            k.startswith("_parts/") for k in bundle) else 0  # fmt: skip
    asked = {p: w for p, m in marks.items() if (w := window(m.get("params") or {}))}

    tables: dict[str, dict[str, Any]] = {}
    for table in sorted({t for m in marks.values() for t, n in m["counts"].items() if n}):
        rows = {p: int(m["counts"].get(table, 0)) for p, m in marks.items()}
        have = {part_of(n) for n in names.get(table, {}) if n.endswith(".parquet")}
        gone = sorted(p for p, n in rows.items() if n and p not in have)
        if gone:  # stored between the two reads?
            again = {part_of(n) for n in store.list_dir(f"{source_id}/{table}/")[0]}
            gone = [p for p in gone if p not in again]
        t = tables[table] = {
            "rows": sum(rows.values()),
            "parts": sum(1 for n in rows.values() if n),
        }
        if gone:
            t["missing_parts"] = len(gone)
            t["missing_rows"] = sum(rows[p] for p in gone)
            t["missing_examples"] = gone[:5]
    # Files beside the marked ones. No marker in a finished source: another build's, and
    # lake_sync.pull_parts reads them. A marker of no rows: the search index skips it. (No marker
    # in an unfinished source is a load in progress, or days the next run loads again.)
    beside: dict[str, dict[str, list[str]]] = {
        "extra": defaultdict(list),
        "hidden": defaultdict(list),
    }
    for name, listed in names.items():
        for n in sorted(listed):
            if n.endswith(".parquet") and name not in NOT_FACTS:
                mark = marks.get(part_of(n))
                if mark is None and out["finished"] and n[:1].isdigit():
                    beside["extra"][name].append(n)
                elif mark is not None and not mark["counts"].get(name):
                    beside["hidden"][name].append(n)
    for kind, of in beside.items():
        for name, some in of.items():
            good, _ = footers.stored([f"{source_id}/{name}/{n}" for n in some], tail, workers)
            if held := [x.rows for x in good.values() if x.rows]:
                out.setdefault(kind, {})[name] = {"files": len(held), "rows": sum(held)}
    out["tables"] = tables

    read: dict[str, dict[str, Footer]] = defaultdict(dict)  # table -> file name -> footer
    bad: dict[str, list[str]] = defaultdict(list)

    def fetch(table: str, wanted: Iterable[str]) -> None:
        keys = [
            f"{source_id}/{table}/{n}"
            for n in wanted
            if n not in read[table] and f"{source_id}/{table}/{n}" not in bad[table]
        ]
        good, wrong = footers.stored(keys, tail, workers)
        read[table] |= {k.rsplit("/", 1)[1]: f for k, f in good.items()}
        bad[table] += sorted(wrong)

    dated = dict(PLANNED_BY)
    live: dict[str, list[str]] = {}  # the files the markers stand behind
    for table in tables:
        if table in NOT_FACTS:
            continue
        live[table] = sorted(
            n
            for n in names.get(table, {})
            if n.endswith(".parquet") and marks.get(part_of(n), {"counts": {}})["counts"].get(table)
        )
        few = DATED_SAMPLE if table in dated else SAMPLE
        fetch(table, live[table] if every_part and table in dated else spread(live[table], few))

    # Which date the partitions follow: the one that falls outside its partition least often.
    fits: dict[str, float] = {}
    for table, col in PLANNED_BY:
        seen = [
            (n, f) for n, f in read.get(table, {}).items() if part_of(n) in asked and _dates(f, col)
        ]
        if seen:
            fits[table] = sum(_wrong(f, col, asked[part_of(n)]) for n, f in seen) / len(seen)
    by = min(fits, key=lambda t: fits[t]) if fits else None
    if by is not None:
        col = dated[by]
        wrong_parts = sorted(
            {
                part_of(n)
                for n, f in read[by].items()
                if part_of(n) in asked and _wrong(f, col, asked[part_of(n)])
            }
        )
        out["dates"] = {"table": by, "column": col, "parts_read": len(read[by]),
                        "parts_of": len(live[by]), "wrong_parts": len(wrong_parts),
                        "rows_in_wrong_parts": sum(f.rows for n, f in read[by].items()
                                                   if part_of(n) in set(wrong_parts))}  # fmt: skip
        if wrong_parts:
            out["dates"]["parts"] = wrong_parts
            first = next(n for n in sorted(read[by]) if part_of(n) == wrong_parts[0])
            out["dates"]["example"] = [[d.isoformat() for d in asked[wrong_parts[0]]],
                                       list(_dates(read[by][first], col) or ())]  # fmt: skip

    for table, found in read.items():
        t = tables[table]
        t["files"], t["read"] = len(live[table]), len(found)
        if bad[table]:
            t["not_parquet"] = bad[table][:5]
            t["not_parquet_files"] = len(bad[table])
        per: Counter[str] = Counter()
        for name, f in found.items():
            per[part_of(name)] += f.rows
        whole = Counter(part_of(n) for n in live[table])
        got = Counter(part_of(n) for n in found)
        off = {p: per[p] - int(marks[p]["counts"][table]) for p in per
               if whole[p] == got[p] and per[p] != int(marks[p]["counts"][table])}  # fmt: skip
        if off:
            t["other_count_parts"] = len(off)
            t["rows_fewer"] = -sum(n for n in off.values() if n < 0)
            t["rows_more"] = sum(n for n in off.values() if n > 0)
        want = columns.get(table, [])
        lacks = {c: sum(c not in f.columns for f in found.values()) for c in want}
        t["missing_columns"] = {c: n for c, n in lacks.items() if n}
        extra = sorted({c for f in found.values() for c in f.columns} - set(want))
        if want and extra:
            t["unknown_columns"] = extra
        t["rows_read"] = sum(f.rows for f in found.values())
        t["filled"] = {c: sum(f.columns[c].filled for f in found.values() if c in f.columns)
                       for c in want}  # fmt: skip
        spec = FACT_TABLES.get(table)
        if spec:
            for c in sorted({*([spec.event_date] if spec.event_date else []),
                             *spec.not_after_retrieval}):  # fmt: skip
                late = (now.date() + timedelta(1)).isoformat()
                odd = [d for f in found.values() if (d := _dates(f, c))
                       and (d[0] < OLDEST or d[1] > late)]  # fmt: skip
                if odd:
                    t.setdefault("impossible_dates", {})[c] = {
                        "files": len(odd), "low": min(d[0] for d in odd),
                        "high": max(d[1] for d in odd)}  # fmt: skip

    days = {w[0]: sum(int(marks[p]["counts"].get(t, 0)) for t, _ in PLANNED_BY)
            for p, w in asked.items() if w[0] == w[1]}  # fmt: skip
    if days:
        empty = empty_days(days, now.date() - timedelta(7))
        out["empty_days"] = len(empty)
        out["empty_examples"] = [d.isoformat() for d in empty[:5]]
        out["days"] = len(days)
    return out


def count_wrong_dates(found: dict[str, Any], store: Store) -> dict[str, Any]:
    """The rows behind a scan's `dates` finding, counted: footers only say that a part holds some
    other date. Downloads the dated table's file of each wrong part."""
    dates = found["dates"]
    sid, table, col = found["source_id"], dates["table"], dates["column"]
    bundle = json.loads(store.download(f"{sid}/{BUNDLE}"))
    off: Counter[int] = Counter()  # days from the partition asked for -> rows
    rows = 0
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / "part.parquet"
        for part in dates["parts"]:
            asked = window(json.loads(bundle[f"_parts/{part}.json"])["params"])
            if asked is None:
                continue
            file.write_bytes(store.download(f"{sid}/{table}/{part}.parquet"))
            for d, n in duckdb.connect().execute(
                f"SELECT CAST({col} AS VARCHAR), count(*) FROM read_parquet(?) "  # noqa: S608
                f"WHERE {col} IS NOT NULL GROUP BY 1", [file.as_posix()]).fetchall():  # fmt: skip
                rows += n
                try:
                    day = date.fromisoformat(d)
                except ValueError:  # a year Python cannot hold
                    off[10**6] += n
                    continue
                if not asked[0] <= day <= asked[1]:
                    off[(day - asked[1 if day > asked[1] else 0]).days] += n
    return {"rows_wrong": sum(off.values()), "rows_in_wrong_parts": rows,
            "days_off": [[d, n] for d, n in off.most_common(5)]}  # fmt: skip


def schema_columns() -> dict[str, list[str]]:
    """Every table of today's schema with its columns."""
    from equity.schema.clock import system_clock
    from equity.schema.migrate import connect, migrate

    con = connect(":memory:")
    migrate(con, system_clock)
    out: dict[str, list[str]] = defaultdict(list)
    for t, c in con.execute("SELECT table_name, column_name FROM information_schema.columns "
                            "ORDER BY table_name, ordinal_position").fetchall():  # fmt: skip
        out[t].append(c)
    return dict(out)


def read_whole(result: Path) -> bool:
    """Whether an earlier scan read every dated file: a new one must not know less."""
    dates = json.loads(result.read_text()).get("dates") if result.exists() else None
    return dates is not None and dates["parts_read"] == dates["parts_of"]


def scan(store: Store, out: Path, only: list[str], every_part: bool, now: datetime) -> int:
    """Scan every source not yet in `out`. Returns how many could not be read."""
    out.mkdir(parents=True, exist_ok=True)
    ids = only or [s for s in store.list_dir("")[1] if "." in s]
    columns = schema_columns()
    tail = footers.StoredTail(store)
    todo = [s for s in sorted(ids) if only or not (out / f"{s}.json").exists()]

    # Sources at once x requests of each is at most CONNECTIONS.
    workers = max(1, CONNECTIONS // max(1, len(todo)))

    def one(sid: str) -> bool:
        try:
            whole = every_part or read_whole(out / f"{sid}.json")
            found = scan_source(sid, store, tail, columns, now, whole, workers)
        except Exception as exc:  # one source must not stop the others
            print(f"{sid}: not scanned: {exc}", file=sys.stderr, flush=True)
            return False
        write_whole(out / f"{sid}.json", json.dumps(found, indent=1, sort_keys=True))
        return True

    failed = 0
    with ThreadPoolExecutor(CONNECTIONS) as pool:
        for i, ok in enumerate(pool.map(one, todo), 1):
            failed += not ok
            if i % 100 == 0:
                print(f"{i} of {len(todo)}", flush=True)
    return failed


# problem -> (heading, what the count is of, what it means), worst first.
PROBLEMS: dict[str, tuple[str, str, str]] = {
    "missing_parts": ("Rows whose file is not in storage", "rows",
                      "The part's marker counts the rows, so no load will read them again."),
    "not_parquet": ("Files that cannot be read", "files", "Cut short, or not Parquet."),
    "wrong_dates": ("Rows stored under a day they do not belong to", "rows",
                    "The part was loaded for one day (or month) and holds another's records."),
    "unbuilt": ("Marked finished with planned parts not built", "parts", "Never loaded."),
    "hidden_rows": ("Rows whose marker counts none in the table", "rows",
                    "The file is an old one, left when its part was loaded again, or the marker "
                    "is the old one. The search index goes by the marker; so did the weekly "
                    "match from #303 until #319."),
    "extra_rows": ("Rows in parts the build record does not list", "rows",
                   "The weekly match reads them; counts and later loads do not know them. They "
                   "repeat current rows, or are found nowhere else because the record is of "
                   "another build: compare before deleting any."),
    "other_counts": ("Files that hold another number of rows than their marker says", "rows",
                     "File and marker are from different builds; the rows may be fine."),
    "impossible_dates": ("Dates before 1700 or after the file was read", "files",
                         "A typing error at the source, a due date, or a misread field."),
    "empty_days": ("Working days stored with no records", "days",
                   "The days around each hold several. A closed office looks the same."),
    "missing_columns": ("Files built before a column existed", "files",
                        "Read as blank until the source is rebuilt."),
    "no_state": ("Files with no build record", "files", "Not counted, resumed or refreshed."),
}  # fmt: skip


# Sources whose rows carry another date than their partition by design (looked into 2026-12-25).
OTHER_DATE = {
    "fl.citrus.civil": "planned by the case's disposition month; its judgments have their own day",
    "ga.magistrate.civil_judgments": "planned by the month a case is listed under; its judgments "
    "have their own day",
    "ia.linn.tax_sale_certificates": "planned by the sale; the release carries its redemption day",
    "ny.dtf.child_support_warrants": "planned by the filing; the release carries its own day",
    "ny.dtf.tax_warrants": "planned by the filing; the release carries its own day",
    "ny.westchester.civil_judgments": "eight single judgments entered on another day than listed",
    "ny.westchester.notices_of_pendency": "a part is a week named by its Monday; the release "
    "carries its own day",
    "tx.potter.recorder_index": "posted sale notices only, dated before the day they are listed",
    "va.virginia_beach.building_permit_applications": "each year's window holds the next year, "
    "complete from 2023",
}  # fmt: skip


# The tables a source is about, first one found; the others (parties, provenance) hang off them.
MAIN = ("instrument", "judgment", "court_case", "parcel", "business", "party")


@dataclass(frozen=True)
class Finding:
    problem: str
    source_id: str
    table: str
    count: int
    detail: str = ""


def findings(found: Mapping[str, Any]) -> list[Finding]:
    """One source's scan as findings. A table's rows are counted once per table: a missing day of
    documents is also missing its parties."""
    sid = found["source_id"]
    out: list[Finding] = []

    def add(problem: str, table: str, count: int, detail: str = "") -> None:
        if count:
            out.append(Finding(problem, sid, table, count, detail))

    add("no_state", "", sum(found.get("no_state", {}).values()))
    add("unbuilt", "", found.get("unbuilt", 0))
    if d := found.get("dates"):
        read = "" if d["parts_read"] == d["parts_of"] else (
            f"; only {d['parts_read']:,} of {d['parts_of']:,} parts read")  # fmt: skip
        exact = found.get("wrong_dates")
        if d["wrong_parts"] and sid not in OTHER_DATE:
            ex = d["example"]
            off = f"; mostly {exact['days_off'][0][0]:+d} days off" if exact else ""
            add("wrong_dates", d["table"],
                exact["rows_wrong"] if exact else d["rows_in_wrong_parts"],
                f"{d['wrong_parts']:,} parts{off}; e.g. asked {ex[0][0]}, holds {ex[1][0]} to "
                f"{ex[1][1]}{read}"
                + ("" if exact else "; counts every row of those parts"))  # fmt: skip
    if found.get("empty_days"):
        some = ", ".join(found["empty_examples"][:3])
        add("empty_days", "", found["empty_days"], f"of {found['days']:,} days; e.g. {some}")
    for kind in ("extra", "hidden"):
        for table, t in sorted(found.get(kind, {}).items()):
            late = (
                "; written by judgment_filings backfill" if table == "judgment_lien_filing" else ""
            )
            add(f"{kind}_rows", table, t["rows"], f"{t['files']:,} files{late}")
    for table, t in sorted(found.get("tables", {}).items()):
        add("missing_parts", table, t.get("missing_rows", 0),
            f"{t.get('missing_parts', 0):,} of {t['parts']:,} parts; "
            f"{t['rows']:,} rows counted")  # fmt: skip
        add("not_parquet", table, t.get("not_parquet_files", 0))
        fewer, more = t.get("rows_fewer", 0), t.get("rows_more", 0)
        add("other_counts", table, fewer + more, f"{fewer:,} fewer, {more:,} more")
        for col, d in t.get("impossible_dates", {}).items():
            add("impossible_dates", table, d["files"], f"{col} from {d['low']} to {d['high']}")
        if t.get("missing_columns"):
            add("missing_columns", table, max(t["missing_columns"].values()),
                f"of {t['read']} read: {', '.join(sorted(t['missing_columns']))}")  # fmt: skip
    return out


def main_finding(found: list[Finding]) -> Finding:
    """The one that stands for a source: its main table's, else the largest."""
    order = {t: i for i, t in enumerate(MAIN)}
    return min(found, key=lambda f: (order.get(f.table, len(order)), -f.count, f.table))


def load(out: Path) -> list[dict[str, Any]]:
    return [json.loads(p.read_text()) for p in sorted(out.glob("*.json"))]


def report(scans: list[dict[str, Any]], top: int = 40) -> str:
    """The findings as Markdown: each problem worst first, one line per source."""
    every = [f for s in scans for f in findings(s)]
    days = sorted({s["at"][:10] for s in scans})
    lines = ["# Stored data audit", "",
             f"Read {' to '.join(dict.fromkeys((days[0], days[-1])))} by "
             "`python -m equity.quality.stored`, which changes nothing in storage. "
             f"{len(scans):,} sources, {sum(s.get('parts', 0) for s in scans):,} finished parts. "
             "A source is counted once per problem, by its main table (documents before their "
             "parties); every table is in the CSV.",
             "", "| Problem | Sources | Count |", "|---|---:|---:|"]  # fmt: skip
    body: list[str] = []
    for problem, (heading, unit, meaning) in PROBLEMS.items():
        by: dict[str, list[Finding]] = defaultdict(list)
        for f in every:
            if f.problem == problem:
                by[f.source_id].append(f)
        worst = sorted((main_finding(fs) for fs in by.values()),
                       key=lambda f: (-f.count, f.source_id))  # fmt: skip
        lines.append(f"| {heading} | {len(worst):,} | {sum(f.count for f in worst):,} {unit} |")
        if not worst:
            continue
        body += ["", f"## {heading}", "", meaning, "", f"| Source | {unit.capitalize()} | Where |",
                 "|---|---:|---|"]  # fmt: skip
        for f in worst[:top]:
            where = ": ".join(x for x in (f.table, f.detail) if x)
            body.append(f"| {f.source_id} | {f.count:,} | {where} |")
        if len(worst) > top:
            body.append(f"\n{len(worst) - top:,} more are in the CSV.")
    apart = [s["source_id"] for s in scans
             if s["source_id"] in OTHER_DATE and s.get("dates", {}).get("wrong_parts")]  # fmt: skip
    if apart:
        body += ["", "## Looked into and not counted as wrong dates", ""]
        body += [f"- {sid}: {OTHER_DATE[sid]}." for sid in apart]
    return "\n".join(lines + body) + "\n"


def write_csv(scans: list[dict[str, Any]], path: Path) -> int:
    """Every finding, worst problem first. Returns how many."""
    order = {p: i for i, p in enumerate(PROBLEMS)}
    rows = sorted((f for s in scans for f in findings(s)),
                  key=lambda f: (order[f.problem], -f.count, f.source_id, f.table))  # fmt: skip
    with path.open("w", newline="") as fh:
        out = csv.writer(fh, lineterminator="\n")
        out.writerow(["problem", "source_id", "table", "count", "unit", "detail"])
        for f in rows:
            out.writerow([f.problem, f.source_id, f.table, f.count, PROBLEMS[f.problem][1],
                          f.detail])  # fmt: skip
    return len(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.quality.stored")
    ap.add_argument("--out", type=Path, default=OUT)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sc = sub.add_parser("scan", help=f"read storage ({CONNECTIONS} connections at most)")
    sc.add_argument("--only", nargs="*", default=[], help="these source ids, scanned again")
    sc.add_argument("--every-part", action="store_true", help="every file of the dated tables")
    cd = sub.add_parser("count-dates", help="count the rows behind each wrong-date finding")
    cd.add_argument("--only", nargs="*", default=[])
    rp = sub.add_parser("report", help="the findings, worst first, as Markdown and CSV")
    rp.add_argument("--to", type=Path, required=True, help="path of the .md (the .csv goes beside)")
    args = ap.parse_args(argv)
    if args.cmd == "report":
        scans = load(args.out)
        args.to.write_text(report(scans))
        print(
            f"{write_csv(scans, args.to.with_suffix('.csv')):,} findings in {len(scans):,} sources"
        )
        return 0
    store = Store(base_url=os.environ.get("SUPABASE_STORAGE_URL", DEFAULT_URL),
                  key=os.environ.get("SUPABASE_SECRET_KEY") or None,
                  log=lambda m: print(m, file=sys.stderr))  # fmt: skip
    if args.cmd == "count-dates":
        todo = [s for s in load(args.out) if s.get("dates", {}).get("wrong_parts")
                and "wrong_dates" not in s and s["source_id"] not in OTHER_DATE
                and (not args.only or s["source_id"] in args.only)]  # fmt: skip
        with ThreadPoolExecutor(CONNECTIONS) as pool:
            for s, n in zip(todo, pool.map(lambda s: count_wrong_dates(s, store), todo),
                            strict=True):  # fmt: skip
                s["wrong_dates"] = n
                write_whole(args.out / f"{s['source_id']}.json",
                            json.dumps(s, indent=1, sort_keys=True))  # fmt: skip
        return 0
    return 1 if scan(store, args.out, args.only, args.every_part, datetime.now(UTC)) else 0


if __name__ == "__main__":
    raise SystemExit(main())
