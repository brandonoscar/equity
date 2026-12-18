"""Clatsop County (OR) Records search (records.clatsopcounty.gov), a county-built React page
over a small GraphQL API: one adapter, its config in config/recorders/*.yaml with platform:
clatsop_records.

The page's one query, as its own script sends it:

    POST <base>api   {"operationName": "GetInstruments", "query": "query GetInstruments(...)",
                      "variables": {"querytype": "ANY", "lastname": "%", "firstname": "",
                                    "description": "", "startdate": "<YYYY-MM-DDTHH:MM:SS>",
                                    "enddate": "<YYYY-MM-DDTHH:MM:SS>"}}
         -> one row PER PARTY: instrument_id (the recording number, 202502737),
            instrument_type_id and instrument_description (the type), recording_description,
            recording_date (epoch milliseconds, the county's clock written as UTC), party_type
            (Direct or Indirect), the party's last, first and middle names, book and page,
            the instrument it acts on (original_instrument, original_book, original_page) and
            consideration_amount.

"%" is the page's own wildcard ("Hint: You can use % as a wildcard character"); with a blank
name the API answers nothing, so the search names every party and a date window. An answer
holds at most 250 rows (ANSWER_CAP; seen 2026-12-18: June 2025 as one range answered exactly
250, the latest ones), and the window is a time of day, not only a date, so a day whose
answer reaches the cap is searched again in halves of its window down to a minute; a minute
still at the cap marks the day search_capped. A day holds about 100 to 225 rows.

Rows of one instrument share its number, its time and its type. A Direct party goes on the
grantor side and an Indirect party on the grantee side; the config says which role each side
plays per type. original_instrument (a number in this same index) is the document's citation.
Rows whose type names a marriage license, a military discharge, a birth or a death are dropped
before anything is stored (SENSITIVE_TYPES), as are the config's exclude_codes.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime, timedelta
from typing import Any, ClassVar

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused
from equity.adapters.day_index import platform_adapters as _platform_adapters

PLATFORM = "clatsop_records"
ANSWER_CAP = 250
# A window this short that still reaches the cap is not split further.
MIN_WINDOW = timedelta(minutes=1)
# Types dropped by name before anything is stored, whatever their code (data minimization;
# the API has no type list, so a type not yet seen is caught by its name).
SENSITIVE_TYPES = re.compile(r"MARRIAGE|MILITARY|DD[- ]?214|DISCHARGE CERTIFICATE|BIRTH|DEATH "
                             r"CERTIFICATE|LONG TERM CARE|DISABLED", re.I)  # fmt: skip
QUERY = (
    "query GetInstruments($querytype:QueryType!,$lastname:String,$firstname:String,"
    "$description:String,$startdate:String,$enddate:String){instruments(querytype:$querytype,"
    "lastname:$lastname,firstname:$firstname,description:$description,startdate:$startdate,"
    "enddate:$enddate){id instrument_id instrument_type_id instrument_description "
    "recording_description recording_date firstname middlename lastname description bp_type "
    "number_of_pages book page party_type original_instrument original_book original_page "
    "consideration_amount}}"
)


def _s(value: Any) -> str:
    return " ".join(str(value).split()) if value is not None else ""


def party_name(row: dict[str, Any]) -> str:
    """'LAST, FIRST MIDDLE' for a person, the last name alone for a firm."""
    last, given = (
        _s(row.get("lastname")),
        " ".join(x for x in (_s(row.get("firstname")), _s(row.get("middlename"))) if x),
    )
    return f"{last}, {given}" if last and given else last or given


def filed_on(millis: Any) -> str | None:
    """Epoch milliseconds (the county's clock written as UTC) -> MM/DD/YYYY."""
    if not isinstance(millis, int | float):
        return None
    return datetime.fromtimestamp(millis / 1000, UTC).strftime("%m/%d/%Y")


def parse_answer(text: str) -> list[dict[str, Any]] | None:
    """The answer's rows; None when it is not an instruments answer."""
    try:
        data = json.loads(text)
    except ValueError:
        return None
    rows = (data.get("data") or {}).get("instruments") if isinstance(data, dict) else None
    return rows if isinstance(rows, list) else None


def merge_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Documents from the party rows: one per instrument number, Direct parties as grantors
    and Indirect parties as grantees, in row order."""
    docs: dict[str, dict[str, Any]] = {}
    for r in rows:
        if SENSITIVE_TYPES.search(_s(r.get("instrument_description"))):
            continue
        number = _s(r.get("instrument_id"))
        doc = docs.get(number)
        if doc is None:
            refs = [x for x in (_s(r.get("original_instrument")),) if x and x != number]
            legal = [x for x in (_s(r.get("recording_description")),) if x]
            doc = {"number": number, "filed": filed_on(r.get("recording_date")),
                   "code": _s(r.get("instrument_type_id")), "book": _s(r.get("book")) or None,
                   "page": _s(r.get("page")) or None, "legal": legal, "grantors": [],
                   "grantees": [], "refs": refs,
                   "consideration": r.get("consideration_amount")}  # fmt: skip
            docs[number] = doc
        side = "grantees" if _s(r.get("party_type")).upper() == "INDIRECT" else "grantors"
        name = party_name(r)
        if name and name not in doc[side]:
            doc[side].append(name)
    return list(docs.values())


class ClatsopRecords(DayIndexAdapter):
    """Base class: clatsop_records_adapters() makes one subclass per config."""

    source_id: ClassVar[str] = PLATFORM

    @property
    def search_url(self) -> str:
        return f"{self.config.base_url}api"

    def _window(self, a: datetime, b: datetime) -> list[dict[str, Any]]:
        body = {"operationName": "GetInstruments", "query": QUERY, "variables": {
            "querytype": "ANY", "lastname": "%", "firstname": "", "description": "",
            "startdate": a.strftime("%Y-%m-%dT%H:%M:%S"),
            "enddate": b.strftime("%Y-%m-%dT%H:%M:%S")}}  # fmt: skip
        url = self.search_url
        resp = self.client.post_bytes(url, json.dumps(body).encode(),
                                      {"Content-Type": "application/json"})  # fmt: skip
        rows = parse_answer(self.page(url, resp))
        if rows is None:
            raise SearchRefused(f"{self.source_id}: the answer to {a}..{b} is not instruments")
        return rows

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        # The window is written without a zone, as the page writes it; UTC only types it.
        start = datetime(day.year, day.month, day.day, tzinfo=UTC)
        windows = [(start, start + timedelta(days=1) - timedelta(seconds=1))]
        rows: list[dict[str, Any]] = []
        requests, capped = 0, False
        while windows:
            a, b = windows.pop(0)
            part = self._window(a, b)
            requests += 1
            if all_pages and len(part) >= ANSWER_CAP and b - a > MIN_WINDOW:
                mid = a + (b - a) // 2
                windows[:0] = [(a, mid), (mid + timedelta(seconds=1), b)]
                continue
            capped = capped or len(part) >= ANSWER_CAP
            rows.extend(part)
            if not all_pages:
                break
        docs = merge_rows(rows)
        return DaySearch(total=len(rows), unit="party rows", read=len(rows),
                         cap=ANSWER_CAP if capped else None, pages=requests,
                         docs=docs)  # fmt: skip


def clatsop_records_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: clatsop_records."""
    return _platform_adapters(PLATFORM, ClatsopRecords, "ClatsopRecords_")
