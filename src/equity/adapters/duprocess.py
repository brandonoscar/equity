"""DuProcess Web Inquiry chancery clerk land records index (Mississippi): one generic adapter,
one config per county (config/recorders/*.yaml with platform: duprocess).

A county's site (<host>/DuProcessWebInquiry/) is a jQuery page over a JSON API: no login for
the public inquiry, no CAPTCHA, robots.txt 404, and a "Disclaimer and User Agreement" about
accuracy, liability and informational use with no clause on automated access. One partition is
one recording day. The page first asks Account/isLoginRequired; most Mississippi counties on
DuProcess answer true and show a login, and the adapter stops there (ChallengeError) even though
their search API would answer. Then two GETs whose criteria_array is the page's own search
criteria (the day as both file dates, every other field blank):

    GET Home/CriteriaSearchCount?criteria_array=[...]   {"Count": N, "Max": M}: the day's
                                                        instruments and the most one answer
                                                        returns (1,000 to 20,000 by county)
    GET Home/CriteriaSearch?criteria_array=[...]        the instruments, one JSON object each

A day whose count or list reaches Max is asked again by document type (inst_type, a quoted list of
the codes in Lookup/InstrumentTypeLookup), the list halved while its answer is still full, until as
many instruments are in as the whole day's Count. Types never stored are not asked for. A day over
the limit that is still short (Madison's yearly tax sale, all of one type: 3,248 instruments on
2017-08-28, limit 2,000) is then searched by the first letter or digit of the grantor's name, then
of the grantee's, and by two letters where one is over the limit too (an official named on every
tax sale row), until the count is reached (that day: all 3,248, 2026-12-23). The Count is asked a
second time at the end: one that changed, or that does not pass Max, leaves the day search_capped;
a day still short is marked search_rows_missing, with the types left out under not_asked.

An instrument gives its number (inst_num, or DuProcess's record id where a county prints 0),
the filing time, the book and page, the type name, the first grantor (from_party) and the
first grantee (to_party), the county's parcel id, and
the subdivision, lot, block and section-township-range. The other parties of a many-party
instrument are on its detail page, which is not read (one more request per instrument). A
config's codes are the county's type names in capitals, from its type list (names cut at 20
characters) and from live rows; a row's name not in the config is tried cut at 20. A
config with `related: true` (Madison) also reads the documents a row cites
(related_instrument); they become references for the types whose config names a `ref`. The
legal fields and the parcel id are kept as legal description text. The clerk's user field
(status_user) is never stored.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date
from typing import Any, ClassVar

from equity.adapters.day_index import (
    DayIndexAdapter,
    DaySearch,
    SearchRefused,
    by_type,
    load_config,
)
from equity.adapters.recorder_platform import ChallengeError, platform_configs

PLATFORM = "duprocess"
# The county's type list (Lookup/InstrumentTypeLookup) cuts names at this many characters;
# rows carry up to 30 ("APPOINTMENT OF SUBSTITUTED TRU").
LOOKUP_NAME_CHARS = 20
# The first characters of a party's name an over-limit day is searched by.
INITIALS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
# How many characters it is split by where one answer is itself cut at the limit.
MAX_PREFIX = 2

# The criteria object the page sends (home_index.js), every field blank but the dates.
_BLANK = ("direction", "full_name", "inst_type", "inst_book_type_id", "location_id",
          "book_reel", "page_image", "inst_num", "description", "consideration_value_min",
          "consideration_value_max", "parcel_id", "legal_section", "legal_township",
          "legal_range", "legal_square", "subdivision_code", "block", "lot_from",
          "address_street", "address_number", "address_parcel", "address_ppin",
          "patent_number")  # fmt: skip
_FALSE = ("greater_than_page", "q_ne", "q_nw", "q_se", "q_sw", "q_q_ne", "q_q_nw", "q_q_se",
          "q_q_sw", "q_q_search_type")  # fmt: skip


def criteria(day: date, types: Sequence[str] = (), side: str = "", prefix: str = "") -> str:
    """One day's search, of every type or of these type codes (the page's quoted list); side F
    (grantor) or T (grantee) asks only for names on that side that start with prefix."""
    us = day.strftime("%m/%d/%Y")
    c: dict[str, Any] = dict.fromkeys(_BLANK, "")
    c.update(dict.fromkeys(_FALSE, False))
    c.update(name_direction=True, file_date_start=us, file_date_end=us,
             inst_type=",".join(f"'{t}'" for t in types))  # fmt: skip
    if side:
        c.update(direction=side, full_name=prefix, name_direction=False)
    return json.dumps([c], separators=(",", ":"), sort_keys=True)


def _json(text: str) -> Any:
    """The API's answers are JSON, the count sometimes JSON inside a JSON string."""
    data = json.loads(text)
    return json.loads(data) if isinstance(data, str) else data


