"""Butler County PA Tax Claim Bureau lists: the upset tax sale, judicial tax sales with their
results, the repository and the excess funds held after a sale. Four sources off one page.

Each list is a PDF linked on the county's Tax Claim Bureau page, printed from a word processor or
spreadsheet: a map number comes in pieces ('010', '-', '3F55', '-', 'A20A', '-', '0000') and a
judicial row wraps over up to three lines, with its sale number on the first line in some lists and
on the last in others. A cell belongs to the column whose heading it stands under.

pa.butler.upset_sale: one row per property listed for the yearly upset sale (72 P.S. 5860.601):
owner, map number, description, location and the upset price, which is the taxes and costs due.
The list is the one offered; it does not say what sold.

pa.butler.judicial_sales: every judicial sale list the page keeps that has text (72 P.S.
5860.610), with the price each property was offered at and, when it sold, its price and buyer. A
row with no sold price was offered and not sold, or taken off the sale: the list does not say
which. The lists of April and October 2025 are scans and are not read.

pa.butler.repository_list: properties left after both sales, with the date and price of each.
The prices are not the tax owed, so no amount is loaded.

pa.butler.tax_sale_surplus: money left over from tax sales and still held for the former owner.
No doc type holds money owed back to an owner, so each row is OTHER.
"""

from __future__ import annotations

import html
import re
import urllib.parse
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from equity.adapters.berks_deeds import BerksFiles, SiteChanged
from equity.adapters.http import PoliteClient
from equity.adapters.liens import LienConfig, text_date, us_short_date
from equity.adapters.pdf_lists import pdf_lines
from equity.adapters.pdf_table import Text

HOST = "https://www.butlercountypa.gov"
PAGE = f"{HOST}/356/Tax-Claim-Bureau"

GAP = 1.0  # points: a wider gap between two runs is a space

_PIN = re.compile(r"\d{3}-[A-Z0-9]+-[A-Z0-9]+-[A-Z0-9]{4}")
_MONEY = re.compile(r"\$?((?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2})")
_MONTH_DATE = re.compile(r"([A-Z]+?)(\d{1,2}),?(20\d\d)", re.I)
_SHORT_DATE = re.compile(r"\d{1,2}/\d{1,2}/\d{2,4}")
_STREET = re.compile(
    r"\d+[A-Z]? (?!ACS?\b|LOTS?\b)[A-Z0-9].*|.* (?:RD|ST|AVE|DR|LN|WAY|HWY|CT|BLVD)"
)
_HEADING = re.compile(r"(?:APPROX\.?|JUDICIAL|SALE|SOLD|PRICE|\s)+", re.I)
_UPDATED = re.compile(r"Up(?:dated.*)?", re.I)
_SCANS = re.compile(r"04032025|October-1-2025", re.I)


def _day(text: str) -> str:
    value = us_short_date(text, datetime.now(UTC).date()) or text_date(text)
    if not value:
        raise SiteChanged(f"not a date: {text!r}")
    return str(value)


def _joined(runs: Sequence[Text]) -> str:
    return " ".join("".join(t.text for t in runs).split())


def _words(runs: Sequence[Text]) -> str:
    return " ".join(" ".join(t.text for t in runs).split())


def _cell(runs: Sequence[Text]) -> str:
    """A wrapped cell: two pieces of a line join with a space when there is a gap between them,
    its lines always do."""
    lines: dict[float, list[Text]] = {}
    for t in runs:
        lines.setdefault(round(t.y), []).append(t)
    out: list[str] = []
    for _, line in sorted(lines.items(), reverse=True):
        text, end = "", None
        for t in line:
            text += (" " if end is not None and t.x - end > GAP else "") + t.text
            end = t.end
        out.append(text)
    return " ".join(" ".join(out).split())


def _revised(lines: list[tuple[int, list[Text]]]) -> str:
    for _, runs in reversed(lines):
        if (m := re.search(r"Revised ?(\d+/\d+/\d+)", _joined(runs), re.I)) is not None:
            return _day(m[1])
    raise SiteChanged("no revision date")


