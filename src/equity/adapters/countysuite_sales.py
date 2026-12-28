"""Sheriff's real estate sale lists on Teleosoft's CountySuite Sheriff 'Sale Listing' page, one
source per Pennsylvania county (`SITES`).

The page needs no login and shows no CAPTCHA. It offers every sale day the office has set, past
and to come, and loads one day's table at a time:
    GET <root>                                                 the page, with its sale days
    POST <root>PropertySales/SalesForCategory  a further sale category's days (Monroe has three:
                                               mortgage, money judgment and timeshare sales)
    GET <root>PropertySales/SaleListingDetails?id=<sale id>    the day's table
Each row is a property up for sale under a judgment: the court docket number (with the sheriff's
own sale or writ number after it in some), 'PLAINTIFF vs. DEFENDANT', the plaintiff's attorney, the
address and municipality with the parcel id ('UPI#:'), the judgment amount and the status
(Active, Active (P), Postponed or Cancelled with its date). A past day also shows a balance due,
always 0.00, which is not read.

A postponed sale has a row on each of its days, so one partition is the whole site and rows are
grouped by docket: one EXECUTION instrument per docket, dated by its first sale day in the
window, naming every parcel, with the judgment and status of its latest day. Each docket is also a
forced_sale. The page does not say which lien is foreclosed, so sale_type is other, and it never
says 'sold': a row still Active on a day that has passed is kept as 'Active, sale day passed'
(status unknown). Sale days before first_day are left out.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any, ClassVar

from equity.adapters.base import Fetched, FetchRequest, HealthReport
from equity.adapters.http import PoliteClient
from equity.adapters.liens import LienAdapter, LienConfig, us_date
from equity.adapters.rows import canonical_json
from equity.adapters.sale_listings import first_date

FIRST_DAY = "2016-12-11"
MIN_INTERVAL_S = 2.5
CIVICPLUS = ("The county website's Copyright Notices page (read 2026-12-23) holds only 'All rights "
             "reserved' notices")  # fmt: skip
AZURE = "https://portal.{}.pa.countysuite-azuregov.us/sheriff.salelisting/"
# parcel: what one parcel id looks like on the site; other text in the UPI# line names no parcel.
SITES: dict[str, dict[str, str]] = {
    "centre": {
        "fips": "42027",
        "root": "https://civil.centrecountypa.gov/Sheriff.Salelisting/",
        "parcel": r"\d{2}-\d{1,3}[A-Z-]?,?-?\d{1,3}[A-Z-]?(?:[,-]\d{4}-?)?",
        "terms_url": "https://www.centrecountypa.gov/copyright",
        "terms": f"{CIVICPLUS}; the sale page links no terms of its own.",
    },
    "cumberland": {
        "fips": "42041",
        "root": "https://sheriff.cumberlandcountypa.gov/Sheriff.SaleListing/",
        "parcel": "",  # printed on 1 row in 60, in another numbering than pa.cumberland.parcels
        "terms_url": "https://www.cumberlandcountypa.gov/copyright",
        "terms": f"{CIVICPLUS}, and its privacy page nothing on use of the data.",
    },
    "dauphin": {
        "fips": "42043",
        "root": "https://sheriffportal.dauphinc.org/SaleListing/",
        "parcel": r"\d{2}-\d{3}-\d{3}",
        "terms_url": "https://www.dauphincounty.gov/website-policies",
        "terms": "The county's Website Policies page (read 2026-12-23) lists privacy, HIPAA, ADA "
                 "and SMS policies only, no terms of use; the sale page links no terms.",
    },
    "franklin": {
        "fips": "42055",
        "root": "https://sheriffportal.franklincountypa.gov/Sheriff.SaleListing/",
        "parcel": r"\d{2}-[0-9A-Z]{4,5}[.A-Z-]*-\d{3}[.A-Z]{1,2}-[0-9A-Z]{6}",
        "terms_url": "https://www.franklincountypa.gov/",
        "terms": "No terms of use found on the county website (footer read 2026-12-23: open "
                 "records, social media, HIPAA and grievance policies) or on the sale page.",
    },
    "lancaster": {
        "fips": "42071",
        "root": AZURE.format("lancaster"),
        "parcel": r"\d{3}-\d{5}-\d-\d{4}",
        "terms_url": "https://co.lancaster.pa.us/disclaimer",
        "terms": "The county's Disclaimer page (read 2026-12-23) holds only 'All rights reserved' "
                 "notices; the sale page links no terms of its own.",
    },
    "lebanon": {
        "fips": "42075",
        "root": AZURE.format("lebanon"),
        "parcel": r"\d{2}-\d{7}-\d{6}-\d{4}",
        "terms_url": "https://www.lebanoncountypa.gov/",
        "terms": "No terms of use found on the county website (footer and robots.txt read "
                 "2026-12-23) or on the sale page.",
    },
    "monroe": {
        "fips": "42089",
        "root": AZURE.format("monroe"),
        "parcel": r"\d{2}\.[0-9A-Z]+(?:\.[0-9A-Z]+)*(?:-[0-9]+)*",
        "terms_url": "https://monroecountypa.gov/",
        "terms": "No terms of use found on the county website (links read 2026-12-23) or on the "
                 "sale page.",
    },
    "perry": {
        "fips": "42099",
        "root": AZURE.format("perry"),
        "parcel": r"\d{3},\d{3}\.\d{2}-\d{3}\.\d{3}",
        "terms_url": "https://perryco.org/",
        "terms": "No terms of use found on the county website (footer and robots.txt read "
                 "2026-12-23) or on the sale page.",
    },
    "york": {
        "fips": "42133",
        "root": "https://attorneyportal.yorkcountypa.gov/Sheriff.SaleListing/",
        "parcel": "",  # none printed
        "terms_url": "https://www.yorkcountypa.gov/copyright",
        "terms": f"{CIVICPLUS}, and its privacy page nothing on use of the data.",
    },
}  # fmt: skip
STATUS = {"^Cancelled": "cancelled", "^Postponed": "postponed", "passed$": "unknown",
          "^Active": "scheduled"}  # fmt: skip

_CATEGORY = re.compile(r'<option[^>]*value="(\d+)"[^>]*>\s*Real Estate Sale[^<]*')
_SALE = re.compile(
    r'<option[^>]*value="(\d+)"[^>]*>\s*[A-Z][a-z]+day, ([A-Z][a-z]+ \d{1,2}, \d{4})'
)
_ROW = re.compile(r"<tr[^>]*>\s*<td.*?</tr>", re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_BR = re.compile(r"<br\s*/?>")
_TAG = re.compile(r"<[^>]+>")
_CITY = re.compile(r"^(?P<city>.*?),\s*(?P<state>[A-Z]{2})\b\s*(?:(?P<zip>\d{5}(?:-\d{4})?)\S*)?$")
_POSTER = re.compile(r"/PropertySales/Poster/(\d+)")
# A defendant text these words appear in is one description, not a list of people.
_CENTRE_OLD = re.compile(r"(\d{2})-(\d{1,3})([A-Z]?)-(\d{1,3})([A-Z]?)(?:-(\d{4}))?-?")
_DOCKET = re.compile(r"^(?P<docket>.*?)\s*(?:\(|\bWRIT\b|$)", re.I)
_NOT_A_LIST = re.compile(
    r"\b(?:HEIRS?|ESTATE|DECEASED|CAPACITY|SOLELY|UNKNOWN|EXECUT\w+|ADMINISTRAT\w+|TRUST\w*|"
    r"LLC|INC|LP|LLP|CORP\w*|COMPANY|BANK|CHURCH|ASSOCIAT\w+|PARTNER\w*|UNITED STATES)\b",
    re.I,
)


class SiteChanged(RuntimeError):
    """The site answered something other than the page the adapter knows."""


def _lines(cell: str) -> list[str]:
    texts = (" ".join(html.unescape(_TAG.sub(" ", x)).split()) for x in _BR.split(cell))
    return [t for t in texts if t]


def sale_days(page: str) -> list[tuple[str, str]]:
    """(sale id, ISO date) of every sale day in the page's list, oldest first."""
    days = ((sid, first_date(text)) for sid, text in _SALE.findall(page))
    return sorted(((sid, d) for sid, d in days if d), key=lambda x: (x[1], int(x[0])))


