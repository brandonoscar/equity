"""City of Bowling Green, Kentucky — Code Enforcement & Nuisance Board final orders
(bgky.org/code-enforcement-nuisance-board/final-orders).

    GET  .../final-orders                 one HTML table: every citation issued in the last
                                           year or still unpaid (Date Issued, Citation Number,
                                           Property Address, Status), each row linking to
    GET  .../final-orders/citation/<id>    one citation: the Name of Person Cited and the
                                           Total Citation Amount (and the citation number,
                                           date and status again).

A code-enforcement citation that becomes a final order is a fine the city may record as a lien
on the cited property (KRS 65.8835; KY HB 422 of 2016), the same instrument as Louisville's
`ky.louisville.code_liens`. One row per citation: the debtor is the Name of Person Cited, the
creditor is the City of Bowling Green, the amount is the Total Citation Amount, the property
address is the cited (situs) address, and Status ('Final Order', 'Pending', ...) is kept as the
raw doc type so a not-yet-final citation is distinguishable from a recorded lien. The listing
row carries the date, citation number, address and status; only the person's name and the
amount need the citation's own page.

No login, CAPTCHA, token or fee, and bgky.org/robots.txt answers 200 with `Disallow:` (crawling
allowed). But the source is PAUSED (`enabled: false` in config/liens/ky.bowling_green.code_fines
.yaml): bgky.org/web/site-policies bars distributing or re-using site content without the City's
written permission, which is what storing it in the shared index would do. The adapter is kept
as code so the source can be revived if the City grants permission; until then it loads nothing.
Used by equity.adapters.liens (`api: bgky_fines`).
"""

from __future__ import annotations

import csv
import html
import io
import re
import urllib.parse
from datetime import date
from decimal import Decimal, InvalidOperation

from equity.adapters.gsa_search import Client, Export
from equity.adapters.http import Response

FIELDS = ("citation_number", "date_issued", "property_address", "status", "name", "amount")

_ROW = re.compile(r"(?is)<tr\b[^>]*>(.*?)</tr>")
_CELL = re.compile(r"(?is)<t[dh]\b[^>]*>(.*?)</t[dh]>")
_CITE = re.compile(r"(?i)/citation/(\d+)")
_MONTHS = {
    m: i
    for i, m in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1
    )
}


class BgkyError(RuntimeError):
    """The site's answer is not the page this module reads."""


def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"(?is)<[^>]*>", " ", fragment)).split())


def _ok(resp: Response, url: str) -> str:
    if resp.status != 200:
        raise BgkyError(f"HTTP {resp.status} from {url}")
    return resp.content.decode("utf-8", errors="replace")


def _iso_date(shown: str) -> str:
    """'Dec 22, 2026' or 'Fri, Dec 18, 2026 8:24 AM' -> '2026-12-22'; '' when unreadable."""
    m = re.search(r"(?i)\b([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})", shown)
    if not m:
        return ""
    month = _MONTHS.get(m.group(1).lower())
    if not month:
        return ""
    try:
        return date(int(m.group(3)), month, int(m.group(2))).isoformat()
    except ValueError:
        return ""


def _money(shown: str) -> str:
    """'$1,234.50' -> '1234.50'; '' when there is no number."""
    cleaned = re.sub(r"[$,\s]", "", shown)
    if not cleaned:
        return ""
    try:
        return f"{Decimal(cleaned):.2f}"
    except InvalidOperation:
        return ""


def listing_rows(page: str) -> list[dict[str, str]]:
    """One dict per citation in the final-orders table: date, citation number, property
    address, status and the detail-page path."""
    headers: list[str] = []
    out: list[dict[str, str]] = []
    for row in _ROW.findall(page):
        cells = [_text(c) for c in _CELL.findall(row)]
        if not cells:
            continue
        if not headers:
            if [c.lower() for c in cells[:4]] == [
                "date issued",
                "citation number",
                "property address",
                "status",
            ]:
                headers = cells
            continue
        if len(cells) < 4:
            continue
        link = _CITE.search(row)
        out.append(
            {
                "date_issued": _iso_date(cells[0]),
                "citation_number": cells[1],
                "property_address": cells[2],
                "status": cells[3],
                "path": f"/code-enforcement-nuisance-board/final-orders/citation/{link.group(1)}"
                if link
                else "",
            }
        )
    if not headers:
        raise BgkyError("the final-orders table (Date Issued / Citation Number / ...) is missing")
    return out


def _labelled(page: str, label: str) -> str:
    """The value printed after a 'Label:' on a citation page (the next non-empty text)."""
    lines = [t for part in re.split(r"(?is)<[^>]+>", page) if (t := html.unescape(part).strip())]
    for i, line in enumerate(lines):
        if re.fullmatch(rf"(?i){re.escape(label)}:?", line):
            return lines[i + 1] if i + 1 < len(lines) else ""
    return ""


def citation(page: str, row: dict[str, str]) -> dict[str, str]:
    """One citation's row: the listing fields plus the Name of Person Cited and amount from the
    detail page. The page must be the citation the listing linked to."""
    shown = _labelled(page, "Citation Number")
    if shown and shown != row["citation_number"]:
        raise BgkyError(f"asked for citation {row['citation_number']}, page shows {shown!r}")
    return {
        "citation_number": row["citation_number"],
        "date_issued": row["date_issued"] or _iso_date(_labelled(page, "Date Issued")),
        "property_address": row["property_address"],
        "status": row["status"] or _labelled(page, "Status"),
        "name": _labelled(page, "Name of Person Cited"),
        "amount": _money(_labelled(page, "Total Citation Amount")),
    }


def export_fines(client: Client, base: str, params: dict[str, str] | None = None) -> Export:
    """Every current final-order citation as CSV: the listing table, each row completed from its
    own citation page. `limit` (for a sample) stops after that many rows."""
    params = params or {}
    base = base.rstrip("/")
    limit = int(params.get("limit") or 0)
    rows = listing_rows(_ok(client.get(base), base))
    out = io.StringIO()
    writer = csv.DictWriter(out, FIELDS, restval="")
    writer.writeheader()
    count = 0
    for row in rows:
        if not row["path"]:
            raise BgkyError(f"citation {row['citation_number']} has no detail link")
        url = urllib.parse.urljoin(base, row["path"])
        full = citation(_ok(client.get(url), url), row)
        writer.writerow(full)
        count += 1
        if limit and count >= limit:
            break
    return Export(out.getvalue().encode() if count else b"", 0)
