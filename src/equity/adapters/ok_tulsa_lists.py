"""Parsers for the Tulsa County, OK Treasurer's two tax-resale lists, for the lien config
`api: listing` (equity.adapters.sale_listings.PARSERS):

  tulsa_owned    'Property Acquired by Tulsa County': parcels no one bought at the June resale, an
                 ASP.NET grid read page by page (config postback_grid): parcel, legal, address,
                 the date the county acquired it, and a scheduled sale date and first bid
  tulsa_excess   'Excess Resale' PDF: money left over from a resale, held for the owner of
                 record. The table is printed sideways, so a row is the text at one x, read up
                 the page, and a long name starts on the line before its row:

      2026 | TESTOWNER, ONE | 1,280.50 | 10000-00-00-00010 | 2300001 | [refunded] | 1,280.50

Both write the parcel number without its dashes, as ok.tulsa.parcels has it. Pure functions of
the bytes; a changed layout raises.
"""

from __future__ import annotations

import html
import re
from calendar import month_name
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any

from equity.adapters.pdf_table import Text, page_texts

PARCEL = re.compile(r"[0-9]{5}-[0-9]{2}-[0-9]{2}-[0-9]{5}")
MONEY = r"[0-9]{1,3}(?:,[0-9]{3})*\.[0-9]{2}"
CELL = re.compile(r"(?is)<td\b[^>]*>(.*?)</td>")
HEADER = ("parcel number", "subdivision/ legal description", "approximate address",
          "date acquired by county", "scheduled sale date/ initial bid")  # fmt: skip
EXCESS = re.compile(rf"(20[0-9]{{2}})(.+?)({PARCEL.pattern})([0-9]{{7}})((?:{MONEY}){{1,2}})")
AS_OF = re.compile(r"([A-Z]+) ([0-9]{1,2}), (20[0-9]{2})")


def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def tulsa_owned(content: bytes) -> list[dict[str, Any]]:
    """One dict per parcel on a grid page: parcel, parcel_no, legal, address (None for 'UNKNOWN
    ADDRESS'), acquired (M/D/YYYY) and sale (the scheduled sale cell, when filled)."""
    page = content.decode("utf-8", "replace")
    heads = tuple(_text(h).lower() for h in re.findall(r"(?is)<th\b[^>]*>(.*?)</th>", page))
    if heads != HEADER:
        raise ValueError(f"tulsa_owned: unexpected columns {heads}")
    out: list[dict[str, Any]] = []
    for row in re.findall(r'(?is)<tr class="grid-(?:alternating-)?row-style">(.*?)</tr>', page):
        cells = [_text(c) for c in CELL.findall(row)]
        if len(cells) != len(HEADER) or not PARCEL.fullmatch(cells[0]):
            raise ValueError(f"tulsa_owned: a row of {len(cells)} cells")
        out.append({
            "parcel_no": cells[0], "parcel": cells[0].replace("-", ""), "legal": cells[1] or None,
            "address": None if cells[2].upper() == "UNKNOWN ADDRESS" else cells[2] or None,
            "acquired": cells[3] or None, "sale": cells[4] or None,
        })  # fmt: skip
    if not out:
        raise ValueError("tulsa_owned: no parcels on the page")
    return out


def _split_amount(text: str, amount: str) -> str | None:
    """`text` without the amount it ends in, or None: a name can end in digits, so the amount
    is known from the refunded and balance columns, not cut by its shape."""
    return text[: -len(amount)].strip() if text.endswith(amount) else None


def tulsa_excess(content: bytes) -> list[dict[str, Any]]:
    """One dict per certificate: year, owner, excess, refunded, balance, parcel,
    parcel_no, certificate and list_date. A row whose excess is
    not its refund plus its balance raises."""
    lines: dict[tuple[int, int], list[Text]] = defaultdict(list)
    listed: str | None = None
    for t in page_texts(content):
        m = AS_OF.search(t.text)
        if m and m[1].title() in list(month_name) and listed is None:
            listed = date(int(m[3]), list(month_name).index(m[1].title()), int(m[2])).isoformat()
        lines[t.page, round(t.x)].append(t)
    out: list[dict[str, Any]] = []
    page, name = -1, ""
    started = False
    for (p, _x), runs in sorted(lines.items()):
        if p != page:  # each page repeats the title and column heads
            page, started = p, False
        text = " ".join("".join(r.text for r in sorted(runs, key=lambda r: r.y)).split())
        if not started:
            started = "CERTIFICATE #" in text
            name = ""
            continue
        m = EXCESS.fullmatch(text)
        if m is None:
            name = f"{name} {text}".strip()  # the start of a long owner name
            continue
        paid = re.findall(MONEY, m[5])
        refunded = paid[0] if len(paid) == 2 else "0.00"
        total = sum(Decimal(v.replace(",", "")) for v in paid)
        owner = _split_amount(m[2].strip(), f"{total:,.2f}")
        if owner is None:
            raise ValueError(f"tulsa_excess: certificate {m[4]}: excess is not refund + balance")
        out.append({
            "year": m[1], "owner": f"{name} {owner}".strip(), "excess": f"{total:,.2f}",
            "refunded": refunded, "balance": paid[-1],
            "parcel_no": m[3], "parcel": m[3].replace("-", ""), "certificate": m[4],
            "list_date": listed,
        })  # fmt: skip
        name = ""
    if listed is None or not out:
        raise ValueError("tulsa_excess: no list date or no rows")
    return out
