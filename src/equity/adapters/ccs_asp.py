"""Courthouse Computer Systems' classic ASP land index ("Consolidated Land Index",
<base>SearchService.asp) on a county's own host: one generic adapter, one config per county
(config/recorders/*.yaml with platform: ccs_asp). Surry County NC runs it at
rod.co.surry.nc.us/surryncnwpub/ with no login, no CAPTCHA, no disclaimer and robots.txt 404;
the same vendor's hosted sites (us5.courthousecomputersystems.com) sit behind a Cloudflare
challenge and are not read (docs/sources/vendor-platforms.md).

The page's script calls an XML service that keeps the last search in the ASP session (a
cookie). One partition is one recording day:

    GET  <base>SearchService.asp?cmd=search&last=&given=&fromdate=<MM/DD/YYYY>
         &todate=<MM/DD/YYYY>&indextype=3&...&resultstype=1&maxrecordcount=10000
         the day's count: <recordcount> index rows (one per grantor and grantee pair) and
         <doccount> documents. The search form itself asks only for one criterion, and a
         date range is one.
    GET  <base>SearchService.asp?cmd=getpage&pagenumber=<n>&recordsperpage=500
         &sortfield=DATE&sortorder=1
         page n of those rows: <r> each with the instrument number (dn), the date, the kind
         code (ki), book and page (bk, pg), the description (de: legal text, often with the
         book and page it acts on), the grantor (or: last or firm name; or1: given names) and
         grantee (ee, ee1), and the one document it cites (rki, rbk, rpg: book kind, book,
         page). Excise tax (mo) and the image flags are not kept.

maxrecordcount is the client's own cap (the page sends 10000; seen 2026-12-18: a smaller one
cuts the count to it). A day holds about 170 rows (June 2025: 2,807 rows, 740 documents), so
a day that reaches 10000 is marked search_capped. A document cites others by book and page,
not number, so a document's key is its book kind, book and page (RBK-1934-982: the Record
Book, the kind the citations name); kinds kept in another book (plats) take that book's
prefix from the config's book_codes. The instrument number stays the document's number.
Orange County NC leaves the citation fields empty and prints the book and page as the whole
description; its config names the pattern (legal_citation). Once in 3,651 Orange days
(2020-07-16, loaded 2026-12-23) the page held 2 rows of another day instead of the 252 counted;
asked again, all 252 came.
"""

from __future__ import annotations

import html
import re
from collections.abc import Mapping
from datetime import date
from typing import Any, ClassVar
from urllib.parse import urlencode

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused, load_config
from equity.adapters.recorder_platform import platform_configs

PLATFORM = "ccs_asp"
# The most rows one search holds: the cap the page itself sends (maxrecordcount).
ANSWER_CAP = 10000
PAGE_SIZE = 500
# The book the site's citations name (rki) and every kind not in book_codes is kept in.
RECORD_BOOK = "RBK"

_ROW = re.compile(r"<r>(.*?)</r>", re.S)
_COUNT = re.compile(r"<(recordcount|doccount)>\s*(\d+)\s*</\1>")


def _field(row: str, tag: str) -> str:
    m = re.search(rf"<{tag}>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</{tag}>", row, re.S)
    return " ".join(html.unescape(m.group(1)).split()) if m else ""


def book_key(kind: str, book: str, page: str) -> str | None:
    """('RBK', '1934', '0982') -> 'RBK-1934-982'; None unless book and page are numbers."""
    if not (book.isdigit() and page.isdigit()):
        return None
    k = re.sub(r"[^A-Z0-9]", "", kind.upper()) or RECORD_BOOK
    return f"{k}-{int(book)}-{int(page)}"


def _name(last: str, given: str) -> str:
    return f"{last}, {given}" if last and given else last or given


def parse_counts(text: str) -> tuple[int, int] | None:
    """(index rows, documents) a search answer counts; None when it is not a count."""
    found = dict(_COUNT.findall(text))
    if "<SearchResponse" not in text or set(found) != {"recordcount", "doccount"}:
        return None
    return int(found["recordcount"]), int(found["doccount"])


def parse_page(text: str) -> list[dict[str, Any]] | None:
    """One dict per index row: number, filed, code, book, page, legal, side names and ref.
    None when the answer is not a results page."""
    if "<GetPageResponse" not in text:
        return None
    rows = []
    for r in _ROW.findall(text):
        rows.append({
            "number": _field(r, "dn"),
            "filed": _field(r, "da") or None,
            "code": _field(r, "ki").upper(),
            "book": _field(r, "bk") or None,
            "page": _field(r, "pg") or None,
            "legal": [d] if (d := _field(r, "de")) else [],
            "grantor": _name(_field(r, "or"), _field(r, "or1")),
            "grantee": _name(_field(r, "ee"), _field(r, "ee1")),
            "ref": book_key(_field(r, "rki") or RECORD_BOOK, _field(r, "rbk"), _field(r, "rpg")),
        })  # fmt: skip
    return rows


