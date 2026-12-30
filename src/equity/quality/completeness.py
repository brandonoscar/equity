"""Every stored day a county site cut short, ranked by county.

    uv run python -m equity.quality.completeness scan [source_id ...]   # resumable
    uv run python -m equity.quality.completeness report --to docs/short_days.md   # and .csv

An adapter that reads fewer documents than the site counted, or an answer as long as the site
allows, says so in a data_issue. This is what reads those warnings. It also looks for the days no
warning marks, from the counts in the build records:

  warned    the adapter's own warning (SHORT_CODES) is stored with the day
  pinned    several days hold exactly the same round number of records, far more of them than hold
            a number near it: the read stopped there; or they pile up just under one and all but
            stop beyond it: the read stopped there and the loader dropped repeats
  empty     a working day stored with nothing, whose neighbours normally hold several records

Apart from these, and never counted with them, are the days that cannot be told (UNSURE_CODES).

A pinned or empty day is a suspicion (a closed office looks the same) until the day is read again.
Nothing in storage is changed. At most `workers` requests are open at once, and a scan stops asking
for warning files once it has read `max_mb`; a source it stops in is left for the next run.
"""

from __future__ import annotations

import argparse
import csv
import inspect
import json
import os
import sys
import tempfile
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

import duckdb

from equity.lake_sync import BUNDLE, DEFAULT_URL, Store, write_whole
from equity.quality.footers import CONNECTIONS, StoredTail, spread
from equity.quality.stored import PLANNED_BY, empty_days, window

OUT = Path("data") / "derived" / "completeness"

# Every warning an adapter stores when a search gave less than the site holds. A test reads the
# adapters for others that look like one (tests/test_completeness.py).
SHORT_CODES: dict[str, str] = {
    "search_capped": "the answer was as long as the site allows",
    "day_capped": "the answer was as long as the site allows",
    "search_at_result_cap": "the answer was as long as the site allows",
    "search_too_large": "the site refused the search as too large",
    "search_unanswered": "the site did not answer part of the search",
    "search_more_pages_not_read": "the site had more pages",
    "day_list_paginated": "the site had more pages",
    "search_rows_missing": "fewer rows read than the site counted",
    "day_rows_missing": "fewer rows read than the site counted",
    "result_count_mismatch": "rows read differ from the site's count",
    "day_types_unread": "the site could not search some document types",
    "unparsed_result_rows": "some rows of the answer could not be read",
    "unparsed_rows": "some rows of the answer could not be read",
    "record_count_mismatch": "rows read differ from the site's count",
}  # fmt: skip

# Stored days that do not say whether they are whole. Not short days, and nothing known missing.
UNSURE_CODES: dict[str, str] = {
    "rows_read_unknown": "fewer rows kept than the site counted; types never stored may be all",
}

# What the adapters call the site's count and the rows read, in a warning's detail.
SITE_COUNT = ("total", "records_total", "count")
ROWS_READ = ("read", "listed", "rows_read", "rows")

ROUND = 50  # sites stop at a multiple of this
PIN_FROM = 50
PIN_DAYS = 3  # this many days at one number...
PIN_TIMES = 5  # ...and this many times as many as hold a number close to it
CLIFF_DAYS = 15  # this many days just under a number...
CLIFF_TIMES = 4  # ...and this many times as many as lie just past it
FILE_LIMIT = 1 << 20  # one warning file is a few KB; asked for this much, or its size if larger
SAMPLE = 200  # parts read of a source whose warnings are too large to read whole


@dataclass(frozen=True)
class Short:
    source_id: str
    day: str  # the partition: a day, or the first day of a longer one
    why: str  # warned, pinned or empty
    code: str = ""
    stored: int = 0
    site: int | None = None  # what the site counted, where the warning says
    read: int | None = None

    @property
    def missing(self) -> int:
        """Rows the site counted and the adapter did not read; 0 when not known."""
        if self.site is None or self.read is None:
            return 0
        return max(0, self.site - self.read)


