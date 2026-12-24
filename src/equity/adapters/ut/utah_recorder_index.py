"""Utah County (UT) Recorder: the land-records entry index, one recording day per partition.

Two pages of www.utahcounty.gov/LandRecords (config/recorders/ut.utah.recorder_index.yaml):

    EntryRecDate.asp?avEntryDate=MM/DD/YYYY   the day list: entry number, recorded timestamp,
                                              KOI (kind of instrument) code, first grantor and
                                              first grantee of every entry recorded that day
    document.asp?aventry=N&avyear=YYYY        one entry: consideration, every grantor and
                                              grantee, parcel serials, the entry it releases

A fetch reads the day list, then the detail page of each entry whose KOI code maps to a doc
type in the config's detail_doc_types (deeds, trust deeds, releases, assignments, liens and
judgments); other codes load from the day list alone. The fetched body is the parsed fields
as JSON (the tax address and the recording party on the detail page are not kept). Excluded
codes (vital and family records, military discharges) are dropped from the day list before
anything is stored.

Instruments are <year>-<entry> (entry numbers restart every year). Serial numbers
(67:227:0464) are Utah County parcel ids without the colons (ut.utah.parcels PARCELID
672270464, parcel_uid 49049-672270464). A "Releases" link names the entry acted on, written
as an instrument_ref of the code's configured type (releases, assigns, partial_release ...).

Source: https://www.utahcounty.gov/LandRecords/ (robots.txt "User-agent: * / Disallow:",
re-read 2026-12-09). Terms: utahcounty.gov/disclaimer.html, "personal or informational use";
the owner approved building it on 2026-12-09 (terms block in the config).
"""

from __future__ import annotations

import html
import json
import re
from collections import defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from functools import cache
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

BASE = "https://www.utahcounty.gov/LandRecords/"
DAY_URL = BASE + "EntryRecDate.asp"
DETAIL_URL = BASE + "document.asp"
CONFIG = "recorders/ut.utah.recorder_index.yaml"
COUNTY = "49049"
# Fields replaced with pseudonyms when recording fixtures (the repo is public).
PII_FIELDS: tuple[str, ...] = ("party1", "party2", "name")
# Roles on which a TEE / SUBTEE / SUCTEE tag makes the party the trust deed's trustee.
LENDER_SIDE = frozenset({"lender", "creditor", "other", "trustee"})
# Sample day used by health(): a weekday with every common code (393 entries).
HEALTH_DAY = date(2026, 12, 1)
# The county adds parcel serials to an entry about a week after recording (read 2026-12-09,
# detail-fetched entries with serials: 12-01 231 of 283, 12-03 11 of 277, 12-04..08 1 of 653).
# A built day is never re-read, so a day is loaded only once it is this many days old.
INDEX_LAG_DAYS = 14

_ROW = re.compile(
    r'avEntry=(\d+)&(?:amp;)?avYear=(\d{4})"[^>]*>[^<]*</a>.*?'
    r"<td[^>]*>\s*([^<]*?)\s*(?:<br>)?\s*</td>\s*"
    r"<td[^>]*>\s*([^<]*?)\s*</td>\s*<td[^>]*>(.*?)</td>\s*<td[^>]*>(.*?)</td>",
    re.S | re.I,
)
_TAG = re.compile(r"<[^>]+>")
_LINK = re.compile(r"""<a\s+href=['"]([^'"]*)['"][^>]*>(.*?)(?:</a>|<br>|$)""", re.S | re.I)
_RELEASE = re.compile(r"aventry=(\d+)&(?:amp;)?avyear=(\d{4})['\"]>\s*Type\s+(\w+)", re.I)
_TIE = re.compile(r"aventry=(\d+)&(?:amp;)?avyear=(\d{4})", re.I)
_SERIAL = re.compile(r"av_serial=([^'\"&>]+)", re.I)


@dataclass(frozen=True)
class KoiCode:
    doc_type: str
    grantors: str
    grantees: str
    ref: str | None


