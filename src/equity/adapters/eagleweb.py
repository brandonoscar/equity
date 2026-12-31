"""Tyler EagleWeb recorder index (WA, CO, MT, NM, UT, WY, CA): one generic adapter, one config
per county (config/recorders/*.yaml with platform: eagleweb).

A county's site (<host>/<app>/web/, e.g. /recorder/web/) opens on a liability disclaimer, then
a login page with two forms: a subscriber login (user ID and password, not used) and a
"Public Login" button that posts guest=true with no password, no account and no CAPTCHA. The
owner allowed such guest sessions on 2026-12-22 where no terms ban automated access. Counties
whose robots.txt disallows the search, that show a CAPTCHA, or whose terms limit automated or
"unrestricted" use are not configured. One partition is one recording day:

    POST web/loginPOST.jsp               submit=Public Login, guest=true: the guest session
                                         (a county may first ask to accept its terms of
                                         usage: web/userContractAcceptPOST.jsp, accept=Accept)
    GET  eagleweb/docSearch.jsp          the document search form (its docTypeTotal)
    POST eagleweb/docSearchPOST.jsp      <recording date>Start = End = the day, AllDocuments
                                         = ALL, no name: "N items found" and the first page of
                                         rows (type, number, recording time, a node id)
    GET  docSearchResults.jsp?searchId=S&page=P   the other pages
    GET  eagleweb/viewDoc.jsp?node=...   one per document: its grantors and grantees, one per
                                         row, the documents it relates to and its legal lines

The result list joins a side's parties with commas and writes each name "LAST, FIRST", so a
list line cannot be split into parties without guessing; the detail page lists one party per
row, which is why every document costs one more request. Types are keyed by name (as the
county's search shows them); a type not in the config loads as OTHER.
"""

from __future__ import annotations

import html
import re
from datetime import date
from html.parser import HTMLParser
from typing import Any, ClassVar
from urllib.parse import urljoin

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused
from equity.adapters.day_index import platform_adapters as _platform_adapters
from equity.adapters.recorder_platform import challenge_marker

PLATFORM = "eagleweb"
MAX_PAGES = 200

_TOTAL = re.compile(r"(\d[\d,]*)\s+items?\s+found", re.I)
# A day with one document says so in words (Kane UT 2026-02-18: "One item found.").
_ONE = re.compile(r"\bOne\s+item\s+found", re.I)
_NONE = re.compile(r"No\s+(?:results|documents|items|records)\s+(?:were\s+)?found", re.I)
_SEARCH_ID = re.compile(r"docSearchResults\.jsp\?searchId=(\d+)")
# A row opens with a cell <td><strong>TYPE<br/>NUMBER</strong>; the type and number are a link to
# the document on some counties, plain text on others (the link is then in the next cell).
_ROW = re.compile(r"<td>\s*<strong>(.*?)</strong>", re.S)
_NODE = re.compile(r"viewDoc\.jsp\?node=([A-Za-z0-9_-]+)")
_BR = re.compile(r"<br\s*/?>", re.I)
_DOC_TYPE_TOTAL = re.compile(
    r'name="docTypeTotal"[^>]*value="(\d+)"|value="(\d+)"[^>]*name="docTypeTotal"'
)
# The recording-date pair is named RecDateIDStart/End, RecordingDateIDStart/End, RecDateStart/End
# recordingDateIDStart/End or FiledDateIDStart/End, by county; the form names it.
_DATE_FIELD = re.compile(r'name="((?:[Rr]ec(?:ording)?|Filed)Date(?:ID)?)Start"')
_CONTRACT = re.compile(r'action="[^"]*userContractAcceptPOST\.jsp"')
_CONTRACT_VERSION = re.compile(r'name="version"\s+value="([^"]*)"')
_TAG = re.compile(r"<[^>]+>")


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def parse_total(page: str) -> int | None:
    m = _TOTAL.search(_text(page))
    if m is not None:
        return int(m.group(1).replace(",", ""))
    if _ONE.search(_text(page)):
        return 1
    return 0 if _NONE.search(_text(page)) else None


def parse_rows(page: str) -> list[dict[str, str]]:
    """One dict per result row: node, type name, number. (The day searched is the recording
    date; rows write the time in two formats, so it is not read from the row.)"""
    rows = []
    seen = set()
    for m in _ROW.finditer(page):
        node = _NODE.search(m.group(1)) or _NODE.search(page, m.end(), m.end() + 4000)
        parts = _BR.split(m.group(1), maxsplit=1)
        if node is None or len(parts) != 2 or node.group(1) in seen:
            continue
        seen.add(node.group(1))
        rows.append({"node": node.group(1), "type": _text(parts[0]).upper(),
                     "number": _text(parts[1])})  # fmt: skip
    return rows