def category_days(body: bytes) -> list[tuple[str, str]]:
    """(sale id, ISO date) of a sale category's days, from the page's own JSON."""
    out: list[tuple[str, str]] = []
    for item in json.loads(body):
        day = first_date(str(item["SaleDisplayName"]))
        if day:
            out.append((str(item["SaleId"]), day))
    return out


def parcel_key(county: str, printed: str) -> str:
    """The id as the county's parcel layer writes it."""
    if county == "lancaster":  # '250-54047-0-0000' -> '2505404700000'
        return printed.replace("-", "")
    old = _CENTRE_OLD.fullmatch(printed) if county == "centre" else None
    if old:  # until 2024 '07-11B-057', the layer's '07-011B,057-,0000-'
        district, map_no, map_x, lot, lot_x, unit = old.groups()
        return (f"{district}-{int(map_no):03d}{map_x or '-'},{int(lot):03d}{lot_x or '-'},"
                f"{unit or '0000'}-")  # fmt: skip
    return printed


def defendants(text: str) -> list[str]:
    """'DOE, JOHN AND DOE, JANE' -> both; a text that describes one party stays whole."""
    parts = [p.strip(" ,;") for p in re.split(r"\s+AND\s+|\s*;\s*", text, flags=re.I)]
    if _NOT_A_LIST.search(text) or any(len(p.split()) < 2 for p in parts):
        return [text]
    return parts