@dataclass(frozen=True)
class UtahConfig:
    codes: Mapping[str, KoiCode]
    first_day: date | None
    min_interval_s: float
    detail_doc_types: frozenset[str]
    amount_doc_types: frozenset[str]
    consideration_doc_types: frozenset[str]
    trustee_tags: frozenset[str]
    no_serial: str
    serial_pattern: re.Pattern[str]
    exclude_codes: frozenset[str]
    terms: Mapping[str, Any]

    def spec(self, code: str) -> KoiCode | None:
        return self.codes.get(code)

    def wants_detail(self, code: str) -> bool:
        spec = self.codes.get(code)
        return spec is not None and spec.doc_type in self.detail_doc_types


@cache
def load_config() -> UtahConfig:
    import yaml

    d = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))
    first = d.get("first_day")
    return UtahConfig(
        codes={
            str(k): KoiCode(
                str(v["doc_type"]), str(v["grantors"]), str(v["grantees"]), v.get("ref")
            )
            for k, v in d["codes"].items()
        },
        first_day=None if first is None else date.fromisoformat(str(first)),
        min_interval_s=float(d["min_interval_s"]),
        detail_doc_types=frozenset(d["detail_doc_types"]),
        amount_doc_types=frozenset(d["amount_doc_types"]),
        consideration_doc_types=frozenset(d["consideration_doc_types"]),
        trustee_tags=frozenset(d["trustee_tags"]),
        no_serial=str(d["no_serial"]),
        serial_pattern=re.compile(str(d["serial_pattern"])),
        exclude_codes=frozenset(str(c) for c in d["exclude_codes"]),
        terms=d["terms"],
    )


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).split())


def parse_day(page: str) -> list[dict[str, str]]:
    """Day list rows: entry, year, recorded (M/D/YYYY h:mm:ss AM), code, party1, party2."""
    return [
        {
            "entry": e,
            "year": y,
            "recorded": _text(ts),
            "code": _text(code),
            "party1": _text(p1),
            "party2": _text(p2),
        }
        for e, y, ts, code, p1, p2 in _ROW.findall(page)
    ]


def day_shown(page: str) -> date | None:
    """The day a day list says it is for: its heading, there even when no entry is listed."""
    m = re.search(r"Document Recordings for:\s*([\d/]+)", _text(page))
    return None if m is None else us_date(m.group(1))


def day_paginated(page: str) -> bool:
    """True when the day list links to a further page of itself (never seen: a day's list
    has come back whole, up to 602 rows): the rows past the first page would be missing."""
    return bool(re.search(r"href=['\"][^'\"]*EntryRecDate\.asp", page, re.I))


def _field(page: str, label: str) -> str | None:
    """Inner HTML of the cell after the cell whose text starts with `label`."""
    m = re.search(
        rf"<td[^>]*>\s*{re.escape(label)}[^<]*(?:<[^>]+>[^<]*)*?</td>\s*<td[^>]*>(.*?)</td>",
        page,
        re.S | re.I,
    )
    return None if m is None else m.group(1)


def _names(cell: str | None) -> list[dict[str, str]]:
    """Grantor/grantee cell -> [{name, tag}]: one name per line, a tag after the link."""
    out = []
    for line in re.split(r"<br\s*/?>", cell or "", flags=re.I):
        m = re.search(r"<a\s[^>]*>(.*?)</a>(.*)", line, re.S | re.I)
        name, tag = (_text(m.group(1)), _text(m.group(2))) if m else (_text(line), "")
        if name:
            out.append({"name": name, "tag": tag})
    return out