# A detail page lays its parties and legal lines out in small tables whose column labels (or,
# failing that, the nearest heading or legend) say what they hold. Counties differ: "Grantor" and
# "Grantee" columns, "From" and "To" columns, role columns ("Trustee signor") under a "Grantors"
# heading, "Calculated Legal" or "Parcel Number" columns.
_SIDES = {
    "grantors": {"grantor", "grantors", "grantor(s)", "from", "owner/seller", "seller",
                 "first party"},
    "grantees": {"grantee", "grantees", "grantee(s)", "to", "buyer/second party", "buyer",
                 "second party"},
    "refs": {"related", "related information", "related documents", "recording number",
             "entry number", "document number", "reception number", "instrument number", "af#",
             "related document #", "related auditor's #"},
    "legal": {"legal", "legals", "legal data", "legal description", "calculated legal", "parcel",
              "parcel number", "parcel id", "apn", "subdivision", "lot", "block", "section",
              "township", "range", "quarter", "tract"},
}  # fmt: skip
_SKIP = {"book", "page", "account number", "vesting deed", "pages", "# of pages"}
_NAMES = {"names", "parties"}  # a legend over a first-party and a second-party column


def _side(label: str) -> str | None:
    key = " ".join(label.lower().replace(":", " ").split())
    return next((side for side, names in _SIDES.items() if key in names), None)


class _Tables(HTMLParser):
    """The innermost tables of a page: their rows of (tag, text) cells and the heading or legend
    before them."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.done: list[tuple[str, list[list[tuple[str, str]]]]] = []
        self._stack: list[dict[str, Any]] = []
        self._heading = ""
        self._capture: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table":
            if self._stack:
                self._stack[-1]["parent"] = True
            self._stack.append({"rows": [], "heading": self._heading, "parent": False,
                                "cell": None})  # fmt: skip
        elif tag == "tr" and self._stack:
            self._stack[-1]["rows"].append([])
        elif tag in ("td", "th") and self._stack and self._stack[-1]["rows"]:
            cell = [tag, []]
            self._stack[-1]["rows"][-1].append(cell)
            self._stack[-1]["cell"] = cell
        elif tag in ("h2", "h3", "h4", "legend"):
            self._capture = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "table" and self._stack:
            t = self._stack.pop()
            if not t["parent"]:
                rows = [[(c[0], " ".join("".join(c[1]).replace("\xa0", " ").split()))
                         for c in r] for r in t["rows"]]  # fmt: skip
                self.done.append((t["heading"], rows))
        elif tag in ("td", "th") and self._stack:
            self._stack[-1]["cell"] = None
        elif tag in ("h2", "h3", "h4", "legend") and self._capture is not None:
            self._heading = " ".join("".join(self._capture).split())
            self._capture = None
        elif tag == "fieldset":
            self._heading = ""

    def handle_data(self, data: str) -> None:
        if self._capture is not None:
            self._capture.append(data)
        elif self._stack and self._stack[-1]["cell"] is not None:
            self._stack[-1]["cell"][1].append(data)


# Other counties lay a document out as labelled fields: <span class="fieldLabel">Grantors</span>
# <br/><span class="field"><span class="text">NAME<br/>NAME</span></span>.
_FIELD = re.compile(
    r'<span class="fieldLabel"[^>]*>([^<]+)</span>\s*(?:<br\s*/?>)?\s*'
    r'<span class="field"[^>]*>\s*<span[^>]*>(.*?)</span>\s*</span>',
    re.S,
)


def _by_place(done: list[tuple[str, list[list[tuple[str, str]]]]]) -> dict[tuple[int, int], str]:
    """Party columns read by place: Broomfield CO heads them by role, per type ("DEBTOR",
    "SECURED PARTY"; "SIGNER", "PARTY NAMED"; "ALL", "ALL") under a "Names" legend, either as
    one two-column table or as two one-column tables. The first column is the first party,
    the second the second party; any other count of columns there is left unread."""
    cols: list[tuple[int, int]] = []  # (table, column) of unlabelled party columns, in order
    group: list[list[tuple[int, int]]] = []
    for n, (heading, rows) in enumerate(done):
        head = next((r for r in rows if r and all(t == "th" for t, _ in r)), None)
        named = heading.strip().lower() in _NAMES and _side(heading) is None and head is not None
        if not named:
            if cols:
                group.append(cols)
            cols = []
            continue
        cols += [(n, i) for i, (_, label) in enumerate(head or ()) if _side(label) is None]
    if cols:
        group.append(cols)
    return {
        c: side
        for g in group
        if len(g) == 2
        for c, side in zip(g, ("grantors", "grantees"), strict=True)
    }


# Fields and columns some counties add (Sanpete UT): the price or the sum secured, the date the
# document was signed, and the parcels it is indexed on.
_AMOUNT = {"consideration", "consideration amount"}
_EXECUTED = {"document date", "instrument date"}
_PARCEL = {"parcel number", "parcel id", "apn"}


def parse_extras(page: str) -> dict[str, Any]:
    """A detail page's amount and document date (as printed, or None) and its parcel numbers."""
    out: dict[str, Any] = {"amount": None, "executed": None, "parcels": []}
    for label, value in _FIELD.findall(page):
        name, v = " ".join(_text(label).lower().replace(":", " ").split()), _text(value)
        key = "amount" if name in _AMOUNT else "executed" if name in _EXECUTED else None
        if key is not None and v and out[key] is None:
            out[key] = v
    tables = _Tables()
    tables.feed(page)
    for _, rows in tables.done:
        head = next((i for i, r in enumerate(rows) if r and all(t == "th" for t, _ in r)), None)
        if head is None:
            continue
        cols = [i for i, (_, v) in enumerate(rows[head]) if v.strip().lower() in _PARCEL]
        for row in rows[head + 1 :]:
            for i in cols:
                if i < len(row) and row[i][1] and row[i][1] not in out["parcels"]:
                    out["parcels"].append(row[i][1])
    return out


