"""West Virginia sheriffs' tax search (Software Systems Inc., <county>.softwaresystems.com):
real property tax tickets with an overdue half.

    GET  index.html               the search form (starts the session)
    POST INDEX.html               a search: here one tax district, 'Real', 'Unpaid', every year
    GET  SEARCH.html?TASK=NEXT    its next 100 tickets
    GET  TICKET.html?TPTYR=..     one ticket: owner, mailing address, parcel, what is due by half

A year's tax is due in two halves: the first is delinquent on October 1 of the tax year, the
second on April 1 of the next (W. Va. Code 11A-1-3), and then bears 9% interest a year. The
search calls a ticket 'Unpaid' while any half is open, so from October to March its list also
holds owners who are not late. Only the ticket's own page tells which half is open. A ticket is
kept when a half past its date is still due; Overdue is the sum of those halves, with the interest
the page shows. Cancelled and voided tickets stay in the 'Unpaid' list for years and are left out.

A county lists thousands of tickets, most of them small, and each page is one request. Tickets
whose half-year tax is below the config's `min_half_tax` are not opened, so they are not counted
as paid or late.

Tax still unpaid the next autumn is certified to the State Auditor and leaves this list: that is
source wv.statewide.delinquent, which names no owner or amount. The lien attaches on July 1 of
the tax year (11A-1-2). Parcel is the state's 18 character id (district, map, parcel, suffix,
sub-suffix), the key of wv.statewide.parcels.

No login, CAPTCHA or terms of use; robots.txt answers 404 on each county's host (checked
2026-12-23). Used by equity.adapters.liens (`api: wv_sheriff`).
"""

from __future__ import annotations

import csv
import html
import io
import re
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal

from equity.adapters.gsa_search import Client, Export
from equity.adapters.http import Response

FIELDS = ("Ticket", "Tax Year", "Ticket Number", "Account", "Owner", "Owner 2", "Care Of",
          "Mail Street", "Mail City", "Mail State", "Mail Zip", "Lender", "Property", "Parcel",
          "Lot Size", "Acreage", "Deed Book", "Deed Page", "Tax Class", "Assessed Value",
          "Half Year Tax", "First Half Due", "Second Half Due", "Overdue", "Good Through",
          "Special Disposition", "Lien Date")  # fmt: skip
SEARCH = {"TPNAME": "", "TPACCT": "", "TPTYR": "", "TPTICK": "", "TPSX": "", "SMAP": " ",
          "SPAR": " ", "SSPAR": " ", "SBYMAP": "Search by Map/Parcel", "lyear": "",
          "rpb": "R", "pub": "U"}  # fmt: skip
HEADS = ["Ticket", "Type", "Taxpayer Name", "Address", "Half Yr Tax"]
MAX_PAGES = 1000
_PAGE = re.compile(r"Page\s+(\d+) of &nbsp;\s*(\d+)")
_ROW = re.compile(r'(?is)<tr class="?[gw]bg"?>(.*?)(?=<tr class="?[gw]bg"?>|$)')
_LINK = re.compile(
    r'(?i)href="(TICKET\.html\?TPTYR=(\d+)&(?:amp;)?TPTICK=(\d+)&(?:amp;)?TPSX=([^"]*))"'
)
_PID = re.compile(r"pid=\d\d-(\w\w)-(\w{4})-(\w{4})-(\w{4})'")
_DUE = re.compile(r"([\d,.]+) If paid by: (\d\d/\d\d/\d{4})")
_CITY = re.compile(r"(.*?),?\s+([A-Z]{2})\s+(\d{5})(?:[ -]?(\d{4}))?")

Ticket = dict[str, str]


class WvSheriffError(RuntimeError):
    """The site's answer is not the page this module reads."""


def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", fragment)).split())


def _money(shown: str) -> Decimal:
    return Decimal(re.sub(r"[$,\s]", "", shown) or "0")


def _html(resp: Response) -> str:
    if resp.status != 200:
        raise WvSheriffError(f"HTTP {resp.status} from {resp.url}")
    return resp.content.decode("latin-1")


def _rows(page: str) -> list[Ticket]:
    heads = [_text(h) for h in re.findall(r"(?is)<th\b[^>]*>(.*?)</th>", page)]
    if [h for h in heads if h != "Map/Parcel"] != HEADS:  # a column of district searches only
        raise WvSheriffError(f"the result columns changed: {heads}")
    out = []
    for row in _ROW.findall(page):
        link, pid = _LINK.search(row), _PID.search(row)
        tax = re.search(r"</div>\s*([\d,.]+)\s*</div>", row)
        if link is None or tax is None:
            raise WvSheriffError("a results row is not a ticket")
        out.append({"link": html.unescape(link.group(1)), "year": link.group(2),
                    "number": link.group(3), "suffix": html.unescape(link.group(4)).strip(),
                    "tax": str(_money(tax.group(1))),
                    "pid": "".join(pid.groups()) if pid else ""})  # fmt: skip
    return out