def _first(detail: Mapping[str, Any], names: Iterable[str]) -> int | None:
    for n in names:
        v = detail.get(n)
        if isinstance(v, int) and not isinstance(v, bool):
            return v
        if isinstance(v, str) and v.isdigit():
            return int(v)
    return None


def warned(source_id: str, day: str, stored: int, issues: Iterable[tuple[str, str]]) -> list[Short]:
    """The warnings among one part's (issue_code, detail as JSON), one per code: a day searched
    in several pieces has its pieces' numbers added up."""
    out: dict[str, Short] = {}
    for code, raw in issues:
        if code not in SHORT_CODES:
            continue
        try:
            detail = json.loads(raw or "{}")
        except ValueError:
            detail = {}
        if not isinstance(detail, dict):
            detail = {}
        site, read = _first(detail, SITE_COUNT), _first(detail, ROWS_READ)
        if code.startswith("unparsed_"):  # its `rows` are the ones not read
            read = None
        gone = detail.get("missing")
        if read is None and site is not None and isinstance(gone, int):
            read = site - gone
        had = out.get(code)
        if had is not None:
            site = None if site is None or had.site is None else site + had.site
            read = None if read is None or had.read is None else read + had.read
        out[code] = Short(source_id, day, "warned", code, stored, site, read)
    return list(out.values())