def _role_columns(
    done: list[tuple[str, list[list[tuple[str, str]]]]],
) -> dict[tuple[int, int], str]:
    """Party columns headed only by a role, with no "Names" legend: Lassen CA heads them per
    type ("Debtor", "Creditor"; "Taxpayer Named", "Taxing Authority"; "Decedent", "Petitioner
    And or Beneficiaries") as two one-column tables side by side, under no heading or legend.
    The first such pair on the page (or one two-column table) is read by place, first column
    first party. Used only for a page where no column or field named a side's parties."""

    def roles(heading: str, rows: list[list[tuple[str, str]]]) -> list[str] | None:
        head = next((r for r in rows if r and all(t == "th" for t, _ in r)), None)
        if head is None or heading.strip():  # under a heading or legend: not this layout
            return None
        labels = [v for _, v in head]
        if any(not v or _side(v) is not None or v.lower() in _SKIP for v in labels):
            return None
        return labels

    for n, (heading, rows) in enumerate(done):
        labels = roles(heading, rows)
        if labels is None:
            continue
        if len(labels) == 2:
            return {(n, 0): "grantors", (n, 1): "grantees"}
        if len(labels) == 1 and n + 1 < len(done):
            nxt = roles(*done[n + 1])
            if nxt is not None and len(nxt) == 1:
                return {(n, 0): "grantors", (n + 1, 0): "grantees"}
        return {}
    return {}


def parse_detail(page: str) -> dict[str, list[str]]:
    """A document's detail page: grantors, grantees, related numbers, legal lines."""
    out: dict[str, list[str]] = {"grantors": [], "grantees": [], "refs": [], "legal": []}
    tables = _Tables()
    tables.feed(page)
    place = _by_place(tables.done)
    for n, (heading, rows) in enumerate(tables.done):
        head = next((i for i, r in enumerate(rows) if r and all(t == "th" for t, _ in r)), None)
        if head is None:
            continue
        labels = [v for _, v in rows[head]]
        for row in rows[head + 1 :]:
            for i, (tag, value) in enumerate(row):
                label = labels[i] if i < len(labels) else ""
                if tag != "td" or not value or label.lower() in _SKIP:
                    continue
                side = _side(label) or _side(heading) or place.get((n, i))
                if side is not None and value not in out[side]:
                    out[side].append(value)
    for label, value in _FIELD.findall(page):
        name = _text(label)
        side = _side(name)
        if side is None or (side == "refs" and "related" not in name.lower()):
            continue  # a field's "Document Number" is the document itself, not a reference
        for piece in _BR.split(value):
            v = _text(piece)
            if v and v not in out[side]:
                out[side].append(v)
    if not out["grantors"] and not out["grantees"]:
        for (n, i), side in _role_columns(tables.done).items():
            rows = tables.done[n][1]
            head = next(j for j, r in enumerate(rows) if r and all(t == "th" for t, _ in r))
            for row in rows[head + 1 :]:
                if i < len(row) and row[i][0] == "td" and row[i][1] and row[i][1] not in out[side]:
                    out[side].append(row[i][1])
    return out