def cite_from_legal(rows: list[dict[str, Any]], pattern: re.Pattern[str]) -> None:
    """Fill the empty citation of a row whose whole description names a book and page (the
    pattern's two groups): a county that prints '6880/348' there instead of in rki/rbk/rpg."""
    for r in rows:
        if r["ref"] is None and r["legal"] and (m := pattern.search(r["legal"][0])):
            r["ref"] = book_key(RECORD_BOOK, m.group(1), m.group(2))


def merge_rows(rows: list[dict[str, Any]], book_codes: Mapping[str, str]) -> list[dict[str, Any]]:
    """Documents from the pair rows: rows with the same number are one document, its grantors
    and grantees and citations gathered in row order."""
    docs: dict[str, dict[str, Any]] = {}
    for r in rows:
        doc = docs.get(r["number"])
        if doc is None:
            kind = book_codes.get(r["code"], RECORD_BOOK)
            key = book_key(kind, r["book"] or "", r["page"] or "")
            doc = {k: r[k] for k in ("number", "filed", "code", "book", "page")}
            doc.update(key=key or r["number"], legal=list(r["legal"]), grantors=[],
                       grantees=[], refs=[])  # fmt: skip
            docs[r["number"]] = doc
        for side, name in (("grantors", r["grantor"]), ("grantees", r["grantee"])):
            if name and name not in doc[side]:
                doc[side].append(name)
        if r["ref"] and r["ref"] != doc["key"] and r["ref"] not in doc["refs"]:
            doc["refs"].append(r["ref"])
    return list(docs.values())


class CcsAsp(DayIndexAdapter):
    """Base class: ccs_asp_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM
    # Kinds kept in a book other than the Record Book, and that book's key prefix.
    book_codes: ClassVar[Mapping[str, str]] = {}
    # A description that is a citation (book, page), where the citation fields are empty.
    legal_citation: ClassVar[re.Pattern[str] | None] = None

    @property
    def search_url(self) -> str:
        return f"{self.config.base_url}application.asp"

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        """The day's documents. An answer with fewer rows than its count, or with a document
        of another day, is asked for once more; another day's document twice is refused, and
        an answer still short is marked search_rows_missing."""
        when = day.strftime("%m/%d/%Y")
        for _ in range(2):
            found = self._search(day, all_pages)
            other_day = any(d["filed"] and d["filed"] != when for d in found.docs)
            if not other_day and (found.read >= found.total or not all_pages):
                break
        if other_day:
            raise SearchRefused(f"{self.source_id}: the answer to {day} lists another day")
        return found

    def _search(self, day: date, all_pages: bool) -> DaySearch:
        service = f"{self.config.base_url}SearchService.asp?"
        when = day.strftime("%m/%d/%Y")
        query = {
            "cmd": "search", "last": "", "given": "", "indextype": "3", "searchtype": "3",
            "codetype": "3", "fromdate": when, "todate": when, "sortorder": "1",
            "instrumenttypes": "", "description": "", "docnumber": "", "booknumber": "",
            "pagenumber": "", "taxfrom": "", "taxto": "", "resultstype": "1",
            "maxrecordcount": str(ANSWER_CAP), "similarnamesearch1": "0",
            "similarnamesearch2": "0", "symbolsetout": "0", "usecontains": "0",
            "exactmatch": "0", "directoryresultlink": "0", "filteruniquedocuments": "0",
        }  # fmt: skip
        url = service + urlencode(query)
        counts = parse_counts(self.page(url, self.client.get(url)))
        if counts is None:
            raise SearchRefused(f"{self.source_id}: the answer to {day} is not a count")
        total, _docs = counts
        rows: list[dict[str, Any]] = []
        pages = 1
        n_pages = -(-total // PAGE_SIZE)
        for n in range(1, (n_pages if all_pages else min(n_pages, 1)) + 1):
            purl = service + urlencode({"cmd": "getpage", "pagenumber": n,
                                        "recordsperpage": PAGE_SIZE, "sortfield": "DATE",
                                        "sortorder": "1"})  # fmt: skip
            part = parse_page(self.page(purl, self.client.get(purl)))
            pages += 1
            if part is None:
                raise SearchRefused(f"{self.source_id}: page {n} of {day} is not a results page")
            rows.extend(part)
        if self.legal_citation is not None:
            cite_from_legal(rows, self.legal_citation)
        docs = merge_rows(rows, self.book_codes)
        return DaySearch(total=total, unit="party rows", read=len(rows),
                         cap=ANSWER_CAP, pages=pages, docs=docs)  # fmt: skip


def ccs_asp_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: ccs_asp."""
    out = []
    for d in platform_configs(PLATFORM):
        cfg = load_config(d)
        books = {str(k): str(v) for k, v in (d.get("book_codes") or {}).items()}
        name = "CcsAsp_" + cfg.source_id.replace(".", "_")
        cite = d.get("legal_citation")
        attrs = {"source_id": cfg.source_id, "config": cfg, "book_codes": books,
                 "legal_citation": re.compile(str(cite)) if cite else None}  # fmt: skip
        out.append(type(name, (CcsAsp,), attrs))
    return tuple(out)