def unpaid(client: Client, base: str, district: str, known: tuple[str, ...]) -> list[Ticket]:
    """The rows of a district's list of unpaid real property tickets."""
    form = _html(client.get(f"{base}/index.html"))
    select = re.search(r'(?is)<select name="SDIST".*?</select>', form)
    offered = set(re.findall(r'value="(\w+)"', select.group(0))) if select else set()
    if not offered:
        raise WvSheriffError("no search form with tax districts")
    if known and offered - set(known):
        raise WvSheriffError(f"districts not in the config: {sorted(offered - set(known))}")
    page = _html(client.post_form(f"{base}/INDEX.html", {**SEARCH, "SDIST": district}))
    out: dict[str, Ticket] = {}
    for number in range(1, MAX_PAGES + 1):
        at = _PAGE.search(page)
        if at is None or int(at.group(1)) != number:
            raise WvSheriffError(f"district {district}: page {number} of the list is missing")
        out |= {t["link"]: t for t in _rows(page)}
        if number == int(at.group(2)):
            return list(out.values())
        page = _html(client.get(f"{base}/SEARCH.html?TASK=NEXT"))
    raise WvSheriffError(f"district {district}: more than {MAX_PAGES} pages")


def _cell(page: str, label: str) -> str:
    m = re.search(
        rf'(?is)<td[^>]*class="title2?"[^>]*>{re.escape(label)}:</td>\s*<td[^>]*>(.*?)</td>', page
    )
    return m.group(1) if m else ""


def _lines(cell: str) -> list[str]:
    return [t for part in re.split(r"(?i)<br\s*/?>", cell) if (t := _text(part))]


def _late(year: int, today: date) -> tuple[bool, bool]:
    return today >= date(year, 10, 1), today >= date(year + 1, 4, 1)


def ticket(page: str, row: Ticket, today: date) -> Ticket | None:
    """One ticket's row, or None when it is cancelled or no half is overdue."""
    number = _text(_cell(page, "Ticket Number"))
    if not number or number.split()[0].lstrip("0") != row["number"].lstrip("0"):
        raise WvSheriffError(f"asked for ticket {row['year']}-{row['number']}, got {number!r}")
    if re.search(r"(?i)ticket has been (?:cancell?ed|voided)", page):
        return None
    shown = [_text(_cell(page, k)) for k in ("First Half", "Second Half")]
    dues = [_DUE.fullmatch(s) for s in shown]
    if any(m is None and s != "none due" for m, s in zip(dues, shown, strict=True)):
        raise WvSheriffError(f"ticket {row['year']}-{row['number']}: due reads {shown}")
    first, second = (_money(m.group(1)) if m else Decimal(0) for m in dues)
    late = _late(int(row["year"]), today)
    overdue = (first if late[0] else 0) + (second if late[1] else 0)
    if not overdue:
        return None
    owners, address = _lines(_cell(page, "Owner Name")), _lines(_cell(page, "Address"))
    city = _CITY.fullmatch(address[-1]) if address else None
    zip_code = f"{city.group(3)}-{city.group(4)}" if city and city.group(4) else ""
    parts = _text(_cell(page, "Parcel")).split()  # parcel, suffix, sub-suffix
    land = re.search(r"(?is)Property:</td>(.*?)<td[^>]*>Map:</td>", page)
    total = re.search(r'(?is)class="title">Total</td>\s*<td[^>]*>(.*?)</td>', page)
    suffix = f"-{row['suffix']}" if row["suffix"] else ""
    through = [date(int(m.group(2)[6:]), int(m.group(2)[:2]), int(m.group(2)[3:5]))
               for m, on in zip(dues, late, strict=True) if m and on]  # fmt: skip
    return {
        "Ticket": f"{row['year']}-{row['number']}{suffix}", "Tax Year": row["year"],
        "Ticket Number": row["number"], "Account": _text(_cell(page, "Account Number")),
        "Owner": owners[0] if owners else "", "Owner 2": " ".join(owners[1:]),
        "Care Of": _text(_cell(page, "In Care of")),
        "Mail Street": " ".join(address[:-1] if city else address),
        "Mail City": city.group(1) if city else "", "Mail State": city.group(2) if city else "",
        "Mail Zip": zip_code or (city.group(3) if city else ""),
        "Lender": _text(_cell(page, "Lending Inst")),
        "Property": _text(land.group(1)) if land else "",
        "Parcel": row["pid"] + (parts[2] if len(parts) == 3 else "0000") if row["pid"] else "",
        "Lot Size": _text(_cell(page, "Lot Size")), "Acreage": _text(_cell(page, "Acreage")),
        "Deed Book": _text(_cell(page, "Book")), "Deed Page": _text(_cell(page, "Page")),
        "Tax Class": _text(_cell(page, "Tax Class")),
        "Assessed Value": _text(total.group(1)) if total else "", "Half Year Tax": row["tax"],
        "First Half Due": f"{first:.2f}", "Second Half Due": f"{second:.2f}",
        "Overdue": f"{overdue:.2f}", "Good Through": str(min(through)),
        "Special Disposition": _text(_cell(page, "Special Disposition")),
        "Lien Date": f"{row['year']}-07-01",
    }  # fmt: skip


def export_overdue(
    client: Client, base: str, params: Mapping[str, str], known: tuple[str, ...] = (),
    min_half_tax: Decimal = Decimal(0), today: date | None = None,
) -> Export:  # fmt: skip
    """One tax district's tickets with an overdue half, as CSV."""
    base, today = base.rstrip("/"), today or datetime.now(UTC).date()
    limit, count = int(params.get("limit") or 0), 0
    out = io.StringIO()
    writer = csv.DictWriter(out, FIELDS, restval="")
    writer.writeheader()
    for row in unpaid(client, base, params["district"], known):
        if Decimal(row["tax"]) < min_half_tax or not _late(int(row["year"]), today)[0]:
            continue
        link = row["link"].replace(" ", "%20")
        found = ticket(_html(client.get(f"{base}/{link}")), row, today)
        if found is not None:
            writer.writerow(found)
            count += 1
            if limit and count >= limit:
                break
    return Export(out.getvalue().encode() if count else b"")
