"""RecorderWorks county recorder index (ASP.NET), one recording day per partition.

One generic adapter for every county that runs RecorderWorks; each county is a YAML config in
config/recorders/ with `platform: recorderworks` (one source_id per county, e.g.
ca.san_mateo.recorder_index). No login; the site keeps a session cookie:

    GET  <base>                          the search page (sets the session). Checked for a
                                         CAPTCHA or bot wall: a fetch raises ChallengeError and
                                         never attempts one.
    POST Presentors/AjaxPresentor.aspx   setOptions=true&ItemPeerPage=100...: the site's own
                                         "items per page" option.
    POST Presentors/AjaxPresentor.aspx   FromDate, ToDate (MM/DD/YYYY), DocumentTypes ("AJ,AW,"),
                                         DocumentNames, SearchMode=3 (Document Type search),
                                         IsNewSearch=true: an HTML fragment of result rows and
                                         the total; PageNum=2... reads the next pages.

A search the server finds too large ("System may timeout due to the large range of
documents") is split code by code; a single code still too large is recorded as a
search_too_large issue. The fetched body is the parsed rows (document number, internal doc
id, recording date, type names, grantors, grantees, the codes of the search that found it)
and the searches made, as JSON.

A document can carry several types while its result row shows one (a commercial deed of
trust indexed DEED OF TRUST, ASSIGNMENT, AGREEMENT and FINANCING STATEMENT shows AGREEMENT,
San Mateo 2026-12-01). A row whose type is not in the config takes the mapping of the search
that found it when every code of that search maps alike, so each config groups its codes by
mapping (doc type and roles); a mixed group gives OTHER.

A config may list exclude_parties, patterns of party names whose rows are dropped as they are
read and never stored (data minimization: a child-support agency's abstracts and releases,
where the index gives them no type of their own); each search records how many it dropped.

The index carries no amounts, no parcel number and no citation of the document a release
acts on: instruments are <source_id>:<document number>, with parties and doc type only.
"""

from __future__ import annotations

import html
import json
import math
import re
import urllib.parse
from collections import defaultdict
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import PoliteClient, Response
from equity.adapters.recorder_platform import (
    OTHER,
    ChallengeError,
    CodeSpec,
    challenge_marker,
    code_specs,
    day_partitions,
    digits,
    optional_day,
    party_rows,
    platform_configs,
    search_groups,
    source_row,
    us_date,
)
from equity.adapters.rows import RecordContext, canonical_json

PLATFORM = "recorderworks"
AJAX = "Presentors/AjaxPresentor.aspx"
# Any mention of a CAPTCHA on the search page or in an answer stops the fetch (the sites'
# CAPTCHAs sit on the paid order and download pages, which are never requested).
_CAPTCHA_WORD = re.compile(r"captcha", re.I)
_TOO_LARGE = re.compile(r"large range of documents|narrow down the search", re.I)
# Said above the first rows of a search that found more than the site shows (455 on Orange).
_CAPPED = re.compile(r"results have exceeded \d+ records", re.I)
_EXPIRED = re.compile(r"session has expired", re.I)
_ROW_SPLIT = 'class="searchResultRow"'
_TOTAL = re.compile(r'id="SearchResultsTitle1_resultCount"[^>]*>\s*(\d+)\s*<')
_DOCID = re.compile(r'class="EntityTitleDocId"\s+value="(\d+)"|[?&;]docid=(\d+)')
_NUMBER = re.compile(r'id="EntityTitleDocNum_docNumber"[^>]*>([^<]*)<')
_REC_DATE = re.compile(r'id="recDate"[^>]*>([^<]*)<')
_P = re.compile(r"<p[^>]*>(.*?)</p>", re.S)
_TAG = re.compile(r"<[^>]+>")
# Fixed sample used by health(): a weekday.
HEALTH_DAY = date(2026, 12, 1)


# Blocks of document numbers a day may take. Orange: about 25 of 100 numbers on a usual day, but
# 231 on 2019-11-19, when the tax collector recorded some 20,000 delinquency certificates.
MAX_BLOCKS = 600


class SearchTooLarge(RuntimeError):
    """The server refused a search as too large a range of documents."""


class SessionExpired(RuntimeError):
    """The server dropped the search session (seen on San Mateo after hours of searching)."""


