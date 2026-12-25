"""Georgia magistrate courts: civil judgments from Magistrate Public Records
(www.georgiamagistraterecords.com, i3 Verticals), 27 participating counties in one adapter.
Config: config/courts_state/ga.magistrate.civil_judgments.yaml.

An ASP.NET page with Telerik controls; no login, no CAPTCHA, robots.txt 404. The page's own
civil search takes a county, a file type and a judgment date range with no name:

    GET  Civil/SearchCivilFilings            the form and its hidden state
    POST Civil/SearchCivilFilings            20 cases a page: case number, category, parties,
                                             filed and judgment dates, a link to the case;
                                             the grid's Next Page postback reads on
    GET  Civil/CivilCase.aspx?<key>          the case: status, judgment type, date and amount,
                                             plaintiffs and defendants, one row each

The result list's "judgment" date is also given to dismissed cases, and only the case page says
which way it went and for how much, so every listed case is opened. Only the file type
STATEMENT OF CLAIM (a money claim) is searched: dispossessories (evictions), garnishments and
the abandoned vehicle, property and foreclosure files are not loaded.

Each case is one court_case with its plaintiffs and defendants. A judgment type the config
maps (CONSENT, DEFAULT, DEFAULT ON CONSENT, PLAINTIFF) with an amount is a judgment, owed by
every defendant to the plaintiffs; DISMISSED and the other unmapped-to-null types give no
judgment row; a type the config does not list is a data_issue. A paid case says SATISFIED and
shows the day it was paid, so its judgment (type and date) is read from the page's event list and
the payment is a 'satisfied' event. A judgment for the defendant is type other and names no
obligor. Other events kept: a fi. fa. issued, a judgment vacated. A Georgia magistrate
judgment is a lien only once its fi. fa. is recorded with the superior court clerk, which this
site does not show.

Partitions: one per county and month of judgment, newest month first, back to the config's
load_from. One page a case at one request every min_interval_s makes the whole window (first_day)
about 100 hours, so load_from holds the load to the newest months until it is moved back.
"""

from __future__ import annotations

import html
import json
import re
from calendar import monthrange
from collections.abc import Generator, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, timedelta
from functools import cache
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import PoliteClient
from equity.adapters.recorder_platform import ChallengeError, challenge_marker, money, us_date
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR, source_params
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

SOURCE_ID = "ga.magistrate.civil_judgments"
CONFIG = f"courts_state/{SOURCE_ID}.yaml"
STATE_FIPS = "13"
PAID, FOR_DEFENDANT = "SATISFIED", "DEFENDANT"  # the page's judgment types
SEARCH = "Civil/SearchCivilFilings"
FILE_TYPE = {"selectedIndex": 1, "selectedText": "STATEMENT OF CLAIM", "selectedValue": "1"}
_ID, _NAME = "ctl00_MainContent_", "ctl00$MainContent$"
_TABLE = re.compile(r"(?is)<table.*?</table>")
_TR = re.compile(r"(?is)<tr.*?</tr>")
_HEAD = re.compile(r"(?is)<th[^>]*>(.*?)</th>")
_JUDGMENT_EVENT = re.compile(r"JUDG(?:E)?MENT|FI\.? ?FA|FIERI|SATISF|VACAT|SET(?:TING)? ASIDE")

