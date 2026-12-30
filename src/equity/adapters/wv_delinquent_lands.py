"""West Virginia State Auditor: land certified to the state for delinquent property taxes, all 55
counties (www.wvsao.gov/CountyCollections, 'Certified to State').

Land whose county property taxes stayed unpaid is certified to the State Auditor, whose office
sells the tax liens county by county (SB 552). The page
answers a search by tax year and county with one table holding every certificate: number, ticket,
taxpayer names, land description, buyer, status (CERTIFIED, NO BID, SOLD, REDEEMED, DEEDED,
DISMISSED, ERRONEOUS ASSESSMENT, BANKRUPTCY, CANCELED) and, for the closed ones, its date. The
table prints no amount and no parcel, so owners are matched by name. (Not read: each
certificate's 'Statement', one more post per certificate; the 'Property Status Report' PDF, which
prints district, map and parcel but, on 2026-12-23, listed only closed certificates.)

ASP.NET WebForms, no login and no CAPTCHA; the session cookie is needed:
    GET  /CountyCollections/      the form
    POST YearDD                   the chosen year's form, with its county list (kept, one per year)
    POST SearchBTN                year + county: the table
A drop-down with no options must be left out of the post, as a browser does, or the site answers
its error page.

One partition is one tax year and county. One TAX_LIEN_STATE instrument per certificate, dated
January 1 of its tax year (the list prints no certification date), the taxpayers as debtors, the
Auditor as creditor, the buyer of the lien as an `other` party. A REDEEMED certificate with its
date also gives a RELEASE. A year's county list leaves out a county that certified nothing.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from typing import Any, ClassVar

from equity.adapters.base import Fetched, FetchRequest, HealthReport
from equity.adapters.edoctec_webforms import form_state
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import USER_AGENT, PoliteClient
from equity.adapters.liens import LienAdapter, LienConfig, us_date
from equity.adapters.rows import canonical_json
from equity.geo import county_by_fips

URL = "https://www.wvsao.gov/CountyCollections/"
F = "ctl00$FixedWidthContent$"
COUNTIES = 55
MIN_INTERVAL_S = 2.5

CONFIG = LienConfig({
    "source_id": "wv.sao.certified_lands",
    "state": "WV",
    "county_fips": "54",
    "api": "csv",
    "url": URL,
    "date_field": "tax_year",
    "year_dates": ["tax_year"],
    "uid": ["county", "certificate"],
    "doc_type": "TAX_LIEN_STATE",
    "doc_type_raw": {"field": "kind"},
    "released_on": "redeemed_on",
    "county_name_field": "county",
    "tax_sale_events": [
        {"stage": "redeemed", "date": "redeemed_on", "tax_year": "tax_year",
         "certificate": "certificate", "status": "status"},
        {"stage": "deed_issued", "date": "deeded_on", "tax_year": "tax_year",
         "certificate": "certificate", "status": "status"},
    ],
    "parties": [
        {"role": "debtor", "name": "taxpayer1"},
        {"role": "debtor", "name": "taxpayer2"},
        {"role": "creditor", "const": "West Virginia State Auditor", "person_names": False},
        {"role": "other", "name": "buyer"},
    ],
    "extra_pii": ["desc1", "desc2", "desc3", "desc4"],
    "terms": {
        "url": "https://www.wvsao.gov/Legal/TermsOfUse.aspx",
        "summary": (
            "West Virginia State Auditor's Office, Land/County Collections, 'Certified to State' "
            "search: public, no login, token, CAPTCHA or fee. Terms of "
            "Use / Privacy Statement (read 2026-12-23): 'intended to allow the public convenient "
            "access to public information', no warranty; no automated-access, copying or reuse "
            "clause. www.wvsao.gov/robots.txt answers the site's HTML error page with status 200 "
            "(no rules)."
        ),
        "checked_on": "2026-12-23",
        "robots_checked_on": "2026-12-23",
        "cost_model": "free",
    },
})  # fmt: skip

_ROW = re.compile(r"<tr[^>]*>(?:(?!</tr>).)*?_lblTaxpayer1_\d+\".*?</tr>", re.S)
_SPAN = re.compile(r'<span id="FixedWidthContent_gvCTSSearchResults_(\w+?)_\d+">(.*?)</span>', re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_COUNTY = re.compile(r'<div class="fw-bold">([^<]*)</div>')
_TAG = re.compile(r"<[^>]+>")
_SELECT = r'<select[^>]*id="FixedWidthContent_{}"[^>]*>(.*?)</select>'
_OPTION = re.compile(r'<option[^>]*value="([^"]*)"[^>]*>([^<]*)')


class SiteChanged(RuntimeError):
    """The site answered something other than the page the adapter knows."""


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).split())


def options(page: str, name: str) -> list[tuple[str, str]]:
    """(value, label) of a drop-down's options; none when the page has no such list."""
    m = re.search(_SELECT.format(name), page, re.S)
    return [(v, _text(t)) for v, t in _OPTION.findall(m.group(1))] if m else []


def post_state(page: str) -> dict[str, str]:
    """The form's fields without its drop-downs that have no options."""
    empty = {m.group(1) for m in re.finditer(r'<select[^>]*name="([^"]+)"[^>]*>\s*</select>', page)}
    return {k: v for k, v in form_state(page).items() if k not in empty}