def pins(counts: Iterable[int]) -> dict[int, int]:
    """{number: days} of the round numbers the days stop at: at least PIN_DAYS days hold exactly
    that many, PIN_TIMES as many as hold each number near it on average, and fewer go past it (a
    site that stops at n gives more only when it is asked in parts)."""
    seen = Counter(counts)
    out = {}
    for n, days in seen.items():
        if n < PIN_FROM or n % ROUND or days < PIN_DAYS:
            continue
        reach = max(5, n // 20)
        near = sum(seen[n + d] + seen[n - d] for d in range(1, reach + 1)) / (2 * reach)
        past = sum(d for m, d in seen.items() if m > n)
        if days >= PIN_TIMES * near and past < days:
            out[n] = days
    return dict(sorted(out.items()))


def cliffs(counts: Iterable[int]) -> dict[int, range]:
    """{number: the counts just under it} where days pile up to a round number and all but stop
    beyond it: a site stops at 50, the loader drops a repeat or two, and the day is stored as 48.
    Unlike a county that is simply small, its days get more common up to the number."""
    seen = Counter(counts)
    out = {}
    for n in range(PIN_FROM, max(seen, default=0) + ROUND, ROUND):
        reach = max(5, n // 50)
        under = range(n - reach + 1, n + 1)
        pile = sum(seen[m] for m in under)
        before = sum(seen[m - reach] for m in under)
        past = sum(seen[m + reach] for m in under)
        if pile >= CLIFF_DAYS and pile >= CLIFF_TIMES * past and pile > before:
            out[n] = under
    return out


@cache
def _module_codes(module: str) -> frozenset[str]:
    text = inspect.getsource(sys.modules[module])
    return frozenset(c for c in (*SHORT_CODES, *UNSURE_CODES) if f'"{c}"' in text)


def codes_of(source_id: str) -> frozenset[str]:
    """The warnings this source's adapter can store; none for one no longer registered."""
    from equity.adapters.registry import by_source_id

    try:
        cls = by_source_id(source_id)
    except KeyError:  # not on this branch: its build record is still read
        return frozenset()
    modules = {k.__module__ for k in cls.__mro__ if k.__module__.startswith("equity.")}
    return frozenset().union(*(_module_codes(m) for m in sorted(modules)))


def _issues(files: Mapping[str, bytes]) -> dict[str, list[tuple[str, str]]]:
    """{part: [(issue_code, detail)]} of the short and unsure rows in downloaded files."""
    out: dict[str, list[tuple[str, str]]] = defaultdict(list)
    if not files:
        return out
    with tempfile.TemporaryDirectory() as tmp:
        for name, body in files.items():
            (Path(tmp) / f"{name}.parquet").write_bytes(body)
        rows = duckdb.connect().execute(
            "SELECT parse_filename(filename, true), issue_code, CAST(detail AS VARCHAR) "
            "FROM read_parquet(?, filename = true, union_by_name = true) "
            "WHERE superseded_at IS NULL AND list_contains(?, issue_code)",
            [f"{tmp}/*.parquet", sorted({*SHORT_CODES, *UNSURE_CODES})]).fetchall()  # fmt: skip
    for name, code, detail in rows:
        out[name].append((code, detail))
    return out


@dataclass
class Budget:
    """Bytes of warning files a whole scan may still download."""

    left: float


def scan_source(
    source_id: str,
    store: Store,
    read: Callable[[str, int], bytes],
    today: date,
    budget: Budget,
    codes: frozenset[str] | None = None,
    workers: int = CONNECTIONS,
    big_mb: float = 100,
) -> dict[str, Any]:
    """The short days of one stored source built by date."""
    bundle: dict[str, str] = json.loads(store.download(f"{source_id}/{BUNDLE}"))
    parts: dict[str, tuple[date, date, dict[str, int]]] = {}
    for k, v in bundle.items():
        if k.startswith("_parts/"):
            mark = json.loads(v)
            if (w := window(mark.get("params") or {})) is not None:
                parts[Path(k).stem] = (*w, mark["counts"])
    out: dict[str, Any] = {"source_id": source_id, "parts": len(parts), "short": []}
    if not parts:
        return out
    totals = {t: sum(c.get(t, 0) for _, _, c in parts.values()) for t, _ in PLANNED_BY}
    table = max(totals, key=lambda t: totals[t])
    held = {p: c.get(table, 0) for p, (_, _, c) in parts.items()}
    out |= {"table": table, "records": totals[table]}
    found: list[Short] = []

    # 1. the adapters' own warnings
    can = codes_of(source_id) if codes is None else codes
    asked = sorted(p for p, (_, _, c) in parts.items() if can and c.get("data_issue"))
    out |= {"warning_parts": len(asked), "warning_parts_read": 0, "cut_off": False}
    unsure: set[str] = set()
    if asked:
        listed, _ = store.list_files(f"{source_id}/data_issue")
        size = {p: listed[f"{p}.parquet"][0] for p in asked if f"{p}.parquet" in listed}
        want = sorted(size)
        if sum(size.values()) > big_mb * 1e6:  # the fullest days are where a limit is met
            full = sorted(want, key=lambda p: -held[p])[:SAMPLE]
            want = sorted({*full, *spread(want, SAMPLE)})
        with ThreadPoolExecutor(workers) as pool:
            for i in range(0, len(want), 400):
                batch = want[i : i + 400]
                cost = sum(size[p] for p in batch)
                if cost > budget.left:
                    out["cut_off"] = True
                    break
                budget.left -= cost
                keys = [f"{source_id}/data_issue/{p}.parquet" for p in batch]
                whole = [max(FILE_LIMIT, size[p]) for p in batch]
                got = dict(zip(batch, pool.map(read, keys, whole), strict=True))
                for p, issues in _issues(got).items():
                    found += warned(source_id, parts[p][0].isoformat(), held[p], issues)
                    if any(code in UNSURE_CODES for code, _ in issues):
                        unsure.add(parts[p][0].isoformat())
                out["warning_parts_read"] += len(batch)

    out["unsure"] = sorted(unsure)

    # 2. days that stop at one round number, or pile up just under it
    stop, under = pins(held.values()), cliffs(held.values())
    out["pins"] = {str(n): d for n, d in stop.items()}
    out["cliffs"] = {str(n): sum(h in r for h in held.values()) for n, r in under.items()}
    for p, n in held.items():
        day = parts[p][0].isoformat()
        if (at := next((c for c, r in under.items() if n in r), None)) is not None:
            found.append(Short(source_id, day, "pinned", f"at or just under {at}", n))
        elif n in stop:
            found.append(Short(source_id, day, "pinned", f"stops at {n}", n))

    # 3. working days with nothing, among days that have something
    days = {a: held[p] for p, (a, b, _) in parts.items() if a == b}
    found += [Short(source_id, d.isoformat(), "empty")
              for d in empty_days(days, today - timedelta(7))]  # fmt: skip
    out["short"] = [asdict(s) for s in sorted(found, key=lambda s: (s.day, s.why, s.code))]
    return out


def scan(store: Store, out: Path, only: list[str], today: date, max_mb: float,
         workers: int = CONNECTIONS) -> int:  # fmt: skip
    """Scan each source not yet in `out`. Returns how many could not be read. One whose warnings
    were cut off by `max_mb` is not kept: the next run reads it."""
    out.mkdir(parents=True, exist_ok=True)
    ids = only or [s for s in store.list_dir("")[1] if "." in s]
    read, budget, failed = StoredTail(store), Budget(max_mb * 1e6), 0
    left = 0
    for sid in sorted(s for s in ids if not (out / f"{s}.json").exists()):
        try:
            found = scan_source(sid, store, read, today, budget, workers=workers)
        except Exception as exc:  # one source must not stop the others
            print(f"{sid}: not scanned: {exc}", file=sys.stderr, flush=True)
            failed += 1
            continue
        if found.get("cut_off"):
            left += 1
            continue
        write_whole(out / f"{sid}.json", json.dumps(found, indent=1, sort_keys=True))
    print(f"{max_mb - budget.left / 1e6:,.0f} MB of warnings read")
    if left:
        print(f"{left} sources left for the next run: {max_mb:,.0f} MB is the limit of one")
    return failed


def missing(short: Iterable[Short]) -> int:
    """Rows known missing in all: a day whose adapter stores two warnings counts once."""
    by_day: dict[str, int] = {}
    for s in short:
        by_day[s.day] = max(by_day.get(s.day, 0), s.missing)
    return sum(by_day.values())


def shorts(found: Mapping[str, Any]) -> list[Short]:
    return [Short(**s) for s in found["short"]]


def _rank(found: Mapping[str, Any]) -> tuple[int, int, int, str]:
    s = shorts(found)
    by = Counter(x.why for x in s)
    return (-missing(s), -len({x.day for x in s if x.why != "empty"}),
            -by["empty"], found["source_id"])  # fmt: skip


def report(scans: list[dict[str, Any]], today: date) -> str:
    """One row per source with a short day, worst first, as Markdown."""
    hit = sorted((s for s in scans if s["short"]), key=_rank)
    dated = [s for s in scans if s["parts"]]
    partly = [s for s in dated if s.get("warning_parts_read", 0) < s.get("warning_parts", 0)]
    lines = [
        "# Days a county site cut short", "",
        f"Read {today.isoformat()} by `python -m equity.quality.completeness`, which changes "
        f"nothing in storage. {len(dated):,} sources built by date, "
        f"{sum(s['parts'] for s in dated):,} days or periods; {len(hit):,} sources have a short "
        "one. Every day is in the CSV beside this page.", "",
        "- **Warned**: the loader itself noted that the site held more, or that the answer was as "
        "long as the site allows.",
        "- **Pinned**: days that stop at one round number, or pile up just under it with next to "
        "none beyond. Not every such day is short.",
        "- **Empty**: a working day with nothing, among days that hold several. A closed office "
        "looks the same.",
        "- **Known missing**: rows the site counted and the loader did not read. Some sites count "
        "a row per name, so a document can be several. Blank where the site gives no count, which "
        "does not mean none.", "",
        "| Source | Warned | Pinned | Empty | Known missing | Days read | What the loader said |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]  # fmt: skip
    for s in hit:
        x = shorts(s)
        said = Counter(SHORT_CODES[i.code] for i in x if i.why == "warned")
        say = [f"{m} ({n:,})" for m, n in said.most_common()]
        near = s.get("cliffs", {})
        say += [f"{d:,} days lie at or just under {int(n):,}" for n, d in near.items()]
        say += [f"{d:,} days stop at {int(n):,}" for n, d in s.get("pins", {}).items()
                if n not in near]  # fmt: skip
        days = {w: len({i.day for i in x if i.why == w}) for w in ("warned", "pinned", "empty")}
        cells = [f"{days[w]:,}" if days[w] else "" for w in ("warned", "pinned", "empty")]
        gone = missing(x)
        lines.append(f"| `{s['source_id']}` | {' | '.join(cells)} | {f'{gone:,}' if gone else ''} "
                     f"| {s['parts']:,} | {'; '.join(say)} |")  # fmt: skip
    unsure = sorted((s for s in scans if s.get("unsure")), key=lambda s: str(s["source_id"]))
    if unsure:
        lines += ["", "## Cannot be told", "",
                  "Stored before the loader kept how many rows it read. The site counted more than "
                  "were kept; the rest may be documents never stored on purpose. Not short days, "
                  "and nothing here is counted above.", ""]  # fmt: skip
        lines += [f"- `{s['source_id']}`: {len(s['unsure']):,} days, {s['unsure'][0]} to "
                  f"{s['unsure'][-1]}" for s in unsure]  # fmt: skip
    if partly:
        lines += ["", "## Warnings read in part", "",
                  "Their warning files are large, so the fullest days and an even spread of the "
                  "rest were read.", ""]  # fmt: skip
        lines += [f"- `{s['source_id']}`: {s['warning_parts_read']:,} of {s['warning_parts']:,}"
                  for s in sorted(partly, key=lambda s: str(s["source_id"]))]  # fmt: skip
    return "\n".join(lines) + "\n"


def write_csv(scans: list[dict[str, Any]], path: Path) -> int:
    """Every short day: dates and counts only. Returns how many."""
    rows = [x for s in sorted(scans, key=_rank) for x in shorts(s)]
    with path.open("w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["source_id", "day", "why", "warning", "stored", "site_count", "rows_read"])
        for x in rows:
            site, read = ("" if v is None else v for v in (x.site, x.read))
            w.writerow([x.source_id, x.day, x.why, x.code, x.stored, site, read])
    return len(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.quality.completeness")
    ap.add_argument("--out", type=Path, default=OUT)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sc = sub.add_parser("scan", help="read the build records and warnings in storage")
    sc.add_argument("only", nargs="*", help="these source ids (default: every one)")
    sc.add_argument("--max-mb", type=float, default=1000, help="most warning files to download")
    sc.add_argument("--workers", type=int, default=CONNECTIONS)
    rp = sub.add_parser("report", help="the short days, worst county first")
    rp.add_argument("--to", type=Path, required=True, help="path of the .md (the .csv goes beside)")
    args = ap.parse_args(argv)
    today = datetime.now(UTC).date()
    if args.cmd == "report":
        scans = [json.loads(p.read_text()) for p in sorted(args.out.glob("*.json"))]
        args.to.write_text(report(scans, today))
        n = write_csv(scans, args.to.with_suffix(".csv"))
        print(f"{n:,} findings in {sum(1 for s in scans if s['short']):,} sources")
        return 0
    store = Store(base_url=os.environ.get("SUPABASE_STORAGE_URL", DEFAULT_URL),
                  key=os.environ.get("SUPABASE_SECRET_KEY") or None,
                  log=lambda m: print(m, file=sys.stderr))  # fmt: skip
    return 1 if scan(store, args.out, args.only, today, args.max_mb, args.workers) else 0


if __name__ == "__main__":
    raise SystemExit(main())
