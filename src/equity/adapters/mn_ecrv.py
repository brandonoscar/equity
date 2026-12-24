"""Minnesota eCRV public search (ecrvsearch.revenue.mn.gov): every completed electronic
Certificate of Real Estate Value in the state, source mn.statewide.ecrv.

An eCRV is filed with the county when real property is conveyed for more than $3,000
(Minn. Stat. 272.115); it is not the recorded deed, but it names the buyer and the seller
and gives the gross sale price, so each completed eCRV loads as one DEED instrument (grantor
= seller, grantee = buyer), dated by its sale date as the City of Minneapolis sales layers
are (config/deeds/mn.minneapolis.property_sales.yaml).

The Department of Revenue's Custom Search needs no login and no CAPTCHA; its one disclaimer
says the sales may not represent the official state sales study, with no clause on automated
access, and robots.txt answers 404. The page carries the state's bot-management script but
served no challenge to a declared client (2026-12-22); a challenge page raises, never worked
around. The search is a form post:

    POST /performPublicSearch  counties=<01..87> begDate=MM/DD/YYYY endDate=MM/DD/YYYY
         countyFinal=true searchOption=isCustomSearch

answering one table row per eCRV (eCRV id, sale date, county, jurisdiction, deed acres,
buyer, seller, gross sale) for the county and sale-date range. An answer over the site's
maximum shows a "Maximum Records Exceeded" dialog and no rows; the range is then halved
until it fits, and a single day over the maximum refuses the month. A month is one
partition: 87 counties, one post each (more where a county's month is over the maximum).

Not loaded: the eCRV's parcel ids and property address (on each eCRV's own summary page,
one request per sale), so these deeds carry no parcel link; buyer and seller are the names
the result table shows (the first of each side).
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from typing import Any, ClassVar
from urllib.parse import urlencode

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import PoliteClient
from equity.adapters.recorder_platform import (
    ChallengeError,
    challenge_marker,
    money,
    party_rows,
    source_row,
)
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import source_params

SOURCE_ID = "mn.statewide.ecrv"
BASE = "https://ecrvsearch.revenue.mn.gov/"
SEARCH = BASE + "performPublicSearch"
FORM = BASE + "openCustomSearch"
FIRST_MONTH = date(2016, 12, 1)  # owner decision 2026-12-11: load 10 years
LAG_DAYS = 45  # a month is loaded once its last day is this old (eCRVs complete late)
COUNTIES = 87  # Minnesota county numbers 01..87 (alphabetical: 01 Aitkin .. 87 Yellow Medicine)
TERMS = {
    "url": FORM,
    "summary": "Minnesota Department of Revenue eCRV public Custom Search (read 2026-12-22): no "
    "login, CAPTCHA or click-through; one disclaimer ('The sales included may not accurately "
    "represent the official state sales study'); no clause on automated access, robots, "
    "scraping or bulk download. robots.txt answers 404 (RFC 9309: no restrictions). The page "
    "loads the state's bot-management script, which served no challenge to a declared client; "
    "a challenge raises. Posts are spaced min_interval_s apart (config/sources.yaml).",
    "quote": "Disclaimer: The sales included may not accurately represent the official state "
    "sales study.",
    "checked_on": "2026-12-22",
    "robots_checked_on": "2026-12-22",
    "cost_model": "free",
}
_ROW = re.compile(r"(?is)<tr[^>]*>(.*?)</tr>")
_CELL = re.compile(r"(?is)<td[^>]*>(.*?)</td>")
_ID = re.compile(r"ecrvId=(\d+)")
_OVER = re.compile(r"if\s*\(\s*true\s*\)\s*\{\s*\$\('#maxRecordDiv'\)\.modal\('show'\)")
_TABLE = re.compile(r'id="searchReultTable"')
# A county with no sales in the range: the form again, with this note in place of the table.
_NONE = re.compile(r'class="tabFromLeft">\s*<strong>No eCRV found</strong>')


class OverMaximum(RuntimeError):
    """One county's single day is over the site's maximum: the month is not loaded short."""


def county_fips(number: int) -> str:
    """Minnesota county number (1..87, alphabetical) -> FIPS ('27' + odd 3-digit code)."""
    if not 1 <= number <= COUNTIES:
        raise ValueError(f"no Minnesota county number {number}")
    return f"27{2 * number - 1:03d}"


def _text(cell: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", cell)).split())


def parse_rows(page: str) -> list[dict[str, str]]:
    """The result table's rows: id, sale date (YYYY-MM-DD), county, jurisdiction, deed acres,
    buyer, seller and gross sale, as the page writes them."""
    out = []
    for row in _ROW.findall(page):
        cells = _CELL.findall(row)
        m = _ID.search(row)
        if len(cells) < 8 or not m:
            continue
        t = [_text(c) for c in cells[:8]]
        out.append({"ecrv_id": m[1], "sale_date": t[1], "county": t[2], "jurisdiction": t[3],
                    "acres": t[4], "buyer": t[5], "seller": t[6], "gross_sale": t[7]})  # fmt: skip
    return out


def month_partitions(today: date, first: date = FIRST_MONTH) -> Iterator[dict[str, str]]:
    """One partition per calendar month whose last day is LAG_DAYS old."""
    m = first
    while True:
        nxt = (m.replace(day=28) + timedelta(days=4)).replace(day=1)
        if nxt - timedelta(days=1) > today - timedelta(days=LAG_DAYS):
            return
        yield {"month": m.strftime("%Y-%m")}
        m = nxt


class MnEcrv(Adapter):
    source_id: ClassVar[str] = SOURCE_ID
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = ("buyer", "seller")
    health_month: ClassVar[str] = "2026-06"

    def __init__(self, client: PoliteClient | None = None) -> None:
        if client is None:
            transport = CookieTransport()
            client = PoliteClient(
                min_interval_s=float(source_params(self.source_id)["min_interval_s"]),
                timeout_s=120.0,
                transport=transport.get,
                post_transport=transport.post,
            )
        self.client = client
        self._session = False

    def source_row(self) -> Mapping[str, Any]:
        return source_row(self.source_id, "27", self.access_method, FORM, TERMS)

    def partitions(self) -> Iterator[dict[str, str]]:
        yield from month_partitions(self.client.now().astimezone(UTC).date())

    def _page(self, url: str, status: int, content: bytes) -> str:
        text = content.decode("utf-8", errors="replace")
        marker = challenge_marker(text)
        if marker is not None:
            raise ChallengeError(f"{self.source_id}: {url} carries a challenge ({marker}); "
                                 "not attempted")  # fmt: skip
        if status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {status} from {url}")
        return text

    def _search(self, county: int, beg: date, end: date) -> tuple[bool, list[dict[str, str]]]:
        if not self._session:  # the form page opens the session the post belongs to
            r = self.client.get(FORM)
            self._page(FORM, r.status, r.content)
            self._session = True
        body = urlencode({"counties": f"{county:02d}", "_counties": "1", "_cities": "1",
                          "begDate": beg.strftime("%m/%d/%Y"),
                          "endDate": end.strftime("%m/%d/%Y"), "countyFinal": "true",
                          "_goodForStateStudy": "on",
                          "searchOption": "isCustomSearch"}).encode()  # fmt: skip
        form = {"Content-Type": "application/x-www-form-urlencoded"}
        r = self.client.post_bytes(SEARCH, body, form)
        page = self._page(SEARCH, r.status, r.content)
        if _OVER.search(page):
            return True, []
        if not _TABLE.search(page) and _NONE.search(page):
            return False, []
        if not _TABLE.search(page):
            raise RuntimeError(f"{self.source_id}: no result table for county {county:02d} "
                               f"{beg}..{end}")  # fmt: skip
        return False, parse_rows(page)

    def county_range(self, county: int, beg: date, end: date,
                     log: list[dict[str, Any]]) -> list[dict[str, str]]:  # fmt: skip
        """Every row of one county and range, halving the range while it is over the maximum."""
        over, rows = self._search(county, beg, end)
        log.append({"county": f"{county:02d}", "beg": beg.isoformat(), "end": end.isoformat(),
                    "over": over, "rows": len(rows)})  # fmt: skip
        if not over:
            return rows
        if beg == end:
            raise OverMaximum(f"{self.source_id}: county {county:02d} on {beg} is over the "
                              "site's maximum; the month is not loaded short")  # fmt: skip
        mid = beg + (end - beg) // 2
        return (self.county_range(county, beg, mid, log)
                + self.county_range(county, mid + timedelta(days=1), end, log))  # fmt: skip

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: month (YYYY-MM); counties (optional, '01,27': only these, for fixtures)."""
        beg = date.fromisoformat(request.params["month"] + "-01")
        end = (beg.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        wanted = request.params.get("counties")
        numbers = ([int(x) for x in wanted.split(",")] if wanted
                   else list(range(1, COUNTIES + 1)))  # fmt: skip
        self._session = False
        log: list[dict[str, Any]] = []
        rows: list[dict[str, str]] = []
        for n in numbers:
            for row in self.county_range(n, beg, end, log):
                rows.append({**row, "county_no": f"{n:02d}"})
        body = {"month": request.params["month"], "counties": [f"{n:02d}" for n in numbers],
                "searches": log, "rows": rows}  # fmt: skip
        url = f"{SEARCH}#month={request.params['month']}"
        return Fetched(self.source_id, url, self.client.now(), 200, canonical_json(body),
                       "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Buyer and seller become pseudonyms."""
        import json

        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for r in data["rows"]:
            for k in ("buyer", "seller"):
                if r[k]:
                    r[k] = pseudonym("name", r[k])
        return canonical_json(data)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        import json

        data = json.loads(fetched.content)
        today = fetched.retrieved_at.astimezone(UTC).date()
        done: set[str] = set()
        for r in data["rows"]:
            number = r["ecrv_id"]
            if number in done:
                continue
            done.add(number)
            fips = county_fips(int(r["county_no"]))
            ctx = RecordContext(fetched, fips, number, "ecrv", dict(r))
            yield ctx.source_record()
            try:
                sold = date.fromisoformat(r["sale_date"])
            except ValueError:
                sold = None
            if sold is None or sold > today:
                yield ctx.fact("data_issue", issue_code="missing_doc_type_or_recorded_date",
                               target_table="instrument",
                               detail={"number": number, "sale_date": r["sale_date"]})  # fmt: skip
                continue
            legal = "; ".join(x for x in (
                f"Jurisdiction {r['jurisdiction']}" if r["jurisdiction"] else "",
                f"Deed acres {r['acres']}" if r["acres"] else "") if x)  # fmt: skip
            price = money(r["gross_sale"])
            uid = f"{self.source_id}:{number}"
            yield ctx.fact(
                "instrument",
                instrument_uid=uid,
                instrument_number=number,
                book_type=None,
                book=None,
                page=None,
                doc_type_raw="eCRV (Certificate of Real Estate Value)",
                doc_type="DEED",
                recorded_on=sold,
                recorded_seq=int(number),
                executed_on=None,
                consideration=price,
                principal_amount=None,
                max_secured_amount=None,
                maturity_date=None,
                amount_source=None if price is None else "index",
                legal_desc_raw=legal or None,
            )
            yield from party_rows(ctx, self.source_id, number, uid,
                                  (("grantor", "grantor", [r["seller"]]),
                                   ("grantee", "grantee", [r["buyer"]])),
                                  frozenset())  # fmt: skip

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            beg = date.fromisoformat(self.health_month + "-01")
            over, rows = self._search(1, beg, beg + timedelta(days=27))
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        ok = over or bool(rows)
        return HealthReport(self.source_id, ok, now, "ok" if ok else "no rows",
                            ("ecrv_id", "sale_date", "buyer", "seller", "gross_sale"),
                            len(rows))  # fmt: skip