def upset_rows(pdf: bytes, url: str) -> list[dict[str, str]]:
    lines = pdf_lines(pdf)
    text = " ".join(_joined(runs) for _, runs in lines)
    sale = re.search(r"commence on \w+, (\w+ \d{1,2}, 20\d\d)", text)
    if sale is None:
        raise SiteChanged(f"{url}: no sale date")
    rows: list[dict[str, str]] = []
    priced = 0
    for _, runs in lines:
        price = _MONEY.fullmatch(runs[-1].text.strip())
        priced += price is not None
        first = next((i for i, t in enumerate(runs) if re.fullmatch(r"\d{3} ?", t.text)), None)
        if price is None or not first:
            continue
        last = next((i for i in range(first, len(runs)) if _PIN.fullmatch(_pin(runs[first:i + 1]))
                     ), None)  # fmt: skip
        if last is None:
            continue
        rest = [" ".join(t.text.split()) for t in runs[last + 1 : -1]]
        street = rest.pop() if rest and _STREET.fullmatch(rest[-1]) else ""
        rows.append({
            "map_number": _pin(runs[first : last + 1]),
            "owner": _words(runs[:first]),
            "property_desc": " ".join(r for r in rest if r),
            "situs": street,
            "upset_price": price[1],
            "sale_date": _day(sale[1]),
            "revised_on": _revised(lines),
        })  # fmt: skip
    if not rows or len(rows) != priced:
        raise SiteChanged(f"{url}: {priced} prices printed, {len(rows)} rows read")
    return rows


def _pin(runs: Sequence[Text]) -> str:
    return "".join("".join(t.text.split()) for t in runs)


def _cuts(header: list[Text]) -> list[float]:
    """Where each column of a judicial list starts: map number, name, description, price asked,
    price sold, buyer. Prices and buyers are centered, so theirs start left of the heading."""
    want = [("M", 6.0), ("N", 10.0), ("D", 6.0), ("AP", 10.0), ("SP", 10.0), ("B", 22.0)]
    out: list[float] = []
    for t in header[1:]:
        if len(out) < len(want) and t.text.strip()[:1].upper() in tuple(want[len(out)][0]):
            out.append(t.x - want[len(out)][1])
    if len(out) != len(want):
        raise SiteChanged(f"judicial list headings read: {len(out)} of {len(want)}")
    return out


def judicial_rows(pdf: bytes, url: str) -> list[dict[str, str]]:
    lines = pdf_lines(pdf, advance=True)
    title = "".join("".join(_joined(runs).split()) for _, runs in lines[:3])
    sale = _MONTH_DATE.search(re.sub(r"^.*?SALE\W*", "", title, flags=re.I))
    at = next((i for i, (_, r) in enumerate(lines) if r[0].text.strip().startswith("MSD")), None)
    if sale is None or at is None:
        raise SiteChanged(f"{url}: no sale date or headings")
    cuts = _cuts(lines[at][1])
    body = [(p, r) for p, r in lines[at + 1 :]
            if not _HEADING.fullmatch(_joined(r))
            and not _UPDATED.fullmatch(_joined(r))]  # fmt: skip
    anchors = [i for i, (_, r) in enumerate(body)
               if re.match(r"20\d\d-\d+", _pin([t for t in r if t.x < cuts[0]]))]  # fmt: skip
    cells: dict[int, list[list[Text]]] = {i: [[] for _ in range(7)] for i in anchors}
    first_line = bool(body) and 0 in cells  # the sale number is on its row's first line
    for i, (_, runs) in enumerate(body):
        near = [a for a in anchors if (a <= i if first_line else a >= i)]
        if not near:
            raise SiteChanged(f"{url}: a line outside every row")
        row = near[-1] if first_line else near[0]
        for t in runs:
            cells[row][sum(t.x >= c for c in cuts)].append(t)
    out: list[dict[str, str]] = []
    for i in anchors:
        number, pin, name, desc, asked, sold, buyer = cells[i]
        ask = _MONEY.fullmatch(_pin(asked).rstrip("-"))
        # A long buyer's name starts left of its heading, in the price's column: read them as one.
        outcome = _cell([*sold, *buyer])
        got = re.search(r"\$? ?((?:\d{1,3}(?:, ?\d{3})+|\d+) ?\.\d{2})", outcome)
        buyer_name = (
            " ".join(f"{outcome[: got.start()]} {outcome[got.end() :]}".split()) if got else ""
        )
        case = re.match(r"20\d\d-\d+", _pin([t for t in body[i][1] if t.x < cuts[0]]))
        # One 2024 row prints its last part as '000'.
        lot = re.sub(r"(-[A-Z0-9]+-[A-Z0-9]+-)000$", r"\g<1>0000", _pin(pin))
        if case is None or not _PIN.fullmatch(lot) or ask is None:
            raise SiteChanged(f"{url}: row {_pin(number)[:10]} has no map number or price")
        result = "sold" if got else "not sold"
        out.append({
            "sale_number": case[0],
            "map_number": lot,
            "owner": _cell(name),
            "property_desc": _cell(desc),
            "approx_price": ask[1],
            "sold_price": "".join(got[1].split()) if got else "",
            "buyer": buyer_name,
            "note": "" if got else outcome.strip(" -"),
            "sale_date": _day(f"{sale[1]} {sale[2]}, {sale[3]}"),
            "result": f"Butler County judicial tax sale, {result}",
        })  # fmt: skip
    if not out:
        raise SiteChanged(f"{url}: no rows")
    return out


