"""Washington superior court judgments from the statewide Judgment Search (Tyler Odyssey), by day
signed (config/courts_state/wa.courts.superior_judgments.yaml).

A partition is one day. The search object the app posts is read once (empty POST), its Signed
Date facet's "Custom" bucket is set to that day, and one page of up to page_size hits comes back
(a day with that many is refused, never split). A hit is one judgment: county, case number,
case category, judgment type, signed and entered dates, status, total awarded and the debtors'
names. Only civil judgments of a configured type are kept; every other category (criminal,
family, probate) and the family and support types are dropped before anything is stored.

For a kept judgment awarding at least detail_min_amount the detail is read as well
(GetJudgment): it names the creditors, gives the status with its date (Fully Satisfied, Vacated,
Extended: judgment_event rows) and the fees with interest. Below that amount the creditor is not
known (the hits leave it empty), and the status stays on court_case.status as of the day read.

Rows: court_case (one per case), party and case_party (debtors 'debtor', creditors 'creditor'),
judgment (principal = the total awarded), judgment_detail (court level superior, entry method
unknown), judgment_obligor (each debtor, role principal) and judgment_event from the detail.
"""

from __future__ import annotations

import copy
import json
import re
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date
from decimal import Decimal
from functools import cache
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.obligors import obligor_rows
from equity.adapters.recorder_platform import day_partitions, money
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR, source_params
from equity.geo import county_by_name
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

CONFIG = "courts_state/wa.courts.superior_judgments.yaml"
STATE_FIPS = "53"
JSON_HEADERS = {"Content-Type": "application/json;charset=utf-8", "Accept": "application/json"}
_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_US = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")
# Stored from a hit (the comment, free text, is not).
HIT_FIELDS = ("judgmentSearchId", "judgmentId", "caseID", "location", "caseCategoryKey",
              "caseNumber", "judgmentType", "signedDate", "enteredDate", "status",
              "totalAwarded")  # fmt: skip


@dataclass(frozen=True)
class WaConfig:
    source_id: str
    search_url: str
    viewer_url: str
    first_day: date | None
    index_lag_days: int
    page_size: int
    detail_min_amount: Decimal
    case_categories: Mapping[str, str]
    judgment_types: Mapping[str, str]
    excluded_types: frozenset[str]
    status_events: Mapping[str, str]
    terms: Mapping[str, Any]
    enabled: bool


@cache
def load_config() -> WaConfig:
    import yaml

    d = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))
    first = d.get("first_day")
    return WaConfig(
        source_id=d["source_id"],
        search_url=d["search_url"],
        viewer_url=d["viewer_url"],
        first_day=date.fromisoformat(str(first)) if first else None,
        index_lag_days=int(d["index_lag_days"]),
        page_size=int(d["page_size"]),
        detail_min_amount=Decimal(str(d["detail_min_amount"])),
        case_categories={str(k): str(v) for k, v in d["case_categories"].items()},
        judgment_types={str(k): str(v) for k, v in d["judgment_types"].items()},
        excluded_types=frozenset(str(t) for t in d["excluded_types"]),
        status_events={str(k): str(v) for k, v in d["status_events"].items()},
        terms=dict(d["terms"]),
        enabled=bool(d.get("enabled", True)),
    )


def iso_date(value: Any) -> date | None:
    """'2026-12-01T00:00:00-08:00' (hits) or '12/01/2026' (details) -> date; else None."""
    text = str(value or "").strip()
    if m := _ISO.match(text):
        y, mo, d = m.group(1), m.group(2), m.group(3)
    elif m := _US.match(text):
        mo, d, y = m.group(1), m.group(2), m.group(3)
    else:
        return None
    try:
        return date(int(y), int(mo), int(d))
    except ValueError:
        return None


def for_day(search: Mapping[str, Any], day: date, size: int) -> dict[str, Any]:
    """The app's search object with the Signed Date facet's Custom bucket set to one day."""
    obj = copy.deepcopy(dict(search))
    found = False
    for facet in obj.get("facets", []):
        for bucket in facet.get("buckets", []):
            if facet.get("name") == "Signed Date" and bucket.get("name") == "Custom":
                bucket["selected"] = True
                bucket["rangeFrom"] = f"{day.isoformat()}T00:00:00.000Z"
                bucket["rangeTo"] = f"{day.isoformat()}T23:59:59.000Z"
                found = True
            else:
                bucket["selected"] = False
    if not found:
        raise RuntimeError("the search object has no Signed Date 'Custom' bucket")
    obj["queryString"] = "*"
    obj["from"] = 0
    obj["size"] = size
    return obj


