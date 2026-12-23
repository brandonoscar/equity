"""Parsers for Texas lists of struck-off ('trust') property, for the lien config `api: listing`
(equity.adapters.sale_listings.PARSERS):

  orange_trust   Orange County, TX: property no one bought at a tax sale, held in trust for the
                 taxing units (Tax Code 34.01(j)), a text PDF of five columns under 'updated as
                 of: October 7, 2026', three or four lines a property:

      1 TEST ST.   |  LOT 1 BLK 2 TEST ACRES       |           |            | 0.292 acre
      1
      ORANGE       |  Account Number: 000000-000001 | A180001-T | $21,593.67 | Res w/imp.

  trinity_resale  Trinity CAD (tax collector), TX: 'TRINITY CAD RESALE LIST', a text PDF dated at
                 the top of each page, one line a property: the district's property id, the
                 taxing unit that holds it as trustee, the legal description and the state code.

Pure functions of the bytes; a document with no 'as of' date yields no rows.
"""

from __future__ import annotations

import re
from calendar import month_name
from datetime import date
from typing import Any

from equity.adapters.pdf_lists import pdf_lines

COLUMNS = (0.0, 150.0, 380.0, 436.0, 500.0)  # left edges, in points
AS_OF = re.compile(r"as of: *([A-Z][a-z]+) ([0-9]{1,2}), (20[0-9]{2})")
CAUSE = re.compile(r"[A-Z]?[0-9]{6}-T")
ACCOUNT = re.compile(r"[0-9]{6}-[0-9]{5}")
RESALE = re.compile(r"([0-9]{4,6}) ?(\S.*? TRUSTEE) ?(.*?) ?([A-Z][0-9]?)")
MONEY = re.compile(r"\$([0-9][0-9,]*\.[0-9]{2})")


def orange_trust(content: bytes) -> list[dict[str, Any]]:
    """One dict per property: number, address, city, legal, account, cause (the tax suit),
    min_bid, acres, kind ('Res w/ imp.') and list_date. Numbers that do not run 1 to the last,
    or a property with no account, cause or bid, raise."""
    listed: str | None = None
    blocks: list[list[list[str]]] = []
    for _page, line in pdf_lines(content):
        text = " ".join(" ".join(t.text for t in line).split())
        m = AS_OF.search(text)
        if m and m[1] in list(month_name):
            listed = date(int(m[3]), list(month_name).index(m[1]), int(m[2])).isoformat()
            continue
        if listed is None:
            continue
        if text == "DISCLAIMER":
            break
        cells = [""] * len(COLUMNS)
        for t in line:
            cells[max(k for k, x in enumerate(COLUMNS) if t.x >= x - 1)] += t.text
        cells = [" ".join(c.split()) for c in cells]
        if re.search(r"acres?$", cells[4]):
            blocks.append([])
        if blocks and not cells[0].startswith("Address") and "Legal Desc" not in text:
            blocks[-1].append(cells)
    out: list[dict[str, Any]] = []
    for n, block in enumerate(blocks, 1):
        number = next((r[0] for r in block if re.fullmatch(r"[0-9]+", r[0]) and not any(r[1:])), "")
        detail = next((i for i, r in enumerate(block) if CAUSE.fullmatch(r[2])), None)
        if number != str(n) or detail is None:
            raise ValueError(f"orange_trust: property {n} is numbered {number!r} or has no cause")
        row = block[detail]
        # the account can stand on the line below its label; a lone digit there is the page number
        account = next((a for a in (row[1].partition(":")[2].strip(), *(r[1] for r in block))
                        if ACCOUNT.match(a)), "")  # fmt: skip
        bid = MONEY.search(row[3])
        if not account or bid is None:
            raise ValueError(f"orange_trust: property {n} has no account or bid")
        out.append({
            "number": number, "address": block[0][0] or None, "city": row[0] or None,
            "legal": block[0][1] or None, "account": account, "cause": row[2],
            "min_bid": bid[1], "acres": block[0][4], "kind": row[4] or None, "list_date": listed,
            "entry": f"{row[2]}-{account}",
        })  # fmt: skip
    return out


def trinity_resale(content: bytes) -> list[dict[str, Any]]:
    """One dict per property: account (district property id), holder, legal, state_code and
    list_date. A line that starts with an id and does not read as a property, or an id printed
    twice, raises."""
    listed: str | None = None
    out: list[dict[str, Any]] = []
    for _page, line in pdf_lines(content):
        # runs meet without a space where one column overflows into the next
        text = " ".join(" ".join(t.text for t in line).split())
        if m := re.fullmatch(r"([0-9]{1,2})/([0-9]{1,2})/(20[0-9]{2})", text):
            listed = date(int(m[3]), int(m[1]), int(m[2])).isoformat()
        elif re.match(r"[0-9]{4}", text):
            row = RESALE.fullmatch(text)
            if row is None or listed is None:
                raise ValueError(f"trinity_resale: property {len(out) + 1} does not read")
            out.append({"account": row[1], "holder": row[2], "legal": row[3],
                        "state_code": row[4], "list_date": listed})  # fmt: skip
    if len({r["account"] for r in out}) != len(out):
        raise ValueError("trinity_resale: a property is printed twice")
    return out
