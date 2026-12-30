"""Ohio courts on CaseLook v3 (Henschen & Associates): civil judgments by the day a case opened.

A court's CaseLook site (config/courts_state/oh.<court>.civil_judgments.yaml, platform
caselook_courts)
shows a notice (the data may lag, no warranty), then a search form that takes a file date alone,
without an account. Some courts put a CAPTCHA on the form: those are not read, and the adapter
stops if one appears. Three pages are read:

    GET search/<court>          the notice; its "Continue" link opens the form (session cookie)
    GET records/<court>?...     cases filed on a day, of the case types asked for; one row per
                                matching party, so a case is opened once, by its number; 250
                                rows a page, and a busier day's other pages are &page=2...
    GET record/<court>/<token>  one case: each party's name, address and how the judgment went
                                for them ("J-FOR", "AGAINST", "DISMISSED"), the judgment's date
                                and amount, interest and the date it was satisfied
    GET docket/<court>/<token>  its docket entries by day, read only for a case with a judgment

Two kinds of court (config `kind`):

* trial (municipal and county courts): a judgment is the case page's own judgment date and
  amount. That page prints whole dollars; when a docket line about the judgment gives an amount
  within a dollar of it, the docket's cents are used. A judgment without money (possession only,
  dismissed) is counted, not kept. When a page shows 0 for the amount, the amount is taken from
  the docket if its judgment lines name exactly one (data_issue 'judgment_amount_from_docket').
  A court that prints no outcome per party (Rocky River) has its defendants read as the debtors
  and its plaintiffs as the creditors (data_issue 'judgment_sides_assumed').
  A money judgment whose printed outcomes do not say who owes is not kept (data_issue
  'judgment_sides_unread', with the outcomes).
* liens (Courts of Common Pleas, case type JL): each case is one certificate of judgment filed
  with the clerk, which makes the judgment a lien on the debtor's land in the county (Ohio
  R.C. 2329.02). In Sandusky County the certificate's docket entry states the judgment's date,
  amount, rate and costs in the clerk's fixed wording ("CERTIFICATE OF JUDGMENT FILED FROM
  ... JUDGMENT RENDERED ON 1/2/20 IN THE AMOUNT OF $1,234.50 WITH 5% INTEREST ... COSTS"),
  and state tax liens as "TAX TYPE: SALES TAX ... AMOUNT: $1,234.50" (the tax is kept as the
  case's nature; a "RENEWAL OF" an earlier one is filed as a renewal). In
  Crawford County the entry states only the filing fee; the page's claim amount is the
  certificate's (data_issue 'judgment_amount_from_claim') and its judgment date is used. A
  certificate with neither is kept without an amount (data_issue 'judgment_amount_unread').
  Its release is a satisfied event.

Not read or not kept (data minimization): criminal, traffic, parking, domestic relations and
probate cases are never asked for; birth dates, attorneys, costs and payments are not kept; of
the docket only the lines about a judgment, with the day, and without tax account numbers.
Child support and court-cost creditors (config `excluded_creditors`) are counted, not kept.

A case whose page fails in two sessions is skipped and flagged (data_issue
'case_page_unavailable'); a day with several such cases stops the load.

Partitions: one per day the cases opened. A judgment entered later on a case opened earlier
appears when that day is fetched again (a refresh), not before.
"""

from __future__ import annotations

import html
import http.cookiejar
import json
import re
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import urlencode, urljoin

import yaml

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient, Response
from equity.adapters.odyssey_public_access import SessionTransport
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import normalized_address, parse_city_state_zip
from equity.config import CONFIG_DIR, source_params
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

COURTS_DIR = CONFIG_DIR / "courts_state"
PLATFORM = "caselook_courts"
KINDS = ("trial", "liens")
PER_PAGE = 250
MAX_BROKEN = 2  # case pages a day may lack; more means the site is at fault
# Records a day may list that the site itself says "could not be found", in two sessions, with no
# proof that the site works. Cambridge Municipal Court has lost its small claims of several days
# (2020-11-24, 2021-05-20, 2021-12-29). Any number is flagged when another case opens: one of the
# same day, or one of the WITNESS_DAYS before it.
MAX_GONE = 5
WITNESS_DAYS = 14
# Waits before a new session: at once, then through a short outage of the site.
SESSION_WAITS_S = (0.0, 60.0, 300.0, 900.0)