def repository_rows(pdf: bytes, url: str) -> list[dict[str, str]]:
    lines = pdf_lines(pdf)
    rows: list[dict[str, str]] = []
    pins = 0
    for _, runs in lines:
        pin = "".join(runs[0].text.split())
        pins += re.match(r"\d{3}-", pin) is not None
        dates = [i for i, t in enumerate(runs) if _SHORT_DATE.fullmatch(t.text.strip())]
        prices = [m[1] for m in _MONEY.finditer("".join(_joined(runs).split()))]
        if not _PIN.fullmatch(pin) or not dates:
            continue
        head = runs[1 : dates[0]]
        rows.append({
            "map_number": pin,
            "owner": _words([t for t in head if t.x < 225]),
            "property_desc": _words([t for t in head if t.x >= 225]),
            "last_sale_date": _day(runs[dates[-1]].text.strip()),
            "last_sale_price": prices[-1] if prices else "",
            "revised_on": _revised(lines),
        })  # fmt: skip
    if not rows or len(rows) != pins:
        raise SiteChanged(f"{url}: {pins} map numbers printed, {len(rows)} rows read")
    return rows


def surplus_rows(pdf: bytes, url: str) -> list[dict[str, str]]:
    lines = pdf_lines(pdf)
    rows: list[dict[str, str]] = []
    kind, dated = "", 0
    for _, runs in lines:
        if (m := re.search(r"(Judicial|Upset)(?: Tax)? Sale", _joined(runs), re.I)) is not None:
            kind = m[1].lower()
        if not _SHORT_DATE.fullmatch(runs[0].text.strip()):
            continue
        dated += 1
        money = _MONEY.fullmatch(_pin(runs[3:]))
        if len(runs) < 4 or money is None or not kind:
            continue
        rows.append({
            "sale_date": _day(runs[0].text.strip()),
            "map_number": _pin(runs[1:2]),
            "owner": _words(runs[2:3]),
            "surplus_amount": money[1],
            "sale_kind": f"Butler County {kind} tax sale excess funds",
            "revised_on": _revised(lines),
        })  # fmt: skip
    if not rows or len(rows) != dated:
        raise SiteChanged(f"{url}: {dated} dated lines, {len(rows)} rows read")
    return rows


_TERMS = {
    "url": f"{HOST}/copyright",
    "summary": (
        "Butler County PA Tax Claim Bureau lists on the county website, public, no login, CAPTCHA "
        "or fee. The site's Copyright Notices page is empty, and its privacy page has no "
        "automated-access, copying or reuse clause (read 2026-12-23). robots.txt allows "
        "/DocumentCenter; its Claude groups bar only search, calendar, news and similar pages."
    ),
    "checked_on": "2026-12-23",
    "robots_checked_on": "2026-12-23",
    "cost_model": "free",
}


def _config(name: str, **own: Any) -> LienConfig:
    return LienConfig({
        "source_id": f"pa.butler.{name}",
        "state": "PA",
        "county_fips": "42019",
        "api": "csv",
        "url": PAGE,
        "single_partition": True,
        "parcel": {"kind": "pin", "field": "map_number", "county_fips": "42019"},
        "terms": _TERMS,
    } | own)  # fmt: skip