@dataclass(frozen=True)
class RecorderWorksConfig:
    source_id: str
    name: str
    county_fips: str
    base_url: str
    first_day: date | None
    index_lag_days: int
    min_interval_s: float
    rows_per_page: int
    skip_names: frozenset[str]
    search_groups: tuple[tuple[str, ...], ...]
    codes: Mapping[str, CodeSpec]
    terms: Mapping[str, Any]
    # Rows naming a party that matches are dropped unstored (None: keep every row).
    exclude_parties: re.Pattern[str] | None = None
    # Codes read by walking the day's document numbers instead of by type: a type search shows
    # only so many documents, or never answers, for the codes a big county records most.
    number_codes: frozenset[str] = frozenset()

    def by_name(self) -> dict[str, str]:
        return {spec.name: code for code, spec in self.codes.items() if spec.name}


def load_config(d: Mapping[str, Any]) -> RecorderWorksConfig:
    where = f"config/recorders/{d['source_id']}.yaml"
    codes = code_specs(d["codes"], "grantors", "grantees", where)
    # A result row shows only the type name, so codes may share a name only when they map
    # alike (a county can list one name, such as DEED, under two codes).
    by_name: dict[str | None, set[tuple[str, str, str]]] = {}
    for s in codes.values():
        by_name.setdefault(s.name, set()).add(s.mapping)
    if None in by_name or any(len(m) > 1 for m in by_name.values()):
        raise ValueError(
            f"{where}: every code needs its own type name, or the same mapping as the codes"
            " sharing it"
        )
    interval = float(d["min_interval_s"])
    if interval < 2.0:
        raise ValueError(f"{where}: min_interval_s must be at least 2 s")
    patterns = [str(p) for p in d.get("exclude_parties") or ()]
    exclude = re.compile("|".join(f"(?:{p})" for p in patterns), re.I) if patterns else None
    walked = frozenset(str(c) for c in d.get("number_codes") or ())
    if walked - codes.keys():
        raise ValueError(f"{where}: number_codes not in codes: {sorted(walked - codes.keys())}")
    return RecorderWorksConfig(
        source_id=str(d["source_id"]),
        name=str(d["name"]),
        county_fips=str(d["county_fips"]),
        base_url=str(d["base_url"]),
        first_day=optional_day(d.get("first_day")),
        index_lag_days=int(d["index_lag_days"]),
        min_interval_s=interval,
        rows_per_page=int(d["rows_per_page"]),
        skip_names=frozenset(str(s).upper() for s in d.get("skip_names") or ()),
        search_groups=search_groups(d["search_groups"], codes, where),
        codes=codes,
        terms=d["terms"],
        exclude_parties=exclude,
        number_codes=walked,
    )


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).split())


def _div(row: str, cls: str) -> list[str]:
    # A newer page adds classes after the container's own ("GrtContainer combinedResulItem",
    # Contra Costa 2026-12-17).
    m = re.search(rf"<div class='{cls}(?: [^']*)?'[^>]*>(.*?)</div>", row, re.S)
    if m is None:
        return []
    return [t for t in (_text(p) for p in _P.findall(m.group(1))) if t]


def parse_results(page: str) -> tuple[int, list[dict[str, Any]]]:
    """(total, rows) of a search answer; rows hold docid, number, recorded, types, grantors,
    grantees."""
    m = _TOTAL.search(page)
    total = int(m.group(1)) if m else 0
    rows = []
    for chunk in page.split(_ROW_SPLIT)[1:]:
        d = _DOCID.search(chunk)
        n = _NUMBER.search(chunk)
        r = _REC_DATE.search(chunk)
        rows.append({
            "docid": None if d is None else (d.group(1) or d.group(2)),
            "number": "" if n is None else _text(n.group(1)),
            "recorded": "" if r is None else _text(r.group(1)),
            "types": _div(chunk, "DocTypeContainer"),
            "grantors": _div(chunk, "GrtContainer"),
            "grantees": _div(chunk, "GrteeContainer"),
        })  # fmt: skip
    return total, rows


