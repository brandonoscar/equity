"""Alaska Court System: "General Civil Cases Filed", the statewide report of civil cases filed
in the last seven days (a text-layer PDF, overwritten each night). Config:
config/courts_state/ak.courts.general_civil_filed.yaml.

The report lists, by court location ('Anchorage', 'Bethel', 'Fairbanks', ...), each case's
number ('3AN-26-00123CI': judicial district, location code, year, sequence, case class), its
case type ('Debt Collection', 'Other Tort', 'Foreclosure', ...), its file date and each party
with its party type (Plaintiff, Defendant, Respondent, Appellant ...) and name. Names only: no
addresses. Read with pdfminer-six through the text-layer helpers (no OCR):

    Case Number      | Party Type | Party Name           | File Date      x: 31 | 179 | 246 | 510
    3AN-26-00123CI     Plaintiff    DOE, JANE              12/03/2026
    Other Tort         Defendant    ROE, JOHN

A case type that does not fit wraps under the case number ('Claim against Owner of Real' /
'Property for Personal Injury'). Case types on the config's skip list (criminal
post-conviction and habeas petitions, juror orders, impound appeals) are dropped at fetch time
and never stored (data minimization). A birth date or Social Security number printed in a
party's name is cut from it, also at fetch time. Forcible entry and detainer (eviction) and
change of name cases are not in this report (the court reports them separately; not loaded).

Each case becomes one court_case ('ak.courts:<case number>', court 'ak.trial_courts.<location>')
with its parties as case_party rows (plaintiff / defendant / other, per the config). These are
FILINGS, not judgments: no debt kind, in no match run. The report keeps only seven days, so it
is polled daily in append mode (config/refresh.yaml), rows already stored dropped.
"""

from __future__ import annotations

import bisect
import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from functools import cache
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.pdf_lists import pdf_lines
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR, source_params
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

SOURCE_ID = "ak.courts.general_civil_filed"
URL = "https://public.courts.alaska.gov/web/scheduled/docs/gencivfiled.pdf"
CONFIG = "courts_state/ak.courts.general_civil_filed.yaml"
STATE_FIPS = "02"
# Column cuts (x, points): case number and case type | party type | party name | file date.
CUTS = (170.0, 240.0, 500.0)
CASE_NUMBER = re.compile(r"^[1-4][A-Z]{2}-[0-9]{2}-[0-9]+[A-Z]{2,3}$")
PERIOD = re.compile(r"Cases Filed:\s*([0-9/]+)\s+to\s+([0-9/]+)")
UPDATED = re.compile(r"Data updated\s+([0-9/]+)\s+at\s+([0-9: ]+[ap]m)", re.IGNORECASE)
TITLES = ("Alaska Court System", "General Civil Cases Filed", "Listed by Court Location",
          "End of report")  # fmt: skip
# A birth date or Social Security number printed in a party's name: never stored.
PRIVATE = re.compile(
    r"[\s,(\[]*(?:\b(?:DOB|D\.O\.B\.?|date of birth|born(?: on)?)\b[\s:.#-]*[0-9][0-9/.-]*"
    r"|\b(?:SSN?|S\.S\.N\.?|social security(?: (?:number|no\.?))?)\b[\s:.#]*[0-9X*][0-9X*-]+"
    r"|(?<![\w-])[0-9X*]{3}-[0-9X*]{2}-[0-9]{4}(?![\w-])"
    r"|\b[0-9]{1,2}[/-][0-9]{1,2}[/-](?:[0-9]{4}|[0-9]{2})\b)[)\]]?",
    re.IGNORECASE,
)
LOCATION_X = 25.0  # court location headings print at the left margin (x 18)


@dataclass(frozen=True)
class CivilFiledConfig:
    party_roles: Mapping[str, str]
    skip_case_types: tuple[str, ...]
    terms: Mapping[str, Any]


@cache
def load_config() -> CivilFiledConfig:
    import yaml

    d = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))
    return CivilFiledConfig(dict(d["party_roles"]), tuple(d.get("skip_case_types") or ()),
                            dict(d["terms"]))  # fmt: skip


def _clean(text: str) -> str:
    return " ".join(text.split())


def _party_name(text: str) -> str:
    """A party's name without a birth date or Social Security number printed in it."""
    bare = PRIVATE.sub("", text)
    return _clean(text) if bare == text else _clean(bare).strip(" ,;(")


def us_date(value: str | None) -> date | None:
    """'12/03/2026' -> date; blank or malformed -> None."""
    m = re.fullmatch(r"([0-9]{1,2})/([0-9]{1,2})/([0-9]{4})", (value or "").strip())
    if not m:
        return None
    try:
        return date(int(m[3]), int(m[1]), int(m[2]))
    except ValueError:
        return None