_HIDDEN = re.compile(r'<input type="hidden" name="(__[A-Z]+)"[^>]*value="([^"]*)"')
_ROW = re.compile(r'<tr class="rg(?:Alt)?Row".*?</tr>', re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_COUNT = re.compile(r"<strong>(\d+)</strong> items in <strong>(\d+)</strong> pages")
_NEXT = re.compile(r"<button[^>]*title=\"Next Page\"[^>]*>")
_TARGET = re.compile(r"__doPostBack\('([^']+)'")


class SearchRefused(RuntimeError):
    """The site answered with something other than its results or a case."""


@dataclass(frozen=True)
class MagistrateConfig:
    base_url: str
    first_day: date
    load_from: date  # the first month loaded: first_day once the whole window is
    index_lag_days: int
    counties: Mapping[str, tuple[str, int, str]]  # FIPS -> (list name, list index, list value)
    judgment_types: Mapping[str, tuple[str, str] | None]  # site type -> (type, entry method)
    docket_judgments: tuple[tuple[re.Pattern[str], tuple[str, str]], ...]  # event -> the same
    events: tuple[tuple[str, re.Pattern[str]], ...]  # our event, the page's wording
    terms: Mapping[str, Any]


@cache
def load_config() -> MagistrateConfig:
    import yaml

    d = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))
    counties = {str(k): (str(v["name"]), int(v["index"]), str(v["value"]))
                for k, v in d["counties"].items()}  # fmt: skip
    if any(not re.fullmatch(r"13\d{3}", k) for k in counties):
        raise ValueError(f"{CONFIG}: a county key is not a Georgia FIPS code")
    types = {str(k): None if v is None else (str(v["type"]), str(v["entry_method"]))
             for k, v in d["judgment_types"].items()}  # fmt: skip
    docket = tuple((re.compile(r["event"]), (str(r["type"]), str(r["entry_method"])))
                   for r in d["docket_judgments"])  # fmt: skip
    events = tuple((str(k), re.compile(v)) for k, v in d["events"].items())
    first_day, load_from = (date.fromisoformat(str(d[k])) for k in ("first_day", "load_from"))
    if load_from < first_day:
        raise ValueError(f"{CONFIG}: load_from is before first_day")
    return MagistrateConfig(str(d["base_url"]), first_day, load_from, int(d["index_lag_days"]),
                            counties, types, docket, events, dict(d["terms"]))  # fmt: skip


def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def _state(**values: Any) -> str:
    return json.dumps({"enabled": True, **values})


def search_form(page: str, county: tuple[str, int, str], first: date, last: date) -> dict[str, str]:
    """The search form as the page posts it: a county, statements of claim, a judgment range."""
    name, index, value = county
    form = {k: html.unescape(v) for k, v in _HIDDEN.findall(page)}
    form[f"{_ID}ddlCounty_ClientState"] = _state(
        logEntries=[], selectedIndex=index, selectedText=name, selectedValue=value)  # fmt: skip
    form[f"{_ID}ddlFileType_ClientState"] = _state(logEntries=[], **FILE_TYPE)
    for field in ("txtLastName", "txtFirstName", "txtCaseNo"):
        form[f"{_NAME}{field}"] = ""
    for kind in ("File", "Judgment", "Disp"):
        for end, day in (("Start", first), ("End", last)):
            on = day if kind == "Judgment" else None
            stamp = f"{on.isoformat()}-00-00-00" if on else ""
            shown = f"{on.month}/{on.day}/{on.year}" if on else ""
            f = f"txt{kind}{end}Date"
            form[f"{_NAME}{f}"] = on.isoformat() if on else ""
            form[f"{_NAME}{f}$dateInput"] = shown
            form[f"{_ID}{f}_dateInput_ClientState"] = _state(
                emptyMessage="", validationText=stamp, valueAsString=stamp,
                minDateStr="1980-01-01-00-00-00", maxDateStr="2099-12-31-00-00-00",
                lastSetTextBoxValue=shown)  # fmt: skip
            form[f"{_ID}{f}_ClientState"] = ""
    return form


def parse_results(page: str) -> tuple[int, list[str], str | None]:
    """(cases found, this page's case links, the Next Page postback target or None)."""
    at = page.find('id="ctl00_MainContent_gvCivil"')
    if at < 0:
        raise SearchRefused("the answer has no results grid")
    grid = page[at:]
    links = [html.unescape(m.group(1)) for row in _ROW.findall(grid)
             if (m := re.search(r'href="(CivilCase\.aspx\?[^"]+)"', row))]  # fmt: skip
    count = _COUNT.search(grid)
    total = int(count.group(1)) if count else len(links)
    button = _NEXT.search(grid)
    text = html.unescape(button.group(0)) if button else ""
    target = _TARGET.search(text) if "return false" not in text else None
    return total, links, target.group(1) if target else None


