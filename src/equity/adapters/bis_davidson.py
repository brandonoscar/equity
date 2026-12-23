"""Business Information Systems "The Lookup", Tennessee form (Shelby TN register of deeds):
one generic adapter, one config per county (config/recorders/*.yaml with platform:
bis_davidson). The North Carolina form of the same product is bis_lookup.py.

The site (search.register.shelby.tn.us/search/) is plain PHP: no login, no CAPTCHA, no
disclaimer page, and robots.txt does not disallow /search/. One partition is one recording day:

    GET  <base>                        the frame page (sets the PHP session cookie)
    GET  content.php?state=tn&county=shelby
                                       the search menu: a form `davidson_form` posting to
                                       content.php?random=<n> (a number the page draws each
                                       time), one checkbox per category
                                       (instType[...]) and one per document type
                                       (instDocType[$k][<code>])
    POST content.php?random=<n>        searchType=davidson, no name, the day as both dates,
                                       every category, InstGroupSelect=DocType and the
                                       types: one row per document (with no category the
                                       answer is empty)

An answer holds at most 1000 rows and says nothing when it stops there (seen 2026-12-18: a
three-day search returned 728 rows of the first day and the first 272 of the second). A day
whose answer reaches 1000 rows is searched again by halves of the type list (excluded types
left out), splitting again any half that still reaches 1000; a single type that still
reaches 1000 marks the day search_capped. A row gives the instrument number (its row id), the
recording date (YYYY/MM/DD), the grantors and grantees, the type code, the property
description lines, the cross-references (<number>-<code>: the instruments it cites), the
consideration and image links (not read). The menu names every code; a config maps them,
and a code not in it loads as OTHER.

A config with `layout: kentucky` (Henderson KY) is the same form on one page: <base>index.php
is the menu and the page the form posts to, nothing else is asked for first, and one menu
serves many days. Its rows have one more column (book/page after the row's first cell), name
the type instead of giving its code, list the names two line breaks apart, link the
cross-references by instrument number, and print "Record Count: N".
"""

from __future__ import annotations

import html
import re
from collections.abc import Sequence
from datetime import date
from typing import Any, ClassVar, NamedTuple

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused, load_config
from equity.adapters.recorder_platform import platform_configs

PLATFORM = "bis_davidson"
# The most rows one answer holds (seen 2026-12-18 on a three-day Shelby search).
ANSWER_CAP = 1000

