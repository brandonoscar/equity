"""Utah County (UT) Recorder: judgments, tax liens, liens, mortgages, releases and deeds from
the land-records pages (config/recorders/ut.utah.recorder.yaml).

Two pages, both public HTML (no export or API exists):

  EntryRecDate.asp?avEntryDate=M/D/YYYY   every entry recorded that day: entry number and
                                          year, recorded time, KOI code, first grantor, first
                                          grantee
  document.asp?avEntry=N&avYear=YYYY      one entry: instrument date, Consideration, every
                                          grantor and grantee, Serial Number(s) (parcels),
                                          Tie Entry(s), Releases (the entry it releases)

Only the KOI codes in the config are kept, and only for recording days on or after their
group's `since` date: their detail pages are fetched; every other entry (and its names) is
dropped at fetch time, counted by code in the body. The body keeps each kept entry's parsed
fields only (the page HTML is not stored).

Partitions: one per month, newest first, back to `first_month`; a month runs through the
last indexed day, INDEX_LAG_DAYS before today. The county adds parcel serials about a week
after recording (on 2026-12-09 the days from 12-03 on had almost none), and append mode never
updates a loaded entry, so a day is read only once its index is complete. A poll
({"poll": <time>}, config/refresh.yaml, append mode) re-reads the POLL_DAYS days before that.

Normalizing. One entry is one source record and one instrument:
  instrument      instrument_uid ut.utah.recorder:<entry>-<year>, doc_type from the config,
                  doc_type_raw 'CODE - DESCRIPTION'; recorded_on the recorded day,
                  executed_on the instrument date. Consideration is principal_amount on
                  liens, judgments and mortgages; on a deed it is consideration when above
                  the nominal amount (Utah does not require sale prices to be disclosed).
  party / instrument_party   every grantor and grantee with the config's role; a trailing
                  capacity the page prints after a name ('TEE', 'SUBTEE') stays in raw.
  instrument_parcel   each serial number as Assessor PARCELID (colons dropped) in county
                  49049, the same parcel_uid as ut.utah.parcels; the '99:999:9999'
                  placeholder is no parcel. A parcel-specific doc type (mortgage, HOA lien,
                  lis pendens) with no serial is loaded as OTHER, with a data_issue.
  instrument_ref  'Releases: Type R Entry N Year Y' -> releases (partial_release for a
                  partial release), to ut.utah.recorder:<N>-<Y>; a renewal (J LN RE) -> extends
                  its tie entries; an assignment -> assigns its tie entries.

Source: https://www.utahcounty.gov/LandRecords/ (robots.txt allows all; terms read
2026-12-09, see the config).
"""

from __future__ import annotations

import html
import json
import re
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, timedelta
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
DOC_URL = BASE + "document.asp"
CONFIG = "recorders/ut.utah.recorder.yaml"
COUNTY = "49049"
USER_AGENT = "equity-records/0.1 (public records research)"
POLL_DAYS = 7
INDEX_LAG_DAYS = 14
NO_PARCEL = "999999999"
PARCEL_SPECIFIC = frozenset({"MORTGAGE", "DEED_OF_TRUST", "MECHANICS_LIEN", "HOA_LIEN",
                             "LIS_PENDENS"})  # fmt: skip
# Doc types whose Consideration is not an amount owed (a release or assignment prints $0.00
# or the amount it releases or assigns, which is the target's principal, not its own).
NO_PRINCIPAL = frozenset({"RELEASE", "PARTIAL_RELEASE", "ASSIGNMENT", "SUBSTITUTE_TRUSTEE",
                          "COURT_ORDER", "AFFIDAVIT"})  # fmt: skip
# legal descriptions are scrubbed to a placeholder lot in scrub_fixture
PII_FIELDS: tuple[str, ...] = ("party1", "party2", "grantors", "grantees")

