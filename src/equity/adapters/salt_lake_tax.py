"""Salt Lake County UT Treasurer, "Current Delinquent" property balances
(apps.saltlakecounty.gov/treasurer/current-delinquent/): every parcel that owes tax or a
district's certified charge past 30 November, updated by the county as they are paid.

    GET  <url>                                     the page, with a link per first letter
    POST <url>  __EVENTTARGET=...LinkButton<n>     1-26: owners A-Z, 27: names that begin with a
                                                   digit; 'There are 83 records totaling $...'
    POST <url>  __EVENTTARGET=...GridView1, __EVENTARGUMENT=Page$<k>   25 rows a page

Each letter is read whole and must give the number of records and the total the page prints.

Columns: Parcel Number, Owner Name, Cat.Code and Cat.Desc (102 General Tax, or the district whose
charge it is), Status (IN BANKRUPTCY), Property Tax, Penalty, Dist Pen/Int/Fees, Taxes Due,
Pr.Yr.Delq (Y: an earlier year is owed too, its amount not shown here), In-Care-Of.

No login, no CAPTCHA; robots.txt does not name the page; the county's disclaimer is about accuracy
and liability only (checked 2026-12-23).
Used by equity.adapters.liens (`api: salt_lake_tax`), one partition per letter.
"""

from __future__ import annotations

import csv
import html
import io
import re
from collections.abc import Iterator, Mapping
from decimal import Decimal

from equity.adapters.gsa_search import Client, Export
from equity.adapters.http import Response

FIELDS = ("Parcel Number", "Owner Name", "Category Code", "Category", "Status", "Property Tax",
          "Penalty", "District Fees", "Taxes Due", "Prior Year Delinquent",
          "In Care Of")  # fmt: skip
HEAD = ["Parcel Number", "Owner Name", "Cat.Code", "Cat.Desc", "Status", "Property Tax",
        "Penalty", "Dist Pen/Int/Fees", "Taxes Due", "Pr.Yr.Delq", "In-Care-Of"]  # fmt: skip
LETTERS = 27
PAGE_ROWS = 25
GRID = "ctl00$MainContent$GridView1"
_HIDDEN = re.compile(r'<input type="hidden" name="([^"]+)"[^>]*value="([^"]*)"')
_LABEL = re.compile(r"There are\s+([\d,]+) records? totaling\s*(?:<[^>]*>)*\s*\$([\d,]+\.\d\d)")


class SaltLakeTaxError(ValueError):
    """The page did not answer as the list does: nothing is loaded."""


def partitions() -> Iterator[dict[str, str]]:
    for n in range(1, LETTERS + 1):
        yield {"letter": str(n)}


def _text(cell: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", cell)).split())


def _money(cell: str) -> Decimal:
    value = Decimal(re.sub(r"[^\d.]", "", cell) or "0")
    return -value if cell.startswith(("-", "(")) else value


def _page(resp: Response) -> str:
    if resp.status != 200:
        raise SaltLakeTaxError(f"HTTP {resp.status} from {resp.url}")
    return resp.content.decode("utf-8", errors="replace")


def _post(client: Client, url: str, page: str, target: str, argument: str = "") -> str:
    hidden = {k: html.unescape(v) for k, v in _HIDDEN.findall(page)}
    return _page(client.post_form(
        url, {**hidden, "__EVENTTARGET": target, "__EVENTARGUMENT": argument}))  # fmt: skip


def rows(page: str) -> list[dict[str, str]]:
    """The list's rows on one page."""
    head = [_text(c) for c in re.findall(r"(?s)<th[^>]*>(.*?)</th>", page)]
    if head != HEAD:
        raise SaltLakeTaxError(f"the list's columns changed: {head}")
    out = []
    for row in re.findall(r"(?s)<tr[^>]*>((?:(?!<tr).)*?)</tr>", page):
        cells = [_text(c) for c in re.findall(r"(?s)<td[^>]*>(.*?)</td>", row)]
        if len(cells) == len(FIELDS):
            out.append(dict(zip(FIELDS, cells, strict=True)))
    return out


def export_letter(client: Client, url: str, params: Mapping[str, str]) -> Export:
    """One letter's rows as CSV (b'' for none). `limit` stops after that many, unchecked."""
    limit = int(params.get("limit") or 0)
    page = _post(client, url, _page(client.get(url)),
                 f"ctl00$MainContent$LinkButton{int(params['letter'])}")  # fmt: skip
    label = _LABEL.search(page)
    if label is None:
        raise SaltLakeTaxError(f"no record count for letter {params['letter']}")
    count, total = int(label.group(1).replace(",", "")), _money(label.group(2))
    found: list[dict[str, str]] = rows(page) if count else []
    for at in range(2, -(-count // PAGE_ROWS) + 1):
        if limit and len(found) >= limit:
            break
        page = _post(client, url, page, GRID, f"Page${at}")
        found += rows(page)
    if limit:
        found = found[:limit]
    elif len(found) != count or sum((_money(r["Taxes Due"]) for r in found), Decimal(0)) != total:
        raise SaltLakeTaxError(f"letter {params['letter']}: {len(found)} rows read, not the "
                               f"{count} rows and ${total} the page names")  # fmt: skip
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, FIELDS)
    writer.writeheader()
    writer.writerows(found)
    return Export(out.getvalue().encode() if found else b"", 0)
