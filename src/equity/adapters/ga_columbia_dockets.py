"""Columbia County GA superior court: civil judgments from the clerk's public docket search
(Icon, www.columbiaclerkofcourt.com).
Config: config/courts_state/ga.columbia.court_judgments.yaml.

No login, no CAPTCHA, robots.txt 404. Cases are read by filing date, with no name:

    GET  Main.aspx                      opens the session
    GET  search.aspx?search=civil       the form and its view state
    POST search.aspx?search=civil       the cases filed in a window, when they fit one page
    GET  CivilPublic.aspx?ID=...        one case's parties and docket (only for a judgment)

The list gives each case's number, type, filing date and disposition (date and code). DEFJUD is a
default judgment, against the defendants. The other judgment codes (JUDPLE, SUMJUD, ...) close any
kind of case, so the docket's own judgment line decides, dated on or after the disposition:

    CONSENT JUDGMENT, JUDGMENT BY CONSENT            consent
    ORDER FOR DEFAULT JUDGMENT                       default, against the defendants
    any other judgment, and a fi. fa. was issued     money
    any other judgment                               other
    a judgment in a garnishment                      other (it may bind the garnishee)

A case with no such line (an order of distribution, a closed garnishment) is only counted. Who owes
is stated only by a default judgment and by an order granting the plaintiff's motion; elsewhere the
judgment names no obligor and a data_issue says so. The docket shows no amount, so principal is
empty. Later docket lines give the events: a fi. fa. issued, a satisfaction, an order vacating it.
Domestic and child support cases, attorneys and docket texts are not kept.
A Georgia judgment is a lien only once its fi. fa. is recorded on the general execution docket.

Partitions: one per window of filing dates, newest first; only windows that have ended.
"""

from __future__ import annotations

import html
import json
import re
from collections import Counter
from collections.abc import Generator, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, timedelta
from functools import cache
from typing import Any, ClassVar
from urllib.parse import urlencode

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import PoliteClient, Response
from equity.adapters.recorder_platform import ChallengeError, challenge_marker, us_date
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR, source_params
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

SOURCE_ID = "ga.columbia.court_judgments"
CONFIG = f"courts_state/{SOURCE_ID}.yaml"
FIPS, COUNTY = "13073", "COLUMBIA"
HOME, SEARCH, CASE = "Main.aspx", "search.aspx?search=civil", "CivilPublic.aspx"
FIELD = "ctl00$ContentPlaceHolder1$"
HEADINGS = ("", "Case #", "Case Style", "Judge", "Status", "Filing", "Disp. Date", "Disp. Stage",
            "Disp. Code", "Case Type(s)", "")  # fmt: skip

_HIDDEN = re.compile(r'<input type="hidden" name="([^"]+)"[^>]*?value="([^"]*)"')
_CASE_ROW = re.compile(
    r"(?is)GetChildGrid\('(\d+)'.*?/>\s*</td>(.*?)<td class=\"InvisibleCol\""
)  # fmt: skip
_TABLE = re.compile(r"(?is)<table.*?</table>")
_TR = re.compile(r"(?is)<tr.*?</tr>")
_TD = re.compile(r"(?is)<td[^>]*>(.*?)</td>")
_TH = re.compile(r"(?is)<th[^>]*>(.*?)</th>")
_PAGER = re.compile(r"__doPostBack\('[^']+','Page\$\d+'\)")


class SearchRefused(RuntimeError):
    """The site answered with something other than its own list or case page."""


@dataclass(frozen=True)
class ColumbiaConfig:
    base_url: str
    first_day: date
    window_days: int
    court_types: tuple[str, ...]
    case_series: frozenset[str]
    default_codes: frozenset[str]
    docket_codes: frozenset[str]  # codes whose judgment the docket has to state
    asked: re.Pattern[str]  # docket lines that ask for something: no outcome
    judgment_lines: tuple[tuple[re.Pattern[str], str, str, str], ...]  # line, label, type, method
    plaintiff_won: re.Pattern[str]
    one_party: re.Pattern[str]
    garnishment: re.Pattern[str]
    events: tuple[tuple[str, re.Pattern[str]], ...]
    terms: Mapping[str, Any]


@cache
def load_config() -> ColumbiaConfig:
    import yaml

    d = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))
    lines = tuple((re.compile(r["line"]), str(r["label"]), str(r["type"]), str(r["entry_method"]))
                  for r in d["judgment_lines"])  # fmt: skip
    return ColumbiaConfig(
        str(d["base_url"]), date.fromisoformat(str(d["first_day"])), int(d["window_days"]),
        tuple(str(t) for t in d["court_types"]), frozenset(d["case_series"]),
        frozenset(d["default_codes"]), frozenset(d["docket_codes"]), re.compile(d["asked"]), lines,
        re.compile(d["plaintiff_won"]), re.compile(d["one_party"]), re.compile(d["garnishment"]),
        tuple((str(k), re.compile(v)) for k, v in d["events"].items()), dict(d["terms"]),
    )  # fmt: skip


