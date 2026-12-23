"""Parser for the Jefferson County, TX Tax Office's notice of delinquent tax sale, for the lien
config `api: listing` (equity.adapters.sale_listings.PARSERS, `jeffco_sales`): a text PDF
with one block of lines per property under seven columns, the header repeated on every page:

    1 | 23DCCV0001    | 000000-000- | TEST ISD, ET | Lot 1 in Block 2 | $60,000.00  | $21,000.00
      | 12/07/2023 | 000000-00000| AL VS. DOE,  | 1 TEST ST, TEST, |  $4,000.00  |
      |            | 10/23/2026  | JANE, ET AL  | TX 77701-0001    | (2023-2025) |

Pure function of the bytes; a document with no such header yields no rows.
"""

from __future__ import annotations

import re
from calendar import month_name
from datetime import date
from typing import Any

from equity.adapters.pdf_lists import pdf_lines

COLUMNS = (0.0, 54.0, 110.0, 183.0, 302.0, 440.0, 536.0)  # left edges, in points
CAUSE = re.compile(r"[A-Z][0-9]{6}|[0-9]{2}[A-Z]{2,5}[0-9]{4}")
DAY = re.compile(r"([0-9]{2})/([0-9]{2})/([0-9]{4})")
MONEY = re.compile(r"\$([0-9][0-9,]*\.[0-9]{2})")
SALE_DAY = re.compile(r"Tuesday in ([A-Z][a-z]+), (20[0-9]{2}), the same being the ([0-9]{1,2})")
STREET = re.compile(r"[0-9]+ .*[A-Za-z]")
NOT_STREET = re.compile(r"\b(?:aka|per|BLK|LT|TR)\b")  # a line of the legal description
CITY_ZIP = re.compile(r"(.*?),\s*([^,]+?),?\s*TX\.?\s*(77[0-9]{3})(?:-[0-9]{4})?")


def _iso(year: str, month: int, day: str) -> str | None:
    try:
        return date(int(year), month, int(day)).isoformat()
    except ValueError:
        return None


def _day(text: str) -> str | None:
    m = DAY.search(text)
    return _iso(m[3], int(m[1]), m[2]) if m else None


def _join(lines: list[str]) -> str:
    return " ".join(" ".join(lines).split())


def _land(lines: list[str]) -> tuple[str, dict[str, str | None]]:
    """(legal description, address): the address is the last line starting with a street number,
    and what follows it, where that ends in 'City, TX 77xxx'."""
    for i in range(len(lines) - 1, -1, -1):
        m = CITY_ZIP.fullmatch(_join(lines[i:])) if STREET.match(lines[i]) else None
        if m and not NOT_STREET.search(m[1]):
            return _join(lines[:i]), {"line1": m[1], "city": m[2], "zip": m[3]}
    return _join(lines), {"line1": None, "city": None, "zip": None}


def jeffco_sales(content: bytes) -> list[dict[str, Any]]:
    """One dict per property: sale_key (cause and account), sale_date, judged_on and issued_on
    (ISO), number, cause, account, plaintiff, defendant, legal, line1, city, zip, value
    (adjudged), later_taxes and later_years (delinquent since the judgment), min_bid, status
    ('PULLED' or None). Sale numbers that do not run 1 to the last raise."""
    rows: list[list[str]] = []
    intro: list[str] = []
    seen = False
    for _page, line in pdf_lines(content):
        text = _join([t.text for t in line])
        if text.startswith("Sale Cause # Acct #"):
            seen = True
            continue
        if not seen:
            intro.append(text)
            continue
        if text.startswith("(any volume and page references"):
            break
        if text.startswith("# Judgment") or text in ("Taxes Due", "Taxes DueDue"):
            continue
        cells = [""] * len(COLUMNS)
        for t in line:
            cells[max(k for k, x in enumerate(COLUMNS) if t.x >= x - 1)] += t.text
        rows.append([" ".join(c.split()) for c in cells])
    when = SALE_DAY.search(_join(intro))
    months = list(month_name)
    if when is None or when[1] not in months:
        return []
    sale_date = _iso(when[2], months.index(when[1]), when[3])
    blocks: list[list[list[str]]] = []
    for row in rows:
        if re.fullmatch(r"[0-9]+", row[0]):
            blocks.append([])
        if blocks:
            blocks[-1].append(row)
    if [b[0][0] for b in blocks] != [str(n) for n in range(1, len(blocks) + 1)]:
        raise ValueError("jeffco_sales: the sale numbers do not run from 1 to the last")
    out: list[dict[str, Any]] = []
    for block in blocks:
        cols = [[row[k] for row in block if row[k]] for k in range(len(COLUMNS))]
        cause = CAUSE.search(_join(cols[1]))
        account = re.search(r"[0-9]{6}-[0-9]{3}-[0-9]{6}-[0-9]{5}", "".join(cols[2]))
        if cause is None or account is None:
            raise ValueError(f"jeffco_sales: sale {block[0][0]} has no cause or account")
        sides = re.split(r"\bVS(?:\.\s*|\s)", _join(cols[3]), maxsplit=1)
        legal, address = _land(cols[4])
        money = MONEY.findall(_join(cols[5]))
        bid = MONEY.search(_join(cols[6]))
        years = re.search(r"\((20[0-9]{2}(?:-20[0-9]{2})?)\)", _join(cols[5]))
        out.append({
            "sale_key": f"{cause[0]}-{account[0]}", "sale_date": sale_date,
            "number": block[0][0], "cause": cause[0], "account": account[0],
            "judged_on": _day(_join(cols[1])), "issued_on": _day(_join(cols[2])),
            "plaintiff": sides[0].strip(" ,") or None,
            "defendant": sides[1].strip(" ,") if len(sides) == 2 else None,
            "legal": legal or None, **address, "value": money[0] if money else None,
            "later_taxes": money[1] if len(money) > 1 else None,
            "later_years": years[1] if years else None, "min_bid": bid[1] if bid else None,
            "status": "PULLED" if any("PULLED" in c for r in block for c in r) else None,
        })  # fmt: skip
    return out
