"""QPayBill county tax sites (<name>.qpaybill.com, PUBLIQ / Springbrook): unpaid real estate tax.

    GET  /Taxes/TaxesDefaultType4.aspx   the search form (kind, paid or not, year, name)
    POST /Taxes/TaxesDefaultType4.aspx   the bills found, 25 a page; __doPostBack turns the page
    GET  /Taxes/TaxesDetailsType4.aspx   one bill: owner, map number, penalty, cost, balance

South Carolina treasurers post their bills here. A search for the name '%' with 'Unpaid', 'Real
Estate' and a tax year finds every unpaid bill of that year. An answer holds at most 100 bills and
then says 'Too many hits', so a cut answer is asked again by the start of the owner's name, one more
character at a time. Every bill seen in a cut answer must come back in the smaller ones: a few that
do not are counted as hidden, more than a few refuse the partition.

The bills kept are those marked Unpaid and those marked Sold at Tax Sale (the owner may still be in
the redemption year); the status is a column. A search for unpaid bills also shows some marked Paid
with nothing due: they are left out. Amount Due is the site's balance: tax, penalty, costs and fees,
less credits.

South Carolina property tax is due by January 15 of the next year (S.C. Code 12-45-70), so the bills
of the running year are not late and are not asked for. The list offers the last ten years.
Lien Date is December 31 before the tax year, when the tax becomes a first lien (12-49-20).

A mobile home is taxed as real estate, sometimes under the number of the land it stands on, whose
owner may be someone else: the description shows its make and size.

No login, CAPTCHA or terms of use; robots.txt answers 404 (checked 2026-12-23). Some counties'
own addresses (dilloncountysctaxes.com) only redirect here, and lose a search sent to them: a config
names the qpaybill.com address. Used by equity.adapters.liens (`api: qpaybill`).
"""

from __future__ import annotations

import csv
import html
import io
import re
import string
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal

from equity.adapters.gsa_search import Client, Export

FIELDS = ("Bill", "Notice", "Tax Year", "Status", "Owner", "Mail Street", "Mail City",
          "Mail State", "Mail Zip", "Property Address", "Map Number", "Tax Id", "Description",
          "Amount Due", "Penalty", "Cost", "Market Value", "Issue Date", "Lien Date")  # fmt: skip
YEARS = 10  # tax years the site offers, the running one aside
FORM, DETAIL = "Taxes/TaxesDefaultType4.aspx", "Taxes/TaxesDetailsType4.aspx"
# After the bill's number, which each county names its own way ('Notice No.', 'Receipt No.').
HEADS = ["Name / Property Address", "Year", "Description", "Identification No.",
         "Type", "Status", "Payment Date", "Amount"]  # fmt: skip
KEPT, LEFT_OUT = {"Unpaid", "Sold at Tax Sale"}, {"Paid"}
MAX_ROWS, PAGE_ROWS = 100, 25
# '%' and '_' stand for any characters in a search, and an apostrophe may break one: none is sent.
NAME_CHARS = string.ascii_uppercase + string.digits + " &.,-(#/"
MAX_NAME = 24  # characters of an owner's name tried before a slice is given up
MAX_LOST = 0.01  # share of a partition's bills that may show only in a cut answer (or 2)
_BOX = "ctl00$MainContent$"
_ID = "ctl00_MainContent_"
_GRID = "ctl00$MainContent$gvSearchResults"
_CITY = re.compile(r"(.*?),?\s+([A-Z]{2})\s+(\d{5})(?:[ -]?(\d{4}))?")

Bill = dict[str, str]


class QPayBillError(RuntimeError):
    """The site's answer is not the page this module reads."""


def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", fragment)).split())


def _money(shown: str) -> str:
    return f"{Decimal(re.sub(r'[$,\s]', '', shown) or '0'):.2f}"


def _hidden(page: str) -> dict[str, str]:
    out = {}
    for tag in re.findall(r'<input type="hidden"[^>]*>', page):
        name, value = re.search(r'name="([^"]*)"', tag), re.search(r'value="([^"]*)"', tag)
        if name:
            out[name.group(1)] = html.unescape(value.group(1)) if value else ""
    return out


