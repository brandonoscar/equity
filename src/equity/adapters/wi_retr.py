"""Wisconsin real estate transfer returns (RETR), statewide: every return, one file per month.

A return is filed with the register of deeds when a deed or other conveyance is recorded (Wis.
Stat. 77.22). The Department of Revenue's Real Estate Historical Data tool
(tap.revenue.wi.gov/RETRHistoric) gives every county's returns for a month as one XML file, free,
with no login: about 15,000 returns and 68 MB for January 2026. The tool keeps five to six years
(January 2021 on, on 2026-12-23); the current month is not offered until it ends.

The page is a guest session. Its own steps are followed with plain requests: open the page, accept
the disclaimer (a disclaimer of liability; it sets no limit on use or on scripts), choose XML,
press the month, and download the file the page then names. The file's name carries its month,
which is checked, so a changed page cannot file one month under another.

Each return is one instrument, dated by its recording and numbered county-document number, sellers
as grantors, buyers as grantees, the sale price as consideration, linked to its parcels:
DEED, or LAND_CONTRACT for a land contract, AFFIDAVIT for a termination of a decedent's interest, a
transfer by affidavit or a correction, LEASE for a lease. doc_type_raw is the document type and the
kind of conveyance in the schema's words ('Quit Claim Deed: Gift'). instrument_fact rows give
how the purchase was financed and the parties' relationship. No loan amount, lender or mortgage
is on the return, so it is never a MORTGAGE instrument. The estimated value a return prints in
place of a price (a gift, a correction) is kept in the source record and is not consideration.

Preparers, agents, the tax-bill recipient and the legal description are dropped at fetch.

Parcel numbers are printed each county's way. wi.statewide.parcels has the same number without
punctuation in the counties of NO_PUNCTUATION and as printed in most others: of 1,800 parcels, 25
a county from the January 2026 returns, 1,407 were in that layer on 2026-12-23. In Bayfield,
Calumet, Columbia, Crawford, Dane, Eau Claire, Iowa, Washington and Menominee counties none were
(the layer keys them by another number), so those ids are kept as printed and join nothing yet.
"""

from __future__ import annotations

import io
import json
import re
import urllib.parse
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, ClassVar

from equity.adapters.base import Fetched, FetchRequest, HealthReport
from equity.adapters.http import PoliteClient, Response
from equity.adapters.liens import LienAdapter, LienConfig
from equity.adapters.rows import canonical_json
from equity.adapters.tyler_selfservice import SessionTransport
from equity.geo import county_by_fips

START = "https://tap.revenue.wi.gov/RETRHistoric"
BASE = "https://tap.revenue.wi.gov/mta/_/"
NS = "{http://www.w3.org/2001/XMLSchema}"
MAX_PARTIES = 8  # buyers and sellers kept per return (each)
MAX_PARCELS = 40
COUNTIES = 72
MENOMINEE = 72  # numbered last; every other county's FIPS code is 2 x number - 1

# County numbers whose parcels wi.statewide.parcels prints without punctuation.
NO_PUNCTUATION = frozenset({1, 3, 14, 15, 16, 17, 20, 21, 23, 24, 27, 34, 35, 36, 37, 39, 40,
                            42, 45, 46, 47, 48, 49, 50, 51, 52, 54, 55, 57, 58, 60, 61, 70,
                            71})  # fmt: skip

