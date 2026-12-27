"""Clayton County GA civil judgments from the county's Court Case Inquiry
(weba.claytoncountyga.gov/casinqsvr).
Config: config/courts_state/ga.clayton.court_judgments.yaml.

No login, no CAPTCHA, robots.txt 404, no terms on the pages. The case search takes a court, a year,
a type and a number, so the civil cases are read by number:

    GET casinqcgi-bin/wci010r.pgm?rtype=E&dvt=V&ctt=L&cyr=2024&ctp=CV&csq=00500
        one case: filing date, status, disposition, parties and docket, or 'Case# not found'

What makes a judgment:
    the date and kind   a docket 'Event Outcome' that starts with one of the config's
                        judgment_dispositions ('Default Judgment - Contract'), all of them for the
                        plaintiff. Other dispositions that mention a judgment are only counted.
    the amounts         the case's first dated 'Judgment' entry after that, else its first 'FiFa
                        Issued' entry: 'FIFA PRI 1200.00 INT 30.00 ATT 150.00 CRT 250.00'.
                        PRI is the principal, INT the interest, CRT the court costs. ATT (attorney
                        fees) and OTHER have no column; the source record keeps them.
    the debtors         that entry's 'Judgment against <name>' lines, matched to the case's own
                        party list. With no such line, the defendant when there is only one.

A money entry in a case with no judgment event (a consent payment docket that was later broken, a
domesticated foreign judgment) has no stated judgment date, so it makes a data issue and no
judgment. An eviction judgment with no money entry is possession only: counted, not loaded. A
pending case with an old judgment event makes no judgment either: it was reopened. A sealed case
is counted and nothing of it is read.
Later docket entries become the judgment's events: FiFa Issued -> execution_issued, a filed
satisfaction -> satisfied, an order setting it aside or vacating it -> vacated. An 'order on' such
a motion does not say which way it went and makes a data issue.
Addresses, attorneys, judges and docket free text are not kept.
A Georgia judgment is a lien only once its fi. fa. is recorded with the superior court clerk.

Partitions: one per court, filing year and block of case numbers, in the config's order. A block
stops after stop_after numbers in a row that the site does not have: past the year's last case.
"""

from __future__ import annotations

import html
import json
import re
from collections import Counter
from collections.abc import Generator, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date
from decimal import Decimal
from functools import cache
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.recorder_platform import ChallengeError, challenge_marker, us_date
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR, source_params
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

SOURCE_ID = "ga.clayton.court_judgments"
CONFIG = f"courts_state/{SOURCE_ID}.yaml"
FIPS = "13063"
NOT_FOUND, SEALED = "Case# not found", "SEALED FROM PUBLIC VIEW"
JUDGMENT, FIFA, OUTCOME = "Judgment", "FiFa Issued", "Event Outcome"
ASKED = frozenset({"Motion Filed", "Proposed Order"})  # what a party asks for, not what happened
ROLES = {"Plaintiff": "plaintiff", "Defendant": "defendant", "Garnishee": "garnishee"}

_TR = re.compile(r"(?is)<tr>(.*?)</tr>")
_TD = re.compile(r"(?is)<td[^>]*>(.*?)</td>")
_SUMMARY = re.compile(r"(?is)<summary>(.*?)</summary>")
_AMOUNT = re.compile(r"\b([A-Z]{2,6}) ([\d,]+\.\d\d)\b")
_AGAINST = "Judgment against "


class SearchRefused(RuntimeError):
    """The site answered with something other than its own case page."""


@dataclass(frozen=True)
class Court:
    code: str  # the search's own: L state, M magistrate, U superior
    court_id: str
    court_level: str
    case_type: str
    years: tuple[int, ...]


