"""Minnesota certificates of real estate value (eCRV), statewide: every sale over $3,000.

Minnesota requires an electronic Certificate of Real Estate Value for each sale or transfer of
real property for more than $3,000 (Minn. Stat. 272.115). The Department of Revenue shows every
certificate a county has accepted on its public search (ecrvsearch.revenue.mn.gov), free, with
no login: one page per eCRV id, with the buyers and sellers and their addresses, the parcels,
the deed type and date, the price, the down payment, how the purchase was financed (new
mortgage, assumed mortgage, contract for deed, cash), and the county's own review.

The site's list search times out or refuses long lists, so pages are read by eCRV id, its other
search: ids run in filing order (600000 was filed in December 2016, 1800000 in September 2025),
and in 1880000-1880029 27 of 30 were public on 2026-12-23. An id whose certificate is not
accepted, or was withdrawn, answers an error page and gives no row. One partition is a block of
BLOCK ids {"block": first id}, newest block first, read one page at a time.

Each certificate is a DEED instrument (LAND_CONTRACT when the deed type is a contract for deed)
dated by its deed, sellers as grantors, buyers as grantees, price as consideration, linked to
every parcel in the county's final list, with instrument_fact rows for the financing type, the
down payment, a related-party sale and the county's state-study recommendation.

The down payment is stored as printed and only when above $0.00. It does not give the loan
amount: many new-mortgage sales print $0.00, and some cash sales print an earnest-money figure.
The certificate names no lender and no recorded mortgage, so it is never a MORTGAGE instrument.

Phone numbers, email addresses, free-text comments and the submitter are dropped at fetch.
Parcel ids are printed the county's way; mn.statewide.parcels (60 of 87 counties) prints them
either as digits only (DIGITS_ONLY) or with dashes, so ids in those counties are rewritten the
same way (24 of 24 parcels in a sample matched on 2026-12-23) and others are kept as printed.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any, ClassVar

from equity.adapters.base import Fetched, FetchRequest, HealthReport
from equity.adapters.http import PoliteClient
from equity.adapters.liens import LienAdapter, LienConfig
from equity.adapters.rows import canonical_json
from equity.geo import county_by_fips

BASE = "https://ecrvsearch.revenue.mn.gov"
SEARCH = f"{BASE}/openCustomSearch"
BLOCK = 500
FIRST_ID = 600_000  # filed December 2016: ten years of sales
KNOWN_ID = 1_880_000  # public on 2026-12-23; the newest id is looked for above it
MAX_PARTIES = 6  # buyers and sellers kept per certificate (each)
MAX_PARCELS = 20
MAX_UNREADABLE = 25  # server errors allowed in one block before the block fails
COUNTIES = 87

# County numbers (alphabetical, as printed) whose parcels mn.statewide.parcels keys as digits
# only, and those it keys with dashes; the other 27 counties are not in that layer.
DIGITS_ONLY = frozenset({2, 3, 5, 10, 13, 18, 19, 20, 23, 27, 32, 39, 43, 49, 55, 56, 57, 62,
                         70, 74, 75, 81, 82, 85, 86})  # fmt: skip
DASHED = frozenset({1, 6, 9, 11, 12, 14, 15, 16, 21, 26, 28, 30, 31, 36, 37, 38, 42, 45, 48,
                    50, 51, 54, 59, 60, 61, 63, 65, 66, 69, 71, 73, 78, 79, 84, 87})  # fmt: skip

CONFIG = LienConfig({
    "source_id": "mn.revenue.ecrv",
    "state": "MN",
    "county_fips": "27",
    "api": "html",
    "url": SEARCH,
    "date_field": "deed_date",
    "uid": "ecrv_id",
    "doc_type": {"field": "kind", "map": {"CONTRACT": "LAND_CONTRACT"}, "default": "DEED"},
    "doc_type_raw": {"field": "deed_type"},
    "consideration": "price",
    "county_name_field": "county_name",
    "facts": {
        "financing_type": "financing",
        "down_payment": {"field": "down_payment", "omit": [0]},
        "related_party_sale": {"field": "related", "omit": ["No"]},
        "sale_qualified": "state_study",
    },
    "parcel": {"kind": "pin", "field": [f"pin{i}" for i in range(1, MAX_PARCELS + 1)],
               "county_fips": None},
    "parties": [
        {"role": role, "name": f"{who}{i}",
         "address": {"line1": f"{who}{i}_street", "city": f"{who}{i}_city",
                     "state": f"{who}{i}_state", "zip": f"{who}{i}_zip"}}
        for role, who in (("grantor", "seller"), ("grantee", "buyer"))
        for i in range(1, MAX_PARTIES + 1)
    ],
    "extra_pii": ["prop_location"],
    "terms": {
        "url": "https://www.revenue.state.mn.us/electronic-certificate-real-estate-value-ecrv",
        "summary": (
            "Minnesota Department of Revenue public eCRV search: free, no login, form or fee; no "
            "license text or use restriction found. The department's Use of Information page "
            "lists data on property tax and deed tax as public. Its list search says a weekly "
            "extract is available on request for larger needs (ecrv.support@state.mn.us); the "
            "web service needs an assigned username and is not used. "
            "ecrvsearch.revenue.mn.gov/robots.txt answers 404 (no rules)."
        ),
        "checked_on": "2026-12-23",
        "robots_checked_on": "2026-12-23",
        "cost_model": "free",
    },
})  # fmt: skip

# One printed field: a label cell, then its value cell.
PAIR = re.compile(
    r'class="(?:summaryLabelColumn1|summaryTextAreaLabel)[^"]*"[^>]*>([^<]*)</(?:div|span)>'
    r'\s*(?:<!--.*?-->\s*)*<(?:div|span) class="(?:summaryValue|textAreaValue)[^"]*"[^>]*>'
    r"(.*?)</(?:div|span)>",
    re.S,
)
SECTION = re.compile(r'<p class="section-heading">\s*([^<]+?)\s*</p>')
NO_CERTIFICATE = "openPublicEcrvView"  # the error page names the controller


class UnreadablePage(RuntimeError):
    """A page that is neither a certificate nor the site's own 'no such certificate' page."""


