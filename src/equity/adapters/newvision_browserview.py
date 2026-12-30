"""NewVision Systems BrowserView county clerk/recorder index, one recording day per partition.

One generic adapter for every county that runs BrowserView; each county is a YAML config in
config/recorders/ with `platform: newvision_browserview` (one source_id per county, e.g.
ny.erie.clerk_index). The site is an AngularJS page over a JSON API (no login, no cookies):

    GET  api/search/clientinfo   site flags (authentication, useRecaptcha, useRecaptchaV3,
                                 encryptData) and verifyDate. Read before every fetch: a fetch
                                 raises ChallengeError when a CAPTCHA, a login or encrypted
                                 search fields are switched on, and never attempts them.
    POST api/search              documents of the given codes recorded in a date range, one
                                 row per party ("*" the direct party, "" the reverse party;
                                 an older site marks them "D" and "R": the config's
                                 direct_party_code names the direct mark).
                                 At most 1,000 rows (_max_rows) and no further page: a group of
                                 codes over the cap is searched again code by code, and a code
                                 still over it once per first letter of the party name (the
                                 form's own Party Name box, `Party`), a full letter by its first
                                 two, and so on. The letters add up to the code's own count
                                 (Osceola 2020-07-23, TSASSN: 11,305); a code whose parts do
                                 not is kept partial with a search_capped issue.
    POST api/document            one document: execution date, court index number, book type
                                 and `links`, the documents it acts on (a satisfaction's
                                 judgment). Read only for codes whose config names a ref.

A county whose rows print a parcel number names the column in parcel_column: each number that
fits the pattern becomes an instrument_parcel row.

The fetched body is the kept search-row fields, the searches made, and the kept detail fields
as JSON. Instruments are <source_id>:<file_num> (the county file number); a document with no
file number is <doc_type>:<book>-<page>, the same key a link to it gives.

Bergen County (NJ) Clerk runs BrowserView too (bclrs.co.bergen.nj.us/BrowserView/) but its
clientinfo sets useRecaptchaV3 "1" (read 2026-12-11: reCAPTCHA v3 runs before every search),
so it has no config: an active CAPTCHA is never attempted (owner ruling 2026-12-11). Marion
County (FL) Clerk (nvweb.marioncountyclerk.org/BrowserView/) sets useRecaptchaV3 "1" with
maxSearchCountBeforeExpired "5" (read 2026-12-17), and Polk County (FL) Clerk
(apps.polkcountyclerk.net/browserviewor/) sets encryptData "1" (the search fields are
encrypted in the browser before the API takes them, read 2026-12-17): neither has a config.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.fl.citrus_civil import ExportClient
from equity.adapters.http import PoliteClient
from equity.adapters.recorder_platform import (
    OTHER,
    ChallengeError,
    CodeSpec,
    challenge_marker,
    code_specs,
    day_partitions,
    digits,
    iso_day,
    money,
    optional_day,
    party_rows,
    platform_configs,
    search_groups,
    source_row,
)
from equity.adapters.rows import RecordContext, canonical_json
from equity.schema.ids import sha256_hex

PLATFORM = "newvision_browserview"
# What a full search is split by, in the order names are common, so a day ends early.
NAME_LETTERS = "SMBCHRWGDLPTK" + "FAJENVOZIYQUX" + "0123456789"
_MARKS = re.compile(r"[^A-Z0-9]")
MAX_NAME_LETTERS = 6  # a name repeated over 1,000 times cannot be split: it stays search_capped
# Search-row fields kept (the cross-party name repeats another row's name; row ids and paging
# counters are dropped).
ROW_FIELDS = ("doc_id", "party_code", "party_name", "rec_date", "doc_type", "file_num", "book",
              "page", "consid_1", "doc_status", "legal_1", "town")  # fmt: skip
# Detail fields kept (not the clerk staff id, family-court docket numbers or fees).
DETAIL_FIELDS = ("book_type", "exec_date", "case_num")
LINK_FIELDS = ("link_cfn", "link_book", "link_page", "link_doctype", "invalid")
# clientinfo flags that put a CAPTCHA or a login in front of a search.
CAPTCHA_FLAGS = ("useRecaptcha", "useRecaptchaV3")
# Fixed sample used by health(): Erie judgment rolls on a weekday (78 party rows).
HEALTH_DAY = date(2026, 12, 1)
# An execution date the site fills in when the document has none (Osceola 2026-12-17).
NO_DATE = date(1900, 1, 1)
# The legal description scrub_fixture writes in place of a real one.
TEST_LEGAL = "Lot 1 - TEST SUBDIVISION"


@dataclass(frozen=True)
class ParcelColumn:
    """Where a county's search rows print a parcel number, and how it becomes a parcel_uid:
    <county_fips>-<uid with the pattern's groups>."""

    field: str
    pattern: re.Pattern[str]
    uid: str

    def parcel_uid(self, county_fips: str, number: str) -> str | None:
        m = self.pattern.fullmatch(number)
        return None if m is None else f"{county_fips}-{self.uid.format(*m.groups())}"


