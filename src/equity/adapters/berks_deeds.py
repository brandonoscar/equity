"""Berks County (Reading) PA deeds and sheriff's sales: the Assessment Office's monthly sales
workbooks, the Recorder of Deeds' weekly Real Estate Transactions reports and the Sheriff's sale
results. No login and no CAPTCHA on any; the Recorder's full index needs an account and is not
read.

pa.berks.property_sales: the STEB Reports page links one workbook a month from January 2024 (the
State Tax Equalization Board's sales file). Each row is one parcel of one transfer: recorded
date (headed DEED DATE; it equals the Recorder's recorded date), parcel id, situs, instrument
number, sellers, buyers, buyer's mailing address, price, STEB code, land use and assessed value
(VAL14). Rows of one instrument number and price are one DEED linked to each parcel. A number
printed with two prices is two sales, one mistyped, so each parcel is its own deed. Rows with no
instrument number (mobile homes, which pass by title, not deed) are left out.

pa.berks.deed_transactions: the Recorder's page links a PDF for each of the last four weeks and
deletes older ones, so the page is polled weekly in append mode (config/refresh.yaml) and every
deed stays in the lake. The newest weeks are not in the monthly workbooks yet.

pa.berks.sheriff_sale_results: the Sheriff's Real Estate Executions page links a one-page PDF of
the properties sold on each sale day from January 2021: case number, property, parcel id, price
and buyer. One EXECUTION per case and sale day, dated by the sale, with each parcel listed under
it; the debtor is not printed. 'Plaintiff' as buyer is the lender or other creditor itself and
names no one; unsold properties are not listed.

A report lists every deed recorded in the week, those for no price included: instrument number,
type, recorded date, grantors and grantees one to a line, 14-digit parcel ids, property address,
consideration over taxable amount, municipality and the transfer-tax exemption claimed. It ends
with 'TOTAL NUMBER OF DEEDS = n': reading any other number of deeds fails.

One DEED per instrument number, linked to each parcel id printed whole (the pa.berks.parcels
PROPID). A deed of a new street or a split prints only the 2-digit district, which names no lot.
The report repeats the whole price beside each parcel; the first is the deed's. The grantee
address the header names is not printed. The exemption is kept in the raw row only.
"""

from __future__ import annotations

import html
import re
import urllib.parse
from collections import defaultdict
from collections.abc import Iterator
from datetime import UTC, datetime

from equity.adapters.base import Fetched, FetchRequest, HealthReport
from equity.adapters.http import PoliteClient
from equity.adapters.liens import LienAdapter, LienConfig, us_date, xlsx_table
from equity.adapters.pdf_lists import pdf_lines
from equity.adapters.rows import canonical_json

HOST = "https://www.berkspa.gov"
PAGE = f"{HOST}/departments/recorder-of-deeds"
SHERIFF_PAGE = f"{HOST}/departments/sheriff/real-estate-executions"
SALES_PAGE = f"{HOST}/departments/assessment/steb-reports"
MIN_INTERVAL_S = 2.0