def _names(page: str, grid: str) -> list[str]:
    at = page.find(f'id="ctl00_MainContent_{grid}_ctl00"')
    if at < 0:
        return []
    table = page[at : page.find("</table>", at)]
    names = [_text(cells[0]) for row in _ROW.findall(table) if (cells := _CELL.findall(row))]
    return list(dict.fromkeys(n for n in names if n))


def parse_case(page: str) -> dict[str, Any]:
    def label(name: str) -> str | None:
        m = re.search(rf'id="MainContent_{name}"[^>]*>(.*?)</span>', page, re.S)
        return (_text(m.group(1)) or None) if m else None

    if label("lblCaseNo") is None:
        raise SearchRefused("the answer is not a case page")
    return {"case_number": label("lblCaseNo"), "case_type": label("lblCasetype"),
            "filed": label("lblFileDate"), "status": label("lblCaseStatus"),
            "judgment_type": label("lblJudgmentType"), "judged": label("lblJudgmentDate"),
            "amount": label("lblJudgmentAmount"), "plaintiffs": _names(page, "gvPlaintiffs"),
            "defendants": _names(page, "gvDefendants"), "events": _events(page)}  # fmt: skip


def _events(page: str) -> list[dict[str, str]]:
    """The dated events about a judgment, by the court's own wording."""
    out = []
    for table in _TABLE.findall(page):
        heads = [_text(h).upper() for h in _HEAD.findall(table)]
        if heads[:2] != ["EVENT", "DATE"]:
            continue
        for row in _TR.findall(table):
            cells = [_text(c) for c in _CELL.findall(row)]
            if len(cells) > 1 and _JUDGMENT_EVENT.search(cells[0].upper()):
                out.append({"event": cells[0].upper(), "on": cells[1]})
    return out


def month_ends(month: str, first_day: date) -> tuple[date, date]:
    year, mon = map(int, month.split("-"))
    return max(date(year, mon, 1), first_day), date(year, mon, monthrange(year, mon)[1])


