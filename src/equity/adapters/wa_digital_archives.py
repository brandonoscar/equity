"""Washington State Archives, Digital Archives (digitalarchives.wa.gov): the county auditors'
"Recorded Land Records" titles of record series 14, one adapter, a config per county title in
config/recorders/*.yaml with platform: wa_digital_archives.

A title's own detailed search, as its page sends it:

    POST /Collections/Search  TitleID, RecordSeriesID, SearchType=DetailedSearch, LastName,
                              FirstName, MiddleName, UseSoundex=false, PartyType, Keywords,
                              StartYear, EndYear
         -> {"Result": true, "Status": "success", "Redirect": <search id in this session>}
    GET  /Search/ResultsTable/?id=<search id>&sortColumn=-1&direction=&pageSize=1000&page=<n>
         -> an HTML table, one row per PARTY: last name, first name, party type, document
            type, year, county, legal description, each linked to /Record/View/<record id>;
            "Records a-b of N"; over 5,000 rows it shows the first 5,000 and says "Results for
            this search exceed our maximum display number of 5,000 records."

The last-name field is a prefix match read as SQL LIKE (`%` and `[^A-Z0-9]` work), and a
blank name with one year is a search, so a partition is one recording year. A year over the
cap is split by last-name prefix: each capped prefix p is searched again as p followed by each
digit and letter and as p followed by any other character; rows come back in ascending
last-name order, so the capped answer's first page holds the names that are exactly p. A
prefix still capped at MAX_PREFIX characters is left as a search_capped issue.

The rows of one document share its /Record/View/<record id> link, which keys the document
(the record page itself is disallowed by robots.txt and is not read). Rows give the year the
document was recorded, not its day, and no instrument number, so documents load into
instrument_year (V0059), never instrument: recorded_year is a year, not a date.

The results page carries one Google reCAPTCHA v3 script: it calls grecaptcha.execute with
action "detailSearchGridLink" when a link in the page is clicked, before the browser opens the
robots-disallowed record page. The table itself loads without a token and nothing here clicks a
link or opens a record page. The owner allowed this one script on this one host (decision of
2026-12-22, docs/sources/vendor-platforms.md): page() removes exactly that script from a
results page of digitalarchives.wa.gov before the challenge check, so any other reCAPTCHA,
bot wall or host is still refused, and nothing is ever solved.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import time
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, ClassVar
from urllib.parse import urlencode, urlsplit

from equity.adapters.base import Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.day_index import (
    DayIndexAdapter,
    DaySearch,
    SearchRefused,
    load_config,
)
from equity.adapters.http import Response
from equity.adapters.recorder_platform import (
    OTHER,
    ROLES,
    ChallengeError,
    challenge_marker,
    party_rows,
    platform_configs,
)
from equity.adapters.rows import RecordContext, canonical_json

PLATFORM = "wa_digital_archives"


class EmptyAnswer(SearchRefused):
    """A results table answered 200 with no body."""


PAGE_SIZE = 1000
ANSWER_CAP = 5000
MAX_PREFIX = 6
# The characters a last name is split on, then everything else after the prefix.
SPLIT_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
OTHER_CHAR = "[^A-Z0-9]"

# The owner's exception (2026-12-22): on this host's results tables only, the one script that
# asks reCAPTCHA v3 for a token when a result link is clicked. Matched whole, so an edited or
# different script still trips the challenge check.
ARCHIVE_HOST = "digitalarchives.wa.gov"
RESULTS_PATH = "/Search/ResultsTable/"
_LINK_RECAPTCHA = re.compile(
    r"<script>\s*\{\s*let links = Array\.from\(document\.querySelectorAll\('a'\)\);\s*"
    r"links\.forEach\(a => \{\s*a\.addEventListener\('click', function\(\) \{\s*"
    r"grecaptcha\.execute\('[\w-]+', \{ action: \"detailSearchGridLink\" \}\);\s*"
    r"\}\);\s*\}\);\s*\}\s*</script>"
)

_NO_RESULTS = '<div class="noSearchResults">'
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
_CELL = re.compile(r"aria-label=\"(Last Name|First Name|Party Type|Doc Type|Year|County|"
                   r"Legal Description): ([^\"]*)\"")  # fmt: skip
_RECORD = re.compile(r"/Record/View/([0-9A-Fa-f]+)")
_COUNT = re.compile(r"Records\s+([\d,]+)-([\d,]+)\s+of\s+([\d,]+)")
_CAPPED = "exceed our maximum display number"


@dataclass(frozen=True)
class Answer:
    """One results page: the search's row count, whether the site capped it, the rows."""

    total: int
    capped: bool
    rows: list[dict[str, str]]


