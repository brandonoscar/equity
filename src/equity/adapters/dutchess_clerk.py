"""Dutchess County (NY) Clerk's Document Search (apps.dutchessny.gov/County-Clerk-Document-
Search/Search.aspx), a county-built ASP.NET site: one adapter, its config in
config/recorders/*.yaml with platform: dutchess_clerk.

The county's page (dutchessny.gov .../County-Clerk/document-search.htm) asks the reader to
accept a disclaimer of warranty; its "YES, I accept" is a plain link to the search. The
search form posts and is answered with a redirect to a GET address holding the criteria, so
one partition (a recording day) is read page by page:

    GET  <base>Search.aspx?q=<criteria>&page=<n>
         criteria: "startdate=MM/DD/YYYY&enddate=MM/DD/YYYY", URL-encoded twice as the
         site's own redirect writes it. No name, type or municipality is needed. Each page
         holds 100 rows, ONE PER PARTY: the party's name, Sat ("S": that party is satisfied),
         the document type (its name), the document year and number, liber and page (blank
         on recent documents), the municipality, the party type (Grantor, Grantee, Mortgagor,
         Mortgagee, Assignor, Assignee, Creditor, Debtor, Plaintiff, Defendant, Person Name,
         Business Name, Other), the recording date, a comment and the complement name. The
         hidden TotalPageCount gives the number of pages.

A day with no records (Sunday 2016-12-11, read 2026-12-22) comes back with TotalPageCount 0,
"No Results Found" and both searched dates filled in: loaded as an empty day.

No cap was seen (2026-12-18: June 2025 as one range answered 107 pages), and a day holds
about 450 rows. The site's robots.txt (on www.dutchessny.gov, where the search used to
live) disallows its Ajax.ashx, ViewSQLReport.ashx (the printable report) and the staff
login, so neither is read; document images are not read either.

Numbers run in a series per document type (a deed and a mortgage of one day carry 1472 and
1163), so a document's key is its type id, year and number. The type id comes from the
config's codes (the search form's DocumentTypeList value; the row shows the type's name).
A party goes on the grantee side when its party type is one in GRANTEE_PARTY_TYPES, on the
grantor side otherwise. Parties marked satisfied are kept in the record's `satisfied`.
"""

from __future__ import annotations

import html
import re
from collections.abc import Mapping
from datetime import date
from typing import Any, ClassVar
from urllib.parse import quote, urlencode

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused, load_config
from equity.adapters.recorder_platform import platform_configs

PLATFORM = "dutchess_clerk"
PAGE_SIZE = 100
# Party types on the receiving side: grantee, lender, assignee, creditor, plaintiff.
GRANTEE_PARTY_TYPES = frozenset({"GRANTEE", "MORTGAGEE", "ASSIGNEE", "CREDITOR", "PLAINTIFF"})
_HEADER = (
    "Party Name", "Sat", "EC", "Type", "Year", "Doc #", "Liber", "Page", "Municipality",
    "Party Type", "Date Recorded", "Comment", "Complement Name",
)  # fmt: skip
# Court-case types (the Clerk's Minutes comment "Type: ...") dropped before anything is
# stored (data minimization: family matters).
EXCLUDED_CASE_TYPES = frozenset({"DIVORCE", "MATRIMONIAL", "CUSTODY", "ADOPTION"})
_CASE_TYPE = re.compile(r"(?:^|;)\s*Type:\s*([^;]+)", re.I)
_PAGES = re.compile(r'id="TotalPageCount" value="(\d+)"')
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)


def _text(cell: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", cell)).split())


def criteria(day: date) -> str:
    """The q value of a one-day search, as the site's own redirect writes it."""
    when = day.strftime("%m/%d/%Y")
    inner = quote(urlencode({"startdate": when, "enddate": when}), safe="")
    return quote(inner, safe="")


def parse_page(text: str) -> tuple[int, list[dict[str, str]]] | None:
    """(the search's page count, one dict per party row); None when the answer is not a
    results page or its columns are not the expected ones."""
    pages = _PAGES.search(text)
    start = text.find('<th class="party-name"')
    if pages is None or start < 0:
        return None
    table = text[start : text.find("</table>", start)]
    head = tuple(_text(h) for h in re.findall(r"<th[^>]*>(.*?)</th>", table, re.S))
    if head[: len(_HEADER)] != _HEADER:
        return None
    body = table[table.find("<tbody") :] if "<tbody" in table else ""
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.S):
        cells = [_text(c) for c in _CELL.findall(tr)]
        if len(cells) < len(_HEADER):
            continue
        rows.append(dict(zip(_HEADER, cells, strict=False)))
    return int(pages.group(1)), rows