def _span(page: str, name: str) -> str:
    """The inside of a labelled value on a bill's page ('' when it is not shown)."""
    m = re.search(rf'(?s)<span id="{_ID}{name}"[^>]*>(.*?)</span>', page)
    return m.group(1) if m else ""


def message(page: str) -> str:
    return _text(_span(page, "lblError"))


def bills(page: str) -> list[Bill]:
    """The bills on one page of an answer."""
    m = re.search(r'(?s)<table[^>]*id="ctl00_MainContent_gvSearchResults"[^>]*>(.*)</table>', page)
    if m is None or _text(m.group(1)).startswith("No records matched"):
        return []
    heads = [_text(h) for h in re.findall(r"(?s)<th\b[^>]*>(.*?)</th>", m.group(1))]
    if not heads or not heads[0].endswith("No.") or heads[1 : len(HEADS) + 1] != HEADS:
        raise QPayBillError(f"the result columns changed: {heads}")
    out = []
    for row in re.findall(r'(?s)<tr class="gv(?:alt)?row">(.*?)</tr>', m.group(1)):
        cells = re.findall(r"(?s)<td[^>]*>(.*?)</td>", row)
        link = re.search(r'href="TaxesDetailsType4\.aspx\?([^"]+)"', row)
        if len(cells) <= len(HEADS) or link is None:
            raise QPayBillError("a results row is not a bill")
        name, _, address = cells[1].partition("<br")
        out.append({"link": html.unescape(link.group(1)), "notice": _text(cells[0]),
                    "owner": _text(name), "address": _text(address.partition(">")[2]),
                    "year": _text(cells[2]), "description": _text(cells[3]),
                    "number": _text(cells[4]), "type": _text(cells[5]),
                    "status": _text(cells[6]), "due": _money(_text(cells[8]))})  # fmt: skip
    return out


class _Search:
    """One county's unpaid real estate bills of one tax year."""

    def __init__(self, client: Client, base: str, year: str) -> None:
        self.client, self.year = client, year
        self.url = f"{base.rstrip('/')}/{FORM}"
        self.page = self._read(client.get(self.url).content)
        if f'name="{_BOX}txtCriteriaBox"' not in self.page or f'value="{year}"' not in self.page:
            raise QPayBillError(f"no search form that offers {year}")
        self.whole: dict[str, Bill] = {}
        self.cut: dict[str, Bill] = {}

    def _read(self, content: bytes) -> str:
        page = content.decode("utf-8", "replace")
        if re.search(r"captcha|turnstile", page, re.IGNORECASE):
            raise QPayBillError("the site shows a CAPTCHA: stop, do not work around it")
        return page

    def _post(self, page: str, name: str, **extra: str) -> str:
        fields = {"__EVENTTARGET": "", "__EVENTARGUMENT": "", **_hidden(page),
                  _BOX + "SearchType": "radRealEstateButton",
                  _BOX + "PaidStatus": "radUnpaidButton",
                  _BOX + "ddlYearList": self.year, _BOX + "ddlCriteriaList": "Name",
                  _BOX + "txtCriteriaBox": name, **extra}  # fmt: skip
        page = self._read(self.client.post_form(self.url, fields).content)
        box = re.search(rf'<input name="{re.escape(_BOX)}txtCriteriaBox"[^>]*>', page)
        shown = re.search(r'value="([^"]*)"', box.group(0)) if box else None
        if shown is None or html.unescape(shown.group(1)).strip() != name.strip():
            raise QPayBillError(f"the site did not search for {name!r}")
        return page

    def ask(self, name: str) -> bool:
        """Read every page of one answer; False when the site cut it."""
        page = self._post(self.page, name, **{_BOX + "btnSearch": "Search"})
        cut = "Too many hits" in message(page)
        found, number = {b["link"]: b for b in bills(page)}, 1
        while f"Page${number + 1}&#39;" in page or f"Page${number + 1}'" in page:
            number += 1
            page = self._post(page, name, **{"__EVENTTARGET": _GRID,
                                             "__EVENTARGUMENT": f"Page${number}"})  # fmt: skip
            more = {b["link"]: b for b in bills(page)}
            if not more or more.keys() <= found.keys():
                raise QPayBillError(f"page {number} of {name!r} did not open")
            found |= more
        for bill in found.values():
            if bill["year"] != self.year or bill["type"] != "RealEstate":
                raise QPayBillError(f"a {bill['type']} bill of {bill['year']} in the answer")
        cut = cut or len(found) == MAX_ROWS
        if len(found) > MAX_ROWS:
            raise QPayBillError(f"{len(found)} bills in one answer: the site's limit has changed")
        (self.cut if cut else self.whole).update(found)
        return not cut

    def by_name(self, start: str) -> None:
        if len(start) >= MAX_NAME:
            raise QPayBillError(f"over {MAX_ROWS} bills for one owner name")
        for c in NAME_CHARS:
            if c == " " and (not start or start.endswith(" ")):
                continue  # the site trims the name it is given: 'M ' is answered like 'M'
            if not self.ask(start + c):
                self.by_name(start + c)