_REPORT = re.compile(
    r'href="(/getmedia/[^"]+/\d\d-\d\d-20\d\d-(?:to-)?\d[\d-]*20\d\d[^"/]*\.pdf)"', re.I
)
_TOTAL = re.compile(r"TOTAL NUMBER OF DEEDS = (\d+)")
_NUMBER = re.compile(r"\d{10}")
_PARCEL = re.compile(r"(\d{14}[A-Z0-9]{0,3})(?: PART)?")
_NOT_ADDRESS = re.compile(r"\d+(?:[A-Z]\w{0,2})?(?: PART)?")
_WORKBOOK = re.compile(r'href="(/getmedia/[^"]+/[A-Za-z]+-20\d\d-STEB[^"/]*\.xlsx)"', re.I)
_SALES_COLUMNS = {
    "recorded_date": "DEED DATE",
    "parcel_id": "PARCEL ID",
    "location": "LOCATION",
    "instrument_number": "INST #",
    "seller": "PREV OWN 1",
    "seller2": "PREV OWN 2",
    "buyer": "NEW OWN 1",
    "buyer2": "NEW OWN 2",
    "mail_line1": "MAIL ADDR1",
    "mail_line2": "MAIL ADDR2",
    "mail_city": "CITYNAME",
    "mail_state": "STATECODE",
    "mail_zip": "Zip Code",
    "sale_price": "SALE PRICE",
    "steb_code": "STEB CODE",
    "land_use": "LAND USE",
    "acres": "ACRES",
    "assessed_value": "VAL14",
}
_RESULTS = re.compile(r'href="(/getmedia/[^"]+/([A-Z][a-z]+-\d+,-20\d\d)[^"/]*\.pdf)"')
_CASE = re.compile(r"\*?\s*(\d\d-\d{3,6})")
_PIN = re.compile(r"(\d{13,14}[A-Z0-9]{0,3})")
_PRICE = re.compile(r"\$?\s*([\d,]+\.\d\d|[\d,]+(?= \(Min Bid\)))(?: \(Min Bid\))?")
_PLAINTIFF = re.compile(r"pla\w*ff\b", re.I)  # 'Plaintiff', once 'Plainitff'
_BLANK = re.compile(r"[-\s]*|\(SAA\)")  # a cell that repeats the line above ('same as above')
# The end of a name that ran over onto its own line.
_TAIL = re.compile(
    r"(?:ESTATE|LLC|INC|LP|LLP|CORP|CORPORATION|COMPANY|TRUST|TRUSTEES?|JR|SR|III?)\.?"
)
# The left edge of each column after the first.
_EDGES = {"date": 110, "grantor": 190, "grantee": 370, "property": 555, "price": 735, "place": 840}


class SiteChanged(RuntimeError):
    """The site answered something other than the reports the adapter knows."""


def report_links(page: str) -> list[str]:
    """The weekly reports the page links, as absolute addresses."""
    found = dict.fromkeys(html.unescape(m) for m in _REPORT.findall(page))
    return [urllib.parse.urljoin(HOST, u) for u in found]


def sales_links(page: str) -> list[str]:
    """The monthly sales workbooks the STEB Reports page links, as absolute addresses."""
    found = dict.fromkeys(html.unescape(m) for m in _WORKBOOK.findall(page))
    return [urllib.parse.urljoin(HOST, u) for u in found]


def sales_rows(workbook: bytes) -> list[dict[str, str]]:
    """One row per parcel sold. Some workbooks carry a title row above the column names, and some
    a leading row number, so columns are found by name."""
    table = [["VAL14" if c == "Total ASMT" else c for c in r] for r in xlsx_table(workbook)]
    head = next((i for i, r in enumerate(table) if "PARCEL ID" in r and "INST #" in r), None)
    if head is None or (missing := set(_SALES_COLUMNS.values()) - set(table[head])):
        raise SiteChanged("no column names" if head is None else f"no column {sorted(missing)}")
    at = {name: table[head].index(col) for name, col in _SALES_COLUMNS.items()}
    rows = [
        {name: " ".join(r[i].split()) if i < len(r) else "" for name, i in at.items()}
        for r in table[head + 1 :]
        if any(r)
    ]
    prices: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        prices[r["instrument_number"]].add(r["sale_price"])
    for r in rows:
        number = r["instrument_number"]
        one = len(prices[number]) == 1
        r["sale_key"] = number if one or not number else f"{number}-{r['parcel_id']}"
        r["sale_label"] = f"Property sale (STEB code {r['steb_code'] or 'none'})"
    return rows


def result_links(page: str) -> list[tuple[str, str]]:
    """(sale day, address) of each sheriff's sale result the page links; an amended result
    replaces the first one."""
    found: dict[str, str] = {}
    for href, day in _RESULTS.findall(page):
        sold = us_date(datetime.strptime(day, "%B-%d,-%Y").strftime("%m/%d/%Y"))  # noqa: DTZ007
        if sold and (sold not in found or "Amended" in href):
            found[sold] = urllib.parse.urljoin(HOST, html.unescape(href))
    return list(found.items())


