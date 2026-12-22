"""Utah district court judgments from the courts' weekly Judgments Report
(config/courts_state/ut.courts.weekly_judgments.yaml).

The courts post three CSV reports each Monday for the prior week and keep only the two latest
weeks; this adapter reads the Judgments Report. A partition is one listed file
(week=2026-52); partitions() reads the list page, so only the weeks posted now are planned, and
a week is read once (the lake keeps its file). Run it at least every two weeks or weeks are lost.

A row is one party on one judgment: court location, case type and number, judgment date,
disposition date, judgment code, last and first name and party code (PLA, DEF, PET, RES). The
file carries no amount and no address. Rows of case types not configured (criminal, family,
probate, evictions, Workforce Services liens) are dropped before anything is stored.

Rows: court_case (one per location and case number), party and case_party (plaintiff,
defendant, other for petitioner and respondent), judgment (judgment_type other, no principal;
the court's judgment codes are kept in the record, their meanings are not published with the
file) and judgment_detail (court level district, entry method unknown). Who a judgment is for is
not in the file, so no party is named debtor and no judgment_obligor row is written.
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date
from functools import cache
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR, source_params
from equity.geo import county_by_name
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

CONFIG = "courts_state/ut.courts.weekly_judgments.yaml"
STATE_FIPS = "49"
FIELDS = ("locn_code", "locn_descr", "case_type", "case_num", "jdmt_date", "disp_date",
          "jdmt_code", "last_name", "first_name", "party_code")  # fmt: skip
# href="current/judgments/Week_52-Judgments_Report-2026.csv"
_FILE = re.compile(r'href="(current/judgments/Week_(\d{1,2})-Judgments_Report-(\d{4})\.csv)"')


@dataclass(frozen=True)
class UtConfig:
    source_id: str
    list_url: str
    file_base: str
    case_types: Mapping[str, str]
    locations: Mapping[str, str]
    party_roles: Mapping[str, str]
    terms: Mapping[str, Any]


@cache
def load_config() -> UtConfig:
    import yaml

    d = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))
    return UtConfig(
        source_id=d["source_id"],
        list_url=d["list_url"],
        file_base=d["file_base"],
        case_types={str(k): str(v) for k, v in d["case_types"].items()},
        locations={str(k): str(v) for k, v in d["locations"].items()},
        party_roles={str(k): str(v) for k, v in d["party_roles"].items()},
        terms=dict(d["terms"]),
    )


def listed_files(page: str) -> dict[str, str]:
    """The list page's Judgments Report links: {'2026-52': 'current/judgments/...csv'}."""
    return {f"{y}-{int(w):02d}": path for path, w, y in _FILE.findall(page)}


def iso(value: str) -> date | None:
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def fips_for(location: str) -> str | None:
    county = load_config().locations.get(location)
    if county is None:
        return None
    if county == "STATE":
        return STATE_FIPS
    return county_by_name("UT", county).fips5


def party_name(row: Mapping[str, Any]) -> str:
    last = " ".join(str(row.get("last_name") or "").split())
    first = " ".join(str(row.get("first_name") or "").split())
    return f"{last}, {first}" if last and first else last or first


