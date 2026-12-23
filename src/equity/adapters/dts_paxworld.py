"""DTS PAXWorld ("Public Access", Document Technology Systems) recorder index: one generic
adapter, one config per county (config/recorders/*.yaml with platform: dts_paxworld).

A county's site (<host>/PAXWorld/) is ASP.NET: a disclaimer page whose button posts the page's
own form, then the search page as "guest" (no account: loginRequired is 'False' in the page;
where a county turns it on the adapter stops). The search page prints a session id and ticket
that the page's JSON API takes. One partition is one recording day:

    GET  .                  the disclaimer page
    POST .                  its form, blank user name and password: the search page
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
and only for a type that has a ref. `parcel` names the legal field that carries the county's
parcel number, where a parcel source with the same number exists.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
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
from equity.adapters.recorder_platform import ChallengeError, platform_configs, us_date
from equity.adapters.rows import RecordContext, canonical_json

PLATFORM = "dts_paxworld"
PAGE_SIZE = 2000  # the largest page in the site's own page-size list
MAX_PAGES = 10
NOT_VERIFIED = "Not Verified"

FIRST_LABELS = frozenset({"Grantor", "Mortgagor", "Assignor", "Debtor", "Direct Party", "Direct",
                          "Indexed Name", "Developer Name"})  # fmt: skip
SECOND_LABELS = frozenset({"Grantee", "Mortgagee", "Assignee", "Secured Party", "Indirect Party",
                           "Indirect"})  # fmt: skip

_HIDDEN = re.compile(r'<input type="hidden" name="([^"]+)"[^>]*? value="([^"]*)"')
_LOGIN = re.compile(r"var loginRequired = '(\w+)'")
_SESSION = re.compile(r"'(SessionId|SessionTicket)':'([^']+)'")
# A label opens a table cell or a span (some after non-breaking spaces or inside a link), and
# its value runs to the next label or the end of the cell or span.
_FIELD = re.compile(
    r"<(?:td|span)[^>]*>(?:&nbsp;?|\s)*(?:<a\b[^>]*>)?<b>\s*([^<]*?)\s*:?\s*</b>(.*?)</(?:td|span)>",
    re.S,
)
_TAG = re.compile(r"<[^>]+>")
_CITED = re.compile(r"([^(),]*?)\s*\(([^()]*)\)")
_WHEN = ("%m/%d/%Y %I:%M:%S %p", "%b %d %Y %I:%M%p")


@dataclass(frozen=True)
class PaxExtra:
    """What a PAXWorld config adds to a day index's: the marginal codes a ref may cite, and
    the legal field that holds the parcel number with the shape of a number that joins."""

    cited_codes: frozenset[str]
    parcel_label: str | None
    parcel_pattern: re.Pattern[str] | None


def load_extra(d: Mapping[str, Any]) -> PaxExtra:
    parcel = d.get("parcel") or {}
    return PaxExtra(
        frozenset(str(c) for c in d.get("cited_codes") or ()),
        str(parcel["label"]) if parcel else None,
        re.compile(str(parcel["pattern"])) if parcel else None,
    )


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


def cited(value: str, number: str, codes: frozenset[str]) -> list[str]:
    """The earlier documents a Marginal line names under one of `codes`: '202004010026107
    (MTG), 202103010001111 (SAT)'. Book-and-page citations carry no number and are skipped."""
    out = []
    for ref, code in _CITED.findall(value):
        n = ref.strip()
        if code.strip() in codes and n.isdigit() and number.isdigit() and int(n) < int(number):
            out.append(n)
    return list(dict.fromkeys(out))


def parse_block(block: str, extra: PaxExtra) -> dict[str, Any]:
    """One document's HTML block as a day_index document dict."""
    fields: dict[str, str] = {}
    legal: list[str] = []
    sides: dict[str, list[str]] = {"grantors": [], "grantees": []}
    marginal = ""
    for label, raw in _FIELD.findall(block):
        if label == "Legal Description":
            legal += [t for t in map(_text, re.split(r"<br\s*/?>", raw)) if t]
        elif label == "Marginal":
            marginal = _text(raw)
        elif label in FIRST_LABELS or label in SECOND_LABELS:
            names = sides["grantors" if label in FIRST_LABELS else "grantees"]
            for n in _text(raw).split(" / "):
                if n.strip(" /") and n.strip(" /") not in names:
                    names.append(n.strip(" /"))
        else:
            fields.setdefault(label, _text(raw))
    number = fields.get("Instrument", "")
    parcels: list[str] = []
    if extra.parcel_label is not None:
        rx = re.compile(rf"\b{re.escape(extra.parcel_label)}:\s*(\S+)")
        parcels = list(dict.fromkeys(m for line in legal for m in rx.findall(line)))
    return {
        "number": number,
        "filed": recorded_day(fields.get("Recorded", "")),
        "executed": fields.get("Prepared", ""),
        "code": " ".join(fields.get("Document Type", "").split()),
        "status": fields.get("Status", ""),
        "amount": fields.get("Consideration") or None,
        "book": None,
        "page": None,
        "legal": legal,
        "parcels": parcels,
        "grantors": sides["grantors"],
        "grantees": sides["grantees"],
        "refs": cited(marginal, number, extra.cited_codes),
    }


class DtsPaxworld(DayIndexAdapter):
    """Base class: dts_paxworld_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM
    extra: ClassVar[PaxExtra]

    _session: dict[str, str] | None = None

    def new_session(self) -> None:
        """Kept across days (the search page is half a megabyte); _open() replaces it."""

    def _open(self) -> dict[str, str]:
        super().new_session()
        base = self.config.base_url
        page = self.page(base, self.client.get(base))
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
        data = json.loads(super().scrub_fixture(content))
        for d in data["docs"]:
            d["parcels"] = ["0000000000" for _ in d["parcels"][:1]]
        return canonical_json(data)

    def _document(
        self, fetched: Fetched, today: date, d: Mapping[str, Any]
    ) -> Iterator[NormalizedRow]:
        yield from super()._document(fetched, today, d)
        number = str(d["number"]).strip()
        recorded_on = us_date(str(d["filed"] or ""))
        if not number or not d["code"] or recorded_on is None or recorded_on > today:
            return
        ctx = RecordContext(fetched, self.config.county_fips, number, "recorder_document", dict(d))
        if d["status"] == NOT_VERIFIED:
            yield ctx.fact("data_issue", issue_code="index_unverified", target_table="instrument",
                           detail={"number": number})  # fmt: skip
        if self.extra.parcel_pattern is None:
            return
        for parcel in d["parcels"]:
            if self.extra.parcel_pattern.fullmatch(parcel):
                yield ctx.fact(
                    "instrument_parcel",
                    instrument_uid=f"{self.source_id}:{number}",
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