def result_rows(pdf: bytes, day: str) -> list[dict[str, str]]:
    """One row per case sold. A line without its own price carries on the case above it: more
    parcels, or the rest of an address."""
    rows: list[dict[str, str]] = []
    for _, runs in pdf_lines(pdf):
        case = _CASE.match(runs[0].text)
        cells = [" ".join(t.text.split()) for t in runs]
        cells = [c for c in cells if not _BLANK.fullmatch(c)]
        prices = [(i, m[1]) for i, c in enumerate(cells) if (m := _PRICE.fullmatch(c))]
        priced, price = prices[0] if prices else (None, "")
        body = cells[:priced]
        at = next((i for i, c in enumerate(body) if _PIN.fullmatch(c)), None)
        if case and priced is not None:
            buyer = " ".join(cells[priced + 1 :])
            plaintiff = bool(_PLAINTIFF.match(buyer))
            rows.append({
                "case_number": case[1],
                "sale_date": day,
                "property_address": " ".join(body[2:at]).removesuffix("$").strip(),
                "parcel_ids": body[at] if at is not None else "",
                "sold_for": price,
                "sold_to": buyer,
                "buyer": "" if plaintiff else buyer,
                "result": f"Sheriff's sale, sold to {'the plaintiff' if plaintiff else 'a buyer'}",
            })  # fmt: skip
        elif case and not any("(SAA)" in t.text for t in runs):
            raise SiteChanged(f"{day}: a case with no price")
        elif rows and at is not None and body[at] not in rows[-1]["parcel_ids"]:
            rows[-1]["parcel_ids"] += f", {body[at]}" if rows[-1]["parcel_ids"] else body[at]
    if not rows:
        raise SiteChanged(f"{day}: no sales read")
    return rows


def _names(lines: list[str]) -> str:
    """The names in a column, ' | ' between them; a name's last word on its own line rejoins it."""
    out: list[str] = []
    for line in lines:
        if out and _TAIL.fullmatch(line):
            out[-1] = f"{out[-1]} {line}"
        elif line not in out:
            out.append(line)
    return " | ".join(out)


def _row(cells: dict[str, list[str]], exempt: str) -> dict[str, str]:
    prop = cells["property"]
    parcels = [m[1] for p in prop if (m := _PARCEL.fullmatch(p))]
    return {
        "instrument_number": cells["first"][0],
        "instrument_type": " ".join(cells["first"][1:]),
        "recorded_date": us_date(cells["date"][0]) or "" if cells["date"] else "",
        "grantors": _names(cells["grantor"]),
        "grantees": _names(cells["grantee"]),
        "parcel_ids": ", ".join(dict.fromkeys(parcels)),
        "property_printed": " | ".join(prop),
        "property_address": next((p for p in prop if not _NOT_ADDRESS.fullmatch(p)), ""),
        "consideration": cells["price"][0] if cells["price"] else "",
        "taxable_amount": cells["price"][-1] if cells["price"] else "",
        "municipality": " ".join(cells["place"]),
        "exempt_reason": exempt,
    }


def report_rows(pdf: bytes) -> list[dict[str, str]]:
    """One row per deed; a report whose own total differs from the rows read fails."""
    rows: list[dict[str, str]] = []
    cells: dict[str, list[str]] | None = None
    page, in_table, total = -1, False, None
    for number, runs in pdf_lines(pdf):
        if number != page:  # each page repeats the title and the two-line header
            page, in_table = number, False
        text = " ".join("".join(t.text for t in runs).split())
        if m := _TOTAL.search(text):
            total = int(m[1])
            continue
        if not in_table:
            in_table = runs[0].text.strip() == "Instrument Type"
            continue
        line = dict.fromkeys(("first", *_EDGES), "")
        for t in runs:
            line[max(("first", *(k for k, x in _EDGES.items() if t.x >= x)), key=_order)] += t.text
        line = {k: " ".join(v.split()) for k, v in line.items()}
        if _NUMBER.fullmatch(line["first"]):
            if cells:
                rows.append(_row(cells, ""))
            cells = {k: [] for k in line}
        if cells is None:
            raise SiteChanged("a line before the first deed")
        if line["first"].startswith("Exempt Reason:"):
            rows.append(_row(cells, line["first"].removeprefix("Exempt Reason:").strip()))
            cells = None
            continue
        for k, v in line.items():
            if v:
                cells[k].append(v)
    if cells:
        rows.append(_row(cells, ""))
    if total != len(rows):
        raise SiteChanged(f"read {len(rows)} deeds of {total}")
    return rows


