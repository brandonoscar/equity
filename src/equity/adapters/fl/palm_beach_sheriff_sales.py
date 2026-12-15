"""Palm Beach County (FL): Sheriff's Office (PBSO) sheriff's sales under writs of execution.

PBSO's Court Services "Sheriff's Sale" page lists every sale it has advertised (about the
last 18 months): sale item (real estate with its city and ZIP, or a vehicle or other
personal property), date and status (Scheduled, Sold, Cancelled), each with the notice of
sale as a PDF. The notice (a Word document with a text layer; read with the in-house PDF
reader, no OCR) says: "by virtue of a Writ of Execution, Case # <no>, issued out of the
<court> on the <date> in that certain cause wherein, <plaintiff>, Plaintiff and
<defendants>, Defendant, and on the <date> on behalf of the Plaintiff ... have made levy
upon ... All rights, title and interest of <debtor>, the within named defendant", then
the property, where it may be seen, and the sale date.

The debtor gets the levied property's street address only for real estate (for a vehicle,
the place it may be seen is a towing yard). One notice per PDF; a PDF listed on several
rows (one per item) takes the first row's status. Writs may come from another county's
court (court_id names it); the jurisdiction is Palm Beach, where the property is.
See equity.adapters.writ_sales for the rows.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.pdf_table import flow_text
from equity.adapters.rows import canonical_json
from equity.adapters.writ_sales import (
    DATE,
    WritSale,
    debtor_name,
    flat,
    florida_court,
    notices_rows,
    parse_address,
    parse_date,
    scrub_notices,
)

COUNTY = "12099"
BASE = "https://www.pbso.org"
INDEX = BASE + "/inside-pbso/law-enforcement/court-services-division/sheriffs-sale"
_ROW = '<div class="vc_row wpb_row vc_inner row'
_PDF = re.compile(r'href="((?:https://www\.pbso\.org)?/wp-content/uploads/[^"<>]+?\.pdf)"')
_CELL = re.compile(
    r'<div class="wpb_text_column wpb_content_element" >\s*<div class="wpb_wrapper">(.*?)'
    r"</div>\s*</div>",
    re.S,
)
_WRIT = re.compile(
    rf"by virtue of an? Writ of Execution,?\s*Case\s*(?:#|No\.?)\s*:?\s*"
    rf"(?P<case>[\w-]+(?: \d[\w-]+)?),?\s*"
    rf"issued out of the (?P<court>.+?) on (?P<writ>{DATE}),? in that certain cause wherein,?"
    rf"\s*(?P<pl>.+?),?\s*Plaintiffs?,?\s+and\s+(?P<df>.+?),?\s*Defendants?,",
    re.IGNORECASE,
)
_LEVY = re.compile(rf"and on (?P<levy>{DATE}),? on behalf of the Plaintiff", re.IGNORECASE)
_DEBTOR = re.compile(
    r"All rights?,? title,? and interest of\s*(?P<debtor>.+?),?\s*the within named defendant",
    re.IGNORECASE,
)
_SALE = re.compile(rf"without recourse on (?:[A-Za-z]+day,?\s+)?(?P<sale>{DATE})", re.IGNORECASE)
_SEEN_AT = re.compile(r"may be seen prior to the sale at (?P<a>.+?\b\d{5})(?:-\d{4})?\b",
                      re.IGNORECASE)  # fmt: skip
_REAL = re.compile(r"^\s*Real Estate,\s*(?P<city>[^,]+),\s*FL\b", re.IGNORECASE)
_STREET_FIRST = re.compile(r"^\s*\d+\s+\S+")


def listing_rows(page: str) -> list[dict[str, str]]:
    """Rows of the sale table: pdf URL, item, location, date, status (first row per PDF)."""
    out: dict[str, dict[str, str]] = {}
    for chunk in page.split(_ROW)[1:]:
        pdf = _PDF.search(chunk)
        cells = [" ".join(html.unescape(re.sub(r"<[^>]+>", " ", c)).split())
                 for c in _CELL.findall(chunk)]  # fmt: skip
        if pdf is None or len(cells) < 4:
            continue
        url = pdf[1] if pdf[1].startswith("http") else BASE + pdf[1]
        out.setdefault(url, {"url": url, "item": cells[0], "location": cells[1],
                             "sale_date": cells[2], "status": cells[3]})  # fmt: skip
    return list(out.values())


def _real_estate(item: str) -> tuple[bool, str | None]:
    """(is real estate, its city) from the listing's sale item."""
    m = _REAL.match(item)
    if m:
        return True, m["city"].strip()
    if _STREET_FIRST.match(item) and re.search(r"\bFL\b", item):
        city = re.search(r"([A-Za-z .]+),\s*FL\b", item)
        words = city[1].split() if city else []
        return True, " ".join(words[-2:]) if len(words) >= 2 else None
    return False, None


