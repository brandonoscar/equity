"""Augusta-Richmond County (GA) Superior and State Court: civil judgments from the clerk's
public docket search (config/courts_state/ga.richmond.civil_judgments.yaml).

Anonymous (no login, no CAPTCHA): the home page opens the session, search.aspx?search=civil is
an ASP.NET form, and posting it with one day as "Filed From" and "Filed To" and one court
ticked lists every case filed that day: case number, style, judge, status, filing date,
disposition date, stage and code, and case type. A case's docket is one more page
(CivilPublic.aspx?ID=): its parties with their types, and its entries (a date and free text).

A judgment is read from its docket entry ("DEFAULT JUDGMENT", "FINAL CONSENT JUDGMENT"), never
from the list's disposition code: the clerk closes dismissed cases with a judgment code too
(JUDPLE), and a code's date is the closing date. The entries are free text, so config rules
match a whole entry; a motion, brief, request or certificate that mentions a judgment is not
one. No amount and no address is shown. An entry that mentions a judgment or a fi. fa. and that
no rule and no "not a judgment" word reads is counted and reported (judgment_entry_unread), as
is an execution (fi. fa.) with no judgment entry before it, and a cancelled execution.

The list shows 50 cases a page. The next page is a postback of the form as the results page
printed it; sent with the search fields filled in again, the site answers an empty form (checked
2026-12-27 on 2018-04-18: 50 State Court cases, then 6 more). A page that is not the one asked
for, a page cut short before the last and a case listed twice are refused.

A partition is one filing day, read index_lag_days after it, since judgments come months
after filing; a judgment entered after the day is read is not seen.

Kept: only cases of the configured types with a judgment or an execution on the docket. Every
other case is counted and its parties are not stored (domestic and child support cases, which
the Superior Court list also shows, are never opened). Of a docket only the entries a rule
reads are kept, without the text around them, which names people.

Rows: court_case, party and case_party, judgment (principal empty) with judgment_detail,
judgment_obligor for a judgment that runs against the defendants, and judgment_event.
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
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import PoliteClient, Response
from equity.adapters.obligors import AGAINST_DEFENDANTS, obligor_rows
from equity.adapters.recorder_platform import challenge_marker, day_partitions, us_date
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR, source_params
from equity.matching.orgs import classify, clean
from equity.schema.enums import JUDGMENT_EVENTS
from equity.schema.ids import stable_id

CONFIG = "courts_state/ga.richmond.civil_judgments.yaml"
FIELD = "ctl00$ContentPlaceHolder1$"
GRID = 'id="CivilPublicGrid"'
GRID_TARGET = "ctl00$ContentPlaceHolder1$CivilPublicGrid"
MAX_PAGES = 40  # 2,000 cases of one court in one day: not a real answer
# The columns after the row's [+] link; a hidden cell closes the row, so a row with another
# number of columns is not read (parse_list then refuses the page).
COLUMNS = ("number", "style", "judge", "status", "filed", "disposed", "stage", "code", "type")
_CASE = re.compile(
    r"GetChildGrid\('(\d+)'[^>]*>\s*</td>((?:\s*<td>(?:(?!</?td).)*</td>){"
    + str(len(COLUMNS))
    + r"})\s*<td class=\"InvisibleCol\"",
    re.S,
)
_LINK = re.compile(r"GetChildGrid\('(\d+)'")
_PAGE_LINK = re.compile(r"Page\$(\d+)")  # the pager's links; the page shown is plain text
_PAGE_SHOWN = re.compile(r"<td>(?:<font[^>]*>)?(?:<b>)?<span>(\d+)</span>")
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
_INPUT = re.compile(r"<input\b[^>]*>", re.I)
_TAG = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class RichmondConfig:
    source_id: str
    base_url: str
    county_fips: str
    courts: Mapping[str, Mapping[str, str]]  # number prefix: box, name, court_id, level
    first_day: date | None
    index_lag_days: int
    case_types: frozenset[str]
    party_roles: Mapping[str, str]
    judgment_entries: tuple[tuple[re.Pattern[str], str], ...]
    event_entries: tuple[tuple[re.Pattern[str], str], ...]
    cancelled_execution: re.Pattern[str]
    not_a_judgment: re.Pattern[str]
    entry_methods: Mapping[str, str]
    terms: Mapping[str, Any]


@cache
def load_config() -> RichmondConfig:
    import yaml

    d = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))

    def rules(key: str) -> tuple[tuple[re.Pattern[str], str], ...]:
        return tuple((re.compile(str(p)), str(v)) for v, ps in d[key].items() for p in ps)

    events = rules("event_entries")
    unknown = {e for _, e in events} - set(JUDGMENT_EVENTS)
    if unknown:
        raise ValueError(f"{CONFIG}: not judgment events: {sorted(unknown)}")
    return RichmondConfig(
        source_id=d["source_id"],
        base_url=d["base_url"],
        county_fips=str(d["county_fips"]),
        courts={str(k): {a: str(b) for a, b in v.items()} for k, v in d["courts"].items()},
        first_day=date.fromisoformat(str(d["first_day"])) if d.get("first_day") else None,
        index_lag_days=int(d["index_lag_days"]),
        case_types=frozenset(str(t).upper() for t in d["case_types"]),
        party_roles={str(k): str(v) for k, v in d["party_roles"].items()},
        judgment_entries=rules("judgment_entries"),
        event_entries=events,
        cancelled_execution=re.compile(d["cancelled_execution"]),
        not_a_judgment=re.compile(d["not_a_judgment"]),
        entry_methods={str(k): str(v) for k, v in d["entry_methods"].items()},
        terms=dict(d["terms"]),
    )


def text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).split())


def entry_words(label: str) -> str:
    """A docket entry as the rules read it: capitals, without the "EFILED DOCUMENT:" the
    e-filing system puts in front, and with the clerk's spellings of fi. fa. made one."""
    s = " ".join(label.upper().replace("\u2019", "'").split())
    s = re.sub(r"^E-?FILED DOCUMENT\s*:\s*", "", s)
    s = re.sub(r"\bFI\.?\s*FA\b\.?", "FI FA", s)
    return re.sub(r"\bDEFAULTJUDGMENT\b", "DEFAULT JUDGMENT", s).strip(" .-")


