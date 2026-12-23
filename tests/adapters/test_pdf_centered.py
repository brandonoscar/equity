"""Rows whose cells are centred up and down on their baseline (equity.adapters.pdf_centered)."""

from __future__ import annotations

from typing import Any

import pytest

from equity.adapters import pdf_centered
from equity.adapters.pdf_centered import CenteredTableError, centered_rows, split_lines
from equity.adapters.pdf_table import Text

SPEC: dict[str, Any] = {
    "anchor": {"x": [0, 30], "pattern": r"\d{5}"},
    "wrapped": {"name": "owner", "center": [198, 202], "x": [100, 300]},
    "line_gap": [8.5, 11.5],
    "page": [40, 580],
    "columns": {"docket": [0, 30], "address": [300, 400], "amount": [400, 500]},
    "fields": {"amount": r"([0-9,]+\.\d{2})$"},
    "require": ["docket", "owner", "amount"],
}


def _run(y: float, x: float, end: float, text: str) -> Text:
    return Text(x, y, text, 1, end)


def _row(y: float, docket: str, amount: str) -> list[Text]:
    return [_run(y, 5, 25, docket), _run(y, 450, 480, amount)]


def _read(monkeypatch: pytest.MonkeyPatch, runs: list[Text]) -> list[dict[str, str]]:
    monkeypatch.setattr(pdf_centered, "page_texts", lambda pdf, advance: runs)
    head, *rows = centered_rows(b"", SPEC)
    return [dict(zip(head, r, strict=True)) for r in rows]


def test_a_wrapped_name_goes_to_the_row_it_is_centred_on(monkeypatch: pytest.MonkeyPatch) -> None:
    runs = [
        _run(590, 180, 220, "Name"),  # the page heading
        *_row(500, "00001", "10.00"), _run(499.9, 170, 230, "TESTOWNER ONE"),
        # four lines: the first stands nearer to the row above than to its own
        *_row(474, "00002", "20.00"),
        *[_run(474 + d, 170, 230, f"TESTOWNER TWO {n}")
          for d, n in ((15, "A"), (5, "B"), (-5, "C"), (-15, "D"))],
        *_row(440, "00003", "1,030."), _run(440, 480.2, 490, "11"),  # an amount in two runs
        _run(440, 160, 190, "TESTOWNER"), _run(440, 192, 240, "THREE"),  # and a name in two
        _run(440, 250, 290, "C/O TESTOWNER"),  # the next cell
        _run(440, 300, 380, "1 TEST ST"),
        *_row(410, "00004", "40.00"),
        _run(410, 150, 260, "TESTOWNER FOUR                C/O"),  # both cells in one run
        _run(415, 300, 380, "2 TEST ST"), _run(405, 300, 380, "APT 9"),
        *[_run(380 + d, 300, 380, "3 TEST ST") for d in (10, 0, -10)],
        *_row(380, "00005", "50.00"), _run(380, 170, 230, "TESTOWNER FIVE"),
        _run(370, 450, 480, "1,150.11"),  # the total, under the last row
        _run(20, 180, 220, "a footnote"),
    ]  # fmt: skip
    rows = _read(monkeypatch, runs)
    assert [(r["docket"], r["owner"], r["amount"]) for r in rows] == [
        ("00001", "TESTOWNER ONE", "10.00"),
        ("00002", "TESTOWNER TWO A TESTOWNER TWO B TESTOWNER TWO C TESTOWNER TWO D", "20.00"),
        ("00003", "TESTOWNER THREE", "1,030.11"),
        ("00004", "TESTOWNER FOUR", "40.00"),
        ("00005", "TESTOWNER FIVE", "50.00"),
    ]
    assert [r["address"] for r in rows] == [
        "",
        "",
        "1 TEST ST",
        "",
        "",
    ]  # two or three lines: left blank


def test_a_page_that_does_not_split_one_way_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    lost = [*_row(500, "00001", "10.00"), *_row(470, "00002", "20.00"),
            _run(470, 170, 230, "TESTOWNER TWO")]  # fmt: skip
    with pytest.raises(CenteredTableError, match="1 lines fit 2 rows in 0 ways"):
        _read(monkeypatch, lost)
    # a line halfway between two rows belongs to neither
    with pytest.raises(CenteredTableError, match="in 0 ways"):
        _read(monkeypatch, [*lost, _run(485, 170, 230, "TESTOWNER")])
    with pytest.raises(CenteredTableError, match="no \\['amount'\\]"):
        _read(monkeypatch, [_run(500, 5, 25, "00001"), _run(500, 170, 230, "TESTOWNER")])


def test_split_lines_counts_every_way_that_fits() -> None:
    assert split_lines([105, 95, 70], [100, 70], (8.5, 11.5), 1.0) == (1, [(0, 2), (2, 3)])
    # rows as close as lines: the middle line fits either row within a wide tolerance
    ways, _ = split_lines([110, 100, 90], [105, 95], (8.5, 11.5), 6.0)
    assert ways == 2
