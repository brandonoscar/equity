"""The generated coverage pages: built from the configs, never committed (equity.coverage_pages)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from equity import coverage_pages
from equity.adapters.registry import REGISTRY
from equity.coverage import STATES

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def pages() -> dict[str, str]:
    return coverage_pages.pages()


def test_every_page_is_written_as_built(
    pages: dict[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Built twice, the pages are the same byte for byte, and the command writes that text."""
    assert coverage_pages.main(["--out", str(tmp_path)]) == 0
    assert {p.name: p.read_text(encoding="utf-8") for p in tmp_path.iterdir()} == pages


def test_the_pages_hold_every_source_and_state(pages: dict[str, str]) -> None:
    by_county = pages["coverage_by_county.md"]
    missing = [c.source_id for c in REGISTRY if f"`{c.source_id}`" not in by_county]
    assert missing == []
    for name in ("gaps.md", "coverage.md"):
        assert [s for s in STATES if f"| {s}" not in pages[name]] == [], name
    assert pages["categories.md"].startswith("# Opportunity categories: coverage")


def test_the_pages_are_not_committed(pages: dict[str, str]) -> None:
    """A committed copy puts every branch that adds a source in conflict with the next one."""
    names = [f"docs/{n}" for n in pages]
    tracked = subprocess.run(["git", "ls-files", "--", *names], cwd=ROOT,  # noqa: S603, S607
                             capture_output=True, text=True, check=True).stdout.split()  # fmt: skip
    assert tracked == [], "git rm --cached them; `make pages` writes them locally"
    ignored = (ROOT / ".gitignore").read_text().split()
    assert [n for n in names if f"/{n}" not in ignored] == []
