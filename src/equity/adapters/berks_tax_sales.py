"""Berks County (Reading) PA Tax Claim Bureau sold lists: every property sold at the upset sale and
the judicial sale of each year, one PDF per sale linked on the Tax Sale Information page.

A row gives the parcel id, the winning bid and the buyer; lists from 2023 on add the situs and
the previous owner. Column positions change from list to list, so they are read from each list's
own header. One TAX_LIEN_STATE per parcel and sale (the tax claim it was sold under) with a
deed_sale event. A list that prints its count or bid total must match the rows read.

The buyers' email, phone and street addresses the lists also print are never kept. The 2021 and
2022 upset lists print only the day they were made, not the sale day, so they date the row but
give no event; the 2021 and 2022 judicial lists print no date at all and are not loaded. Parcel
ids that lost their leading zero (districts 01 to 09) get it back.
"""

from __future__ import annotations

import html
import re
import urllib.parse
from datetime import UTC, datetime
from decimal import Decimal

from equity.adapters.berks_deeds import HOST, BerksFiles, SiteChanged
from equity.adapters.liens import LienConfig, text_date, us_short_date
from equity.adapters.pdf_lists import pdf_lines

PAGE = f"{HOST}/departments/tax-claim-bureau/tax-sale-information"
_LIST = re.compile(
    r'href="(/getmedia/[^"]+/20\d\d[-_](?:Judicial|Upset)[-_]Sale[-_]Sold[-_]List\.pdf)"'
)
_UNDATED = re.compile(r"/202[12][-_]Judicial")
_PIN = re.compile(r"\d{13,17}[A-Z0-9]{0,3}")
_MONEY = re.compile(r"\$?\s*(\d[\d,]*\.\d\d)")
_DATE = re.compile(r"\d{1,2}/\d{1,2}/\d{2,4}|[A-Z][a-z]+ \d{1,2}, 20\d\d")
# The header text of each column read; every other header only bounds the one before it.
_COLUMNS = {
    "Situs": "situs",
    "Property Location": "situs",
    "Previous Owner": "previous_owner",
    "Name": "buyer",
    "High Bidder Name": "buyer",
}


def sold_rows(pdf: bytes, url: str) -> list[dict[str, str]]:
    """One row per parcel sold; a list that prints other totals than the rows read fails."""
    kind = "Judicial" if "Judicial" in url else "Upset"
    rows: list[dict[str, str]] = []
    heads: dict[float, str] = {}
    before: list[str] = []
    totals: list[tuple[int | None, Decimal | None]] = []
    for _, runs in pdf_lines(pdf):
        cells = [(t.x, " ".join(t.text.split())) for t in runs if t.text.strip()]
        texts = [c for _, c in cells]
        pin = next((c for c in texts if _PIN.fullmatch(c)), None)
        money = [Decimal(m[1].replace(",", "")) for c in texts if (m := _MONEY.fullmatch(c))]
        if pin is None:
            if not rows:
                before += texts
                heads |= {x: c for x, c in cells if c not in ("Winning Bid", "Amount")}
            elif money or texts[0].startswith("Total"):
                counts = [int(c) for c in texts if c.isdigit()]
                totals.append((counts[0] if counts else None, money[0] if money else None))
            continue
        if not money:
            raise SiteChanged(f"{url}: a parcel with no bid")
        row = dict.fromkeys(_COLUMNS.values(), "")
        for x, c in cells:
            name = _COLUMNS.get(heads[max((h for h in heads if h <= x + 14), default=min(heads))])
            if name:
                row[name] = f"{row[name]} {c}".strip()
        rows.append(row | {
            "parcel_id": pin.zfill(14) if pin.isdigit() else pin,
            "winning_bid": str(money[0]),
        })  # fmt: skip
    for count, amount in totals:
        if count not in (None, len(rows)):
            raise SiteChanged(f"{url}: read {len(rows)} sales of {count}")
        if amount is not None and amount != sum(Decimal(r["winning_bid"]) for r in rows):
            raise SiteChanged(f"{url}: the bids do not add up to {amount}")
    printed = [d for text in before for d in _DATE.findall(text)]
    # Lists from 2023 print the day they were updated, then the sale day.
    made_only = len(printed) == 1
    today = datetime.now(UTC).date()
    day = (us_short_date(printed[-1], today) or text_date(printed[-1])) if printed else None
    if not rows or day is None:
        raise SiteChanged(f"{url}: no sales or no date")
    label = f"Berks County {kind.lower()} tax sale, sold"
    for r in rows:
        r |= {"list_date": day, "sale_date": "" if made_only else day, "sale_label": label}
    return rows


CONFIG = LienConfig({
    "source_id": "pa.berks.tax_sale_sold",
    "state": "PA",
    "county_fips": "42011",
    "api": "csv",
    "url": PAGE,
    "date_field": "list_date",
    "single_partition": True,
    "uid": ["parcel_id", "list_date"],
    "doc_type": "TAX_LIEN_STATE",
    "doc_type_raw": {"field": "sale_label"},
    "consideration": "winning_bid",
    "parties": [
        {"role": "debtor", "name": "previous_owner"},
        {"role": "creditor", "const": "Berks County Tax Claim Bureau", "person_names": False},
        {"role": "other", "name": "buyer"},
    ],
    "parcel": {"kind": "pin", "field": "parcel_id", "county_fips": "42011"},
    "property_address": {"line1": "situs", "state_const": "PA", "address_row": False},
    "tax_sale_events": [{"stage": "deed_sale", "date": "sale_date", "amount": "winning_bid"}],
    "terms": {
        "url": PAGE,
        "summary": (
            "Berks County PA Tax Claim Bureau sold lists, one PDF per tax sale linked on a public "
            "page, no login, CAPTCHA or fee. The site links no terms of use, disclaimer or site "
            "privacy policy (home and Tax Claim pages read 2026-12-23). "
            "www.berkspa.gov/robots.txt holds only a sitemap line."
        ),
        "checked_on": "2026-12-23",
        "robots_checked_on": "2026-12-23",
        "cost_model": "free",
    },
})  # fmt: skip


class BerksTaxSaleSold(BerksFiles):
    source_id = str(CONFIG["source_id"])
    config = CONFIG
    pii_fields = CONFIG.pii_fields
    page = PAGE

    def _links(self, page: str) -> list[str]:
        found = dict.fromkeys(html.unescape(u) for u in _LIST.findall(page))
        return [urllib.parse.urljoin(HOST, u) for u in found if not _UNDATED.search(u)]

    def _rows(self, content: bytes, url: str) -> list[dict[str, str]]:
        return sold_rows(content, url)
