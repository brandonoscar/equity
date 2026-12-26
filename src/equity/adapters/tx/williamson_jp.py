"""Williamson County (TX) Justice Courts: civil cases and their judgments from the county's Tyler
Odyssey Public Access (config/courts_state/tx.williamson.jp_civil_judgments.yaml).

Anonymous (no login): the landing page opens the session; a location is chosen by posting its
NodeID to Search.aspx?ID=200, and that form is posted back as a civil "Date Filed" search for
one day. The answer lists every case filed that day at that court (case number, filed date and
court, case type and status) with a CaseDetail.aspx?CaseID= link; a page whose record count
differs from the cases listed is refused, and so is one at the site's result cap (the search
cuts its answer there silently and prints the cut as the count). Cases of a configured type
(debt claims, small claims, evictions) are read one by one; other types are counted and never
read.

A case page gives the case type, filing date and court, the parties with their roles
(Plaintiff, Defendant) and the events: DISPOSITIONS (a date, a name such as "Default Judgment",
and for a money judgment "Judgment of $N", "Awarded To:" and "Awarded Against:" names) and
OTHER EVENTS AND HEARINGS (a date and a name). Only configured event names are kept.

A partition is one filing day, read index_lag_days after it, since judgments come weeks or
months after filing; a judgment entered after the day is read is not seen.

Rows: court_case, party and case_party, judgment (principal = the judgment amount) with
judgment_detail (court level justice), judgment_obligor and judgment_event. A party named in
every money judgment's "Awarded Against" and in none's "Awarded To" is the debtor (the reverse:
creditor); otherwise the party keeps plaintiff or defendant. Each judgment's obligors are its
"Awarded Against" parties that are debtors (role principal, liability unknown).
"""

from __future__ import annotations

import html
import json
import re
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date
from functools import cache
from itertools import pairwise
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import PoliteClient, Response
from equity.adapters.obligors import obligor_rows
from equity.adapters.recorder_platform import challenge_marker, day_partitions, money
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR, source_params
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

CONFIG = "courts_state/tx.williamson.jp_civil_judgments.yaml"
_COUNT = re.compile(r"Record Count:\s*(?:<[^>]+>\s*)*([\d,]+)", re.I)
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_CASE_LINK = re.compile(r'CaseDetail\.aspx\?CaseID=(\d+)"[^>]*>(?:<[^>]+>)*\s*([^<]+?)\s*<')
_TAG = re.compile(r"<[^>]+>")
_BR = re.compile(r"<br\s*/?>|</div>\s*<div[^>]*>", re.I)
_HIDDEN = re.compile(r'<input[^>]*type="hidden"[^>]*>', re.I)
_US = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")
_PARTY = re.compile(
    r'id="PIr0(\d+)"[^>]*>\s*([^<]+?)\s*</th>\s*<th[^>]*id="PIr1\1"[^>]*>(.*?)</th>', re.S
)
_DISP_ROW = re.compile(r'id="RDISPDATE\d+"[^>]*>\s*([\d/]+)')
_EVENT_ROW = re.compile(r'id="RCDER\d+"[^>]*>\s*([\d/]+).*?<b>(.*?)</b>', re.S)


@dataclass(frozen=True)
class WilliamsonConfig:
    source_id: str
    base_url: str
    county_fips: str
    courts: Mapping[str, str]
    result_cap: int
    first_day: date | None
    index_lag_days: int
    case_types: Mapping[str, str]
    judgment_types: Mapping[str, str]
    entry_methods: Mapping[str, str]
    disposition_events: Mapping[str, str]
    other_events: Mapping[str, str]
    terms: Mapping[str, Any]


@cache
def load_config() -> WilliamsonConfig:
    import yaml

    d = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))
    first = d.get("first_day")

    def strs(key: str) -> dict[str, str]:
        return {str(k): str(v) for k, v in (d.get(key) or {}).items()}

    return WilliamsonConfig(
        source_id=d["source_id"],
        base_url=d["base_url"],
        county_fips=str(d["county_fips"]),
        courts=strs("courts"),
        result_cap=int(d["result_cap"]),
        first_day=date.fromisoformat(str(first)) if first else None,
        index_lag_days=int(d["index_lag_days"]),
        case_types=strs("case_types"),
        judgment_types=strs("judgment_types"),
        entry_methods=strs("entry_methods"),
        disposition_events=strs("disposition_events"),
        other_events=strs("other_events"),
        terms=dict(d["terms"]),
    )


def text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).split())