_TAG = re.compile(r"(?s)<(script|style).*?</\1>|<[^>]+>")
_BREAK = re.compile(r"(?i)\s*<br\s*/?>\s*")
_CHALLENGE = re.compile(r"(?i)recaptcha|hcaptcha|turnstile|just a moment")
_ACCEPT = re.compile(r'href="([^"]+[?&]accept=[^"]+)"')
_FORM = re.compile(r'(?s)<form[^>]*id="searchForm".*?</form>')
INPUT = re.compile(r"(?s)<input\b.*?>")
ATTR = re.compile(r'([\w-]+)="([^"]*)"')
_MATCHES = re.compile(r"(\d+)\s+Match(?:es)?\s+Found", re.IGNORECASE)
_HIT = re.compile(
    r'(?s)<span class="badge badge-dark">\d+</span>(.*?)</h4>.*?href="([^"]+/record/[^"]+)"'
)
_GONE = re.compile(r"(?i)case information could not be found")
_DOCKET = re.compile(r'href="([^"]+/docket/[^"]+)"')
_PAIR = re.compile(r"(?s)<label[^>]*>(.*?)</label>(.*?)(?=<br|<label|</div>|</td>)")
SIDE = re.compile(r"^([A-Za-z][A-Za-z -]*?) \d+:$")
_TITLE = re.compile(r"(?s)Case Information(.*?)</h4>")
_GROUP = re.compile(r"(?s)<h4[^>]*>\s*(\d{1,2}/\d{1,2}/\d{4})\s*</h4>(.*?)(?=<h4|\Z)")
_LINE = re.compile(r"(?s)<tr[^>]*>(.*?)</tr>")

# The clerks' docket text is cut at a fixed width, inside numbers too: "$1,23<br>4.50".
CUT_NUMBER = re.compile(r"(?<=[\d.,/$])\s*<br\s*/?>\s*(?=[\d.,/])", re.IGNORECASE)
ABOUT = re.compile(r"JUDGE?MENT|SATISF|RELEASE|VACAT", re.IGNORECASE)
_MONEY = r"\$\s*([\d,]+(?:\s?\.\s?\d\s?\d)?)"
_JUDGED = re.compile(
    r"JUDGE?MENT\b(?:(?!\$|RECEIPT).)*?(?:(?:AMOUNT|SUM)\s+OF|\bFOR)\s+" + _MONEY, re.IGNORECASE
)
_ASKED = re.compile(r"MOTION|GARNISH|RETURNED", re.IGNORECASE)  # not the judgment itself
# Certificates of judgment are read with every space taken out: the clerk's text is cut inside
# words as well ("T AX TYPE", "IN COME TAX").
_SQUEEZED = r"\$([\d,]+(?:\.\d\d)?)"
_CERTIFIED = re.compile(r"RENDERED(?:(?!\$|RECEIPT).)*?(?<!COSTS)(?<!FEE)OF" + _SQUEEZED)
_STATE_TAX = re.compile(r"TAXTYPE:(.+?)(?:SERIAL)?NO\.?:.*?AMOUNT:" + _SQUEEZED)
_RENDERED = re.compile(r"RENDERED(?:ON)?(\d{1,2}/\d{1,2}/(?:\d{4}|\d{2}))(?!\d)")
_RATE = re.compile(r"WITH(\d{1,2}(?:\.\d+)?)%INTEREST|INTERESTATTHERATEOF(\d{1,2}(?:\.\d+)?)%")
_COSTS = re.compile(
    r"(?:WITH|PLUS|AND)" + _SQUEEZED + r"(?:IN)?(?:COURT)?COSTS|COURTCOSTSOF" + _SQUEEZED
)
_RENEWAL = re.compile(r"^RENEWALOF\S|JUDGE?MENTREFILEDFROM")
_TAX_TYPES = {
    "PERSONALINCOMETAX": "PERSONAL INCOME TAX",
    "PERSONALSCHOOLDISTRICTTAX": "PERSONAL SCHOOL DISTRICT TAX",
    "SALESTAX": "SALES TAX",
}
LONG_NUMBER = re.compile(r"\b[A-Z]?\d{8,}\b", re.IGNORECASE)  # tax serial and account numbers
# Sandusky County's clerk enters a release as "AND SATISFACTION OF LIEN FILED."
_LIEN_RELEASED = re.compile(
    r"^(?:RELEASE\s+)?(?:(?:AND|&)\s+)?SATISFACTION\s+OF\s+(?:JUDGE?MENT\s+)?LIEN\b.*\bFILED"
    r"|^RELEASE\s+OF\s+(?:JUDGE?MENT\s+)?LIEN\b.*\bFILED", re.IGNORECASE,
)  # fmt: skip
_AGAINST = re.compile(r"AGAINST|DEFAULT", re.IGNORECASE)
ENDED = re.compile(r"DISMIS|VACAT|TRANSF|WITHDR", re.IGNORECASE)
_FOR = re.compile(r"\bFOR\b", re.IGNORECASE)
_DATE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})$")
_WORD = re.compile(r"[A-Za-z][A-Za-z']*")
# Words a recorded docket line keeps in a fixture; any other word becomes TEST.
_PLAIN = re.compile(
    r"(?:a|against|amount|and|annum|as|at|by|certificate|clerk|common|consent|cost|costs|"
    r"county|court|default|entry|fee|fees|filed|for|from|in|interest|judgement|judgment|lien|"
    r"magistrate|motion|municipal|number|of|on|or|ordinary|paid|per|plaintiff|plus|pleas|rate|"
    r"release|rendered|satisfaction|satisfied|sum|the|to|vacated|with|case|no|"
    r"defendants?)", re.IGNORECASE,
)  # fmt: skip


