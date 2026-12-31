"""pdf_rows wrap_around: a cell wrapped onto the line above its row, or above and below it."""

from __future__ import annotations

from equity.adapters.pdf_lists import pdf_rows

from .test_liens import _pdf

HEADER = [(10, 700, "APN"), (100, 700, "Assessee"), (300, 700, "Amount")]


def _rows(lines: list[tuple[int, int, str]]) -> list[tuple[str, str]]:
    found = pdf_rows(
        _pdf([*HEADER, *lines]), ["apn", "name", "amount"], [90, 290], "APN",
        require={"apn": "^[0-9]+$"}, wrap_around="name",
    )  # fmt: skip
    return [(r["apn"], r["name"]) for r in found]


def test_a_name_started_on_the_line_above_goes_to_the_row_under_it() -> None:
    assert _rows([
        (10, 680, "1"), (100, 680, "ROE ANN"), (300, 680, "5.00"),
        (100, 665, "DOE JANE &"),
        (10, 650, "2"), (100, 650, "DOE JOHN"), (300, 650, "6.00"),
        (10, 635, "3"), (100, 635, "POE AL"), (300, 635, "7.00"),
    ]) == [("1", "ROE ANN"), ("2", "DOE JANE & DOE JOHN"), ("3", "POE AL")]  # fmt: skip


def test_a_centered_name_takes_one_line_above_and_one_below() -> None:
    assert _rows([
        (100, 685, "DOE JANE &"), (10, 680, "1"), (300, 680, "5.00"), (100, 675, "DOE JOHN"),
        (100, 665, "ROE ANN &"), (10, 660, "2"), (300, 660, "6.00"), (100, 655, "ROE BOB"),
        (10, 640, "3"), (100, 640, "POE AL"), (300, 640, "7.00"),
    ]) == [("1", "DOE JANE & DOE JOHN"), ("2", "ROE ANN & ROE BOB"), ("3", "POE AL")]  # fmt: skip