def table_rows(page: str, sale_date: str, today: str, county: str) -> list[dict[str, str | None]]:
    """One dict per property of a sale day's table; none when it says no listings were found."""
    parcel = SITES[county]["parcel"]
    rows = _ROW.findall(page)
    if "Case Participants" not in page or not rows:
        raise SiteChanged(f"sale of {sale_date}: no listing table")
    out: list[dict[str, str | None]] = []
    for block in rows:
        cells = [_lines(c) for c in _CELL.findall(block)]
        if len(cells) == 1:  # 'No listings were found'
            continue
        if len(cells) not in (7, 8) or not cells[0]:
            raise SiteChanged(f"sale of {sale_date}: a row of {len(cells)} cells")
        case, parties, attorney, address, judgment, status = (*cells[:5], cells[-2])
        vs = parties.index("vs.") if "vs." in parties else len(parties)
        where = next((i for i, x in enumerate(address) if _CITY.match(x)), None)
        place = _CITY.match(address[where]) if where is not None else None
        upi = next((x.removeprefix("UPI#:") for x in address if x.startswith("UPI#:")), "")
        printed = (x.strip() for x in re.split(r"[;&/]|\bAND\b", upi))
        ids = [parcel_key(county, p) for p in printed if parcel and re.fullmatch(parcel, p)]
        docket = _DOCKET.match(case[0])
        number = " ".join(case).removeprefix(docket["docket"] if docket else "").strip(" ()")
        town = next((x for x in address[(where or 0) + 1 :] if not x.startswith("UPI#:")), None)
        street = [x for x in address[:where] if x != town]  # Cumberland prints the town twice
        state = status[0] if status else ""
        if state.startswith("Active") and sale_date < today:
            state = "Active, sale day passed"
        poster = _POSTER.search(block)
        out.append({
            "docket": docket["docket"] if docket else case[0],
            "sale_number": number or None,
            "sale_date": sale_date, "status": state or None,
            "status_on": us_date(status[1].strip("()")) if len(status) > 1 else None,
            "kind": f"Sheriff's sale list: {state or 'no status'}",
            "plaintiff": " ".join(parties[:vs]) or None,
            "defendants": " | ".join(defendants(" ".join(parties[vs + 1:]))) or None,
            "attorney": attorney[0] if attorney else None,
            "street": ", ".join(street) or None,
            "city": place["city"] if place else None,
            "zip": place["zip"] if place else None,
            "municipality": town,
            "upi": upi.strip() or None, "parcels": " | ".join(ids) or None,
            "judgment": judgment[0] if judgment else None,
            "poster": poster.group(1) if poster else None,
        })  # fmt: skip
    return out


def carry_judgment(rows: list[dict[str, str | None]]) -> None:
    """Fill a docket's blank judgment from its nearest other row: a day's list can print none, or
    print it on the first of the docket's parcels only."""
    seen: dict[str, str] = {}
    for run in (rows, reversed(rows)):  # rows run from the oldest sale day to the newest
        for r in run:
            docket = str(r["docket"])
            if r["judgment"] in (None, "$0.00"):
                r["judgment"] = seen.get(docket)
            else:
                seen[docket] = str(r["judgment"])


