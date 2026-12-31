"""DTS PAXWorld ("Public Access", Document Technology Systems) recorder index: one generic
adapter, one config per county (config/recorders/*.yaml with platform: dts_paxworld).

A county's site (<host>/PAXWorld/) is ASP.NET: a disclaimer page whose button posts the page's
own form, then the search page as "guest" (no account: loginRequired is 'False' in the page;
where a county turns it on the adapter stops). The search page prints a session id and ticket
that the page's JSON API takes. One partition is one recording day:

    GET  .                  the disclaimer page
    POST .                  its form, blank user name and password: the search page
                            (a site with no disclaimer answers the GET with the search page)
    POST api/SearchDetail   the day as both dates with no name, SearchTypeResults=Detail:
                            {recordsTotal, aaData: [[row, reference id, HTML block], ...]}

One session serves many days: the disclaimer is posted again only when an answer is not the
API's, and once more to confirm an empty weekday. A page holds up to 2,000 documents, the
largest page the site offers. The API's range runs to midnight after the last date, so rows
recorded at 12:00 AM of the next day are left to that day.

A document's block names its instrument number, recording and signing dates, type, status
(Verified, Not Verified, Corrected), consideration (where the county keeps one), parties under
labels that depend on the type (Grantor/Grantee, Mortgagor/Mortgagee, Assignor/Assignee,
Debtor/Secured Party, Direct/Indirect Party, Indexed Name, Developer Name), the legal
description as labelled fields, and "Marginal": the documents tied to it either way in time,
each with a short type code. Only an earlier document with a code in the config's
`cited_codes` (mortgages, financing statements, federal tax liens) becomes an instrument ref,
and only for a type that has a ref. `parcel` names the legal field (or fields) that carry the
county's parcel number, where a parcel source with the same number exists.

Three more config keys, for what differs between counties (all read from live rows):
    book_page_key: true    the clerk cites documents by book and page ("OR 512 88"): a document
                           that prints one is keyed by it, so that a citation finds it.
    fee_codes: [DEED]      types whose Consideration is the conveyance fee, not the price: the
                           value stays in the raw record as "fee" and is never an amount.
    retype: {LIEN: {pattern: ..., code: ...}}   a generic type whose second side names what it
                           is (a homeowners association's lien): it takes the other code.
A "3rd Party" (the borrower on an assignment) is kept with the role `other`.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, ClassVar

from equity.adapters.base import Fetched, NormalizedRow
from equity.adapters.day_index import (
    DayIndexAdapter,
    DaySearch,
    SearchRefused,
    load_config,
)
from equity.adapters.http import Response
from equity.adapters.recorder_platform import (
    ChallengeError,
    party_rows,
    platform_configs,
    us_date,
)
from equity.adapters.rows import RecordContext, canonical_json

PLATFORM = "dts_paxworld"
PAGE_SIZE = 2000  # the largest page in the site's own page-size list
MAX_PAGES = 10
NOT_VERIFIED = "Not Verified"

FIRST_LABELS = frozenset({"Grantor", "Mortgagor", "Assignor", "Debtor", "Direct Party", "Direct",
                          "Indexed Name", "Developer Name"})  # fmt: skip
SECOND_LABELS = frozenset({"Grantee", "Mortgagee", "Assignee", "Secured Party", "Indirect Party",
                           "Indirect", "Mortagee", "Lendor"})  # fmt: skip
THIRD_LABEL = "3rd Party"

_HIDDEN = re.compile(r'<input type="hidden" name="([^"]+)"[^>]*? value="([^"]*)"')
_LOGIN = re.compile(r"var loginRequired = '(\w+)'")
_SESSION = re.compile(r"'(SessionId|SessionTicket)':'([^']+)'")
# A label opens a table cell or a span (some after non-breaking spaces or inside a link), and
# its value runs to the next label or the end of the cell or span.
_FIELD = re.compile(
    r"<(?:td|span)[^>]*>(?:&nbsp;?|\s)*(?:<a\b[^>]*>)?<b>\s*([^<]*?)\s*:?\s*</b>(.*?)</(?:td|span)>",
    re.S,
)
# A second label inside the same cell ("Recorded: 6/2/2025 8:50:40 AM   Status: Verified").
_INNER = re.compile(r"<b>\s*([^<]*?)\s*:\s*</b>")
_TAG = re.compile(r"<[^>]+>")
_CITED = re.compile(r"([^(),]*?)\s*\(([^()]*)\)")
_BOOK_PAGE = re.compile(r"([A-Z]+) (\d+) (\d+)")
_WHEN = ("%m/%d/%Y %I:%M:%S %p", "%b %d %Y %I:%M%p")


@dataclass(frozen=True)
class PaxExtra:
    """What a PAXWorld config adds to a day index's: the marginal codes a ref may cite,
    the legal field that holds the parcel number with the shape of a number that joins, and
    the three county differences the module text names."""

    cited_codes: frozenset[str]
    parcel_label: str | tuple[str, ...] | None
    parcel_pattern: re.Pattern[str] | None
    book_page_key: bool = False
    fee_codes: frozenset[str] = frozenset()
    retype: Mapping[str, tuple[re.Pattern[str], str]] = field(default_factory=dict)


def _labels(value: Any) -> tuple[str, ...]:
    return tuple(str(v) for v in value) if isinstance(value, list) else (str(value),)


def load_extra(d: Mapping[str, Any]) -> PaxExtra:
    parcel = d.get("parcel") or {}
    return PaxExtra(
        frozenset(str(c) for c in d.get("cited_codes") or ()),
        _labels(parcel["label"]) if parcel else None,
        re.compile(str(parcel["pattern"])) if parcel else None,
        bool(d.get("book_page_key", False)),
        frozenset(str(c) for c in d.get("fee_codes") or ()),
        {str(k): (re.compile(str(v["pattern"])), str(v["code"]))
         for k, v in (d.get("retype") or {}).items()},
    )  # fmt: skip


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub("", fragment)).replace("\xa0", " ").split())


def recorded_day(value: str) -> str:
    """'6/2/2025 8:50:40 AM' or 'Feb  8 2021  8:11AM' -> '06/02/2025'; unreadable -> ''."""
    raw = " ".join(value.split())
    for fmt in _WHEN:
        try:
            return datetime.strptime(raw, fmt).replace(tzinfo=UTC).strftime("%m/%d/%Y")
        except ValueError:
            continue
    return ""


def _order(ref: str) -> tuple[int, ...]:
    """'202506020000010' -> (202506020000010,); '2025-123' -> (2025, 123); anything else -> ()."""
    parts = ref.split("-")
    return tuple(int(p) for p in parts) if all(p.isdigit() for p in parts) else ()


def _earlier(ref: str, number: str, book_page: str) -> bool:
    """Whether a cited document was recorded before this one. A clerk who numbers by book and
    page stops at some date: a book and page is earlier than a document that has none."""
    mine, theirs = _BOOK_PAGE.fullmatch(book_page), _BOOK_PAGE.fullmatch(ref)
    if theirs is None:
        a, b = _order(ref), _order(number)
        return mine is None and bool(a) and len(a) == len(b) and a < b
    if mine is None:
        return True
    return mine[1] != theirs[1] or (int(theirs[2]), int(theirs[3])) < (int(mine[2]), int(mine[3]))


def cited(value: str, number: str, codes: frozenset[str], book_page: str | None = None
          ) -> list[str]:  # fmt: skip
    """The earlier documents a Marginal line names under one of `codes`: '202004010026107
    (MTG), 202103010001111 (SAT)'. `book_page` is this document's own book and page ('' for
    none) where documents are keyed by it; None: book-and-page citations carry no number and
    are skipped."""
    out = []
    for ref, code in _CITED.findall(value):
        n = " ".join(ref.split())
        if book_page is None and not n.isdigit():
            continue
        if code.strip() in codes and _earlier(n, number, book_page or ""):
            out.append(n)
    return list(dict.fromkeys(out))


def _fields(block: str) -> Iterator[tuple[str, str]]:
    """Every (label, value) of a block, in page order."""
    for label, raw in _FIELD.findall(block):
        parts = [label, *_INNER.split(raw)]
        yield from zip(parts[::2], parts[1::2], strict=True)


def parse_block(block: str, extra: PaxExtra) -> dict[str, Any]:
    """One document's HTML block as a day_index document dict."""
    fields: dict[str, str] = {}
    legal: list[str] = []
    sides: dict[str, list[str]] = {"grantors": [], "grantees": []}
    third: list[str] = []
    marginal = ""
    for label, raw in _fields(block):
        if label == "Legal Description":
            legal += [t for t in map(_text, re.split(r"<br\s*/?>", raw)) if t]
        elif label == "Marginal":
            marginal = _text(raw)
        elif label in FIRST_LABELS or label in SECOND_LABELS or label == THIRD_LABEL:
            names = (third if label == THIRD_LABEL
                     else sides["grantors" if label in FIRST_LABELS else "grantees"])  # fmt: skip
            for n in _text(raw).split(" / "):
                if n.strip(" /") and n.strip(" /") not in names:
                    names.append(n.strip(" /"))
        else:
            fields.setdefault(label, _text(raw))
    number = fields.get("Instrument", "")
    parcels: list[str] = []
    if extra.parcel_label is not None:
        labels = extra.parcel_label
        tags = (labels,) if isinstance(labels, str) else labels
        rx = re.compile(rf"\b(?:{'|'.join(map(re.escape, tags))}):\s*(\S+)")
        # Several numbers in one field are divided by an escaped comma: '11-111111\\,11-111112'.
        parcels = list(dict.fromkeys(n for line in legal for m in rx.findall(line)
                                     for n in re.split(r"\\?,", m) if n))  # fmt: skip
    code = " ".join(fields.get("Document Type", "").split())
    amount = fields.get("Consideration") or None
    book_page = fields.get("Volume Page", "") if extra.book_page_key else None
    if book_page and not _BOOK_PAGE.fullmatch(book_page):
        book_page = ""
    if code in extra.retype:
        pattern, other = extra.retype[code]
        if any(pattern.search(n) for n in sides["grantees"]):
            code = other
    doc: dict[str, Any] = {
        "number": number,
        "filed": recorded_day(fields.get("Recorded", "")),
        "executed": fields.get("Prepared", ""),
        "code": code,
        "status": fields.get("Status", ""),
        "amount": None if code in extra.fee_codes else amount,
        "book": None,
        "page": None,
        "legal": legal,
        "parcels": parcels,
        "grantors": sides["grantors"],
        "grantees": sides["grantees"],
        "refs": cited(marginal, number, extra.cited_codes, book_page),
    }
    if code in extra.fee_codes and amount:
        doc["fee"] = amount
    if third:
        doc["third"] = third
    if book_page:
        doc["key"] = book_page
        doc["book_type"], doc["book"], doc["page"] = book_page.split(" ")
    return doc