def parse_detail(page: str) -> dict[str, Any] | None:
    """The fields kept from a detail page, or None when it holds no entry."""
    kind = _field(page, "Kind of Inst")
    if kind is None:
        return None
    m = re.search(r"Consideration:\s*([^<]*)<", page, re.I)
    legal = _field(page, "Abbv Taxing Desc")
    legal_text = None
    if legal is not None:
        legal_text = _text(re.split(r"<p\b", legal, maxsplit=1, flags=re.I)[0]) or None
    return {
        "recorded": _text(_field(page, "Recorded:") or ""),
        "instrument_date": _text(_field(page, "Instrument Date:") or ""),
        "consideration": "" if m is None else _text(m.group(1)),
        "kind": _text(kind),
        "grantors": _names(_field(page, "Grantor(s):")),
        "grantees": _names(_field(page, "Grantee(s):")),
        "serials": [_text(s) for s in _SERIAL.findall(_field(page, "Serial Number(s):") or "")],
        "ties": [
            {"entry": e, "year": y} for e, y in _TIE.findall(_field(page, "Tie Entry(s):") or "")
        ],
        "releases": [
            {"entry": e, "year": y, "type": t}
            for e, y, t in _RELEASE.findall(_field(page, "Releases:") or "")
        ],
        "legal": legal_text,
    }


def us_date(value: str) -> date | None:
    """'12/1/2026' or '12/1/2026 8:34:50 AM' -> date (a calendar date: no time zone)."""
    parts = value.split(" ", 1)[0].split("/")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None
    try:
        return date(int(parts[2]), int(parts[0]), int(parts[1]))
    except ValueError:
        return None


def money(value: str) -> Decimal | None:
    """'$426,903.00' -> Decimal; zero, blank or unreadable -> None."""
    raw = value.replace("$", "").replace(",", "").strip()
    if not raw:
        return None
    try:
        amt = Decimal(raw)
    except InvalidOperation:
        return None
    return None if amt <= 0 else amt.quantize(Decimal("0.01"))


def instrument_uid(year: str, entry: str) -> str:
    return f"{UtahRecorderIndex.source_id}:{year}-{entry}"


def parcel_uid(serial: str) -> str:
    return f"{COUNTY}-{serial.replace(':', '')}"