_DAY_ROW = re.compile(
    r"avEntry=(\d+)&avYear=(\d{4})\"[^>]*>[^<]*</a>.*?<td>([^<]*)<br></td>\s*"
    r"<td>([^<]*)</td>\s*<td>([^<]*)</td>\s*<td>([^<]*)</td>",
    re.S | re.I,
)
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S | re.I)
_PARTY = re.compile(r"<a[^>]*PartyName\.asp[^>]*>([^<]*)</a>([^<]*)", re.I)
_SERIAL = re.compile(r"av_serial=([0-9:]+)", re.I)
_DOC_LINK = re.compile(r"aventry=(\d+)&avyear=(\d{4})[^>]*>\s*(?:Type\s+(\w+)\s+)?", re.I)


@dataclass(frozen=True)
class Code:
    doc_type: str
    grantor: str
    grantee: str
    group: str
    since: date


@dataclass(frozen=True)
class UtahConfig:
    codes: Mapping[str, Code]
    first_month: date
    nominal_max: Decimal
    terms: Mapping[str, Any]


@cache
def load_config() -> UtahConfig:
    import yaml

    d = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))
    codes: dict[str, Code] = {}
    for group, spec in d["groups"].items():
        since = date.fromisoformat(str(spec["since"]))
        for koi, c in spec["codes"].items():
            if koi in codes:
                raise ValueError(f"{CONFIG}: code {koi!r} in two groups")
            codes[str(koi)] = Code(str(c["doc_type"]), str(c["grantor"]), str(c["grantee"]),
                                   str(group), since)  # fmt: skip
    y, m = str(d["first_month"]).split("-")
    return UtahConfig(codes, date(int(y), int(m), 1),
                      Decimal(str(d["nominal_consideration_max"])), dict(d["terms"]))  # fmt: skip


# -- parsing ------------------------------------------------------------------------------
def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def us_date(value: str | None) -> date | None:
    """'12/1/2026' or '12/1/2026 8:34:50 AM' -> date; anything else -> None."""
    m = re.match(r"^\s*(\d{1,2})/(\d{1,2})/(\d{4})\b", value or "")
    if m is None:
        return None
    try:
        return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
    except ValueError:
        return None


def money(value: str | None) -> Decimal | None:
    """'$12,293.83' -> Decimal; blank or malformed -> None."""
    m = re.search(r"\$\s*([\d,]+(?:\.\d{1,2})?)", value or "")
    if m is None:
        return None
    try:
        return Decimal(m.group(1).replace(",", "")).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def parcel_id(serial: str) -> str | None:
    """'67:227:0464' -> '672270464' (Assessor PARCELID); the all-nines placeholder -> None."""
    digits = serial.replace(":", "").strip()
    if not digits.isdigit() or digits == NO_PARCEL or not digits.strip("0"):
        return None
    return digits


def parse_day(page: str) -> list[dict[str, str]]:
    """A day list -> [{entry, year, recorded, koi, party1, party2}] (blank fields dropped)."""
    out = []
    for entry, year, recorded, koi, p1, p2 in _DAY_ROW.findall(page):
        row = {"entry": entry, "year": year, "recorded": _text(recorded), "koi": _text(koi),
               "party1": _text(p1), "party2": _text(p2)}  # fmt: skip
        out.append({k: v for k, v in row.items() if v})
    return out