class UtWeeklyJudgments(Adapter):
    source_id: ClassVar[str] = "ut.courts.weekly_judgments"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = ("last_name", "first_name")
    # Only the weeks posted now are listed: each build appends new weeks to the stored plan
    # (equity.lake build), so `lake build ut.courts.weekly_judgments` every week or two keeps up.
    rolling_plan: ClassVar[bool] = True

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
            "base_url": self.config.list_url,
            "terms_url": t["url"],
            "terms_summary": t["summary"],
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }

    def _get(self, url: str) -> bytes:
        resp = self.client.get(url)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {url}")
        return resp.content

    def _listed(self) -> dict[str, str]:
        files = listed_files(self._get(self.config.list_url).decode("utf-8", "replace"))
        if not files:
            raise RuntimeError(f"{self.source_id}: no Judgments Report listed")
        return files

    def partitions(self) -> Iterator[dict[str, str]]:
        for week in sorted(self._listed()):
            yield {"week": week}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: week (YYYY-WW, as listed now); limit (fixtures): keep at most N cases."""
        cfg = self.config
        week = request.params["week"]
        files = self._listed()
        if week not in files:
            listed = ", ".join(sorted(files))
            raise RuntimeError(
                f"{self.source_id}: week {week} is not listed ({listed}); older weeks are gone"
            )
        url = cfg.file_base + files[week]
        text = self._get(url).decode("latin-1")  # the files are Windows-1252/Latin-1
        reader = csv.DictReader(io.StringIO(text))
        if tuple(reader.fieldnames or ()) != FIELDS:
            raise RuntimeError(f"{self.source_id}: {week}: columns {reader.fieldnames}")
        total = 0
        dropped: Counter[str] = Counter()
        unknown_locations: Counter[str] = Counter()
        kept: list[dict[str, str]] = []
        cases: set[tuple[str, str]] = set()
        limit = int(request.params.get("limit", 0))
        for row in reader:
            total += 1
            if row["case_type"] not in cfg.case_types:
                dropped[row["case_type"]] += 1  # never stored: only the count of the type
                continue
            if row["locn_code"] not in cfg.locations:
                unknown_locations[row["locn_code"]] += 1
                continue
            key = (row["locn_code"], row["case_num"])
            if limit and key not in cases and len(cases) >= limit:
                continue
            cases.add(key)
            kept.append({k: (row[k] or "").strip() for k in FIELDS})
        kept.sort(key=lambda r: tuple(r[k] for k in FIELDS))
        body = canonical_json({
            "week": week, "file": files[week], "rows": total, "kept": len(kept),
            "dropped_case_types": dict(sorted(dropped.items())),
            "unknown_locations": dict(sorted(unknown_locations.items())), "parties": kept,
        })  # fmt: skip
        return Fetched(self.source_id, url, self.client.now(), 200, body, "application/json")

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Names become pseudonyms and case numbers test values (one per case)."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        numbers: dict[str, str] = {}
        for row in data["parties"]:
            for k in ("last_name", "first_name"):
                if row[k]:
                    row[k] = pseudonym("name", row[k])
            row["case_num"] = numbers.setdefault(row["case_num"], f"25{len(numbers) + 1:07d}")
        return canonical_json(data)

    def health(self) -> HealthReport:
        try:
            files = self._listed()
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        return HealthReport(self.source_id, True, self.client.now(),
                            f"listed: {', '.join(sorted(files))}")  # fmt: skip

    # -- rows ---------------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        cfg = self.config
        today = fetched.retrieved_at.astimezone(UTC).date()
        by_case: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
        for row in json.loads(fetched.content)["parties"]:
            if row["case_type"] in cfg.case_types and row["case_num"]:
                by_case[(row["locn_code"], row["case_num"])].append(row)
        for (location, number), rows in sorted(by_case.items()):
            fips = fips_for(location)
            if fips is None:
                continue
            uid = f"ut.district.{location}:{number.upper()}"
            first = rows[0]
            raw = {"location": location, "case_num": number, "rows": rows}
            ctx = RecordContext(fetched, fips, f"{location}:{number}", "weekly_judgment", raw)
            yield ctx.source_record()
            yield ctx.fact(
                "court_case", case_uid=uid, court_id=f"ut.district.{location}",
                case_number_raw=number, case_number_norm=number.upper(), case_type="civil",
                nature_of_suit=cfg.case_types[first["case_type"]], filed_on=None,
                closed_on=None, status=None,
            )  # fmt: skip
            seen: set[tuple[str, str]] = set()
            for row in rows:
                name = party_name(row)
                role = cfg.party_roles.get(row["party_code"], "other")
                if not name or (name, role) in seen:
                    continue
                seen.add((name, role))
                party_id = stable_id(self.source_id, uid, role, clean(name))
                nc = classify(name)
                yield ctx.fact(
                    "party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
                    org_form=nc.org_form, org_name_norm=nc.org_name_norm, address_id=None,
                )  # fmt: skip
                yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)
            judgments = sorted({(r["jdmt_date"], r["jdmt_code"]) for r in rows})
            for on, code in judgments:
                entered = iso(on)
                if entered is None or entered > today:
                    continue
                jid = f"{uid}:{entered.isoformat()}:{code or 'NA'}"
                yield ctx.fact(
                    "judgment", judgment_uid=jid, case_uid=uid, entered_on=entered,
                    principal=None, interest=None, costs=None, rate=None,
                    judgment_type="other", lien_instrument_uid=None,
                )  # fmt: skip
                yield ctx.fact(
                    "judgment_detail", judgment_uid=jid, entry_method="unknown",
                    court_level="district" if fips != STATE_FIPS else "other",
                    service_method=None, served_on=None, defendant_appeared=None,
                    defendant_represented=None, vacate_motion_on=None, vacate_result=None,
                    appeal_filed_on=None, appeal_result=None,
                )  # fmt: skip
