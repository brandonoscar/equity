"""Oregon Department of Revenue delinquent taxpayer list, statewide.

Under ORS 305.806 the department publishes taxpayers with at least $50,000 of unresolved
delinquent tax debt (a debtor stays listed while the balance is paid down), in Revenue Online
(revenueonline.dor.oregon.gov), free and with no login: 4,294 debtors on 2026-12-23. Debts in
bankruptcy, on appeal or on a payment plan are meant to be left off, and a resolved debt leaves
the list within 14 days, so the list is rebuilt, not added to.

The list is a table of 100 debtors a page: name, spouse, other names, city, state and total due.
Pressing a name shows the debtor's lien identification numbers and the debt by tax type, each with
the business it is owed for: people found personally responsible for a business's tax are listed
by name, so a payroll-tax line ties the person to the company. One fetch is one page of the
list with each of its debtors opened, one request a second at most: about two hours for all of them.

Each debtor is one TAX_LIEN_STATE instrument for the total due, dated by the fetch (the list
prints no date); doc_type_raw is the tax types, and says so for the few shown with no lien number.
The debtor is the listed name. The spouse the list prints and the businesses named on the tax lines
(other than the debtor's own names) are 'other' parties: the list does not say they owe the debt.
Other names, lien numbers and the tax lines are kept in the source record. No street, county or
parcel is printed, so a lead from this list alone is by name and city.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, ClassVar

from equity.adapters.base import Fetched, FetchRequest, HealthReport
from equity.adapters.gentax import GuestSession, PageChanged
from equity.adapters.liens import LienAdapter, LienConfig
from equity.adapters.rows import canonical_json

BASE = "https://revenueonline.dor.oregon.gov/tap/_/"
MENU = "Delinquent Taxpayer List"
TABLE = "Dd-q"
COLUMNS = ("Name", "Spouse", "Alias/DBA", "City", "State", "Amount Due")
LINE_COLUMNS = ("Business Name", "Tax Type", "Amount Due")
LIEN_IDS = "Lien Ids"
MAX_BUSINESSES = 12  # businesses named on one debtor's tax lines, kept as parties

CONFIG = LienConfig({
    "source_id": "or.dor.delinquent_taxpayers",
    "state": "OR",
    "county_fips": "41",
    "api": "html",
    "url": BASE,
    "listed_on": "list_read_on",
    "date_field": "list_read_on",
    "uid": ["name", "alias", "city", "state"],
    "doc_type": "TAX_LIEN_STATE",
    "doc_type_raw": {"field": "tax_types"},
    "amount": "amount_due",
    "parties": [
        {"role": "debtor", "name": "name", "address": {"city": "city", "state": "state"}},
        {"role": "other", "name": "spouse"},
        *({"role": "other", "name": f"business{i}"} for i in range(1, MAX_BUSINESSES + 1)),
        {"role": "creditor", "const": "Oregon Department of Revenue"},
    ],
    "extra_pii": ["alias", "lines"],
    "terms": {
        "url": "https://www.oregon.gov/dor/programs/Collections/Pages/delinquent-taxpayers.aspx",
        "summary": (
            "Oregon DOR publishes the list free in Revenue Online, no login, under ORS 305.806 "
            "(taxpayers owing at least $50,000). The page states no license, reuse limit or "
            "limit on automated access; revenueonline.dor.oregon.gov/robots.txt answers 404 "
            "(no rules)."
        ),
        "checked_on": "2026-12-23",
        "robots_checked_on": "2026-12-23",
        "cost_model": "free",
    },
})  # fmt: skip

LINK = re.compile(r'<a[^>]*data-linkid="([^"]+)"[^>]*>(.*?)</a>', re.S)
CAPTION = re.compile(r'<span id="caption2_([^"]+)"[^>]*>(.*?)</span>', re.S)
HEADER = re.compile(r'<th id="([^"]+)-CH".*?<button[^>]*>(.*?)</button>', re.S)
ROW = re.compile(r'<tr data-row="(\d+)" id="([^"]+)-\1".*?</tr>', re.S)
CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
PAGE = re.compile(r"Page (\d+) of (\d+)")


def _text(markup: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def _money(printed: str) -> str | None:
    try:
        return str(Decimal(printed.replace(",", "").replace("$", "")))
    except InvalidOperation:
        return None


def parse_list(page: str) -> list[tuple[str, dict[str, str]]]:
    """(link, columns) of each debtor on one page of the list, in order. The links are numbered
    through the whole list, not per page. Raises when the columns are not the list's."""
    names = [_text(label) for _, label in HEADER.findall(page)]
    if tuple(names[-len(COLUMNS) :]) != COLUMNS:
        raise PageChanged(f"list columns are {names[-len(COLUMNS) :]}")
    debtors = []
    for m in ROW.finditer(page):
        if m[2] != TABLE:
            continue
        cells, link = [_text(c) for c in CELL.findall(m[0])], LINK.search(m[0])
        if len(cells) != len(COLUMNS) or link is None:
            raise PageChanged("a debtor row with other columns")
        debtors.append((link[1], dict(zip(COLUMNS, cells, strict=True))))
    return debtors