@dataclass(frozen=True)
class ClaytonConfig:
    base_url: str
    courts: tuple[Court, ...]
    block: int
    max_number: int
    stop_after: int
    judgment_dispositions: Mapping[str, tuple[str, str]]  # text -> (type, entry method)
    possession: re.Pattern[str]
    satisfied: re.Pattern[str]
    partly_satisfied: re.Pattern[str]
    vacated: re.Pattern[str]
    vacate_unclear: re.Pattern[str]
    terms: Mapping[str, Any]


@cache
def load_config() -> ClaytonConfig:
    import yaml

    d = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))
    kinds = {str(k): (str(v["type"]), str(v["entry_method"]))
             for k, v in d["judgment_dispositions"].items()}  # fmt: skip
    courts = tuple(
        Court(str(c["code"]), str(c["court_id"]), str(c["court_level"]), str(c["case_type"]),
              tuple(int(y) for y in c["years"]))
        for c in d["courts"]
    )  # fmt: skip
    return ClaytonConfig(
        base_url=str(d["base_url"]),
        courts=courts,
        block=int(d["block"]),
        max_number=int(d["max_number"]),
        stop_after=int(d["stop_after"]),
        judgment_dispositions=kinds,
        possession=re.compile(d["possession"]),
        satisfied=re.compile(d["satisfied"]),
        partly_satisfied=re.compile(d["partly_satisfied"]),
        vacated=re.compile(d["vacated"]),
        vacate_unclear=re.compile(d["vacate_unclear"]),
        terms=dict(d["terms"]),
    )


