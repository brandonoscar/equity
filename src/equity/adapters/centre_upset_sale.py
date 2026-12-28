"""Centre County PA Tax Claim Bureau: the year's upset tax sale results.

A PDF linked on the county's Tax Sale Information page: sale number, parcel, owner, location,
municipality, upset price, winning bid ("NO BID" where nobody bid) and winning bidder. The PDF
prints no date; the page names the day of the sale. A property nobody bid on is a tax debt
still open; a sold one carries the bid and the buyer. The 2025 results are a web page with no
sale date and are not read.
"""

from __future__ import annotations

import html
import re
import urllib.parse

from equity.adapters.berks_deeds import BerksFiles, SiteChanged
from equity.adapters.http import PoliteClient
from equity.adapters.liens import LienConfig, text_date
from equity.adapters.pdf_lists import pdf_lines

HOST = "https://www.centrecountypa.gov"
PAGE = f"{HOST}/3708/Tax-Sale-Information"

_LINK = re.compile(r'href="(/DocumentCenter/View/\d+/(20\d\d)-Upset-Sale-Results[^"]*)"', re.I)
_DAY = re.compile(r"(20\d\d) Tax Upset Sale will be held on \w+, (\w+ \d{1,2}, 20\d\d)")
# x where each column starts: parcel, owner, location, municipality, prices, buyer
_CUTS = (60.0, 150.0, 290.0, 420.0, 500.0, 565.0, 640.0)
_NAMES = ("sale_no", "parcel_id", "owner", "situs", "municipality", "upset_price", "bid", "buyer")


def sale_day(page: str, year: str) -> str:
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", page)).split())
    days = {str(text_date(d) or "") for y, d in _DAY.findall(text) if y == year}
    if len(days) != 1 or not (day := days.pop()).startswith(year):
        raise SiteChanged(f"{PAGE}: no single {year} upset sale day")
    return day


def result_rows(pdf: bytes, url: str, sale_date: str) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for _, runs in pdf_lines(pdf):
        if not re.match(rf"U{sale_date[2:4]}-\d+", runs[0].text):
            continue  # a heading, or the first line of a municipality's name
        cells: dict[str, str] = dict.fromkeys(_NAMES, "")
        for t in runs:
            name = _NAMES[sum(t.x >= cut for cut in _CUTS)]
            cells[name] = " ".join(f"{cells[name]} {t.text}".split())
        sold = cells["bid"].startswith("$")
        if not cells["upset_price"].startswith("$") or not (sold or cells["bid"] == "NO BID"):
            raise SiteChanged(f"{url}: sale {cells['sale_no']} not read")
        del cells["municipality"]  # its first line is printed above the row
        cells["bid"] = cells["bid"] if sold else ""
        cells["result"] = "Centre County PA upset tax sale, " + ("sold" if sold else "no bid")
        rows.append({**cells, "sale_date": sale_date})
    if not rows:
        raise SiteChanged(f"{url}: no results")
    return rows


CONFIG = LienConfig({
    "source_id": "pa.centre.upset_sale_results",
    "state": "PA",
    "county_fips": "42027",
    "api": "csv",
    "url": PAGE,
    "date_field": "sale_date",
    "single_partition": True,
    "uid": ["sale_no"],
    "doc_type": "TAX_LIEN_STATE",
    "doc_type_raw": {"field": "result"},
    "amount": "upset_price",
    "consideration": "bid",
    "parties": [
        {"role": "debtor", "name": "owner"},
        {"role": "creditor", "const": "Centre County Tax Claim Bureau", "person_names": False},
        {"role": "other", "name": "buyer"},
    ],
    "parcel": {"kind": "pin", "field": "parcel_id", "county_fips": "42027"},
    "property_address": {"line1": "situs", "state_const": "PA", "address_row": False},
    "tax_sale_events": [
        {"stage": "deed_sale", "date": "sale_date", "amount": "bid",
         "when": {"result": ".*, sold$"}},
        {"stage": "offered", "date": "sale_date", "amount": "upset_price",
         "when": {"result": ".*no bid$"}},
    ],
    "terms": {
        "url": f"{HOST}/copyright",
        "summary": (
            "Centre County PA Tax Claim Bureau upset tax sale results on the county website, "
            "public, no login, CAPTCHA or fee. The site's Copyright Notices page holds only 'All "
            "rights reserved' notices, with no automated-access, copying or reuse clause (read "
            "2026-12-23). robots.txt allows /DocumentCenter; its Claude groups bar only search, "
            "calendar, news and similar pages."
        ),
        "checked_on": "2026-12-23",
        "robots_checked_on": "2026-12-23",
        "cost_model": "free",
    },
})  # fmt: skip


class CentreUpsetSaleResults(BerksFiles):
    source_id = str(CONFIG["source_id"])
    config = CONFIG
    pii_fields = CONFIG.pii_fields
    page = PAGE

    def __init__(self, client: PoliteClient | None = None) -> None:
        # robots.txt asks for 10 seconds between requests.
        super().__init__(client or PoliteClient(min_interval_s=10.0, timeout_s=120.0))

    def _links(self, page: str) -> list[str]:
        self._days = {
            urllib.parse.urljoin(HOST, html.unescape(link)): sale_day(page, year)
            for link, year in _LINK.findall(page)
        }
        return list(self._days)

    def _rows(self, content: bytes, url: str) -> list[dict[str, str]]:
        return result_rows(content, url, self._days[url])