def cell(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def party_name(raw: str) -> str:
    """'SMITH , JOHN A' and 'ACME, LLC. ,' as the page spaces them, without the stray commas."""
    return re.sub(r"\s+,", ",", raw).strip(" ,")


def docket_line(raw: str) -> str:
    """'EFILED DOCUMENT: FINAL_ORDER' and 'E- FILED DOCUMENT:ORDER' without the clerk's prefix."""
    text = " ".join(raw.upper().replace("_", " ").split())
    return re.sub(r"^E-? ?FILED DOCUMENTS?: ?", "", text)


def listed_cases(page: str) -> list[dict[str, str]]:
    """The cases of one result page, without their style (it holds the parties' names)."""
    out = []
    for case_id, row in _CASE_ROW.findall(page):
        c = [cell(x) for x in _TD.findall(row)]
        if len(c) != 9:
            raise SearchRefused(f"{SOURCE_ID}: a result row has {len(c)} cells, not 9")
        out.append({"id": case_id, "case_number": c[0], "status": c[3], "filed": c[4],
                    "disposed": c[5], "code": c[7], "case_type": c[8]})  # fmt: skip
    return out


class ColumbiaCourtJudgments(Adapter):
    source_id: ClassVar[str] = SOURCE_ID
    adapter_version: ClassVar[str] = "2"
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = ("name",)

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = load_config()
        self.form = ""  # the last page, whose view state the next search carries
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
            "jurisdiction": FIPS,
            "access_method": self.access_method,
            "base_url": self.config.base_url + SEARCH,
            "terms_url": t["url"],
            "terms_summary": t["summary"],
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        """Windows counted from first_day, so a window's dates never change."""
        cfg, step = self.config, timedelta(days=self.config.window_days)
        today = self.client.now().astimezone(UTC).date()
        n = (today - cfg.first_day) // step
        for i in range(n - 1, -1, -1):
            start = cfg.first_day + i * step
            yield {"from": start.isoformat(), "to": (start + step - timedelta(days=1)).isoformat()}

    def _checked(self, resp: Response) -> str:
        text = resp.content.decode("utf-8", errors="replace")
        marker = challenge_marker(text)
        if marker is not None:
            raise ChallengeError(f"{self.source_id}: {resp.url} carries a challenge ({marker}); "
                                 "not attempted")  # fmt: skip
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {resp.url}")
        return text

    def _day_form(self, start: date, end: date) -> bytes:
        form = {k: html.unescape(v) for k, v in _HIDDEN.findall(self.form)}
        blank = ("tbCaseNumber", "tbPersonSearch", "tbSearch3", "tbSearch4")
        form.update({FIELD + k: "" for k in blank})
        form.update({FIELD + "tbFiledFrom": f"{start:%m/%d/%Y}",
                     FIELD + "tbFiledTo": f"{end:%m/%d/%Y}",
                     FIELD + "btnSearch.x": "20", FIELD + "btnSearch.y": "8"})  # fmt: skip
        form.update({f"{FIELD}cblCivilCourtTypes$cblCivilCourtTypes_{t}": t
                     for t in self.config.court_types})  # fmt: skip
        return urlencode(form).encode()

    def _open(self) -> None:
        self._checked(self.client.get(self.config.base_url + HOME))
        self.form = self._checked(self.client.get(self.config.base_url + SEARCH))
        if "__VIEWSTATE" not in self.form:
            raise SearchRefused(f"{self.source_id}: the search form carries no view state")

    def _answer(self, start: date, end: date) -> str:
        """The site's own answer page, which carries the dates asked for and the next form."""
        asked = f'value="{start:%m/%d/%Y}"', f'value="{end:%m/%d/%Y}"'
        for _ in (1, 2):
            if not self.form:
                self._open()
            text = self._checked(self.client.post_bytes(
                self.config.base_url + SEARCH, self._day_form(start, end),
                {"Content-Type": "application/x-www-form-urlencoded"},
            ))  # fmt: skip
            if "__VIEWSTATE" in text and all(a in text for a in asked):
                self.form = text
                return text
            self.form = ""  # 'an internal error has occurred': once more, in a new session
        raise SearchRefused(f"{self.source_id}: the answer is not the search page")

    def _search(self, start: date, end: date) -> list[dict[str, str]]:
        """Every case filed in the window. An answer with a second page is asked again in halves:
        the site's pager fails or repeats a page too often to be followed."""
        text = self._answer(start, end)
        heads = tuple(cell(h) for h in _TH.findall(text))
        if heads and heads != HEADINGS:
            raise SearchRefused(f"{self.source_id}: the result columns changed")
        if not _PAGER.search(html.unescape(text)):
            return listed_cases(text)
        if start == end:
            raise SearchRefused(f"{self.source_id}: one filing day has more than one page")
        middle = start + (end - start) // 2
        cases = self._search(start, middle) + self._search(middle + timedelta(days=1), end)
        if len({c["id"] for c in cases}) != len(cases):
            raise SearchRefused(f"{self.source_id}: a case is in two filing windows")
        return cases

    def _judged(self, listed: Mapping[str, str]) -> dict[str, Any]:
        """A case with a judgment: its parties, and what its docket says became of it."""
        cfg = self.config
        grids: dict[str, list[list[str]]] = {}
        for _ in (1, 2):  # the site now and then answers once without the case's tables
            text = self._checked(self.client.get(
                f"{cfg.base_url}{CASE}?ID={listed['id']}&County={COUNTY}&search=civil"
            ))  # fmt: skip
            for table in _TABLE.findall(text):
                heads = [cell(h) for h in _TH.findall(table)]
                rows = [[cell(x) for x in _TD.findall(tr)] for tr in _TR.findall(table)]
                grids[" ".join(heads[:2])] = [r for r in rows if r]
            if "Name Party Type" in grids:
                break
        if "Name Party Type" not in grids:
            raise SearchRefused(f"{self.source_id}: a case page has no party table")
        since = us_date(listed["disposed"])
        dated = [(us_date(r[0]), docket_line(r[2])) for r in grids.get("Date Court Date", [])]
        entries = [(on, text) for on, text in dated
                   if on is not None and (since is None or on >= since)]  # fmt: skip
        return {
            **listed,
            "parties": [{"role": r[1], "name": party_name(r[0])}
                        for r in grids["Name Party Type"]
                        if r[1] in ("PLAINTIFF", "DEFENDANT")],
            "judgment": self._judgment(listed["code"], entries),
            "events": self._events(entries),
        }  # fmt: skip

    def _judgment(self, code: str, entries: Sequence[tuple[date, str]]) -> dict[str, Any] | None:
        """What the docket calls the judgment, by the rule's label (a line may name people).
        None when a code that closes any kind of case has no judgment line."""
        cfg = self.config
        if code in cfg.default_codes:
            return {"label": "default judgment", "type": "default", "entry_method": "default",
                    "against_defendants": True, "one_party": False}  # fmt: skip
        for rule, label, kind, method in cfg.judgment_lines:  # the most exact wording first
            for _, text in entries:
                if rule.search(text) and not cfg.asked.search(text):
                    won = kind == "default" or cfg.plaintiff_won.search(text) is not None
                    return {"label": label, "type": kind, "entry_method": method,
                            "against_defendants": won,
                            "one_party": cfg.one_party.search(text) is not None}  # fmt: skip
        return None

    def _events(self, entries: Sequence[tuple[date, str]]) -> list[dict[str, str]]:
        """What became of the judgment, without the docket's own words."""
        found = set()
        for on, text in entries:
            if self.config.asked.search(text):
                continue
            for event, rule in self.config.events:
                if rule.search(text):
                    found.add((on.isoformat(), event))
                    break
        return [{"on": on, "event": event} for on, event in sorted(found)]

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: from, to (filing dates); limit (fixtures): read N cases with a judgment code."""
        cfg = self.config
        start, end = (date.fromisoformat(request.params[k]) for k in ("from", "to"))
        limit = int(request.params["limit"]) if "limit" in request.params else None
        listed = self._search(start, end)
        if not listed:
            raise SearchRefused(f"{self.source_id}: no case at all filed {start} to {end}")
        civil = [c for c in listed
                 if re.sub(r"[^A-Z]", "", c["case_number"]) in cfg.case_series]  # fmt: skip
        coded = [c for c in civil if c["code"] in cfg.default_codes | cfg.docket_codes]
        read = [self._judged(c) for c in coded[:limit]]
        codes = Counter(c["code"] or "none" for c in civil)
        body = {
            "from": start.isoformat(), "to": end.isoformat(), "listed": len(listed),
            "civil": len(civil), "disposition_codes": dict(sorted(codes.items())),
            "no_judgment_line": sum(c["judgment"] is None for c in read),
            "cases": [c for c in read if c["judgment"] is not None],
        }  # fmt: skip
        url = f"{cfg.base_url}{SEARCH}#filed={start.isoformat()}"
        now = self.client.now()
        return Fetched(self.source_id, url, now, 200, canonical_json(body), "application/json")

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for c in data["cases"]:
            for p in c["parties"]:
                p["name"] = pseudonym("name", p["name"])
        return canonical_json(data)

    def health(self) -> HealthReport:
        """Live: civil cases were filed in the first full week of March 2024."""
        now = self.client.now()
        try:
            rows = self._search(date(2024, 3, 4), date(2024, 3, 8))
        except (RuntimeError, OSError, ValueError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        shape = tuple(sorted(rows[0])) if rows else ()
        return HealthReport(self.source_id, bool(rows), now, f"{len(rows)} cases", shape,
                            len(rows))  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        today = fetched.retrieved_at.astimezone(UTC).date()
        counts = {k: v for k, v in data.items() if k != "cases"}
        ctx = RecordContext(fetched, FIPS, f"filed-{data['from']}", "search", counts)
        yield ctx.source_record()
        for c in data["cases"]:
            yield from self._case(fetched, today, c)

    def _case(self, fetched: Fetched, today: date, c: Mapping[str, Any]) -> Iterator[NormalizedRow]:
        number = str(c["case_number"])
        uid = f"{SOURCE_ID}:{number}"
        ctx = RecordContext(fetched, FIPS, number, "civil_case", dict(c))
        yield ctx.source_record()
        filed = us_date(c["filed"])
        happened = {e["event"] for e in c["events"]}
        yield ctx.fact(
            "court_case", case_uid=uid, court_id="ga.superior.columbia",
            case_number_raw=number, case_number_norm=number, case_type="SUPERIOR CIVIL",
            nature_of_suit=c["case_type"] or None,
            filed_on=filed if filed is not None and filed <= today else None, closed_on=None,
            status="satisfied" if "satisfied" in happened else None,
        )  # fmt: skip
        named = {side: [p["name"] for p in c["parties"] if p["role"] == role and p["name"]]
                 for side, role in (("plaintiff", "PLAINTIFF"),
                                    ("defendant", "DEFENDANT"))}  # fmt: skip
        plaintiffs = yield from self._parties(ctx, uid, "plaintiff", named["plaintiff"])
        defendants = yield from self._parties(ctx, uid, "defendant", named["defendant"])
        judged = us_date(c["disposed"])
        if judged is None or judged > today:
            yield ctx.fact("data_issue", issue_code="judgment_date_missing",
                           target_table="judgment",
                           detail={"case_uid": uid, "on": c["disposed"]})  # fmt: skip
            return
        stated = c["judgment"]
        kind, method = stated["type"], stated["entry_method"]
        garnished = self.config.garnishment.search(c["case_type"]) is not None
        if garnished:
            kind = "other"
        elif kind == "other" and "execution_issued" in happened:
            kind = "money"
        jid = f"{uid}:{judged.isoformat()}:{c['code']}"
        yield ctx.fact(
            "judgment", judgment_uid=jid, case_uid=uid, entered_on=judged, principal=None,
            interest=None, costs=None, rate=None, judgment_type=kind, lien_instrument_uid=None,
        )  # fmt: skip
        yield ctx.fact(
            "judgment_detail", judgment_uid=jid, entry_method=method, court_level="superior",
            service_method=None, served_on=None, defendant_appeared=None,
            defendant_represented=None, vacate_motion_on=None, vacate_result=None,
            appeal_filed_on=None, appeal_result=None,
        )  # fmt: skip
        directed = stated["against_defendants"] and not garnished and not stated["one_party"]
        if not directed:
            yield ctx.fact("data_issue", issue_code="judgment_direction_not_stated",
                           target_table="judgment",
                           detail={"case_uid": uid, "label": stated["label"]})  # fmt: skip
        for party_id in defendants if directed else []:
            yield ctx.fact("judgment_obligor", judgment_uid=jid, party_id=party_id,
                           role="principal", liability="unknown", liable_amount=None)  # fmt: skip
        for party_id in plaintiffs if directed else []:
            yield ctx.fact(
                "claim_holder", claim_uid=jid, claim_kind="judgment", holder_party_id=party_id,
                holder_type="original_creditor", held_from=judged, via="original", via_uid=None,
                attorney_party_id=None,
            )  # fmt: skip
        for e in c["events"]:
            on = date.fromisoformat(e["on"])
            if judged <= on <= today and e["event"] != "vacate_unclear":
                yield ctx.fact("judgment_event", judgment_uid=jid, event=e["event"],
                               event_date=on, amount=None)  # fmt: skip
        if "vacate_unclear" in happened:
            yield ctx.fact("data_issue", issue_code="judgment_order_unclear",
                           target_table="judgment", detail={"case_uid": uid})  # fmt: skip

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