_BUREAU = {"role": "creditor", "const": "Butler County Tax Claim Bureau", "person_names": False}
_OWNER = {"role": "debtor", "name": "owner"}

UPSET = _config(
    "upset_sale",
    date_field="sale_date",
    uid=["map_number", "sale_date"],
    doc_type="TAX_LIEN_STATE",
    doc_type_raw="Butler County PA upset tax sale property",
    amount="upset_price",
    parties=[_OWNER, _BUREAU],
    property_address={"line1": "situs", "state_const": "PA", "address_row": False},
    tax_sale_events=[{"stage": "offered", "date": "sale_date", "amount": "upset_price"}],
)
JUDICIAL = _config(
    "judicial_sales",
    date_field="sale_date",
    uid=["map_number", "sale_date"],
    doc_type="TAX_LIEN_STATE",
    doc_type_raw={"field": "result"},
    consideration="sold_price",
    parties=[_OWNER, _BUREAU, {"role": "other", "name": "buyer"}],
    extra_pii=["property_desc"],
    tax_sale_events=[
        {"stage": "deed_sale", "date": "sale_date", "amount": "sold_price",
         "when": {"result": ".*, sold$"}},
        {"stage": "offered", "date": "sale_date", "amount": "approx_price",
         "when": {"result": ".*not sold$"}},
    ],
)  # fmt: skip
REPOSITORY = _config(
    "repository_list",
    date_field="revised_on",
    uid=["map_number"],
    doc_type="TAX_LIEN_STATE",
    doc_type_raw="Butler County PA tax claim repository property",
    parties=[_OWNER, _BUREAU],
    extra_pii=["property_desc"],
    tax_sale_events=[{"stage": "offered", "date": "last_sale_date", "amount": "last_sale_price"}],
)
SURPLUS = _config(
    "tax_sale_surplus",
    date_field="sale_date",
    uid=["map_number", "sale_date"],
    doc_type="OTHER",
    doc_type_raw={"field": "sale_kind"},
    amount="surplus_amount",
    surplus={"sale_type": "tax_deed", "holder": "county", "held_on": "sale_date"},
    parties=[{"role": "other", "name": "owner"}],
)


class _ButlerLists(BerksFiles):
    page = PAGE
    link = r""

    def __init__(self, client: PoliteClient | None = None) -> None:
        # robots.txt asks for 10 seconds between requests.
        super().__init__(client or PoliteClient(min_interval_s=10.0, timeout_s=120.0))

    def _links(self, page: str) -> list[str]:
        found = dict.fromkeys(
            html.unescape(u)
            for u in re.findall(r'href="(/DocumentCenter/View/\d+/[^"]*)"', page)
            if re.search(self.link, u, re.I) and not _SCANS.search(u)
        )
        return [urllib.parse.urljoin(HOST, u) for u in found]


class ButlerUpsetSale(_ButlerLists):
    source_id = str(UPSET["source_id"])
    config = UPSET
    pii_fields = UPSET.pii_fields
    link = r"/20\d\d-Upset-Tax-Sale-List"

    def _rows(self, content: bytes, url: str) -> list[dict[str, str]]:
        return upset_rows(content, url)


class ButlerJudicialSales(_ButlerLists):
    source_id = str(JUDICIAL["source_id"])
    config = JUDICIAL
    pii_fields = JUDICIAL.pii_fields
    link = r"\d-Judicial-Sale"

    def _rows(self, content: bytes, url: str) -> list[dict[str, str]]:
        return judicial_rows(content, url)


class ButlerRepositoryList(_ButlerLists):
    source_id = str(REPOSITORY["source_id"])
    config = REPOSITORY
    pii_fields = REPOSITORY.pii_fields
    link = r"/Repository-List"

    def _rows(self, content: bytes, url: str) -> list[dict[str, str]]:
        return repository_rows(content, url)


class ButlerTaxSaleSurplus(_ButlerLists):
    source_id = str(SURPLUS["source_id"])
    config = SURPLUS
    pii_fields = SURPLUS.pii_fields
    link = r"Excess-Funds-List"

    def _rows(self, content: bytes, url: str) -> list[dict[str, str]]:
        return surplus_rows(content, url)
