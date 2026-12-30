"""mtcounty.com "Document Search" county recorder index (Montana): one generic adapter, one
config per county (config/recorders/*.yaml with platform: mtcounty_webx).

A county's search lives at webx.mtcounty.com/bmsrdl.php?customer_id=<n> (the config's
customer_id; Lincoln County is 188): a PHP app with no login, no CAPTCHA, no disclaimer (a
copyright footer) and robots.txt 404. One partition is one recording day:

    GET  bmsrdl.php?customer_id=<n>&LDSTARTDATE=<day>&LDENDDATE=<day>&...
         &body_include=doc_search_list
         every document received that day, one row each, in one page: document number,
         document date, receipt (recording) date, document type, the grantor names, the
         grantee names (one name per line) and the legal description.
         "No records returned for this search" on an empty day.
    GET  bmsrdl.php?customer_id=<n>&doc_numb=<number>&...&body_include=doc_search_selection
         one document: book and page and "Reference from Other Document (to)", the
         numbers of the documents it acts on. Read only for types whose code has a ref
         (releases, assignments, modifications...), so most days cost one request plus a few.

The list is asked for a calendar month at a time and kept for that month's other days, so a
small county's empty days cost nothing. A month that answers no records (which is also how the
hidden cap answers), or a row dated outside it, is not trusted: its days are searched one by one.

The site answers every search, results or none, with HTTP 500: the page stops right after the
results table (the footer never renders). The adapter's transport passes such a 500 on as a 200
only when the body is a whole answer (it ends at the table's closing tag, after the table's
closing rule row or the no-records line), so any other server error is still retried and then
raised. Detail pages answer 200.

The site shows no count beyond the rows. It has a hidden cap: three months (1,339 rows) answer
in full, six months answer "No records returned". A day holds about twenty documents, so a
day's answer is far below it; cap is None. Document type codes are the site's own 10-character
abbreviations (SAT/MORT, APT/SUC/TR...); the deliver-to address and notes on the detail page are
not kept.
"""

from __future__ import annotations

import html
import re
from collections.abc import Mapping
from datetime import date, timedelta
from typing import Any, ClassVar, NoReturn
from urllib.parse import urlencode

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused, load_config
from equity.adapters.http import PoliteClient, Transport
from equity.adapters.recorder_platform import platform_configs

PLATFORM = "mtcounty_webx"

_NO_RECORDS = "No records returned for this search"
_HEADER = re.compile(r"<th[^>]*>\s*Document #\s*</th>.*?<th[^>]*>\s*Receipt Date\s*</th>", re.S)
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")
_DETAIL_FIELD = re.compile(
    r'<li class="listDetail doc"><span>([^<]*)</span>\s*<span>([^<]*)</span>'
)
_REF_TO = re.compile(r"Reference from Other Document \(to\)</span></li>\s*<li>(.*?)</li>", re.S)
_END_ROW = re.compile(r"<tr><td[^>]*><hr\s*/?></td></tr>", re.I)
_FORM = re.compile(r"<input[^>]*\bname=[\"']?LDSTARTDATE\b", re.I)
_COLUMNS = re.compile(r"<th\b", re.I)
_DIGITS = re.compile(r"\b(\d{3,})\b")


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def _lines(fragment: str) -> list[str]:
    """A cell's names or legal lines: one per line (the list) or per <br> (the detail)."""
    raw = re.sub(r"<br\s*/?>", "\n", fragment, flags=re.I)
    out: list[str] = []
    for line in html.unescape(_TAG.sub(" ", raw)).replace("\xa0", " ").split("\n"):
        line = " ".join(line.split())
        if line and line not in out:
            out.append(line)
    return out


def is_answer(body: bytes) -> bool:
    """True when a body is a whole search answer. The site stops rendering right after the
    results table (hence its HTTP 500): a whole answer ends at that table's closing tag, after
    the table's closing rule row or the no-records line."""
    text = body.decode("utf-8", errors="replace").rstrip()
    if not text.endswith("</table>"):
        return False
    if _NO_RECORDS in text:
        return True
    return _HEADER.search(text) is not None and _END_ROW.search(text[-400:]) is not None