@dataclass(frozen=True)
class BrowserViewConfig:
    source_id: str
    name: str
    county_fips: str
    base_url: str
    first_day: date | None
    index_lag_days: int
    min_interval_s: float
    verified_status: frozenset[str]
    skip_names: frozenset[str]
    amount_doc_types: frozenset[str]
    consideration_doc_types: frozenset[str]
    search_groups: tuple[tuple[str, ...], ...]
    codes: Mapping[str, CodeSpec]
    terms: Mapping[str, Any]
    # The search rows' party_code of the direct party; every other code is the reverse party.
    direct_party_code: str = "*"
    parcel: ParcelColumn | None = None

    @property
    def row_fields(self) -> tuple[str, ...]:
        return ROW_FIELDS if self.parcel is None else (*ROW_FIELDS, self.parcel.field)

    def spec(self, code: str) -> CodeSpec | None:
        return self.codes.get(code)


def load_config(d: Mapping[str, Any]) -> BrowserViewConfig:
    where = f"config/recorders/{d['source_id']}.yaml"
    codes = code_specs(d["codes"], "direct", "reverse", where)
    interval = float(d["min_interval_s"])
    if interval < 2.0:
        raise ValueError(f"{where}: min_interval_s must be at least 2 s")
    column = d.get("parcel_column")
    return BrowserViewConfig(
        source_id=str(d["source_id"]),
        name=str(d["name"]),
        county_fips=str(d["county_fips"]),
        base_url=str(d["base_url"]),
        first_day=optional_day(d.get("first_day")),
        index_lag_days=int(d["index_lag_days"]),
        min_interval_s=interval,
        verified_status=frozenset(str(s) for s in d["verified_status"]),
        skip_names=frozenset(str(s).upper() for s in d.get("skip_names") or ()),
        amount_doc_types=frozenset(d["amount_doc_types"]),
        consideration_doc_types=frozenset(d["consideration_doc_types"]),
        search_groups=search_groups(d["search_groups"], codes, where),
        codes=codes,
        terms=d["terms"],
        direct_party_code=str(d.get("direct_party_code", "*")),
        parcel=None
        if column is None
        else ParcelColumn(
            str(column["field"]), re.compile(str(column["pattern"])), str(column["uid"])
        ),
    )


def doc_key(file_num: Any, doc_type: Any, book: Any, page: Any) -> str | None:
    """The instrument key: the county file number, else <doc_type>:<book>-<page>."""
    cfn = str(file_num or "").strip()
    if cfn:
        return cfn
    if book in (None, "") or page in (None, ""):
        return None
    return f"{str(doc_type).strip()}:{book}-{page}"


def captcha_flags(info: Mapping[str, Any]) -> list[str]:
    """clientinfo flags that put a CAPTCHA, a login or encrypted fields before a search."""
    on = [f for f in CAPTCHA_FLAGS if str(info.get(f, "0")) == "1"]
    if str(info.get("authentication", "0")) == "1":
        on.append("authentication")
    if str(info.get("encryptData", "0")) == "1":
        on.append("encryptData")
    return on


