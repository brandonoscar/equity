"""Dimensional Concepts county clerk index search (Oklahoma, search.cogov.net): one generic
adapter, one config per county (config/recorders/*.yaml with platform: cogov_index).

A county's site (search.cogov.net/<county>/) is ASP.NET WebForms: the index needs no login (an
account is offered, not required) and no CAPTCHA, robots.txt is 404, and the disclaimer is about
accuracy and indemnity with an Accept button (no clause on automated access). One partition is
one filing day:

    GET  disclaimer.aspx   the disclaimer
    POST disclaimer.aspx   Warned=1, submit=Accept: sets the session
    GET  SBase.aspx        the document search form
    POST results.aspx      the form with the day as both file dates and searchType=base1 (the
                           complete layout): every document of the day on one page

The form has a hidden `fields` input that the page's script fills on submit with the names of
the text inputs (~t_<name>) and of the marker (~m_marker); without it the site answers with a
redirect. The answer prints no count and no cap (4 days of September 2024: 634 documents on one
page); an empty day says "No records found".

A document gives its number (R-2025-12345; M- for liens and miscellaneous, T- for plats), book,
first page, page count, file date and time, type code, instrument date, amount (mortgages, liens,
judgments and most deeds), grantors, grantees, section-township-range, lot, block and
subdivision, and the documents it cites, which become refs where the type has one (only
citations that give a document number: older ones give book and page alone). A few rows also carry a
name and mailing address without saying whose it is: not read.
"""

from __future__ import annotations

import html
import re
from datetime import date
from typing import Any, ClassVar

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused
from equity.adapters.day_index import platform_adapters as _platform_adapters

PLATFORM = "cogov_index"

_FORM = re.compile(r'<form[^>]*id="nameSearch".*?</form>', re.S | re.I)
_CONTROL = re.compile(r"<input[^>]*>|<select[^>]*>.*?</select>", re.S | re.I)
_ATTR = re.compile(r"([\w-]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")
_FIRST_OPTION = re.compile(r"<option[^>]*value=[\"']([^\"']*)", re.I)
# The script's prefix for each class of control (cogov.js, emptyCheck).
_PREFIX = {"txtbox": "t", "dattim": "t", "txtarea": "t", "numbox": "n", "marker": "m"}
_HEAD = re.compile(r'<tr id="a(\d+)">(.*?)</tr>', re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
_TAG = re.compile(r"<[^>]+>")
_NONE = re.compile(r"\bNo records found", re.I)


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def search_form(page: str) -> dict[str, str] | None:
    """The document search form as the page's script submits it, `fields` included."""
    form = _FORM.search(page)
    if form is None:
        return None
    out: dict[str, str] = {}
    listed = ""
    for control in _CONTROL.findall(form.group(0)):
        tag = control[: control.index(">") + 1]
        attrs = {k.lower(): a or b for k, a, b in _ATTR.findall(tag)}
        name = attrs.get("name")
        if not name or attrs.get("type", "").lower() == "submit":
            continue
        value = attrs.get("value", "")
        if tag.lower().startswith("<select"):
            option = _FIRST_OPTION.search(control)
            value = option.group(1) if option else ""
        out[name] = html.unescape(value)
        prefix = _PREFIX.get(attrs.get("class", "").lower())
        if prefix:
            listed += f"~{prefix}_{name}"
    return {**out, "fields": listed, "submit": "Submit"}


def _table(block: str, cls: str) -> list[list[str]]:
    """The rows of the document's sub-table of this class."""
    m = re.search(rf'<table class="{cls}">.*?<tbody>(.*?)</tbody>', block, re.S)
    rows = [[_text(c) for c in _CELL.findall(r)] for r in _ROW.findall(m.group(1))] if m else []
    return [r for r in rows if any(r)]


def _legal(block: str) -> list[str]:
    out = [f"STR {r[0]} {r[-1]}".strip() for r in _table(block, "landstr")]
    for lot, blk, sub in (r for r in _table(block, "landsubd") if len(r) == 3):
        parts = (f"LOT {lot}" if lot else "", f"BLOCK {blk}" if blk else "", sub)
        out.append(" ".join(p for p in parts if p))
    return list(dict.fromkeys(out))


def parse_docs(page: str) -> list[dict[str, Any]]:
    """One dict per document: its a<id> row (the fields) and b<id> row (the sub-tables)."""
    heads = list(_HEAD.finditer(page))
    docs = []
    for i, m in enumerate(heads):
        cells = [_text(c) for c in _CELL.findall(m.group(2))]
        if len(cells) != 10:
            raise ValueError(f"a document row has {len(cells)} cells, not 10")
        block = page[m.end() : heads[i + 1].start() if i + 1 < len(heads) else len(page)]
        _, number, book, first, _count, filed, code, executed, _received, amount = cells
        docs.append({
            "number": number,
            "filed": filed[:10].replace("-", "/"),
            "code": code,
            "book": book or None,
            "page": first or None,
            "legal": _legal(block),
            "grantors": list(dict.fromkeys(r[0] for r in _table(block, "grantor"))),
            "grantees": list(dict.fromkeys(r[0] for r in _table(block, "grantee"))),
            "refs": list(dict.fromkeys(r[0] for r in _table(block, "landrefer") if r[0])),
            "executed": executed.replace("-", "/") or None,
            "amount": amount or None,
        })  # fmt: skip
    return docs


class CogovIndex(DayIndexAdapter):
    """Base class: cogov_index_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        base = self.config.base_url
        accept = base + "disclaimer.aspx"
        self.page(accept, self.client.get(accept))
        self.page(accept, self.client.post_form(accept, {"Warned": "1", "submit": "Accept"}))
        url = base + "SBase.aspx"
        form = search_form(self.page(url, self.client.get(url)))
        if form is None or "filedate_lo_d" not in form or "filedate_hi_d" not in form:
            raise SearchRefused(f"{self.source_id}: the search page has no file-date form")
        us = f"{day.month}/{day.day}/{day.year}"
        form.update({"filedate_lo_d": us, "filedate_hi_d": us, "searchType": "base1"})
        target = base + "results.aspx"
        answer = self.page(target, self.client.post_form(target, form))
        docs = parse_docs(answer)
        if not docs and not _NONE.search(_text(answer)):
            raise SearchRefused(f"{self.source_id}: no documents and no empty notice for {day}")
        if any(d["filed"] != day.strftime("%m/%d/%Y") for d in docs):
            raise SearchRefused(f"{self.source_id}: the answer to {day} has other days")
        if "</html>" not in answer.lower():
            raise SearchRefused(f"{self.source_id}: the answer to {day} is cut short")
        return DaySearch(total=len(docs), unit="documents", read=len(docs), cap=None,
                         pages=1, docs=docs)  # fmt: skip


def cogov_index_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: cogov_index."""
    return _platform_adapters(PLATFORM, CogovIndex, "CogovIndex_")
