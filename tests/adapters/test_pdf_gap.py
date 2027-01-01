"""pdf_columns gap: cells that nearly touch are cut apart (pdf_engine pdfminer)."""

from __future__ import annotations

from equity.adapters.pdf_lists import pdf_rows
from equity.adapters.pdf_table import pdf_engine

from .test_liens import _pdf, _trailed

BUYER = "TESTBUYER REALTY & ASSOCIATES LLC"
OWNER_X = 100 + 6 * len(BUYER) + 0.7  # 6 points a glyph at size 10, then a 0.7 point space
WIDTHS = b"/FirstChar 32/LastChar 122/Widths [" + b"600 " * 91 + b"]/ToUnicode"


def _rows(gap: float) -> list[dict[str, str]]:
    page = _trailed(_pdf([
        (10, 700, "Sale"), (100, 700, "Purchaser"), (OWNER_X, 700, "Owner"),
        (10, 680, "10/5/2021"), (100, 680, BUYER), (OWNER_X, 680, "TESTOWNER, MARY"),
    ])).replace(b"/ToUnicode", WIDTHS)  # fmt: skip
    with pdf_engine("pdfminer"):
        return pdf_rows(page, ["sale", "buyer", "owner"], [90, OWNER_X - 5], "Sale", gap=gap)


def test_a_long_cell_that_almost_reaches_the_next_one_is_cut_from_it() -> None:
    whole = {"sale": "10/5/2021", "buyer": BUYER, "owner": "TESTOWNER, MARY"}
    assert _rows(0.05) == [whole]
    assert _rows(1.0) == [whole | {"buyer": f"{BUYER}TESTOWNER, MARY", "owner": ""}]