def scrubbed_parcel(number: str, column: ParcelColumn) -> str:
    """A made-up parcel number for a fixture: the same punctuation, every digit from a hash.
    A value of another shape (an address typed in the parcel column) becomes a test address."""
    if column.pattern.fullmatch(number.strip()) is None:
        return "1 TEST ST"
    digest = iter(str(int(sha256_hex(number.strip().encode()), 16)))
    return "".join(next(digest) if ch.isdigit() else ch for ch in number.strip())


def trim_detail(d: Mapping[str, Any]) -> dict[str, Any]:
    kept: dict[str, Any] = {k: d.get(k) for k in DETAIL_FIELDS}
    kept["links"] = [{k: link.get(k) for k in LINK_FIELDS} for link in d.get("links") or ()]
    return kept


def _starts(row: Mapping[str, Any], prefix: str) -> bool:
    """Whether a party row is of a name that starts so, as the site compares: letters and digits
    alone (Osceola's search for DE finds "D E SMITH" and "DE LA ROSA"). How the sites take an
    accented letter is not known, so it may count as the plain one or as a mark."""
    name = str(row.get("party_name") or "").upper()
    plain = unicodedata.normalize("NFKD", name)
    return any(_MARKS.sub("", n).startswith(prefix) for n in (name, plain))


def _entry(row: Mapping[str, Any]) -> tuple[str, str, str]:
    """What makes one index entry: the document, the side and the name."""
    return str(row.get("doc_id")), str(row.get("party_code")), str(row.get("party_name"))


