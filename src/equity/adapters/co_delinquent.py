"""Colorado Department of Revenue public lists of delinquent taxpayers, statewide.

Under C.R.S. 24-35-117 the department publishes taxpayers owing more than $20,000 that stayed unpaid
for six months, after a written notice and 60 days to pay; a name is taken off 15 days after the
debt is paid in full. Revenue Online (www.colorado.gov/revenueonline) shows two lists to anyone,
free and with no login: persons (307 pages of 25 on 2026-12-23) and businesses (169 pages).

A list row is name, spouse or trade name, and total due. Pressing a name shows the mailing address
and the debt by tax type and period. One fetch is PAGES_A_FETCH pages of a list with each debtor on
them opened, one request a second at most: about five hours for both lists.

Each debtor on a list is one TAX_LIEN_STATE instrument for the total that list prints, dated by the
fetch (the lists print no date). The lists say a debt is delinquent, not that a lien was filed: the
source's debt kind is tax_delinquency. A debtor can be on both lists: the persons total is the
income tax and the businesses total the rest, while the opened view shows every tax line. One
debtor can also have several rows on a list, for different taxes or periods. So the lines kept with
a row are the ones that make up its own total, and their types and periods identify the row; when no
lines do, all of them are kept and the total identifies it.
'Offc./Partner' is the department's label for a business's tax owed by an officer or partner.
A foreign address keeps its street and city; its region and postal code are in the source record.
The spouse-or-trade-name column does not say which it is, so it is an 'other' party.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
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

BASE = "https://www.colorado.gov/revenueonline/_/"
MENU = "Delinquent Taxpayer Lists"
LISTS = {"persons": "List of delinquent persons", "businesses": "List of delinquent businesses"}
TABLE = "Dc-l5"
COLUMNS = ("Name", "Spouse/DBA", "Amount Due")
INCOME = "Indiv Income"
PAGES_A_FETCH = 4
STATES = frozenset(re.findall(
    "..", "ALAKAZARCACOCTDEDCFLGAHIIDILINIAKSKYLAMEMDMAMIMNMSMOMTNENVNHNJNMNYNCNDOHOKORPARISCSDTN"
    "TXUTVTVAWAWVWIWYPRVIGUASMPAAAEAP"))  # fmt: skip

CONFIG = LienConfig({
    "source_id": "co.dor.delinquent_taxpayers",
    "state": "CO",
    "county_fips": "08",
    "api": "html",
    "url": BASE,
    "listed_on": "list_read_on",
    "date_field": "list_read_on",
    "uid": ["list", "name", "other_name", "street", "zip", "tax_types", "first_period",
            "last_period", "unmatched_total"],
    "doc_type": "TAX_LIEN_STATE",
    "doc_type_raw": {"field": "tax_types"},
    "amount": "amount_due",
    "parties": [
        {"role": "debtor", "name": "name",
         "address": {"line1": "street", "city": "city", "state": "state", "zip": "zip"}},
        {"role": "other", "name": "other_name"},
        {"role": "creditor", "const": "Colorado Department of Revenue"},
    ],
    "extra_pii": ["street2"],
    "terms": {
        "url": "https://www.colorado.gov/revenueonline/_/",
        "summary": (
            "Colorado DOR publishes the lists free in Revenue Online, no login, under C.R.S. "
            "24-35-117 (over $20,000 and unpaid six months). The page states no license, reuse "
            "limit or limit on automated access; www.colorado.gov/robots.txt does not name "
            "/revenueonline/."
        ),
        "checked_on": "2026-12-23",
        "robots_checked_on": "2026-12-23",
        "cost_model": "free",
    },
})  # fmt: skip


def parse_debtor(page: str) -> dict[str, Any]:
    """The opened debtor: name, address and tax lines. Only the first address line is labelled: the
    fields after it are the second line, city, state and ZIP."""
    ids, values = field_ids(page), field_values(page)
    if not {"Name", "Address"} <= ids.keys() or ids["Address"] not in values:
        raise PageChanged("the opened debtor shows no name or address")
    keys = list(values)
    at = keys.index(ids["Address"])
    address = [values[k] for k in keys[at : at + 5]]
    if len(address) != 5:
        raise PageChanged("the address has other fields")
    lines = [{"tax_type": row.cells[0], "period": row.cells[1], "amount_due": money(row.cells[2])}
             for row in rows(page)
             if row.table != TABLE and len(row.cells) == 3 and row.cells[0]]  # fmt: skip
    return {"name": values.get(ids["Name"], ""), "address": address, "lines": lines}


def own_lines(
    which: str, total: str | None, lines: list[dict[str, Any]]
) -> list[dict[str, Any]] | None:
    """The tax lines behind a listed total (see the module's note): the list's kind of tax, or the
    first run of lines, printed one after another, that adds up to it. None when neither does."""
    due = Decimal(total or 0)
    part = [x for x in lines if (x["tax_type"] == INCOME) == (which == "persons")]
    if part and sum((Decimal(x["amount_due"] or 0) for x in part), Decimal(0)) == due:
        return part
    for start in range(len(lines)):
        run = Decimal(0)
        for end in range(start, len(lines)):
            run += Decimal(lines[end]["amount_due"] or 0)
            if run == due:
                return lines[start : end + 1]
    return None


def us_address(region: str, postal: str) -> bool:
    return region in STATES and re.fullmatch(r"\d{5}(\d{4})?", postal) is not None


def _iso(printed: str) -> str | None:
    m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", printed)
    return f"{m[3]}-{m[1]}-{m[2]}" if m else None


def debtor_row(which: str, shown: dict[str, str], opened: dict[str, Any]) -> dict[str, Any]:
    """One debtor's compact row, from its line in the list and its opened view."""
    if opened["name"] != shown["Name"]:
        raise PageChanged("the opened debtor is not the one pressed")
    street, street2, city, region, postal = opened["address"]
    here = us_address(region, postal)
    total = money(shown["Amount Due"])
    matched = own_lines(which, total, opened["lines"])
    lines = opened["lines"] if matched is None else matched
    periods = sorted(p for x in lines if (p := _iso(x["period"])))
    return {
        "list": which, "name": shown["Name"], "other_name": shown["Spouse/DBA"] or None,
        "street": street or None, "street2": street2 or None, "city": city or None,
        "state": region if here else None, "zip": postal[:5] if here else None,
        "foreign_region": None if here else f"{region} {postal}".strip() or None,
        "amount_due": total, "unmatched_total": total if matched is None else None,
        "tax_types": "; ".join(sorted({x["tax_type"] for x in lines})) or "Delinquent tax",
        "first_period": periods[0] if periods else None,
        "last_period": periods[-1] if periods else None,
        "lines": "; ".join(f"{x['tax_type']} | {_iso(x['period']) or x['period']} | "
                           f"{x['amount_due'] or ''}" for x in lines) or None,
    }  # fmt: skip


def _open(which: str) -> tuple[GuestSession, str]:
    """A guest session with the list's first page shown."""
    site = GuestSession(BASE, BASE)
    page = site.press(site.press(site.begin(), MENU), LISTS[which])
    page_of(page)
    return site, page


class ColoradoDelinquentTaxpayers(LienAdapter):
    config: ClassVar[LienConfig] = CONFIG
    source_id = "co.dor.delinquent_taxpayers"
    pii_fields: ClassVar[tuple[str, ...]] = CONFIG.pii_fields

    def partitions(self) -> Iterator[dict[str, str]]:
        for which in LISTS:
            for number in range(1, page_of(_open(which)[1])[1] + 1, PAGES_A_FETCH):
                yield {"list": which, "page": str(number)}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: list, page (the first of PAGES_A_FETCH); limit (fixtures: first debtors only)."""
        which, first = request.params["list"], int(request.params["page"])
        limit = int(request.params.get("limit") or 0) or None
        site, page = _open(which)
        last = page_of(page)[1]
        opened: list[dict[str, Any]] = []
        for number in range(first, min(first + PAGES_A_FETCH, last + 1)):
            if number > 1:
                page = site.turn_to(TABLE, number)
            for link, row in listed(page, TABLE, COLUMNS):
                if limit and len(opened) >= limit:
                    break
                answer = site.event(link)
                opened.append(debtor_row(which, row, parse_debtor(str(answer.get("html") or ""))))
        if not opened:
            raise PageChanged(f"{which}, page {first}: no debtors")
        if sum(r["zip"] is not None for r in opened) * 2 < len(opened):
            raise PageChanged("the address fields are not in the order expected")
        return Fetched(self.source_id, BASE, datetime.now(UTC), 200,
                       canonical_json({"list": which, "page": first, "rows": opened}),
                       "application/json")  # fmt: skip

    def health(self) -> HealthReport:
        """Up when a list still opens."""
        now = datetime.now(UTC)
        try:
            page = _open("persons")[1]
            listed(page, TABLE, COLUMNS)
        except (PageChanged, OSError) as exc:
            return HealthReport(self.source_id, False, now, str(exc)[:200])
        return HealthReport(self.source_id, True, now, f"{page_of(page)[1]} pages of persons")
