"""Georgia magistrate courts on Tyler's CM Web Search: default and consent judgments, from
Dougherty County (clerkofcourts.dougherty.ga.us/CourtsCMWS) and Oconee County
(oconeecountyga.com/CourtsCMWS). Config: config/courts_state/<source_id>.yaml.

No account, no CAPTCHA, robots.txt 404. The home page shows a disclaimer and opens the session
(Oconee's is behind the login page's "Continue as Guest" button, a plain link). The
case number search takes a court, a division, a year and a number, so the civil claims (MGCC) are
read by number, the way the page itself asks for them:

    GET  the config's home_url                   the disclaimer; sets the session cookie
    GET  CMWebSearch/SearchByCaseNumber          the form and its request token
    POST CMWebSearch/CaseView/GetCaseProceedings the docket of one case, as JSON
    POST CMWebSearch/CaseView/GetCaseParties     its parties (only for a case with a judgment)
    POST CMWebSearch/CaseView/GetCaseView        its filing date (only for a case with a judgment)

A docket entry has a code, a date and a party. Only an entry that states a judgment against the
defendant makes one: the config's judgment_codes (DEFAULT JUDGMENT, CONSENT JUDGEMENT). DISPOSITION
does not say which way the case went, and a FI FA names no judgment date, so a case with only those
makes no row; each part counts them. A docket code that mentions a judgment and is in none of the
config's lists makes no row either; each part counts it by code. The docket shows no amount, so
principal is empty. A satisfaction or paid entry and a fi. fa. issued after the judgment are its
events; a case marked paid on no date keeps its case and parties without a judgment row. Free-text
comments, addresses and birth dates are not kept.
A Georgia magistrate judgment is a lien only once its fi. fa. is recorded with the superior court
clerk.

Partitions: one per filing year and block of case numbers, newest year first, to load_from_year.
A block stops after stop_after numbers in a row with no docket: past the year's last case.
"""

from __future__ import annotations

import html
import json
import re
from collections import Counter
from collections.abc import Generator, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import cache
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import PoliteClient, Response
from equity.adapters.recorder_platform import ChallengeError, challenge_marker, us_date
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR, source_params
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

SOURCE_ID = "ga.dougherty.magistrate_judgments"
OCONEE_SOURCE_ID = "ga.oconee.magistrate_judgments"
FORM = "SearchByCaseNumber"
PAGE = 500  # docket entries asked for at once

_TOKEN = re.compile(r'name="__RequestVerificationToken"[^>]*value="([^"]+)"')
_FILED = re.compile(r"Filing Date\s+(\d{1,2}/\d{1,2}/\d{4})")
_STAMP = re.compile(r"/Date\((-?\d+)\)/")


class SearchRefused(RuntimeError):
    """The site answered with something other than the form or the JSON it gives its own page."""


@dataclass(frozen=True)
class MagistrateConfig:
    fips: str
    court_id: str
    base_url: str
    home_url: str
    health_case: str  # a case with a docket
    prefix: str  # court and division, the start of every case number
    load_from_year: int
    block: int
    max_number: int
    stop_after: int
    judgment_codes: Mapping[str, tuple[str, str]]  # docket code -> (judgment type, entry method)
    paid_codes: frozenset[str]
    writ_codes: frozenset[str]
    terms: Mapping[str, Any]


@cache
def load_config(source_id: str = SOURCE_ID) -> MagistrateConfig:
    import yaml

    d = yaml.safe_load((CONFIG_DIR / f"courts_state/{source_id}.yaml").read_text("utf-8"))
    codes = {str(k): (str(v["type"]), str(v["entry_method"]))
             for k, v in d["judgment_codes"].items()}  # fmt: skip
    return MagistrateConfig(
        str(d["fips"]), str(d["court_id"]), str(d["base_url"]), str(d["home_url"]),
        str(d["health_case"]), str(d["prefix"]), int(d["load_from_year"]), int(d["block"]),
        int(d["max_number"]), int(d["stop_after"]), codes, frozenset(d["paid_codes"]),
        frozenset(d["writ_codes"]), dict(d["terms"]),
    )  # fmt: skip