def parse_report(pdf: bytes) -> dict[str, Any]:
    """The report as {from, to, updated, cases: [{location, case_number, case_type, filed,
    parties: [{type, name}]}]}, dates as printed. A run's text joins the other runs of its
    column without a space (a text run can split inside a word: 'Plainti' + 'ff'); a column's
    wrapped lines join with a space."""
    out: dict[str, Any] = {"from": None, "to": None, "updated": None, "cases": []}
    location: str | None = None
    case: dict[str, Any] | None = None
    for _page, runs in pdf_lines(pdf):
        text = _clean(" ".join(t.text for t in runs))
        period, updated = PERIOD.search(text), UPDATED.search(text)
        if period:
            out["from"], out["to"] = period.group(1), period.group(2)
            continue
        if updated:
            out["updated"] = f"{updated.group(1)} {_clean(updated.group(2))}"
            continue
        if text in TITLES or text.startswith("NOTE:"):
            continue
        if len(runs) == 1 and runs[0].x < LOCATION_X:
            location, case = text, None
            continue
        cells = ["", "", "", ""]
        for t in runs:
            cells[bisect.bisect(CUTS, t.x)] += t.text
        col0, ptype, name, filed = (_clean(c) for c in cells)
        if col0 == "Case Number":
            continue  # the column titles, repeated on every page
        if CASE_NUMBER.match(col0):
            case = {"location": location, "case_number": col0, "case_type": "",
                    "filed": filed or None, "parties": []}  # fmt: skip
            out["cases"].append(case)
        elif case is not None and col0:
            case["case_type"] = _clean(f"{case['case_type']} {col0}")
        if case is None:
            continue
        if ptype:
            case["parties"].append({"type": ptype, "name": name})
        elif name and case["parties"]:  # a party name wrapped onto the next line
            last = case["parties"][-1]
            last["name"] = _clean(f"{last['name']} {name}")
    for c in out["cases"]:
        c["case_type"] = c["case_type"] or None
        for p in c["parties"]:  # after wrapped lines are joined: a date can be on its own line
            p["name"] = _party_name(p["name"])
        c["parties"] = [p for p in c["parties"] if p["name"]]
    return out


def kept(cases: list[dict[str, Any]], skip: tuple[str, ...]) -> list[dict[str, Any]]:
    """The cases whose type does not start with a skipped case type (any letter case)."""
    lowered = tuple(s.lower() for s in skip)
    return [c for c in cases if not (c.get("case_type") or "").lower().startswith(lowered)]


def _slug(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (text or "unknown").lower()).strip("_") or "unknown"


class AlaskaGeneralCivilFiled(Adapter):
    source_id: ClassVar[str] = SOURCE_ID
    adapter_version: ClassVar[str] = "2"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = ("name",)
    # A rolling seven days, overwritten nightly: each daily poll is a new part, rows already
    # stored dropped (equity.lake.drop_known).
    append_polls: ClassVar[bool] = True

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = load_config()
        params = source_params(SOURCE_ID)
        self.client = client or PoliteClient(min_interval_s=float(params["min_interval_s"]))

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id,
            "kind": "court",
            "jurisdiction": STATE_FIPS,
            "access_method": self.access_method,
            "base_url": URL,
            "terms_url": t["url"],
            "terms_summary": t["summary"],
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        yield {}  # the one report; refresh polls add {"poll": <time>}

    def _report(self) -> tuple[dict[str, Any], Any]:
        resp = self.client.get(URL)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {resp.url}")
        return parse_report(resp.content), resp

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: limit (fixtures): the first N cases kept; poll (refresh): ignored."""
        report, resp = self._report()
        cases = kept(report["cases"], self.config.skip_case_types)
        if "limit" in request.params:
            cases = cases[: int(request.params["limit"])]
        body = canonical_json({"url": URL, "from": report["from"], "to": report["to"],
                               "updated": report["updated"], "cases": cases})  # fmt: skip
        return Fetched(self.source_id, URL, resp.retrieved_at, 200, body, "application/json")

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for case in data["cases"]:
            for p in case["parties"]:
                if p.get("name"):
                    p["name"] = pseudonym("name", p["name"])
        return canonical_json(data)

    def health(self) -> HealthReport:
        now = self.client.now()
        try:
            report, _resp = self._report()
        except (RuntimeError, OSError, ValueError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        cases = report["cases"]
        ok = bool(cases) and all(c["parties"] for c in cases)
        detail = (f"{report['from']} to {report['to']}: {len(cases)} cases" if ok
                  else "no cases or bad layout")  # fmt: skip
        return HealthReport(self.source_id, ok, now, detail,
                            ("case_number", "case_type", "filed", "location", "parties"),
                            len(cases))  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        roles = self.config.party_roles
        today = fetched.retrieved_at.date()
        body = json.loads(fetched.content)
        cases = kept(body.get("cases") or [], self.config.skip_case_types)
        by_case: dict[str, dict[str, Any]] = {}
        for c in cases:
            norm = re.sub(r"\s+", "", str(c.get("case_number") or "").upper())
            if norm and norm not in by_case:
                by_case[norm] = c
        for norm in sorted(by_case):
            c = by_case[norm]
            uid = f"ak.courts:{norm}"
            ctx = RecordContext(fetched, STATE_FIPS, norm, "civil_filing", c)
            yield ctx.source_record()
            filed = us_date(c.get("filed"))
            yield ctx.fact(
                "court_case", case_uid=uid, court_id=f"ak.trial_courts.{_slug(c.get('location'))}",
                case_number_raw=c["case_number"], case_number_norm=norm,
                case_type=c.get("case_type") or None, nature_of_suit=None,
                filed_on=filed if filed is not None and filed <= today else None,
                closed_on=None, status=None,
            )  # fmt: skip
            seen: set[tuple[str, str]] = set()
            for p in c.get("parties") or []:
                name = _party_name(str(p.get("name") or ""))
                role = roles.get(_clean(str(p.get("type") or "")), "other")
                if not name or (role, clean(name)) in seen:
                    continue
                seen.add((role, clean(name)))
                nc = classify(name)
                party_id = stable_id(self.source_id, uid, role, clean(name))
                yield ctx.fact(
                    "party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
                    org_form=nc.org_form, org_name_norm=nc.org_name_norm, address_id=None,
                )  # fmt: skip
                yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)
