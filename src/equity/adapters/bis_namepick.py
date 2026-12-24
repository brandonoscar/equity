"""Business Information Systems register of deeds index, name-pick layout (North Carolina,
Forsyth): one generic adapter, one config per county (config/recorders/*.yaml with platform:
bis_namepick). The other BIS layout ("The Lookup") is bis_lookup.py.

The site (forsythdeeds.com) is plain PHP: no login, no CAPTCHA, robots.txt 404, and a "LEGAL
DISCLAIMER" about accuracy and liability with no clause on automated access. Its pages carry the
county's name as a prefix (forsyth...). One partition is one recording day:

    GET  <p>NameSearch.php?Accept=Accept   the search form after the disclaimer (sets the PHP
                                           session cookie)
    POST <p>NamePick.php                   no name, the day as both dates, every type
                                           (instType[ALL]=ALL), both party types: the day's
                                           names, each with a checkbox (entityID[<id>]) and its
                                           record count, "N Names Found" and
                                           `var totalRecords = R` (party rows)
    POST <p>NameDisplay.php                the chosen names' records (the site shows at most
                                           2,000 records an answer, so names are sent in
                                           batches under that)

The listing is grouped by name: a header "<NAME> (Grantor)" or "<NAME> (Grantee)", then one
row per document of that name: the instrument number (in the row's detail link,
inst_num=2025018498), the recording date, the book code, book and page (RE-3866-2557), the
type name (DEED OF TRUST, SATISFACTION...), the description, one reverse party and the cited
document (its inst_num: loaded as an instrument ref where the type has a ref). Rows are merged
into documents by instrument number; each name lands on the side its header names. A day is
refused only when fewer rows are read than the site's record count (data is missing, so the day
is built again later). Reading more rows than the count is kept: merging by instrument number
drops the repeats, so an over-read cannot add or change a stored document (seen when the detail
listing repeats a party line the name list counted once).
"""

from __future__ import annotations

import html
import re
from datetime import date
from typing import Any, ClassVar

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused, merge_party_rows
from equity.adapters.day_index import platform_adapters as _platform_adapters

PLATFORM = "bis_namepick"
# The most records one display answer shows (the name-pick page's own warning).
DISPLAY_CAP = 2000

_NAMES = re.compile(r"([\d,]+)\s+Names Found")
_TOTAL = re.compile(r"var totalReturned\s*=\s*'?(\d*)'?\s*;")
_PICK = re.compile(r"name\s*=\s*'entityID\[(\d+)\]'[^>]*updateRecCount\('(\d+)'")
_GROUP = re.compile(r"bgcolor\s*=\s*'#CCCCCC'>\s*<b>(.*?)\((Grantor|Grantee)\)\s*</b>", re.S | re.I)
_ROW = re.compile(r"<tr bgcolor=\"#[0-9A-Fa-f]{6}\">\s*<td>\s*<a href=\"\w+DetailScreen\.php\?"
                  r"inst_num=(\d+)\">(.*?)</tr>", re.S)  # fmt: skip
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_REF = re.compile(r"inst_num=(\d+)")
_BOOK = re.compile(r"^([A-Z]{1,4})-(\d+)-(\d+)$")
_TAG = re.compile(r"<[^>]+>")


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def parse_pick(page: str) -> tuple[int, int, list[tuple[str, int]]] | None:
    """(names, records, [(entity id, its record count)]) of a name-pick page (an empty day:
    "0 Names Found" and totalReturned = '')."""
    names, total = _NAMES.search(page), _TOTAL.search(page)
    if names is None or total is None:
        return None
    picks = [(eid, int(n)) for eid, n in _PICK.findall(page)]
    return int(names.group(1).replace(",", "")), int(total.group(1) or 0), picks


def batches(picks: list[tuple[str, int]], cap: int = DISPLAY_CAP) -> list[list[str]]:
    """Entity ids in order, cut into batches of at most `cap` records (a name with more than
    `cap` records goes alone)."""
    out: list[list[str]] = []
    size = 0
    for eid, n in picks:
        if not out or size + n > cap:
            out.append([])
            size = 0
        out[-1].append(eid)
        size += n
    return out