def parse_results(text: str) -> Answer | None:
    """The rows of a ResultsTable page; None when it is not a results table."""
    m = _COUNT.search(text)
    rows = []
    for raw in _ROW.findall(text):
        rec = _RECORD.search(raw)
        if rec is None:
            continue
        cells = {k: " ".join(html.unescape(v).split()) for k, v in _CELL.findall(raw)}
        rows.append({"record_id": rec.group(1).upper(), "last": cells.get("Last Name", ""),
                     "first": cells.get("First Name", ""),
                     "party_type": cells.get("Party Type", ""),
                     "code": cells.get("Doc Type", ""), "year": cells.get("Year", ""),
                     "legal": cells.get("Legal Description", "")})  # fmt: skip
    if m is None:
        # An empty answer prints no count (a bare table, or the "No search results found."
        # notice the archive sends for a year a title has no records in); anything else
        # without one is not a results table.
        empty = "Search results" in text or _NO_RESULTS in text
        return Answer(0, False, []) if not rows and empty else None
    return Answer(int(m.group(3).replace(",", "")), _CAPPED in text, rows)


def fixture_record_id(record_id: str) -> str:
    """A fixture's stand-in for an archive record id: stable, so a document's party rows still
    share it, and hexadecimal, so no secrets scanner reads it as a key."""
    return "TEST" + hashlib.sha256(record_id.encode()).hexdigest()[:16].upper()


def party_name(last: str, first: str) -> str:
    return f"{last}, {first}" if last and first else (last or first)