class EagleWeb(DayIndexAdapter):
    """Base class: eagleweb_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM

    def _get(self, url: str) -> str:
        return self.page(url, self.client.get(url))

    def _post(self, url: str, fields: dict[str, str]) -> str:
        return self.page(url, self.client.post_form(url, fields))

    def _login(self) -> None:
        web = urljoin(self.config.base_url, "web/")
        self._get(web)  # the splash page opens the session (some counties need its cookie)
        landed = self._post(web + "loginPOST.jsp", {"submit": "Public Login", "guest": "true"})
        if _CONTRACT.search(landed):
            version = _CONTRACT_VERSION.search(landed)
            accept = {"accept": "Accept", "version": version.group(1) if version else ""}
            self._post(web + "userContractAcceptPOST.jsp", accept)

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        eagle = urljoin(self.config.base_url, "eagleweb/")
        self._login()
        form = self._get(eagle + "docSearch.jsp")
        total_types = _DOC_TYPE_TOTAL.search(form)
        field = _DATE_FIELD.search(form)
        if field is None or total_types is None:
            raise SearchRefused(f"{self.source_id}: the search page has no recording-date form")
        us = day.strftime("%m/%d/%Y")
        answer = self._post(eagle + "docSearchPOST.jsp", {
            f"{field.group(1)}Start": us, f"{field.group(1)}End": us, "AllDocuments": "ALL",
            "docTypeTotal": total_types.group(1) or total_types.group(2)})  # fmt: skip
        total = parse_total(answer)
        if total is None:
            raise SearchRefused(f"{self.source_id}: no result count in the answer to {day}")
        rows = parse_rows(answer)
        sid = _SEARCH_ID.search(answer)
        pages = 1
        while all_pages and len(rows) < total and sid is not None and pages < MAX_PAGES:
            pages += 1
            got = parse_rows(self._get(f"{eagle}docSearchResults.jsp?searchId={sid.group(1)}"
                                       f"&page={pages}"))  # fmt: skip
            new = [r for r in got if r["node"] not in {x["node"] for x in rows}]
            if not new:
                break
            rows += new
        docs: list[dict[str, Any]] = []
        failed = 0
        seen_types: set[str] = set()
        for r in rows:
            if self.config.is_excluded(r["type"]):
                continue  # never read: dropped before anything is stored
            if not all_pages:
                # a sample (fixtures, health): one detail page per type
                if r["type"] in seen_types:
                    continue
                seen_types.add(r["type"])
            filed = day.strftime("%m/%d/%Y")
            url = f"{eagle}viewDoc.jsp?node={r['node']}"
            resp = self.client.get(url)
            text = resp.content.decode("utf-8", "replace")
            if (resp.status == 404 or resp.status >= 500) and challenge_marker(text) is None:
                # One document's page fails (Box Elder's DOC1746S29: HTTP 500, DOC1746S30:
                # 404; a 403 or 429 still stops the build): the document
                # is kept from its result row (number, type, day) with a data issue, not
                # retried; too many such pages refuse the day below.
                failed += 1
                docs.append({"number": r["number"], "filed": filed, "code": r["type"],
                             "book": None, "page": None, "legal": [], "grantors": [],
                             "grantees": [], "refs": [],
                             "detail_error": f"HTTP {resp.status}"})  # fmt: skip
                continue
            detail = self.page(url, resp)
            d = parse_detail(detail)
            docs.append({"number": r["number"], "filed": filed, "code": r["type"],
                         "book": None, "page": None,
                         "legal": [" ".join(d["legal"])] if d["legal"] else [],
                         "grantors": d["grantors"], "grantees": d["grantees"],
                         "refs": d["refs"], **parse_extras(detail)})  # fmt: skip
        if failed > max(2, len(docs) // 10):
            raise SearchRefused(f"{self.source_id}: {day}: {failed} of {len(docs)} document "
                                "pages failed")  # fmt: skip
        # A detail layout the parser does not read: refuse rather than store no parties.
        # Counted on typed instruments only (a code mapped to a doc type other than OTHER:
        # deeds, mortgages, liens always name parties); a batch of back-scanned images typed
        # OTHER (Tooele's 2017-01-01: 1,055 "SCANNED IMAGES" with legal lines only) is not
        # a broken layout.
        typed = [d for d in docs if (spec := self.config.codes.get(str(d["code"]))) is not None
                 and spec.doc_type != "OTHER" and "detail_error" not in d]  # fmt: skip
        if all_pages and len(typed) >= 5 and not any(d["grantors"] or d["grantees"]
                                                     for d in typed):  # fmt: skip
            raise SearchRefused(f"{self.source_id}: {day}: no party read from {len(typed)} "
                                "detail pages of typed instruments")  # fmt: skip
        return DaySearch(total=total, unit="documents", read=len(rows), cap=None,
                         pages=pages, docs=docs)  # fmt: skip


def eagleweb_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: eagleweb."""
    return _platform_adapters(PLATFORM, EagleWeb, "EagleWeb_")
