"""Tyler EagleWeb recorder index read from its result list (Garfield CO, Washington UT): one
generic adapter, one config per county (config/recorders/*.yaml with platform: eagleweb_list).

The site opens on a disclaimer, then a login page with a "Public Login" button that posts
guest=true: no user id, no password, no CAPTCHA (guest sessions: docs/sources/access-rulings.md).
One partition is one recording day:

    GET  web/splash.jsp, web/login.jsp   the disclaimer and the login page
    POST web/loginPOST.jsp...            submit=Public Login, guest=true: the search form
    POST eagleweb/docSearchPOST.jsp      <date_field>Start = End = the day, every document type,
                                         no name: "*N results" and the first 100 rows
    GET  eagleweb/docSearchResults.jsp?searchId=S&page=P   the other pages

One session serves many days; a page that is not a result page means it expired, and the search
logs in again once. A row gives the type name, the document number, the recording time, the
numbers of related documents, both parties and a legal or subdivision line. Each side's parties
are one ", "-joined list. name_style in the config says how a county writes a person:

    last_comma_first   "SMITH, JOHN, DOE, JANE": pair_names joins a one-word last name with
                       the part after it (2026-12-22: 83 of 84 Garfield sides read this way
                       equal the detail page's); a side it had to guess gets a
                       party_list_split_ambiguous data_issue
    plain              "SMITH JOHN, DOE JANE": every comma separates two parties

The detail page of each document lists one party per row, but costs one more request per
document. pa.chester (tyler_eagleweb.py) is the same product with other row labels, keyed by
book and page.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterator, Mapping
from datetime import date
from typing import Any, ClassVar

from equity.adapters.base import Fetched, NormalizedRow
from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused, load_config
from equity.adapters.recorder_platform import platform_configs
from equity.adapters.rows import RecordContext
from equity.adapters.tyler_eagleweb import ORG_TAILS, PERSON_TAILS
from equity.matching.orgs import classify, clean

PLATFORM = "eagleweb_list"
NAME_STYLES = ("last_comma_first", "plain")
MAX_PAGES = 100

_LOGIN_ACTION = re.compile(r'action="\.\./web/(loginPOST\.jsp[^"]*)"')
_TYPE_TOTAL = re.compile(r'name="docTypeTotal"\s+value="(\d+)"')
_TOTAL = re.compile(r">\s*\*?\s*([\d,]+)\s+results?\b", re.I)
_NONE = re.compile(r"No\s+(?:results|documents|items|records)\b[^<]{0,40}found", re.I)
_SEARCH_ID = re.compile(r"docSearchResults\.jsp\?searchId=(\d+)")
_ROW = re.compile(r'<tr class="(?:odd|even)">')
_TYPE_NUMBER = re.compile(r"<strong>\s*<a [^>]*>(.*?)<br\s*/?>\s*([^<]*)</a>\s*</strong>", re.S)
_FILED = re.compile(r"\b(\d{2}/\d{2}/\d{4})\b")
_RELATED = re.compile(r"Related:\s*(?:</b>)?([^<]*)")
_GRANTOR = re.compile(r"(?:Grantor|From):\s*(?:</b>|<b>)(.*?)(?:</td>|</b>)", re.S)
_GRANTEE = re.compile(r"(?:Grantee|To):\s*(?:</b>|<b>)(.*?)(?:</td>|</b>)", re.S)
_LEGAL = re.compile(r"(?:Legal|Subdivision):\s*(?:</b>)?(.*?)</td>", re.S)
_TRUSTEE = re.compile(r"\bTRUSTEES?$", re.I)
_TAG = re.compile(r"<[^>]+>")


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def parse_total(page: str) -> int | None:
    m = _TOTAL.search(page)
    if m is not None:
        return int(m.group(1).replace(",", ""))
    return 0 if _NONE.search(page) else None


def _is_org(part: str) -> bool:
    """A company by its words; "JANE TRUSTEE" after a last name is still a person."""
    return classify(part).party_kind == "org" and not _TRUSTEE.search(part)


def pair_names(joined: str) -> tuple[list[str], bool]:
    """'SMITH, JOHN A, ACME BANK, DE LA CRUZ, ANA' -> the names, and whether one was a guess.

    A last name is one word, so a one-word part takes the next part as its first name unless
    that is a company. A two-word part takes a next part of one or two words (DE LA, VAN DYKE)
    when neither is a company: a guess, as is a one-word part left alone. Longer parts stand
    alone."""
    parts = [p.strip() for p in joined.split(",") if p.strip()]
    names: list[str] = []
    guessed = False
    i = 0
    while i < len(parts):
        name = parts[i]
        words = len(name.split())
        after = parts[i + 1] if i + 1 < len(parts) else None
        tails = ORG_TAILS
        i += 1
        if classify(name).party_kind != "org" and clean(name) != "MERS" and words <= 2:
            room = 4 if words == 1 else 2
            if (
                after is not None
                and len(after.split()) <= room
                and not _is_org(after)
                and clean(after) not in ORG_TAILS
            ):
                guessed = guessed or words == 2
                name, tails = f"{name}, {after}", PERSON_TAILS
                i += 1
            elif words == 1:
                guessed = True
        while i < len(parts) and clean(parts[i]) in tails:
            name = f"{name}, {parts[i]}"
            i += 1
        names.append(name)
    return names, guessed


def parties(joined: str, style: str) -> tuple[list[str], bool]:
    """The names of one side, and whether the split had to guess."""
    if style == "last_comma_first":
        names, ambiguous = pair_names(joined)
    else:
        names, ambiguous = [p.strip() for p in joined.split(",") if p.strip()], False
    return list(dict.fromkeys(names)), ambiguous


def parse_rows(page: str, style: str) -> list[dict[str, Any]]:
    """One document per result row, in the day-index shape."""
    docs = []
    for row in _ROW.split(page)[1:]:
        head = _TYPE_NUMBER.search(row)
        if head is None:
            continue
        body = row[head.end() :]
        filed = _FILED.search(_text(body))
        related = _RELATED.search(body)
        sides = []
        guessed = False
        for pattern in (_GRANTOR, _GRANTEE):
            m = pattern.search(body)
            names, ambiguous = parties(_text(m.group(1)) if m else "", style)
            sides.append(names)
            guessed = guessed or ambiguous
        legal = _LEGAL.search(body)
        line = _text(legal.group(1)) if legal else ""
        docs.append({
            "number": _text(head.group(2)),
            "filed": filed.group(1) if filed else "",
            "code": _text(head.group(1)).upper(),
            "book": None,
            "page": None,
            "legal": [line] if line else [],
            "grantors": sides[0],
            "grantees": sides[1],
            "refs": [r.strip() for r in _text(related.group(1)).split(",") if r.strip()]
            if related else [],
            "split_ambiguous": guessed,
        })  # fmt: skip
    return docs


class EagleWebList(DayIndexAdapter):
    """Base class: eagleweb_list_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM
    date_field: ClassVar[str] = "RecordingDateID"
    name_style: ClassVar[str] = "plain"

    _type_total: str | None = None

    def new_session(self) -> None:
        """Keep the guest session between days; search() logs in again when it has expired."""

    def _login(self) -> None:
        if self._transport is not None:
            self._transport.jar.clear()
        base = self.config.base_url
        splash, login = base + "web/splash.jsp", base + "web/login.jsp"
        self.page(splash, self.client.get(splash))
        action = _LOGIN_ACTION.search(self.page(login, self.client.get(login)))
        if action is None:
            raise SearchRefused(f"{self.source_id}: no public login form")
        url = base + "web/" + html.unescape(action.group(1))
        fields = {"submit": "Public Login", "guest": "true"}
        form = self.page(url, self.client.post_form(url, fields))
        types = _TYPE_TOTAL.search(form)
        if f'name="{self.date_field}Start"' not in form or types is None:
            raise SearchRefused(f"{self.source_id}: the public login did not open the search")
        self._type_total = types.group(1)

    def _first(self, day: date) -> tuple[str, int]:
        url = self.config.base_url + "eagleweb/docSearchPOST.jsp"
        us = day.strftime("%m/%d/%Y")
        for _ in range(2):
            if self._type_total is None:
                self._login()
            fields = {f"{self.date_field}Start": us, f"{self.date_field}End": us,
                      "AllDocuments": "ALL", "docTypeTotal": self._type_total or ""}  # fmt: skip
            page = self.page(url, self.client.post_form(url, fields))
            total = parse_total(page)
            if total is not None:
                return page, total
            self._type_total = None  # expired: log in again once
        raise SearchRefused(f"{self.source_id}: no result count in the answer to {day}")

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        page, total = self._first(day)
        docs = parse_rows(page, self.name_style)
        pages = 1
        found = _SEARCH_ID.search(page)
        while all_pages and len(docs) < total and found is not None and pages < MAX_PAGES:
            pages += 1
            url = (f"{self.config.base_url}eagleweb/docSearchResults.jsp"
                   f"?searchId={found.group(1)}&page={pages}")  # fmt: skip
            more = parse_rows(self.page(url, self.client.get(url)), self.name_style)
            if not more:
                break
            docs += more
        us = day.strftime("%m/%d/%Y")
        if any(d["filed"] and d["filed"] != us for d in docs):
            raise SearchRefused(f"{self.source_id}: the answer to {day} lists another day")
        return DaySearch(total=total, unit="documents", read=len(docs), cap=None,
                         pages=pages, docs=docs)  # fmt: skip

    def _document(
        self, fetched: Fetched, today: date, d: Mapping[str, Any]
    ) -> Iterator[NormalizedRow]:
        yield from super()._document(fetched, today, d)
        if d.get("split_ambiguous"):
            number = str(d["number"])
            ctx = RecordContext(fetched, self.config.county_fips, number or "no-number",
                                "recorder_document", dict(d))  # fmt: skip
            yield ctx.fact("data_issue", issue_code="party_list_split_ambiguous",
                           target_table="instrument_party",
                           detail={"number": number})  # fmt: skip


def eagleweb_list_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: eagleweb_list."""
    out: list[type[DayIndexAdapter]] = []
    for d in platform_configs(PLATFORM):
        cfg = load_config(d)
        style, field = str(d["name_style"]), str(d["date_field"])
        if style not in NAME_STYLES:
            raise ValueError(f"config/recorders/{cfg.source_id}.yaml: name_style {style} is not "
                             f"one of {NAME_STYLES}")  # fmt: skip
        out.append(type("EagleWebList_" + cfg.source_id.replace(".", "_"), (EagleWebList,),
                        {"source_id": cfg.source_id, "config": cfg, "date_field": field,
                         "name_style": style}))  # fmt: skip
    return tuple(out)
