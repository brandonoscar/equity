"""Clatsop County (OR) Clerk recording index, the county's own "Clatsop County Records" web
app (records.clatsopcounty.gov): one config, config/recorders/or.clatsop.recorder_index.yaml
(platform: clatsop_records).

The app is a single page over a public GraphQL endpoint (<base>api/graphql). There is no
login, CAPTCHA or click-through; the page shows a disclaimer on accuracy and liability with no
clause on automated access, and robots.txt answers 404. The one query the app sends is

    instruments(querytype: ANY, lastname, firstname, description, startdate, enddate)

answering one row per party: the instrument number (202502736: year and a sequence), its
type by name ("Deed of Trust (or Trust Deed)"), the recording time (epoch milliseconds, the
county's local clock), the party's side (Direct: the grantor side; Indirect: the grantee side)
and name in parts, the legal description, the book type and book/page where there is one, the
original instrument it acts on (a reconveyance's deed of trust) and a consideration amount.

A search needs a name: `lastname` is matched anywhere in the name ("contains", not "starts
with") and an answer stops at 250 rows. startdate is inclusive and enddate exclusive (a range
of one day to the same day answers nothing). One recording day is therefore read as 36
searches, the day to the next day with each letter and digit as the name; their union is
every party whose last name holds a letter or a digit, and rows dated another day are dropped.
An answer of 250 rows (the cap) refuses the day rather than load it short.
"""

from __future__ import annotations

import json
import string
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from typing import Any

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused
from equity.adapters.day_index import platform_adapters as _platform_adapters

PLATFORM = "clatsop_records"
CAP = 250  # rows in one answer, at most
PREFIXES = string.ascii_uppercase + string.digits
# The second character of a split search: what can follow a name's first letter.
SECOND = PREFIXES + " &-'.,/"

QUERY = """query GetInstruments($querytype: QueryType!, $lastname: String, $firstname: String,
  $description: String, $startdate: String, $enddate: String) {
  instruments(querytype: $querytype, lastname: $lastname, firstname: $firstname,
    description: $description, startdate: $startdate, enddate: $enddate) {
    id instrument_id instrument_type_id instrument_description recording_description
    recording_date firstname middlename lastname description bp_type number_of_pages book
    page party_type original_instrument original_book original_page consideration_amount
  }
}"""


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def party_name(row: Mapping[str, Any]) -> str:
    """The name as the index gives it: last, first, middle (a business is all last name)."""
    return " ".join(p for p in (_clean(row.get(k)) for k in ("lastname", "firstname",
                                                              "middlename")) if p)  # fmt: skip


def recorded_day(ms: Any) -> date | None:
    """The day of a recording time: epoch milliseconds that carry the county's clock time."""
    if not isinstance(ms, int | float):
        return None
    return datetime.fromtimestamp(ms / 1000, UTC).date()


def merge_rows(rows: list[Mapping[str, Any]], day: date) -> list[dict[str, Any]]:
    """Documents of `day` from party rows (any number of searches' answers, overlapping):
    one per instrument number, its Direct names the grantors and Indirect the grantees."""
    docs: dict[str, dict[str, Any]] = {}
    for r in rows:
        if recorded_day(r.get("recording_date")) != day or r.get("instrument_id") is None:
            continue
        number = str(r["instrument_id"]).strip()
        doc = docs.get(number)
        if doc is None:
            doc = {
                "number": number,
                "filed": day.strftime("%m/%d/%Y"),
                # A type the index gives no name for is keyed by its id ("TYPE 2688").
                "code": _clean(r.get("instrument_description"))
                or f"TYPE {_clean(r.get('instrument_type_id'))}",
                "book": _clean(r.get("book")) or None,
                "page": _clean(r.get("page")) or None,
                "legal": [],
                "grantors": [],
                "grantees": [],
                "refs": [],
                "amount": None,
            }
            docs[number] = doc
        # Any party row may carry the cited instrument and the amount.
        orig = _clean(r.get("original_instrument"))
        if orig and orig not in doc["refs"]:
            doc["refs"].append(orig)
        amount = r.get("consideration_amount")
        if doc["amount"] is None and isinstance(amount, int | float) and amount > 0:
            doc["amount"] = amount
        legal = _clean(r.get("recording_description"))
        if legal and legal not in doc["legal"]:
            doc["legal"].append(legal)
        side = "grantors" if _clean(r.get("party_type")).lower() == "direct" else "grantees"
        name = party_name(r)
        if name and name not in doc[side]:
            doc[side].append(name)
    return sorted(docs.values(), key=lambda d: d["number"])


