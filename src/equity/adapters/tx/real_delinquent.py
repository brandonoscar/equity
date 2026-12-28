"""Real County, TX delinquent tax roll: the tax office's PDF, one block per account.

'DELINQUENT TAX ROLL IN OWNER ORDER' (run 2026-12-15: tax years 1999 to 2025, 419 pages, 448
accounts). A block opens with 'Acct:' and 'Owner:', then the legal description on the left and the
mailing lines on the right, then rows of taxing unit, year, property type, levy and balance, and
ends in 'Totals:'. The report leaves a cell blank when it equals the one above it and prints a
year once per type of value (land, improvement), so its rows can't be added up for every account:
the amount is the account's printed total. The balance is unpaid tax: no penalty or interest.
Accounts paying under Senate Bill 247 are left out by the office.

Cells are read by their place on the page. The last page prints the grand total and the number of
accounts; a reading that does not equal both raises.
"""

from __future__ import annotations

import io
import re
from collections.abc import Iterator
from decimal import Decimal
from typing import Any

from pdfminer.high_level import extract_pages
from pdfminer.layout import LTTextContainer, LTTextLine

MONEY = re.compile(r"-?[0-9,]+\.[0-9]{2}")
CITY = re.compile(r"(.*?),\s*([A-Z]{2})\s+(\d{5})?.*")  # a mailing block's last line
HEADS = 665  # points from the page's foot: the title and column heads are above
Row = list[tuple[float, str]]  # (left edge, text), left to right


def _rows(pdf: bytes) -> Iterator[Row]:
    """The lines of text below each page's heads, top to bottom; cells within 4 points of each
    other's height are one row (rows are 11 or more apart)."""
    for page in extract_pages(io.BytesIO(pdf)):
        cells = [(line.y0, line.x0, line.get_text().strip())
                 for box in page if isinstance(box, LTTextContainer)
                 for line in box if isinstance(line, LTTextLine)]  # fmt: skip
        top = 0.0
        row: Row = []
        for y, x, text in sorted(cells, reverse=True):
            if y >= HEADS or not text:
                continue
            if row and top - y > 4:
                yield sorted(row)
                row = []
            if not row:
                top = y
            row.append((x, text))
        if row:
            yield sorted(row)


def _between(row: Row, left: float, right: float) -> str:
    return " ".join(t for x, t in row if left <= x < right)


def _money(row: Row) -> Decimal | None:
    """The balance column: the rightmost amount."""
    text = _between(row, 505, 700)
    return Decimal(text.replace(",", "")) if MONEY.fullmatch(text) else None


def real_accounts(pdf: bytes) -> list[dict[str, Any]]:
    """Every account: number, owner, mailing lines, legal description, years owed, balance."""
    out: list[dict[str, Any]] = []
    account: dict[str, Any] | None = None
    grand: Decimal | None = None
    count = -1
    ending = False
    for row in _rows(pdf):
        first = _between(row, 0, 60)
        if _between(row, 0, 50) == "Acct:":
            if account is not None:
                raise ValueError(f"real_accounts: account {len(out) + 1} has no total")
            account = {"account": _between(row, 50, 200), "owner": _between(row, 255, 700),
                       "mail": [], "legal": [], "years": set()}  # fmt: skip
        elif first == "Grand Totals:":
            ending = True
        elif ending and grand is None and _money(row) is not None:
            grand = _money(row)
        elif first == "Number of Accounts:":
            count = int(_between(row, 100, 300).replace(",", ""))
        elif account is None:
            continue
        elif _between(row, 370, 440) == "Totals:":
            balance = _money(row)
            if balance is None or not account["years"]:
                raise ValueError(f"real_accounts: account {len(out) + 1} has no total or year")
            out.append({**account, "balance": balance, "years": sorted(account["years"])})
            account = None
        elif re.fullmatch(r"(?:19|20)\d\d", _between(row, 60, 75)):
            account["years"].add(int(_between(row, 60, 75)))
        elif not account["years"]:  # above the first row of tax
            account["legal"].append(_between(row, 50, 255))
            account["mail"].append(_between(row, 255, 700))
    got = sum((a["balance"] for a in out), Decimal(0))
    if account is not None or (len(out), got) != (count, grand):
        raise ValueError(f"real_accounts: read {len(out)} accounts and {got}, the roll prints "
                         f"{count} and {grand}")  # fmt: skip
    return out