def bill_page(page: str, bill: Bill) -> dict[str, str]:
    """One bill as a row, from its own page and the list."""
    if _text(_span(page, "lblReceiptNo")) != bill["notice"]:
        raise QPayBillError(f"the page is not bill {bill['notice']}'s")
    lines = [_text(x) for x in re.split(r"(?i)<br\s*/?>", _span(page, "LabelAddress"))]
    lines = [x for x in lines if x]
    city = _CITY.fullmatch(lines[-1]) if len(lines) > 1 else None
    about = [_text(_span(page, n)) for n in ("lblDesc", "lblDesc2")]
    return {
        "Bill": f"{bill['year']}-{bill['notice']}", "Notice": bill["notice"],
        "Tax Year": bill["year"], "Status": bill["status"],
        "Owner": _text(_span(page, "lblName")) or bill["owner"],
        "Mail Street": lines[-2] if city else "", "Mail City": city.group(1) if city else "",
        "Mail State": city.group(2) if city else "", "Mail Zip": city.group(3) if city else "",
        "Property Address": _text(_span(page, "lblPropAddress")) or bill["address"],
        "Map Number": _text(_span(page, "lblMapNo")) or bill["number"],
        "Tax Id": _text(_span(page, "lblDorNo")),
        "Description": " ".join(x for x in about if x) or bill["description"],
        "Amount Due": bill["due"], "Penalty": _money(_text(_span(page, "lblPenalty"))),
        "Cost": _money(_text(_span(page, "lblCost"))),
        "Market Value": _text(_span(page, "lblMarketVal")).replace(",", ""),
        "Issue Date": issue_date(_text(_span(page, "lblNoticeIssueDate"))),
        "Lien Date": f"{int(bill['year']) - 1}-12-31",
    }  # fmt: skip


def issue_date(shown: str) -> str:
    """'10/09/25' -> '2025-10-09'; '' when the bill gives none."""
    if not shown.strip("/ 0"):
        return ""
    return datetime.strptime(shown, "%m/%d/%y").replace(tzinfo=UTC).date().isoformat()


def export_unpaid(client: Client, base: str, params: Mapping[str, str]) -> Export:
    """The unpaid real estate bills of tax year `year`, as CSV; `limit` opens only the first few."""
    found = _Search(client, base, params["year"])
    limit = int(params.get("limit") or 0)
    if not found.ask("%"):
        if limit:  # a sample does not need the rest
            found.whole, found.cut = found.cut, {}
        else:
            found.by_name("")
    lost = {k: b for k, b in found.cut.items() if k not in found.whole}
    every = found.whole | lost
    if len(lost) > max(2, MAX_LOST * len(every)):
        raise QPayBillError(f"{len(lost)} of {len(every)} bills show only in answers that were cut")
    odd = {b["status"] for b in every.values()} - KEPT - LEFT_OUT
    if odd:
        raise QPayBillError(f"bills with status {sorted(odd)}")
    due = sorted((b for b in every.values() if b["status"] in KEPT), key=lambda b: b["link"])
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, FIELDS, lineterminator="\n")
    writer.writeheader()
    for bill in due[: limit or None]:
        page = client.get(f"{base.rstrip('/')}/{DETAIL}?{bill['link']}").content
        writer.writerow(bill_page(page.decode("utf-8", "replace"), bill))
    return Export(out.getvalue().encode() if due else b"", len(lost))