def _s(value: Any) -> str:
    return " ".join(str(value or "").split())


def legal_lines(r: Mapping[str, Any]) -> list[str]:
    """Subdivision, lot and block; section-township-range; parcel id; remarks."""
    out = []
    sub = " ".join(x for x in (_s(r.get("subdivision_name")),
                               "LOT " + _s(r["lot_from"]) if _s(r.get("lot_from")) else "",
                               "BLOCK " + _s(r["block"]) if _s(r.get("block")) else "")
                   if x)  # fmt: skip
    if sub:
        out.append(sub)
    s, t, g = (_s(r.get(k)) for k in ("legal_section", "legal_township", "legal_range"))
    if s or t or g:
        out.append(f"S{s} T{t} R{g}")
    if _s(r.get("real_estate_id")):
        out.append("PARCEL " + _s(r["real_estate_id"]))
    if _s(r.get("legal_remarks")):
        out.append(_s(r["legal_remarks"]))
    return out


def instrument_number(r: Mapping[str, Any]) -> str:
    """inst_num, or "GIN <gin>" (DuProcess's own record id) where the county leaves inst_num
    blank or 0 and cites by book and page alone: Lowndes prints 0 on every row, and its book
    "2025" holds a deed and a trust series whose pages overlap, so book-page is not unique."""
    num = _s(r.get("inst_num"))
    if num.strip("0"):
        return num
    gin = _s(r.get("gin"))
    return f"GIN {gin}" if gin.strip("0") else ""


def cited_numbers(r: Mapping[str, Any]) -> list[str]:
    """The instrument numbers of related_instrument ("<number> bk:<book>/<page>", one a line).
    The site lists a pair on both documents, so a later number is the document citing this
    one and is left out; numbers of another length are another series and are kept."""
    own = _s(r.get("inst_num"))
    found = re.findall(r"(?m)^\s*(\d+) bk:", str(r.get("related_instrument") or ""))
    return [n for n in dict.fromkeys(found)
            if n != own and not (len(n) == len(own) and n > own)]  # fmt: skip