def page_url(ecrv_id: int) -> str:
    return f"{BASE}/openPublicEcrvView?ecrvId={ecrv_id}&countyFinal=true"


def _clean(value: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", value)).split())


def county_name(number: str) -> str | None:
    """Minnesota county number (alphabetical, 1-87) -> the census county name: Minnesota's
    FIPS codes are 2 x number - 1. None outside 1-87."""
    n = int(number) if number.isdigit() else 0
    return county_by_fips("MN", f"{2 * n - 1:03d}").name if 1 <= n <= COUNTIES else None


def parcel_id(printed: str, county: int) -> str | None:
    """A parcel id as mn.statewide.parcels prints it in that county."""
    pin = " ".join(printed.split())
    if county in DIGITS_ONLY:
        pin = re.sub(r"[-. ]", "", pin)
    elif county in DASHED:
        pin = re.sub(r"[. ]", "-", pin)
    return pin or None


def _iso(value: str) -> str | None:
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})", value)
    return f"{m[3]}-{m[1]}-{m[2]}" if m else None


def _money(value: str) -> str | None:
    m = re.fullmatch(r"\$?([\d,]+(?:\.\d+)?)", value)
    return m[1].replace(",", "") if m else None


def _address(raw: str) -> dict[str, str | None]:
    """'1 MAIN ST,\\n ADA,\\n MN\\n 56510\\n United States' (one part per line) -> its parts."""
    parts = [_clean(p).rstrip(",").strip() for p in raw.split("\n")]
    parts = [p for p in parts if p]
    if len(parts) >= 5 and re.fullmatch(r"\d{5}(-\d{4})?", parts[-2]):
        return {"street": " ".join(parts[:-4]), "city": parts[-4], "state": parts[-3],
                "zip": parts[-2]}  # fmt: skip
    return {"street": " ".join(parts) or None}  # abroad, or a part left out: kept as one line