def _config(county: str) -> LienConfig:
    site = SITES[county]
    name = county.title()
    return LienConfig({
        "source_id": f"pa.{county}.sheriff_sales",
        "state": "PA",
        "county_fips": site["fips"],
        "api": "csv",
        "url": site["root"],
        "date_field": "sale_date",
        "latest_first": "sale_date",
        "single_partition": True,
        "uid": "docket",
        "doc_type": "EXECUTION",
        "doc_type_raw": {"field": "kind"},
        "amount": "judgment",
        "forced_sale": {
            "sale_type": "other", "date": "sale_date",
            "status": {"field": "status", "latest": True, "map": STATUS,
                       "default": "scheduled", "unmatched": "unknown"},
        },
        "parties": [
            {"role": "debtor", "name": "defendants", "split": " | ",
             "address": {"line1": "street", "city": "city", "state_const": "PA", "zip": "zip"}},
            {"role": "creditor", "name": "plaintiff"},
        ],
        "parcel": {"kind": "pin", "field": "parcels", "split": " | ", "county_fips": site["fips"]},
        "extra_pii": ["attorney", "street"],
        "terms": {
            "url": site["terms_url"],
            "summary": (
                f"{name} County PA Sheriff's sale list (CountySuite Sheriff, Teleosoft), public, "
                f"no login, token, CAPTCHA or fee. {site['terms']} No automated-access, copying "
                "or reuse clause found. The host's robots.txt answers 404 (no rules)."
            ),
            "checked_on": "2026-12-23",
            "robots_checked_on": "2026-12-23",
            "cost_model": "free",
        },
    })  # fmt: skip


class CountySuiteSales(LienAdapter):
    county: ClassVar[str]

    def __init__(self, client: PoliteClient | None = None) -> None:
        super().__init__(client or PoliteClient(min_interval_s=MIN_INTERVAL_S, timeout_s=120.0))
        self.site = SITES[self.county]

    def _get(self, url: str) -> str:
        r = self.client.get(url)
        if r.status != 200:
            raise SiteChanged(f"{self.source_id}: HTTP {r.status}")
        return r.content.decode("utf-8", "replace")

    def _days(self) -> list[tuple[str, str]]:
        page = self._get(self.site["root"])
        days = set(sale_days(page))
        for category in _CATEGORY.findall(page)[1:]:  # the page itself lists the first one's
            r = self.client.post_form(self.site["root"] + "PropertySales/SalesForCategory",
                                      {"id": category})  # fmt: skip
            if r.status != 200:
                raise SiteChanged(f"{self.source_id}: HTTP {r.status}")
            days.update(category_days(r.content))
        days = {d for d in days if d[1] >= FIRST_DAY}
        if not days:
            raise SiteChanged(f"{self.source_id}: no sale day on the page")
        return sorted(days, key=lambda x: (x[1], int(x[0])))

    def partitions(self) -> Iterator[dict[str, str]]:
        yield {"sales": "all"}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: sale (one sale id) and limit (rows), both for fixtures."""
        now = datetime.now(UTC)
        today, only = now.date().isoformat(), request.params.get("sale")
        rows: list[dict[str, str | None]] = []
        for sid, day in self._days():
            if only and sid != str(only):
                continue
            url = (f"{self.site['root']}PropertySales/SaleListingDetails?activeOnly=false"
                   f"&crierSort=true&id={sid}&searchAllSales=false&searchText=")  # fmt: skip
            rows += table_rows(self._get(url), day, today, self.county)
        carry_judgment(rows)
        if request.params.get("limit"):
            rows = rows[: int(request.params["limit"])]
        body = canonical_json({"url": self.site["root"], "rows": rows})
        return Fetched(self.source_id, self.site["root"], now, 200, body, "application/json")

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            days = self._days()
        except (SiteChanged, OSError) as exc:
            return HealthReport(self.source_id, False, now, str(exc))
        return HealthReport(self.source_id, True, now, f"ok: {len(days)} sale days")


def countysuite_sale_adapters() -> tuple[type[LienAdapter], ...]:
    """One adapter class per county in SITES."""
    out: list[type[LienAdapter]] = []
    for county in SITES:
        cfg: Any = _config(county)
        attrs = {"source_id": cfg["source_id"], "config": cfg, "county": county,
                 "pii_fields": cfg.pii_fields}  # fmt: skip
        out.append(type(f"CountySuiteSales_{county}", (CountySuiteSales,), attrs))
    return tuple(out)