def parse_rows(rows: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Documents: number, filed (MM/DD/YYYY), code (type name), book, page, legal, parties."""
    docs = []
    for r in rows:
        filed = _s(r.get("file_date")).split(" ", 1)[0]
        docs.append({
            "number": instrument_number(r),
            "filed": filed,
            "code": _s(r.get("instrument_type")).upper(),
            "book": _s(r.get("book_reel")) or None,
            "page": _s(r.get("page")) or None,
            "legal": legal_lines(r),
            "grantors": [_s(r["from_party"])] if _s(r.get("from_party")) else [],
            "grantees": [_s(r["to_party"])] if _s(r.get("to_party")) else [],
        })  # fmt: skip
    return docs


class DuProcess(DayIndexAdapter):
    """Base class: duprocess_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = PLATFORM
    access_method: ClassVar[str] = "api"
    related: ClassVar[bool] = False

    def code_key(self, name: str) -> str:
        """A row's type name as the config knows it: the name itself, or, when only the
        county's type list (whose names stop at 20 characters) has it, its first 20."""
        cfg = self.config
        if name in cfg.codes or name in cfg.excluded:
            return name
        short = name[:LOOKUP_NAME_CHARS].rstrip()
        return short if short in cfg.codes or short in cfg.excluded else name

    def _get(
        self, path: str, day: date, types: Sequence[str] = (), side: str = "", prefix: str = ""
    ) -> Any:
        url = self.config.base_url + path
        params = {"criteria_array": criteria(day, types, side, prefix), "user_id": ""}
        return _json(self.page(url, self.client.get(url, params)))

    def login_required(self) -> bool:
        """What the page asks before it opens the search (account.js): a county that sets
        is_required wants a login, and its index is not read even though the API answers."""
        url = self.config.base_url + "Account/isLoginRequired"
        answer = _json(self.page(url, self.client.get(url, {"user_login": ""})))
        if not isinstance(answer, dict) or "is_required" not in answer:
            raise SearchRefused(f"{self.source_id}: no answer to isLoginRequired")
        return str(answer["is_required"]).lower() != "false"

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        if self.login_required():
            raise ChallengeError(f"{self.source_id}: the county requires a login; not attempted")
        total, cap, docs = self._answer(day)
        whole = DaySearch(total=total, unit="documents", read=len(docs), cap=cap, pages=1,
                          docs=docs)  # fmt: skip
        if max(total, len(docs)) < cap or not all_pages:
            return whole

        def ask(some: Sequence[str]) -> tuple[int, list[dict[str, Any]]]:
            count, _, got = self._answer(day, some)
            return max(count, len(got)), got

        if cap < total <= len(docs):  # the list went past Max: nothing is left to ask for
            return by_type(whole, (), ask, counted=True, together=True)
        codes, left_out = self.type_codes()
        found = by_type(whole, codes, ask, counted=True, together=True, not_asked=left_out)
        if total > cap and found.read < found.total:
            found = self._by_name(day, cap, found)
        again, _ = self._count(day)
        return found if again == total else replace(found, counted=False, recount=again)

    def _by_name(self, day: date, cap: int, found: DaySearch) -> DaySearch:
        """`found`, a day over the limit and still short of its count, completed by the first
        characters of the parties' names. A number read before does not count towards the day's
        total again, whatever this answer says of it."""
        docs, read, pages = list(found.docs), found.read, found.pages
        numbers = {d["number"] for d in docs}
        seen = {(d["number"], d["book"], d["page"]) for d in docs}
        queue = [(s, c) for s in "FT" for c in INITIALS]
        while queue and read < found.total:
            side, prefix = queue.pop(0)
            more = self._get("Home/CriteriaSearch", day, (), side, prefix)
            pages += 1
            if not isinstance(more, list):
                raise SearchRefused(f"{self.source_id}: the rest of {day} is not a list")
            if len(more) >= cap and len(prefix) < MAX_PREFIX:
                queue += [(side, prefix + c) for c in INITIALS[:26]]
            for d in self._docs(more):
                ident = (d["number"], d["book"], d["page"])
                if ident not in seen:
                    seen.add(ident)
                    docs.append(d)
                    read += d["number"] not in numbers
                    numbers.add(d["number"])
        found = replace(found, docs=docs, read=read, pages=pages)
        if found.counted and read == found.total:
            return replace(found, cap=None, full_types=())
        return found

    def _count(self, day: date, types: Sequence[str] = ()) -> tuple[int, int]:
        """(the site's count, the most one answer holds) of one search."""
        count = self._get("Home/CriteriaSearchCount", day, types)
        if not isinstance(count, dict) or "Count" not in count:
            raise SearchRefused(f"{self.source_id}: no result count in the answer to {day}")
        return int(count["Count"]), int(count["Max"])

    def _answer(
        self, day: date, types: Sequence[str] = ()
    ) -> tuple[int, int, list[dict[str, Any]]]:
        """(the site's count, the most one answer holds, the documents) of one search."""
        total, cap = self._count(day, types)
        rows = self._get("Home/CriteriaSearch", day, types) if total else []
        if not isinstance(rows, list):
            raise SearchRefused(f"{self.source_id}: the answer to {day} is not a list")
        return total, cap, self._docs(rows)

    def type_codes(self) -> tuple[list[str], list[str]]:
        """The codes the search page's type list sends: those to ask for, and those of the types
        never stored. Where the list is empty only the names are asked for."""
        url = self.config.base_url + "Lookup/InstrumentTypeLookup"
        listed = _json(self.page(url, self.client.get(url, {})))
        if not isinstance(listed, dict):
            raise SearchRefused(f"{self.source_id}: no list of document types")
        codes: list[str] = []
        left_out: list[str] = []
        for name, code in listed.items():
            never = self.config.is_excluded(self.code_key(_s(name).upper()))
            (left_out if never else codes).append(str(code))
        return codes, left_out

    def _docs(self, rows: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
        docs = parse_rows(rows)
        for d, r in zip(docs, rows, strict=True):
            d["code"] = self.code_key(d["code"])
            if self.related:
                d["refs"] = cited_numbers(r)
        return docs


def duprocess_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: duprocess."""
    out = []
    for d in platform_configs(PLATFORM):
        cfg = load_config(d)
        attrs = {"source_id": cfg.source_id, "config": cfg, "related": bool(d.get("related"))}
        out.append(type("DuProcess_" + cfg.source_id.replace(".", "_"), (DuProcess,), attrs))
    return tuple(out)
