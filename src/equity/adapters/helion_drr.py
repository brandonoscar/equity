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

A day with exactly one document answers with that document's own page (Document Details)
instead of a list; it is read as a one-document result.
A county with months_through set is read a calendar month at a time up to that date: the
search takes any date range, shows no cap, and each document prints its recording date.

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
from collections.abc import Mapping
from datetime import date
from typing import Any, ClassVar
from urllib.parse import urlsplit

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused
from equity.adapters.day_index import platform_adapters as _platform_adapters
from equity.adapters.recorder_platform import ALWAYS_EXCLUDED, us_date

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
# The one-document page, in the current layout and the older one (Esmeralda NV): its number,
# then labels (<p> or <label>) each followed by its value, party lists by side, a table of
# legal descriptions, and the documents it cites (before those that cite it).
_TAGS = r"(?:\s|<[^>]+>)*"
_ONE_NUMBER = re.compile(r'label-document-number"[^>]*>' + _TAGS + r"([^<\s][^<]*?)\s*<")
_ONE_DATE = re.compile(r">Recording Date</(?:p|label)>" + _TAGS + r"(\d{1,2}/\d{1,2}/\d{4})")
_ONE_TYPE = re.compile(r">Document Type</(?:p|label)>" + _TAGS + r"([^<\s][^<]*?)\s*<")
_ONE_TYPES = re.compile(r">Document Types</(?:p|label)>" + _TAGS + r"<ul[^>]*>(.*?)</ul>", re.S)
# A side's names end with its list or its box (Whatcom WA's page closes no box between sides).
_ONE_SIDE = re.compile(
    r">\s*(DIRECT|INDIRECT|GRANTOR|GRANTEE)\s*</(?:h4|label)>(.*?)</(?:ul|div)>", re.S
)
_ONE_ITEM = re.compile(r"<(?:li|p)[^>]*>(.*?)</(?:li|p)>", re.S)
_ONE_TABLE = re.compile(r"Legal Descriptions</h[34]>\s*<table[^>]*>(.*?)</table>", re.S)
_ONE_CITED = re.compile(r"are referenced in</i>(.*?)(?:make reference to|$)", re.S)
_ONE_REF = re.compile(r'class="label-reference-number[^"]*"[^>]*>\s*([^<]+?)\s*<')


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


def type_code(raw: str, names: Mapping[str, str] | None = None) -> str:
    """ "DOT: DEED OF TRUST, " -> "DOT" (the code before the first colon); a type printed by
    name alone ("DEED OF TRUST") is its own code.

    With `names` (the config's codes and their names), a printed code the config lacks is
    looked up by its printed name: Klamath prefixes each code with its group ("M-TD: Trust
    Deed", TD in its own type list). The part after the group alone proves nothing ("D-W:
    WARRANTY", but W is WITHDRAWAL), so the names must agree."""
    code, _, name = _text(raw).rstrip(", ").partition(":")
    code, name = code.strip().upper(), name.strip().upper()
    if names is None or not name or code in names:
        return code
    same = [c for c, n in names.items() if n.upper() == name]
    tail = code.partition("-")[2]
    if tail in same:
        return tail
    if len(same) == 1:
        return same[0]
    return name if ALWAYS_EXCLUDED.search(name) else code


def title_codes(block: str, names: Mapping[str, str] | None = None) -> list[str]:
    """Every type a document lists, in the page's order."""
    m = _TYPE.search(block)
    if m is None:
        return []
    raw = [m.group(1)]
    if "<li" in m.group(0):
        end = block.find("</ul>", m.end())
        raw += _TITLE.findall(block[m.end() : end if end >= 0 else m.end()])
    return [c for c in (type_code(r, names) for r in raw) if c]


def parse_docs(
    page: str,
    names: Mapping[str, str] | None = None,
    typed: frozenset[str] = frozenset(),
) -> list[dict[str, Any]]:
    """One dict per document block: number, filed, code, book, page, legal, parties, refs. The
    code is the first title in `typed`, or the first title when none is."""
    docs = []
    for block in page.split(_BLOCK)[1:]:
        number = _NUMBER.search(block)
        filed = _DATE.search(block)
        titles = title_codes(block, names)
        grantors: list[str] = []
        grantees: list[str] = []
        for side, name in _PARTY.findall(block):
            party = grantors if side in _GRANTOR_SIDE else grantees
            n = _text(name)
            if n and n not in party:
                party.append(n)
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