def parse_debtor(page: str) -> dict[str, Any]:
    """The opened debtor: name, lien numbers and tax lines."""
    fields = {_text(label): key for key, label in CAPTION.findall(page)}
    if not {"Name", LIEN_IDS} <= fields.keys():
        raise PageChanged("the opened debtor shows no name or lien numbers")

    def value(label: str) -> str:
        m = re.search(rf'<input[^>]*id="{re.escape(fields[label])}"[^>]*>', page)
        found = re.search(r'value="([^"]*)"', m[0]) if m else None
        return " ".join(html.unescape(found[1]).split()) if found else ""

    lines = []
    for m in ROW.finditer(page):
        cells = [_text(c) for c in CELL.findall(m[0])]
        if m[2] != TABLE and len(cells) == len(LINE_COLUMNS) and cells[1]:
            lines.append({"business": cells[0] or None, "tax_type": cells[1],
                          "amount_due": _money(cells[2])})  # fmt: skip
    return {"name": value("Name"), "lien_ids": re.findall(r"\d+", value(LIEN_IDS)),
            "lines": lines}  # fmt: skip


def debtor_row(listed: dict[str, str], opened: dict[str, Any]) -> dict[str, Any]:
    """One debtor's compact row, from its line in the list and its opened view."""
    if opened["name"] != listed["Name"]:
        raise PageChanged("the opened debtor is not the one pressed")
    lines = opened["lines"]
    own = {n.strip().upper() for n in (listed["Name"], *listed["Alias/DBA"].split(";"))}
    businesses = list(dict.fromkeys(
        b for x in lines if (b := x["business"]) and b.upper() not in own))  # fmt: skip
    return {
        "name": listed["Name"], "spouse": listed["Spouse"] or None,
        "alias": listed["Alias/DBA"] or None, "city": listed["City"] or None,
        "state": listed["State"] or None, "amount_due": _money(listed["Amount Due"]),
        "tax_types": ("; ".join(sorted({x["tax_type"] for x in lines})) or "Delinquent tax")
        + ("" if opened["lien_ids"] else " (no lien number shown)"),
        "lien_ids": ", ".join(opened["lien_ids"]) or None, "businesses": len(businesses),
        **{f"business{i}": b for i, b in enumerate(businesses[:MAX_BUSINESSES], start=1)},
        "lines": "; ".join(
            f"{x['business'] or ''} | {x['tax_type']} | {x['amount_due'] or ''}" for x in lines
        ) or None,
    }  # fmt: skip


@dataclass
class DelinquentList(GuestSession):
    start: str = BASE
    base: str = BASE
    pages: int = 0

    def open(self) -> str:
        """The list's first page."""
        links = [key for key, label in LINK.findall(self.begin()) if _text(label) == MENU]
        if not links:
            raise PageChanged(f"{BASE}: no '{MENU}' link")
        return self._shown(self.event(links[0]), 1)

    def turn_to(self, number: int) -> str:
        return self._shown(
            self.post("SelectTablePage", {"TABLE_VIEW__": TABLE, "TABLE_PAGE__": str(number)}),
            number,
        )

    def _shown(self, answer: dict[str, Any], number: int) -> str:
        page = str(answer.get("html") or "")
        found = PAGE.search(_text(page))
        if found is None or int(found[1]) != number:
            raise PageChanged(f"page {number} was not shown")
        self.pages = int(found[2])
        return page

    def debtor(self, link: str) -> str:
        return str(self.event(link).get("html") or "")


class OregonDelinquentTaxpayers(LienAdapter):
    config: ClassVar[LienConfig] = CONFIG
    source_id = "or.dor.delinquent_taxpayers"
    pii_fields: ClassVar[tuple[str, ...]] = CONFIG.pii_fields

    def partitions(self) -> Iterator[dict[str, str]]:
        site = DelinquentList()
        site.open()
        for number in range(1, site.pages + 1):
            yield {"page": str(number)}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: page; limit (fixtures: first debtors only)."""
        number = int(request.params["page"])
        limit = int(request.params.get("limit") or 0) or None
        site = DelinquentList()
        page = site.open()
        if number > 1:
            page = site.turn_to(number)
        listed = parse_list(page)
        if not listed:
            raise PageChanged(f"page {number}: no debtors")
        rows = [debtor_row(row, parse_debtor(site.debtor(link))) for link, row in listed[:limit]]
        return Fetched(self.source_id, BASE, datetime.now(UTC), 200,
                       canonical_json({"page": number, "rows": rows}),
                       "application/json")  # fmt: skip

    def health(self) -> HealthReport:
        """Up when the list still opens."""
        now = datetime.now(UTC)
        site = DelinquentList()
        try:
            parse_list(site.open())
        except (PageChanged, OSError) as exc:
            return HealthReport(self.source_id, False, now, str(exc)[:200])
        return HealthReport(self.source_id, True, now, f"{site.pages} pages of debtors")