def merge_rows(rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Documents from party rows: one per record id, its parties in row order, each kept once."""
    docs: dict[str, dict[str, Any]] = {}
    for r in rows:
        doc = docs.setdefault(r["record_id"], {"record_id": r["record_id"], "code": r["code"],
                                                "year": r["year"], "legal": r["legal"],
                                                "parties": []})  # fmt: skip
        party = {"name": party_name(r["last"], r["first"]), "party_type": r["party_type"]}
        if party["name"] and party not in doc["parties"]:
            doc["parties"].append(party)
    return list(docs.values())


class WADigitalArchives(DayIndexAdapter):
    """Base class: wa_digital_archives_adapters() makes one subclass per county title."""

    source_id: ClassVar[str] = PLATFORM
    pii_fields: ClassVar[tuple[str, ...]] = ("parties", "legal")
    title_id: ClassVar[int]
    record_series_id: ClassVar[int]
    # Party type (as the index prints it) -> instrument role: per document type first
    # (code_parties), then the title's default (party_roles); anything else is "other".
    party_roles: ClassVar[Mapping[str, str]]
    code_parties: ClassVar[Mapping[str, Mapping[str, str]]]
    health_year: ClassVar[int] = 2025

    def page(self, url: str, resp: Response) -> str:
        """The body of a 200 answer. On this host's results tables the one link-click
        reCAPTCHA v3 script the owner allowed is removed before the challenge check; any other
        challenge, here or on another page, raises as on every other source."""
        text = resp.content.decode("utf-8", errors="replace")
        parts = urlsplit(url)
        checked = text
        if parts.hostname == ARCHIVE_HOST and parts.path == RESULTS_PATH:
            checked = _LINK_RECAPTCHA.sub("", text, count=1)
        marker = challenge_marker(checked)
        if marker is not None:
            raise ChallengeError(f"{self.source_id}: {url} carries a challenge ({marker}); "
                                 "not attempted")  # fmt: skip
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {url}")
        return text

    @property
    def search_url(self) -> str:
        return f"{self.config.base_url}Collections/Search"

    def partitions(self) -> Iterator[dict[str, str]]:
        """One partition per recording year, from first_day's year through the last year that
        ended index_lag_days ago (the archive receives a year's records after it ends)."""
        cfg = self.config
        if cfg.first_day is None:
            raise RuntimeError(f"{self.source_id}: first_day is not set")
        today = self.client.now().astimezone(UTC).date()
        last = (today - timedelta(days=cfg.index_lag_days)).year - 1
        for year in range(cfg.first_day.year, last + 1):
            yield {"year": str(year)}

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        raise NotImplementedError(f"{self.source_id}: the archive is searched by year")

    # Seconds to wait before asking again after an empty results table (HTTP 200, no body):
    # the archive gives one now and then for a search after the session's first; asking the
    # same search again gets the table.
    EMPTY_RETRY_WAITS: ClassVar[tuple[float, ...]] = (30.0, 120.0, 300.0)

    def _ask(self, prefix: str, year: int, page: int, search_id: str | None) -> tuple[str, Answer]:
        """One results page; an empty answer is asked again (a fresh search when the page
        was the first) after each of EMPTY_RETRY_WAITS, then refused."""
        for wait in (*self.EMPTY_RETRY_WAITS, None):
            try:
                return self._ask_once(prefix, year, page, search_id)
            except EmptyAnswer:
                if wait is None:
                    raise
                time.sleep(wait)
        raise AssertionError("unreachable")

    def _ask_once(
        self, prefix: str, year: int, page: int, search_id: str | None
    ) -> tuple[str, Answer]:
        if search_id is None:
            form = {"TitleID": str(self.title_id), "RecordSeriesID": str(self.record_series_id),
                    "SearchType": "DetailedSearch", "LastName": prefix, "FirstName": "",
                    "MiddleName": "", "UseSoundex": "false", "PartyType": "", "Keywords": "",
                    "StartYear": str(year), "EndYear": str(year)}  # fmt: skip
            resp = self.client.post_form(self.search_url, form)
            try:
                answer = json.loads(self.page(self.search_url, resp))
            except ValueError:
                answer = None
            if not isinstance(answer, dict) or answer.get("Redirect") in (None, ""):
                raise SearchRefused(f"{self.source_id}: no search id for {prefix!r} {year}")
            search_id = str(answer["Redirect"])
        url = f"{self.config.base_url}Search/ResultsTable/?" + urlencode(
            {"id": search_id, "sortColumn": "-1", "direction": "", "pageSize": PAGE_SIZE,
             "page": page})  # fmt: skip
        text = self.page(url, self.client.get(url))
        if not text.strip():
            raise EmptyAnswer(f"{self.source_id}: {url} answered with an empty page")
        parsed = parse_results(text)
        if parsed is None:
            raise SearchRefused(f"{self.source_id}: {url} is not a results table")
        return search_id, parsed

    def search_year(
        self, year: int, prefixes: tuple[str, ...] = ("",), max_pages: int | None = None
    ) -> dict[str, Any]:
        """Every party row of `year` under `prefixes`, splitting capped prefixes (prefixes and
        max_pages narrow the read for fixtures: with max_pages a capped prefix is not split)."""
        rows: dict[tuple[str, ...], dict[str, str]] = {}
        queue, unresolved, requests = list(prefixes), [], 0

        def keep(found: list[dict[str, str]]) -> None:
            for r in found:
                rows.setdefault(tuple(r.values()), r)

        while queue:
            prefix = queue.pop(0)
            search_id, answer = self._ask(prefix, year, 1, None)
            requests += 2
            pages = 1
            if (answer.capped or answer.total >= ANSWER_CAP) and max_pages is not None:
                keep(answer.rows)  # a fixture keeps a capped prefix's first page, unsplit
                continue
            if answer.capped or answer.total >= ANSWER_CAP:
                # Rows come in ascending last-name order, so a capped answer begins with the
                # names that are exactly the prefix (read on while a page holds only those).
                exact = prefix if "[" not in prefix else ""
                page_rows = answer.rows
                while exact:
                    keep([r for r in page_rows if r["last"].upper() == exact])
                    if not page_rows or page_rows[-1]["last"].upper() != exact:
                        break
                    pages += 1
                    if pages * PAGE_SIZE > ANSWER_CAP:
                        unresolved.append(prefix)
                        break
                    _, more = self._ask(prefix, year, pages, search_id)
                    requests += 1
                    page_rows = more.rows
                if len(prefix.replace(OTHER_CHAR, "?")) < MAX_PREFIX:
                    queue.extend(prefix + c for c in SPLIT_CHARS)
                    queue.append(prefix + OTHER_CHAR)
                else:
                    unresolved.append(prefix)
                    keep(answer.rows)
                continue
            got = list(answer.rows)
            while len(got) < answer.total and (max_pages is None or pages < max_pages):
                pages += 1
                _, more = self._ask(prefix, year, pages, search_id)
                requests += 1
                if not more.rows:
                    break
                got.extend(more.rows)
            keep(got)
        docs = merge_rows(list(rows.values()))
        return {"year": year, "rows": len(rows), "requests": requests,
                "unresolved": sorted(set(unresolved)), "docs": docs}  # fmt: skip

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: year (YYYY); limit (fixtures): one page of last names starting with A, at
        most N documents of each type."""
        year = int(request.params["year"])
        limit = request.params.get("limit")
        self.new_session()
        found = (
            self.search_year(year)
            if limit is None
            else self.search_year(year, prefixes=("A",), max_pages=1)
        )
        docs = [d for d in found["docs"] if d["code"] not in self.config.excluded]
        if limit is not None:
            seen: dict[str, int] = {}
            kept = []
            for d in docs:
                seen[d["code"]] = seen.get(d["code"], 0) + 1
                if seen[d["code"]] <= int(limit):
                    kept.append(d)
            docs = kept
        body = {**found, "partial": limit is not None, "docs": docs}
        return Fetched(
            source_id=self.source_id,
            request=f"{self.search_url}#title={self.title_id}&year={year}",
            retrieved_at=self.client.now(),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    @classmethod
    def fixture_placeholders(cls) -> frozenset[str]:
        """Values scrub_fixture writes that name nobody: the test legal description
        (tests/test_fixture_privacy.py allows exactly these)."""
        from equity.adapters.day_index import TEST_LEGAL

        return frozenset({TEST_LEGAL})

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.day_index import TEST_LEGAL
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for d in data["docs"]:
            d["record_id"] = fixture_record_id(d["record_id"])
            for p in d["parties"]:
                if p["name"].strip().upper() not in cls.config.skip_names:
                    p["name"] = pseudonym("name", p["name"])
            d["legal"] = TEST_LEGAL if d["legal"] else ""
        return canonical_json(data)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        retrieved_year = fetched.retrieved_at.astimezone(UTC).year
        county = self.config.county_fips
        if data["unresolved"]:
            counts = {k: data[k] for k in ("year", "rows", "requests", "unresolved")}
            ctx = RecordContext(fetched, county, f"search-{data['year']}", "search", counts)
            yield ctx.source_record()
            yield ctx.fact("data_issue", issue_code="search_capped",
                           target_table="instrument_year", detail=counts)  # fmt: skip
        done: set[str] = set()
        for d in data["docs"]:
            if d["code"] in self.config.excluded or d["record_id"] in done:
                continue
            done.add(d["record_id"])
            yield from self._year_document(fetched, retrieved_year, d)

    def _year_document(
        self, fetched: Fetched, retrieved_year: int, d: Mapping[str, Any]
    ) -> Iterator[NormalizedRow]:
        cfg = self.config
        record = str(d["record_id"])
        ctx = RecordContext(fetched, cfg.county_fips, record, "recorder_document", dict(d))
        yield ctx.source_record()

        def issue(issue_code: str, /, **detail: Any) -> NormalizedRow:
            return ctx.fact("data_issue", issue_code=issue_code, target_table="instrument_year",
                            detail={"record_id": record, **detail})  # fmt: skip

        code = str(d["code"] or "")
        year = int(d["year"]) if str(d["year"]).isdigit() else None
        if not code or year is None:
            yield issue("missing_doc_type_or_recorded_year", code=code, year=d["year"])
            return
        if year > retrieved_year:
            yield issue("recorded_after_retrieval", recorded=str(year))
            return
        spec = cfg.codes.get(code)
        if spec is None:
            yield issue("unknown_doc_code", code=code)
            spec, raw = OTHER, code
        else:
            raw = spec.name or code
        uid = f"{self.source_id}:{record}"
        yield ctx.fact("instrument_year", instrument_uid=uid, record_id=record,
                       recorded_year=year, doc_type_raw=raw, doc_type=spec.doc_type,
                       legal_desc_raw=str(d["legal"] or "") or None)  # fmt: skip
        names: dict[str, list[str]] = {}
        own = self.code_parties.get(code, {})
        for p in d["parties"]:
            label = str(p["party_type"])
            role = own.get(label) or self.party_roles.get(label)
            if role is None:
                yield issue("unknown_party_type", code=code, party_type=label)
                role = "other"
            names.setdefault(role, []).append(str(p["name"]))
        yield from party_rows(ctx, self.source_id, record, uid,
                              ((role, role, n) for role, n in names.items()), cfg.skip_names,
                              edge_table="instrument_year_party")  # fmt: skip

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            self.new_session()
            _, answer = self._ask("A", self.health_year, 1, None)
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        ok = answer.total > 0 and all(r["record_id"] and r["code"] for r in answer.rows)
        detail = "ok" if ok else f"unexpected search answer ({answer.total} total)"
        return HealthReport(self.source_id, ok, now, detail, ("record_id", "code", "year"),
                            answer.total)  # fmt: skip


def wa_digital_archives_adapters() -> tuple[type[WADigitalArchives], ...]:
    """One adapter class per config/recorders/*.yaml with platform: wa_digital_archives."""
    out = []
    for d in platform_configs(PLATFORM):
        cfg = load_config(d)
        where = f"config/recorders/{cfg.source_id}.yaml"
        roles = {str(k): str(v) for k, v in (d.get("party_roles") or {}).items()}
        per_code = {str(c): {str(k): str(r) for k, r in (v.get("parties") or {}).items()}
                    for c, v in (d.get("codes") or {}).items()}  # fmt: skip
        bad = sorted({r for m in (roles, *per_code.values()) for r in m.values()} - set(ROLES))
        if bad:
            raise ValueError(f"{where}: party roles not instrument roles: {bad}")
        name = "WADigitalArchives_" + cfg.source_id.replace(".", "_")
        out.append(type(name, (WADigitalArchives,), {
            "source_id": cfg.source_id, "config": cfg, "title_id": int(d["title_id"]),
            "record_series_id": int(d["record_series_id"]), "party_roles": roles,
            "code_parties": per_code}))  # fmt: skip
    return tuple(out)
