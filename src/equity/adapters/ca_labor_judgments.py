"""California Labor Commissioner (DLSE) judgments, statewide, from DIR's public search.

config/courts_state/ca.dir.labor_judgments.yaml. The search page is a Salesforce site open to
guests:

    GET  <page_url>               the page; its script links carry the framework ids
    POST <page_url>sfsites/aura   one search: judgments entered between two dates, as JSON

A row is one defendant of one judgment: judgment number (J-12345), status, court, defendant,
main business address, total, entry date, citation number, office and industry. Rows that share a
judgment number are the defendants of one judgment, whose total is counted once.

Rows: court_case (court from the row's court text, status as printed), a debtor party per
defendant with address and case_party, judgment (principal: the judgment total as issued),
judgment_detail and judgment_obligor. The site prints a defendant with its legal description
('ACME, INC., a California Corporation', 'Jane Roe, an Individual dba ROE CAFE'): the party is the
name before it, a person when described as an individual, and an obligor described as a successor
or guarantor has that role. The full text stays in the raw record's hash only.

Partitions: one per calendar month from first_day to today. A judgment's status changes, so a
refresh rebuilds the source.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Iterator, Mapping
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from functools import cache
from typing import Any, ClassVar

import yaml

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.obligors import obligor_rows
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import normalized_address, parse_line_city_zip
from equity.config import CONFIG_DIR, source_params
from equity.geo import county_by_name
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

SOURCE_ID = "ca.dir.labor_judgments"
CONFIG = "courts_state/ca.dir.labor_judgments.yaml"
STATE_FIPS = "06"
APP = "siteforce:communityApp"
ACTION = "apex://JudgmentSearchResultController/ACTION$getJudgmentRecords"
CALLER = "markup://c:JudgmentSearchResultContainer"
FILTERS = (
    "listStatus2810", "naicsCode", "accountName", "City", "ZipCode", "court", "judgmentStatus",
    "defandantEmployerName", "judgmentTotalFrom", "judgmentTotalTo", "citationNumber",
    "dirOffice", "county",
)  # fmt: skip
# Fields kept of a row: what the page's own export holds, plus the ids.
KEPT = (
    "JudgmentName", "JudgmentStatus", "Court", "Defendant_EmployerName", "PrimaryAddress",
    "JudgmentTotal", "judgmentEntryDate", "citationNumber", "dirOffice", "naicsCode",
    "industryNAICS", "recordId", "judgmentPartyId",
)  # fmt: skip

_FWUID = re.compile(r"%22fwuid%22%3A%22([^%]+)%22")
_LOADED = re.compile(r"communityApp%22%3A%22([^%]+)%22")
_COUNTY_OF = re.compile(r"\bCounty of ([A-Za-z .]+?)\s*(?:,|-|$)", re.IGNORECASE)
_NAMED_COUNTY = re.compile(r"^([A-Za-z .]+?) County\b", re.IGNORECASE)
_DESCRIBED = re.compile(
    r"^(?P<name>.+?)\s*[,;]\s*an?\s+(?P<form>(?:[A-Za-z]+\s+){0,5}?"
    r"(?:individual|corporation|corp|company|partnership|llc|entity|trust|association|"
    r"proprietorship|organization))\b(?P<rest>.*)$",
    re.IGNORECASE | re.DOTALL,
)
_STATE_ZIP = re.compile(r"^(?P<rest>.*?)[\s,]+(?P<state>[A-Z]{2})\s+(?P<zip>\d{5})(?:-?\d{4})?$",
                        re.IGNORECASE)  # fmt: skip


def framework_ids(page: str) -> tuple[str, str]:
    """(framework id, application id) the page's script links carry; a search needs both."""
    fw, loaded = _FWUID.search(page), _LOADED.search(page)
    if fw is None or loaded is None:
        raise RuntimeError("the search page carries no framework ids")
    return fw.group(1), loaded.group(1)


def months(first: date, last: date) -> Iterator[tuple[date, date]]:
    start = first
    while start <= last:
        after = (start.replace(day=1) + timedelta(days=32)).replace(day=1)
        yield start, min(after - timedelta(days=1), last)
        start = after


def _county(text: str) -> tuple[str, str] | None:
    """(fips5, name) of the county the text starts with: 'San Bernardino Rancho Cucamonga'."""
    words = text.split()
    for n in range(len(words), 0, -1):
        name = " ".join(words[:n])
        try:
            return county_by_name("CA", name).fips5, name
        except KeyError:
            continue
    return None


def court_county(court: str) -> str | None:
    """'California Superior Court, County of Los Angeles, ...' -> '06037'."""
    m = _COUNTY_OF.search(court) or _NAMED_COUNTY.match(court)
    found = _county(m.group(1)) if m else None
    return found[0] if found else None


def court_id(court: str) -> str:
    m = _COUNTY_OF.search(court)
    found = _county(m.group(1)) if m else None
    if found is None:
        return "ca.unknown_court"
    return f"ca.{re.sub(r'[^a-z]+', '_', found[1].lower())}.superior"


