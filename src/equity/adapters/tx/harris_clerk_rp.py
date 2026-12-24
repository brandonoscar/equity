"""Harris County (TX) Clerk: Real Property index (deeds of trust, releases, assignments...).

The clerk's public index search (config/recorders/tx.harris.clerk.rp.yaml) is an ASP.NET
form. One search is one recording day and one instrument type; it shows at most 200 rows and
an anonymous session cannot page past them, so a full search is split by the first letter of
a grantor name (A-Z, 0-9), and a letter still at the cap by its first two characters. A
document with grantors under several letters comes back from each: rows are kept once per
file number.

Each row: file number (RP-YYYY-NNNNNN), file date, instrument type, volume/page (old film
records), pages, Grantor / Grantee / Trustee names, and legal-description parts
(subdivision, section, lot, block, unit, abstract, outlot, tract, reserve, comment). No
amounts, no addresses. Related documents need one postback per row and are not fetched.

Source: https://www.cclerk.hctx.net/Applications/WebSearch/RP.aspx (robots.txt disallows only
/Forms/; checked 2026-12-05).
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, timedelta
from functools import cache
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.tx.harris_district import hidden_fields
from equity.config import CONFIG_DIR
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

# What a search that finds nothing says (2026-12-23); a page with neither this nor rows is not an
# answer.
NO_RECORDS = "No records found"
URL = "https://www.cclerk.hctx.net/Applications/WebSearch/RP.aspx"
CONFIG = "recorders/tx.harris.clerk.rp.yaml"
COUNTY = "48201"
CAP = 200
PREFIX = "ctl00$ContentPlaceHolder1$"
FIRST = tuple("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
PII_FIELDS: tuple[str, ...] = ("parties",)
LEGAL = (
    "desc",
    "section",
    "lot",
    "block",
    "unit",
    "abstract",
    "outlot",
    "tract",
    "reserve",
    "comment",
)
# The index's label for each legal part, in the order the clerk shows them.
_LEGAL_SPAN = {
    "lblSubDivAdd": "desc",
    "lblSection": "section",
    "lblLot": "lot",
    "lblBlock": "block",
    "lblUnit": "unit",
    "lblAbstract": "abstract",
    "lblOutLot": "outlot",
    "lblTract": "tract",
    "lblReserve": "reserve",
    "lblComment": "comment",
}
_LEGAL_LABEL = {
    "section": "SEC",
    "lot": "LOT",
    "block": "BLK",
    "unit": "UNIT",
    "abstract": "ABST",
    "outlot": "OUTLOT",
    "tract": "TR",
    "reserve": "RES",
}
# Names the clerk writes when the party is not indexed.
PLACEHOLDER_NAMES = frozenset({"SEE INSTRUMENT", "SEE INST", "SEE DOCUMENT"})
_ROW = re.compile(r'ListView1_ctrl\d+_lblFileNo">')
_SPAN = re.compile(r'_(lbl\w+)">([^<]*)<')
_TYPE = re.compile(r'lnkdetailtest"[^>]*>([^<]*)<')
_PARTY = re.compile(
    r"<b>(Grantor|Grantee|Trustee)</b>:\s*</td>\s*<td[^>]*>\s*<span[^>]*lblNames\">([^<]*)<"
)
_LEGAL_ROW = re.compile(r"lvLegal_ctrl(\d+)_(lbl\w+)\">([^<]*)<")
_DAY = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")
_FILE_NO = re.compile(r"^RP-(\d{4})-(\d+)$")


@dataclass(frozen=True)
class RpType:
    doc_type: str
    frm: str
    to: str


@dataclass(frozen=True)
class RpConfig:
    start: date
    types: Mapping[str, RpType]
    terms: Mapping[str, Any]


@cache
def load_config() -> RpConfig:
    import yaml

    d = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))
    start = d["start"]
    return RpConfig(
        start=start if isinstance(start, date) else date.fromisoformat(str(start)),
        types={
            str(k): RpType(str(v["doc_type"]), str(v["frm"]), str(v["to"]))
            for k, v in d["types"].items()
        },
        terms=dict(d["terms"]),
    )


def _text(value: str) -> str:
    return " ".join(html.unescape(value).split())


def parse_results(page: str) -> list[dict[str, Any]]:
    """The result rows of one search page, in page order."""
    out: list[dict[str, Any]] = []
    chunks = _ROW.split(page)[1:]
    for chunk in chunks:
        file_no = _text(chunk[: chunk.index("<")])
        spans = {k: _text(v) for k, v in _SPAN.findall(chunk) if not k.startswith("lvLegal")}
        legal: dict[str, dict[str, str]] = {}
        for idx, span, value in _LEGAL_ROW.findall(chunk):
            if span in _LEGAL_SPAN and _text(value):
                legal.setdefault(idx, {})[_LEGAL_SPAN[span]] = _text(value)
        kind = _TYPE.search(chunk)
        out.append(
            {
                "file_no": file_no,
                "file_date": spans.get("lblFileDate", ""),
                "type": _text(kind.group(1)) if kind else "",
                "volume": spans.get("lblVolNo", ""),
                "page": spans.get("lblPageNo", ""),
                "pages": spans.get("lblPgs", ""),
                "parties": [
                    [role, _text(name)] for role, name in _PARTY.findall(chunk) if _text(name)
                ],
                "legal": [legal[k] for k in sorted(legal, key=int)],
            }
        )
    return out


def file_day(value: str) -> date | None:
    m = _DAY.match(value)
    if m is None:
        return None
    try:
        return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
    except ValueError:
        return None


def legal_text(part: Mapping[str, str]) -> str:
    """'EAGLE SPRINGS SEC 40 LOT 6 BLK 2' (the subdivision first, then labeled parts)."""
    words = [part["desc"]] if part.get("desc") else []
    for key in LEGAL[1:-1]:
        if part.get(key):
            words.append(f"{_LEGAL_LABEL[key]} {part[key]}")
    if part.get("comment"):
        words.append(part["comment"])
    return " ".join(words)


class HarrisClerkRealProperty(Adapter):
    source_id: ClassVar[str] = "tx.harris.clerk.rp"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = PII_FIELDS
    # A re-indexed document can come back in a later search: one store.
    single_store: ClassVar[bool] = True

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = load_config()
        if client is None:
            t = CookieTransport()
            client = PoliteClient(
                min_interval_s=3.0,
                timeout_s=120.0,
                retries=3,
                backoff_s=10.0,
                transport=t.get,
                post_transport=t.post,
            )
        self.client = client

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id,
            "kind": "recorder",
            "jurisdiction": COUNTY,
            "access_method": self.access_method,
            "base_url": URL,
            "terms_url": t["url"],
            "terms_summary": t["summary"],
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        """Every recording day from the configured start to yesterday, x every type."""
        last = self.client.now().astimezone(UTC).date() - timedelta(days=1)
        day = self.config.start
        while day <= last:
            if day.weekday() < 5:  # the clerk records on business days only
                for code in sorted(self.config.types):
                    yield {"day": day.isoformat(), "type": code}
            day += timedelta(days=1)

    def _page(self, url: str) -> str:
        resp = self.client.get(url)
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} from {url}")
        return resp.content.decode("utf-8", errors="replace")

    def _search(self, form: str, day: date, code: str, grantor: str) -> list[dict[str, Any]]:
        mdy = day.strftime("%m/%d/%Y")
        fields = {
            **hidden_fields(form),
            PREFIX + "txtFrom": mdy,
            PREFIX + "txtTo": mdy,
            PREFIX + "txtInstrument": code,
            PREFIX + "txtOR": grantor,
            PREFIX + "btnSearch": "Search",
        }
        resp = self.client.post_form(URL, fields)
        page = resp.content.decode("utf-8", errors="replace")
        if resp.status != 200 or "currently unavailable" in page:
            raise RuntimeError(f"search failed ({resp.status}) for {code} {mdy} {grantor!r}")
        rows = parse_results(page)
        if not rows and NO_RECORDS not in page:
            raise RuntimeError(f"no results page for {code} {mdy} {grantor!r}")
        return rows

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (YYYY-MM-DD), type (clerk code); limit (fixtures): first N rows."""
        day = date.fromisoformat(request.params["day"])
        code = request.params["type"]
        if code not in self.config.types:
            raise ValueError(f"unknown instrument type: {code!r}")
        form = self._page(URL)
        rows: dict[str, dict[str, Any]] = {}
        capped: list[str] = []
        queue = [""]
        while queue:
            grantor = queue.pop(0)
            found = self._search(form, day, code, grantor)
            for r in found:
                rows.setdefault(r["file_no"], r)
            if len(found) >= CAP:
                if len(grantor) < 2:
                    queue.extend(grantor + c for c in FIRST)
                else:
                    capped.append(grantor)
        records = [rows[k] for k in sorted(rows)]
        if "limit" in request.params:
            records = records[: int(request.params["limit"])]
        body = {"day": day.isoformat(), "type": code, "capped": capped, "records": records}
        return Fetched(
            source_id=self.source_id,
            request=f"{URL}?day={day.isoformat()}&type={code}",
            retrieved_at=self.client.now(),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Every indexed name becomes a pseudonym (placeholders stay); legal parts become a
        test subdivision."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for rec in data["records"]:
            for p in rec["parties"]:
                if p[1].upper() not in PLACEHOLDER_NAMES:
                    p[1] = pseudonym("parties", p[1])
            for part in rec["legal"]:
                if "desc" in part:
                    part["desc"] = "TEST SUBDIVISION"
                part.pop("comment", None)
        return canonical_json(data)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        today = fetched.retrieved_at.astimezone(UTC).date()
        if data.get("capped"):
            ctx = RecordContext(
                fetched,
                COUNTY,
                f"{data['day']}:{data['type']}",
                "rp_search",
                {k: data[k] for k in ("day", "type", "capped")},
            )
            yield ctx.source_record()
            yield ctx.fact(
                "data_issue",
                issue_code="search_at_result_cap",
                target_table="instrument",
                detail={
                    "day": data["day"],
                    "type": data["type"],
                    "grantor_prefixes": data["capped"],
                },
            )
        for rec in data["records"]:
            yield from self._document(fetched, today, rec)

    def _document(
        self, fetched: Fetched, today: date, rec: dict[str, Any]
    ) -> Iterator[NormalizedRow]:
        inst = rec["file_no"]
        ctx = RecordContext(fetched, COUNTY, inst, "rp_document", rec)
        yield ctx.source_record()

        def issue(code: str, /, **detail: Any) -> NormalizedRow:
            return ctx.fact(
                "data_issue",
                issue_code=code,
                target_table="instrument",
                detail={"instrument": inst, **detail},
            )

        recorded_on = file_day(rec["file_date"])
        if not rec["type"] or recorded_on is None:
            yield issue(
                "missing_doc_type_or_recorded_date", type=rec["type"], date=rec["file_date"]
            )
            return
        if recorded_on > today:
            yield issue("recorded_after_retrieval", recorded=str(recorded_on))
            return
        spec = self.config.types.get(rec["type"])
        if spec is None:
            yield issue("unknown_doc_code", type=rec["type"])
            spec = RpType("OTHER", "other", "other")
        m = _FILE_NO.match(inst)
        legal = sorted({t for t in (legal_text(p) for p in rec["legal"]) if t})
        uid = f"{self.source_id}:{inst}"
        yield ctx.fact(
            "instrument",
            instrument_uid=uid,
            instrument_number=inst,
            book_type="FILM" if rec["volume"] else None,
            book=rec["volume"] or None,
            page=rec["page"] or None,
            doc_type_raw=rec["type"],
            doc_type=spec.doc_type,
            recorded_on=recorded_on,
            # File numbers run in recording order within a year.
            recorded_seq=int(m.group(1)) * 10_000_000 + int(m.group(2)) if m else None,
            executed_on=None,
            consideration=None,
            principal_amount=None,
            max_secured_amount=None,
            maturity_date=None,
            amount_source=None,
            legal_desc_raw=" | ".join(legal) or None,
        )
        roles = {"Grantor": spec.frm, "Grantee": spec.to, "Trustee": "trustee"}
        seqs: dict[str, int] = {}
        seen: set[tuple[str, str]] = set()
        for label, name in rec["parties"]:
            if name.upper() in PLACEHOLDER_NAMES or (label, name) in seen:
                continue
            seen.add((label, name))
            seqs[label] = seqs.get(label, 0) + 1
            nc = classify(name)
            party_id = stable_id(self.source_id, inst, label, clean(name))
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
                role=roles[label],
                seq=seqs[label],
            )

    def health(self) -> HealthReport:
        now = self.client.now()
        day = now.astimezone(UTC).date() - timedelta(days=7)
        while day.weekday() >= 5:
            day -= timedelta(days=1)
        try:
            rows = self._search(self._page(URL), day, "REL", "B")
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        dated = sum(file_day(r["file_date"]) is not None for r in rows)
        ok = bool(rows) and dated == len(rows)
        return HealthReport(
            self.source_id,
            ok,
            now,
            f"REL {day} B: {len(rows)} rows" if ok else "unexpected layout",
            ("file_date", "file_no", "legal", "pages", "parties", "type"),
        )
