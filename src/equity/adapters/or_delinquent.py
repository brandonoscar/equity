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

import re
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any, ClassVar

from equity.adapters.base import Fetched, FetchRequest, HealthReport
from equity.adapters.gentax import (
    GuestSession,
    PageChanged,
    field_ids,
    field_values,
    listed,
    money,
    page_of,
    rows,
)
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


def parse_list(page: str) -> list[tuple[str, dict[str, str]]]:
    """(link, columns) of each debtor on one page of the list."""
    return listed(page, TABLE, COLUMNS)


def parse_debtor(page: str) -> dict[str, Any]:
    """The opened debtor: name, lien numbers and tax lines."""
    ids, values = field_ids(page), field_values(page)
    if not {"Name", LIEN_IDS} <= ids.keys():
        raise PageChanged("the opened debtor shows no name or lien numbers")
    lines = [
        {"business": row.cells[0] or None, "tax_type": row.cells[1],
         "amount_due": money(row.cells[2])}
        for row in rows(page)
        if row.table != TABLE and len(row.cells) == len(LINE_COLUMNS) and row.cells[1]
    ]  # fmt: skip
    return {"name": values.get(ids["Name"], ""),
            "lien_ids": re.findall(r"\d+", values.get(ids[LIEN_IDS], "")),
            "lines": lines}  # fmt: skip


def debtor_row(shown: dict[str, str], opened: dict[str, Any]) -> dict[str, Any]:
    """One debtor's compact row, from its line in the list and its opened view."""
    if opened["name"] != shown["Name"]:
        raise PageChanged("the opened debtor is not the one pressed")
    lines = opened["lines"]
    own = {n.strip().upper() for n in (shown["Name"], *shown["Alias/DBA"].split(";"))}
    businesses = list(dict.fromkeys(
        b for x in lines if (b := x["business"]) and b.upper() not in own))  # fmt: skip
    return {
        "name": shown["Name"], "spouse": shown["Spouse"] or None,
        "alias": shown["Alias/DBA"] or None, "city": shown["City"] or None,
        "state": shown["State"] or None, "amount_due": money(shown["Amount Due"]),
        "tax_types": ("; ".join(sorted({x["tax_type"] for x in lines})) or "Delinquent tax")
        + ("" if opened["lien_ids"] else " (no lien number shown)"),
        "lien_ids": ", ".join(opened["lien_ids"]) or None, "businesses": len(businesses),
        **{f"business{i}": b for i, b in enumerate(businesses[:MAX_BUSINESSES], start=1)},
        "lines": "; ".join(
            f"{x['business'] or ''} | {x['tax_type']} | {x['amount_due'] or ''}" for x in lines
        ) or None,
    }  # fmt: skip


def _open() -> tuple[GuestSession, str]:
    """A guest session with the list's first page shown."""
    site = GuestSession(BASE, BASE)
    page = site.press(site.begin(), MENU)
    page_of(page)
    return site, page


class OregonDelinquentTaxpayers(LienAdapter):
    config: ClassVar[LienConfig] = CONFIG
    source_id = "or.dor.delinquent_taxpayers"
    pii_fields: ClassVar[tuple[str, ...]] = CONFIG.pii_fields

    def partitions(self) -> Iterator[dict[str, str]]:
        for number in range(1, page_of(_open()[1])[1] + 1):
            yield {"page": str(number)}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: page; limit (fixtures: first debtors only)."""
        number = int(request.params["page"])
        limit = int(request.params.get("limit") or 0) or None
        site, page = _open()
        if number > 1:
            page = site.turn_to(TABLE, number)
        debtors = parse_list(page)
        if not debtors:
            raise PageChanged(f"page {number}: no debtors")
        opened = [debtor_row(row, parse_debtor(str(site.event(link).get("html") or "")))
                  for link, row in debtors[:limit]]  # fmt: skip
        return Fetched(self.source_id, BASE, datetime.now(UTC), 200,
                       canonical_json({"page": number, "rows": opened}),
                       "application/json")  # fmt: skip

    def health(self) -> HealthReport:
        """Up when the list still opens."""
        now = datetime.now(UTC)
        try:
            page = _open()[1]
            parse_list(page)
        except (PageChanged, OSError) as exc:
            return HealthReport(self.source_id, False, now, str(exc)[:200])
        return HealthReport(self.source_id, True, now, f"{page_of(page)[1]} pages of debtors")
