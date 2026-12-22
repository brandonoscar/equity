"""Helion Software Digital Research Room recorder index (Oregon, Nevada): one generic adapter,
one config per county (config/recorders/*.yaml with platform: helion_drr).

A county's site (<host>/DigitalResearchRoom[Public]/) is ASP.NET MVC: no login for the index,
and either a disclaimer about accuracy and liability with an "I Agree" button (no clause on
automated access) or no disclaimer at all. Counties that put a reCAPTCHA on the disclaimer,
answer robots.txt with a disallow or do not answer it are not configured. One partition is one
recording day:

    GET  Disclaimer?returnUrl=...       the disclaimer, where the county shows one; its form
    POST Disclaimer                      (ReturnUrl, Agreed=True, token) sets the session
    GET  .                               the search page; its recording-date form posts the
    POST <form action>                   day as both dates with no name: "N Results Found"
                                         and the first 50 documents, with a NextResults form
    POST RecordingSearch/NextResults     SearchId, Start=1, NumberToShow=500: the rest

A day with exactly one document answers with that document's own page (Document Details)
instead of a list; it is read as a one-document result.

A document gives its number (2025-004114), the recording date, its type or types ("DOT: DEED OF
TRUST", or by name alone on most counties' pages; a document with several titles lists each,
the first is taken), every DIRECT party
(the grantor side) and INDIRECT party (the grantee side), the legal fields (subdivision, lot,
block, section, township, range, parcel number) and the numbers of the documents it cites
(References: a reconveyance's deed of trust), loaded as instrument refs where the type has a
ref. The codes and names come from the county's own type list (the advanced search); a code
not in the config loads as OTHER.
"""

from __future__ import annotations

import html
import re
from datetime import date
from typing import Any, ClassVar
from urllib.parse import urlsplit

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused
from equity.adapters.day_index import platform_adapters as _platform_adapters

PLATFORM = "helion_drr"
PAGE_SIZE = 500  # the largest page the site offers ("Show 500")
MAX_PAGES = 20

_TOTAL = re.compile(r"(\d[\d,]*)\s+Results?\s+Found", re.I)
_NO_RESULTS = re.compile(
    r"\bNo\s+(?:matching\s+)?(?:results|documents|records)\s+(?:were\s+)?found", re.I
)
_FORM = re.compile(r'<form[^>]*action="([^"]*)"[^>]*>(.*?)</form>', re.S)
_INPUT = re.compile(r"<input[^>]*>", re.S)
_NAME = re.compile(r'name="([^"]+)"')
_VALUE = re.compile(r'value="([^"]*)"')
_BLOCK = 'class="table search-result"'
_NUMBER = re.compile(r'class="recording-link"[^>]*>\s*([^<]+?)\s*</a>')
# Two layouts: labels in <strong> and types as "DOT: DEED OF TRUST" (Polk, Klamath), or
# labels in <span class="bold-light"> and types by name alone (Yamhill and most others).
_DATE = re.compile(r"Date Recorded:\s*</(?:strong|span)>\s*(\d{1,2}/\d{1,2}/\d{4})")
_TYPE = re.compile(
    r"Doc Types?:\s*</(?:strong|span)>\s*(?:</p>\s*<ul[^>]*>\s*<li[^>]*>|<span>)?\s*([^<]+)"
)
_PARTY = re.compile(r">(DIRECT|INDIRECT):\s*</(?:strong|span)>\s*([^<]*)<")
_LEGAL = re.compile(
    r'<span class="(?:visually-hidden|bold-light)">([^<]+)</span>\s*<span>([^<]*)</span>', re.S
)
_REF = re.compile(r'class="reference-link"[^>]*>\s*([^<]+?)\s*</a>')
_TAG = re.compile(r"<[^>]+>")
# The one-document page: its number, then label and value paragraphs, party lists by side, a
# table of legal descriptions, and the documents it cites (before those that cite it).
_ONE_NUMBER = re.compile(r'class="recording-link label-document-number"[^>]*>\s*([^<]+?)\s*<')
_ONE_DATE = re.compile(r">Recording Date</p>.*?<span>\s*(\d{1,2}/\d{1,2}/\d{4})", re.S)
_ONE_TYPE = re.compile(r">Document Type</p>.*?<p>\s*([^<]+?)\s*</p>", re.S)
_ONE_SIDE = re.compile(r">\s*(DIRECT|INDIRECT)\s*</h4>\s*<ul[^>]*>(.*?)</ul>", re.S)
_ONE_ITEM = re.compile(r"<li[^>]*>(.*?)</li>", re.S)
_ONE_TABLE = re.compile(r"Legal Descriptions</h3>\s*<table[^>]*>(.*?)</table>", re.S)
_ONE_CITED = re.compile(r"are referenced in</i>(.*?)(?:make reference to|$)", re.S)
_ONE_REF = re.compile(r'class="label-reference-number[^"]*"[^>]*>\s*([^<]+?)\s*<')


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def form_fields(page: str, needle: str) -> tuple[str, dict[str, str]] | None:
    """The action and hidden or text fields (as the page fills them) of the first form whose
    body contains `needle`; checkboxes and radio buttons are left out."""
    for action, body in _FORM.findall(page):
        if needle not in body:
            continue
        fields: dict[str, str] = {}
        for tag in _INPUT.findall(body):
            name = _NAME.search(tag)
            if name is None or 'type="checkbox"' in tag or 'type="radio"' in tag:
                continue
            value = _VALUE.search(tag)
            fields[html.unescape(name.group(1))] = html.unescape(value.group(1)) if value else ""
        return html.unescape(action), fields
    return None