# Codes and their words, from the tool's own schema (MTA_RETR_Export.xsd).
DOCUMENTS = {
    "ASSIGN99LESS": "Assignment of lease (less than 99 years) with improvements",
    "ASSIGN99MORE": "Assignment of lease (99 years or more)",
    "AWARDDAMAGE": "Award of Damages by State of Wisconsin", "CONDO": "Condominium Deed",
    "CORPDEED": "Deed by Corporation", "CORRECTION": "Correction Instrument",
    "DECEDENT": "Termination of Decedent's Interest",
    "JUDGFORE": "Foreclosure - County/Municipality Judgment", "LAND": "Land Contract",
    "LANDAMEND": "Land Contract - Amendment", "LEASE99MORE": "Lease of 99 years or more",
    "MINERAL": "Mineral Lease", "PERSONALDEED": "Personal Representative's Deed",
    "QUITCORP": "Quit Claim Deed", "QUITDEED": "Quit Claim Deed",
    "QUITGRANTOR": "Quit Claim Deed", "QUITPURCHASE": "Quit Claim Deed",
    "SHERIFFFORE": "Foreclosure - Judgment/Sheriff's Deed",
    "SHERIFFPART": "Partition - Sheriff's Deed", "TRANSFER": "Transfer by Affidavit",
    "TRUSTEEDEED": "Trustee's Deed",
    "VENDEELAND": "Land Contract - Assignment of vendee's interest", "WARRANTY": "Warranty Deed",
    "WPERSONDEED": "Personal Representative's Deed", "WRPLA": "Building or Improvements Document",
    "WTRUSTEEDEED": "Trustee's Deed", "WWARRANTY": "Warranty Deed",
}  # fmt: skip
CONVEYANCES = {
    "CORRECTION": "Correction", "COUNTYFORE": "County/municipality foreclosure judgment",
    "DECEDENT": "Termination of Decedent's Interest",
    "DEEDLAND": "Deed in satisfaction of land contract", "DIVORCE": "Divorce/Spouse",
    "EXCHANGE": "Exchange",
    "FORECLOS": "Foreclosure or in lieu of foreclosure (to the holder or owner)",
    "FORECLOSE3RD": "Foreclosure or in lieu of foreclosure (to a 3rd party)", "GIFT": "Gift",
    "LANDAMEND": "Land Contract Amendment", "MEMBERLLC": "Between member(s) and LLC",
    "MINERAL": "Mineral Lease", "MINERALAMEND": "Mineral Lease (amendment)",
    "MINERALROYAL": "Mineral Lease (royalties)", "NEWPARCEL": "Parcel Creation",
    "PARENTGIFT": "Parent/Child - gift", "PARENTPART": "Parent/Child - part sale/part gift",
    "PARTITION": "Partition", "PARTNER": "Between partner(s) and partnership", "SALE": "Sale",
    "SALEREPDEED": "Sale", "SHARE": "Between shareholder(s) and corporation",
    "SHERIFF": "Judgment/Sheriff's deed (to the holder or owner)",
    "SHERIFF3RD": "Judgment/Sheriff's deed (to a 3rd party)",
    "SHERIFFPART": "Sheriff's Deed of Partition", "TRUSTCONVEY": "Trust (conveyance to)",
    "TRUSTEE3RD": "Trustee to a 3rd Party", "TRUSTEEBENE": "Trustee to Beneficiary",
    "WILL": "Will, Decedent, or Survivorship", "XFRAFFIDAVIT": "Transfer by Affidavit",
}  # fmt: skip
FINANCING = {
    "CONVENTIONAL": "Financial institution - conventional",
    "EXISTING": "Assumed existing financing",
    "GOVERNMENT": "Financial institution - government", "OBTAINED": "Obtained from seller",
    "THIRDPARTY": "Other third party financing",
}  # fmt: skip
RELATIONSHIPS = {
    "EMPLOYER": "Employer/employee", "EXSPOUSES": "Ex-Spouses", "FAMILY": "Family",
    "FINANCE": "Financial", "OTHER": "Other", "PARENTCHILD": "Parent/child",
    "SHAREHOLDER": "Shareholder/partner/member", "SPOUSES": "Spouses",
}  # fmt: skip
KINDS = {
    "LAND": "LAND_CONTRACT", "LANDAMEND": "MODIFICATION", "VENDEELAND": "ASSIGNMENT",
    "DECEDENT": "AFFIDAVIT", "TRANSFER": "AFFIDAVIT", "CORRECTION": "AFFIDAVIT",
    "ASSIGN99LESS": "LEASE", "ASSIGN99MORE": "LEASE", "LEASE99MORE": "LEASE", "MINERAL": "LEASE",
    "JUDGFORE": "COURT_ORDER", "AWARDDAMAGE": "OTHER", "WRPLA": "OTHER", "OTHER": "OTHER",
}  # fmt: skip

