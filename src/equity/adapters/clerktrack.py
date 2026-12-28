"""ClerkTrack Web county clerk index (New Mexico, ASP.NET WebForms): one generic adapter, one
config per county (config/recorders/*.yaml with platform: clerktrack).

Only counties whose sign-in page has a "Public Login" button are read: the button needs no
name, password or account (Santa Fe and Curry, which want one, are out). robots.txt gives no
rules, there is no CAPTCHA, and the page's disclaimer is about accuracy. One partition is one
recording day:

    GET  login.aspx        the sign-in form
    POST login.aspx        btnPublic, user and password empty: the public session
    GET  recsearch.aspx    the search form
    POST recsearch.aspx    txtDateF = txtDateT = the day, no name, every type: page 1
    POST results.aspx      __EVENTTARGET = the page drop-down, for each further page
    GET  viewdetails.aspx  one document, only when its party cells are ambiguous (below)

The session and the search form are kept from one day to the next and opened again when the
site answers with its sign-in page.

A row is one document: number, book, page, recording date, type by name, grantors, grantees,
a remark ("$1,234.56" on some liens, loaded as the amount when it is nothing but one) and the
legal description. The site prints how many pages a day has, no count and no cap; a day with no
document answers with the search form and "No records found".

A party cell joins its names with ", ", the same mark that is inside "LAST, FIRST", in no
fixed order. split_names() reads a cell only when it can be read one way; for any other cell
the document's own page, which lists each name on its own line, is read. That page's submitter
and mailing address are never read. "INSTRUMENT #202504600" among the names is a citation of an
earlier document: it becomes a ref where the type has one, never a party. A book and page there
("BK 871 PG 904-911") is dropped from the names.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterator
from datetime import date
from typing import Any, ClassVar

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused
from equity.adapters.day_index import platform_adapters as _platform_adapters
from equity.adapters.edoctec_webforms import form_state
from equity.adapters.recorder_platform import us_date

PLATFORM = "clerktrack"
LOGIN_PAGE = "login.aspx"
SEARCH_PAGE = "recsearch.aspx"
RESULTS_PAGE = "results.aspx"
PAGER = "gvItems$ctl01$ddlPaging"
# What the search form says, in place of a results page, when the day has no document.
_EMPTY = "No records found"
# Far more than a county of this size files in a day (Otero: two pages of about 25).
MAX_PAGES = 60

_ROW = re.compile(r'<tr title="Click to view record detail\.".*?</tr>', re.S)
_CELL = re.compile(r"<td[^>]*onClick=\"window\.location[^>]*>(.*?)</td>", re.S)
_DETAIL = re.compile(r"viewdetails\.aspx\?param=.*?(?=&#39;)")
_PAGES = re.compile(r'lblPages">\s*of\s+(\d+)')
_PAGE_SELECT = re.compile(r'<select name="gvItems\$ctl01\$ddlPaging".*?</select>', re.S)
_SELECTED = re.compile(r'selected="selected" value="(\d+)"')
_TD = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_TAG = re.compile(r"<[^>]+>")
_RECORD = re.compile(r'id="lblRecord"[^>]*>\s*(\S+)\s+-')
_AMOUNT = re.compile(r"\$\s*[\d,]+(?:\.\d\d)?")
_CITED = re.compile(r"INST\w*\.?\s*(?:#|NO\.?)\s*#?\s*(\d+)", re.I)
_CITED_BOOK = re.compile(r"(?:BK|BOOK)\.?\s*\d+\s*(?:PG|PAGE)S?\.?\s*\d+(?:\s*-\s*\d+)?", re.I)
_NOTHING = frozenset({"", "N/A", "NA"})
_COLUMNS = 9

# Words that make a part of a cell an organization's name; words that leave a part unread
# (a capacity, an alias, a suffix that belongs to another part); the endings of a name that
# follow its comma.
_ORG = re.compile(
    r"\b(?:LLC|INC|CORP|CORPORATION|CO|COMPANY|LP|LLP|LTD|PC|PA|NA|N\.A|BANK|TRUST|ASSOCIATION"
    r"|ASSOC|ASSN|UNION|STATE|COUNTY|CITY|DEPT|DEPARTMENT|SERVICES?|DISTRICT|MORTGAGE|BANCORP"
    r"|FUND|FUNDING|FINANCIAL|SYSTEMS?|USA|MERS|HUD|LOANS?|HOMES|INSURANCE|NATIONAL|FEDERAL)\b"
)
_UNREAD = re.compile(
    r"\b(?:TRUSTEES?|THE|OF|AND|FOR|ESTATE|ET|AL|HEIRS|AKA|FKA|DBA|II|III)\b|[&/]|\d"
)
_ENDING = re.compile(r"(?:INC|L\.?L\.?C|N\.?A|L\.?P|L\.?L\.?P|LTD|CORP|CO|PC|PA)\.?")
_LOOSE = re.compile(
    _ENDING.pattern + r"|(?:THE|ET AL|STATE OF|CITY OF|COUNTY OF|DEPT OF|DEPARTMENT OF"
    r"|TRUSTEE|TRUST)\.?"
)
# What may follow a person's given names inside the same name.
_CAPACITY = re.compile(r" (?:II|III|TRUSTEE|ESTATE(?: OF)?|[AF]KA(?: .+)?)$")
_PERSON_PART = re.compile(r"[A-Z'\-]+(?: [A-Z'\-.]+){0,3}")


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def split_names(cell: str) -> list[str] | None:
    """The names in a party cell when it can be read only one way, else None: one name with no
    comma; organizations first, each with its ending ("ACME, LLC"), then people as one-word
    surname and given names. Checked against documents' own pages."""
    c = " ".join(cell.split()).upper()
    if c in _NOTHING:
        return []
    if "," not in c:
        return [c]
    parts = c.split(", ")
    names: list[str] = []
    people = False
    i = 0
    while i < len(parts):
        part = parts[i]
        if "," in part or _LOOSE.fullmatch(part):
            return None
        if _CITED.fullmatch(part) or _CITED_BOOK.fullmatch(part):
            names.append(part)
            i += 1
            continue
        given = parts[i + 1] if i + 1 < len(parts) else None
        ending = given is not None and _ENDING.fullmatch(given) is not None
        if ending or (_ORG.search(part) and " " in part):
            if people:  # "SMITH, A B, X CO" may be one name or two
                return None
            names.append(f"{part}, {given}" if ending else part)
            i += 2 if ending else 1
            continue
        if given is None or " " in part or _LOOSE.fullmatch(given):
            return None
        given_names = _CAPACITY.sub("", given)
        for p in (part, given_names):
            if _ORG.search(p) or _UNREAD.search(p) or not _PERSON_PART.fullmatch(p):
                return None
        names.append(f"{part}, {given}")
        people = True
        i += 2
    return names


