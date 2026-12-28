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
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    except OSError:
        return


def summary(path: Path, since: date | None = None) -> list[tuple[str, str, str, int]]:
    """(tool, end, reason, searches), the most first."""
    if not path.exists():
        return []
    rows = (json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip())
    n = Counter((r["tool"], r["end"], r["reason"]) for r in rows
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
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
