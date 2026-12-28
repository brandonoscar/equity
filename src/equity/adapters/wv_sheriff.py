"""West Virginia sheriffs' tax search (Software Systems Inc., <county>.softwaresystems.com):
real property tax tickets with an overdue half.

    GET  index.html               the search form (starts the session)
    POST INDEX.html               a search: here one tax district, 'Real', 'Unpaid', every year
    GET  SEARCH.html?TASK=NEXT    its next 100 tickets
    GET  searchp.html?SEARCH=4..  the same tickets for payment, one tax map at a time: what is
                              due for the first half, the second and both
    GET  TICKET.html?TPTYR=..     one ticket: owner, mailing address, parcel, deed, amounts due

A year's tax is due in two halves: the first is delinquent on October 1 of the tax year, the
second on April 1 of the next (W. Va. Code 11A-1-3), and then bears 9% interest a year. The
search calls a ticket 'Unpaid' while any half is open, so from October to March its list also
holds owners who are not late. The payment list tells which half is open. A ticket is kept when a
half past its date is still due; Overdue is the sum of those halves, with interest to date.

Every overdue ticket gives a row. The ticket's own page adds the mailing city and zip, a second
owner, the deed and the assessed value: it is opened when the overdue amount is `detail_from` or
more (Read From says which page a row came from). The payment list shows at most 100 tickets a
map. The rest of a fuller map (mostly map 9999, mineral and other interests without a map) are
opened one by one when their half-year tax is `detail_from` or more; the smaller ones are only
counted, as hidden. Tickets that the payment list leaves out are opened too: most are cancelled
or voided, which the 'Unpaid' list keeps for years, and those are dropped, as are tickets already
certified to the State Auditor (the state's own list has them).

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
import urllib.parse
import zlib
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal

from equity.adapters.gsa_search import Client, Export
from equity.adapters.http import Response

FIELDS = ("Ticket", "Tax Year", "Ticket Number", "Account", "Owner", "Owner 2", "Care Of",
          "Mail Street", "Mail City", "Mail State", "Mail Zip", "Lender", "Property", "Parcel",
          "Lot Size", "Acreage", "Deed Book", "Deed Page", "Tax Class", "Assessed Value",
          "Half Year Tax", "First Half Due", "Second Half Due", "Overdue", "Due Status",
          "Good Through", "Special Disposition",
          "Payable Online", "Read From", "Lien Date")  # fmt: skip
SEARCH = {"TPNAME": "", "TPACCT": "", "TPTYR": "", "TPTICK": "", "TPSX": "", "SMAP": " ",
          "SPAR": " ", "SSPAR": " ", "SBYMAP": "Search by Map/Parcel", "lyear": "",
          "rpb": "R", "pub": "U"}  # fmt: skip
PAY_ROWS = 100
HEADS = ["Ticket", "Type", "Taxpayer Name", "Address", "Half Yr Tax"]
MAX_PAGES = 1000
_PAGE = re.compile(r"Page\s+(\d+) of &nbsp;\s*(\d+)")
_ROW = re.compile(r'(?is)<tr class="?[gw]bg"?>(.*?)(?=<tr class="?[gw]bg"?>|$)')
_LINK = re.compile(
    r'(?i)href="(TICKET\.html\?TPTYR=(\d+)&(?:amp;)?TPTICK=(\d+)&(?:amp;)?TPSX=([^"]*))"'
)
_PID = re.compile(r"pid=\d\d-(\w\w)-(\w{4})-(\w{4})-(\w{4})'")
_PAY = re.compile(
    r"(?is)ticketp\.html\?TPTYR=(\d+)&(?:amp;)?TPTICK=(\d+)&(?:amp;)?TPSX=([^&']*)"
    r"&(?:amp;)?PAY=\d{5}([A-Z]{3})(\d{9})(\d{9})\d{9}(.*?)(?=<tr\b|</table>)"
)
_DUE = re.compile(r"([\d,.]+) If paid by: (\d\d/\d\d/\d{4})")
_NO_HALF = re.compile(r"Must pay Total Due|Lien Sale Pending|Suspended from Certification")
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
    # A list can start at a higher number (Braxton district 01: "Page 2 of 19"), its first page then
    # told by having no Previous link.
    at = _PAGE.search(page)
    first = int(at.group(1)) if at and "TASK=PREV" not in page else 1
    for number in range(first, MAX_PAGES + 1):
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


def _overdue(row: Ticket, first: Decimal, second: Decimal, today: date) -> Decimal:
    late = _late(int(row["year"]), today)
    return (first if late[0] else Decimal(0)) + (second if late[1] else Decimal(0))


def _base(row: Ticket, first: Decimal, second: Decimal, overdue: Decimal) -> Ticket:
    suffix = f"-{row['suffix']}" if row["suffix"] else ""
    return {
        "Ticket": f"{row['year']}-{row['number']}{suffix}", "Tax Year": row["year"],
        "Ticket Number": row["number"], "Parcel": f"{row['pid']}0000" if row["pid"] else "",
        "Half Year Tax": row["tax"], "First Half Due": f"{first:.2f}",
        "Second Half Due": f"{second:.2f}", "Overdue": f"{overdue:.2f}",
        "Lien Date": f"{row['year']}-07-01",
    }  # fmt: skip


def payable(client: Client, base: str, district: str, tax_map: str) -> dict[str, Ticket]:
    """The payment list of one tax map (at most 100 tickets), by year, number and suffix."""
    query = {"SEARCH": "4", "TPRINT": "0", "spage": "1", "SDIST": district,
             "SMAP": tax_map.lstrip("0") or "0", "SPAR": " ", "SSPAR": " "}  # fmt: skip
    page = _html(client.get(f"{base}/searchp.html?{urllib.parse.urlencode(query)}"))
    if "Amount Due" not in page:
        raise WvSheriffError(f"district {district} map {tax_map}: not the payment list")
    out = {}
    for year, number, suffix, flags, first, second, rest in _PAY.findall(page):
        cells = [_text(c) for c in re.findall(r"(?is)<td[^>]*>(.*?)</td>", rest)]
        if len(cells) != 4:
            raise WvSheriffError(f"ticket {year}-{number}: the payment list's columns changed")
        out[f"{year}/{number}/{suffix.strip()}"] = {
            "first": first, "second": second, "owner": cells[1], "address": cells[2],
            "online": "N" if flags == "XXX" else "Y"}  # fmt: skip
    return out


def ticket(
    page: str, row: Ticket, today: date, listed: tuple[Decimal, Decimal] | None = None
) -> Ticket | None:
    """One ticket's row from its own page, or None when it is cancelled, not overdue or now the
    State Auditor's to collect. A page that takes no half (the full year must be paid, or the lien
    is about to be sold) keeps that wording as Due Status, and the halves are the payment list's;
    without them, Overdue is the total the page asks for, or blank when it shows none. A wording
    not seen before is kept only when the payment list says what is owed."""
    number = _text(_cell(page, "Ticket Number"))
    if not number or number.split()[0].lstrip("0") != row["number"].lstrip("0"):
        raise WvSheriffError(f"asked for ticket {row['year']}-{row['number']}, got {number!r}")
    if re.search(r"(?i)ticket has been (?:cancell?ed|voided)", page):
        return None
    if not _text(_cell(page, "Owner Name")) and not _text(_cell(page, "Account Number")):
        raise WvSheriffError(f"ticket {row['year']}-{row['number']}: the site sent an empty form")
    shown = [_text(_cell(page, k)) for k in ("First Half", "Second Half")]
    if any("Certified to State Auditor" in s for s in shown):
        return None
    dues = [_DUE.fullmatch(s) for s in shown]
    worded = shown[0] == shown[1] not in ("", "none due") and dues == [None, None]
    status = shown[0] if worded and (listed or _NO_HALF.match(shown[0])) else ""
    total = None
    if status:
        total = _DUE.fullmatch(_text(_cell(page, "Total Due")))
    elif any(m is None and s != "none due" for m, s in zip(dues, shown, strict=True)):
        raise WvSheriffError(f"ticket {row['year']}-{row['number']}: due reads {shown}")
    first, second = (_money(m.group(1)) if m else Decimal(0) for m in dues)
    if status and listed:
        first, second = listed
    overdue = _overdue(row, first, second, today)
    if not overdue and not status:
        return None
    base = _base(row, first, second, overdue)
    if status and not overdue:
        base |= {"First Half Due": "", "Second Half Due": "",
                 "Overdue": f"{_money(total.group(1)):.2f}" if total else ""}  # fmt: skip
    owners, address = _lines(_cell(page, "Owner Name")), _lines(_cell(page, "Address"))
    city = _CITY.fullmatch(address[-1]) if address else None
    zip_code = f"{city.group(3)}-{city.group(4)}" if city and city.group(4) else ""
    parts = _text(_cell(page, "Parcel")).split()  # parcel, suffix, sub-suffix
    land = re.search(r"(?is)Property:</td>(.*?)<td[^>]*>Map:</td>", page)
    assessed = re.search(r'(?is)class="title">Total</td>\s*<td[^>]*>(.*?)</td>', page)
    # A second line under Special Disposition, such as "Previously Sold", with no label.
    note = re.search(r'(?is)Special Disposition:</td>.*?</tr>\s*<tr><td colspan="10">&nbsp;</td>'
                     r"<td[^>]*>(.*?)</td></tr>\s*</table>", page)  # fmt: skip
    late = _late(int(row["year"]), today)
    through = [date(int(m.group(2)[6:]), int(m.group(2)[:2]), int(m.group(2)[3:5]))
               for m, on in zip(dues, late, strict=True) if m and on]  # fmt: skip
    return {
        **base,
        "Account": _text(_cell(page, "Account Number")),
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
        "Assessed Value": _text(assessed.group(1)) if assessed else "",
        "Good Through": str(min(through)) if through else "",
        "Due Status": status.removesuffix("</sm"), "Read From": "ticket",
        "Special Disposition": "; ".join(filter(None, (
            _text(_cell(page, "Special Disposition")), _text(note.group(1)) if note else ""))),
    }  # fmt: skip


def district_parts(district: str, parts: int) -> list[dict[str, str]]:
    """A district as one partition, or as several that share out its tax maps."""
    if parts < 2:
        return [{"district": district}]
    return [{"district": district, "part": f"{i}/{parts}"} for i in range(1, parts + 1)]


def _in_part(tax_map: str, part: str) -> bool:
    """Whether a map belongs to part i/n: by a checksum, so it never moves to another part."""
    if not part:
        return True
    i, n = (int(x) for x in part.split("/"))
    return zlib.crc32(tax_map.encode()) % n == i - 1


def export_overdue(
    client: Client, base: str, params: Mapping[str, str], known: tuple[str, ...] = (),
    detail_from: Decimal = Decimal(0), today: date | None = None,
) -> Export:  # fmt: skip
    """The tickets with an overdue half in a tax district (or a part of its maps), as CSV."""
    base, today = base.rstrip("/"), today or datetime.now(UTC).date()
    limit, count, hidden = int(params.get("limit") or 0), 0, 0
    out = io.StringIO()
    writer = csv.DictWriter(out, FIELDS, restval="")
    writer.writeheader()
    maps: dict[str, list[Ticket]] = {}
    for row in unpaid(client, base, params["district"], known):
        if _late(int(row["year"]), today)[0] and _in_part(row["pid"][2:6], params.get("part", "")):
            maps.setdefault(row["pid"][2:6], []).append(row)
    for tax_map, rows in maps.items():
        listed = payable(client, base, params["district"], tax_map) if tax_map else {}
        for row in rows:
            due = listed.get(f"{row['year']}/{row['number']}/{row['suffix']}")
            found: Ticket | None = None
            halves = None
            if due is not None:
                first, second = Decimal(due["first"]) / 100, Decimal(due["second"]) / 100
                halves = (first, second)
                overdue = _overdue(row, first, second, today)
                if not overdue:
                    continue
                found = {**_base(row, first, second, overdue), "Owner": due["owner"],
                         "Mail Street": due["address"], "Read From": "list"}  # fmt: skip
            elif len(listed) >= PAY_ROWS and Decimal(row["tax"]) < detail_from:
                hidden += 1
                continue
            if found is None or Decimal(found["Overdue"]) >= detail_from:
                # A blank suffix is sent empty: most counties' sites read "%20" as another ticket.
                link = row["link"].strip().replace(" ", "%20")
                found = ticket(_html(client.get(f"{base}/{link}")), row, today, halves)
            if found is not None:
                writer.writerow({**found, "Payable Online": due["online"] if due else ""})
                count += 1
            if limit and count >= limit:
                return Export(out.getvalue().encode(), hidden)
    return Export(out.getvalue().encode() if count else b"", hidden)