def parse_rows(page: str) -> list[dict[str, Any]]:
    """One dict per result row; `detail` is the path of the document's own page."""
    rows = []
    for row in _ROW.findall(page):
        cells = [_text(c) for c in _CELL.findall(row)]
        link = _DETAIL.search(row)
        if len(cells) != _COLUMNS or link is None:
            raise SearchRefused(f"a result row has {len(cells)} cells, not {_COLUMNS}")
        number, book, folio, filed, code, grantors, grantees, remark, legal = cells
        amount = remark if _AMOUNT.fullmatch(remark) else None
        lines = [x for x in (legal, None if amount else remark) if x]
        rows.append({
            "number": number,
            "filed": filed,
            "code": code.upper(),
            "book": book or None,
            "page": folio or None,
            "legal": [x for x in lines if x.upper() not in _NOTHING],
            "amount": amount,
            "cells": (grantors, grantees),
            "detail": html.unescape(link.group()),
        })  # fmt: skip
    return rows


def parse_detail(page: str) -> tuple[str | None, list[str], list[str]]:
    """(document number, grantors, grantees) of a document's own page. Only the Name
    Information section is read: the page also has the submitter's name and address."""
    number = _RECORD.search(page)
    sides: dict[str, list[str]] = {"grantor": [], "grantee": []}
    side: str | None = None
    at = page.find("Name Information")
    end = page.find('id="section-2"', at)
    for td in _TD.findall(page[at:end] if 0 <= at < end else ""):
        text = _text(td)
        if "detailheader" in td:
            side = text.rstrip(":").lower().removesuffix("s")
        elif text and side in sides:
            sides[side].append(text)
    return (number.group(1) if number else None), sides["grantor"], sides["grantee"]


def _parties(names: list[str]) -> tuple[list[str], list[str]]:
    """(party names, cited document numbers). A book and page is not a party either."""
    cited = [m.group(1) for n in names if (m := _CITED.fullmatch(n))]
    kept = [n for n in names if n.upper() not in _NOTHING
            and not _CITED.fullmatch(n) and not _CITED_BOOK.fullmatch(n)]  # fmt: skip
    return list(dict.fromkeys(kept)), cited


