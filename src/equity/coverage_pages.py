"""Write the four coverage pages from the configs and the adapter registry (no lake, no network):

    uv run python -m equity.coverage_pages                 # into docs/ (git-ignored there)
    uv run python -m equity.coverage_pages --out <dir>

  coverage.md            parcel data by state (equity.coverage)
  coverage_by_county.md  registered sources by county (equity.county_coverage)
  gaps.md                data layers by state (equity.gaps)
  categories.md          opportunity categories (equity.opportunities)

The pages are not committed. Every branch that adds a source changes their counts, so committed
copies put each open pull request in conflict with the next. `.github/workflows/pages.yml`
builds them after every merge to main and keeps the current ones on the branch `coverage-pages`.
"""

from __future__ import annotations

import argparse
import contextlib
import io
from collections.abc import Callable
from pathlib import Path

DOCS = Path(__file__).resolve().parents[2] / "docs"


def _text(write: Callable[[], int]) -> str:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = write()
    if code:
        raise RuntimeError(f"page generator failed ({code})")
    return out.getvalue()


def pages() -> dict[str, str]:
    """File name -> page text."""
    from equity import county_coverage, coverage, gaps, opportunities

    return {
        "coverage.md": _text(coverage.main),
        "coverage_by_county.md": _text(lambda: county_coverage.main([])),
        "gaps.md": _text(gaps.main),
        "categories.md": _text(lambda: opportunities.main(["--coverage"])),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.coverage_pages")
    ap.add_argument("--out", type=Path, default=DOCS)
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, text in pages().items():
        (args.out / name).write_text(text, encoding="utf-8", newline="\n")
        print(f"{args.out / name}: {text.count(chr(10)):,} lines")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
