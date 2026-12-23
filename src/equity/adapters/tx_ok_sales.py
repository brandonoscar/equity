"""Parsers for three county sale lists, for the lien config `api: listing`
(equity.adapters.sale_listings.PARSERS):

  hctax_sales   the Harris County, TX Tax Office's monthly delinquent tax sale listing
                (hctax.net/Property/listings/taxsalelisting): one <li class="row listing"> per
                property under a 'Sale Date: January 05, 2027' heading, with the address in
                classed <span>s, the account and cause numbers, and a details table of
                'Label: | value' cells
  osage_sales   the Osage County, OK Sheriff's page: one table per sale day under an <h2>
                'Sheriff Sale on January 5th, 2027'
  payne_sales   the Payne County, OK Sheriff's page: one table, a case cell holding one <span>
                per district court case ('CJ-2025-1', 'CJ-2024-9')

Pure functions of the page; a page whose markers change yields no rows.
"""

from __future__ import annotations

import html
import re
from calendar import month_name
from datetime import date
from typing import Any

MONTHS = list(month_name)  # '' then January..December
TAG = re.compile(r"<[^>]+>")
DATE = re.compile(r"\b([A-Z][a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?,\s+(\d{4})\b")
ROW = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S)
CELL = re.compile(r"<td\b[^>]*>(.*?)</td>", re.S)


def _text(fragment: str) -> str | None:
    return " ".join(html.unescape(TAG.sub(" ", fragment)).split()) or None


def _iso(year: str, month: int, day: str) -> str | None:
    try:
        return date(int(year), month, int(day)).isoformat()
    except ValueError:
        return None


def _long_date(text: str) -> str | None:
    m = DATE.search(text)
    if m is None or m[1] not in MONTHS:
        return None
    return _iso(m[3], MONTHS.index(m[1]), m[2])


def _us_date(text: str | None) -> str | None:
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", text or "")
    return _iso(m[3], int(m[1]), m[2]) if m else None


def _address(text: str | None) -> str | None:
    """'1 Test Ave, Stillwater OK 74075' as 'street, CITY, OK ZIP'."""
    return re.sub(r",?\s+OK\s+(\d{5})\b", r", OK \1", text) if text else None


def hctax_sales(content: bytes) -> list[dict[str, Any]]:
    """One dict per property: sale_key (cause and account), sale_date and judged_on (ISO),
    account (the 13-digit HCAD account), cause, precinct, sale_type ('EOS 12': the writ and the
    precinct's number, as printed), writ ('EXE' is a writ of execution, the rest are tax
    suits), status ('For Sale', 'Cancelled'), min_bid and value
    (blank on a property sold with another account), tax_years, line1, city, zip, legal."""
    page = content.decode("utf-8", "replace")
    head, *blocks = re.split(r'<li class="row listing">', page)
    heading = re.search(r"Sale Date:\s*([^<]+)", head)
    day = _long_date(heading[1]) if heading else None
    out = []
    for block in blocks:

        def one(pattern: str, b: str = block) -> str | None:
            m = re.search(pattern, b, re.S)
            return _text(m[1]) if m else None

        cells = {(_text(k) or "").rstrip(":").strip(): _text(v) for k, v in re.findall(
            r'<td class="[^"]*modalCell">([^<]*)</td>\s*<td class="modalCell">([^<]*)</td>',
            block)}  # fmt: skip
        account = one(r"Account#:\s*<strong>([^<]*)")
        cause = one(r"Cause#:\s*<strong>([^<]*)")
        if day is None or not account or not cause:
            continue
        kind = one(r"/ Type:\s*<strong>([^<]*)")
        writ = "writ of execution" if (kind or "").upper().startswith("EXE") else "tax suit"
        out.append({
            "sale_key": f"{cause}-{account}", "sale_date": day, "account": account,
            "cause": cause, "judged_on": _us_date(cells.get("Judgment")),
            "precinct": one(r'<strong class="precinct">([^<]*)'),
            "sale_type": kind, "writ": f"Harris County constable's sale ({writ})",
            "status": one(r"-small'><strong>([^<]*)"),
            "min_bid": one(r"Minimum Bid:\s*\$<strong>([^<]*)"),
            "value": one(r"Adjudged Value:\s*\$<strong>([^<]*)"),
            "tax_years": cells.get("Tax Years in Judgement"),
            "line1": one(r'<span class="address">([^<]*)'),
            "city": one(r'<span class="city">([^<]*)'), "zip": one(r'<span class="zip">([^<]*)'),
            "legal": one(r"<strong>Description</strong></p>\s*<p>(.*?)</p>"),
        })  # fmt: skip
    return out


def osage_sales(content: bytes) -> list[dict[str, Any]]:
    """One dict per sale: case, sale_date (ISO), address, plaintiff, defendant (often a surname
    only), attorney, appraisal."""
    page = re.sub(r"<!--.*?-->", "", content.decode("utf-8", "replace"), flags=re.S)
    out = []
    for heading, body in re.findall(
        r"<h2[^>]*>([^<]*Sheriff Sale on[^<]*)</h2>\s*<table[^>]*>(.*?)</table>", page, re.S
    ):
        day = _long_date(heading)
        for row in ROW.findall(body):
            cells = [_text(c) for c in CELL.findall(row)]
            if day is None or len(cells) != 6 or not cells[0]:
                continue
            out.append({"case": cells[0], "sale_date": day, "address": _address(cells[1]),
                        "plaintiff": cells[2], "defendant": cells[3], "attorney": cells[4],
                        "appraisal": cells[5]})  # fmt: skip
    return out


def payne_sales(content: bytes) -> list[dict[str, Any]]:
    """One dict per sale: cases (one or more, '/' between them), sale_date (ISO), appraisal,
    opening_bid, address, status."""
    page = content.decode("utf-8", "replace")
    table = re.search(r"<table\b.*?</table>", page, re.S)
    if table is None or "Case Number" not in table[0]:
        return []
    out = []
    for row in ROW.findall(table[0]):
        cells = CELL.findall(row)
        if len(cells) != 6:
            continue
        cases = "/".join(c for c in map(_text, re.split(r"</span>", cells[1])) if c)
        day = _us_date(_text(cells[0]))
        if not cases or day is None:
            continue
        out.append({"cases": cases, "sale_date": day, "appraisal": _text(cells[2]),
                    "opening_bid": _text(cells[3]), "address": _address(_text(cells[4])),
                    "status": _text(cells[5])})  # fmt: skip
    return out