def _order(column: str) -> float:
    return _EDGES.get(column, 0)


CONFIG = LienConfig({
    "source_id": "pa.berks.deed_transactions",
    "state": "PA",
    "county_fips": "42011",
    "api": "csv",
    "url": PAGE,
    "date_field": "recorded_date",
    "single_partition": True,
    "uid": "instrument_number",
    "doc_type": "DEED",
    "doc_type_raw": {"field": "instrument_type"},
    "consideration": "consideration",
    "parties": [
        {"role": "grantor", "name": "grantors", "split": " | "},
        {"role": "grantee", "name": "grantees", "split": " | "},
    ],
    "parcel": {"kind": "pin", "field": "parcel_ids", "split": ", ", "county_fips": "42011"},
    "property_address": {"line1": "property_address", "state_const": "PA", "address_row": False},
    "extra_pii": ["property_printed"],
    "terms": {
        "url": PAGE,
        "summary": (
            "Berks County PA Recorder of Deeds weekly Real Estate Transactions reports, PDFs "
            "linked on the Recorder's public page, no login, CAPTCHA or fee. The site links no "
            "terms of use, disclaimer or site privacy policy (home and Recorder pages read "
            "2026-12-23). www.berkspa.gov/robots.txt holds only a sitemap line."
        ),
        "checked_on": "2026-12-23",
        "robots_checked_on": "2026-12-23",
        "cost_model": "free",
    },
})  # fmt: skip


SALES_CONFIG = LienConfig({
    "source_id": "pa.berks.property_sales",
    "state": "PA",
    "county_fips": "42011",
    "api": "csv",
    "url": SALES_PAGE,
    "date_field": "recorded_date",
    "single_partition": True,
    "uid": "sale_key",
    "doc_type": "DEED",
    "doc_type_raw": {"field": "sale_label"},
    "consideration": "sale_price",
    "parties": [
        {"role": "grantor", "name": ["seller", "seller2"]},
        {"role": "grantee", "name": ["buyer", "buyer2"], "address": {
            "line1": ["mail_line1", "mail_line2"], "city": "mail_city",
            "state": "mail_state", "zip": "mail_zip"}},
    ],
    "parcel": {"kind": "pin", "field": "parcel_id", "county_fips": "42011"},
    "property_address": {"line1": "location", "state_const": "PA", "address_row": False},
    "terms": {
        "url": SALES_PAGE,
        "summary": (
            "Berks County PA Assessment Office STEB Reports, monthly sales workbooks linked on "
            "a public page, no login, CAPTCHA or fee. The site links no terms of use, disclaimer "
            "or site privacy policy (home and Assessment pages read 2026-12-23). "
            "www.berkspa.gov/robots.txt holds only a sitemap line."
        ),
        "checked_on": "2026-12-23",
        "robots_checked_on": "2026-12-23",
        "cost_model": "free",
    },
})  # fmt: skip