class SessionLost(RuntimeError):
    """The site answered with a page other than the one asked for."""


class RecordGone(SessionLost):
    """The site says it has no record behind a case it lists."""


@dataclass(frozen=True)
class CaseLookConfig:
    source_id: str
    name: str
    fips: str
    base_url: str
    court: str  # the site's own number for the court
    kind: str
    court_level: str
    case_types: tuple[str, ...]  # case type codes asked for
    first_day: date
    index_lag_days: int
    excluded_creditors: tuple[re.Pattern[str], ...]
    terms: Mapping[str, Any]

    @property
    def case_prefix(self) -> str:
        return self.source_id.rsplit(".", 1)[0]


def load_config(path: Path) -> CaseLookConfig:
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    if d["kind"] not in KINDS:
        raise ValueError(f"{path.name}: kind must be one of {KINDS}")
    return CaseLookConfig(
        source_id=str(d["source_id"]), name=str(d["name"]), fips=str(d["county_fips"]),
        base_url=str(d["base_url"]), court=str(d["court"]), kind=str(d["kind"]),
        court_level=str(d["court_level"]), case_types=tuple(map(str, d["case_types"])),
        first_day=date.fromisoformat(str(d["first_day"])), index_lag_days=int(d["index_lag_days"]),
        excluded_creditors=tuple(re.compile(x, re.IGNORECASE) for x in d["excluded_creditors"]),
        terms=d["terms"],
    )  # fmt: skip


def config_paths(directory: Path = COURTS_DIR, platform: str = PLATFORM) -> list[Path]:
    return [
        p for p in sorted(directory.glob("*.yaml"))
        if yaml.safe_load(p.read_text(encoding="utf-8")).get("platform") == platform
    ]  # fmt: skip


# -- fields ---------------------------------------------------------------------------------
def text(fragment: Any) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", str(fragment or ""))).split())


def day_of(value: str) -> date | None:
    """'02/04/2025' or '2/4/25' -> date(2025, 2, 4); anything else -> None."""
    m = _DATE.match(value.strip())
    if m is None:
        return None
    month, day, year = map(int, m.groups())
    try:
        return date(year + 2000 if year < 100 else year, month, day)
    except ValueError:
        return None


def money(value: str) -> Decimal | None:
    """'$1,234.50' -> 1234.50; blank or not a number -> None."""
    try:
        d = Decimal(re.sub(r"[\s$,]", "", value)).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None
    return d if d.is_finite() and d >= 0 else None


def percent(value: str) -> Decimal | None:
    """'8.000' -> 0.08 (the schema's rate is a fraction)."""
    d = money(value) if value else None
    if d is None or not 0 < d < 100:
        return None
    return (Decimal(value.strip()) / 100).quantize(Decimal("0.000001"))


def case_page(page: str) -> dict[str, Any]:
    """What is kept of a case page."""
    title = _TITLE.search(page)
    if title is None:
        if _GONE.search(page):
            raise RecordGone("the site has no record of a case it lists")
        raise SessionLost("not a case page")
    parties: list[dict[str, str]] = []
    fields: dict[str, str] = {}
    for raw_label, raw in _PAIR.findall(page[title.end() :]):
        label, value = text(raw_label), text(raw)
        side = SIDE.match(label)
        if side is not None:
            parties.append({"side": side.group(1), "name": value, "address": "", "city": "",
                            "outcome": ""})  # fmt: skip
        elif label == "Address:" and parties:
            parties[-1]["address"] = value
        elif label.startswith("City/") and parties:
            parties[-1]["city"] = value
        elif label == "Judgment:" and parties and "File Date:" not in fields:
            parties[-1]["outcome"] = value
        else:
            fields.setdefault(label, value)
    return {
        "number": text(title.group(1)).strip(" -").rsplit(" - ", 1)[0].strip(),
        "filed": fields.get("File Date:", ""), "judged": fields.get("Judgment Date:", ""),
        "amount": fields.get("Judgment Amount:", ""), "satisfied": fields.get("Satisfy Date:", ""),
        "claimed": fields.get("Claim Amount:", ""),
        "rate": fields.get("Interest Rate:", ""), "cause": fields.get("Cause of Action:", ""),
        "parties": parties,
    }  # fmt: skip


