"""Missoula County (MT) Land Records Research document search: one adapter, one config
(config/recorders/*.yaml with platform: missoula_research).

The county's Research site (gis.missoulacounty.us/Research/DOC/ByAdvanced) is a page whose
script calls a JSON API: no login, no CAPTCHA, robots.txt 404 on the host, and a page
disclaimer that says the material is informational and unwarranted. One partition is one
recording day:

    GET  <base>api/ResearchAPI/GetRecordsByAdvanced/?recname=&docCode=&startdate=<MMDDYYYY>
         &enddate=<MMDDYYYY>
         every document recorded that day, one JSON object each: the recording number
         (DocumentTitle), the recording date, the type code, book type, book and page, the
         grantor and grantee names and the legal summary ('|'-separated), and the documents
         it cites (RelatedDocuments: book type, book and page). An empty day is [].
    GET  <base>api/ResearchAPI/GetLookup/?lookupName=recorder.DocumentType
         the 137 type codes and their names; read only to split a capped day.

An answer holds at most 500 documents (the page says "Limited to 500 results"; seen
2026-12-18: a two-week search returned its first 500 in date order). A day holds about 80, so
a day that reaches 500 is searched again one type at a time (excluded types left out); a type
that still reaches 500 marks the day search_capped. A document cites others by book and page,
not number, so a document's key is its book type, book and page (MICRO-1112-1337) and its
recording number stays its instrument number; a document with no book and page is keyed by
its number.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import date
from typing import Any, ClassVar
from urllib.parse import urlencode

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused, load_config
from equity.adapters.recorder_platform import platform_configs

PLATFORM = "missoula_research"
# The most documents one answer holds (the page's own note, and seen 2026-12-18).
ANSWER_CAP = 500

_API = "api/ResearchAPI/"
_FILED = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def book_key(book_type: Any, book: Any, page: Any) -> str | None:
    """('MICRO', '1112', '1337') -> 'MICRO-1112-1337'; None unless book and page are numbers."""
    b, p = str(book or "").strip(), str(page or "").strip()
    if not (b.isdigit() and p.isdigit()):
        return None
    bt = re.sub(r"[^A-Z0-9]", "", str(book_type or "").upper()) or "BK"
    return f"{bt}-{int(b)}-{int(p)}"


def _split(value: Any) -> list[str]:
    return [t for t in (" ".join(p.split()) for p in str(value or "").split("|")) if t]


def parse_answer(text: str) -> list[dict[str, Any]] | None:
    """One dict per document: number, key, filed, code, book_type, book, page, legal,
    grantors, grantees, refs. None when the answer is not a list of documents."""
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, list):
        return None
    rows = []
    for x in data:
        if not isinstance(x, dict) or x.get("Error"):
            return None
        filed = _FILED.match(str(x.get("DateFiled") or ""))
        number = str(x.get("DocumentTitle") or "").strip()
        key = book_key(x.get("BookType"), x.get("Book"), x.get("Page")) or number
        refs = [r for r in dict.fromkeys(
            book_key(d.get("Book"), d.get("Volume"), d.get("Page"))
            for d in x.get("RelatedDocuments") or () if isinstance(d, dict)
        ) if r and r != key]  # fmt: skip
        rows.append({
            "number": number,
            "key": key,
            "filed": f"{filed.group(2)}/{filed.group(3)}/{filed.group(1)}" if filed else None,
            "code": str(x.get("DocumentType") or "").strip().upper(),
            "book_type": str(x.get("BookType") or "").strip() or None,
            "book": str(x.get("Book") or "").strip() or None,
            "page": str(x.get("Page") or "").strip() or None,
            "legal": _split(x.get("DocumentLegalSummary")) + _split(x.get("LegalRemarks")),
            "grantors": _split(x.get("Grantor")),
            "grantees": _split(x.get("Grantee")),
            "refs": refs,
        })  # fmt: skip
    return rows


def lookup_codes(text: str) -> list[str]:
    """The type codes the lookup names, in its order (the blank choice left out)."""
    try:
        elements = json.loads(text)["Lookup"]["LookupElement"]
    except (ValueError, KeyError, TypeError):
        return []
    return [str(e["key"]).strip().upper() for e in elements
            if isinstance(e, dict) and str(e.get("key") or "").strip()]  # fmt: skip


class MissoulaResearch(DayIndexAdapter):
    """Base class: missoula_research_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM

    def _answer(self, day: date, code: str = "") -> list[dict[str, Any]]:
        us = day.strftime("%m%d%Y")
        query = urlencode({"recname": "", "docCode": code, "startdate": us, "enddate": us})
        url = f"{self.config.base_url}{_API}GetRecordsByAdvanced/?{query}"
        rows = parse_answer(self.page(url, self.client.get(url)))
        if rows is None:
            raise SearchRefused(f"{self.source_id}: the answer to {day} is not a document list")
        return rows

    def _codes(self) -> list[str]:
        url = f"{self.config.base_url}{_API}GetLookup/?lookupName=recorder.DocumentType"
        codes = lookup_codes(self.page(url, self.client.get(url)))
        if not codes:
            raise SearchRefused(f"{self.source_id}: the type lookup names no codes")
        return codes

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        rows = self._answer(day)
        # An empty list is also what the site answers when its index is not reachable: 30 working
        # days were stored empty that way (2021-04-12 to 05-14 and 2026-08-26 to 09-01 have
        # documents). A day known to have documents tells the two apart.
        if not rows and day != self.health_day and not self._answer(self.health_day):
            raise SearchRefused(f"{self.source_id}: {day} is empty, and so is a day that is not")
        docs: dict[str, Mapping[str, Any]] = {r["number"]: r for r in rows}
        answers, capped = 1, False
        if all_pages and len(rows) >= ANSWER_CAP:
            # The day came back cut: search it again one type at a time. The first answer's
            # rows stay (a code the lookup does not name is only in it).
            codes = [c for c in self._codes() if c not in self.config.excluded]
            answers += 1
            for code in codes:
                part = self._answer(day, code)
                answers += 1
                docs.update((r["number"], r) for r in part)
                capped = capped or len(part) >= ANSWER_CAP
        return DaySearch(total=len(docs), unit="documents", read=len(docs),
                         cap=ANSWER_CAP if capped else None, pages=answers,
                         docs=[dict(d) for d in docs.values()])  # fmt: skip


def missoula_research_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: missoula_research."""
    out = []
    for d in platform_configs(PLATFORM):
        cfg = load_config(d)
        name = "MissoulaResearch_" + cfg.source_id.replace(".", "_")
        out.append(type(name, (MissoulaResearch,), {"source_id": cfg.source_id, "config": cfg}))
    return tuple(out)