SHERIFF_CONFIG = LienConfig({
    "source_id": "pa.berks.sheriff_sale_results",
    "state": "PA",
    "county_fips": "42011",
    "api": "csv",
    "url": SHERIFF_PAGE,
    "date_field": "sale_date",
    "single_partition": True,
    "uid": ["case_number", "sale_date"],
    "doc_type": "EXECUTION",
    "doc_type_raw": {"field": "result"},
    "consideration": "sold_for",
    "forced_sale": {"sale_type": "other", "date": "sale_date", "status": {"default": "held"}},
    "parties": [{"role": "other", "name": "buyer"}],
    "parcel": {"kind": "pin", "field": "parcel_ids", "split": ", ", "county_fips": "42011"},
    "property_address": {"line1": "property_address", "state_const": "PA", "address_row": False},
    "extra_pii": ["sold_to"],
    "terms": {
        "url": SHERIFF_PAGE,
        "summary": (
            "Berks County PA Sheriff's sale results, one PDF per sale day linked on a public "
            "page, no login, CAPTCHA or fee. The site links no terms of use, disclaimer or site "
            "privacy policy (home and Sheriff pages read 2026-12-23). "
            "www.berkspa.gov/robots.txt holds only a sitemap line."
        ),
        "checked_on": "2026-12-23",
        "robots_checked_on": "2026-12-23",
        "cost_model": "free",
    },
})  # fmt: skip


class _BerksFiles(LienAdapter):
    """Every file one county page links now, read in one poll."""

    append_polls = True
    page = PAGE

    def __init__(self, client: PoliteClient | None = None) -> None:
        super().__init__(client or PoliteClient(min_interval_s=MIN_INTERVAL_S, timeout_s=120.0))

    def _get(self, url: str) -> bytes:
        r = self.client.get(url)
        if r.status != 200:
            raise SiteChanged(f"{url}: HTTP {r.status}")
        return r.content

    def _links(self, page: str) -> list[str]:
        raise NotImplementedError

    def _rows(self, content: bytes, url: str) -> list[dict[str, str]]:
        raise NotImplementedError

    def _files(self) -> list[str]:
        links = self._links(self._get(self.page).decode("utf-8", "replace"))
        if not links:
            raise SiteChanged(f"no files linked on {self.page}")
        return links

    def partitions(self) -> Iterator[dict[str, str]]:
        yield {"poll": "first"}  # refresh adds one partition per poll

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: limit (rows of the newest file), for fixtures."""
        now = datetime.now(UTC)
        limit = int(request.params.get("limit") or 0)
        rows: list[dict[str, str]] = []
        for url in self._files()[: 1 if limit else None]:
            rows += self._rows(self._get(url), url)
        body = canonical_json({"url": self.page, "rows": rows[: limit or None]})
        return Fetched(self.source_id, self.page, now, 200, body, "application/json")

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            links = self._files()
        except (SiteChanged, OSError) as exc:
            return HealthReport(self.source_id, False, now, str(exc))
        return HealthReport(self.source_id, True, now, f"ok: {len(links)} files")


class BerksDeedTransactions(_BerksFiles):
    source_id = str(CONFIG["source_id"])
    config = CONFIG
    pii_fields = CONFIG.pii_fields

    def _links(self, page: str) -> list[str]:
        return report_links(page)

    def _rows(self, content: bytes, url: str) -> list[dict[str, str]]:
        return report_rows(content)


class BerksPropertySales(_BerksFiles):
    source_id = str(SALES_CONFIG["source_id"])
    config = SALES_CONFIG
    pii_fields = SALES_CONFIG.pii_fields
    page = SALES_PAGE

    def _links(self, page: str) -> list[str]:
        return sales_links(page)

    def _rows(self, content: bytes, url: str) -> list[dict[str, str]]:
        return sales_rows(content)


class BerksSheriffSaleResults(_BerksFiles):
    source_id = str(SHERIFF_CONFIG["source_id"])
    config = SHERIFF_CONFIG
    pii_fields = SHERIFF_CONFIG.pii_fields
    page = SHERIFF_PAGE

    def _links(self, page: str) -> list[str]:
        self._days = {url: day for day, url in result_links(page)}
        return list(self._days)

    def _rows(self, content: bytes, url: str) -> list[dict[str, str]]:
        return result_rows(content, self._days[url])