def cell(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def field(page: str, heading: str) -> str:
    m = re.search(rf'(?is)<th scope="row">{heading}</th>\s*<td>(.*?)</td>', page)
    return cell(m.group(1)) if m else ""


def parties(page: str) -> list[dict[str, str]]:
    """Each party's name and type. A name with an address is inside a <details> element."""
    out = []
    start, end = page.find('id="case-parties"'), page.find('id="docket-info"')
    for row in _TR.findall(page[start:end]):
        tds = _TD.findall(row)
        if len(tds) == 3 and cell(tds[1]):
            m = _SUMMARY.search(tds[0])
            out.append({"role": cell(tds[1]), "name": cell(m.group(1) if m else tds[0])})
    return out


def docket(page: str) -> list[dict[str, Any]]:
    """The docket entries, newest first as the page has them. A row with neither a date nor an
    action continues the row above it."""
    out: list[dict[str, Any]] = []
    for row in _TR.findall(page[page.find('id="docket-info"'):]):  # fmt: skip
        tds = [cell(x) for x in _TD.findall(row)]
        if len(tds) != 3:
            continue
        if tds[0] or tds[1]:
            out.append({"on": tds[0], "action": tds[1], "lines": [tds[2]]})
        elif out:
            out[-1]["lines"].append(tds[2])
    return out


def money_entry(entry: Mapping[str, Any]) -> dict[str, Any] | None:
    """{on, action, amounts, against} of a 'Judgment' or 'FiFa Issued' entry with an amount."""
    against, amounts = [], []
    for line in entry["lines"]:
        if line.startswith(_AGAINST):
            against.append(line.removeprefix(_AGAINST).strip(" ."))
        elif not against:
            amounts += _AMOUNT.findall(line)
    if not amounts:
        return None
    return {"on": entry["on"], "action": entry["action"], "against": against,
            "amounts": {k: v.replace(",", "") for k, v in amounts}}  # fmt: skip


def words(name: str) -> frozenset[str]:
    return frozenset(re.findall(r"[a-z0-9]+", name.lower()))


def debtor(name: str, listed: Sequence[Mapping[str, str]]) -> int | None:
    """The one listed party a 'Judgment against' name is: the same words, in any order; else the
    only party whose name has all the words of the other (the docket cuts long names)."""
    want = words(name)
    same = [i for i, p in enumerate(listed) if words(p["name"]) == want]
    if not same:
        same = [i for i, p in enumerate(listed)
                if len(want) > 1 and len(words(p["name"])) > 1
                and (want <= words(p["name"]) or words(p["name"]) <= want)]  # fmt: skip
    return same[0] if len({words(listed[i]["name"]) for i in same}) == 1 else None


class ClaytonCourtJudgments(Adapter):
    source_id: ClassVar[str] = SOURCE_ID
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = ("name", "against")

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = load_config()
        self.client = client or PoliteClient(
            min_interval_s=float(source_params(SOURCE_ID)["min_interval_s"]), timeout_s=120.0
        )

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id,
            "kind": "court",
            "jurisdiction": FIPS,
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
        for court in cfg.courts:
            for year in court.years:
                for first in range(1, cfg.max_number + 1, cfg.block):
                    yield {"court": court.code, "year": str(year), "first": str(first)}

    def _page(self, court: str, year: str, kind: str, number: int) -> str | None:
        """One case's page ('' for a sealed case), or None when the site has no such case."""
        url = (f"{self.config.base_url}?rtype=E&dvt=V&opt=&ctt={court}&cyr={year}&ctp={kind}"
               f"&csq={number:05d}&jdg=")  # fmt: skip
        resp = self.client.get(url)
        text = resp.content.decode("latin-1")
        marker = challenge_marker(text)
        if marker is not None:
            raise ChallengeError(f"{self.source_id}: {url} carries a challenge ({marker}); "
                                 "not attempted")  # fmt: skip
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {url}")
        if NOT_FOUND in text:
            return None
        if SEALED in text:
            return ""
        if 'id="case-parties"' not in text or 'id="docket-info"' not in text:
            raise SearchRefused(f"{self.source_id}: {url} is not a case page")
        return text

    def _judgment_events(self, entries: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
        """The outcomes that state a judgment for the plaintiff: date, disposition, the claim."""
        out = []
        for e in entries:
            if e["action"] != OUTCOME:
                continue
            disposition, _, rest = str(e["lines"][0]).partition(" - ")
            if disposition in self.config.judgment_dispositions:
                out.append({"on": e["on"], "disposition": disposition,
                            "claim": rest.split(" - ")[0]})  # fmt: skip
        return out

    def _later(self, entries: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
        """What the docket says became of a judgment, without the entry's own words."""
        cfg, out = self.config, []
        for e in entries:
            text = " ".join(e["lines"]).upper()
            if e["action"] in ASKED:
                continue
            for event, rule in (("partial_satisfaction", cfg.partly_satisfied),
                                ("satisfied", cfg.satisfied), ("vacated", cfg.vacated),
                                ("vacate_unclear", cfg.vacate_unclear)):  # fmt: skip
                if rule.search(text):
                    out.append({"on": e["on"], "event": event})
                    break
        return out

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: court, year, first (the block's first number); limit (fixtures): stop after N
        cases with a judgment event or a money entry."""
        cfg, p = self.config, request.params
        court = next(c for c in cfg.courts if c.code == p["court"])
        first, limit = int(p["first"]), int(p["limit"]) if "limit" in p else None
        found = missing = sealed = possession_only = 0
        dispositions: Counter[str] = Counter()
        cases: list[dict[str, Any]] = []
        for n in range(first, min(first + cfg.block, cfg.max_number + 1)):
            page = self._page(court.code, p["year"], court.case_type, n)
            if page is None:
                missing += 1
                if missing >= cfg.stop_after:
                    break
                continue
            found, missing = found + 1, 0
            if not page:
                sealed += 1
                continue
            disposition, entries = field(page, "Disposition"), docket(page)
            dispositions[disposition or "none"] += 1
            judged = self._judgment_events(entries)
            money = [m for e in entries if e["action"] in (JUDGMENT, FIFA)
                     if (m := money_entry(e)) is not None]  # fmt: skip
            if not money:
                kept = [j for j in judged if not cfg.possession.search(j["claim"])]
                possession_only += bool(judged and not kept)
                judged = kept
            if not judged and not money:
                continue
            cases.append({
                "case_number": f"{p['year']}{court.case_type}{n:05d}",
                "filed": field(page, "Filing Date"),
                "status": field(page, "Status").split(",")[0],
                "disposition": disposition,
                "parties": parties(page), "judged": judged, "money": money,
                "later": self._later(entries),
            })  # fmt: skip
            if limit is not None and len(cases) >= limit:
                break
        body = {
            "court": court.code, "year": p["year"], "first": first, "found": found,
            "sealed": sealed, "possession_only": possession_only,
            "dispositions": dict(sorted(dispositions.items())),
            "cases": cases,
        }  # fmt: skip
        url = f"{cfg.base_url}#court={court.code}&year={p['year']}&first={first}"
        now = self.client.now()
        return Fetched(self.source_id, url, now, 200, canonical_json(body), "application/json")

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Pseudonyms for every name; a debtor gets the pseudonym of the party it is."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for c in data["cases"]:
            for m in c["money"]:
                hits = [(debtor(n, c["parties"]), n) for n in m["against"]]
                m["against"] = [pseudonym("name", n if i is None else c["parties"][i]["name"])
                                for i, n in hits]  # fmt: skip
            for p in c["parties"]:
                p["name"] = pseudonym("name", p["name"])
        return canonical_json(data)

    def health(self) -> HealthReport:
        """Live: State Court civil case 500 of 2024 is there."""
        now = self.client.now()
        try:
            page = self._page("L", "2024", "CV", 500)
        except (RuntimeError, OSError, ValueError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        n = len(docket(page)) if page else 0
        return HealthReport(self.source_id, n > 0, now, f"{n} docket entries", (), n)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        today = fetched.retrieved_at.astimezone(UTC).date()
        court = next(c for c in self.config.courts if c.code == data["court"])
        counts = {k: v for k, v in data.items() if k != "cases"}
        key = f"block-{data['court']}-{data['year']}-{data['first']}"
        yield RecordContext(fetched, FIPS, key, "search", counts).source_record()
        for c in data["cases"]:
            yield from self._case(fetched, court, today, c)

    def _case(
        self, fetched: Fetched, court: Court, today: date, c: Mapping[str, Any]
    ) -> Iterator[NormalizedRow]:
        number = str(c["case_number"])
        uid = f"{SOURCE_ID}:{court.code}:{number}"
        ctx = RecordContext(fetched, FIPS, f"{court.code}:{number}", "civil_case", dict(c))
        yield ctx.source_record()

        def day(raw: str) -> date | None:
            on = us_date(raw)
            return on if on is not None and on <= today else None

        def issue(code: str, **detail: Any) -> NormalizedRow:
            return ctx.fact("data_issue", issue_code=code, target_table="judgment",
                            detail={"case_uid": uid, **detail})  # fmt: skip

        later = [(e["event"], on) for e in c["later"] if (on := day(e["on"])) is not None]
        claims = [j["claim"] for j in c["judged"] if j["claim"]]
        yield ctx.fact(
            "court_case", case_uid=uid, court_id=court.court_id, case_number_raw=number,
            case_number_norm=number, case_type=court.case_type,
            nature_of_suit=claims[-1] if claims else None, filed_on=day(c["filed"]),
            closed_on=None, status=c["status"].lower() or None,
        )  # fmt: skip
        ids = yield from self._parties(ctx, uid, c["parties"])
        roles = [p["role"] for p in c["parties"]]

        judged = sorted((on, j["disposition"]) for j in c["judged"]
                        if (on := day(j["on"])) is not None)  # fmt: skip
        money = sorted(((on, m) for m in c["money"] if (on := day(m["on"])) is not None),
                       key=lambda x: (x[0], x[1]["action"] != JUDGMENT))  # fmt: skip
        if not judged:
            yield issue("judgment_date_missing", disposition=c["disposition"])
            return
        if c["status"].lower() == "pending":
            yield issue("judgment_case_reopened")
            return
        # The latest judgment event before the first money entry; a case with none, its last one.
        before = [j for j in judged if money and j[0] <= money[0][0]]
        entered, disposition = (before or judged)[-1]
        stated = [m for _, m in money if m["action"] == JUDGMENT] or [m for _, m in money]
        entry = stated[0] if stated else None
        if entry is None:
            yield issue("judgment_amount_missing")
        elif any(m["amounts"].get("PRI") != entry["amounts"].get("PRI") for m in stated):
            yield issue("judgment_amounts_differ", entries=len(stated))

        owing: list[int] = []
        if entry is not None and entry["against"]:
            hits = [debtor(name, c["parties"]) for name in entry["against"]]
            owing = [i for i in hits if i is not None]
            if len(owing) < len(hits):
                yield issue("judgment_debtor_not_a_party", names=len(hits) - len(owing))
        else:
            defendants = [i for i, r in enumerate(roles) if r == "Defendant"]
            if len(defendants) == 1:
                owing = defendants
            else:
                yield issue("judgment_debtor_not_named", defendants=len(defendants))
        if any(roles[i] == "Plaintiff" for i in owing):
            yield issue("judgment_against_plaintiff")
            return

        kind, method = self.config.judgment_dispositions[disposition]
        amounts = {} if entry is None else {k: Decimal(v) for k, v in entry["amounts"].items()}
        jid = f"{uid}:{entered.isoformat()}"
        yield ctx.fact(
            "judgment", judgment_uid=jid, case_uid=uid, entered_on=entered,
            principal=amounts.get("PRI"), interest=amounts.get("INT"), costs=amounts.get("CRT"),
            rate=None, judgment_type=kind, lien_instrument_uid=None,
        )  # fmt: skip
        yield ctx.fact(
            "judgment_detail", judgment_uid=jid, entry_method=method,
            court_level=court.court_level, service_method=None, served_on=None,
            defendant_appeared=None, defendant_represented=None, vacate_motion_on=None,
            vacate_result=None, appeal_filed_on=None, appeal_result=None,
        )  # fmt: skip
        for party_id in dict.fromkeys(ids[i] for i in owing):
            yield ctx.fact("judgment_obligor", judgment_uid=jid, party_id=party_id,
                           role="principal", liability="unknown", liable_amount=None)  # fmt: skip
        for party_id in dict.fromkeys(ids[i] for i, r in enumerate(roles) if r == "Plaintiff"):
            yield ctx.fact(
                "claim_holder", claim_uid=jid, claim_kind="judgment", holder_party_id=party_id,
                holder_type="original_creditor", held_from=entered, via="original", via_uid=None,
                attorney_party_id=None,
            )  # fmt: skip
        events = [("execution_issued", on) for on, m in money if m["action"] == FIFA] + later
        events = sorted({(event, on) for event, on in events if on >= entered})
        unclear = [on.isoformat() for event, on in events if event == "vacate_unclear"]
        if unclear:
            yield issue("judgment_order_unclear", on=unclear)
        for event, on in events:
            if event != "vacate_unclear":
                yield ctx.fact("judgment_event", judgment_uid=jid, event=event, event_date=on,
                               amount=None)  # fmt: skip

    def _parties(
        self, ctx: RecordContext, uid: str, listed: Sequence[Mapping[str, str]]
    ) -> Generator[NormalizedRow, None, list[str]]:
        """The party ids in the list's order. A type that is no side of the case (Dismissed Party,
        Inactive Party, Non-Party, Third Party) has the role 'other'."""
        ids: list[str] = []
        for p in listed:
            role = ROLES.get(p["role"], "other")
            party_id = stable_id(self.source_id, uid, role, clean(p["name"]))
            if party_id not in ids:
                nc = classify(p["name"])
                yield ctx.fact(
                    "party", party_id=party_id, raw_name=p["name"], party_kind=nc.party_kind,
                    org_form=nc.org_form, org_name_norm=nc.org_name_norm, address_id=None,
                )  # fmt: skip
                yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)
            ids.append(party_id)
        return ids