def _with_city(seen: str, city: str | None) -> str:
    """'300 NW 16TH COURT BOYNTON BEACH, FL 33435' -> '300 NW 16TH COURT, BOYNTON BEACH, FL
    33435' when the listing names the city (Boynton Beach); unchanged otherwise."""
    a = " ".join(seen.split())
    head, sep, tail = a.rpartition(",")
    if not city or not sep or "," in head:
        return a
    m = re.search(r"\s" + re.escape(city) + r"$", head, re.IGNORECASE)
    return f"{head[: m.start()]}, {head[m.start() + 1 :]},{tail}" if m else a


def property_address(text: str, item: str) -> dict[str, Any] | None:
    """The first place a real-estate property 'may be seen' (its street address), with the
    listing's city split off the street line."""
    real, city = _real_estate(item)
    seen = _SEEN_AT.search(text)
    if not real or seen is None:
        return None
    return parse_address(_with_city(seen["a"], city), "FL")


def parse_notice(notice: Mapping[str, Any]) -> WritSale | None:
    text = flat(str(notice.get("text") or ""))
    m = _WRIT.search(text)
    debtor = _DEBTOR.search(text)
    if m is None:
        return None
    levy = _LEVY.search(text)
    sale = _SALE.search(text)
    name = debtor_name(debtor["debtor"]) if debtor else ""
    status = " ".join(str(notice.get("status") or "").split()).title() or None
    return WritSale(
        case_number=m["case"].upper(), court_id=florida_court(m["court"]),
        court_name=m["court"].strip(), creditor=m["pl"].strip(" ,"),
        debtors=(name,) if name else (), status=status,
        writ_on=parse_date(m["writ"]), levy_on=parse_date(levy["levy"]) if levy else None,
        sale_on=(parse_date(sale["sale"]) if sale else None)
        or parse_date(str(notice.get("sale_date") or "")),
        address=property_address(text, str(notice.get("item") or "")),
    )  # fmt: skip


def names_of(notice: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    text = flat(str(notice.get("text") or ""))
    m = _WRIT.search(text)
    names = [m["pl"], m["df"]] if m else []
    names += [x for d in _DEBTOR.finditer(text) for x in (d["debtor"], debtor_name(d["debtor"]))]
    real, city = _real_estate(str(notice.get("item") or ""))
    streets: list[str] = []
    for seen in _SEEN_AT.finditer(text) if real else ():
        a = _with_city(seen["a"], city)
        streets.append(a.split(",")[0] if "," in a else re.sub(r"\s+FL\s+\d{5}$", "", a))
    return names, [s for s in streets if s.strip()]


class PalmBeachSheriffWritSales(Adapter):
    source_id: ClassVar[str] = "fl.palm_beach.sheriff_writ_sales"
    adapter_version: ClassVar[str] = "2"  # 2: judgment_obligor (equity.adapters.writ_sales)
    access_method: ClassVar[str] = "html"

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.client = client or PoliteClient(min_interval_s=2.0, timeout_s=120.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "court",
            "jurisdiction": COUNTY,
            "access_method": self.access_method,
            "base_url": INDEX,
            "terms_url": BASE + "/terms-use/",
            "terms_summary": (
                "Palm Beach County Sheriff's Office sheriff's sale list and notice PDFs, public, "
                "no login, CAPTCHA or fee. PBSO terms of use: anyone may view or copy the data "
                "for personal or informational use if unmodified; reproduction or distribution "
                "of the pages needs PBSO's permission. Read for internal research only, not "
                "redistributed (fixtures pseudonymized). robots.txt allows the page and "
                "/wp-content/uploads/."
            ),
            "terms_checked_on": "2026-12-01",
            "robots_checked_on": "2026-12-01",
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        yield {"page": "all"}

    def fetch(self, request: FetchRequest) -> Fetched:
        """The sale list, then each notice PDF it links, as text. params: limit (fixtures)
        keeps the first N notices."""
        resp = self.client.get(INDEX)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {INDEX}")
        rows = listing_rows(resp.content.decode("utf-8", errors="replace"))
        limit = int(request.params.get("limit", "0") or 0)
        notices: list[dict[str, Any]] = []
        for row in rows[:limit] if limit else rows:
            r = self.client.get(row["url"])
            text = flow_text(r.content, gap=0.3, slack=0.035) if r.status == 200 else ""
            notices.append({**row, "text": text})
        body = canonical_json({"index": INDEX, "notices": notices})
        return Fetched(self.source_id, INDEX, resp.retrieved_at, 200, body, "application/json")

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        data = json.loads(scrub_notices(content, names_of, ("text",)))
        for n in data["notices"]:  # a street address as the sale item: keep city and ZIP
            item = str(n.get("item", ""))
            real, city = _real_estate(item)
            if real and not _REAL.match(item):
                zip5 = re.search(r"\b(\d{5})\s*$", item)
                n["item"] = f"Real Estate, {city or ''}, FL {zip5[1] if zip5 else ''}".strip()
        return canonical_json(data)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        yield from notices_rows(fetched, COUNTY, "fl.palm_beach.writ", parse_notice)

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            f = self.fetch(FetchRequest({"limit": "1"}))
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        n = json.loads(f.content)["notices"]
        ok = bool(n) and parse_notice(n[0]) is not None
        return HealthReport(self.source_id, ok, now, f"{len(n)} notice read")