def answers_as_ok(transport: Transport) -> Transport:
    """Wrap a transport so the site's HTTP 500 on a whole results page reads as 200."""

    def call(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        status, body, ctype = transport(url, headers, timeout)
        if status == 500 and is_answer(body):
            return 200, body, ctype
        return status, body, ctype

    return call


def parse_day(page: str) -> list[dict[str, Any]] | None:
    """The day's rows; None when the page is not a results page."""
    if _HEADER.search(page) is None:
        return [] if _NO_RECORDS in page else None
    rows = []
    for tr in _ROW.findall(page):
        cells = _CELL.findall(tr)
        if len(cells) < 7:
            continue
        number = _text(cells[0])
        if not number.isdigit():
            continue
        month, day, year = _text(cells[2]).split("-")
        rows.append({
            "number": number,
            "filed": f"{month}/{day}/{year}",
            "code": _text(cells[3]).upper(),
            "grantors": _lines(cells[4]),
            "grantees": _lines(cells[5]),
            "legal": _lines(cells[6]),
        })  # fmt: skip
    return rows


def not_results(page: str, what: str) -> NoReturn:
    """Refuse a page parse_day cannot read. One raise per kind of page: a build's public log shows
    the line that failed, never its message."""
    if not page.strip():
        raise SearchRefused(f"{what}: it is empty")
    if _FORM.search(page):
        raise SearchRefused(f"{what}: it is the search form")
    if _COLUMNS.search(page):
        raise SearchRefused(f"{what}: it is a table with other columns")
    raise SearchRefused(f"{what}: it is {len(page)} characters of something else")


def parse_detail(page: str) -> dict[str, Any] | None:
    """One document's number, book, page and the documents it cites; None when the page is not
    a detail page."""
    fields = {k.strip(): " ".join(v.split()) for k, v in _DETAIL_FIELD.findall(page)}
    if not fields.get("Document #"):
        return None
    ref = _REF_TO.search(page)
    return {
        "number": fields["Document #"],
        "book": fields.get("Book") or None,
        "page": fields.get("Page") or None,
        "refs": _DIGITS.findall(_text(ref.group(1))) if ref else [],
    }


class MtcountyWebx(DayIndexAdapter):
    """Base class: mtcounty_webx_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM
    # The county's account on the shared host (the config's customer_id).
    customer_id: ClassVar[str] = ""
    # The last month searched: its first day, and its rows by the site's date (None: not usable).
    _month: tuple[date, dict[str, list[dict[str, Any]]] | None] | None = None

    def __init__(self, client: PoliteClient | None = None) -> None:
        super().__init__(client)
        if self._transport is not None:
            self.client.transport = answers_as_ok(self._transport.get)

    @property
    def search_url(self) -> str:
        return f"{self.config.base_url}bmsrdl.php?customer_id={self.customer_id}"

    def _listed(self, first: date, last: date) -> list[dict[str, Any]]:
        """The rows of the documents received from `first` to `last`."""
        query = {"DOC_NUMB": "", "GRANTOR": "", "GRANTEE": "",
                 "LDSTARTDATE": first.strftime("%m/%d/%Y"),
                 "LDENDDATE": last.strftime("%m/%d/%Y"), "cbook": "", "cpage": "", "ctown": "",
                 "crange": "", "csection": "", "btnTaxSearch": "Search",
                 "header_text": "Doc Search List", "body_include": "doc_search_list",
                 "current_app": "doc"}  # fmt: skip
        url = self.search_url + "&" + urlencode(query)
        page = self.page(url, self.client.get(url))
        rows = parse_day(page)
        if rows is None:
            not_results(page, f"{self.source_id}: the answer to {first} is not a results page")
        return rows

    def _day_rows(self, day: date) -> list[dict[str, Any]]:
        """The day's rows, from its month's list where that can be trusted."""
        first = day.replace(day=1)
        if self._month is None or self._month[0] != first:
            last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
            by_day: dict[str, list[dict[str, Any]]] = {}
            for row in self._listed(first, last):
                by_day.setdefault(row["filed"], []).append(row)
            inside = {f"{first:%m}/{n:02d}/{first:%Y}" for n in range(1, last.day + 1)}
            self._month = (first, by_day if by_day and set(by_day) <= inside else None)
        found = self._month[1]
        return self._listed(day, day) if found is None else found.get(f"{day:%m/%d/%Y}", [])

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        base = self.search_url
        rows = self._day_rows(day)
        docs = []
        for row in rows:
            code = row["code"]
            if code in self.config.excluded:
                continue
            doc = {**row, "book": None, "page": None, "refs": []}
            spec = self.config.codes.get(code)
            if spec is not None and spec.ref is not None:
                durl = base + "&" + urlencode({
                    "doc_numb": row["number"], "gcity": "", "header_text": "Detail",
                    "body_include": "doc_search_selection", "current_app": "doc",
                    "func": "webdoc2"})  # fmt: skip
                detail = parse_detail(self.page(durl, self.client.get(durl)))
                if detail is None or detail["number"] != row["number"]:
                    raise SearchRefused(f"{self.source_id}: no detail page for {row['number']}")
                doc.update(book=detail["book"], page=detail["page"], refs=detail["refs"])
            docs.append(doc)
        return DaySearch(total=len(rows), unit="documents", read=len(rows), cap=None, pages=1,
                         docs=docs)  # fmt: skip


def mtcounty_webx_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: mtcounty_webx."""
    out = []
    for d in platform_configs(PLATFORM):
        cfg = load_config(d)
        customer = str(d.get("customer_id", ""))
        if not customer.isdigit():
            raise ValueError(f"config/recorders/{cfg.source_id}.yaml: customer_id must be digits")
        name = "MtcountyWebx_" + cfg.source_id.replace(".", "_")
        attrs = {"source_id": cfg.source_id, "config": cfg, "customer_id": customer}
        out.append(type(name, (MtcountyWebx,), attrs))
    return tuple(out)