def docket_lines(page: str) -> list[dict[str, str]]:
    """The docket's entries about a judgment, with the day they were made."""
    out = []
    for day, block in _GROUP.findall(page):
        for row in _LINE.findall(block):
            line = text(_BREAK.sub(" ", CUT_NUMBER.sub("", row)))
            if ABOUT.search(line):
                out.append({"day": day, "text": LONG_NUMBER.sub("#", line)})
    return out


def entry_method(outcomes: list[str]) -> str:
    """How the judgment came about, when a party's outcome code says so."""
    for word, method in (("DEFAULT", "default"), ("CONSENT", "consent"), ("AGREE", "agreed")):
        if any(word in x for x in outcomes):
            return method
    return "unknown"


def judged_amounts(lines: list[dict[str, str]]) -> list[Decimal]:
    """The distinct amounts the docket's judgment entries state, in order."""
    found = (
        money(a) for x in lines if not _ASKED.search(x["text"]) for a in _JUDGED.findall(x["text"])
    )
    return list(dict.fromkeys(a for a in found if a))


def certificate(lines: list[dict[str, str]]) -> dict[str, Any]:
    """What the docket entry of a certificate of judgment states."""
    out: dict[str, Any] = {"amount": None, "rendered": None, "rate": None, "costs": None,
                           "tax": None, "kind": "certificate"}  # fmt: skip
    for line in lines:
        entry = "".join(line["text"].split()).upper()
        if _RENEWAL.search(entry):
            out["kind"] = "renewal"
        tax, judged = _STATE_TAX.search(entry), _CERTIFIED.search(entry)
        if tax is None and judged is None:
            continue
        if tax is not None:
            named = _TAX_TYPES.get(tax.group(1))
            out |= {"amount": money(tax.group(2)),
                    "tax": f"STATE TAX: {named}" if named else "STATE TAX"}  # fmt: skip
            break
        assert judged is not None
        said, rate, costs = _RENDERED.search(entry), _RATE.search(entry), _COSTS.search(entry)
        out |= {
            "amount": money(judged.group(1)), "rendered": day_of(said.group(1)) if said else None,
            "rate": percent(rate.group(1) or rate.group(2)) if rate else None,
            "costs": money(costs.group(1) or costs.group(2)) if costs else None,
        }  # fmt: skip
        break
    return out