def is_empty_day(text: str, day: date) -> bool:
    """The site's own answer for a day without records: zero pages, its "No Results Found"
    line, and the form showing this day as both dates."""
    when = re.escape(day.strftime("%m/%d/%Y"))
    pages = _PAGES.search(text)
    return (
        pages is not None and int(pages.group(1)) == 0
        and '<p class="no-results">No Results Found</p>' in text
        and all(re.search(rf'value="{when}" id="{box}"', text)
                for box in ("StartDateTextBox", "EndDateTextBox"))
    )  # fmt: skip


def merge_rows(rows: list[dict[str, str]], type_ids: dict[str, str]) -> list[dict[str, Any]]:
    """Documents from the party rows: one per type, year and number, parties in row order on
    the side their party type gives."""
    docs: dict[str, dict[str, Any]] = {}
    for r in rows:
        case = _CASE_TYPE.search(r["Comment"])
        if case and case.group(1).strip().upper() in EXCLUDED_CASE_TYPES:
            continue
        name = r["Type"]
        code = type_ids.get(name.upper(), name)
        year, num = r["Year"], r["Doc #"]
        key = f"{code}-{year}-{num}"
        doc = docs.get(key)
        if doc is None:
            legal = [x for x in (r["Municipality"], r["Comment"]) if x]
            doc = {"number": f"{year}-{num}", "key": key, "filed": r["Date Recorded"],
                   "code": code, "book": r["Liber"] or None, "page": r["Page"] or None,
                   "legal": legal, "grantors": [], "grantees": [], "satisfied": []}  # fmt: skip
            docs[key] = doc
        for line in (r["Municipality"], r["Comment"]):
            if line and line not in doc["legal"]:
                doc["legal"].append(line)
        party = r["Party Name"]
        side = "grantees" if r["Party Type"].upper() in GRANTEE_PARTY_TYPES else "grantors"
        if party and party not in doc[side]:
            doc[side].append(party)
        if party and r["Sat"].upper() == "S" and party not in doc["satisfied"]:
            doc["satisfied"].append(party)
    return list(docs.values())


class DutchessClerk(DayIndexAdapter):
    """Base class: dutchess_clerk_adapters() makes one subclass per config."""

    source_id: ClassVar[str] = PLATFORM
    pii_fields: ClassVar[tuple[str, ...]] = ("grantors", "grantees", "legal", "satisfied")
    # Type name (upper case) -> code, for the mapped and the excluded codes alike.
    type_ids: ClassVar[dict[str, str]] = {}

    @classmethod
    def record_id(cls, d: Mapping[str, Any]) -> str:
        """Type, year and number: a deed and a mortgage of one day can both be 2017-26."""
        return str(d["key"])

    @property
    def search_url(self) -> str:
        return f"{self.config.base_url}Search.aspx"

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        q = criteria(day)
        rows: list[dict[str, str]] = []
        n_pages, n = 1, 1
        while n <= n_pages:
            url = f"{self.search_url}?q={q}&page={n}"
            text = self.page(url, self.client.get(url))
            if n == 1 and is_empty_day(text, day):
                return DaySearch(total=0, unit="party rows", read=0, cap=None, pages=1, docs=[])
            parsed = parse_page(text)
            if parsed is None:
                raise SearchRefused(f"{self.source_id}: page {n} of {day} is not a results page")
            count, part = parsed
            if n == 1:
                n_pages = count if all_pages else 1
            elif count != n_pages and all_pages:
                raise SearchRefused(f"{self.source_id}: {day} changed from {n_pages} to "
                                    f"{count} pages while it was read")  # fmt: skip
            rows.extend(part)
            n += 1
        docs = merge_rows(rows, self.type_ids)
        return DaySearch(total=len(rows), unit="party rows", read=len(rows), cap=None,
                         pages=n - 1, docs=docs)  # fmt: skip


def dutchess_clerk_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: dutchess_clerk. A row
    names its type, so each class gets the name -> code map of the config's codes and
    exclude_codes (an excluded type must be recognised to be dropped)."""
    out = []
    for d in platform_configs(PLATFORM):
        cfg = load_config(d)
        names = {str(c): str(v.get("name") or c) for c, v in (d.get("codes") or {}).items()}
        names.update({str(c): str(n) for c, n in (d.get("exclude_codes") or {}).items()})
        ids = {n.upper(): c for c, n in names.items()}
        name = "DutchessClerk_" + cfg.source_id.replace(".", "_")
        attrs = {"source_id": cfg.source_id, "config": cfg, "type_ids": ids}
        out.append(type(name, (DutchessClerk,), attrs))
    return tuple(out)