def parse_listing(page: str) -> list[dict[str, Any]]:
    """One party row per listing row: number, filed, code, book, page, legal, side, names,
    refs."""
    groups = [(m.start(), _text(m.group(1)), m.group(2).lower()) for m in _GROUP.finditer(page)]
    rows: list[dict[str, Any]] = []
    g = -1
    for m in _ROW.finditer(page):
        while g + 1 < len(groups) and groups[g + 1][0] < m.start():
            g += 1
        if g < 0:
            raise SearchRefused("a listing row comes before any name header")
        _, name, side = groups[g]
        cells = _CELL.findall("<td>" + m.group(2))
        if len(cells) < 6:
            continue
        filed = _text(cells[0])
        book = _BOOK.match(_text(cells[1]).replace(" ", ""))
        legal = _text(cells[3])
        rows.append({
            "number": m.group(1),
            "filed": filed,
            "code": _text(cells[2]).upper(),
            "book": book.group(2).lstrip("0") if book else None,
            "page": book.group(3).lstrip("0") if book else None,
            "legal": [legal] if legal else [],
            "side": "grantor" if side == "grantor" else "grantee",
            "names": [name] if name else [],
            "refs": _REF.findall(cells[5]),
        })  # fmt: skip
    return rows


class BisNamePick(DayIndexAdapter):
    """Base class: bis_namepick_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        base = self.config.base_url
        prefix = self.config.county_name.lower().replace(" ", "")
        start = f"{base}{prefix}NameSearch.php?Accept=Accept"
        self.page(start, self.client.get(start))
        us = day.strftime("%m/%d/%Y")
        fields = {"search_type": "Standard", "sort_type": "Date", "instType[ALL]": "ALL",
                  "party_type": "Both", "entity_type": "Both", "last_name": "",
                  "first_name": "", "ucc_filenum": "", "start_date": us,
                  "end_date": us}  # fmt: skip
        pick_url = f"{base}{prefix}NamePick.php"
        pick = parse_pick(self.page(pick_url, self.client.post_form(pick_url, fields)))
        if pick is None:
            raise SearchRefused(f"{self.source_id}: no name count in the answer to {day}")
        names, total, picks = pick
        if len(picks) != names or sum(n for _, n in picks) != total:
            raise SearchRefused(f"{self.source_id}: {day}: {len(picks)} names listed, the site "
                                f"counts {names}")  # fmt: skip
        rows: list[dict[str, Any]] = []
        groups = batches(picks)
        if not all_pages:
            groups = groups[:1]
        display = f"{base}{prefix}NameDisplay.php"
        for batch in groups:
            form = {f"entityID[{eid}]": eid for eid in batch}
            form["displaybutton"] = "Display Detail Listing"
            rows.extend(parse_listing(self.page(display, self.client.post_form(display, form))))
        # Refuse only an under-read: fewer rows than the site counts means data is missing, so
        # the day is retried later. An over-read is kept -- merge_party_rows keys on the
        # instrument number and drops repeated party lines, so extra rows cannot add or change a
        # stored document (e.g. the detail listing repeating a party the name list counted once).
        if all_pages and len(rows) < total:
            raise SearchRefused(f"{self.source_id}: {day}: {len(rows)} records read, the site "
                                f"counts {total}")  # fmt: skip
        docs = merge_party_rows(rows)
        refs: dict[str, list[str]] = {}
        for r in rows:
            for ref in r["refs"]:
                if ref not in refs.setdefault(r["number"], []):
                    refs[r["number"]].append(ref)
        for d in docs:
            d["refs"] = refs.get(d["number"], [])
        return DaySearch(total=total, unit="party rows", read=len(rows), cap=None,
                         pages=len(groups), docs=docs)  # fmt: skip


def bis_namepick_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: bis_namepick."""
    return _platform_adapters(PLATFORM, BisNamePick, "BisNamePick_")