def us_date(value: str) -> date | None:
    m = _US.search(value or "")
    if m is None:
        return None
    try:
        return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
    except ValueError:
        return None


def name_words(name: str) -> frozenset[str]:
    return frozenset(clean(name).split())


def names_match(party: str, awarded: list[str]) -> bool:
    """The page prints a party "Last, First Middle" and the award "First Last": the same party
    when the award's words are all among the party's (two words at least, or all of them)."""
    words = name_words(party)
    for name in awarded:
        other = name_words(name)
        if other and other <= words and (len(other) >= 2 or other == words):
            return True
    return False


def hidden_fields(page: str) -> dict[str, str]:
    out = {}
    for tag in _HIDDEN.findall(page):
        name = re.search(r'name="([^"]+)"', tag, re.I)
        value = re.search(r'value="([^"]*)"', tag, re.I)
        if name:
            out[name.group(1)] = html.unescape(value.group(1)) if value else ""
    return out


def parse_results(page: str) -> tuple[int | None, list[dict[str, str]]]:
    """(record count, cases): case id, number, filed date, court, type and status."""
    m = _COUNT.search(page)
    count = int(m.group(1).replace(",", "")) if m else None
    cases: dict[str, dict[str, str]] = {}
    for row in _ROW.findall(page):
        link = _CASE_LINK.search(row)
        if link is None:
            continue
        cells = _CELL.findall(row)
        if len(cells) < 4:
            continue
        filed = [text(p) for p in _BR.split(cells[-2]) if text(p)]
        kind = [text(p) for p in _BR.split(cells[-1]) if text(p)]
        cases[link.group(1)] = {
            "case_id": link.group(1),
            "number": text(link.group(2)),
            "filed": filed[0] if filed else "",
            "court": filed[1] if len(filed) > 1 else "",
            "type": kind[0] if kind else "",
            "status": kind[1] if len(kind) > 1 else "",
        }
    return count, list(cases.values())


def _label(page: str, label: str) -> str:
    m = re.search(re.escape(label) + r"\s*</th>\s*<td[^>]*>(.*?)</td>", page, re.S)
    return text(m.group(1)) if m else ""


def parse_case(page: str) -> dict[str, Any]:
    """A case page: type, filed date, court, parties, dispositions and other events."""
    parties = [{"role": text(role), "name": text(name)}
               for _, role, name in _PARTY.findall(page) if text(name)]  # fmt: skip
    disp_at = page.find('id="CDisp"')
    other_at = page.find('id="COtherEventsAndHearings"')
    dispositions = []
    if disp_at >= 0:
        seg = page[disp_at : other_at if other_at > disp_at else len(page)]
        starts = [m.start() for m in _DISP_ROW.finditer(seg)] + [len(seg)]
        for a, b in pairwise(starts):
            block = seg[a:b]
            when = _DISP_ROW.match(block)
            name = re.search(r"<b>(.*?)</b>", block, re.S)
            amount = re.search(r"Judgment of \$\s*(?:<[^>]+>\s*)*([\d,]+\.\d\d)", block)
            to, against = [], []
            for cell in _CELL.findall(block):
                t = text(cell)
                if t.startswith("Awarded To:"):
                    to.append(t.removeprefix("Awarded To:").strip())
                elif t.startswith("Awarded Against:"):
                    against.append(t.removeprefix("Awarded Against:").strip())
            dispositions.append({
                "date": when.group(1) if when else "", "label": text(name.group(1)) if name else "",
                "amount": amount.group(1) if amount else None,
                "awarded_to": [n for n in to if n], "awarded_against": [n for n in against if n],
            })  # fmt: skip
    events = []
    if other_at >= 0:
        for when, name in _EVENT_ROW.findall(page[other_at:]):
            events.append({"date": when, "label": text(name)})
    return {
        "type": _label(page, "Case Type:"),
        "filed": _label(page, "Date Filed:"),
        "court": _label(page, "Location:"),
        "parties": parties,
        "dispositions": dispositions,
        "events": events,
    }