def parse_page(ecrv_id: int, text: str) -> dict[str, Any] | None:
    """One certificate page -> a compact row, or None for the site's 'no certificate' page."""
    split = SECTION.split(text)
    sections = {
        name: PAIR.findall(body) for name, body in zip(split[1::2], split[2::2], strict=True)
    }
    if "Sales Agreement Information" not in sections:
        if NO_CERTIFICATE in text:
            return None
        raise UnreadablePage(f"eCRV {ecrv_id}: {len(text)} bytes, not a certificate")

    def first(section: str, label: str) -> str:
        for lab, value in sections.get(section, []):
            if _clean(lab).rstrip(":").strip() == label:
                return _clean(value)
        return ""

    agreement, county = "Sales Agreement Information", "County Data Information"
    number = first(county, "County ID")
    deed_type = first(agreement, "Deed Type")
    study = [_clean(v) for lab, v in sections.get(county, [])
             if _clean(lab).rstrip(":") == "Good for study"]  # fmt: skip
    row: dict[str, Any] = {
        "ecrv_id": str(ecrv_id), "county": number, "county_name": county_name(number),
        "deed_type": deed_type or None,
        "kind": "CONTRACT" if re.search(r"contract\s+for\s+deed", deed_type, re.I) else "DEED",
        "deed_date": _iso(first(agreement, "Date of Deed or Contract")),
        "price": _money(first(agreement, "Purchase amount")),
        "down_payment": _money(first(agreement, "Downpayment amount")),
        "financing": first(agreement, "Financing type") or None,
        "contract_payoff": first(agreement, "Contract payoff or deed resale") or None,
        "related": first("Supplementary Information", "Buyer and seller related") or None,
        "buyer_primary_residence":
            first("Property Information", "Will use as primary residence") or None,
        "prop_location": first("Property Information", "Property location") or None,
        "deed_document": first(county, "Deed document ID") or None,
        # the county's recommendation is printed twice: for its own study, then the state's
        "state_study": study[1] or None if len(study) == 2 else None,
    }  # fmt: skip
    for who, section in (("buyer", "Buyers Information"), ("seller", "Sellers Information")):
        n = 0
        for lab, value in sections.get(section, []):
            label = _clean(lab).rstrip(":").strip()
            if label in ("Person name", "Organization name"):
                n += 1
                if n <= MAX_PARTIES:
                    row[f"{who}{n}"] = _clean(value) or None
            elif label == "Address" and 1 <= n <= MAX_PARTIES:
                row.update({f"{who}{n}_{k}": v for k, v in _address(value).items()})
        row[f"{who}s"] = n
    pins = [p for lab, v in sections.get(county, []) if _clean(lab).rstrip(":") == "Parcel ID"
            and (p := parcel_id(_clean(v), int(number) if number.isdigit() else 0))]  # fmt: skip
    pins = list(dict.fromkeys(pins))
    row["parcels"] = len(pins)
    row.update({f"pin{i}": p for i, p in enumerate(pins[:MAX_PARCELS], start=1)})
    return row


class MinnesotaEcrv(LienAdapter):
    config: ClassVar[LienConfig] = CONFIG
    source_id = "mn.revenue.ecrv"
    pii_fields: ClassVar[tuple[str, ...]] = CONFIG.pii_fields

    def __init__(self, client: PoliteClient | None = None) -> None:
        super().__init__(client or PoliteClient(min_interval_s=1.0))

    def exists(self, ecrv_id: int) -> bool:
        """Whether the id has been given out: past the last one the site answers HTTP 500."""
        return self.client.get(page_url(ecrv_id)).status == 200

    def newest(self) -> int:
        """The first id of the newest full block: doubling steps up from KNOWN_ID, then halves."""
        if not self.exists(KNOWN_ID):
            raise RuntimeError(f"{self.source_id}: eCRV {KNOWN_ID} does not answer")
        low, step = KNOWN_ID, 64 * BLOCK
        while self.exists(low + step):
            low, step = low + step, step * 2
        while step > BLOCK:
            step //= 2
            if self.exists(low + step):
                low += step
        return low - BLOCK

    def partitions(self) -> Iterator[dict[str, str]]:
        for block in range(self.newest(), FIRST_ID - 1, -BLOCK):
            yield {"block": str(block)}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: block (first id); limit (fixtures: first ids only)."""
        first = int(request.params["block"])
        count = int(request.params.get("limit") or BLOCK)
        rows, unreadable = [], []
        for ecrv_id in range(first, first + count):
            resp = self.client.get(page_url(ecrv_id))
            try:
                if resp.status != 200:
                    raise UnreadablePage(f"eCRV {ecrv_id}: HTTP {resp.status}")
                row = parse_page(ecrv_id, resp.content.decode("utf-8", "replace"))
            except UnreadablePage as exc:
                unreadable.append(ecrv_id)
                if len(unreadable) > MAX_UNREADABLE:
                    raise RuntimeError(f"{self.source_id}: too many bad pages, last {exc}") from exc
                continue
            if row is not None:
                rows.append(row)
        body = canonical_json({"first": first, "ids": count, "unreadable": unreadable,
                               "rows": rows})  # fmt: skip
        return Fetched(self.source_id, page_url(first), datetime.now(UTC), 200, body,
                       "application/json")  # fmt: skip

    def health(self) -> HealthReport:
        """Up when a known certificate still parses."""
        now = datetime.now(UTC)
        resp = self.client.get(page_url(KNOWN_ID))
        try:
            ok = resp.status == 200 and parse_page(KNOWN_ID, resp.content.decode()) is not None
        except (UnreadablePage, UnicodeDecodeError):
            ok = False
        return HealthReport(self.source_id, ok, now,
                            "ok" if ok else f"HTTP {resp.status} for eCRV {KNOWN_ID}")  # fmt: skip