def parse_total(page: str) -> int | None:
    m = _TOTAL.search(_text(page))
    if m is not None:
        return int(m.group(1).replace(",", ""))
    return 0 if _NO_RESULTS.search(_text(page)) else None


def type_code(raw: str) -> str:
    """ "DOT: DEED OF TRUST, " -> "DOT" (the code before the first colon); a type printed by
    name alone ("DEED OF TRUST") is its own code."""
    return _text(raw).rstrip(", ").split(":", 1)[0].strip().upper()


def parse_docs(page: str) -> list[dict[str, Any]]:
    """One dict per document block: number, filed, code, book, page, legal, parties, refs."""
    docs = []
    for block in page.split(_BLOCK)[1:]:
        number = _NUMBER.search(block)
        filed = _DATE.search(block)
        kind = _TYPE.search(block)
        grantors: list[str] = []
        grantees: list[str] = []
        for side, name in _PARTY.findall(block):
            names = grantors if side == "DIRECT" else grantees
            n = _text(name)
            if n and n not in names:
                names.append(n)
        legal = []
        for label, value in _LEGAL.findall(block):
            v = _text(value)
            if v and not _text(label).endswith(":"):  # "Doc Type:" shares the markup
                legal.append(f"{_text(label)} {v}")
        refs = list(dict.fromkeys(_text(r) for r in _REF.findall(block)))
        docs.append({
            "number": _text(number.group(1)) if number else "",
            "filed": filed.group(1) if filed else "",
            "code": type_code(kind.group(1)) if kind else "",
            "book": None,
            "page": None,
            "legal": [" ".join(legal)] if legal else [],
            "grantors": grantors,
            "grantees": grantees,
            "refs": refs,
        })  # fmt: skip
    return docs


def parse_one(page: str) -> dict[str, Any] | None:
    """The document of a Document Details page, in the shape of parse_docs(); None for any
    other page or one without a number, a date or a type."""
    number, filed, kind = (r.search(page) for r in (_ONE_NUMBER, _ONE_DATE, _ONE_TYPE))
    if "Document Details" not in page or number is None or filed is None or kind is None:
        return None
    sides: dict[str, list[str]] = {"DIRECT": [], "INDIRECT": []}
    for side, items in _ONE_SIDE.findall(page):
        for item in _ONE_ITEM.findall(items):
            n = _text(item)
            if n and n not in sides[side]:
                sides[side].append(n)
    legal = []
    for table in _ONE_TABLE.findall(page):
        labels = [_text(c) for c in re.findall(r"<th[^>]*>(.*?)</th>", table, re.S)]
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S):
            cells = [_text(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
            legal += [f"{k} {v}" for k, v in zip(labels, cells, strict=False) if v]
    cited = _ONE_CITED.search(page)
    refs = _ONE_REF.findall(cited.group(1)) if cited else []
    return {
        "number": _text(number.group(1)),
        "filed": filed.group(1),
        "code": type_code(kind.group(1)),
        "book": None,
        "page": None,
        "legal": [" ".join(legal)] if legal else [],
        "grantors": sides["DIRECT"],
        "grantees": sides["INDIRECT"],
        "refs": list(dict.fromkeys(_text(r) for r in refs)),
    }


class HelionDrr(DayIndexAdapter):
    """Base class: helion_drr_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM

    def _origin(self) -> str:
        parts = urlsplit(self.config.base_url)
        return f"{parts.scheme}://{parts.netloc}"

    def _agree(self) -> None:
        base = self.config.base_url
        app = urlsplit(base).path  # /DigitalResearchRoomPublic/
        url = base + "Disclaimer?returnUrl=" + app.replace("/", "%2F")
        page = self.page(url, self.client.get(url))
        form = form_fields(page, 'name="Agreed"')
        if form is not None:
            action, fields = form
            target = self._origin() + action
            self.page(target, self.client.post_form(target, fields))

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        base = self.config.base_url
        self._agree()
        home = self.page(base, self.client.get(base))
        form = form_fields(home, "Criteria.Filter.RecordingDateStart")
        if form is None:
            raise SearchRefused(f"{self.source_id}: the search page has no recording-date form")
        action, fields = form
        us = day.strftime("%m/%d/%Y")
        fields["Criteria.Filter.RecordingDateStart"] = us
        fields["Criteria.Filter.RecordingDateEnd"] = us
        url = self._origin() + action
        answer = self.page(url, self.client.post_form(url, fields))
        total = parse_total(answer)
        if total is None:
            only = parse_one(answer)
            if only is None:
                raise SearchRefused(f"{self.source_id}: no result count in the answer to {day}")
            return DaySearch(total=1, unit="documents", read=1, cap=None, pages=1, docs=[only])
        docs = parse_docs(answer)
        pages = 1
        # Past the first 50: ask again from the first document 500 at a time, the largest
        # page the site offers, until the count is read.
        while all_pages and len(docs) < total and pages <= MAX_PAGES:
            more = form_fields(answer, 'name="SearchId"')
            if more is None:
                break
            next_action, next_fields = more
            start = 1 if pages == 1 else len(docs) + 1
            next_fields.update({"Start": str(start), "NumberToShow": str(PAGE_SIZE)})
            target = self._origin() + next_action
            answer = self.page(target, self.client.post_form(target, next_fields))
            got = parse_docs(answer)
            docs = got if pages == 1 else docs + got
            pages += 1
            if not got:
                break
        return DaySearch(total=total, unit="documents", read=len(docs), cap=None,
                         pages=pages, docs=docs)  # fmt: skip


def helion_drr_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: helion_drr."""
    return _platform_adapters(PLATFORM, HelionDrr, "HelionDrr_")