def form_fields(page: str) -> dict[str, str]:
    """The form's hidden and text fields, without the login box's."""
    out = {}
    for tag in _INPUT.findall(page):
        a = {k.lower(): html.unescape(v) for k, v in re.findall(r'(\w+)="([^"]*)"', tag)}
        name = a.get("name", "")
        if a.get("type") in ("hidden", "text") and name and name != "ctl00$UserName":
            out[name] = a.get("value", "")
    return out


def parse_list(page: str) -> list[dict[str, str]]:
    """The cases of a results page. Raises when a case is not read."""
    at = page.find(GRID)
    grid = page[at:] if at >= 0 else ""
    cases = []
    for case_id, cells in _CASE.findall(grid):
        values = [text(c) for c in _CELL.findall(cells)]
        cases.append({"id": case_id, **dict(zip(COLUMNS, values, strict=True))})
    links = set(_LINK.findall(grid))
    if len(cases) != len(links) or len({c["id"] for c in cases}) != len(links):
        raise RuntimeError(f"{len(links)} cases listed, {len(cases)} read")
    return cases


def pager(page: str) -> tuple[int, bool]:
    """(the page number shown, whether a later one is linked); (1, False) with no pager."""
    at = page.find(GRID)
    grid = page[at:] if at >= 0 else ""
    links = {int(n) for n in _PAGE_LINK.findall(grid)}
    if not links:
        return 1, False
    shown = _PAGE_SHOWN.search(grid)
    if shown is None:
        raise RuntimeError("the pager does not show which page this is")
    return int(shown[1]), max(links) > int(shown[1])


def _table(page: str, table_id: str) -> list[list[str]]:
    m = re.search(rf'<table[^>]*id="{table_id}".*?</table>', page, re.S)
    rows = ([text(c) for c in _CELL.findall(r)] for r in _ROW.findall(m[0])) if m else ()
    return [r for r in rows if r]


def parse_docket(page: str, cfg: RichmondConfig) -> dict[str, Any]:
    """Parties (type, name), and the entries a rule reads: date, kind ("judgment", "event" or
    "cancelled_execution") and value. `unread` counts entries that mention a judgment or
    a fi. fa. and that no rule reads."""
    parties = [{"type": r[1].upper(), "name": r[0].strip(" ,")}
               for r in _table(page, "PartyGrid") if len(r) >= 2 and r[0].strip(" ,")]  # fmt: skip
    entries, unread = [], 0
    for r in _table(page, "EventGrid"):
        if len(r) < 3:
            continue
        words = entry_words(r[2])
        kind, value = "", ""
        for name, rules in (("judgment", cfg.judgment_entries), ("event", cfg.event_entries)):
            for pattern, v in rules:
                if not kind and pattern.fullmatch(words):
                    kind, value = name, v
        if not kind and cfg.cancelled_execution.fullmatch(words):
            kind = value = "cancelled_execution"
        if kind:
            entries.append({"date": r[0], "kind": kind, "value": value})
        elif re.search(r"JUDGMENT|\bFI FA", words) and not cfg.not_a_judgment.search(words):
            unread += 1
    return {"parties": parties, "entries": entries, "unread": unread}