class ClatsopRecords(DayIndexAdapter):
    """Clatsop County Records (GraphQL): one class per config with platform: clatsop_records."""

    access_method = "api"

    @property
    def search_url(self) -> str:
        return self.config.base_url + "api/graphql"

    def _ask(self, prefix: str, day: date) -> list[Mapping[str, Any]]:
        variables = {"querytype": "ANY", "lastname": prefix,
                     "startdate": day.strftime("%m/%d/%Y"),
                     "enddate": (day + timedelta(days=1)).strftime("%m/%d/%Y")}  # fmt: skip
        body = json.dumps({"operationName": "GetInstruments", "query": QUERY,
                           "variables": variables}).encode()  # fmt: skip
        url = self.search_url
        resp = self.client.post_bytes(url, body, {"Content-Type": "application/json",
                                                  "Accept": "application/json"})  # fmt: skip
        try:
            answer = json.loads(self.page(url, resp))
        except json.JSONDecodeError as exc:
            raise SearchRefused(f"{self.source_id}: the answer to {day} is not JSON") from exc
        if not isinstance(answer, dict) or answer.get("errors"):
            raise SearchRefused(f"{self.source_id}: the search for {day} answered an error")
        rows = (answer.get("data") or {}).get("instruments") or []
        if not isinstance(rows, list):
            raise SearchRefused(f"{self.source_id}: no instruments list in the answer to {day}")
        return rows

    def _letter(
        self, prefix: str, day: date
    ) -> tuple[list[Mapping[str, Any]], int, list[Mapping[str, Any]]]:
        """Every row whose last name starts with `prefix`, the searches asked, and the rows of
        any answer that reached the cap. A capped answer is asked again one character deeper
        (A: AA .. A/)."""
        rows = self._ask(prefix, day)
        if len(rows) < CAP:
            return rows, 1, []
        if len(prefix) > 1:
            raise SearchRefused(f"{self.source_id}: {prefix!r} on {day} reached the {CAP}-row "
                                "cap; the day is not loaded short")  # fmt: skip
        deeper: list[Mapping[str, Any]] = []
        asked = 1
        for c in SECOND:
            got, n, _ = self._letter(prefix + c, day)
            deeper += got
            asked += n
        return deeper, asked, rows

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        # all_pages False (health, fixtures): the vowels only, a part of the day.
        prefixes = PREFIXES if all_pages else "AEIOU"
        rows: list[Mapping[str, Any]] = []
        capped: list[Mapping[str, Any]] = []
        asked = 0
        for p in prefixes:
            got, n, cut = self._letter(p, day)
            rows.extend(got)
            capped.extend(cut)
            asked += n
        # Every instrument of a capped answer must come back in the day's other answers (by
        # instrument: a row's `id` is the answer's own row number). A search also matches a
        # name it does not return (Clatsop's tax warrants answer R with only the collector's
        # name), so the check is against the whole day, not the split alone; one missing
        # refuses the day rather than load it short.
        have = {r.get("instrument_id") for r in rows}
        if any(r.get("instrument_id") not in have for r in capped):
            raise SearchRefused(f"{self.source_id}: a capped answer on {day} holds instruments "
                                "the split searches miss")  # fmt: skip
        docs = merge_rows(rows, day)
        return DaySearch(total=len(docs), unit="documents", read=len(docs), cap=None,
                         pages=asked, docs=docs)  # fmt: skip


def clatsop_records_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: clatsop_records."""
    return _platform_adapters(PLATFORM, ClatsopRecords, "ClatsopRecords_")