class AjaxClient(PoliteClient):
    def post_ajax(self, url: str, fields: Mapping[str, str]) -> Response:
        """POST a form as the site's own script does (X-Requested-With), under get()'s
        robots, spacing and retry rules."""
        body = urllib.parse.urlencode(list(fields.items())).encode()
        hdrs = {"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                "X-Requested-With": "XMLHttpRequest"}  # fmt: skip
        return self._send(
            url, lambda h: self.post_transport(url, {**h, **hdrs}, body, self.timeout_s)
        )


class RecorderWorks(Adapter):
    """Base class: recorderworks_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = "recorderworks"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    config: ClassVar[RecorderWorksConfig]
    pii_fields: ClassVar[tuple[str, ...]] = ("grantors", "grantees")
    capped = False  # whether the last search found more documents than the site shows

    def __init__(self, client: PoliteClient | None = None) -> None:
        self._jar = None
        if client is None:
            t = CookieTransport()
            self._jar = t.jar
            client = AjaxClient(
                min_interval_s=self.config.min_interval_s,
                timeout_s=180.0,
                transport=t.get,
                post_transport=t.post,
            )
        self.client = client

    def source_row(self) -> Mapping[str, Any]:
        cfg = self.config
        return source_row(
            self.source_id, cfg.county_fips, self.access_method, cfg.base_url, cfg.terms
        )

    def partitions(self) -> Iterator[dict[str, str]]:
        """One partition per recording day, first_day through index_lag_days ago."""
        cfg = self.config
        today = self.client.now().astimezone(UTC).date()
        yield from day_partitions(self.source_id, cfg.first_day, today, cfg.index_lag_days)

    # --- requests -------------------------------------------------------------------------

    def _check(self, url: str, resp: Response) -> str:
        text = resp.content.decode("utf-8", errors="replace")
        marker = challenge_marker(text) or (
            m.group(0) if (m := _CAPTCHA_WORD.search(text)) else None
        )
        if marker is not None:
            raise ChallengeError(f"{self.source_id}: {url} carries a challenge ({marker}); "
                                 "not attempted")  # fmt: skip
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {url}")
        return text

    def _post(self, fields: Mapping[str, str]) -> str:
        url = self.config.base_url + AJAX
        client = self.client
        if isinstance(client, AjaxClient):
            resp = client.post_ajax(url, fields)
        else:
            resp = client.post_form(url, fields)
        text = self._check(url, resp)
        if "refreshPage:" in text:
            raise SessionExpired(f"{self.source_id}: the search session expired")
        return text

    def open_session(self) -> None:
        """A fresh session: the search page (checked for a CAPTCHA) and the page size."""
        if self._jar is not None:
            self._jar.clear()
        url = self.config.base_url
        self._check(url, self.client.get(url))
        self._post({"setOptions": "true", "refreshResult": "false", "refreshBasket": "false",
                    "ItemPeerPage": str(self.config.rows_per_page), "Combined": "true",
                    "ShortDesc": "false", "nameSearchAllCombinations": "false"})  # fmt: skip

    def _page(self, query: Mapping[str, str], page: int) -> tuple[int, list[dict[str, Any]]]:
        fields = {**query, "IsNewSearch": "true"} if page == 1 else {"PageNum": str(page),
                                                                      **query}  # fmt: skip
        text = self._post(fields)
        head, sep, _ = text.partition("EndMessage:")
        if not sep:
            message = _text(text.split("ServerMessage", 1)[0])
            if _TOO_LARGE.search(message):
                raise SearchTooLarge(message)
            raise RuntimeError(f"{self.source_id}: unexpected search answer: {message[:200]}")
        if head.strip() == "ResultCount0:":
            return 0, []
        if head.strip():
            message = _text(head)[:200]
            if _CAPPED.search(message):
                self.capped = True
                return parse_results(text)
            if _EXPIRED.search(message):
                raise SessionExpired(f"{self.source_id}: server message: {message}")
            raise RuntimeError(f"{self.source_id}: server message: {message}")
        return parse_results(text)

    def search(
        self, day: date, codes: tuple[str, ...], all_pages: bool = True
    ) -> tuple[int, list[dict[str, Any]], int]:
        """(total, rows, pages read) of the documents of these codes recorded on `day`. If the
        server drops the session, a fresh one is opened and the whole search read again, once:
        pages belong to the session that ran the search."""
        try:
            return self._search(day, codes, all_pages)
        except SessionExpired:
            self.open_session()
            return self._search(day, codes, all_pages)

    def _search(
        self, day: date, codes: tuple[str, ...], all_pages: bool
    ) -> tuple[int, list[dict[str, Any]], int]:
        cfg = self.config
        stamp = day.strftime("%m/%d/%Y")
        query = {"FromDate": stamp, "ToDate": stamp,
                 "DocumentTypes": "".join(f"{c}," for c in codes),
                 "DocumentNames": "".join(f"{cfg.codes[c].name}," for c in codes),
                 "ERetrievalGroup": "1", "SearchMode": "3"}  # fmt: skip
        self.capped = False
        total, rows = self._page(query, 1)
        pages = math.ceil(total / cfg.rows_per_page) if total else 0
        read = min(pages, 1)
        if all_pages:
            for n in range(2, pages + 1):
                _, more = self._page(query, n)
                rows.extend(more)
                read = n
        return total, rows, read

    def _search_group(
        self, day: date, codes: tuple[str, ...], all_pages: bool,
        rows: list[dict[str, Any]], searches: list[dict[str, Any]],
    ) -> None:  # fmt: skip
        try:
            total, got, pages = self.search(day, codes, all_pages)
        except SearchTooLarge:
            if len(codes) > 1:
                searches.append({"codes": list(codes), "status": "split"})
                for code in codes:
                    self._search_group(day, (code,), all_pages, rows, searches)
                return
            searches.append({"codes": list(codes), "status": "too_large"})
            return
        if self.capped and len(codes) > 1:
            searches.append({"codes": list(codes), "status": "split"})
            for code in codes:
                self._search_group(day, (code,), all_pages, rows, searches)
            return
        status = "capped" if self.capped else "ok"
        entry: dict[str, Any] = {"codes": list(codes), "status": status, "total": total,
                                 "rows": len(got), "pages": pages}  # fmt: skip
        drop = self.config.exclude_parties
        if drop is not None:
            kept = [
                r for r in got if not any(drop.search(n) for n in r["grantors"] + r["grantees"])
            ]
            entry["excluded"] = len(got) - len(kept)
            got = kept
        searches.append(entry)
        rows.extend({**r, "found_by": list(codes)} for r in got)

    def _numbers(self, first: int, last: int) -> list[dict[str, Any]]:
        """Every document numbered first..last: one page, so nothing is paged or capped."""
        query = {"FromDocNum": str(first), "ToDocNum": str(last), "ERetrievalGroup": "1",
                 "SearchMode": "2"}  # fmt: skip
        try:
            total, rows = self._page(query, 1)
        except SessionExpired:
            self.open_session()
            total, rows = self._page(query, 1)
        if total != len(rows):
            raise RuntimeError(f"{self.source_id}: numbers {first}-{last}: {len(rows)} of {total}")
        return rows

    def _walk_numbers(
        self, day: date, all_blocks: bool, rows: list[dict[str, Any]],
        searches: list[dict[str, Any]], codes: Collection[str],
    ) -> set[str]:  # fmt: skip
        """The day's documents of `codes`: document numbers run in recording order, so
        blocks of them are read up and down from one of the day's until the day ends. Returns the
        numbers read, of any type; none when no document gives a number to start from."""
        cfg = self.config
        size = cfg.rows_per_page
        known = [r["number"] for r in rows]
        if not known:  # a day without liens may still have deeds of trust; closed days have none
            for code in sorted(cfg.number_codes)[:3]:
                known = [r["number"] for r in self.search(day, (code,), False)[1]]
                if known:
                    break
        if not known:
            return set()
        start = int(known[0])
        ours: dict[str, dict[str, Any]] = {}
        blocks = 0
        for step in (size, -size):
            first, blank = start if step > 0 else start - size, 0
            while blank < 2:
                got = self._numbers(first, first + size - 1)
                blocks += 1
                if blocks > MAX_BLOCKS:
                    raise RuntimeError(f"{self.source_id}: {day} does not end in {blocks} blocks")
                mine = [r for r in got if us_date(str(r["recorded"])) == day]
                if got and not mine:
                    break  # another day's documents
                blank = 0 if mine else blank + 1
                ours.update((r["number"], r) for r in mine)
                first += step
                if not all_blocks:
                    break
        names = {str(cfg.codes[c].name) for c in codes}
        kept = [r for r in ours.values() if names & set(r["types"])]
        if (drop := cfg.exclude_parties) is not None:
            kept = [r for r in kept
                    if not any(drop.search(n) for n in r["grantors"] + r["grantees"])]  # fmt: skip
        searches.append({"codes": sorted(codes), "status": "ok", "by": "number",
                         "total": len(ours), "rows": len(ours), "kept": len(kept),
                         "pages": blocks})  # fmt: skip
        rows.extend({**r, "found_by": []} for r in kept)
        return set(ours)

    def _whole_by_number(
        self, search: Mapping[str, Any], rows: list[dict[str, Any]], read: Collection[str]
    ) -> bool:
        """Whether the walk's documents (`read`) make a cut search whole. A document shows one
        title there and may carry a second one: when a row the search did show has a title that is
        not of its codes, the rows it hid may have too, and the walk passed them by. A search that
        showed nothing leaves that open."""
        names = {str(self.config.codes[c].name) for c in search["codes"]}
        shown = [r for r in rows if r["found_by"] == search["codes"]]
        return bool(shown) and all(r["number"] in read and names & set(r["types"]) for r in shown)

    def _second_titles(
        self, day: date, rows: list[dict[str, Any]], searches: list[dict[str, Any]]
    ) -> None:
        """One paper can be a substitution of trustee and the reconveyance that releases the deed
        of trust. The number search shows it as a substitution alone; the type search shows the
        reconveyance, with the borrower (Orange, 2016-12-12: 270 of 318). So the substitutions
        the walk found are searched by type too, and take the title and parties shown there; the
        first ones stay in the row as `also`. Those the search does not reach are counted. A title
        this county's file does not list says less than the substitution, which then stays."""
        cfg = self.config
        listed = cfg.by_name()
        for code in sorted(cfg.number_codes):
            spec = cfg.codes[code]
            walked = {r["number"]: r for r in rows if not r["found_by"] and spec.name in r["types"]}
            if spec.doc_type != "SUBSTITUTE_TRUSTEE" or not walked:
                continue
            entry: dict[str, Any] = {"codes": [code], "by": "second title", "total": len(walked)}
            searches.append(entry)
            try:
                _, got, entry["pages"] = self.search(day, (code,))
            except SearchTooLarge:
                got = []
            for shown in got:
                row = walked.pop(shown["number"], None)
                if (
                    row is None
                    or shown["types"] == row["types"]
                    or not (listed.keys() & set(shown["types"]))
                ):
                    continue
                parts = ("types", "grantors", "grantees")
                row["also"] = {k: row[k] for k in parts}
                row.update({k: shown[k] for k in parts})
            entry["rows"] = entry["total"] - len(walked)
            entry["status"] = "capped" if walked else "ok"

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (YYYY-MM-DD); limit (fixtures): read only the first page of each search
        and keep at most N documents of each type."""
        cfg = self.config
        day = date.fromisoformat(request.params["day"])
        limit = request.params.get("limit")
        self.open_session()
        rows: list[dict[str, Any]] = []
        searches: list[dict[str, Any]] = []
        for group in cfg.search_groups:
            if typed := tuple(c for c in group if c not in cfg.number_codes):
                self._search_group(day, typed, limit is None, rows, searches)
        if cfg.number_codes:
            # A type the search cuts even when asked alone is read by document number too: the
            # walk sees every document of the day.
            cut = [s for s in searches if limit is None and s["status"] in ("capped", "too_large")]
            by_number = {*cfg.number_codes, *(c for s in cut for c in s["codes"])}
            read = self._walk_numbers(day, limit is None, rows, searches, by_number)
            for s in cut:
                if self._whole_by_number(s, rows, read):
                    s["status"] = "by_number"
            if limit is None:
                self._second_titles(day, rows, searches)
        if limit is not None:
            seen: dict[str, int] = defaultdict(int)
            kept = []
            for r in rows:
                t = r["types"][0] if r["types"] else ""
                seen[t] += 1
                if seen[t] <= int(limit):
                    kept.append(r)
            rows = kept
        body = {"day": day.isoformat(), "partial": limit is not None, "searches": searches,
                "rows": rows}  # fmt: skip
        return Fetched(
            source_id=self.source_id,
            request=f"{cfg.base_url}{AJAX}?day={day.isoformat()}",
            retrieved_at=self.client.now(),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Party names become pseudonyms (placeholders stay)."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for r in (x for row in data["rows"] for x in (row, row.get("also")) if x):
            for side in ("grantors", "grantees"):
                r[side] = [n if n.strip().upper() in cls.config.skip_names
                           else pseudonym("name", n) for n in r[side]]  # fmt: skip
        return canonical_json(data)

    # --- rows -----------------------------------------------------------------------------

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        today = fetched.retrieved_at.astimezone(UTC).date()
        county = self.config.county_fips
        for s in data["searches"]:
            short = s["status"] in ("too_large", "capped") or (
                s["status"] == "ok" and not data.get("partial") and s["rows"] < s["total"]
            )
            if not short:
                continue
            key = f"search-{data['day']}-{','.join(s['codes'])}"
            ctx = RecordContext(fetched, county, key, "search", s)
            yield ctx.source_record()
            code = {"too_large": "search_too_large", "capped": "search_capped"}.get(
                s["status"], "search_rows_missing")  # fmt: skip
            yield ctx.fact("data_issue", issue_code=code, target_table="instrument",
                           detail={"day": data["day"], **s})  # fmt: skip
        done: set[str] = set()
        for r in data["rows"]:
            key = r["number"] or f"docid-{r['docid']}"
            if key in done:
                continue
            done.add(key)
            yield from self._document(fetched, today, r)

    def _document(self, fetched: Fetched, today: date, r: Mapping[str, Any]
                  ) -> Iterator[NormalizedRow]:  # fmt: skip
        cfg = self.config
        number = str(r["number"]).strip()
        ctx = RecordContext(fetched, cfg.county_fips, number or f"docid-{r['docid']}",
                            "recorder_document", dict(r))  # fmt: skip
        yield ctx.source_record()

        def issue(issue_code: str, /, **detail: Any) -> NormalizedRow:
            return ctx.fact("data_issue", issue_code=issue_code, target_table="instrument",
                            detail={"number": number, "docid": r["docid"], **detail})  # fmt: skip

        recorded_on = us_date(str(r["recorded"]))
        types = [str(t) for t in r["types"]]
        if not number or not types or recorded_on is None:
            yield issue("missing_doc_type_or_recorded_date", types=types, recorded=r["recorded"])
            return
        if recorded_on > today:
            yield issue("recorded_after_retrieval", recorded=str(recorded_on))
            return
        names = cfg.by_name()
        code = next((names[t] for t in types if t in names), None)
        # A document can carry several types and a result row shows one ("AGREEMENT" on a
        # commercial deed of trust): the search that found it says which of ours it carries,
        # when every code of that search maps alike.
        found = {cfg.codes[c].mapping for c in r.get("found_by") or () if c in cfg.codes}
        if code is not None:
            spec = cfg.codes[code]
            raw = str(spec.name)
        elif len(found) == 1:
            spec = CodeSpec(*found.pop())
            raw = types[0]
            yield issue("doc_type_from_search", types=types, found_by=r["found_by"])
        else:
            yield issue("unknown_doc_code", types=types, found_by=r.get("found_by"))
            raw, spec = types[0], OTHER
        uid = f"{self.source_id}:{number}"
        yield ctx.fact(
            "instrument",
            instrument_uid=uid,
            instrument_number=number,
            book_type=None,
            book=None,
            page=None,
            doc_type_raw=raw,
            doc_type=spec.doc_type,
            recorded_on=recorded_on,
            # Document numbers run in recording order, so they order a day.
            recorded_seq=digits(number),
            executed_on=None,
            consideration=None,
            principal_amount=None,
            max_secured_amount=None,
            maturity_date=None,
            amount_source=None,
            legal_desc_raw=None,
        )
        yield from party_rows(
            ctx,
            self.source_id,
            number,
            uid,
            (("grantor", spec.first, r["grantors"]), ("grantee", spec.second, r["grantees"])),
            cfg.skip_names,
        )

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            self.open_session()
            total, rows, _ = self.search(HEALTH_DAY, self.config.search_groups[0], False)
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        ok = total > 0 and bool(rows) and all(r["number"] and r["types"] for r in rows)
        detail = "ok" if ok else f"unexpected search answer ({total} total, {len(rows)} rows)"
        shape = ("docid", "number", "recorded", "types", "grantors", "grantees")
        return HealthReport(self.source_id, ok, now, detail, shape, total)


def recorderworks_adapters() -> tuple[type[RecorderWorks], ...]:
    """One adapter class per config/recorders/*.yaml with platform: recorderworks, except a
    config the owner holds out with `enabled: false` (it is still checked by load_config)."""
    out = []
    for d in platform_configs(PLATFORM):
        cfg = load_config(d)
        if d.get("enabled", True) is False:
            continue
        name = "RecorderWorks_" + cfg.source_id.replace(".", "_")
        out.append(type(name, (RecorderWorks,), {"source_id": cfg.source_id, "config": cfg}))
    return tuple(out)
