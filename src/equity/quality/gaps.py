"""Long stretches a finished source holds next to nothing for, though every day was read.

    uv run python -m equity.quality.gaps [source_id ...] [--out DIR]

A site can answer "no records" for days it does hold (its index was being rebuilt), and a clerk can
change how judgments are written so that the adapter no longer sees them. Neither is an error: the
days are stored as read, with nothing. This finds them from the counts in the build records alone.

A source's days are added up by week (partitions of a month are taken as they are). A period is
quiet when it holds less than QUIET of what the RECENT periods before it held at the median; a run
of RUN quiet periods or more is reported. A run that lasts to the newest period is marked "still
going": the office may have stopped publishing, or judgments on new cases are yet to be entered.
What came before a source's first busy periods is not reported: older records are often few.

A run is a suspicion until one of its days is read again. Nothing in storage is changed. A build
that finishes prints its source's gaps as quality warnings (note_gaps). The build
records are kept in --out, and one already there is not downloaded again.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
from collections import defaultdict
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from equity.lake_sync import BUNDLE, DEFAULT_URL, Store
from equity.quality.stored import PLANNED_BY, window

OUT = Path("data") / "derived" / "gaps"

QUIET = 0.1
RECENT = 26
FIRST = 6  # periods needed before one can be called quiet
BUSY = 10  # records a period; a smaller source has quiet months of its own
RUN = {"week": 4, "month": 2}

Period = tuple[date, date, int]  # first day, last day, records


@dataclass(frozen=True)
class Gap:
    source_id: str
    table: str
    first: date
    last: date
    held: int
    usual: float  # records a period before it
    periods: int
    going: bool  # lasts to the newest period

    @property
    def missing(self) -> int:
        """About how many records are missing, if the usual number went on."""
        return max(0, round(self.usual * self.periods) - self.held)


def periods(days: Iterable[Period]) -> tuple[str, list[Period]]:
    """("week", whole weeks) of a source read by day, or ("month", its partitions) of one read by
    month. A week not read on every working day is left out: a load may still be under way."""
    found = sorted(days)
    if not found:
        return "week", []
    if statistics.median((b - a).days for a, b, _ in found) > 0:
        return "month", [p for p in found if 7 <= (p[1] - p[0]).days <= 31]
    weeks: dict[date, int] = defaultdict(int)
    read: dict[date, set[date]] = defaultdict(set)
    for day, last, n in found:
        if day == last:
            monday = day - timedelta(day.weekday())
            weeks[monday] += n
            if day.weekday() < 5:
                read[monday].add(day)
    return "week", [(m, m + timedelta(6), weeks[m]) for m in sorted(weeks) if len(read[m]) == 5]


def gaps(source_id: str, table: str, unit: str, found: list[Period]) -> list[Gap]:
    """The runs of quiet periods, oldest first."""
    busy: list[int] = []
    run: list[Period] = []
    out: list[Gap] = []

    def close(going: bool) -> None:
        if len(run) >= RUN[unit]:
            out.append(Gap(source_id, table, run[0][0], run[-1][1], sum(n for _, _, n in run),
                           statistics.median(busy[-RECENT:]), len(run), going))  # fmt: skip
        run.clear()

    for p in found:
        usual = statistics.median(busy[-RECENT:]) if len(busy) >= FIRST else 0
        if usual >= BUSY and p[2] < QUIET * usual:
            run.append(p)
            continue
        close(False)
        busy.append(p[2])
    close(True)
    return out


def of_source(source_id: str, bundle: Mapping[str, str]) -> list[Gap]:
    """The gaps in a source's build record, by the table that holds most of its rows; judgments
    are looked at too, since a court's cases can go on when its judgments are no longer read."""
    marks = [json.loads(v) for k, v in bundle.items() if k.startswith("_parts/")]
    dated = [(w, m["counts"]) for m in marks if (w := window(m.get("params") or {})) is not None]
    totals = {t: sum(c.get(t, 0) for _, c in dated) for t, _ in PLANNED_BY}
    tables = {max(totals, key=lambda t: totals[t]), "judgment"}
    out: list[Gap] = []
    for table in sorted(t for t in tables if totals[t]):
        unit, found = periods((a, b, c.get(table, 0)) for (a, b), c in dated)
        out += gaps(source_id, table, unit, found)
    return out


def note_gaps(out: Path) -> list[Gap]:
    """Log the gaps of a source just built in `out`: every day was read, so nothing else says it."""
    marks = {f"_parts/{p.name}": p.read_text() for p in (out / "_parts").glob("*.json")}
    found = of_source(out.name, marks)
    for g in found:
        end = " (to the newest day read)" if g.going else ""
        print(
            f"quality warning {out.name}: {g.first} to {g.last} hold {g.held:,} {g.table} records, "
            f"about {g.missing:,} fewer than usual{end}: "
            "read one of these days again",
            flush=True,
        )
    return found


def report(found: Iterable[Gap]) -> str:
    """One line per gap, the most records missing first."""
    lines = ["| Source | Table | From | To | Held | Missing, about | |",
             "|---|---|---|---|---:|---:|---|"]  # fmt: skip
    for g in sorted(found, key=lambda g: (-g.missing, g.source_id, g.first)):
        lines.append(f"| `{g.source_id}` | {g.table} | {g.first} | {g.last} | {g.held:,} "
                     f"| {g.missing:,} | {'still going' if g.going else ''} |")  # fmt: skip
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.quality.gaps")
    ap.add_argument("only", nargs="*", help="these source ids (default: every stored one)")
    ap.add_argument("--out", type=Path, default=OUT, help="where the build records are kept")
    ap.add_argument(
        "--offline",
        action="store_true",
        help="only the build records in --out (also a lake folder)",
    )
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    here = {p.stem for p in args.out.glob("*.json")}
    failed = 0
    if args.offline:
        # a loader's own lake folder (<id>/_state.json) will do too
        here |= {p.parent.name for p in args.out.glob(f"*/{BUNDLE}")}
        ids = sorted(args.only or here)
    else:
        store = Store(base_url=os.environ.get("SUPABASE_STORAGE_URL", DEFAULT_URL),
                      key=os.environ.get("SUPABASE_SECRET_KEY") or None,
                      log=lambda m: print(m, file=sys.stderr))  # fmt: skip
        ids = sorted(args.only or (s for s in store.list_dir("")[1] if "." in s))

        def fetch(sid: str) -> str | None:
            try:
                body = store.download(f"{sid}/{BUNDLE}")
            except Exception as exc:  # one source must not stop the others
                return f"{sid}: not read: {exc}"
            tmp = args.out / f"{sid}.tmp"
            tmp.write_bytes(body)
            tmp.replace(args.out / f"{sid}.json")
            return None

        with ThreadPoolExecutor(args.workers) as pool:
            for said in pool.map(fetch, (s for s in ids if s not in here)):
                if said is not None:
                    print(said, file=sys.stderr)
                    failed += 1
    found: list[Gap] = []
    for sid in ids:
        path = args.out / f"{sid}.json"
        if args.offline and not path.exists():
            path = args.out / sid / BUNDLE
        if path.exists():
            found += of_source(sid, json.loads(path.read_text()))
        elif args.offline:  # never "no gap" for a source that was not looked at
            print(f"{sid}: not read: no build record in {args.out}", file=sys.stderr)
            failed += 1
    print(report(found))
    print(f"\n{len(ids) - failed:,} sources read, {len({g.source_id for g in found}):,} with a gap")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
