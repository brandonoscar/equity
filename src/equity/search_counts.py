"""How searches end, counted by tool and reason: found, empty, not covered, failed.

    uv run python -m equity.search_counts [--days 30]

One line per search in data/derived/search_counts.jsonl (git-ignored): the day, the tool, how
it ended and the reason, a fixed word such as `source_not_loaded` or an error's type. What was
searched for is never kept: no name, address, ref, argument, message or time of day.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

COUNTS = Path("data/derived/search_counts.jsonl")
ENDS = ("found", "nothing_found", "not_covered", "error")


def add(path: Path, tool: str, end: str, reason: str = "") -> None:
    """Append one search. A count that cannot be written is dropped, never the answer."""
    if end not in ENDS:
        raise ValueError(f"unknown end {end!r}")
    row = {"day": datetime.now(UTC).date().isoformat(), "tool": tool, "end": end,
           "reason": reason}  # fmt: skip
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("ab+") as f:
            f.seek(0, 2)
            if f.tell() and f.seek(-1, 2) and f.read(1) != b"\n":  # a write cut off, a full disk
                f.write(b"\n")
            f.write(json.dumps(row).encode() + b"\n")
    except OSError:
        return


def _read(path: Path) -> tuple[list[dict[str, str]], int]:
    """The searches counted, and how many lines were not whole."""
    rows, broken = [], 0
    text = path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""
    for line in text.splitlines():
        try:
            r = json.loads(line)
            date.fromisoformat(r["day"])
            rows.append({k: str(r[k]) for k in ("day", "tool", "end", "reason")})
        except (ValueError, KeyError, TypeError):
            broken += bool(line.strip())
    return rows, broken


def summary(path: Path, since: date | None = None) -> list[tuple[str, str, str, int]]:
    """(tool, end, reason, searches), the most first. A line that is not whole is left out."""
    n = Counter((r["tool"], r["end"], r["reason"]) for r in _read(path)[0]
                if since is None or date.fromisoformat(r["day"]) >= since)  # fmt: skip
    return [(*k, c) for k, c in sorted(n.items(), key=lambda kv: (-kv[1], kv[0]))]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.search_counts")
    ap.add_argument("--days", type=int, help="only the last N days")
    ap.add_argument("--file", type=Path, default=COUNTS)
    a = ap.parse_args(argv)
    since = datetime.now(UTC).date() - timedelta(days=a.days) if a.days else None
    rows = summary(a.file, since)
    for tool, end, reason, n in rows:
        print(f"{n:>8,}  {tool:20} {end:14} {reason}")
    print(f"{sum(r[3] for r in rows):>8,}  searches")
    if broken := _read(a.file)[1]:
        print(f"{broken:>8,}  lines not whole, left out")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
