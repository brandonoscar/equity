"""Helion Software Digital Research Room recorder index (Oregon, Nevada,
Washington): one generic adapter,
one config per county (config/recorders/*.yaml with platform: helion_drr).

A county's site (<host>/DigitalResearchRoom[Public]/) is ASP.NET MVC: no login for the index,
and either a disclaimer about accuracy and liability with an "I Agree" button (no clause on
automated access) or no disclaimer at all. Counties that put a reCAPTCHA on the disclaimer,
answer robots.txt with a disallow or do not answer it are not configured. One partition is one
recording day:

    GET  Disclaimer?returnUrl=...       the disclaimer, where the county shows one; its form
    POST Disclaimer                      (ReturnUrl, Agreed=True, token) sets the session
    GET  .                               the search page; its recording-date form posts the
    (Whatcom, WA, asks for one more post, Disclaimer/Redirecting, after the disclaimer's.)
    POST <form action>                   day as both dates with no name: "N Results Found"
                                         and the first 50 documents, with a NextResults form
    POST RecordingSearch/NextResults     SearchId, Start=1, NumberToShow=500: the rest

A document gives its number (2025-004114), the recording date, its type or types ("DOT: DEED OF
TRUST", or by name alone on most counties' pages; a document with several titles lists each,
the first is taken, or with title_rule: first_typed the first the config types), every DIRECT
or GRANTOR party (the grantor side) and INDIRECT or GRANTEE party (the grantee side), the legal
fields (subdivision, lot, block, section, township, range, parcel number) and the numbers of the
documents it cites (References: a reconveyance's deed of trust), loaded as instrument refs where
the type has a ref. The codes and names come from the county's own type list (the advanced
search); a code not in the config loads as OTHER.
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
REDIRECTING = "/Disclaimer/Redirecting"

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
_TITLE = re.compile(r"<li[^>]*>\s*([^<]+)")
# Parties as DIRECT / INDIRECT (Oregon) or GRANTOR / GRANTEE (Whatcom WA): the grantor side
# first.
_PARTY = re.compile(r">(DIRECT|INDIRECT|GRANTOR|GRANTEE):\s*</(?:strong|span)>\s*([^<]*)<")
_GRANTOR_SIDE = ("DIRECT", "GRANTOR")
_LEGAL = re.compile(
    r'<span class="(?:visually-hidden|bold-light)">([^<]+)</span>\s*<span>([^<]*)</span>', re.S
)
_REF = re.compile(r'class="reference-link"[^>]*>\s*([^<]+?)\s*</a>')
_TAG = re.compile(r"<[^>]+>")


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def form_fields(page: str, needle: str, action_part: str = "") -> tuple[str, dict[str, str]] | None:
    """The action and hidden or text fields (as the page fills them) of the first form whose
    body contains `needle` and whose action contains `action_part`; checkboxes and radio
    buttons are left out."""
    for action, body in _FORM.findall(page):
        if needle not in body or action_part not in action:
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


_DETAIL_NUMBER = re.compile(r'class="recording-link label-document-number"[^>]*>\s*([^<]+?)\s*<')
_DETAIL_FIELD = re.compile(
    r'bold-dark-text[^"]*">\s*([A-Za-z ]+?)\s*</p>\s*</div>\s*<div[^>]*>(.*?)</div>', re.S
)
_DETAIL_SIDE = re.compile(
    r"<h4[^>]*>\s*(DIRECT|INDIRECT|GRANTOR|GRANTEE)\s*</h4>\s*<ul[^>]*>(.*?)</ul>", re.S
)
_LI = re.compile(r"<li[^>]*>(.*?)</li>", re.S)
_LEGAL_TABLE = re.compile(r"Legal Descriptions\s*</h3>\s*<table[^>]*>(.*?)</table>", re.S)
_CELL = re.compile(r"<t([hd])[^>]*>(.*?)</t[hd]>", re.S)


def parse_detail(page: str) -> dict[str, Any] | None:
    """A day with one document: the site opens its detail page instead of the result list."""
    number = _DETAIL_NUMBER.search(page)
    if number is None or "Document Details" not in page:
        return None
    fields = {_text(k): _text(v) for k, v in _DETAIL_FIELD.findall(page)}
    filed = re.search(r"\d{1,2}/\d{1,2}/\d{4}", fields.get("Recording Date", ""))
    grantors: list[str] = []
    grantees: list[str] = []
    for side, items in _DETAIL_SIDE.findall(page):
        names = grantors if side in _GRANTOR_SIDE else grantees
        for item in _LI.findall(items):
            n = _text(item)
            if n and n not in names:
                names.append(n)
    legal = []
    table = _LEGAL_TABLE.search(page)
    if table is not None:
        heads = [_text(v) for k, v in _CELL.findall(table.group(1)) if k == "h"]
        cells = [_text(v) for k, v in _CELL.findall(table.group(1)) if k == "d"]
        for i, v in enumerate(cells):
            if v and heads:
                legal.append(f"{heads[i % len(heads)]} {v}")
    kind = fields.get("Document Type", "")
    return {
        "number": _text(number.group(1)),
        "filed": filed.group(0) if filed else "",
        "code": type_code(kind) if kind else "",
        "book": None,
        "page": None,
        "legal": [" ".join(legal)] if legal else [],
        "grantors": grantors,
        "grantees": grantees,
        "refs": list(dict.fromkeys(_text(r) for r in _REF.findall(page))),
    }  # fmt: skip


def title_codes(block: str) -> list[str]:
    """Every type a document lists, in the page's order."""
    m = _TYPE.search(block)
    if m is None:
        return []
    raw = [m.group(1)]
    if "<li" in m.group(0):
        end = block.find("</ul>", m.end())
        raw += _TITLE.findall(block[m.end() : end if end >= 0 else m.end()])
    return [c for c in map(type_code, raw) if c]