def parse_document(page: str) -> dict[str, Any] | None:
    """A detail page -> its fields; a page with no 'Entry #' -> None."""
    start = page.find("Entry #")
    if start < 0:
        return None
    end = page.find("DocImg.asp", start)
    body = page[start : end if end > 0 else len(page)]
    label_cells: dict[str, str] = {}
    flat = _text(body)
    for row in _ROW.findall("<tr><td>" + body):
        cells = _CELL.findall(row)
        for i in range(0, len(cells) - 1):
            label = _text(cells[i]).rstrip(":* ").strip()
            if label in ("Grantor(s)", "Grantee(s)", "Serial Number(s)", "Tie Entry(s)",
                         "Releases", "Abbv Taxing Desc", "Kind of Inst"):  # fmt: skip
                label_cells[label] = cells[i + 1]

    def after(label: str) -> str | None:
        m = re.search(re.escape(label) + r"\s*:?\s*([^:]*?)(?=\s+[A-Z][A-Za-z ]+:|$)", flat)
        return m.group(1).strip() if m else None

    def parties(label: str) -> list[dict[str, str]]:
        found = []
        for name, tail in _PARTY.findall(label_cells.get(label, "")):
            n, t = " ".join(html.unescape(name).split()), " ".join(html.unescape(tail).split())
            if n:
                found.append({"name": n, **({"capacity": t} if t else {})})
        return found

    def links(label: str) -> list[dict[str, str]]:
        out = []
        for entry, year, kind in _DOC_LINK.findall(label_cells.get(label, "")):
            out.append({"entry": entry, "year": year, **({"type": kind} if kind else {})})
        return out

    kind = _text(label_cells.get("Kind of Inst", ""))
    koi, _, desc = kind.partition(" - ")
    legal = _text(re.sub(r"\*?Taxing description NOT FOR LEGAL DOCUMENTS", "",
                         label_cells.get("Abbv Taxing Desc", ""), flags=re.I))  # fmt: skip
    doc = {
        "instrument_date": after("Instrument Date"),
        "consideration": after("Consideration"),
        "koi": koi.strip(),
        "koi_desc": desc.strip(),
        "grantors": parties("Grantor(s)"),
        "grantees": parties("Grantee(s)"),
        "serials": sorted(set(_SERIAL.findall(label_cells.get("Serial Number(s)", "")))),
        "ties": links("Tie Entry(s)"),
        "releases": links("Releases"),
        "legal": legal if legal and legal != "NO LEGAL DESCRIPTION" else None,
    }
    return {k: v for k, v in doc.items() if v not in (None, "", [])}