class CaseLook(Adapter):
    """Base class; adapter_for() makes one subclass per court config."""

    source_id: ClassVar[str] = "caselook_courts.base"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    # scrub_fixture() also replaces the city and every docket word that is not a plain court word.
    pii_fields: ClassVar[tuple[str, ...]] = ("name", "address")
    config: ClassVar[CaseLookConfig]
    max_rows: ClassVar[int | None] = None  # rows a day's list can show; None: all
    plain_words: ClassVar[re.Pattern[str]] = _PLAIN  # kept in a fixture's docket lines

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.cookies: http.cookiejar.CookieJar | None = None  # None: a test's own transport
        self.transport: SessionTransport | None = None
        if client is None:
            transport = self.transport = SessionTransport()
            self.cookies = transport.jar
            client = PoliteClient(
                min_interval_s=float(source_params(self.source_id)["min_interval_s"]),
                timeout_s=90.0, transport=transport.get, post_transport=transport.post,
            )  # fmt: skip
        self.client = client
        self._form: list[tuple[str, str]] | None = None
        self._where: dict[str, tuple[int, str]] = {}  # case link -> its result page, its number
        self._shown = 0  # the result page the site showed last, and the case links on it
        self._links: dict[str, str] = {}
        self._pages: dict[int, str] = {}  # result page -> its address
        self._lists: set[tuple[str, ...]] = set()  # the case numbers of each page of the day

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id, "kind": "court", "jurisdiction": self.config.fips,
            "access_method": self.access_method, "base_url": self.config.base_url,
            "terms_url": t["url"], "terms_summary": t["summary"],
            "terms_checked_on": t["checked_on"], "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }  # fmt: skip

    # -- fetching ---------------------------------------------------------------------------
    def partitions(self) -> Iterator[dict[str, str]]:
        """One partition per day cases opened, newest first."""
        day = self.client.now().astimezone(UTC).date() - timedelta(days=self.config.index_lag_days)
        while day >= self.config.first_day:
            yield {"day": day.isoformat()}
            day -= timedelta(days=1)

    def _get(self, url: str) -> str:
        return self._page(self.client.get(html.unescape(url)))

    def _page(self, r: Response) -> str:
        page = r.content.decode("utf-8", "replace")
        if _CHALLENGE.search(page):
            raise RuntimeError(f"{self.source_id}: the site now shows a CAPTCHA; stop")
        if r.status != 200:
            raise SessionLost(f"HTTP {r.status}")
        return page

    def _open(self) -> list[tuple[str, str]]:
        """Past the notice to the search form: the fields a search sends, without a date."""
        page = self._get(urljoin(self.config.base_url, f"search/{self.config.court}"))
        if accept := _ACCEPT.search(page):
            page = self._get(accept.group(1))
        form = _FORM.search(page)
        if form is None:
            raise SessionLost("no search form")
        fields, types = [], []
        for tag in INPUT.findall(form.group(0)):
            a = {k: html.unescape(v) for k, v in ATTR.findall(tag)}
            if a.get("name") == "caseTypes[]":
                codes = json.loads(a["value"])
                if set(codes) & set(self.config.case_types):
                    types.append(("caseTypes[]", a["value"]))
            elif a.get("type") in ("text", "date", "hidden") and a.get("name"):
                fields.append((a["name"], a.get("value", "")))
        if not types or "fileDate" not in dict(fields):
            raise RuntimeError(f"{self.source_id}: the search form has changed")
        return [*fields, *types, ("perPage", str(PER_PAGE))]

    def day_cases(self, day: date) -> tuple[int, dict[str, str]]:
        """(rows found, case number -> record link) for the cases opened on a day."""
        if self._form is None:
            self._form = self._open()
        query = [(k, day.isoformat() if k == "fileDate" else v) for k, v in self._form]
        url = urljoin(self.config.base_url, f"records/{self.config.court}?{urlencode(query)}")
        cases: dict[str, str] = {}
        self._where, self._pages, self._lists = {}, {}, set()
        total, n, hits = None, 0, 0
        while total is None or hits < total:
            n += 1
            self._pages[n] = url if n == 1 else f"{url}&page={n}"
            page = self._get(self._pages[n])
            said = _MATCHES.search(text(page))
            if said is None:
                raise SessionLost("not a result page")
            if total is not None and int(said.group(1)) != total:
                raise SessionLost(f"the count of {day} changed while paging")
            total = int(said.group(1))
            more = self._shows(n, page, cases)
            hits += more
            if more < PER_PAGE:
                break
        if hits != total:
            raise RuntimeError(f"{self.source_id}: {hits} rows read of {total} on {day}")
        return total, cases

    def _hits(self, page: str) -> list[tuple[str, str]]:
        """(case number, link) of each row of a result page."""
        return [(text(number), link) for number, link in _HIT.findall(page)]

    def _shows(self, n: int, page: str, cases: dict[str, str] | None = None) -> int:
        """Take `page` as result page n, the one the site now shows; add its new cases to
        `cases`. Returns how many rows it has. A page the day already gave is no new one: the site
        did not take the page number."""
        found = self._hits(page)
        if cases is not None:
            numbers = tuple(number for number, _ in found)
            if numbers in self._lists:
                raise SessionLost(f"result page {n} repeats an earlier one")
            self._lists.add(numbers)
        self._shown, self._links = n, {}
        for number, link in found:
            self._links.setdefault(number, link)
            if cases is not None and number not in cases:
                cases[number] = link
                self._where[link] = (n, number)
        return len(found)

    def _live(self, link: str) -> str:
        """The link that opens this case now. A case's link works only while the result page it
        was on is the last one shown (Sandusky and Butler, 2026-12-28): that page is shown
        again, with new links, when another one was shown since."""
        n, number = self._where.get(link, (self._shown, ""))
        if n != self._shown:
            if n not in self._pages:
                raise SessionLost(f"no address of result page {n}")
            self._shows(n, self._get(self._pages[n]))
        if number and number not in self._links:
            raise SessionLost("a case is no longer on its result page")
        return self._links[number] if number else link

    def opens_near(self, day: date) -> bool:
        """Whether the site opens a case filed in the days before (at most two tried a day)."""
        for back in range(1, WITNESS_DAYS + 1):
            _, links = self.day_cases(day - timedelta(days=back))
            for number in [n for n in sorted(links) if self.wanted(n)][:2]:
                try:
                    self.read_case(number, links[number])
                except RecordGone:
                    continue
                return True
        return False

    def wanted(self, number: str) -> bool:
        code = re.match(r"[A-Z]+", number)
        return code is not None and code.group(0) in self.config.case_types

    def case_type(self, number: str) -> str:
        return number.split(" ", 1)[0]

    def read_case(self, number: str, link: str) -> dict[str, Any]:
        return self.case(link)

    def case(self, link: str) -> dict[str, Any]:
        page = self._get(self._live(link))
        found = case_page(page)
        found["docket"] = []
        if self.config.kind == "liens" or found["judged"]:
            docket = _DOCKET.search(page)
            if docket is None:
                raise SessionLost("a case page without its docket link")
            found["docket"] = docket_lines(self._get(docket.group(1)))
        return found

    def excluded(self, case: Mapping[str, Any]) -> bool:
        creditors = [p["name"] for p in case["parties"] if p["side"].startswith("Plaintiff")]
        return any(rx.search(clean(n)) for rx in self.config.excluded_creditors for n in creditors)

    def _day(self, day: date, limit: int, read: dict[str, Any], failed: Counter[str]) -> Any:
        """The day's cases; `read` and `failed` carry over when a lost session starts it again."""
        total, links = self.day_cases(day)
        kept: list[dict[str, Any]] = []
        left_out = {"no_judgment": 0, "creditor": 0}
        broken: list[str] = []
        gone: list[str] = []
        again = False
        numbers = [n for n in sorted(links) if self.wanted(n)]
        numbers.sort(key=lambda n: self._where.get(links[n], (0, ""))[0])  # one page at a time
        for number in numbers:
            if limit and len(kept) >= limit:
                break
            if number not in read:
                try:
                    read[number] = self.read_case(number, links[number])
                except RecordGone:
                    failed[number] += 1
                    again = again or failed[number] < 2  # a new session tells, once for all of them
                    gone.append(number)
                    continue
                except SessionLost:
                    failed[number] += 1
                    if failed[number] < 2:
                        raise  # a lost session, or this page: a new session tells
                    broken.append(number)
                    if len(broken) > MAX_BROKEN:
                        raise
                    continue
            case = read[number]
            if self.config.kind == "trial" and not case["judged"]:
                left_out["no_judgment"] += 1
            elif self.excluded(case):
                left_out["creditor"] += 1
            else:
                kept.append(case)
        if len(gone) > MAX_GONE and not read and not self.opens_near(day):
            raise RecordGone(f"the site has no record of a case it lists, {len(gone)} times")
        if again:
            raise SessionLost(f"no record of {len(gone)} listed cases")
        listed = total if self.max_rows is None else min(total, self.max_rows)
        return {"day": day.isoformat(), "total": total, "listed": listed,
                "cases_opened": len(numbers), "left_out": left_out, "broken": sorted(broken + gone),
                "cases": kept}  # fmt: skip

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (cases opened that day); limit (fixtures: the first N kept cases)."""
        day = date.fromisoformat(request.params["day"])
        read: dict[str, Any] = {}
        failed: Counter[str] = Counter()
        for wait in (*SESSION_WAITS_S, None):
            try:
                body = self._day(day, int(request.params.get("limit") or 0), read, failed)
                break
            except SessionLost as exc:
                self._form = None  # links belong to a session: list the day again in a new one
                if wait is None:
                    raise RuntimeError(f"{self.source_id}: {day}: {exc}") from exc
                self.client.sleep(wait)
        url = urljoin(self.config.base_url, f"records/{self.config.court}?fileDate={day}")
        return Fetched(self.source_id, url, self.client.now(), 200, canonical_json(body),
                       "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.record import pseudonym

        def word(m: re.Match[str]) -> str:
            return m.group(0) if cls.plain_words.fullmatch(m.group(0)) else "TEST"

        data = json.loads(content)
        for case in data["cases"]:
            for p in case["parties"]:
                p["name"] = pseudonym("name", p["name"]) if p["name"] else ""
                p["address"] = pseudonym("ADDRESS", p["address"]) if p["address"] else ""
                p["city"] = "TESTVILLE, OH 43999" if p["city"] else ""
            for line in case["docket"]:
                line["text"] = _WORD.sub(word, line["text"])
        return canonical_json(data)

    def health(self) -> HealthReport:
        try:
            total, cases = self.day_cases(date(2024, 3, 5))
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        return HealthReport(self.source_id, True, self.client.now(),
                            f"{total} rows, {len(cases)} cases opened 2024-03-05")  # fmt: skip

    # -- normalizing ------------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        if data["listed"] != data["total"]:
            day = {k: data[k] for k in ("day", "listed", "total")}
            ctx = RecordContext(fetched, self.config.fips, f"day-{data['day']}", "caselook_day",
                                day)  # fmt: skip
            yield ctx.source_record()
            yield ctx.fact("data_issue", issue_code="search_capped", target_table="judgment",
                           detail=day)  # fmt: skip
        for number in data.get("broken", []):
            broken = {"case": number, "day": data["day"]}
            ctx = RecordContext(fetched, self.config.fips, number, "caselook_case", broken)
            yield ctx.source_record()
            yield ctx.fact("data_issue", issue_code="case_page_unavailable",
                           target_table="judgment", detail=broken)  # fmt: skip
        for case in data["cases"]:
            ctx = RecordContext(fetched, self.config.fips, case["number"], "caselook_case", case)
            if self.config.kind == "liens":
                yield from self._certificate(ctx, case)
            else:
                yield from self._trial(ctx, case)

    def sides(self, case: Mapping[str, Any]) -> tuple[list[Any], list[Any], bool]:
        """(debtors, creditors, assumed) from each party's printed outcome.

        A side the page leaves blank, or gives a code that says neither ("IJ-OTHER"), is read
        from the other: Portsmouth prints only "JUDGMENT", for the defendant. `assumed` is True
        when nothing printed says who owes (nothing at all, or one code for both sides, as an
        agreed judgment has), and the defendants stand for the debtors.
        """
        parties = [p for p in case["parties"] if clean(p["name"])]

        def across(from_: list[Any]) -> list[Any]:
            sides = {p["side"].split()[0] for p in from_}
            return [
                p for p in parties if p["side"].split()[0] not in sides
                and not ENDED.search(p["outcome"]) and not _FOR.search(p["outcome"])
            ]  # fmt: skip

        debtors = [p for p in parties if _AGAINST.search(p["outcome"])]
        creditors = [p for p in parties if p not in debtors and _FOR.search(p["outcome"])]
        plain = [p for p in parties if p["outcome"].upper() == "JUDGMENT"]
        if not debtors and not creditors and all(p["side"].startswith("Defendant") for p in plain):
            debtors = plain
        if debtors:
            return debtors, creditors or across(debtors), False
        if creditors:
            return across(creditors), creditors, True
        # Nothing printed, or one code for both sides ("J-BOTH", "CONSENT", "OTHER").
        live = [p for p in parties if not ENDED.search(p["outcome"])]
        return ([p for p in live if p["side"].startswith("Defendant")],
                [p for p in live if p["side"].startswith("Plaintiff")], True)  # fmt: skip

    def _trial(self, ctx: RecordContext, case: Mapping[str, Any]) -> Iterator[NormalizedRow]:
        yield ctx.source_record()
        debtors, creditors, assumed = self.sides(case)
        shown, stated = money(case["amount"]), judged_amounts(case["docket"])
        amount = shown
        if shown:
            amount = next((a for a in stated if abs(a - shown) < 1), shown)
        elif len(stated) == 1 and debtors and not assumed:
            amount = stated[0]
        entered = day_of(case["judged"])
        if not amount or entered is None:
            return  # dismissed, or possession only
        outcomes = sorted({p["outcome"] for p in case["parties"] if p["outcome"]})
        if not debtors:
            if not all(ENDED.search(x) for x in outcomes):
                yield ctx.fact(
                    "data_issue", issue_code="judgment_sides_unread", target_table="judgment",
                    detail={"case": case["number"], "outcomes": outcomes},
                )  # fmt: skip
            return
        jid = f"{self.case_uid(case)}:J1"
        yield from self._case(ctx, case, debtors, creditors, jid)
        yield from self._money(ctx, case, jid, entered, amount, None, percent(case["rate"]))
        small = case["number"].startswith("CVI")
        how = entry_method([p["outcome"].upper() for p in case["parties"]])
        yield self._detail(ctx, jid, "small_claims" if small else self.config.court_level, how)
        if assumed:
            yield ctx.fact(
                "data_issue", issue_code="judgment_sides_assumed",
                target_table="judgment_obligor",
                detail={"judgment_uid": jid, "outcomes": outcomes},
            )  # fmt: skip
        if not shown:
            yield ctx.fact("data_issue", issue_code="judgment_amount_from_docket",
                           target_table="judgment", detail={"judgment_uid": jid})  # fmt: skip
        if done := day_of(case["satisfied"]):
            yield ctx.fact("judgment_event", judgment_uid=jid, event="satisfied",
                           event_date=done, amount=None)  # fmt: skip

    def _certificate(self, ctx: RecordContext, case: Mapping[str, Any]) -> Iterator[NormalizedRow]:
        yield ctx.source_record()
        filed = day_of(case["filed"])
        if filed is None:
            yield ctx.fact("data_issue", issue_code="judgment_date_missing",
                           target_table="judgment", detail={"case": case["number"]})  # fmt: skip
            return
        parties = [p for p in case["parties"] if clean(p["name"])]
        debtors = [p for p in parties if p["side"].startswith("Defendant")]
        creditors = [p for p in parties if p["side"].startswith("Plaintiff")]
        found = certificate(case["docket"])
        claimed = money(case["claimed"])
        amount, from_claim = found["amount"], not found["amount"] and bool(claimed)
        amount = amount or claimed or None
        rendered = found["rendered"] or day_of(case["judged"])
        entered = rendered if rendered is not None and rendered <= filed else filed
        jid = f"{self.case_uid(case)}:J1"
        named = {**case, "cause": found["tax"] or case["cause"]}
        yield from self._case(ctx, named, debtors, creditors, jid)
        yield from self._money(ctx, case, jid, entered, amount, found["costs"], found["rate"])
        yield self._detail(ctx, jid, self.config.court_level, "unknown")
        if amount is None or from_claim:
            code = "judgment_amount_from_claim" if from_claim else "judgment_amount_unread"
            yield ctx.fact("data_issue", issue_code=code,
                           target_table="judgment", detail={"judgment_uid": jid})  # fmt: skip
        yield ctx.fact(
            "judgment_lien_filing", judgment_uid=jid, county_fips=self.config.fips, venue="court",
            filing_kind=found["kind"], filed_on=filed, instrument_uid=None,
            index_reference=f"{self.config.name} {case['number']}",
        )  # fmt: skip
        for x in case["docket"]:
            if _LIEN_RELEASED.search(x["text"]):
                yield ctx.fact("judgment_event", judgment_uid=jid, event="satisfied",
                               event_date=day_of(x["day"]), amount=None)  # fmt: skip
                break

    def case_uid(self, case: Mapping[str, Any]) -> str:
        return f"{self.config.case_prefix}:{'-'.join(str(case['number']).split())}"

    def _case(
        self, ctx: RecordContext, case: Mapping[str, Any], debtors: list[Any],
        creditors: list[Any], jid: str,
    ) -> Iterator[NormalizedRow]:  # fmt: skip
        uid, number = self.case_uid(case), str(case["number"])
        yield ctx.fact(
            "court_case", case_uid=uid, court_id=self.config.case_prefix, case_number_raw=number,
            case_number_norm="-".join(number.split()), case_type=self.case_type(number),
            nature_of_suit=case["cause"] or None, filed_on=day_of(case["filed"]), closed_on=None,
            status=None,
        )  # fmt: skip
        seen: set[str] = set()
        for role, people in (("debtor", debtors), ("creditor", creditors)):
            for p in people:
                pid = stable_id(self.source_id, uid, role, clean(p["name"]))
                if pid in seen:
                    continue
                seen.add(pid)
                yield from self._party(ctx, uid, role, pid, p)
                if role == "debtor":
                    yield ctx.fact("judgment_obligor", judgment_uid=jid, party_id=pid,
                                   role="principal", liability="unknown",
                                   liable_amount=None)  # fmt: skip
                else:
                    yield ctx.fact(
                        "claim_holder", claim_uid=jid, claim_kind="judgment", holder_party_id=pid,
                        holder_type="original_creditor", held_from=day_of(case["judged"])
                        or day_of(case["filed"]), via="original", via_uid=None,
                        attorney_party_id=None,
                    )  # fmt: skip

    def _money(
        self, ctx: RecordContext, case: Mapping[str, Any], jid: str, entered: date,
        amount: Decimal | None, costs: Decimal | None, rate: Decimal | None,
    ) -> Iterator[NormalizedRow]:  # fmt: skip
        yield ctx.fact(
            "judgment", judgment_uid=jid, case_uid=self.case_uid(case), entered_on=entered,
            principal=amount, interest=None, costs=costs, rate=rate, judgment_type="money",
            lien_instrument_uid=None,
        )  # fmt: skip

    def _detail(self, ctx: RecordContext, jid: str, level: str, how: str) -> NormalizedRow:
        return ctx.fact(
            "judgment_detail", judgment_uid=jid, entry_method=how,
            court_level=level, service_method=None, served_on=None, defendant_appeared=None,
            defendant_represented=None, vacate_motion_on=None, vacate_result=None,
            appeal_filed_on=None, appeal_result=None,
        )  # fmt: skip

    def _party(
        self, ctx: RecordContext, uid: str, role: str, party_id: str, p: Mapping[str, str]
    ) -> Iterator[NormalizedRow]:
        addr = None
        if p["address"] or p["city"]:
            city, state, zip5 = parse_city_state_zip(p["city"])
            addr = normalized_address(p["address"] or None, city, state, zip5)
        if addr is not None:
            yield NormalizedRow("address", addr)
        nc = classify(p["name"])
        yield ctx.fact(
            "party", party_id=party_id, raw_name=p["name"], party_kind=nc.party_kind,
            org_form=nc.org_form, org_name_norm=nc.org_name_norm,
            address_id=None if addr is None else addr["address_id"],
        )  # fmt: skip
        yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)


def adapter_for(cfg: CaseLookConfig) -> type[CaseLook]:
    return type(
        "CaseLook_" + cfg.source_id.replace(".", "_"), (CaseLook,),
        {"config": cfg, "source_id": cfg.source_id, "__module__": __name__},
    )  # fmt: skip


def all_caselook_courts_adapters(directory: Path = COURTS_DIR) -> list[type[CaseLook]]:
    return [adapter_for(load_config(p)) for p in config_paths(directory)]