_FORM = re.compile(r'<form[^>]*action="(content\.php\?random=\d+)"[^>]*id="davidson_form"')
_CODE = re.compile(r'name="instDocType\[\$k\]\[([^\]"]+)\]"')
_CATEGORY = re.compile(r'name="(instType\[[^"]+\])"\s+value="([^"]*)"')
_ROW = re.compile(r'<tr id="(\d+)"[^>]*>(.*?)</tr>', re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_FILED = re.compile(r"(\d{4})/(\d{2})/(\d{2})")
_REF = re.compile(r">\s*(\d+)-[^<]*<")
_BR = re.compile(r"<br\s*/?>", re.I)
_TAG = re.compile(r"<[^>]+>")
_EMPTY = "No results found."
_KY_COUNT = re.compile(r"Record Count:\s*([\d,]+)")
_KY_REF = re.compile(r"loadDetailsScreen\(\s*[\"'](\d+)[\"']")
_KY_NAMES = re.compile(r"(?:<br\s*/?>\s*){2}", re.I)
_KY_INPUT = re.compile(r'<input class="form-control"[^>]*name="([^"]+)"')
LAYOUTS = ("tennessee", "kentucky")
# The menu form's other fields as a browser sends them for a search with no name.
_FIXED = (("searchType", "davidson"), ("show_pick_list", "on"), ("party_type", ""),
          ("search_type", "Both"), ("wildcard", "beginsWith"), ("nameEntity", ""))  # fmt: skip
_BLANK = (
    "grantor_last_name",
    "grantor_first_name",
    "grantee_last_name",
    "grantee_first_name",
    "both_last_name",
    "both_first_name",
    "SubName",
    "Parcel",
    "Lot",
    "Address",
    "Zip",
    "Unit",
    "Block",
    "Acres",
    "inst_num",
    "booknum",
    "pagenum",
    "startamt",
    "endamt",
)
_RESULTS = 'id="content_container"'


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def _lines(cell: str) -> list[str]:
    return [t for t in (_text(p) for p in _BR.split(cell)) if t]


class Menu(NamedTuple):
    """The search menu: the form's action, its category checkboxes (name, value) and its
    document type codes, in page order."""

    action: str
    categories: list[tuple[str, str]]
    codes: list[str]


def search_form(page: str) -> Menu | None:
    """The menu form (None when the page has none)."""
    m = _FORM.search(page)
    if m is None:
        return None
    categories = list(dict.fromkeys(_CATEGORY.findall(page)))
    return Menu(m.group(1), categories, list(dict.fromkeys(_CODE.findall(page))))


def parse_answer(page: str) -> list[dict[str, Any]] | None:
    """One dict per document row: number, filed, code, legal, grantors, grantees, refs.
    None when the page is not a results page (an empty day says so)."""
    if _RESULTS not in page:
        return None
    rows = []
    for number, body in _ROW.findall(page):
        cells = _CELL.findall(body)
        filed = _FILED.search(_text(cells[1])) if len(cells) >= 7 else None
        if filed is None:
            continue
        y, m, d = filed.groups()
        refs = [r for r in dict.fromkeys(_REF.findall(cells[6])) if r != number]
        rows.append({
            "number": number,
            "filed": f"{m}/{d}/{y}",
            "code": _text(cells[4]).upper(),
            "book": None,
            "page": None,
            "legal": _lines(cells[5]),
            "grantors": _lines(cells[2]),
            "grantees": _lines(cells[3]),
            "refs": refs,
        })  # fmt: skip
    if not rows and _EMPTY not in page:
        return None
    return rows


def parse_kentucky(page: str) -> tuple[int, list[dict[str, Any]]] | None:
    """The page's record count and one dict per document row (the instrument type is a name).
    None when the page is not a results page."""
    count = _KY_COUNT.search(page)
    if count is None:
        return None
    rows = []
    for number, body in _ROW.findall(page):
        cells = _CELL.findall(body)
        filed = _FILED.search(_text(cells[2])) if len(cells) >= 9 else None
        if filed is None:
            continue
        y, m, d = filed.groups()
        book, _, first_page = _text(cells[1]).partition("/")
        names = [[t for t in (_text(p) for p in _KY_NAMES.split(c)) if t] for c in cells[3:5]]
        rows.append({
            "number": number,
            "filed": f"{m}/{d}/{y}",
            "code": _text(cells[5]).upper(),
            "book": book.strip() or None,
            "page": first_page.strip() or None,
            "legal": _lines(cells[6]),
            "grantors": list(dict.fromkeys(names[0])),
            "grantees": list(dict.fromkeys(names[1])),
            # The site links both ways (a mortgage also lists its later release): keep the
            # earlier instruments, which are the ones this document acts on.
            "refs": [r for r in dict.fromkeys(_KY_REF.findall(cells[7])) if int(r) < int(number)],
            "amount": _text(cells[8]) or None,
        })  # fmt: skip
    return int(count.group(1).replace(",", "")), rows


class BisDavidson(DayIndexAdapter):
    """Base class: bis_davidson_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM
    # The county's key in the menu's query (content.php?state=<st>&county=<key>).
    county_key: ClassVar[str] = ""

    def _fields(self, day: date, menu: Menu, codes: Sequence[str], whole: bool) -> dict[str, str]:
        us = day.strftime("%m/%d/%Y")
        fields = [*_FIXED, *((k, "") for k in _BLANK), ("start_date", us), ("end_date", us),
                  ("InstGroupSelect", "DocType")]  # fmt: skip
        # Every category stays checked (the answer is empty without them); the types pick.
        fields += menu.categories
        if whole:
            fields.append(("instDocType[ALL]", "ALL"))
        fields += [(f"instDocType[$k][{c}]", c) for c in codes]
        return dict(fields)

    def _answer(
        self, url: str, day: date, menu: Menu, codes: Sequence[str], whole: bool = False
    ) -> list[dict[str, Any]]:
        answer = self.client.post_form(url, self._fields(day, menu, codes, whole))
        rows = parse_answer(self.page(url, answer))
        if rows is None:
            raise SearchRefused(f"{self.source_id}: the answer to {day} is not a results page")
        return rows

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        base = self.config.base_url
        self.page(base, self.client.get(base))
        menu_url = f"{base}content.php?state={self.config.state.lower()}&county={self.county_key}"
        menu = search_form(self.page(menu_url, self.client.get(menu_url)))
        if menu is None or not menu.codes or not menu.categories:
            raise SearchRefused(f"{self.source_id}: the search menu has no type form")
        url = base + menu.action
        rows = self._answer(url, day, menu, menu.codes, whole=True)
        docs = {r["number"]: r for r in rows}
        answers, capped = 1, False
        if all_pages and len(rows) >= ANSWER_CAP:
            # The whole list came back cut: search its halves, and split again any half that
            # still reaches the cap. The first answer's rows stay (a code the menu does not
            # list is only in it).
            types = [c for c in menu.codes if c not in self.config.excluded]
            todo = [types[len(types) // 2 :], types[: len(types) // 2]]
            while todo:
                part = todo.pop()
                if not part:
                    continue
                part_rows = self._answer(url, day, menu, part)
                answers += 1
                docs.update((r["number"], r) for r in part_rows)
                if len(part_rows) >= ANSWER_CAP:
                    if len(part) == 1:
                        capped = True
                    else:
                        todo += [part[len(part) // 2 :], part[: len(part) // 2]]
        return DaySearch(total=len(docs), unit="documents", read=len(docs),
                         cap=ANSWER_CAP if capped else None, pages=answers,
                         docs=list(docs.values()))  # fmt: skip


class BisKentucky(DayIndexAdapter):
    """The one-page Kentucky layout (layout: kentucky)."""

    source_id: ClassVar[str] = PLATFORM

    _menu: dict[str, str] | None = None

    def new_session(self) -> None:
        """Keep the session and its menu between days; search() reads the menu again when the
        answer is not a results page."""

    def _read_menu(self) -> dict[str, str]:
        if self._transport is not None:
            self._transport.jar.clear()
        url = self.config.base_url + "index.php"
        page = self.page(url, self.client.get(url))
        codes = list(dict.fromkeys(_CODE.findall(page)))
        categories = dict(_CATEGORY.findall(page))
        if 'id="davidson_form"' not in page or not codes or not categories:
            raise SearchRefused(f"{self.source_id}: the search menu has no type form")
        fields = {"searchType": "davidson", "show_pick_list": "off", "party_type": "",
                  "search_type": "Both", "wildcard": "beginsWith",
                  "InstGroupSelect": "DocType"}  # fmt: skip
        for name in _KY_INPUT.findall(page):
            fields.setdefault(name, "")
        fields |= categories
        fields["instDocType[ALL]"] = "ALL"
        fields |= {f"instDocType[$k][{c}]": c for c in codes}
        return fields

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        url = self.config.base_url + "index.php"
        us = day.strftime("%m/%d/%Y")
        for _ in range(2):
            if self._menu is None:
                self._menu = self._read_menu()
            fields = {**self._menu, "start_date": us, "end_date": us}
            answer = parse_kentucky(self.page(url, self.client.post_form(url, fields)))
            if answer is not None:
                break
            self._menu = None  # the session expired: open the menu again once
        else:
            raise SearchRefused(f"{self.source_id}: the answer to {day} is not a results page")
        total, docs = answer
        if total and not docs:
            raise SearchRefused(f"{self.source_id}: no row read from the answer to {day}")
        if any(d["filed"] != us for d in docs):
            raise SearchRefused(f"{self.source_id}: the answer to {day} lists another day")
        return DaySearch(total=total, unit="documents", read=len(docs),
                         cap=ANSWER_CAP if len(docs) >= ANSWER_CAP else None, pages=1,
                         docs=docs)  # fmt: skip


def bis_davidson_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: bis_davidson."""
    out: list[type[DayIndexAdapter]] = []
    for d in platform_configs(PLATFORM):
        cfg = load_config(d)
        layout = str(d.get("layout", LAYOUTS[0]))
        if layout not in LAYOUTS:
            raise ValueError(f"config/recorders/{cfg.source_id}.yaml: layout {layout} is not one "
                             f"of {LAYOUTS}")  # fmt: skip
        if layout == "kentucky":
            out.append(type("BisKentucky_" + cfg.source_id.replace(".", "_"), (BisKentucky,),
                            {"source_id": cfg.source_id, "config": cfg}))  # fmt: skip
            continue
        key = str(d.get("county_key", ""))
        if not re.fullmatch(r"[a-z]+", key):
            raise ValueError(f"config/recorders/{cfg.source_id}.yaml: county_key must be a-z")
        name = "BisDavidson_" + cfg.source_id.replace(".", "_")
        attrs = {"source_id": cfg.source_id, "config": cfg, "county_key": key}
        out.append(type(name, (BisDavidson,), attrs))
    return tuple(out)