class ClerkTrack(DayIndexAdapter):
    """Base class: clerktrack_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM
    _form: dict[str, str] | None = None

    @property
    def search_url(self) -> str:
        return self.config.base_url + SEARCH_PAGE

    def partitions(self) -> Iterator[dict[str, str]]:
        """Newest day first, so a load that is not finished has the latest years."""
        yield from reversed(list(super().partitions()))

    def new_session(self) -> None:
        """Nothing to do before a day: search() opens the session when it needs one."""

    def _open(self) -> dict[str, str]:
        """Press Public Login and read the search form."""
        base = self.config.base_url
        super().new_session()
        login = self.page(base + LOGIN_PAGE, self.client.get(base + LOGIN_PAGE))
        if 'name="btnPublic"' not in login:
            raise SearchRefused(f"{self.source_id}: the sign-in page has no Public Login button")
        fields = form_state(login)
        fields.update({"txtUser": "", "txtPwd": "", "btnPublic": "Public Login"})
        self.page(base + LOGIN_PAGE, self.client.post_form(base + LOGIN_PAGE, fields))
        form = form_state(self.page(self.search_url, self.client.get(self.search_url)))
        if "txtDateF" not in form or "txtDateT" not in form:
            raise SearchRefused(f"{self.source_id}: the search page has no recording-date form")
        # The type list and the subdivision list: left out, so every document answers.
        for name in ("lstTypes", "subdivision"):
            form.pop(name, None)
        return form

    def _first_page(self, us: str) -> str:
        """The day's first result page; one new session if the kept one has ended."""
        for fresh in (self._form is None, True):
            if fresh:
                self._form = self._open()
            assert self._form is not None
            fields = {**self._form, "txtDateF": us, "txtDateT": us, "btnSearch": "Search"}
            answer = self.page(self.search_url, self.client.post_form(self.search_url, fields))
            if 'name="btnPublic"' not in answer:
                return answer
        self._form = None
        raise SearchRefused(f"{self.source_id}: the search answers with the sign-in page")

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        base = self.config.base_url
        us = day.strftime("%m/%d/%Y")
        answer = self._first_page(us)
        if _EMPTY in answer and 'id="pnResults"' not in answer:
            return DaySearch(total=0, unit="documents", read=0, cap=None, pages=1, docs=[])
        if 'id="pnResults"' not in answer:
            self._form = None
            raise SearchRefused(f"{self.source_id}: no results page in the answer to {day}")
        found = _PAGES.search(answer)
        last = int(found.group(1)) if found else 1
        if last > MAX_PAGES:
            raise SearchRefused(f"{self.source_id}: {day} has {last} pages")
        rows = parse_rows(answer)
        pages = 1
        for n in range(2, last + 1 if all_pages else 2):
            fields = form_state(answer)
            fields.update({"__EVENTTARGET": PAGER, "__EVENTARGUMENT": "", PAGER: str(n)})
            answer = self.page(base + RESULTS_PAGE,
                               self.client.post_form(base + RESULTS_PAGE, fields))  # fmt: skip
            picker = _PAGE_SELECT.search(answer)
            shown = _SELECTED.search(picker.group()) if picker else None
            got = parse_rows(answer)
            if shown is None or shown.group(1) != str(n) or not got:
                self._form = None
                raise SearchRefused(f"{self.source_id}: {day} page {n} of {last} did not come")
            rows += got
            pages += 1
        if any(us_date(r["filed"]) != day for r in rows):
            raise SearchRefused(f"{self.source_id}: the answer to {day} has other days")
        docs = [self._document_of(r) for r in rows]
        return DaySearch(total=len(docs), unit="documents", read=len(docs), cap=None,
                         pages=pages, docs=docs)  # fmt: skip

    def _document_of(self, row: dict[str, Any]) -> dict[str, Any]:
        """The row as a document; the party names from its own page when a cell is ambiguous."""
        cells, link = row.pop("cells"), row.pop("detail")
        if self.config.drops(row):  # never stored: its page is not opened, its names not read
            return {**row, "grantors": [], "grantees": [], "refs": []}
        sides = [split_names(c) for c in cells]
        if sides[0] is None or sides[1] is None:
            url = self.config.base_url + link
            number, *sides = parse_detail(self.page(url, self.client.get(url)))
            if number != row["number"] or not (sides[0] or sides[1]):
                self._form = None
                raise SearchRefused(f"{self.source_id}: document {row['number']} did not open")
        grantors, cited_first = _parties(sides[0] or [])
        grantees, cited_second = _parties(sides[1] or [])
        return {**row, "grantors": grantors, "grantees": grantees,
                "refs": list(dict.fromkeys(cited_first + cited_second))}  # fmt: skip

    def fetch(self, request: FetchRequest) -> Fetched:
        try:
            return super().fetch(request)
        except Exception:
            self._form = None  # the next day opens a new session
            raise


def clerktrack_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: clerktrack."""
    return _platform_adapters(PLATFORM, ClerkTrack, "ClerkTrack_")
