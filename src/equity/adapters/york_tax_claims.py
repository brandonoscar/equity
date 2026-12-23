"""York County PA "Tax Claim Listing": every property tax claim in the Tax Claim Bureau's books.

One PDF of about 1,250 pages, linked on the county's Tax Sale Information page and printed again
each morning (72 P.S. 5860.307 claims for county, school and municipal real estate taxes). Under
each parcel it prints one block per tax year, a line per taxing body, with the claim (tax,
penalty, interest, fees), what was paid against it and the balance:

    01-001-01-0002.00-00000  2025  County      0.00 ...      0.00
    OWNER NAME                     School  5,954.57 ...  2,522.36
    7 -9 S GEORGE ST               Municipal 1,818.18 ... 1,900.02
                                   *Tot:   7,772.75 ...  4,422.38
                                   **Tot:  ... (a parcel with several years)

One TAX_LIEN_STATE per parcel and tax year with money still owed: amount = the year's balance,
dated by the day the listing was printed as of (no claim date is printed). A claim paid in full
stays on the listing at 0.00 and is not loaded. The listing ends with the balance of all parcels:
a sum of the rows that differs from it fails.
"""

from __future__ import annotations

import html
import re
import urllib.parse
from decimal import Decimal

from equity.adapters.berks_deeds import BerksFiles, SiteChanged
from equity.adapters.http import PoliteClient
from equity.adapters.liens import LienConfig, text_date
from equity.adapters.pdf_lists import pdf_lines

HOST = "https://www.yorkcountypa.gov"
PAGE = f"{HOST}/528/Tax-Sale-Information"

_LINK = re.compile(r'href="(/DocumentCenter/View/\d+/Delinquent-Tax-Claim-Listing[^"]*)"', re.I)
_PIN = re.compile(r"\d{2}-[0-9A-Z]{3}-[0-9A-Z]{2}-[0-9A-Z]{4}\.[0-9A-Z]{2}-[0-9A-Z]{5}")
_MONEY = re.compile(r"-?[\d,]+\.\d{2}")
LEFT, YEAR = 150.0, 195.0  # x: parcel, owner and location are left of LEFT; the year of YEAR


def _money(text: str) -> Decimal:
    if not _MONEY.fullmatch(text):
        raise SiteChanged(f"not an amount: {text!r}")
    return Decimal(text.replace(",", ""))


def claim_rows(pdf: bytes, url: str) -> list[dict[str, str]]:
    """One row per parcel and tax year with a balance, the whole checked against the total."""
    rows: list[dict[str, str]] = []
    block: dict[str, dict[str, str]] = {}  # the parcel being read: its rows by tax year
    names: list[str] = []
    pin, year, as_of = "", "", ""
    grand: Decimal | None = None
    totals = False  # past the last parcel: the totals by year, then of the whole listing
    for _, runs in pdf_lines(pdf):
        cells = [(t.x, " ".join(t.text.split())) for t in runs if t.text.strip()]
        if not cells:
            continue
        (x0, head), last = cells[0], cells[-1][1]
        label = next((c for x, c in cells if x >= YEAR), "").upper()
        if (m := re.match(r"AS OF BUSINESS DATE (\d+/\d+/\d+)", head)) is not None:
            as_of = str(text_date(m[1]) or "")
        elif head.startswith("GRAND TOTAL FOR YEAR"):
            totals = True
        elif totals:
            if label.startswith("**TOTAL"):
                grand = _money(last)
            continue
        elif x0 < LEFT and _PIN.fullmatch(head):
            if head != pin:  # else the parcel goes on after a page break
                pin, block = head, {}
            names = []
        elif head.startswith("TOTAL FOR DISTRICT"):
            pin, block = "", {}
        elif pin and block and x0 < LEFT and label:
            names.append(head)
            if len(names) <= 2:
                for row in block.values():
                    row["owner" if len(names) == 1 else "situs"] = head
        if not pin or totals:
            continue
        for x, c in cells:
            if LEFT <= x < YEAR and re.fullmatch(r"(?:19|20)\d\d", c):
                year = c
                if year not in block:
                    known = next(iter(block.values()), {})
                    block[year] = {
                        "parcel_id": pin,
                        "tax_year": year,
                        "owner": known.get("owner", ""),
                        "situs": known.get("situs", ""),
                        "balance": "",
                        "as_of": as_of,
                    }
                    rows.append(block[year])
        if label.startswith("*TOTAL") and year in block:
            block[year]["balance"] = str(_money(last))
    if not as_of or grand is None or any(not r["balance"] for r in rows):
        raise SiteChanged(f"{url}: no date, grand total or a year without one")
    total = sum((Decimal(r["balance"]) for r in rows), Decimal())
    if total != grand:
        raise SiteChanged(f"{url}: balances add up to {total}, the listing prints {grand}")
    return [r for r in rows if Decimal(r["balance"]) > 0]


CONFIG = LienConfig({
    "source_id": "pa.york.delinquent_taxes",
    "state": "PA",
    "county_fips": "42133",
    "api": "csv",
    "url": PAGE,
    "date_field": "as_of",
    "single_partition": True,
    "uid": ["parcel_id", "tax_year"],
    "doc_type": "TAX_LIEN_STATE",
    "doc_type_raw": "York County PA delinquent property tax claim",
    "amount": "balance",
    "parties": [
        {"role": "debtor", "name": "owner"},
        {"role": "creditor", "const": "York County Tax Claim Bureau", "person_names": False},
    ],
    # pa.york.parcels packs district, block, map, parcel and leasehold: '0100101000200'.
    "parcel": {
        "kind": "pin", "field": "parcel_id", "county_fips": "42133", "strip": "-.",
        "rewrite": {"pattern": "00000$", "replace": ""},
    },
    "property_address": {"line1": "situs", "state_const": "PA", "address_row": False},
    "terms": {
        "url": f"{HOST}/copyright",
        "summary": (
            "York County PA Tax Claim Bureau delinquent tax claim listing on the county website, "
            "public, no login, CAPTCHA or fee. The site's Copyright Notices page holds only 'All "
            "rights reserved' notices for the county and CivicPlus, and its privacy page has no "
            "automated-access, copying or reuse clause (read 2026-12-23). robots.txt allows "
            "/DocumentCenter and asks for a 10 second delay; its Claude groups bar only search, "
            "calendar, news and similar pages."
        ),
        "checked_on": "2026-12-23",
        "robots_checked_on": "2026-12-23",
        "cost_model": "free",
    },
})  # fmt: skip


class YorkDelinquentTaxes(BerksFiles):
    source_id = str(CONFIG["source_id"])
    config = CONFIG
    pii_fields = CONFIG.pii_fields
    page = PAGE
    append_polls = False

    def __init__(self, client: PoliteClient | None = None) -> None:
        # robots.txt asks for 10 seconds between requests.
        super().__init__(client or PoliteClient(min_interval_s=10.0, timeout_s=300.0))

    def _links(self, page: str) -> list[str]:
        found = dict.fromkeys(html.unescape(u) for u in _LINK.findall(page))
        return [urllib.parse.urljoin(HOST, u) for u in found]

    def _rows(self, content: bytes, url: str) -> list[dict[str, str]]:
        return claim_rows(content, url)