def parse_one(
    page: str,
    names: Mapping[str, str] | None = None,
    typed: frozenset[str] = frozenset(),
) -> dict[str, Any] | None:
    """The document of a Document Details page, in the shape of parse_docs(); None for any
    other page or one without a number, a date or a type. A document with several titles lists
    them under "Document Types", then the parties, legals and references of each title in turn;
    they are read together, as parse_docs() reads them."""
    number, filed, kind = (r.search(page) for r in (_ONE_NUMBER, _ONE_DATE, _ONE_TYPE))
    listed = _ONE_TYPES.search(page)
    raw = [kind.group(1)] if kind else _TITLE.findall(listed.group(1)) if listed else []
    titles = [c for c in (type_code(r, names) for r in raw) if c]
    if "Document Details" not in page or number is None or filed is None or not titles:
        return None
    sides: dict[str, list[str]] = {"DIRECT": [], "INDIRECT": []}
    for label, items in _ONE_SIDE.findall(page):
        side = "DIRECT" if label in ("DIRECT", "GRANTOR") else "INDIRECT"
        for item in _ONE_ITEM.findall(items):
            n = _text(item)
            if n and n not in sides[side]:
                sides[side].append(n)
    legal = []
    for table in _ONE_TABLE.findall(page):
        labels = [_text(c) for c in re.findall(r"<th[^>]*>(.*?)</th>", table, re.S)]
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S):
            cells = [_text(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
            read = [f"{k} {v}" for k, v in zip(labels, cells, strict=False) if v]
            legal += [x for x in read if x not in legal] if len(titles) > 1 else read
    refs = [r for cited in _ONE_CITED.findall(page) for r in _ONE_REF.findall(cited)]
    return {
        "number": _text(number.group(1)),
        "filed": filed.group(1),
        "code": next((t for t in titles if t in typed), titles[0]),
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
        return self._read(day, day, all_pages)

    def search_window(self, first: date, last: date) -> DaySearch:
        found = self._read(first, last, True)
        dates = [us_date(d["filed"]) for d in found.docs]
        if any(d is None or not first <= d <= last for d in dates):
            raise SearchRefused(f"{self.source_id}: a document outside {first} to {last}")
        return found

    def _read(self, first: date, last: date, all_pages: bool) -> DaySearch:
        base = self.config.base_url
        names = {c: v.name or c for c, v in self.config.codes.items()} | dict(self.config.excluded)
        form = None
        for _ in range(2):  # once in a few hundred searches the agreement does not take
            self._agree()
            home = self.page(base, self.client.get(base))
            form = form_fields(home, "Criteria.Filter.RecordingDateStart")
            if form is not None:
                break
        if form is None:
            raise SearchRefused(f"{self.source_id}: the search page has no recording-date form")
        action, fields = form
        fields["Criteria.Filter.RecordingDateStart"] = first.strftime("%m/%d/%Y")
        fields["Criteria.Filter.RecordingDateEnd"] = last.strftime("%m/%d/%Y")
        url = self._origin() + action
        answer = self.page(url, self.client.post_form(url, fields))
        total = parse_total(answer)
        typed = self._typed()
        if total is None:
            only = parse_one(answer, names, typed)
            if only is None:
                raise SearchRefused(f"{self.source_id}: no result count in the answer to {first}")
            return DaySearch(total=1, unit="documents", read=1, cap=None, pages=1, docs=[only])
        docs = parse_docs(answer, names, typed)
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
            got = parse_docs(answer, names, typed)
            docs = got if pages == 1 else docs + got
            pages += 1
            if not got:
                break
        return DaySearch(total=total, unit="documents", read=len(docs), cap=None,
                         pages=pages, docs=docs)  # fmt: skip


def helion_drr_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: helion_drr."""
    return _platform_adapters(PLATFORM, HelionDrr, "HelionDrr_")