def entry_date(stamp: Any) -> date | None:
    """'/Date(1768571493000)/' as the page shows it: the UTC day."""
    m = _STAMP.fullmatch(str(stamp or ""))
    return datetime.fromtimestamp(int(m.group(1)) / 1000, UTC).date() if m else None


def filing_date(view: str) -> str | None:
    text = re.sub(r"(?s)<!--.*?-->|<[^>]+>", " ", view)
    m = _FILED.search(" ".join(html.unescape(text).split()))
    return m.group(1) if m else None


class DoughertyMagistrateJudgments(Adapter):
    source_id: ClassVar[str] = SOURCE_ID
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "api"
    pii_fields: ClassVar[tuple[str, ...]] = ("name", "party")

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = load_config(self.source_id)
        self.token: str | None = None
        if client is None:
            t = CookieTransport()
            client = PoliteClient(
                min_interval_s=float(source_params(self.source_id)["min_interval_s"]),
                timeout_s=120.0, transport=t.get, post_transport=t.post,
            )  # fmt: skip
        self.client = client

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id,
            "kind": "court",
            "jurisdiction": self.config.fips,
            "access_method": self.access_method,
            "base_url": self.config.base_url + FORM,
            "terms_url": t["url"],
            "terms_summary": t["summary"],
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        cfg = self.config
        for year in range(self.client.now().astimezone(UTC).year, cfg.load_from_year - 1, -1):
            for first in range(1, cfg.max_number + 1, cfg.block):
                yield {"year": str(year), "first": str(first)}

    def _checked(self, resp: Response) -> str:
        text = resp.content.decode("utf-8", errors="replace")
        marker = challenge_marker(text)
        if marker is not None:
            raise ChallengeError(f"{self.source_id}: {resp.url} carries a challenge ({marker}); "
                                 "not attempted")  # fmt: skip
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {resp.url}")
        return text

    def _open(self) -> None:
        """The disclaimer page, then the form whose token every post carries."""
        self._checked(self.client.get(self.config.home_url))
        m = _TOKEN.search(self._checked(self.client.get(self.config.base_url + FORM)))
        if m is None:
            raise SearchRefused(f"{self.source_id}: the search form carries no token")
        self.token = m.group(1)

    def _post(self, name: str, body: Mapping[str, Any]) -> dict[str, Any]:
        url = f"{self.config.base_url}CaseView/{name}"
        for attempt in (1, 2):
            if self.token is None:
                self._open()
            text = self._checked(self.client.post_bytes(url, json.dumps(body).encode(), {
                "Content-Type": "application/json; charset=utf-8",
                "X-Requested-With": "XMLHttpRequest",
                "__RequestVerificationToken": str(self.token),
            }))  # fmt: skip
            try:
                answer = json.loads(text)
            except ValueError:
                self.token = None  # the session ended: the answer is the home page
                if attempt == 2:
                    raise SearchRefused(
                        f"{self.source_id}: {name} did not answer in JSON"
                    ) from None
                continue
            if isinstance(answer, dict):
                return answer
        raise SearchRefused(f"{self.source_id}: {name} gave no object")

    def _table(self, name: str, case_no: str) -> tuple[int, list[dict[str, Any]]]:
        """(rows the site counts, the rows) of one of the case's tables."""
        param = {"draw": 1, "columns": [], "order": [], "start": 0, "length": PAGE,
                 "search": {"value": "", "regex": False}}  # fmt: skip
        d = self._post(name, {"dtParam": param, "caseNo": case_no})
        if "data" not in d:
            raise SearchRefused(f"{self.source_id}: {name} gave no rows field for a case")
        rows = list(d["data"] or [])
        return int(d.get("iTotalRecords") or 0), rows

    def _judged(self, case_no: str, docket: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        _, parties = self._table("GetCaseParties", case_no)
        view = self._post("GetCaseView", {"caseNo": case_no})
        entries = []
        for r in docket:
            on, code = entry_date(r.get("FilingDate")), str(r.get("PreCode") or "").strip()
            entries.append({
                "code": code, "description": str(r.get("PreDesc") or "").strip(),
                "on": on.isoformat() if on else None,
                "party": r.get("PartyName") if code in self.config.judgment_codes else None,
            })  # fmt: skip
        return {
            "case_number": case_no,
            "filed": filing_date(str(view.get("view") or "")),
            "parties": [{"code": str(p.get("PartyCode") or "").strip(),
                         "name": str(p.get("SearchName") or "").strip()} for p in parties],
            "docket": entries,
        }  # fmt: skip

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: year, first (the block's first case number); limit (fixtures): stop after N
        cases with a judgment."""
        cfg = self.config
        year, first = request.params["year"], int(request.params["first"])
        limit = int(request.params["limit"]) if "limit" in request.params else None
        cases: list[dict[str, Any]] = []
        read = empty = writ_only = cut = 0
        known = set(cfg.judgment_codes) | cfg.paid_codes | cfg.writ_codes
        other: Counter[str] = Counter()
        for n in range(first, min(first + cfg.block, cfg.max_number + 1)):
            case_no = f"{cfg.prefix}{year}{n:06d}"
            total, docket = self._table("GetCaseProceedings", case_no)
            if not docket:
                empty += 1
                if empty >= cfg.stop_after:
                    break
                continue
            read, empty = read + 1, 0
            cut += total > len(docket)
            codes = {str(r.get("PreCode") or "").strip() for r in docket}
            other.update({str(r.get("PreCode") or "").strip() for r in docket
                          if "JUDG" in str(r.get("PreDesc") or "").upper()} - known)  # fmt: skip
            if codes & set(cfg.judgment_codes):
                cases.append(self._judged(case_no, docket))
                if limit is not None and len(cases) >= limit:
                    break
            elif codes & cfg.writ_codes:
                writ_only += 1
        body = {"year": year, "first": first, "with_docket": read, "dockets_cut": cut,
                "writ_without_judgment_entry": writ_only,
                "other_judgment_codes": dict(sorted(other.items())), "cases": cases}  # fmt: skip
        url = f"{cfg.base_url}{FORM}#case={cfg.prefix}{year}{first:06d}"
        now = self.client.now()
        return Fetched(self.source_id, url, now, 200, canonical_json(body), "application/json")

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for c in data["cases"]:
            for p in c["parties"]:
                p["name"] = pseudonym("name", p["name"])
            for e in c["docket"]:
                e["party"] = pseudonym("name", e["party"].strip()) if e["party"] else None
        return canonical_json(data)

    def health(self) -> HealthReport:
        """Live: the config's health_case has a docket."""
        now = self.client.now()
        try:
            total, rows = self._table("GetCaseProceedings", self.config.health_case)
        except (RuntimeError, OSError, ValueError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        shape = tuple(sorted(rows[0])) if rows else ()
        return HealthReport(self.source_id, bool(rows), now, f"{total} entries", shape, total)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        today = fetched.retrieved_at.astimezone(UTC).date()
        counts = {k: v for k, v in data.items() if k != "cases"}
        ctx = RecordContext(
            fetched, self.config.fips, f"block-{data['year']}-{data['first']}", "search", counts
        )
        yield ctx.source_record()
        if data["dockets_cut"]:
            yield ctx.fact("data_issue", issue_code="search_rows_missing",
                           target_table="court_case", detail=counts)  # fmt: skip
        for c in data["cases"]:
            yield from self._case(fetched, today, c)

    def _case(self, fetched: Fetched, today: date, c: Mapping[str, Any]) -> Iterator[NormalizedRow]:
        cfg, number = self.config, str(c["case_number"])
        uid = f"{self.source_id}:{number}"
        ctx = RecordContext(fetched, cfg.fips, number, "magistrate_case", dict(c))
        yield ctx.source_record()
        filed = us_date(c.get("filed") or "")
        paid = [e["on"] for e in c["docket"] if e["code"] in cfg.paid_codes]
        later = {("satisfied", date.fromisoformat(on)) for on in paid if on} | {
            ("execution_issued", date.fromisoformat(e["on"])) for e in c["docket"]
            if e["code"] in cfg.writ_codes and e["on"] and "REQ" not in e["description"].upper()
        }  # fmt: skip
        yield ctx.fact(
            "court_case", case_uid=uid, court_id=cfg.court_id,
            case_number_raw=number, case_number_norm=number, case_type="CIVIL CLAIMS",
            nature_of_suit=None, filed_on=filed if filed is not None and filed <= today else None,
            closed_on=None, status="satisfied" if paid else None,
        )  # fmt: skip
        named = {side: [p["name"] for p in c["parties"] if p["code"] == code and p["name"]]
                 for side, code in (("plaintiff", "PL"), ("defendant", "DF"))}  # fmt: skip
        plaintiffs = yield from self._parties(ctx, uid, "plaintiff", named["plaintiff"])
        defendants = yield from self._parties(ctx, uid, "defendant", named["defendant"])
        if paid and not all(paid):
            return
        # One judgment per date; an entry that names a defendant is against that one.
        entries: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
        for e in c["docket"]:
            if e["code"] in cfg.judgment_codes:
                entries.setdefault((str(e["on"] or ""), e["code"]), []).append(e)
        unclear = False
        for (on, code), group in sorted(entries.items()):
            judged = date.fromisoformat(on) if on else None
            if judged is None or judged > today:
                yield ctx.fact("data_issue", issue_code="judgment_date_missing",
                               target_table="judgment",
                               detail={"case_uid": uid, "code": code, "on": on})  # fmt: skip
                continue
            kind, method = cfg.judgment_codes[code]
            against = {clean(e["party"]) for e in group if e.get("party")}
            owing = [pid for name, pid in defendants.items() if clean(name) in against]
            jid = f"{uid}:{on}:{code}"
            yield ctx.fact(
                "judgment", judgment_uid=jid, case_uid=uid, entered_on=judged, principal=None,
                interest=None, costs=None, rate=None, judgment_type=kind, lien_instrument_uid=None,
            )  # fmt: skip
            yield ctx.fact(
                "judgment_detail", judgment_uid=jid, entry_method=method,
                court_level="small_claims", service_method=None, served_on=None,
                defendant_appeared=None, defendant_represented=None, vacate_motion_on=None,
                vacate_result=None, appeal_filed_on=None, appeal_result=None,
            )  # fmt: skip
            if kind == "other" and not unclear:  # a bare JUDGMENT does not say who won
                unclear = True
                yield ctx.fact("data_issue", issue_code="judgment_direction_not_stated",
                               target_table="judgment",
                               detail={"case_uid": uid, "code": code})  # fmt: skip
            for party_id in [] if kind == "other" else owing or list(defendants.values()):
                yield ctx.fact("judgment_obligor", judgment_uid=jid, party_id=party_id,
                               role="principal", liability="unknown",
                               liable_amount=None)  # fmt: skip
            for party_id in [] if kind == "other" else plaintiffs.values():
                yield ctx.fact(
                    "claim_holder", claim_uid=jid, claim_kind="judgment", holder_party_id=party_id,
                    holder_type="original_creditor", held_from=judged, via="original",
                    via_uid=None, attorney_party_id=None,
                )  # fmt: skip
            for event, day in sorted(later):
                if judged <= day <= today:
                    yield ctx.fact("judgment_event", judgment_uid=jid, event=event,
                                   event_date=day, amount=None)  # fmt: skip

    def _parties(
        self, ctx: RecordContext, uid: str, role: str, names: Sequence[str]
    ) -> Generator[NormalizedRow, None, dict[str, str]]:
        ids: dict[str, str] = {}
        for name in names:
            party_id = stable_id(self.source_id, uid, role, clean(name))
            if party_id in ids.values():
                continue
            ids[name] = party_id
            nc = classify(name)
            yield ctx.fact(
                "party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
                org_form=nc.org_form, org_name_norm=nc.org_name_norm, address_id=None,
            )  # fmt: skip
            yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)
        return ids


class OconeeMagistrateJudgments(DoughertyMagistrateJudgments):
    source_id: ClassVar[str] = OCONEE_SOURCE_ID
    adapter_version: ClassVar[str] = "2"