CONFIG = LienConfig({
    "source_id": "wi.revenue.retr",
    "state": "WI",
    "county_fips": "55",
    "api": "html",
    "url": START,
    "date_field": "recorded_on",
    "uid": ["county", "document_number"],
    "doc_type": {"field": "kind", "map": {k: k for k in sorted({*KINDS.values(), "DEED"})},
                 "default": "OTHER"},
    "doc_type_raw": {"field": "document"},
    "consideration": "price",
    "county_name_field": "county_name",
    "facts": {"financing_type": "financing", "related_party_sale": "relationship"},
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
        "url": "https://www.revenue.wi.gov/Pages/RETr/Home.aspx",
        "summary": (
            "Wisconsin Department of Revenue, Real Estate Historical Data tool: free monthly "
            "files of every return, no login or fee. Its disclaimer limits the department's "
            "liability and says the data is for information; it sets no limit on use, reuse or "
            "automated access. tap.revenue.wi.gov/robots.txt answers 404 (no rules)."
        ),
        "checked_on": "2026-12-23",
        "robots_checked_on": "2026-12-23",
        "cost_model": "free",
    },
})  # fmt: skip

VERSION = re.compile(r"setVerLast\('([^']+)', '([^']*)'")
YEAR = re.compile(r'id="caption2_Dc-b1-(\d+)"[^>]*>\s*(\d{4})\s*<')
MONTH = re.compile(r'<a id="cl_(Dc-[c-n]1-(\d+))"[^>]*class="([^"]*)"[^>]*>\s*<span[^>]*>'
                   r"\s*([A-Z][a-z]+)\s*<")  # fmt: skip
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")  # fmt: skip
AGREE, FORMAT = "Dc-b", "Dc-s"
WINDOW = "FWDC.WND-0000-0000-0000"  # the page names each browser window; any name will do


class PageChanged(RuntimeError):
    """The tool did not answer the way it did when this was written."""


@dataclass
class HistoricalData:
    """One guest session on the tool: opened, disclaimer accepted, XML chosen."""

    client: PoliteClient
    session: SessionTransport
    version: str = ""
    source: str = ""
    calls: int = 0
    page: str = ""
    months: dict[str, str] = field(default_factory=dict)  # 'YYYY-MM' -> the link's id

    def _tracking(self) -> dict[str, str]:
        """The fields the page's own script adds to each request."""
        self.calls += 1
        now = int(self.client.now().timestamp() * 1000)
        return {"LASTFOCUSFIELD__": "", "FAST_SCRIPT_VER__": "1", "FAST_VERLAST__": self.version,
                "FAST_VERLAST_SOURCE__": self.source, "FAST_CLIENT_WHEN__": str(now),
                "FAST_CLIENT_WINDOW__": WINDOW, "FAST_CLIENT_AJAX_ID__": str(self.calls),
                "FAST_CLIENT_TRIGGER__": "", "FAST_CLIENT_SOURCE_ID__": ""}  # fmt: skip

    def _read(self, resp: Response) -> dict[str, Any]:
        if resp.status != 200:
            raise PageChanged(f"{resp.url.split('?')[0]}: HTTP {resp.status}")
        headers = self.session.last_headers
        if headers.get("fast-ver-last"):
            self.version = headers["fast-ver-last"]
            self.source = headers.get("fast-ver-source") or "fwdcAjaxSuccessHeader"
        try:
            body = json.loads(resp.content)
        except ValueError as exc:
            raise PageChanged(f"{resp.url.split('?')[0]}: not the tool's JSON") from exc
        return body if isinstance(body, dict) else {}

    def _event(self, link: str, form: dict[str, str] | None = None) -> dict[str, Any]:
        return self._read(self.client.post_form(f"{BASE}EventOccurred", {
            **(form or {}), "DOC_MODAL_ID__": "0", "EVENT__": link, "TYPE__": "0",
            "CLOSECONFIRMED__": "false", **self._tracking()}))  # fmt: skip

    def open(self) -> HistoricalData:
        first = self.client.get(START)
        found = VERSION.search(first.content.decode("utf-8", "replace"))
        if first.status != 200 or found is None:
            raise PageChanged(f"{START}: HTTP {first.status}, no session")
        self.version, self.source = found[1], found[2]
        self._read(self.client.get(BASE, {"Load": "1", **self._tracking()}))
        self.page = str(self._event(AGREE).get("html") or "")
        years = dict(YEAR.findall(self.page))
        self.months = {
            f"{years[row]}-{MONTHS.index(name) + 1:02d}": link
            for link, row, css, name in MONTH.findall(self.page)
            if row in years and name in MONTHS and "DisabledLink" not in css
        }
        if not self.months:
            raise PageChanged(f"{START}: no months offered")
        self._read(self.client.post_form(f"{BASE}Recalc", {
            FORMAT: "XML", "DOC_MODAL_ID__": "0", "RECALC_SOURCE__": FORMAT,
            **self._tracking()}))  # fmt: skip
        return self

    def download(self, month: str) -> tuple[str, bytes]:
        """(address, XML) of one month's file."""
        if month not in self.months:
            raise PageChanged(f"{month} is not offered")
        answer = self._event(self.months[month], {FORMAT: "XML"})
        paths = [str(f["parameters"][0]) for f in answer.get("postFunctions") or []
                 if f.get("name") == "OpenWindow" and f.get("parameters")]  # fmt: skip
        if not paths:
            raise PageChanged(f"{month}: the page named no file")
        resp = self.client.get(urllib.parse.urljoin(BASE, paths[0]))
        name = self.session.last_headers.get("content-disposition", "")
        if resp.status != 200 or f"Report{month.replace('-', '')}.xml" not in name:
            raise PageChanged(f"{month}: HTTP {resp.status}, file {name[:80]!r}")
        return resp.url, resp.content