def table_rows(page: str, tax_year: int) -> list[dict[str, str | None]]:
    """One dict per certificate in the search's table."""
    out: list[dict[str, str | None]] = []
    for block in _ROW.findall(page):
        span = {k: _text(v) for k, v in _SPAN.findall(block)}
        cells = [_text(c) for c in _CELL.findall(block)]
        county = _COUNTY.search(block)
        if county is None or len(cells) != 8:
            raise SiteChanged(f"wv.sao.certified_lands: {len(cells)} cells in a table row")
        status = span.get("lblAOStatus", "")
        when = us_date(span.get("lblAOSDate"))
        out.append({
            "county": _text(county.group(1)).title(), "tax_year": str(tax_year),
            "certificate": span.get("lbCertNum") or None, "ticket": cells[1] or None,
            "taxpayer1": span.get("lblTaxpayer1") or None,
            "taxpayer2": span.get("lblTaxpayer2") or None,
            **{f"desc{i}": span.get(f"lblDesc{i}") or None for i in range(1, 5)},
            "buyer": cells[4] or None, "status": status or None, "status_on": when,
            "kind": f"Certified to the State Auditor for delinquent taxes: {status or 'NONE'}",
            "redeemed_on": when if status == "REDEEMED" else None,
            "deeded_on": when if status == "DEEDED" else None,
        })  # fmt: skip
    return out


class WvCertifiedLands(LienAdapter):
    config: ClassVar[LienConfig] = CONFIG
    source_id = "wv.sao.certified_lands"
    pii_fields: ClassVar[tuple[str, ...]] = CONFIG.pii_fields

    def __init__(self, client: PoliteClient | None = None) -> None:
        self._own = client is None
        super().__init__(client or self._new_client())
        self._years: dict[str, str] = {}  # tax year -> the form with its county list

    @staticmethod
    def _new_client() -> PoliteClient:
        jar = CookieTransport()
        return PoliteClient(min_interval_s=MIN_INTERVAL_S, user_agent=USER_AGENT, timeout_s=180.0,
                            transport=jar.get, post_transport=jar.post)  # fmt: skip

    def _page(self, content: bytes, status: int) -> str:
        page = content.decode("utf-8", "replace")
        if status != 200 or "Error Processing Page" in page:
            raise SiteChanged(f"{self.source_id}: HTTP {status}, the site's error page")
        return page

    def _home(self) -> str:
        r = self.client.get(URL)
        return self._page(r.content, r.status)

    def _post(self, page: str, fields: Mapping[str, str], target: str = "") -> bytes:
        state = {**post_state(page), "__EVENTTARGET": F + target if target else "",
                 "__EVENTARGUMENT": "", **{F + k: v for k, v in fields.items()}}  # fmt: skip
        r = self.client.post_form(URL, state)
        if not r.content.startswith(b"%PDF"):
            self._page(r.content, r.status)
        return r.content

    def _post_page(self, page: str, fields: Mapping[str, str], target: str = "") -> str:
        return self._post(page, fields, target).decode("utf-8", "replace")

    def tax_years(self) -> list[int]:
        years = [int(v) for v, _ in options(self._home(), "YearDD") if v.isdigit()]
        if not years:
            raise SiteChanged(f"{self.source_id}: no tax year on {URL}")
        return sorted(years)

    def partitions(self) -> Iterator[dict[str, str]]:
        for year in self.tax_years():
            for n in range(1, COUNTIES + 1):
                yield {"tax_year": str(year), "county": str(n)}

    def _year_page(self, year: str) -> str:
        if year not in self._years:
            page = self._post_page(self._home(), {"YearDD": year}, "YearDD")
            if len(options(page, "CountyDD")) < COUNTIES // 2:
                raise SiteChanged(f"{self.source_id}: county list for {year} not as expected")
            self._years[year] = page
        return self._years[year]

    def _rows(self, year: str, county: str) -> list[dict[str, Any]]:
        name = county_by_fips("WV", f"{2 * int(county) - 1:03d}").name.removesuffix(" County")
        form = self._year_page(year)
        codes = {label.upper(): v for v, label in options(form, "CountyDD")}
        if name.upper() not in codes:
            return []  # nothing certified that year
        fields = {"YearDD": year, "CountyDD": codes[name.upper()], "SearchBTN": "Search"}
        rows: list[dict[str, Any]] = list(table_rows(self._post_page(form, fields), int(year)))
        if any(str(r["county"]).upper() != name.upper() for r in rows):
            raise SiteChanged(f"{self.source_id}: rows of another county in {name}")
        rows = [{**r, "county": name} for r in rows]
        return rows

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: tax_year, county (1-55 in FIPS order, not the site's); limit (fixtures)."""
        year, county = str(request.params["tax_year"]), str(request.params["county"])
        now = datetime.now(UTC)
        try:
            rows = self._rows(year, county)
        except SiteChanged:  # an expired session: once more in a new one
            if not self._own:
                raise
            self.client = self._new_client()
            self._years = {}
            rows = self._rows(year, county)
        if request.params.get("limit"):
            rows = rows[: int(request.params["limit"])]
        body = canonical_json({"url": URL, "tax_year": year, "county": county, "rows": rows})
        return Fetched(self.source_id, f"{URL}#tax_year={year}&county={county}", now, 200, body,
                       "application/json")  # fmt: skip

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            years = self.tax_years()
        except (SiteChanged, OSError) as exc:
            return HealthReport(self.source_id, False, now, str(exc))
        return HealthReport(self.source_id, True, now, f"ok: tax years {years[0]}-{years[-1]}")