class GeorgiaMagistrateJudgments(Adapter):
    source_id: ClassVar[str] = SOURCE_ID
    adapter_version: ClassVar[str] = "2"
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = ("plaintiffs", "defendants")

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = load_config()
        if client is None:
            t = CookieTransport()
            client = PoliteClient(
                min_interval_s=float(source_params(SOURCE_ID)["min_interval_s"]),
                timeout_s=120.0, transport=t.get, post_transport=t.post,
            )  # fmt: skip
        self.client = client

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id,
            "kind": "court",
            "jurisdiction": STATE_FIPS,
            "access_method": self.access_method,
            "base_url": self.config.base_url + SEARCH,
            "terms_url": t["url"],
            "terms_summary": t["summary"],
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        """Every county of a month, newest month first, back to load_from; a month
        is due once its last day is index_lag_days old."""
        cfg = self.config
        last = self.client.now().astimezone(UTC).date() - timedelta(days=cfg.index_lag_days)
        year, mon = last.year, last.month
        if last.day < monthrange(year, mon)[1]:
            year, mon = (year, mon - 1) if mon > 1 else (year - 1, 12)
        while (year, mon) >= (cfg.load_from.year, cfg.load_from.month):
            for fips in sorted(cfg.counties):
                yield {"month": f"{year}-{mon:02d}", "county": fips}
            year, mon = (year, mon - 1) if mon > 1 else (year - 1, 12)

    def _page(self, url: str, form: Mapping[str, str] | None = None) -> str:
        resp = self.client.get(url) if form is None else self.client.post_form(url, form)
        text = resp.content.decode("utf-8", errors="replace")
        marker = challenge_marker(text)
        if marker is not None:
            raise ChallengeError(f"{self.source_id}: {url} carries a challenge ({marker}); "
                                 "not attempted")  # fmt: skip
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {url}")
        return text

    def listed(self, fips: str, first: date, last: date, most: int | None = None
               ) -> tuple[int, list[str]]:  # fmt: skip
        """(cases the site counts, their links) for one county's judgment dates first..last;
        `most`: stop once that many links are read."""
        url = self.config.base_url + SEARCH
        form = search_form(self._page(url), self.config.counties[fips], first, last)
        page = self._page(url, {**form, f"{_NAME}btnSearch": "Search"})
        total, links, target = parse_results(page)
        while target and (most is None or len(links) < most):
            form.update((k, html.unescape(v)) for k, v in _HIDDEN.findall(page))
            page = self._page(url, {**form, "__EVENTTARGET": target, "__EVENTARGUMENT": ""})
            _, more, target = parse_results(page)
            fresh = [x for x in more if x not in links]
            if not fresh:
                break
            links += fresh
        return total, links

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: month (YYYY-MM of judgment), county (FIPS); limit (fixtures): the first N
        cases."""
        month, fips = request.params["month"], request.params["county"]
        limit = int(request.params["limit"]) if "limit" in request.params else None
        first, last = month_ends(month, self.config.first_day)
        total, links = self.listed(fips, first, last, limit)
        base = self.config.base_url + "Civil/"
        cases = [parse_case(self._page(base + link)) for link in links[:limit]]
        body = {"month": month, "county": fips, "total": total, "listed": len(links),
                "partial": limit is not None, "cases": cases}  # fmt: skip
        url = f"{self.config.base_url}{SEARCH}#county={fips}&month={month}"
        now = self.client.now()
        return Fetched(self.source_id, url, now, 200, canonical_json(body), "application/json")

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for c in data["cases"]:
            for side in ("plaintiffs", "defendants"):
                c[side] = [pseudonym("name", n) for n in c[side]]
        return canonical_json(data)

    def health(self) -> HealthReport:
        """Live: Barrow County lists claims judged in June 2025."""
        now = self.client.now()
        try:
            total, links = self.listed("13013", date(2025, 6, 1), date(2025, 6, 30), 1)
        except (RuntimeError, OSError, ValueError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        shape = ("case_number", "judgment_type", "judged", "amount")
        return HealthReport(self.source_id, bool(links), now, f"{total} cases listed", shape, total)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        fips, today = data["county"], fetched.retrieved_at.astimezone(UTC).date()
        if not data["partial"] and data["listed"] < data["total"]:
            counts = {k: data[k] for k in ("month", "county", "total", "listed")}
            ctx = RecordContext(fetched, fips, f"search-{fips}-{data['month']}", "search", counts)
            yield ctx.source_record()
            yield ctx.fact("data_issue", issue_code="search_rows_missing",
                           target_table="court_case", detail=counts)  # fmt: skip
        seen: set[str] = set()
        for c in data["cases"]:
            norm = re.sub(r"\s+", "", str(c["case_number"])).upper()
            if norm not in seen:
                seen.add(norm)
                yield from self._case(fetched, fips, today, norm, c)

    def _case(
        self, fetched: Fetched, fips: str, today: date, norm: str, c: Mapping[str, Any]
    ) -> Iterator[NormalizedRow]:
        uid = f"ga.magistrate:{fips}:{norm}"
        court = re.sub(r"[^a-z]+", "_", self.config.counties[fips][0].lower())
        judged, filed = us_date(c.get("judged") or ""), us_date(c.get("filed") or "")
        ctx = RecordContext(fetched, fips, f"{fips}:{norm}", "magistrate_case", dict(c))
        yield ctx.source_record()
        yield ctx.fact(
            "court_case", case_uid=uid, court_id=f"ga.magistrate.{court}",
            case_number_raw=c["case_number"], case_number_norm=norm,
            case_type=c.get("case_type"), nature_of_suit=None,
            filed_on=filed if filed is not None and filed <= today else None,
            closed_on=None, status=c.get("status"),
        )  # fmt: skip
        plaintiffs = yield from self._parties(ctx, uid, "plaintiff", c["plaintiffs"])
        defendants = yield from self._parties(ctx, uid, "defendant", c["defendants"])

        def issue(code: str) -> NormalizedRow:
            return ctx.fact("data_issue", issue_code=code, target_table="judgment",
                            detail={"case_uid": uid, "judgment_type": c.get("judgment_type"),
                                    "judged": c.get("judged")})  # fmt: skip

        kind = str(c.get("judgment_type") or "").upper()
        if kind not in self.config.judgment_types:
            yield issue("unknown_judgment_type")
            return
        spec, amount = self.config.judgment_types[kind], money(c.get("amount"))
        dated = [(us_date(e["on"]), e["event"]) for e in c.get("events", [])]
        events = {(name, on) for on, text in dated if on is not None and on <= today
                  for name, rule in self.config.events if rule.search(text)}  # fmt: skip
        if kind == PAID:
            stated = [(on, found) for on, text in dated if on is not None and on <= today
                      for rule, found in self.config.docket_judgments
                      if rule.search(text)]  # fmt: skip
            if not stated:
                yield issue("paid_judgment_not_on_docket")
                return
            paid_on = judged
            judged, spec = max(stated, key=lambda s: s[0])
            if paid_on is not None and paid_on <= today and not any(
                    name == "satisfied" for name, _ in events):  # fmt: skip
                events.add(("satisfied", paid_on))
        if spec is None:
            return
        if judged is None or judged > today:
            yield issue("judgment_date_missing")
            return
        if amount is None:
            yield issue("judgment_amount_missing")
        jid = f"{uid}:{judged.isoformat()}"
        yield ctx.fact(
            "judgment", judgment_uid=jid, case_uid=uid, entered_on=judged, principal=amount,
            interest=None, costs=None, rate=None, judgment_type=spec[0], lien_instrument_uid=None,
        )  # fmt: skip
        yield ctx.fact(
            "judgment_detail", judgment_uid=jid, entry_method=spec[1], court_level="small_claims",
            service_method=None, served_on=None, defendant_appeared=None,
            defendant_represented=None, vacate_motion_on=None, vacate_result=None,
            appeal_filed_on=None, appeal_result=None,
        )  # fmt: skip
        if kind == FOR_DEFENDANT:
            defendants = plaintiffs = []  # who owes what, if anything, is not stated
        for name, on in sorted(events):
            if on >= judged:
                yield ctx.fact("judgment_event", judgment_uid=jid, event=name, event_date=on,
                               amount=None)  # fmt: skip
        for party_id in defendants:
            yield ctx.fact("judgment_obligor", judgment_uid=jid, party_id=party_id,
                           role="principal", liability="unknown", liable_amount=None)  # fmt: skip
        for party_id in plaintiffs:
            yield ctx.fact(
                "claim_holder", claim_uid=jid, claim_kind="judgment", holder_party_id=party_id,
                holder_type="original_creditor", held_from=judged, via="original", via_uid=None,
                attorney_party_id=None,
            )  # fmt: skip

    def _parties(
        self, ctx: RecordContext, uid: str, role: str, names: Sequence[str]
    ) -> Generator[NormalizedRow, None, list[str]]:
        ids: list[str] = []
        for name in names:
            party_id = stable_id(self.source_id, uid, role, clean(name))
            if party_id in ids:
                continue
            ids.append(party_id)
            nc = classify(name)
            yield ctx.fact(
                "party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
                org_form=nc.org_form, org_name_norm=nc.org_name_norm, address_id=None,
            )  # fmt: skip
            yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)
        return ids