def _names(people: Any, key: str) -> list[str]:
    out = []
    for p in people or []:
        name = " ".join(str((p or {}).get(key) or "").split())
        if name and name not in out:
            out.append(name)
    return out


def slim_hit(hit: Mapping[str, Any]) -> dict[str, Any]:
    row = {k: hit.get(k) for k in HIT_FIELDS}
    row["debtors"] = _names(hit.get("debtors"), "name")
    row["creditors"] = _names(hit.get("creditors"), "name")
    return row


def slim_detail(d: Mapping[str, Any]) -> dict[str, Any]:
    status = d.get("JudgmentStatus") or {}
    fees = (d.get("MonetaryAward") or {}).get("Fees") or []
    prop = d.get("PropertyAward") or {}
    return {
        "debtors": _names(d.get("Debtors"), "CurrentName"),
        "creditors": _names(d.get("Creditors"), "CurrentName"),
        "status": status.get("Status"), "status_date": status.get("Date"),
        "filed": d.get("FiledDate"),
        "fees": [{k: f.get(k) for k in ("Type", "Amount", "Interest", "InterestStartDate")}
                 for f in fees if isinstance(f, dict)],
        "parcel": prop.get("ParcelNumber") if d.get("HasPropertyAward") else None,
    }  # fmt: skip


def case_uid(fips: str, number: str) -> str:
    return f"wa.superior.{fips}:{number.strip().upper()}"