def defendant(text: str) -> tuple[str, str | None, str]:
    """(name, 'person' when described as an individual, obligor role) of a printed defendant."""
    words = " ".join(text.split())
    m = _DESCRIBED.match(words)
    if m is None:
        return words, None, "principal"
    said = f"{m['form']} {m['rest']}".lower()
    role = ("successor" if "successor" in said else
            "guarantor" if "guarantor" in said else "principal")  # fmt: skip
    kind = "person" if m["form"].lower().endswith("individual") else None
    return m["name"].strip(" ,;"), kind, role


def address(text: str) -> dict[str, Any] | None:
    """'1 MAIN ST LOS ANGELES CA 90001-1234' -> an address row."""
    words = " ".join(text.split())
    m = _STATE_ZIP.match(words)
    if m is None:
        return normalized_address(words or None, None, None, None)
    line, city, zip5 = parse_line_city_zip(f"{m['rest']} {m['zip']}")
    return normalized_address(line, city, m["state"].upper(), zip5)


def money(value: Any) -> Decimal | None:
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None
    return amount if amount > 0 else None


@cache
def load_config() -> Mapping[str, Any]:
    data = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))
    if data["source_id"] != SOURCE_ID:
        raise ValueError(f"{CONFIG}: source_id must be {SOURCE_ID}")
    return dict(data)