def parse_docs(page: str, typed: frozenset[str] = frozenset()) -> list[dict[str, Any]]:
    """One dict per document block: number, filed, code, book, page, legal, parties, refs. The
    code is the first title in `typed`, or the first title when none is."""
    docs = []
    for block in page.split(_BLOCK)[1:]:
        number = _NUMBER.search(block)
        filed = _DATE.search(block)
        titles = title_codes(block)
        grantors: list[str] = []
        grantees: list[str] = []
        for side, name in _PARTY.findall(block):
            names = grantors if side in _GRANTOR_SIDE else grantees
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
            "code": next((t for t in titles if t in typed), titles[0] if titles else ""),
            "book": None,
            "page": None,
            "legal": [" ".join(legal)] if legal else [],
            "grantors": grantors,
            "grantees": grantees,
            "refs": refs,
        })  # fmt: skip
    return docs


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
            answer = self.page(target, self.client.post_form(target, fields))
            again = next((a for a, _ in _FORM.findall(answer) if a.endswith(REDIRECTING)), None)
            if again is not None:
                target = self._origin() + html.unescape(again)
                self.page(target, self.client.post_form(target, {"returnUrl": app}))

    def _typed(self) -> frozenset[str]:
        """The codes that win over an untyped title (title_rule: first_typed)."""
        cfg = self.config
        if cfg.title_rule != "first_typed":
            return frozenset()
        return frozenset(c for c, spec in cfg.codes.items() if spec.doc_type != "OTHER")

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
        if total is None and (single := parse_detail(answer)) is not None:
            return DaySearch(total=1, unit="documents", read=1, cap=None, pages=1,
                             docs=[single])  # fmt: skip
        if total is None:
            raise SearchRefused(f"{self.source_id}: no result count in the answer to {day}")
        typed = self._typed()
        docs = parse_docs(answer, typed)
        pages = 1
        # Past the first 50: ask again from the first document 500 at a time, the largest
        # page the site offers, until the count is read.
        while all_pages and len(docs) < total and pages <= MAX_PAGES:
            # The NextResults form: by its SearchId (main) or its Start field (Whatcom's
            # page sets an "UpdateSearchView" form with a SearchId first).
            more = form_fields(answer, 'name="SearchId"', "NextResults") or form_fields(
                answer, 'name="Start"'
            )
            if more is None:
                break
            next_action, next_fields = more
            start = 1 if pages == 1 else len(docs) + 1
            next_fields.update({"Start": str(start), "NumberToShow": str(PAGE_SIZE)})
            target = self._origin() + next_action
            answer = self.page(target, self.client.post_form(target, next_fields))
            got = parse_docs(answer, typed)
            docs = got if pages == 1 else docs + got
            pages += 1
            if not got:
                break
        return DaySearch(total=total, unit="documents", read=len(docs), cap=None,
                         pages=pages, docs=docs)  # fmt: skip


def helion_drr_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: helion_drr."""
    return _platform_adapters(PLATFORM, HelionDrr, "HelionDrr_")