def county_name(number: str) -> str | None:
    """Wisconsin county number (1-72) -> the census county name. None outside that range."""
    n = int(number) if number.isdigit() else 0
    if not 1 <= n <= COUNTIES:
        return None
    county = county_by_fips("WI", "078" if n == MENOMINEE else f"{2 * n - 1:03d}")
    return county.name


def parcel_id(printed: str, county: int) -> str | None:
    """A parcel number as wi.statewide.parcels prints it in that county."""
    pin = " ".join(printed.split())
    if county in NO_PUNCTUATION:
        pin = re.sub(r"[^A-Za-z0-9]", "", pin)
    return pin or None


def _iso(value: str) -> str | None:
    m = re.fullmatch(r"(\d{2})-(\d{2})-(\d{4})", value)
    return f"{m[3]}-{m[1]}-{m[2]}" if m else None


def _get(node: ET.Element, path: str) -> str:
    return " ".join((node.findtext("/".join(NS + p for p in path.split("/"))) or "").split())


def _all(node: ET.Element, path: str) -> list[ET.Element]:
    return node.findall("/".join(NS + p for p in path.split("/")))


def _label(codes: dict[str, str], code: str, explained: str = "") -> str:
    """The schema's words for a code; for OTHER, what the filer wrote."""
    return (explained if code == "OTHER" and explained else "") or codes.get(code, code.title())