class CaliforniaLaborJudgments(Adapter):
    source_id: ClassVar[str] = SOURCE_ID
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "api"

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = load_config()
        gap = float(source_params(SOURCE_ID)["min_interval_s"])
        self.client = client or PoliteClient(min_interval_s=gap)
        self._ids: tuple[str, str] | None = None

    def source_row(self) -> Mapping[str, Any]:
        t = self.config["terms"]
        return {
            "source_id": self.source_id,
            "kind": "court",
            "jurisdiction": STATE_FIPS,
            "access_method": self.access_method,
            "base_url": self.config["page_url"],
            "terms_url": t["url"],
            "terms_summary": str(t["summary"]),
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }

    # -- fetching -----------------------------------------------------------------------
    def _post(self, first: str, last: str) -> dict[str, Any]:
        page_url = str(self.config["page_url"])
        if self._ids is None:
            page = self.client.get(page_url)
            if page.status != 200:
                raise RuntimeError(f"HTTP {page.status} from {page_url}")
            self._ids = framework_ids(page.content.decode("utf-8", "replace"))
        framework, loaded = self._ids
        params: dict[str, Any] = dict.fromkeys(FILTERS)
        params |= {"judgmentEntryDateFrom": first, "judgmentEntryDateTo": last}
        action = {"id": "1;a", "descriptor": ACTION, "callingDescriptor": CALLER,
                  "params": params}  # fmt: skip
        context = {"mode": "PROD", "fwuid": framework, "app": APP,
                   "loaded": {f"APPLICATION@markup://{APP}": loaded},
                   "dn": [], "globals": {}, "uad": True}  # fmt: skip
        resp = self.client.post_form(
            page_url + "sfsites/aura?r=1",
            {"message": json.dumps({"actions": [action]}), "aura.context": json.dumps(context),
             "aura.pageURI": "/s/judgmentsearchresult", "aura.token": "null"},
        )  # fmt: skip
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} searching {first} to {last}")
        try:
            answer = json.loads(resp.content)["actions"][0]
        except (ValueError, KeyError, IndexError, TypeError):
            return {"state": "UNREADABLE"}
        return answer if isinstance(answer, dict) else {"state": "UNREADABLE"}

    def search(self, first: str, last: str) -> list[dict[str, Any]]:
        """Every row entered in the span; an error when the answer may be cut off or ignores
        the dates asked for."""
        answer = self._post(first, last)
        if answer.get("state") != "SUCCESS":  # the site was updated: read its ids again, once
            self._ids = None
            answer = self._post(first, last)
        rows = answer.get("returnValue")
        if answer.get("state") != "SUCCESS" or not isinstance(rows, list):
            raise RuntimeError(f"search {first} to {last} answered {answer.get('state')}")
        if len(rows) >= int(self.config["max_rows"]):
            raise RuntimeError(f"{len(rows)} rows for {first} to {last}: ask for a shorter span")
        if any(not first <= str(r.get("judgmentEntryDate")) <= last for r in rows):
            raise RuntimeError(f"rows outside {first} to {last}")
        return rows

    def partitions(self) -> Iterator[dict[str, str]]:
        for a, b in months(self.config["first_day"], self.client.now().date()):
            yield {"from": a.isoformat(), "to": b.isoformat()}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: from and to (entry dates); limit (the first N rows) for fixtures."""
        p = request.params
        rows = [{k: r.get(k) for k in KEPT} for r in self.search(p["from"], p["to"])]
        rows.sort(key=lambda r: (str(r["JudgmentName"]), str(r["judgmentPartyId"])))
        url = f"{self.config['page_url']}judgmentsearchresult"
        url += f"?judgmentdatefrom={p['from']}&judgmentdateto={p['to']}"
        if "limit" in p:
            rows = rows[: int(p["limit"])]
            url += f"&limit={int(p['limit'])}"
        body = canonical_json({"from": p["from"], "to": p["to"], "rows": rows})
        return Fetched(self.source_id, url, self.client.now(), 200, body, "application/json")

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Pseudonyms for each defendant's name and street; the legal description that follows
        the name stays, without any trade name after it."""
        from equity.adapters.record import pseudonym

        data = json.loads(content)
        for r in data["rows"]:
            raw = " ".join(str(r["Defendant_EmployerName"] or "").split())
            name, _, role = defendant(raw)
            m = _DESCRIBED.match(raw)
            tail = f", a {m['form']}" if m else ""
            tail += " Successor" if role == "successor" else ""
            r["Defendant_EmployerName"] = pseudonym("NAME", name) + tail
            a = _STATE_ZIP.match(" ".join(str(r["PrimaryAddress"] or "").split()))
            r["PrimaryAddress"] = (f"{pseudonym('ADDRESS', a['rest'])} ANYTOWN {a['state']} "
                                   f"{a['zip']}" if a else "")  # fmt: skip
            for k in ("recordId", "judgmentPartyId"):
                r[k] = f"test-{k}-{stable_id(k, str(r[k]))[:6]}"
            if r["citationNumber"]:
                r["citationNumber"] = "WA 000000"
        return canonical_json(data)

    def health(self) -> HealthReport:
        """Live: judgments were entered in the 120 days before today."""
        now = self.client.now()
        first = (now.date() - timedelta(days=120)).isoformat()
        try:
            rows = self.search(first, now.date().isoformat())
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        shape = tuple(sorted(k for k in KEPT if any(k in r for r in rows)))
        return HealthReport(self.source_id, bool(rows), now, f"{len(rows)} rows since {first}",
                            shape)  # fmt: skip

    # -- normalizing --------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        by_judgment: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in json.loads(fetched.content)["rows"]:
            by_judgment[str(r.get("JudgmentName") or "").strip()].append(r)
        for number in sorted(n for n in by_judgment if n):
            yield from self._judgment(fetched, number, by_judgment[number])

    def _judgment(
        self, fetched: Fetched, number: str, rows: list[dict[str, Any]]
    ) -> Iterator[NormalizedRow]:
        head = rows[0]
        court = " ".join(str(head.get("Court") or "").split())
        county = court_county(court)
        ctx = RecordContext(fetched, county or STATE_FIPS, number, "labor_judgment", rows)
        yield ctx.source_record()
        uid = stable_id(self.source_id, number)
        yield ctx.fact(
            "court_case", case_uid=uid, court_id=court_id(court), case_number_raw=number,
            case_number_norm=number, case_type=None,
            nature_of_suit=self.config["nature_of_suit"], filed_on=None, closed_on=None,
            status=head.get("JudgmentStatus") or None,
        )  # fmt: skip
        if county is None:
            yield ctx.fact("data_issue", issue_code="court_county_unknown",
                           target_table="court_case",
                           detail={"case_uid": uid, "court": court})  # fmt: skip
        roles: dict[str, str] = {}
        for r in rows:
            name, kind, role = defendant(str(r.get("Defendant_EmployerName") or ""))
            if not clean(name):
                continue
            party_id = stable_id(uid, "debtor", clean(name))
            if party_id in roles:
                continue
            roles[party_id] = role
            addr = address(str(r.get("PrimaryAddress") or ""))
            if addr is not None:
                yield NormalizedRow("address", addr)
            nc = classify(name)
            person = kind == "person"
            yield ctx.fact(
                "party", party_id=party_id, raw_name=name,
                party_kind="person" if person else nc.party_kind,
                org_form=None if person else nc.org_form,
                org_name_norm=None if person else nc.org_name_norm,
                address_id=None if addr is None else addr["address_id"],
            )  # fmt: skip
            yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role="debtor")
        jid = f"{uid}:1"
        principal = money(head.get("JudgmentTotal"))
        if principal is None:
            yield ctx.fact("data_issue", issue_code="judgment_amount_missing",
                           target_table="judgment", detail={"judgment_uid": jid})  # fmt: skip
        yield ctx.fact(
            "judgment", judgment_uid=jid, case_uid=uid,
            entered_on=date.fromisoformat(str(head["judgmentEntryDate"])[:10]),
            principal=principal, interest=None, costs=None, rate=None, judgment_type="money",
            lien_instrument_uid=None,
        )  # fmt: skip
        yield ctx.fact(
            "judgment_detail", judgment_uid=jid, entry_method="unknown",
            court_level="superior" if "SUPERIOR" in court.upper() else "other",
            service_method=None, served_on=None, defendant_appeared=None,
            defendant_represented=None, vacate_motion_on=None, vacate_result=None,
            appeal_filed_on=None, appeal_result=None,
        )  # fmt: skip
        for role in sorted(set(roles.values())):
            yield from obligor_rows(ctx, jid, (p for p, x in roles.items() if x == role), role)