class UtahCountyRecorder(Adapter):
    source_id: ClassVar[str] = "ut.utah.recorder"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = PII_FIELDS
    append_polls: ClassVar[bool] = True

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = load_config()
        self.client = client or PoliteClient(min_interval_s=1.0, timeout_s=60.0, retries=4,
                                             backoff_s=10.0, user_agent=USER_AGENT)  # fmt: skip

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id,
            "kind": "recorder",
            "jurisdiction": COUNTY,
            "access_method": "html",
            "base_url": BASE,
            "terms_url": t["url"],
            "terms_summary": t["summary"],
            "terms_checked_on": str(t["checked_on"]),
            "robots_checked_on": str(t["robots_checked_on"]),
            "cost_model": t["cost_model"],
        }

    # -- fetching -----------------------------------------------------------------------
    def _get(self, url: str, params: Mapping[str, str]) -> str:
        resp = self.client.get(url, params)
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} from {resp.url}")
        return resp.content.decode("latin-1")

    def day(self, d: date) -> dict[str, Any]:
        """One recording day: kept entries with their detail, and skipped codes counted."""
        when = f"{d.month}/{d.day}/{d.year}"
        rows = parse_day(self._get(DAY_URL, {"avEntryDate": when, "Submit3": " Search "}))
        kept: list[dict[str, Any]] = []
        skipped: Counter[str] = Counter()
        for row in rows:
            code = self.config.codes.get(row.get("koi", ""))
            if code is None or d < code.since:
                skipped[row.get("koi", "")] += 1
                continue
            page = self._get(DOC_URL, {"avEntry": row["entry"], "avYear": row["year"]})
            kept.append({**row, "detail": parse_document(page) or {}})
        return {"date": d.isoformat(), "listed": len(rows), "entries": kept,
                "skipped": dict(sorted(skipped.items()))}  # fmt: skip

    def partitions(self) -> Iterator[dict[str, str]]:
        """Months newest first, from the last indexed day's month back to first_month."""
        last = self._last_indexed_day()
        y, m = last.year, last.month
        first = self.config.first_month
        while (y, m) >= (first.year, first.month):
            yield {"month": f"{y:04d}-{m:02d}"}
            y, m = (y, m - 1) if m > 1 else (y - 1, 12)

    def _last_indexed_day(self) -> date:
        return self.client.now().astimezone(UTC).date() - timedelta(days=INDEX_LAG_DAYS)

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: month (YYYY-MM: every day of it through the last indexed day), poll (the
        POLL_DAYS days through it), or day (YYYY-MM-DD, fixtures); limit keeps the first N
        kept entries of each day."""
        p = request.params
        at = self.client.now()
        last = self._last_indexed_day()
        if "day" in p:
            days = [date.fromisoformat(p["day"])]
        elif "poll" in p:
            days = [last - timedelta(days=k) for k in range(POLL_DAYS - 1, -1, -1)]
        else:
            y, m = (int(x) for x in p["month"].split("-"))
            first = date(y, m, 1)
            nxt = date(y + (m == 12), m % 12 + 1, 1)
            days = [first + timedelta(days=k) for k in range((nxt - first).days)]
            days = [d for d in days if d <= last]
        limit = int(p["limit"]) if "limit" in p else None
        out = []
        for d in days:
            got = self.day(d)
            if limit is not None:
                got["entries"] = got["entries"][:limit]
            out.append(got)
        key = p.get("month") or p.get("day") or f"poll:{days[0]}..{days[-1]}"
        body = canonical_json({"partition": key, "days": out})
        return Fetched(self.source_id, f"{DAY_URL}#{key}", at, 200, body, "application/json")

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Party names become pseudonyms; legal descriptions a placeholder lot."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for day in data["days"]:
            for e in day["entries"]:
                for col in ("party1", "party2"):
                    if e.get(col):
                        e[col] = pseudonym(col, e[col])
                det = e.get("detail", {})
                for col in ("grantors", "grantees"):
                    for party in det.get(col, []):
                        party["name"] = pseudonym(col, party["name"])
                if det.get("legal"):
                    det["legal"] = "Lot 1 - TEST SUBDIVISION"
        return canonical_json(data)

    def health(self) -> HealthReport:
        """Live: a weekday's list parses and its first kept entry's page names a party."""
        now = self.client.now()
        d = now.astimezone(UTC).date() - timedelta(days=1)
        while d.weekday() >= 5:
            d -= timedelta(days=1)
        try:
            rows = parse_day(self._get(DAY_URL, {"avEntryDate": f"{d.month}/{d.day}/{d.year}",
                                                 "Submit3": " Search "}))  # fmt: skip
            doc = (
                parse_document(
                    self._get(DOC_URL, {"avEntry": rows[0]["entry"], "avYear": rows[0]["year"]})
                )
                if rows
                else None
            )
        except (RuntimeError, OSError, KeyError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        ok = bool(rows) and doc is not None and bool(doc.get("koi"))
        return HealthReport(self.source_id, ok, now,
                            f"{len(rows)} entries on {d}" if ok else "unexpected layout",
                            tuple(sorted(doc or {})))  # fmt: skip

    # -- normalizing --------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        today = fetched.retrieved_at.astimezone(UTC).date()
        seen: set[str] = set()
        for day in data["days"]:
            for e in day["entries"]:
                key = f"{e['entry']}-{e['year']}"
                if key not in seen:
                    seen.add(key)
                    yield from self._entry(fetched, today, key, e)

    def _uid(self, key: str) -> str:
        return f"{self.source_id}:{key}"

    def _entry(
        self, fetched: Fetched, today: date, key: str, e: Mapping[str, Any]
    ) -> Iterator[NormalizedRow]:
        cfg = self.config
        det: Mapping[str, Any] = e.get("detail") or {}
        ctx = RecordContext(fetched, COUNTY, key, "recorded_entry", e)
        yield ctx.source_record()

        def issue(code: str, /, **detail: Any) -> NormalizedRow:
            return ctx.fact("data_issue", issue_code=code, target_table="instrument",
                            detail={"entry": key, **detail})  # fmt: skip

        koi = det.get("koi") or e.get("koi", "")
        spec = cfg.codes.get(koi)
        recorded = us_date(e.get("recorded"))
        if spec is None or recorded is None:
            yield issue("missing_doc_type_or_recorded_date", code=koi, recorded=e.get("recorded"))
            return
        if recorded > today:
            yield issue("recorded_after_retrieval", recorded=str(recorded))
            return
        parcels = sorted({p for p in (parcel_id(s) for s in det.get("serials", [])) if p})
        doc_type = spec.doc_type
        if doc_type in PARCEL_SPECIFIC and not parcels:
            yield issue("parcel_specific_without_parcel", code=koi, doc_type=doc_type)
            doc_type = "OTHER"
        amount = money(det.get("consideration"))
        principal = consideration = None
        if amount is not None and amount > 0:
            if spec.doc_type == "DEED":
                consideration = amount if amount > cfg.nominal_max else None
            elif spec.doc_type not in NO_PRINCIPAL:
                principal = amount
        uid = self._uid(key)
        raw = f"{koi} - {det['koi_desc']}" if det.get("koi_desc") else koi
        yield ctx.fact(
            "instrument", instrument_uid=uid, instrument_number=key, book_type=None, book=None,
            page=None, doc_type_raw=raw, doc_type=doc_type, recorded_on=recorded,
            recorded_seq=int(e["entry"]), executed_on=us_date(det.get("instrument_date")),
            consideration=consideration, principal_amount=principal, max_secured_amount=None,
            maturity_date=None,
            amount_source="index" if principal is not None or consideration is not None else None,
            legal_desc_raw=det.get("legal"),
        )  # fmt: skip
        for pid in parcels:
            yield ctx.fact("instrument_parcel", instrument_uid=uid, parcel_uid=f"{COUNTY}-{pid}",
                           method="index_parcel_id",
                           evidence={"source_fields": ["Serial Number(s)"]})  # fmt: skip
        sides = (("grantors", "party1", spec.grantor), ("grantees", "party2", spec.grantee))
        for col, fallback, role in sides:
            names = [p["name"] for p in det.get(col, [])] or (
                [e[fallback]] if e.get(fallback) else []
            )
            for seq, name in enumerate(dict.fromkeys(names), start=1):
                nc = classify(name)
                party_id = stable_id(self.source_id, key, col, clean(name))
                yield ctx.fact("party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
                               org_form=nc.org_form, org_name_norm=nc.org_name_norm,
                               address_id=None)  # fmt: skip
                yield ctx.fact("instrument_party", instrument_uid=uid, party_id=party_id,
                               role=role, seq=seq)  # fmt: skip
        yield from self._refs(ctx, uid, spec, det, parcels)

    def _refs(
        self,
        ctx: RecordContext,
        uid: str,
        spec: Code,
        det: Mapping[str, Any],
        parcels: list[str],
    ) -> Iterator[NormalizedRow]:
        targets: list[tuple[str, str]] = []
        if spec.doc_type in ("RELEASE", "PARTIAL_RELEASE"):
            ref = "releases" if spec.doc_type == "RELEASE" else "partial_release"
            targets = [(ref, f"{r['entry']}-{r['year']}") for r in det.get("releases", [])]
            if not targets:
                targets = [(ref, f"{t['entry']}-{t['year']}") for t in det.get("ties", [])]
        elif spec.doc_type == "EXTENSION":
            targets = [("extends", f"{t['entry']}-{t['year']}") for t in det.get("ties", [])]
        elif spec.doc_type == "ASSIGNMENT":
            targets = [("assigns", f"{t['entry']}-{t['year']}") for t in det.get("ties", [])]
        for ref_type, key in sorted(set(targets)):
            # A partial release ends the target only for the parcels it names.
            scopes: list[str | None] = [None]
            if ref_type == "partial_release":
                if not parcels:  # no parcel to scope it to: not a release of anything known
                    detail = {"from_uid": uid, "target": key, "parcels": 0}
                    yield ctx.fact("data_issue", issue_code="partial_release_scope_ambiguous",
                                   target_table="instrument_ref", detail=detail)  # fmt: skip
                    continue
                scopes = [f"{COUNTY}-{p}" for p in parcels]
            for scope in scopes:
                yield ctx.fact("instrument_ref", from_uid=uid, to_uid=self._uid(key),
                               ref_type=ref_type, scope_parcel_uid=scope,
                               method="index_xref")  # fmt: skip