class RichmondCivilJudgments(Adapter):
    source_id: ClassVar[str] = "ga.richmond.civil_judgments"
    adapter_version: ClassVar[str] = "2"  # 2: more judgment, satisfaction, fi. fa. wordings
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = ("name",)

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = load_config()
        if client is None:
            transport = CookieTransport()
            client = PoliteClient(
                min_interval_s=float(source_params(self.source_id)["min_interval_s"]),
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

    def _get(self, path: str) -> str:
        url = self.config.base_url + path
        return self._page(url, self.client.get(url))

    def open_search(self) -> dict[str, str]:
        fields = form_fields(self._get("search.aspx?search=civil"))
        if FIELD + "tbFiledFrom" not in fields:
            raise RuntimeError(f"{self.source_id}: no filing-date search on the civil page")
        return fields

    def search(self, prefix: str, day: date) -> list[dict[str, str]]:
        """Every case filed on `day` in one court."""
        court = self.config.courts[prefix]
        fields = self.open_search()
        us = day.strftime("%m/%d/%Y")
        box = f"{FIELD}cblCivilCourtTypes$cblCivilCourtTypes_{court['box']}"
        fields.update({FIELD + "tbFiledFrom": us, FIELD + "tbFiledTo": us, box: "on",
                       FIELD + "btnSearch.x": "5", FIELD + "btnSearch.y": "5"})  # fmt: skip
        url = self.config.base_url + "search.aspx?search=civil"
        page = self._page(url, self.client.post_form(url, fields))
        if FIELD + "tbFiledFrom" not in page:  # the form is on a results page and an empty one
            raise RuntimeError(f"{self.source_id}: no search answer for {court['name']} {day}")
        try:
            return self._pages(url, page)
        except RuntimeError as exc:
            raise RuntimeError(f"{self.source_id}: {court['name']} {day}: {exc}") from exc

    def _pages(self, url: str, page: str) -> list[dict[str, str]]:
        """The cases of a results page and of every page after it."""
        cases = parse_list(page)
        full, at = len(cases), 1
        shown, more = pager(page)
        while more or shown != at:
            if shown != at:
                raise RuntimeError(f"page {at} asked for, page {shown} shown")
            if at >= MAX_PAGES:
                raise RuntimeError(f"more than {MAX_PAGES} pages of cases")
            at += 1
            fields = {
                **form_fields(page),
                "__EVENTTARGET": GRID_TARGET,
                "__EVENTARGUMENT": f"Page${at}",
            }
            page = self._page(url, self.client.post_form(url, fields))
            found = parse_list(page)
            shown, more = pager(page)
            if not found or (more and shown == at and len(found) != full):
                raise RuntimeError(f"page {at} lists {len(found)} cases, the first {full}")
            cases += found
        if len({c["id"] for c in cases}) != len(cases):
            raise RuntimeError(f"a case is listed twice over {at} pages")
        return cases

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (YYYY-MM-DD); limit (fixtures): open at most N dockets per court."""
        cfg = self.config
        day = date.fromisoformat(request.params["day"])
        limit = int(request.params.get("limit", 0))
        self._get("")  # opens the session: without it the search answers an error page
        listed: dict[str, int] = {}
        not_opened: Counter[str] = Counter()
        no_judgment = 0
        cases = []
        for prefix in cfg.courts:
            found = self.search(prefix, day)
            listed[prefix] = len(found)
            opened = 0
            for case in found:
                kind = case["type"].upper()
                if prefix not in case["number"].upper() or kind not in cfg.case_types:
                    not_opened[kind or "(none)"] += 1
                    continue
                if limit and opened >= limit:
                    break
                opened += 1
                docket = parse_docket(
                    self._get(f"CivilPublic.aspx?ID={case['id']}&County=AUGUSTA&search=civil"), cfg
                )
                if not docket["entries"] and not docket["unread"]:
                    no_judgment += 1
                    continue
                kept = {k: case[k] for k in ("id", "number", "status", "filed", "disposed",
                                             "stage", "code", "type")}  # fmt: skip
                cases.append({"court": prefix, **kept, **docket})
        body = canonical_json({"day": day.isoformat(), "listed": listed,
                               "not_opened": dict(sorted(not_opened.items())),
                               "no_judgment": no_judgment, "cases": cases})  # fmt: skip
        return Fetched(self.source_id, f"{cfg.base_url}search.aspx?search=civil#filed={day}",
                       self.client.now(), 200, body, "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Names become pseudonyms; case numbers and ids become test values."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for n, case in enumerate(data["cases"], 1):
            case["id"] = str(9000000 + n)
            case["number"] = f"{case['number'][:4]}{case['court']}T{n:04d}"
            for p in case["parties"]:
                p["name"] = pseudonym("name", p["name"])
        return canonical_json(data)

    def health(self) -> HealthReport:
        try:
            self._get("")
            self.open_search()
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        return HealthReport(self.source_id, True, self.client.now(), "civil search answers")

    # -- rows ---------------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        today = fetched.retrieved_at.astimezone(UTC).date()
        for case in json.loads(fetched.content)["cases"]:
            yield from self._case(fetched, today, case)

    def _case(self, fetched: Fetched, today: date, case: Mapping[str, Any]
              ) -> Iterator[NormalizedRow]:  # fmt: skip
        cfg = self.config
        court = cfg.courts[case["court"]]
        number = re.sub(r"\s+", "", case["number"].upper())
        uid = f"ga.richmond:{number}"
        ctx = RecordContext(fetched, cfg.county_fips, number, "civil_case", case)
        yield ctx.source_record()
        filed = us_date(case["filed"])
        yield ctx.fact(
            "court_case", case_uid=uid, court_id=court["court_id"],
            case_number_raw=case["number"], case_number_norm=number, case_type="civil",
            nature_of_suit=case["type"] or None,
            filed_on=filed if filed is not None and filed <= today else None,
            closed_on=None, status=case["status"] or None,
        )  # fmt: skip

        dated = [(on, e) for e in case["entries"]
                 if (on := us_date(e["date"])) is not None and on <= today]  # fmt: skip
        dated.sort(key=lambda x: x[0])
        # One judgment per day and type: the clerk may docket the filing and the signed order.
        judgments = list(dict.fromkeys((on, e["value"]) for on, e in dated
                                       if e["kind"] == "judgment"))  # fmt: skip
        defendants: set[str] = set()
        for p in case["parties"]:
            role = cfg.party_roles.get(p["type"], "other")
            party_id = stable_id(self.source_id, uid, role, clean(p["name"]))
            nc = classify(p["name"])
            yield ctx.fact(
                "party", party_id=party_id, raw_name=p["name"], party_kind=nc.party_kind,
                org_form=nc.org_form, org_name_norm=nc.org_name_norm, address_id=None,
            )  # fmt: skip
            yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)
            if role == "defendant":
                defendants.add(party_id)

        entered = []
        for on, jtype in judgments:
            jid = f"{uid}:{on.isoformat()}:{jtype}"
            entered.append((on, jid))
            yield ctx.fact(
                "judgment", judgment_uid=jid, case_uid=uid, entered_on=on, principal=None,
                interest=None, costs=None, rate=None, judgment_type=jtype,
                lien_instrument_uid=None,
            )  # fmt: skip
            yield ctx.fact(
                "judgment_detail", judgment_uid=jid,
                entry_method=cfg.entry_methods.get(jtype, "unknown"),
                court_level=court["level"], service_method=None, served_on=None,
                defendant_appeared=None, defendant_represented=None, vacate_motion_on=None,
                vacate_result=None, appeal_filed_on=None, appeal_result=None,
            )  # fmt: skip
            if jtype in AGAINST_DEFENDANTS:
                yield from obligor_rows(ctx, jid, defendants)

        issues: Counter[str] = Counter()
        if case["unread"]:
            issues["judgment_entry_unread"] = case["unread"]
        seen: set[tuple[str, str, date]] = set()
        for on, e in dated:
            if e["kind"] == "judgment":
                continue
            prior = [jid for when, jid in entered if when <= on]
            if e["kind"] == "cancelled_execution":
                issues["execution_cancelled"] += 1
            elif not prior:
                issues[f"{e['value']}_without_judgment"] += 1
            elif (prior[-1], e["value"], on) not in seen:
                seen.add((prior[-1], e["value"], on))
                yield ctx.fact("judgment_event", judgment_uid=prior[-1], event=e["value"],
                               event_date=on, amount=None)  # fmt: skip
        for code, n in sorted(issues.items()):
            yield ctx.fact("data_issue", issue_code=code, target_table="judgment",
                           detail={"case_uid": uid, "entries": n})  # fmt: skip
