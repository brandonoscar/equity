"""Missoula County (MT) Clerk and Recorder documents in the county's Land Research site
(gis.missoulacounty.us/Research/): one config, config/recorders/mt.missoula.recorder_index.yaml
(platform: missoula_research).

The site's "Document Search (By Advanced)" page asks the county's JSON API, with no login,
CAPTCHA or click-through (the page footer says the data is informational, with no clause on
automated access; robots.txt answers 404):

    GET <base>ResearchAPI/api/ResearchAPI/GetRecordsByAdvanced/
        ?recname=&docCode=&startdate=MMDDYYYY&enddate=MMDDYYYY

A blank name and type answer every document filed in the range, at most 500 (the page says
"Limited to 500 results"), so one recording day is one request. A day that reaches 500 (seven
of 2016-12 to 2026-12, five of them the county's yearly tax liens) is asked again one document
type at a time: the types of its first 500 documents and the config's. The site gives no count, so
a type in neither list would not show, and such a day always stays search_capped. The warning
names the types that fill an answer by themselves, and those of the first 500 whose own search
comes back empty while the site is up, and counts the numbers no document read has.
Numbers cannot prove a day whole: 2,493 of 2,506 stored days use every number from their lowest to
their highest, but 892 also hold documents numbered outside that series. A document gives its number
(DocumentTitle, 202506949: year and a sequence), filing date, type code (DT, WD, FTL, ...;
the names are the API's recorder.DocumentType lookup), book type, book and page, page count,
every grantor and every grantee ("|"-separated), the county tax ids of its parcels, a legal
summary and the book/page of related documents (kept in the source record; the index's
instrument refs are by number, so they are not loaded as refs).
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date
from typing import Any

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused, by_type
from equity.adapters.day_index import platform_adapters as _platform_adapters

PLATFORM = "missoula_research"
CAP = 500  # documents in one answer, at most
API = "ResearchAPI/api/ResearchAPI/GetRecordsByAdvanced/"


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _names(value: Any) -> list[str]:
    return list(dict.fromkeys(n for n in (_clean(p) for p in str(value or "").split("|")) if n))


def tax_ids(value: Any) -> list[str]:
    """The county tax ids of a document's Parcel field ('0418044008|0419340005'); entries
    that are not a number (the site's notes) are left out."""
    return list(dict.fromkeys(p for p in (_clean(x) for x in str(value or "").split("|"))
                              if p.isdigit()))  # fmt: skip


def us_filed(value: Any) -> str:
    """'2025-06-02' -> '06/02/2025'; anything else -> ''."""
    raw = _clean(value)[:10]
    try:
        return date.fromisoformat(raw).strftime("%m/%d/%Y")
    except ValueError:
        return ""


def parse_doc(r: Mapping[str, Any]) -> dict[str, Any]:
    """One API document as the day index's fields."""
    legal = [x for x in (_clean(r.get("DocumentLegalSummary")), _clean(r.get("LegalRemarks")))
             if x]  # fmt: skip
    legal += [f"Tax ID {t}" for t in tax_ids(r.get("Parcel"))]
    related = [
        f"{_clean(x.get('Book'))} {_clean(x.get('Volume'))}/{_clean(x.get('Page'))}"
        for x in r.get("RelatedDocuments") or ()
        if isinstance(x, Mapping) and _clean(x.get("Volume")) and _clean(x.get("Page"))
    ]
    return {
        "number": _clean(r.get("DocumentTitle")),
        "filed": us_filed(r.get("DateFiled")),
        "code": _clean(r.get("DocumentType")),
        "book": _clean(r.get("Book")) or None,
        "page": _clean(r.get("Page")) or None,
        "legal": legal,
        "grantors": _names(r.get("Grantor")),
        "grantees": _names(r.get("Grantee")),
        "related": related,
    }


def numbers_unused(docs: Sequence[Mapping[str, Any]], day: date) -> int:
    """How many of the county's running numbers (the year and five digits) lie between the lowest
    and the highest of these documents and are none of theirs."""
    used = {int(d["number"]) for d in docs if re.fullmatch(rf"{day.year}\d{{5}}", d["number"])}
    return max(used) - min(used) + 1 - len(used) if used else 0


class MissoulaResearch(DayIndexAdapter):
    """Missoula Land Research documents: one class per config with platform:
    missoula_research."""

    access_method = "api"

    @property
    def search_url(self) -> str:
        return self.config.base_url + API

    def _rows(self, day: date, code: str = "") -> list[Any]:
        us = day.strftime("%m%d%Y")
        url = self.search_url
        params = {"recname": "", "docCode": code, "startdate": us, "enddate": us}
        text = self.page(url, self.client.get(url, params))
        try:
            rows = json.loads(text)
        except json.JSONDecodeError as exc:
            raise SearchRefused(f"{self.source_id}: the answer to {day} is not JSON") from exc
        if not isinstance(rows, list) or not all(isinstance(r, Mapping) for r in rows):
            raise SearchRefused(f"{self.source_id}: the answer to {day} is not a list of documents")
        return rows

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        rows = self._rows(day)
        # An empty list is also what the site answers when its index is not reachable: 30 working
        # days were stored empty that way (2021-04-12 to 05-14 and 2026-08-26 to 09-01 have
        # documents). A day known to have documents tells the two apart.
        if not rows and day != self.health_day and not self._rows(self.health_day):
            raise SearchRefused(f"{self.source_id}: {day} is empty, and so is a day that is not")
        docs = [parse_doc(r) for r in rows]
        whole = DaySearch(total=len(docs), unit="documents", read=len(docs), cap=CAP, pages=1,
                          docs=docs)  # fmt: skip
        if len(docs) < CAP or not all_pages:
            return whole
        # As the site writes them: its search does not find a code respelled.
        seen = dict.fromkeys(str(r.get("DocumentType") or "") for r in rows)
        types = [
            t
            for t in dict.fromkeys([*seen, *self.config.codes, *self.config.excluded])
            if t.strip()
        ]
        out = [t for t in types if self.config.is_excluded(_clean(t))]
        unanswered = []

        def ask(some: Sequence[str]) -> tuple[int, list[dict[str, Any]]]:
            (code,) = some  # the search takes one type
            got = [parse_doc(r) for r in self._rows(day, code)]
            if not got and code in seen:
                if not self._rows(self.health_day):  # the index went down since the first answer
                    raise SearchRefused(f"{self.source_id}: {day} has no {code}, and it did")
                unanswered.append(code)
            return len(got), got

        found = by_type(whole, [t for t in types if t not in out], ask, counted=False,
                        together=False, not_asked=out)  # fmt: skip
        return replace(found, numbers_unused=numbers_unused(found.docs, day),
                       unanswered=tuple(unanswered) or None)  # fmt: skip


def missoula_research_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: missoula_research."""
    return _platform_adapters(PLATFORM, MissoulaResearch, "MissoulaResearch_")