class UtahRecorderIndex(Adapter):
    source_id: ClassVar[str] = "ut.utah.recorder_index"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = PII_FIELDS

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = load_config()
        self.client = client or PoliteClient(
            min_interval_s=self.config.min_interval_s, timeout_s=120.0
        )

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id,
            "kind": "recorder",
            "jurisdiction": COUNTY,
            "access_method": self.access_method,
            "base_url": BASE,
            "terms_url": t["url"],
            "terms_summary": t["summary"],
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        """One partition per calendar day, first_day through INDEX_LAG_DAYS ago."""
        first = self.config.first_day
        if first is None:
            raise RuntimeError(
                f"{self.source_id}: first_day is not set in config/{CONFIG} (owner decision: "
                "how far back to load); build chosen days with params day=YYYY-MM-DD"
            )
        last = self.client.now().astimezone(UTC).date() - timedelta(days=INDEX_LAG_DAYS)
        day = first
        while day <= last:
            yield {"day": day.isoformat()}
            day += timedelta(days=1)

    def _get(self, url: str, params: Mapping[str, str]) -> str:
        resp = self.client.get(url, params)
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} from {url} {dict(params)}")
        return resp.content.decode("latin-1")

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (YYYY-MM-DD); limit (fixtures): keep at most N entries of each code."""
        cfg = self.config
        day = date.fromisoformat(request.params["day"])
        params = {"avEntryDate": day.strftime("%m/%d/%Y")}
        page = self._get(DAY_URL, params)
        if day_shown(page) != day:  # a maintenance page is not a day without recordings
            raise RuntimeError(f"{self.source_id}: the answer for {day} is not its day list")
        rows = [r for r in parse_day(page) if r["code"] not in cfg.exclude_codes]
        limit = request.params.get("limit")
        if limit is not None:
            seen: dict[str, int] = defaultdict(int)
            kept = []
            for r in rows:
                seen[r["code"]] += 1
                if seen[r["code"]] <= int(limit):
                    kept.append(r)
            rows = kept
        entries: list[dict[str, Any]] = []
        for r in rows:
            entry: dict[str, Any] = {**r, "detail": None}
            if cfg.wants_detail(r["code"]):
                detail = self._get(DETAIL_URL, {"avEntry": r["entry"], "avYear": r["year"]})
                entry["detail"] = parse_detail(detail)
            entries.append(entry)
        body = {"day": day.isoformat(), "paginated": day_paginated(page), "entries": entries}
        return Fetched(
            source_id=self.source_id,
            request=f"{DAY_URL}?avEntryDate={day.strftime('%m%%2F%d%%2F%Y')}",
            retrieved_at=self.client.now(),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    @staticmethod
    def scrub_fixture(content: bytes) -> bytes:
        """Party names become pseudonyms (tags kept); a legal description becomes a test lot
        (it can locate a home)."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for e in data["entries"]:
            for col in ("party1", "party2"):
                if e.get(col):
                    e[col] = pseudonym("name", e[col])
            d = e.get("detail")
            if d is None:
                continue
            for side in ("grantors", "grantees"):
                for p in d[side]:
                    p["name"] = pseudonym("name", p["name"])
            if d.get("legal") and not d["legal"].upper().startswith("NO LEGAL"):
                d["legal"] = "Lot 1 - TEST SUBDIVISION"
        return canonical_json(data)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        today = fetched.retrieved_at.astimezone(UTC).date()
        if data.get("paginated"):
            ctx = RecordContext(
                fetched, COUNTY, f"day-{data['day']}", "day_list", {"day": data["day"]}
            )
            yield ctx.source_record()
            yield ctx.fact(
                "data_issue",
                issue_code="day_list_paginated",
                target_table="instrument",
                detail={"day": data["day"]},
            )
        done: set[str] = set()
        for e in data["entries"]:
            key = f"{e['year']}-{e['entry']}"
            if key in done or e["code"] in self.config.exclude_codes:
                continue
            done.add(key)
            yield from self._entry(fetched, today, e)

    def _entry(
        self, fetched: Fetched, today: date, e: Mapping[str, Any]
    ) -> Iterator[NormalizedRow]:
        cfg = self.config
        key = f"{e['year']}-{e['entry']}"
        ctx = RecordContext(fetched, COUNTY, key, "recorder_entry", dict(e))
        yield ctx.source_record()

        def issue(code: str, table: str, /, **detail: Any) -> NormalizedRow:
            return ctx.fact(
                "data_issue", issue_code=code, target_table=table, detail={"entry": key, **detail}
            )

        d: Mapping[str, Any] | None = e.get("detail")
        recorded_on = us_date(e["recorded"])
        if not e["code"] or recorded_on is None:
            yield issue(
                "missing_doc_type_or_recorded_date",
                "instrument",
                code=e["code"],
                recorded=e["recorded"],
            )
            return
        if recorded_on > today:
            yield issue("recorded_after_retrieval", "instrument", recorded=str(recorded_on))
            return
        spec = cfg.spec(e["code"])
        if spec is None:
            yield issue("unknown_doc_code", "instrument", code=e["code"])
            spec = KoiCode("OTHER", "other", "other", None)
        if cfg.wants_detail(e["code"]) and d is None:
            yield issue("detail_page_missing", "instrument", code=e["code"])
        amount = money(d["consideration"]) if d else None
        price = amount if spec.doc_type in cfg.consideration_doc_types else None
        principal = amount if spec.doc_type in cfg.amount_doc_types else None
        legal = d.get("legal") if d else None
        if legal and legal.upper().startswith("NO LEGAL"):
            legal = None
        uid = instrument_uid(e["year"], e["entry"])
        yield ctx.fact(
            "instrument",
            instrument_uid=uid,
            instrument_number=f"{e['entry']}-{e['year']}",
            book_type=None,
            book=None,
            page=None,
            doc_type_raw=e["code"],
            doc_type=spec.doc_type,
            recorded_on=recorded_on,
            # Entry numbers run in recording order within a year, so they order a day.
            recorded_seq=int(e["entry"]),
            executed_on=us_date(d["instrument_date"]) if d else None,
            consideration=price,
            principal_amount=principal,
            max_secured_amount=None,
            maturity_date=None,
            amount_source="index" if (price or principal) is not None else None,
            legal_desc_raw=legal,
        )
        yield from self._parties(ctx, uid, key, spec, e, d)
        parcels: list[str] = []
        for serial in dict.fromkeys(d["serials"] if d else []):
            if serial == cfg.no_serial:
                continue
            if not cfg.serial_pattern.match(serial):
                yield issue("unparsable_serial", "instrument_parcel", serial=serial)
                continue
            puid = parcel_uid(serial)
            parcels.append(puid)
            yield ctx.fact(
                "instrument_parcel",
                instrument_uid=uid,
                parcel_uid=puid,
                method="index_parcel_id",
                evidence={"serial": serial},
            )
        if d is not None and not parcels and spec.doc_type in ("DEED_OF_TRUST", "MORTGAGE"):
            yield issue("no_parcel_serial", "instrument_parcel", code=e["code"])
        yield from self._refs(uid, spec, d, parcels, ctx, issue)

    def _parties(
        self,
        ctx: RecordContext,
        uid: str,
        key: str,
        spec: KoiCode,
        e: Mapping[str, Any],
        d: Mapping[str, Any] | None,
    ) -> Iterator[NormalizedRow]:
        if d is not None:
            sides = (
                ("grantor", spec.grantors, d["grantors"]),
                ("grantee", spec.grantees, d["grantees"]),
            )
        else:
            sides = (
                ("grantor", spec.grantors, [{"name": e["party1"], "tag": ""}]),
                ("grantee", spec.grantees, [{"name": e["party2"], "tag": ""}]),
            )
        seen: dict[str, set[str]] = defaultdict(set)
        for side, base_role, people in sides:
            for p in people:
                name = " ".join(str(p["name"]).split())
                if not name:
                    continue
                tags = set(str(p.get("tag", "")).split())
                role = (
                    "trustee"
                    if base_role in LENDER_SIDE and tags & self.config.trustee_tags
                    else base_role
                )
                if name in seen[role]:
                    continue
                seen[role].add(name)
                nc = classify(name)
                party_id = stable_id(self.source_id, key, side, role, clean(name))
                yield ctx.fact(
                    "party",
                    party_id=party_id,
                    raw_name=name,
                    party_kind=nc.party_kind,
                    org_form=nc.org_form,
                    org_name_norm=nc.org_name_norm,
                    address_id=None,
                )
                yield ctx.fact(
                    "instrument_party",
                    instrument_uid=uid,
                    party_id=party_id,
                    role=role,
                    seq=len(seen[role]),
                )

    @staticmethod
    def _refs(
        uid: str,
        spec: KoiCode,
        d: Mapping[str, Any] | None,
        parcels: list[str],
        ctx: RecordContext,
        issue: Any,
    ) -> Iterator[NormalizedRow]:
        if d is None or spec.ref is None:
            return
        for link in d["releases"]:
            to_uid = instrument_uid(link["year"], link["entry"])
            if to_uid == uid:
                continue
            scope = None
            if spec.ref == "partial_release":
                if len(parcels) != 1:
                    yield issue(
                        "partial_release_scope_ambiguous",
                        "instrument_ref",
                        target=to_uid,
                        parcels=len(parcels),
                    )
                    continue
                scope = parcels[0]
            yield ctx.fact(
                "instrument_ref",
                from_uid=uid,
                to_uid=to_uid,
                ref_type=spec.ref,
                scope_parcel_uid=scope,
                method="index_xref",
            )

    def health(self) -> HealthReport:
        try:
            page = self._get(DAY_URL, {"avEntryDate": HEALTH_DAY.strftime("%m/%d/%Y")})
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, datetime.now(UTC), repr(exc))
        rows = parse_day(page)
        ok = "Party 1 (Grantor)" in page and len(rows) > 100
        shape = ("entry", "year", "recorded", "code", "party1", "party2")
        return HealthReport(
            self.source_id,
            ok,
            datetime.now(UTC),
            "ok" if ok else f"unexpected day list ({len(rows)} rows)",
            shape,
        )