def parse_return(node: ET.Element) -> dict[str, Any]:
    """One <Return> -> a compact row."""
    number = _get(node, "County/CountyCode")
    county = int(number) if number.isdigit() else 0
    code = _get(node, "Document/DocumentType")
    explained = _get(node, "Document/DocumentTypeExplain")
    document = _label(DOCUMENTS, code, explained)
    conveyance = _label(CONVEYANCES, _get(node, "Document/ConveyanceType"),
                        _get(node, "Document/ConveyanceTypeExplain"))  # fmt: skip
    kind = KINDS.get(code, "DEED")
    if code == "OTHER" and re.search(r"\bdeed\b", explained, re.I):
        kind = "DEED"
    elif code == "OTHER" and re.search(r"decedent|HT-?110|affidavit", explained, re.I):
        kind = "AFFIDAVIT"
    relation = _get(node, "Document/GrantorGranteeRelationship")
    financing = [FINANCING.get(t, t.title()) for t in sorted(
        {" ".join((e.text or "").split()) for e in
         _all(node, "Financing/FinancingTypes/FinancingType")}) if t]  # fmt: skip
    parcels = _all(node, "Parcels/Parcel")
    pins = [p for e in parcels if (p := parcel_id(_get(e, "ParcelNumber"), county))]
    pins = list(dict.fromkeys(pins))
    row: dict[str, Any] = {
        "county": number, "county_name": county_name(number),
        "document_number": _get(node, "County/DocumentNumber") or None,
        "recorded_on": _iso(_get(node, "County/RecordedDate")),
        "conveyed_on": _iso(_get(node, "Document/ConveyanceDate")),
        "kind": kind, "document": document if document == conveyance else
        f"{document}: {conveyance}",
        "price": _get(node, "Fee/SalePrice") or None,
        "estimated_value": _get(node, "Fee/EstimatedValue") or None,
        "fee_exemption": _get(node, "Fee/Exemption") or None,
        "financing": "; ".join(financing) or None,
        "relationship": None if relation in ("", "NONE") else _label(RELATIONSHIPS, relation),
        "ownership": _get(node, "Document/Ownership") or None,
        "rights_retained": _get(node, "Document/RightsRetained") or None,
        "buyer_primary_residence": any(
            _get(e, "GranteePrimaryResidence") == "true" for e in parcels),
        "prop_location": next(
            (a for e in parcels if (a := _get(e, "PhysicalPropertyAddress"))), None),
        "parcels": len(pins),
        **{f"pin{i}": p for i, p in enumerate(pins[:MAX_PARCELS], start=1)},
    }  # fmt: skip
    for who, path in (("seller", "Grantors/Grantor"), ("buyer", "Grantees/Grantee")):
        people = _all(node, path)
        row[f"{who}s"] = len(people)
        for i, e in enumerate(people[:MAX_PARTIES], start=1):
            name = " ".join(filter(None, (_get(e, f"Name/{k}") for k in
                                          ("FirstName", "LastName", "Name"))))  # fmt: skip
            kind_of = _get(e, "GrantorType" if who == "seller" else "GranteeType")
            row.update({f"{who}{i}": name or None, f"{who}{i}_type": kind_of or None})
            for part in ("Street", "City", "State"):
                row[f"{who}{i}_{part.lower()}"] = _get(e, f"Address/{part}") or None
            row[f"{who}{i}_zip"] = _get(e, "Address/Zip")[:5] or None  # printed as ZIP+4
    return row


def parse_month(content: bytes, limit: int | None = None) -> list[dict[str, Any]]:
    """Every return of a month's file, read one at a time (the file is about 70 MB)."""
    rows = []
    for _, node in ET.iterparse(io.BytesIO(content)):  # noqa: S314
        if node.tag == f"{NS}Return":
            rows.append(parse_return(node))
            node.clear()
            if limit and len(rows) >= limit:
                break
    return rows


class WisconsinTransferReturns(LienAdapter):
    config: ClassVar[LienConfig] = CONFIG
    source_id = "wi.revenue.retr"
    pii_fields: ClassVar[tuple[str, ...]] = CONFIG.pii_fields

    def _open(self) -> HistoricalData:
        """A new guest session: one lasts 15 minutes idle, and a month is one fetch."""
        session = SessionTransport()
        client = PoliteClient(min_interval_s=1.0, timeout_s=180.0, transport=session.get,
                              post_transport=session.post)  # fmt: skip
        return HistoricalData(client, session).open()

    def partitions(self) -> Iterator[dict[str, str]]:
        for month in sorted(self._open().months, reverse=True):
            yield {"month": month}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: month (YYYY-MM); limit (fixtures: first returns only)."""
        month = request.params["month"]
        url, content = self._open().download(month)
        rows = parse_month(content, int(request.params.get("limit") or 0) or None)
        if not rows:
            raise PageChanged(f"{month}: a file with no returns")
        return Fetched(self.source_id, url.split("?")[0], datetime.now(UTC), 200,
                       canonical_json({"month": month, "rows": rows}),
                       "application/json")  # fmt: skip

    def health(self) -> HealthReport:
        """Up when the tool still opens and offers months."""
        now = datetime.now(UTC)
        try:
            months = len(self._open().months)
        except (PageChanged, OSError) as exc:
            return HealthReport(self.source_id, False, now, str(exc)[:200])
        return HealthReport(self.source_id, True, now, f"{months} months offered")