class WilliamsonJpCivil(Adapter):
    source_id: ClassVar[str] = "tx.williamson.jp_civil_judgments"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = ("name", "awarded_to", "awarded_against")

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = load_config()
        if client is None:
            interval = float(source_params(self.source_id)["min_interval_s"])
            transport = CookieTransport()
            client = PoliteClient(
                min_interval_s=interval,
                timeout_s=120.0,
                transport=transport.get,
                post_transport=transport.post,
            )
        self.client = client

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id,
            "kind": "court",
            "jurisdiction": self.config.county_fips,
            "access_method": self.access_method,
            "base_url": self.config.base_url,
            "terms_url": t["url"],
            "terms_summary": t["summary"],
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        cfg = self.config
        today = self.client.now().astimezone(UTC).date()
        yield from day_partitions(self.source_id, cfg.first_day, today, cfg.index_lag_days)

    # -- the site -----------------------------------------------------------------------
    def _page(self, url: str, resp: Response) -> str:
        body = resp.content.decode("utf-8", errors="replace")
        marker = challenge_marker(body)
        if marker is not None:
            raise RuntimeError(f"{self.source_id}: {url} carries a challenge ({marker}); "
                               "not attempted")  # fmt: skip
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {url}")
        return body

    def _get(self, url: str) -> str:
        return self._page(url, self.client.get(url))

    def _post(self, url: str, fields: Mapping[str, str]) -> str:
        return self._page(url, self.client.post_form(url, fields))

    def search(self, node: str, court: str, day: date) -> tuple[int | None, list[dict[str, str]]]:
        url = self.config.base_url + "Search.aspx?ID=200"
        form = self._post(url, {"NodeID": node, "NodeDesc": court})
        us = day.strftime("%m/%d/%Y")
        fields = hidden_fields(form)
        fields.update({
            "NodeID": node, "NodeDesc": court, "SearchBy": "6", "CaseStatusType": "0",
            "DateFiledOnAfter": us, "DateFiledOnBefore": us, "chkCivil": "on",
            "chkDtRangeCivil": "on", "SortBy": "fileddate", "SearchSubmit": "Search",
            "SearchType": "CASE", "SearchMode": "FILED", "StatusType": "true",
            "AllStatusTypes": "true",
        })  # fmt: skip
        return parse_results(self._post(url, fields))

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (YYYY-MM-DD); limit (fixtures): read at most N cases per court."""
        cfg = self.config
        day = date.fromisoformat(request.params["day"])
        limit = int(request.params.get("limit", 0))
        self._get(cfg.base_url + "default.aspx")  # opens the session
        listed: dict[str, int] = {}
        skipped: Counter[str] = Counter()
        cases = []
        for node, court in cfg.courts.items():
            count, found = self.search(node, court, day)
            if count is None or count != len(found):
                raise RuntimeError(f"{self.source_id}: {court} {day}: record count {count}, "
                                   f"{len(found)} cases listed")  # fmt: skip
            if count >= cfg.result_cap:
                raise RuntimeError(f"{self.source_id}: {court} {day}: {count} cases, at the "
                                   f"site's cut of {cfg.result_cap}; incomplete")  # fmt: skip
            listed[court] = count
            read = 0
            for case in found:
                if case["type"] not in cfg.case_types:
                    skipped[case["type"]] += 1  # never read
                    continue
                if limit and read >= limit:
                    break
                page = self._get(f"{cfg.base_url}CaseDetail.aspx?CaseID={case['case_id']}")
                detail = parse_case(page)
                detail["events"] = [e for e in detail["events"] if e["label"] in cfg.other_events]
                cases.append({**case, **{k: detail[k] for k in ("parties", "dispositions",
                                                                 "events")}})  # fmt: skip
                read += 1
        cases.sort(key=lambda c: int(c["case_id"]))
        body = canonical_json({"day": day.isoformat(), "listed": listed,
                               "skipped_types": dict(sorted(skipped.items())),
                               "kept": len(cases), "cases": cases})  # fmt: skip
        return Fetched(self.source_id, f"{cfg.base_url}Search.aspx?ID=200#filed={day}",
                       self.client.now(), 200, body, "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Names become pseudonyms; case numbers and ids become test values."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for n, case in enumerate(data["cases"], 1):
            case["case_id"] = str(9000000 + n)
            case["number"] = f"{case['number'][:4]}TEST-{n:04d}"
            for p in case["parties"]:
                p["name"] = pseudonym("name", p["name"])
            for d in case["dispositions"]:
                d["awarded_to"] = [pseudonym("name", v) for v in d["awarded_to"]]
                d["awarded_against"] = [pseudonym("name", v) for v in d["awarded_against"]]
        return canonical_json(data)

    def health(self) -> HealthReport:
        try:
            self._get(self.config.base_url + "default.aspx")
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        return HealthReport(self.source_id, True, self.client.now(), "landing page answers")

    # -- rows ---------------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        cfg = self.config
        today = fetched.retrieved_at.astimezone(UTC).date()
        fips = cfg.county_fips
        kept = [c for c in json.loads(fetched.content)["cases"]
                if c["type"] in cfg.case_types and c["number"]]  # fmt: skip
        seen = Counter(re.sub(r"\s+", "", c["number"].upper()) for c in kept)
        for case in kept:
            number = re.sub(r"\s+", "", case["number"].upper())
            # The court has given one case number to two different cases (two CaseIDs, one
            # filing day); both are kept, each keyed by number and the site's CaseID.
            key = number if seen[number] == 1 else f"{number}#{case['case_id']}"
            uid = f"tx.williamson.jp:{key}"
            ctx = RecordContext(fetched, fips, key, "jp_civil_case", case)
            yield ctx.source_record()
            if seen[number] > 1:
                yield ctx.fact(
                    "data_issue", issue_code="case_number_repeated", target_table="court_case",
                    detail={"case_number": number, "case_id": case["case_id"],
                            "cases_with_number": seen[number]},
                )  # fmt: skip
            court = re.sub(r"\D", "", case.get("court") or "")
            filed = us_date(case.get("filed") or "")
            yield ctx.fact(
                "court_case", case_uid=uid,
                court_id=f"tx.williamson.jp.{court}" if court else "tx.williamson.jp",
                case_number_raw=case["number"], case_number_norm=number, case_type="civil",
                nature_of_suit=case["type"],
                filed_on=filed if filed is not None and filed <= today else None,
                closed_on=None, status=case.get("status") or None,
            )  # fmt: skip
            money_judgments = []
            for d in case["dispositions"]:
                on = us_date(d["date"])
                amount = money(d["amount"]) if d.get("amount") else None
                if (d["label"] in cfg.judgment_types and amount is not None and on is not None
                        and on <= today):  # fmt: skip
                    money_judgments.append((on, d, amount))
            against = [d["awarded_against"] for _, d, _ in money_judgments]
            winners = [d["awarded_to"] for _, d, _ in money_judgments]
            debtor_names: list[tuple[str, str]] = []
            for p in case["parties"]:
                key = clean(p["name"])
                side = p["role"].lower()
                role = side if side in ("plaintiff", "defendant") else "other"
                lost = [names_match(p["name"], names) for names in against]
                won = [names_match(p["name"], names) for names in winners]
                if lost and all(lost) and not any(won):
                    role = "debtor"
                elif won and all(won) and not any(lost):
                    role = "creditor"
                party_id = stable_id(self.source_id, uid, role, key)
                nc = classify(p["name"])
                yield ctx.fact(
                    "party", party_id=party_id, raw_name=p["name"], party_kind=nc.party_kind,
                    org_form=nc.org_form, org_name_norm=nc.org_name_norm, address_id=None,
                )  # fmt: skip
                yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)
                if role == "debtor":
                    debtor_names.append((p["name"], party_id))
            entered: list[tuple[date, str]] = []
            for i, (on, d, amount) in enumerate(sorted(money_judgments, key=lambda x: x[0])):
                jid = f"{uid}:{on.isoformat()}:{i}"
                entered.append((on, jid))
                yield ctx.fact(
                    "judgment", judgment_uid=jid, case_uid=uid, entered_on=on,
                    principal=amount, interest=None, costs=None, rate=None,
                    judgment_type=cfg.judgment_types[d["label"]], lien_instrument_uid=None,
                )  # fmt: skip
                yield ctx.fact(
                    "judgment_detail", judgment_uid=jid,
                    entry_method=cfg.entry_methods.get(d["label"], "unknown"),
                    court_level="justice", service_method=None, served_on=None,
                    defendant_appeared=None, defendant_represented=None,
                    vacate_motion_on=None, vacate_result=None, appeal_filed_on=None,
                    appeal_result=None,
                )  # fmt: skip
                obligors = sorted(
                    pid for p, pid in debtor_names if names_match(p, d["awarded_against"])
                )
                yield from obligor_rows(ctx, jid, obligors)
            marks = [(d["date"], cfg.disposition_events.get(d["label"]))
                     for d in case["dispositions"]]  # fmt: skip
            marks += [(e["date"], cfg.other_events.get(e["label"])) for e in case["events"]]
            for when_raw, event in marks:
                when = us_date(when_raw)
                if event is None or when is None or when > today:
                    continue
                prior = [jid for on, jid in entered if on <= when]
                if prior:
                    yield ctx.fact("judgment_event", judgment_uid=prior[-1], event=event,
                                   event_date=when, amount=None)  # fmt: skip