class DtsPaxworld(DayIndexAdapter):
    """Base class: dts_paxworld_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM
    extra: ClassVar[PaxExtra]
    links_parcels: ClassVar[bool] = False  # by the county's own pattern, in _document below

    _session: dict[str, str] | None = None

    def new_session(self) -> None:
        """Kept across days (the search page is half a megabyte); _open() replaces it."""

    def _open(self) -> dict[str, str]:
        super().new_session()
        base = self.config.base_url
        page = self.page(base, self.client.get(base))
        found = dict(_SESSION.findall(page))
        if set(found) == {"SessionId", "SessionTicket"}:
            self._session = found  # no disclaimer page: the site opens on the search page
            return found
        login = _LOGIN.search(page)
        if login is None or login.group(1).lower() != "false":
            raise ChallengeError(f"{self.source_id}: the site asks for a login; not attempted")
        fields = {html.unescape(n): html.unescape(v) for n, v in _HIDDEN.findall(page)}
        fields.update({"txtUsername": "", "txtPassword": ""})
        found = dict(_SESSION.findall(self.page(base, self.client.post_form(base, fields))))
        if set(found) != {"SessionId", "SessionTicket"}:
            raise SearchRefused(f"{self.source_id}: no guest session after the disclaimer")
        self._session = found
        return found

    def _ask(self, day: date, first: int) -> Response:
        s = self._session or self._open()
        us = day.strftime("%m/%d/%Y")
        blank = ("NameOrganization", "LastNameComparison", "FirstNameComparison", "FirstName1",
                 "FirstNameAndOr", "FirstName2", "Consideration1", "Consideration2", "Remarks",
                 "FileNumber", "CategoryDocumentTypes", "CategoryTypes", "LegalParameters",
                 "InstrumentId", "BookType", "Book", "Bookpage", "DocumentId",
                 "InstrumentReferenceIds", "Message", "ParentId", "SavedSearchId",
                 "SearchHistoryId", "FilterWhere", "SearchTypeClient", "GridData")  # fmt: skip
        fields = dict.fromkeys(blank, "") | {
            "Party": "any",
            "RecordedDate1": us,
            "RecordedDate2": us,
            "IncludeCrossReferences": "false",
            "SearchType": "Name",
            "SearchTypeResults": "Detail",
            "FirstRecordNum": str(first),
            "LastRecordNum": str(first + PAGE_SIZE - 1),
            "Draw": "2",
            "Columns": " HTMLBlob ",
            "TotalRecords": "0",
            "IsCountLookupEnabled": "true",
            "OrderBy": " recordeddate asc, instrumentnumber asc ",
            "isDetailPrint": "false",
            "SessionId": s["SessionId"],
            "SessionGuid": s["SessionId"],
            "SessionTicket": s["SessionTicket"],
        }
        return self.client.post_form(self.config.base_url + "api/SearchDetail", fields)

    def _read(self, resp: Response) -> tuple[int, list[str]] | None:
        """(the site's count, the document blocks), or None for anything but the API's answer."""
        if resp.status != 200:
            return None
        try:
            data = json.loads(resp.content)
            data = json.loads(data) if isinstance(data, str) else data
        except ValueError:
            return None
        if not isinstance(data, dict) or "recordsTotal" not in data or data.get("Messages"):
            return None
        rows = [r for r in data.get("aaData") or () if r]
        return int(data["recordsTotal"]), [str(r[2]) for r in rows]

    def _page(self, day: date, first: int) -> tuple[int, list[str]]:
        fresh = self._session is None
        answer = self._read(self._ask(day, first))
        # An expired session, or an empty weekday from an old one: ask once more in a new one.
        if not fresh and (answer is None or (answer[0] == 0 and day.weekday() < 5)):
            self._session = None
            answer = self._read(self._ask(day, first))
        if answer is None:
            raise SearchRefused(f"{self.source_id}: the answer to {day} is not a result list")
        return answer

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        total, blocks = self._page(day, 1)
        pages = 1
        while all_pages and len(blocks) < total and pages < MAX_PAGES:
            _, more = self._page(day, len(blocks) + 1)
            pages += 1
            if not more:
                break
            blocks += more
        us = day.strftime("%m/%d/%Y")
        docs = [parse_block(b, self.extra) for b in blocks]
        docs = [d for d in docs if d["filed"] in ("", us)]
        return DaySearch(total=total, unit="documents", read=len(blocks), cap=None,
                         pages=pages, docs=docs)  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """The shared scrub, and a parcel number that no parcel has."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(super().scrub_fixture(content))
        for d in data["docs"]:
            d["parcels"] = ["0000000000" for _ in d["parcels"][:1]]
            if d.get("third"):
                d["third"] = [pseudonym("name", n) for n in d["third"]]
        return canonical_json(data)

    def stored_docs(self, data: Mapping[str, Any]) -> Iterable[Mapping[str, Any]]:
        """The day's documents. A clerk now and then gives two documents of one day the same
        instrument number at different book pages (Delaware, 2018-04-30: a power of attorney and
        a discharge). Both are loaded: the later one's record id adds its book and page."""
        seen: dict[str, set[str]] = {}
        for d in super().stored_docs(data):
            number, key = str(d["number"]).strip(), str(d.get("key") or "")
            keys = seen.setdefault(number, set())
            twice = bool(number and keys) and key not in keys
            keys.add(key)
            yield {**d, "record": f"{number} {key}".strip() + " (2nd)"} if twice else d

    @classmethod
    def record_id(cls, d: Mapping[str, Any]) -> str:
        return str(d.get("record") or super().record_id(d))

    def _document(
        self, fetched: Fetched, today: date, d: Mapping[str, Any]
    ) -> Iterator[NormalizedRow]:
        yield from super()._document(fetched, today, d)
        number = str(d["number"]).strip()
        ident = self.record_id(d)
        recorded_on = us_date(str(d["filed"] or ""))
        if not number or not d["code"] or recorded_on is None or recorded_on > today:
            return
        ctx = RecordContext(fetched, self.config.county_fips, ident, "recorder_document", dict(d))
        if d["status"] == NOT_VERIFIED:
            yield ctx.fact("data_issue", issue_code="index_unverified", target_table="instrument",
                           detail={"number": number})  # fmt: skip
        uid = f"{self.source_id}:{d.get('key') or number}"
        if d.get("third"):
            yield from party_rows(ctx, self.source_id, ident, uid,
                                  (("third", "other", d["third"]),),
                                  self.config.skip_names)  # fmt: skip
        if self.extra.parcel_pattern is None:
            return
        for parcel in d["parcels"]:
            if self.extra.parcel_pattern.fullmatch(parcel):
                yield ctx.fact(
                    "instrument_parcel",
                    instrument_uid=uid,
                    parcel_uid=f"{self.config.county_fips}-{parcel}",
                    method="index_parcel_id",
                    evidence={"parcel_number": parcel},
                )
            else:
                yield ctx.fact("data_issue", issue_code="unparsable_parcel_number",
                               target_table="instrument_parcel",
                               detail={"number": number, "parcel": parcel})  # fmt: skip


def dts_paxworld_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: dts_paxworld."""
    out: list[type[DayIndexAdapter]] = []
    for d in platform_configs(PLATFORM):
        cfg = load_config(d)
        name = "DtsPaxworld_" + cfg.source_id.replace(".", "_")
        attrs = {"source_id": cfg.source_id, "config": cfg, "extra": load_extra(d)}
        out.append(type(name, (DtsPaxworld,), attrs))
    return tuple(out)