class WaSuperiorJudgments(Adapter):
    source_id: ClassVar[str] = "wa.courts.superior_judgments"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "api"
    pii_fields: ClassVar[tuple[str, ...]] = ("debtors", "creditors")

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = load_config()
        if client is None:
            interval = float(source_params(self.source_id)["min_interval_s"])
            client = PoliteClient(min_interval_s=interval, timeout_s=180.0)
        self.client = client

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id,
            "kind": "court",
            "jurisdiction": STATE_FIPS,
            "access_method": self.access_method,
            "base_url": self.config.search_url,
            "terms_url": t["url"],
            "terms_summary": t["summary"],
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        cfg = self.config
        if not cfg.enabled:
            raise RuntimeError(
                f"{self.source_id}: enabled is false in config/{CONFIG} (owner "
                "ruling pending); build chosen days with params day=YYYY-MM-DD"
            )
        today = self.client.now().astimezone(UTC).date()
        yield from day_partitions(self.source_id, cfg.first_day, today, cfg.index_lag_days)

    # -- the service --------------------------------------------------------------------
    def _post(self, obj: Mapping[str, Any] | None) -> dict[str, Any]:
        body = json.dumps(obj).encode() if obj is not None else b""
        resp = self.client.post_bytes(self.config.search_url, body, JSON_HEADERS)
        if resp.status not in (200, 201):  # the service answers a search with 201 Created
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from the search service")
        data: dict[str, Any] = json.loads(resp.content)
        return data

    def _detail(self, case_id: Any, judgment_id: Any) -> dict[str, Any]:
        url = (f"{self.config.viewer_url}GetJudgment(CaseId={int(case_id)},"
               f"JudgmentId={int(judgment_id)})")  # fmt: skip
        resp = self.client.get(url)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {url}")
        data: dict[str, Any] = json.loads(resp.content)
        return data

    def kept(self, hit: Mapping[str, Any]) -> bool:
        cfg = self.config
        return (hit.get("caseCategoryKey") in cfg.case_categories
                and hit.get("judgmentType") in cfg.judgment_types)  # fmt: skip

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (YYYY-MM-DD); limit (fixtures): keep at most N judgments."""
        cfg = self.config
        day = date.fromisoformat(request.params["day"])
        answer = self._post(for_day(self._post(None), day, cfg.page_size))
        result = answer.get("searchResult") or {}
        total = int(result.get("totalHits") or 0)
        hits = list(result.get("hits") or [])
        if total >= cfg.page_size or len(hits) != total:
            raise RuntimeError(f"{self.source_id}: {day} has {total} judgments, {len(hits)} "
                               f"read in one page of {cfg.page_size}; not split")  # fmt: skip
        skipped: Counter[str] = Counter()
        kept = []
        for hit in hits:
            if not self.kept(hit):
                if hit.get("caseCategoryKey") in cfg.case_categories and (
                    hit.get("judgmentType") not in cfg.excluded_types
                ):
                    skipped[str(hit.get("judgmentType"))] += 1  # a civil type not configured
                continue
            row = slim_hit(hit)
            amount = money(hit.get("totalAwarded"))
            if amount is not None and amount >= cfg.detail_min_amount:
                row["detail"] = slim_detail(self._detail(hit["caseID"], hit["judgmentId"]))
            kept.append(row)
            if "limit" in request.params and len(kept) >= int(request.params["limit"]):
                break
        kept.sort(key=lambda r: int(r["judgmentId"] or 0))
        body = canonical_json({"day": day.isoformat(), "total": total, "kept": len(kept),
                               "unconfigured_civil_types": dict(sorted(skipped.items())),
                               "judgments": kept})  # fmt: skip
        return Fetched(self.source_id, f"{cfg.search_url}#signed={day.isoformat()}",
                       self.client.now(), 200, body, "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Debtor and creditor names (hit and detail) become pseudonyms; case numbers, ids and
        a parcel number become test values."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for n, j in enumerate(data["judgments"], 1):
            for holder in (j, j.get("detail") or {}):
                for side in ("debtors", "creditors"):
                    if side in holder:
                        holder[side] = [pseudonym("name", v) for v in holder[side]]
            j["caseNumber"] = f"25-2-{n:05d}-00"
            if j.get("detail", {}).get("parcel"):
                j["detail"]["parcel"] = "TEST-PARCEL"
        return canonical_json(data)

    def health(self) -> HealthReport:
        try:
            total = int((self._post(None).get("searchResult") or {}).get("totalHits") or 0)
        except (RuntimeError, OSError, ValueError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        return HealthReport(self.source_id, total > 0, self.client.now(),
                            f"{total} judgments" if total else "no judgments")  # fmt: skip

    # -- rows ---------------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        cfg = self.config
        today = fetched.retrieved_at.astimezone(UTC).date()
        for j in json.loads(fetched.content)["judgments"]:
            if not self.kept(j) or not j.get("caseNumber"):
                continue
            try:
                county = county_by_name("WA", str(j["location"]))
            except KeyError:
                continue
            fips = county.fips5
            number = str(j["caseNumber"]).strip().upper()
            uid = case_uid(fips, number)
            jid = f"wa.superior:{j['judgmentId']}"
            detail = j.get("detail") or {}
            ctx = RecordContext(
                fetched, fips, f"{number}:{j['judgmentId']}", "superior_judgment", j
            )
            yield ctx.source_record()
            filed = iso_date(detail.get("filed"))
            yield ctx.fact(
                "court_case", case_uid=uid, court_id=f"wa.superior.{fips}",
                case_number_raw=str(j["caseNumber"]), case_number_norm=number,
                case_type=cfg.case_categories[j["caseCategoryKey"]],
                nature_of_suit=j["judgmentType"],
                filed_on=filed if filed is not None and filed <= today else None,
                closed_on=None, status=j.get("status") or None,
            )  # fmt: skip
            debtors = detail.get("debtors") or j.get("debtors") or []
            creditors = detail.get("creditors") or j.get("creditors") or []
            debtor_ids = []
            for role, names in (("creditor", creditors), ("debtor", debtors)):
                for name in names:
                    party_id = stable_id(self.source_id, uid, role, clean(name))
                    nc = classify(name)
                    yield ctx.fact(
                        "party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
                        org_form=nc.org_form, org_name_norm=nc.org_name_norm, address_id=None,
                    )  # fmt: skip
                    yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)
                    if role == "debtor":
                        debtor_ids.append(party_id)
            entered = iso_date(j.get("enteredDate")) or iso_date(j.get("signedDate"))
            if entered is None or entered > today:
                continue
            yield ctx.fact(
                "judgment", judgment_uid=jid, case_uid=uid, entered_on=entered,
                principal=money(j.get("totalAwarded")), interest=None, costs=None, rate=None,
                judgment_type=cfg.judgment_types[j["judgmentType"]], lien_instrument_uid=None,
            )  # fmt: skip
            yield ctx.fact(
                "judgment_detail", judgment_uid=jid, entry_method="unknown",
                court_level="superior", service_method=None, served_on=None,
                defendant_appeared=None, defendant_represented=None, vacate_motion_on=None,
                vacate_result=None, appeal_filed_on=None, appeal_result=None,
            )  # fmt: skip
            yield from obligor_rows(ctx, jid, debtor_ids)
            event = cfg.status_events.get(str(detail.get("status") or ""))
            when = iso_date(detail.get("status_date"))
            if event is not None and when is not None and entered <= when <= today:
                yield ctx.fact("judgment_event", judgment_uid=jid, event=event, event_date=when,
                               amount=None)  # fmt: skip