class NewVisionBrowserView(Adapter):
    """Base class: browserview_adapters() makes one subclass per county config."""

    source_id: ClassVar[str] = "newvision.browserview"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "api"
    config: ClassVar[BrowserViewConfig]
    pii_fields: ClassVar[tuple[str, ...]] = ("party_name", "legal_1")

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.client = client or ExportClient(
            min_interval_s=self.config.min_interval_s, timeout_s=120.0
        )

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

    def _json(self, path: str, payload: Any | None) -> Any:
        url = self.config.base_url + path
        if payload is None:
            resp = self.client.get(url)
        else:
            client = self.client
            if not isinstance(client, ExportClient):
                raise TypeError("BrowserView needs an ExportClient (JSON POST)")
            resp = client.post_json(url, payload, {})
        text = resp.content.decode("utf-8", errors="replace")
        marker = challenge_marker(text)
        if marker is not None:
            raise ChallengeError(f"{self.source_id}: {url} answered with a challenge ({marker})")
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {url}")
        try:
            return json.loads(text)
        except ValueError as exc:
            raise RuntimeError(f"{self.source_id}: {url} did not answer JSON") from exc

    def client_info(self) -> Mapping[str, Any]:
        """The site flags; raises ChallengeError when a CAPTCHA or a login is switched on."""
        info = self._json("api/search/clientinfo", None)
        if not isinstance(info, dict):
            raise RuntimeError(f"{self.source_id}: clientinfo is not an object")
        on = captcha_flags(info)
        if on:
            raise ChallengeError(
                f"{self.source_id}: the site requires {', '.join(on)} before a search; "
                "not attempted (no CAPTCHAs, logins or bot-wall bypass)"
            )
        return info

    def search(
        self, day: date, codes: tuple[str, ...], party: str = ""
    ) -> tuple[list[dict[str, Any]], int]:
        """Party rows of these codes recorded on `day` (of names that start with `party`), and
        the search's total row count."""
        stamp = day.strftime("%Y%m%d")
        payload = {"DocTypes": ",".join(codes), "FromDate": stamp, "ToDate": stamp,
                   "MaxRows": 0, "RowsPerPage": 0, "StartRow": 0}  # fmt: skip
        if party:
            payload["Party"] = party
        data = self._json("api/search", payload)
        if not isinstance(data, list):
            raise RuntimeError(f"{self.source_id}: search {codes} did not return a list")
        total = int(data[0].get("_total_rows") or len(data)) if data else 0
        return [{k: r.get(k) for k in self.config.row_fields} for r in data], total

    def _search_group(
        self, day: date, codes: tuple[str, ...], rows: list[dict[str, Any]],
        searches: list[dict[str, Any]],
    ) -> None:  # fmt: skip
        got, total = self.search(day, codes)
        if total > len(got) and len(codes) > 1:
            searches.append({"codes": list(codes), "total": total, "rows": len(got),
                             "split": True})  # fmt: skip
            for code in codes:
                self._search_group(day, (code,), rows, searches)
            return
        entry: dict[str, Any] = {"codes": list(codes), "total": total, "rows": len(got),
                                 "split": False}  # fmt: skip
        if total > len(got):
            got, entry["by_name"] = self._by_name(day, codes, "", got, total)
            entry["rows"] = len(got)
        searches.append(entry)
        rows.extend(got)

    def _by_name(
        self, day: date, codes: tuple[str, ...], prefix: str,
        first: list[dict[str, Any]], total: int,
    ) -> tuple[list[dict[str, Any]], int]:  # fmt: skip
        """(rows, searches made) of a search that found `total` rows and showed only `first`,
        read again by the next letter of the party name until it is whole. Rows of `first` whose
        name no letter reaches (it has none, or ends at `prefix`) are kept from there."""
        got: list[dict[str, Any]] = []
        asked = 0
        for letter in NAME_LETTERS:
            if len(got) >= total:
                break  # every row is read: the letters left hold none
            name = prefix + letter
            part, n = self.search(day, codes, name)
            asked += 1
            if not all(_starts(r, name) for r in part):
                continue  # the site did not take the letter: this is another search's answer
            if n > len(part) and len(name) < MAX_NAME_LETTERS:
                part, more = self._by_name(day, codes, name, part, n)
                asked += more
            got += part
        seen = {_entry(r) for r in got}
        got += [r for r in first if _entry(r) not in seen]
        return got, asked

    def detail(self, doc_id: Any) -> dict[str, Any] | None:
        data = self._json("api/document", {"Token": None, "RecaptchaResponseV3": "",
                                           "ID": f" {doc_id}"})  # fmt: skip
        if isinstance(data, list):
            data = data[0] if data else None
        return trim_detail(data) if isinstance(data, dict) else None

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (YYYY-MM-DD); limit (fixtures): keep at most N documents of each code."""
        cfg = self.config
        day = date.fromisoformat(request.params["day"])
        info = self.client_info()
        rows: list[dict[str, Any]] = []
        searches: list[dict[str, Any]] = []
        for group in cfg.search_groups:
            self._search_group(day, group, rows, searches)
        order: dict[str, str] = {}
        for r in rows:
            order.setdefault(str(r["doc_id"]), str(r["doc_type"]).strip())
        limit = request.params.get("limit")
        if limit is not None:
            per_code: dict[str, int] = defaultdict(int)
            keep: set[str] = set()
            for doc_id, code in order.items():
                per_code[code] += 1
                if per_code[code] <= int(limit):
                    keep.add(doc_id)
            rows = [r for r in rows if str(r["doc_id"]) in keep]
            order = {k: v for k, v in order.items() if k in keep}
        details: dict[str, Any] = {}
        for doc_id, code in order.items():
            spec = cfg.spec(code)
            if spec is not None and spec.ref is not None:
                details[doc_id] = self.detail(doc_id)
        body = {"day": day.isoformat(), "verify_date": info.get("verifyDate"),
                "searches": searches, "rows": rows, "details": details}  # fmt: skip
        return Fetched(
            source_id=self.source_id,
            request=f"{cfg.base_url}api/search?day={day.isoformat()}",
            retrieved_at=self.client.now(),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Party names become pseudonyms (placeholders such as SATISFACTION stay); a legal
        description becomes a test lot; a court index number becomes a test number (it leads
        to the case and its parties)."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for r in data["rows"]:
            name = r.get("party_name")
            if name and str(name).strip().upper() not in cls.config.skip_names:
                r["party_name"] = pseudonym("name", name)
            if r.get("legal_1"):
                r["legal_1"] = TEST_LEGAL
            column = cls.config.parcel
            if column is not None and r.get(column.field):
                r[column.field] = scrubbed_parcel(str(r[column.field]), column)
        for d in data["details"].values():
            if d and d.get("case_num"):
                d["case_num"] = "TEST-" + pseudonym("case", d["case_num"]).split()[-1]
        return canonical_json(data)

    @classmethod
    def fixture_placeholders(cls) -> frozenset[str]:
        """Values in pii_fields that name nobody: the placeholder party names (skip_names) and
        the test legal description scrub_fixture writes (tests/test_fixture_privacy.py allows
        exactly these)."""
        return frozenset({*cls.config.skip_names, TEST_LEGAL.upper()})

    # --- rows -----------------------------------------------------------------------------

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        today = fetched.retrieved_at.astimezone(UTC).date()
        county = self.config.county_fips
        for s in data["searches"]:
            if s["split"] or s["total"] <= s["rows"]:
                continue
            key = f"search-{data['day']}-{','.join(s['codes'])}"
            ctx = RecordContext(fetched, county, key, "search", s)
            yield ctx.source_record()
            yield ctx.fact("data_issue", issue_code="search_capped", target_table="instrument",
                           detail={"day": data["day"], **s})  # fmt: skip
        docs: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
        for r in data["rows"]:
            docs[str(r["doc_id"])].append(r)
        by_number: dict[str, int] = defaultdict(int)
        for rows in docs.values():
            cfn = str(rows[0].get("file_num") or "").strip()
            if cfn:
                by_number[cfn] += 1
        shared = {cfn for cfn, n in by_number.items() if n > 1}
        for doc_id, rows in docs.items():
            yield from self._document(
                fetched, today, doc_id, rows, data["details"].get(doc_id), shared
            )

    def _document(
        self,
        fetched: Fetched,
        today: date,
        doc_id: str,
        rows: list[Mapping[str, Any]],
        detail: Mapping[str, Any] | None,
        shared: Collection[str] = (),
    ) -> Iterator[NormalizedRow]:
        cfg = self.config
        first = rows[0]
        code = str(first.get("doc_type") or "").strip()
        key = doc_key(first.get("file_num"), code, first.get("book"), first.get("page"))
        # The index can list two documents under one file number (seen on 2018-11-07, book
        # 317 pages 4402 and 4404): each keeps its own key, its book and page or else its doc id.
        shared_number = key if key in shared else None
        if shared_number is not None:
            where = doc_key("", code, first.get("book"), first.get("page")) or f"doc-{doc_id}"
            key = f"{shared_number}:{where}"
        raw = {"rows": rows, "detail": detail}
        ctx = RecordContext(fetched, cfg.county_fips, key or f"doc-{doc_id}", "clerk_document",
                            raw)  # fmt: skip
        yield ctx.source_record()

        def issue(issue_code: str, table: str, /, **detail: Any) -> NormalizedRow:
            return ctx.fact("data_issue", issue_code=issue_code, target_table=table,
                            detail={"doc_id": doc_id, **detail})  # fmt: skip

        if shared_number is not None:
            yield issue("file_number_shared", "instrument", file_num=shared_number)
        recorded_on = iso_day(first.get("rec_date"))
        if not code or recorded_on is None or key is None:
            yield issue("missing_doc_type_or_recorded_date", "instrument", code=code,
                        recorded=first.get("rec_date"), file_num=first.get("file_num"))  # fmt: skip
            return
        if recorded_on > today:
            yield issue("recorded_after_retrieval", "instrument", recorded=str(recorded_on))
            return
        spec = cfg.spec(code)
        if spec is None:
            yield issue("unknown_doc_code", "instrument", code=code)
            spec = OTHER
        if spec.ref is not None and detail is None:
            yield issue("detail_page_missing", "instrument", code=code)
        status = str(first.get("doc_status") or "").strip()
        if status not in cfg.verified_status:
            yield issue("unverified_index_entry", "instrument", code=code, status=status)
        amount = money(first.get("consid_1"))
        price = amount if spec.doc_type in cfg.consideration_doc_types else None
        principal = amount if spec.doc_type in cfg.amount_doc_types else None
        legal = " ".join(str(first.get("legal_1") or "").split()) or None
        uid = f"{self.source_id}:{key}"
        cfn = str(first.get("file_num") or "").strip() or None
        book = first.get("book")
        page = first.get("page")
        executed = iso_day(detail.get("exec_date")) if detail else None
        yield ctx.fact(
            "instrument",
            instrument_uid=uid,
            instrument_number=cfn,
            book_type=(str(detail.get("book_type") or "").strip() or None) if detail else None,
            book=None if book in (None, "") else str(book),
            page=None if page in (None, "") else str(page),
            doc_type_raw=code,
            doc_type=spec.doc_type,
            recorded_on=recorded_on,
            # County file numbers run in recording order, so they order a day.
            recorded_seq=digits(cfn) if cfn else None,
            executed_on=executed if executed != NO_DATE else None,
            consideration=price,
            principal_amount=principal,
            max_secured_amount=None,
            maturity_date=None,
            amount_source="index" if (price or principal) is not None else None,
            legal_desc_raw=legal,
        )
        mark = cfg.direct_party_code
        direct = [str(r.get("party_name") or "") for r in rows if r.get("party_code") == mark]
        reverse = [str(r.get("party_name") or "") for r in rows if r.get("party_code") != mark]
        yield from party_rows(
            ctx,
            self.source_id,
            key,
            uid,
            (("direct", spec.first, direct), ("reverse", spec.second, reverse)),
            cfg.skip_names,
        )
        if cfg.parcel is not None:
            field = cfg.parcel.field
            numbers = dict.fromkeys(str(r.get(field) or "").strip() for r in rows)
            for number in (n for n in numbers if n):
                puid = cfg.parcel.parcel_uid(cfg.county_fips, number)
                if puid is None:
                    yield issue("unparsable_parcel_number", "instrument_parcel", number=number)
                    continue
                yield ctx.fact(
                    "instrument_parcel",
                    instrument_uid=uid,
                    parcel_uid=puid,
                    method="index_parcel_id",
                    evidence={"parcel_number": number},
                )
        if spec.ref is None or detail is None:
            return
        for link in detail.get("links") or ():
            if link.get("invalid"):
                continue
            to_key = doc_key(link.get("link_cfn"), link.get("link_doctype"),
                             link.get("link_book"), link.get("link_page"))  # fmt: skip
            if to_key is None or to_key == key:
                continue
            yield ctx.fact(
                "instrument_ref",
                from_uid=uid,
                to_uid=f"{self.source_id}:{to_key}",
                ref_type=spec.ref,
                scope_parcel_uid=None,
                method="index_xref",
            )

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            self.client_info()
            first = self.config.search_groups[0]
            rows, total = self.search(HEALTH_DAY, first)
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        ok = bool(rows) and all("party_name" in r and "doc_id" in r for r in rows)
        detail = "ok" if ok else f"unexpected search answer ({len(rows)} rows)"
        return HealthReport(self.source_id, ok, now, detail, ROW_FIELDS, total)


def browserview_adapters() -> tuple[type[NewVisionBrowserView], ...]:
    """One adapter class per config/recorders/*.yaml with platform: newvision_browserview."""
    out = []
    for d in platform_configs(PLATFORM):
        cfg = load_config(d)
        name = "BrowserView_" + cfg.source_id.replace(".", "_")
        out.append(type(name, (NewVisionBrowserView,), {"source_id": cfg.source_id,
                                                        "config": cfg}))  # fmt: skip
    return tuple(out)
