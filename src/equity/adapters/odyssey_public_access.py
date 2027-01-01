"""Court judgments from county-hosted Tyler Odyssey Public Access portals: one adapter, one YAML
per portal (config/courts_state/<source_id>.yaml with `platform: odyssey_public_access`) and
one shared table of label rules (config/odyssey_public_access.yaml).

Anonymous: no login, account or CAPTCHA. A portal that asks for one is not configured, and a
page that carries a challenge raises. The landing page opens the session and lists the
locations; posting a location to Search.aspx returns the search form; that form posted back is
a civil "Date Filed" search for one day. The answer lists the cases filed that day (number,
filed date and court, case type and status), each with a CaseDetail.aspx page.

The site cuts a long answer at `result_cap` cases without saying so (it prints the cap as the
record count; checked 2026-12-22: 200 or 400 by portal). An answer that reaches the cap is
searched again court by court, and a single court that reaches it is refused.

Only cases of a configured type, or of a type naming a debt or contract, are read, and not
those whose listed status says they ended without a judgment (`skip_statuses`); the rest are
counted by type. Family, probate, criminal and protective cases are never opened.

A case page gives the parties (role, name, mailing address), DISPOSITIONS (date, name, and
sometimes "Judgment of $N", "Awarded To", "Awarded Against") and OTHER EVENTS AND HEARINGS
(date and name). Attorneys, phone numbers and free-text comments are never kept.

Rows: court_case, party (with address), case_party, judgment, judgment_detail,
judgment_obligor and judgment_event.

  - A disposition is a judgment when a judgment rule matches its name (first match wins). A
    judgment printed without an amount keeps principal empty; its type is the rule's type for a
    default or agreed judgment in a `money` case and 'other' in any case where the page does not
    say that money was awarded.
  - Where a portal codes its judgments only as events (`event_judgments: true`: the state's
    "(OCA)" reporting codes), a case with no judgment disposition gets one judgment from the
    first such event.
  - A party named in every money judgment's "Awarded Against" and in none's "Awarded To" is the
    debtor (the reverse: creditor); otherwise the party keeps plaintiff or defendant.
  - Obligors: the parties a judgment is awarded against; where it names none, the defendants of a
    default or agreed judgment (equity.adapters.obligors.AGAINST_DEFENDANTS).

A partition is one filing day, newest first, read index_lag_days after it: judgments come weeks
or months after filing, and one entered after the day is read is not seen.
"""

from __future__ import annotations

import html
import http.client
import http.cookiejar
import json
import re
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date
from functools import cache
from itertools import pairwise
from pathlib import Path
from typing import Any, ClassVar

import yaml

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient, Response, decode_body
from equity.adapters.obligors import AGAINST_DEFENDANTS, obligor_rows
from equity.adapters.recorder_platform import challenge_marker, day_partitions, money, us_date
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import normalized_address, parse_city_state_zip
from equity.config import CONFIG_DIR, source_params
from equity.matching.orgs import classify, clean
from equity.schema.enums import JUDGMENT_EVENTS, VOCABULARIES
from equity.schema.ids import stable_id

PLATFORM = "odyssey_public_access"
# Challenges of these portals beyond the shared list: Tyler's own CAPTCHA and the AWS WAF page.
PORTAL_CHALLENGES = ("LanapCaptcha", "awswaf", "gokuProps", "AwsWafIntegration")
COURTS_DIR = CONFIG_DIR / "courts_state"
RULES = CONFIG_DIR / "odyssey_public_access.yaml"
# The site answers from more than one server and now and then loses the session between two
# requests (it returns the landing page): how often one step is tried again.
# Seconds waited before each new try, so that a restarting server has time to come back.
RETRY_WAIT_S = (0, 5, 15, 45, 120)
SESSION_TRIES = len(RETRY_WAIT_S) + 1
MAX_REDIRECTS = 8
CASE_KINDS = frozenset({"money", "eviction", "tax", "foreclosure"})
JUDGMENT_TYPES = frozenset({"money", "deficiency", "default", "consent", "other"})

_COUNT = re.compile(r"Record Count:\s*(?:<[^>]+>\s*)*([\d,]+)", re.I)
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_CASE_LINK = re.compile(r'CaseDetail\.aspx\?CaseID=(\d+)"[^>]*>(?:<[^>]+>)*\s*([^<]+?)\s*<')
_FILED = re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$")
_TAG = re.compile(r"<[^>]+>")
_BR = re.compile(r"<br\s*/?>|</div>\s*<div[^>]*>", re.I)
_HIDDEN = re.compile(r'<input[^>]*type="hidden"[^>]*>', re.I)
_OPTION = re.compile(r'<option[^>]*value="([^"]*)"[^>]*>([^<]*)', re.I)
_PARTY = re.compile(
    r'id="PIr0(\d+)"[^>]*>\s*([^<]+?)\s*</th>\s*<th[^>]*id="PIr1\1"[^>]*>(.*?)</th>', re.S
)
_DISP_ROW = re.compile(r'id="RDISPDATE\d+"[^>]*>\s*([\d/]+)')
_EVENT_ROW = re.compile(r'id="RCDER\d+"[^>]*>\s*([\d/]+)(.*?)</tr>', re.S)
_CITY_LINE = re.compile(r"\b[A-Z]{2}\s+\d{5}(?:-\d{4})?$")
_BOLD = re.compile(r"<b>(.*?)</b>", re.S)
_AMOUNT = re.compile(r"Judgment of \$\s*(?:<[^>]+>\s*)*([\d,]+\.\d\d)")


@dataclass(frozen=True)
class JudgmentRule:
    pattern: re.Pattern[str]
    judgment_type: str | None  # None: the name is not a judgment
    entry_method: str


@dataclass(frozen=True)
class Rules:
    """What a disposition or event name means: the same table for every portal."""

    judgments: tuple[JudgmentRule, ...]
    event_judgments: tuple[JudgmentRule, ...]
    events: tuple[tuple[re.Pattern[str], str | None], ...]
    court_levels: tuple[tuple[re.Pattern[str], str], ...]
    skip_statuses: re.Pattern[str]
    money_types: re.Pattern[str]

    @staticmethod
    def _judgment(rules: Sequence[JudgmentRule], label: str) -> JudgmentRule | None:
        t = " ".join(label.upper().split())
        for rule in rules:
            if rule.pattern.search(t):
                return None if rule.judgment_type is None else rule
        return None

    def judgment(self, label: str) -> JudgmentRule | None:
        return self._judgment(self.judgments, label)

    def event_judgment(self, label: str) -> JudgmentRule | None:
        return self._judgment(self.event_judgments, label)

    def event(self, label: str) -> str | None:
        t = " ".join(label.upper().split())
        return next((event for pattern, event in self.events if pattern.search(t)), None)

    def court_level(self, court: str) -> str:
        t = court.upper()
        return next((lvl for pattern, lvl in self.court_levels if pattern.search(t)), "other")


@dataclass(frozen=True)
class OdysseyConfig:
    source_id: str
    base_url: str
    county: str
    county_fips: str
    uid_prefix: str
    search_id: int
    locations: tuple[str, ...]
    result_cap: int
    refused_nodes: frozenset[str]
    cut_nodes: frozenset[str]
    first_day: date | None
    index_lag_days: int
    case_types: Mapping[str, str]
    event_judgments: bool
    terms: Mapping[str, Any]


@cache
def load_rules(path: Path = RULES) -> Rules:
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    methods = VOCABULARIES[("judgment_detail", "entry_method")]
    levels = VOCABULARIES[("judgment_detail", "court_level")]

    def judgments(key: str) -> tuple[JudgmentRule, ...]:
        out = []
        for r in d[key]:
            rule = JudgmentRule(re.compile(r["match"]), r.get("type"), r.get("entry", "unknown"))
            if rule.judgment_type is not None and rule.judgment_type not in JUDGMENT_TYPES:
                raise ValueError(f"{path.name}: {key}: unknown type {rule.judgment_type}")
            if rule.entry_method not in methods:
                raise ValueError(f"{path.name}: {key}: unknown entry {rule.entry_method}")
            out.append(rule)
        return tuple(out)

    events = tuple((re.compile(r["match"]), r.get("event")) for r in d["events"])
    if bad := {e for _, e in events if e is not None} - set(JUDGMENT_EVENTS):
        raise ValueError(f"{path.name}: unknown judgment_event {sorted(bad)}")
    court_levels = tuple((re.compile(r["match"]), r["level"]) for r in d["court_levels"])
    if bad := {lvl for _, lvl in court_levels} - set(levels):
        raise ValueError(f"{path.name}: unknown court level {sorted(bad)}")
    return Rules(judgments("judgments"), judgments("event_judgments"), events, court_levels,
                 re.compile(d["skip_statuses"]), re.compile(d["money_types"]))  # fmt: skip


def load_config(path: Path) -> OdysseyConfig:
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    if d["source_id"] != path.name.removesuffix(".yaml"):
        raise ValueError(f"{path.name}: source_id must match the file name")
    case_types = {str(k): str(v) for k, v in d["case_types"].items()}
    if bad := set(case_types.values()) - CASE_KINDS:
        raise ValueError(f"{path.name}: unknown case kind {sorted(bad)}")
    first = d.get("first_day")
    return OdysseyConfig(
        source_id=d["source_id"],
        base_url=d["base_url"],
        county=d["county"],
        county_fips=str(d["county_fips"]),
        uid_prefix=d["uid_prefix"],
        search_id=int(d["search_id"]),
        locations=tuple(d["locations"]),
        result_cap=int(d["result_cap"]),
        refused_nodes=frozenset(str(n) for n in d.get("refused_nodes", ())),
        cut_nodes=frozenset(str(n) for n in d.get("cut_nodes", ())),
        first_day=date.fromisoformat(str(first)) if first else None,
        index_lag_days=int(d["index_lag_days"]),
        case_types=case_types,
        event_judgments=bool(d.get("event_judgments", False)),
        terms=dict(d["terms"]),
    )


def config_paths(directory: Path = COURTS_DIR) -> list[Path]:
    marker = f"platform: {PLATFORM}"
    return [p for p in sorted(directory.glob("*.yaml"))
            if marker in p.read_text(encoding="utf-8").splitlines()]  # fmt: skip


# -- pages --------------------------------------------------------------------------------


def text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).split())


def _lines(fragment: str) -> list[str]:
    return [t for part in _BR.split(fragment) if (t := text(part))]


def hidden_fields(page: str) -> dict[str, str]:
    out = {}
    for tag in _HIDDEN.findall(page):
        name = re.search(r'name="([^"]+)"', tag, re.I)
        value = re.search(r'value="([^"]*)"', tag, re.I)
        if name:
            out[name.group(1)] = html.unescape(value.group(1)) if value else ""
    return out


def parse_locations(page: str) -> dict[str, str]:
    """The landing page's location list: name -> NodeID (a comma list of court nodes)."""
    return {text(name): value for value, name in _OPTION.findall(page) if value and text(name)}


def parse_results(page: str) -> tuple[int | None, list[dict[str, str]]]:
    """(record count, cases): case id, number, filed date, court, type and status. The filed
    cell is the one that starts with a date and the type cell follows it (some portals add a
    citation column before them and a charge column after)."""
    m = _COUNT.search(page)
    count = int(m.group(1).replace(",", "")) if m else None
    cases: dict[str, dict[str, str]] = {}
    for row in _ROW.findall(page):
        link = _CASE_LINK.search(row)
        if link is None:
            continue
        cells = [_lines(c) for c in _CELL.findall(row)]
        at = next((i for i, c in enumerate(cells) if c and _FILED.match(c[0])), None)
        if at is None or at + 1 >= len(cells):
            continue
        filed, kind = cells[at], cells[at + 1]
        cases[link.group(1)] = {
            "case_id": link.group(1),
            "number": text(link.group(2)),
            "filed": filed[0],
            "court": filed[1] if len(filed) > 1 else "",
            "type": kind[0] if kind else "",
            "status": kind[1] if len(kind) > 1 else "",
        }
    return count, list(cases.values())


def is_case_page(page: str) -> bool:
    return "ssCaseDetail" in page


def _party_address(page: str, n: str) -> tuple[str, str]:
    """(street, "city, ST zip") from the party's address cell (header ids PIr0n and PIr1n only:
    the attorney cell also names PIc5); '' for a part it does not print."""
    gap = r"(?:\s|&#x[DdAa];)"
    m = re.search(
        rf'<td[^>]*?headers="{gap}*PIr0{n}{gap}+PIr1{n}{gap}*"[^>]*>'
        r"((?:(?!</td>).)*)</td>\s*</tr>",
        page,
        re.S,
    )
    lines = _lines(m.group(1)) if m else []
    city = lines.pop() if lines and _CITY_LINE.search(lines[-1]) else ""
    return ", ".join(lines), city


def _dispositions(page: str, start: int, end: int) -> list[dict[str, Any]]:
    out = []
    seg = page[start:end]
    starts = [m.start() for m in _DISP_ROW.finditer(seg)] + [len(seg)]
    for a, b in pairwise(starts):
        block = seg[a:b]
        when = _DISP_ROW.match(block)
        name = _BOLD.search(block)
        amount = _AMOUNT.search(block)
        to, against = [], []
        for cell in _CELL.findall(block):
            t = text(cell)
            if t.startswith("Awarded To:"):
                to.append(t.removeprefix("Awarded To:").strip())
            elif t.startswith("Awarded Against:"):
                against.append(t.removeprefix("Awarded Against:").strip())
        out.append({
            "date": when.group(1) if when else "", "label": text(name.group(1)) if name else "",
            "amount": amount.group(1) if amount else None,
            "awarded_to": [n for n in to if n], "awarded_against": [n for n in against if n],
        })  # fmt: skip
    return out


def parse_case(page: str) -> dict[str, Any]:
    """A case page: parties with addresses, dispositions and other events (date and name)."""
    parties = []
    for n, role, name in _PARTY.findall(page):
        if text(name):
            street, city = _party_address(page, n)
            parties.append({"role": text(role), "name": text(name), "address": street,
                            "city_state_zip": city})  # fmt: skip
    disp_at = page.find('id="CDisp"')
    other_at = page.find('id="COtherEventsAndHearings"')
    dispositions = []
    if disp_at >= 0:
        dispositions = _dispositions(page, disp_at, other_at if other_at > disp_at else len(page))
    events = []
    if other_at >= 0:
        for when, block in _EVENT_ROW.findall(page[other_at:]):
            name = _BOLD.search(block)
            if name:
                events.append({"date": when, "label": text(name.group(1))})
    return {"parties": parties, "dispositions": dispositions, "events": events}


def name_words(name: str) -> frozenset[str]:
    return frozenset(clean(name).split())


def names_match(party: str, awarded: Sequence[str]) -> bool:
    """The page prints a party "Last, First Middle" and an award "First Last": the same party
    when the award's words are all among the party's (two words at least, or all of them)."""
    words = name_words(party)
    for name in awarded:
        other = name_words(name)
        if other and other <= words and (len(other) >= 2 or other == words):
            return True
    return False


@dataclass
class SessionTransport:
    """GET and POST transports for PoliteClient that share one cookie jar and, as a browser
    does, one open connection per host. A portal can run on several servers that do not share
    sessions, and its load balancer keeps a connection on one of them: with a new connection
    per request most Travis County requests landed on a server that did not know the session
    (checked 2026-12-23)."""

    jar: http.cookiejar.CookieJar = field(default_factory=http.cookiejar.CookieJar)
    connections: dict[str, http.client.HTTPSConnection] = field(default_factory=dict)
    landed: str = ""  # the address of the last page, after its redirects

    def connect(self, host: str, timeout: float) -> http.client.HTTPSConnection:
        proxy = urllib.request.getproxies().get("https")
        if proxy and not urllib.request.proxy_bypass(host):
            via = urllib.parse.urlsplit(proxy)
            conn = http.client.HTTPSConnection(via.hostname or "", via.port, timeout=timeout)
            conn.set_tunnel(host, 443)
            return conn
        return http.client.HTTPSConnection(host, timeout=timeout)

    def follow(self, url: str, target: str) -> str:
        """The address a redirect leads to."""
        return urllib.parse.urljoin(url, target)

    def _send(
        self, req: urllib.request.Request, timeout: float
    ) -> tuple[http.client.HTTPResponse, bytes]:
        """One request on the host's open connection; a connection the server has closed since
        is opened again once."""
        host = req.host
        for attempt in (1, 2):
            fresh = host not in self.connections
            if fresh:
                self.connections[host] = self.connect(host, timeout)
            conn = self.connections[host]
            try:
                conn.request(req.get_method(), req.selector, req.data, dict(req.header_items()))
                resp = conn.getresponse()
                body = resp.read()
            except (http.client.HTTPException, OSError):
                conn.close()
                del self.connections[host]
                if fresh or attempt == 2:
                    raise
                continue
            if resp.will_close:
                conn.close()
                del self.connections[host]
            return resp, body
        raise AssertionError("unreachable")

    def _open(
        self, url: str, headers: Mapping[str, str], data: bytes | None, timeout: float
    ) -> tuple[int, bytes, str]:
        for _ in range(MAX_REDIRECTS):
            if not url.startswith("https://"):
                raise RuntimeError(f"not an https URL: {url}")
            sent = {**headers, "Accept-Encoding": "gzip"}
            if data is not None:
                sent["Content-Type"] = "application/x-www-form-urlencoded"
            req = urllib.request.Request(url, data=data, headers=sent)  # noqa: S310 - https only
            self.jar.add_cookie_header(req)
            resp, raw = self._send(req, timeout)
            self.jar.extract_cookies(resp, req)
            target = resp.headers.get("Location")
            if resp.status in (301, 302, 303) and target:
                url, data = self.follow(url, target), None
                continue
            if resp.status in (307, 308) and target:  # the same request, at the new address
                url = self.follow(url, target)
                continue
            body = decode_body(raw, resp.headers.get("Content-Encoding"))
            self.landed = url
            return resp.status, body, str(resp.headers.get("Content-Type", ""))
        return 302, b"", "text/html"  # sent round in circles

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        return self._open(url, headers, None, timeout)

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        return self._open(url, headers, body, timeout)


class OdysseyPublicAccess(Adapter):
    """One portal; subclasses (adapter_for) carry its config."""

    config: ClassVar[OdysseyConfig]
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = ("name", "address", "awarded_to", "awarded_against")

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.rules = load_rules()
        if client is None:
            interval = float(source_params(self.source_id)["min_interval_s"])
            transport = SessionTransport()
            client = PoliteClient(
                min_interval_s=interval,
                timeout_s=120.0,
                transport=transport.get,
                post_transport=transport.post,
            )
        self.client = client
        self._nodes: dict[str, str] = {}
        self._forms: dict[str, dict[str, str]] = {}
        # The search now shown by the session, and the one that listed each case.
        self._shown: tuple[str, str, date] | None = None
        self._listed: dict[str, tuple[str, str, date]] = {}
        # The day's courts listed only up to the cap, and those of a location at the cap that
        # the site refuses to list alone.
        self._cut: dict[str, int] = {}
        self._unasked: set[str] = set()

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
        yield from reversed(
            list(day_partitions(self.source_id, cfg.first_day, today, cfg.index_lag_days))
        )

    # -- the site -----------------------------------------------------------------------
    @property
    def _search_url(self) -> str:
        return f"{self.config.base_url}Search.aspx?ID={self.config.search_id}"

    def _page(self, url: str, resp: Response) -> str:
        body = resp.content.decode("utf-8", errors="replace")
        marker = challenge_marker(body) or next((m for m in PORTAL_CHALLENGES if m in body), None)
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

    def _open(self) -> None:
        """The landing page: starts the session and lists the locations' court nodes."""
        self._forms.clear()
        self._nodes = parse_locations(self._get(self.config.base_url + "default.aspx"))
        if missing := set(self.config.locations) - set(self._nodes):
            raise RuntimeError(f"{self.source_id}: locations not on the landing page: "
                               f"{sorted(missing)}")  # fmt: skip

    def _form(self, node: str, name: str) -> dict[str, str] | None:
        """The location's search form fields, or None when the session was lost."""
        if node not in self._forms:
            page = self._post(self._search_url, {"NodeID": node, "NodeDesc": name})
            if "DateFiledOnAfter" not in page:
                return None
            self._forms[node] = hidden_fields(page)
        return self._forms[node]

    def _lost_session(self, wait: float | None) -> None:
        self._nodes, self._shown = {}, None  # opened again by the next search
        if wait:
            self.client.sleep(wait)

    def _search(self, node: str, name: str, day: date) -> list[dict[str, str]]:
        us = day.strftime("%m/%d/%Y")
        for wait in (*RETRY_WAIT_S, None):
            if not self._nodes:
                self._open()
            form = self._form(node, name)
            if form is not None:
                page = self._post(self._search_url, {
                    **form, "NodeID": node, "NodeDesc": name, "SearchBy": "6",
                    "CaseStatusType": "0", "DateFiledOnAfter": us, "DateFiledOnBefore": us,
                    "chkCivil": "on", "chkDtRangeCivil": "on", "SortBy": "fileddate",
                    "SearchSubmit": "Search", "SearchType": "CASE", "SearchMode": "FILED",
                    "StatusType": "true", "AllStatusTypes": "true",
                })  # fmt: skip
                count, cases = parse_results(page)
                if count is not None:
                    if count != len(cases):
                        raise RuntimeError(f"{self.source_id}: {name} {day}: record count "
                                           f"{count}, {len(cases)} cases listed")  # fmt: skip
                    self._shown = (node, name, day)
                    self._listed.update((c["case_id"], self._shown) for c in cases)
                    return cases
            self._lost_session(wait)
        raise RuntimeError(f"{self.source_id}: {name} {day}: no result list after "
                           f"{SESSION_TRIES} tries")  # fmt: skip

    def search(self, location: str, day: date) -> list[dict[str, str]]:
        """Every civil case filed that day at a location; court by court when the list is cut.

        A court of cut_nodes files no case of a kind that is loaded (Denton's Probate Court, which
        took in hundreds of old files on 2023-09-05): its own list may be cut too, as long as it
        shows none."""
        cap = self.config.result_cap
        if not self._nodes:
            self._open()
        nodes = self._nodes[location]
        cases = self._search(nodes, location, day)
        if len(cases) < cap:
            return cases
        found: dict[str, dict[str, str]] = {}
        self._unasked |= self.config.refused_nodes & set(nodes.split(","))
        cut = False
        single = [n for n in nodes.split(",") if n and n not in self.config.refused_nodes]
        for node in single:
            part = self._search(node, location, day) if node != nodes else cases
            if len(part) >= cap and node in self.config.cut_nodes:
                if loaded := sum(self._kind(c["type"]) is not None for c in part):
                    raise RuntimeError(f"{self.source_id}: {location} {day}: court {node} is cut "
                                       f"at {cap} cases and lists {loaded} to load")  # fmt: skip
                self._cut[node] = len(part)
                cut = True
            elif len(part) >= cap:
                raise RuntimeError(f"{self.source_id}: {location} {day}: court {node} lists "
                                   f"{len(part)} cases, the site's cap")  # fmt: skip
            found.update((c["case_id"], c) for c in part)
        missed = [c for c in cases if c["case_id"] not in found]
        if cut:  # the two cut lists need not show the same cases
            missed = [c for c in missed if self._kind(c["type"]) is not None]
        if missed:
            raise RuntimeError(f"{self.source_id}: {location} {day}: the courts list fewer cases "
                               "than the location")  # fmt: skip
        return list(found.values())

    def _case(self, case_id: str) -> str:
        """A case page. The site opens a case only from the search that listed it: after a lost
        session, or another search, any other page of the session answers with an error (Denton,
        2026-12-23), so that search is sent again first."""
        url = f"{self.config.base_url}CaseDetail.aspx?CaseID={case_id}"
        for wait in (*RETRY_WAIT_S, None):
            if self._shown != self._listed[case_id]:
                self._search(*self._listed[case_id])
            page = self._get(url)
            if is_case_page(page):
                return page
            self._lost_session(wait)
        raise RuntimeError(f"{self.source_id}: no case page after {SESSION_TRIES} tries: {url}")

    def _kind(self, case_type: str) -> str | None:
        """The configured kind, or money for any other type that names a debt or a contract:
        clerks rename types ("... Debt - Under $250,000" became "$325,000" in Montgomery)."""
        if kind := self.config.case_types.get(case_type):
            return kind
        return "money" if self.rules.money_types.search(case_type.upper()) else None

    def _keep_event(self, label: str) -> bool:
        return self.rules.event(label) is not None or (
            self.config.event_judgments and self.rules.event_judgment(label) is not None
        )

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (YYYY-MM-DD); limit (fixtures): read at most N cases."""
        cfg = self.config
        day = date.fromisoformat(request.params["day"])
        limit = int(request.params.get("limit", 0))
        listed: dict[str, int] = {}
        skipped: Counter[str] = Counter()
        ended: Counter[str] = Counter()
        found: dict[str, dict[str, str]] = {}
        self._cut, self._unasked = {}, set()
        for location in cfg.locations:
            cases = self.search(location, day)
            listed[location] = len(cases)
            found.update((c["case_id"], c) for c in cases)
        kept: list[dict[str, Any]] = []
        for case in sorted(  # one search's cases together, so that no search is repeated
            found.values(), key=lambda c: (self._listed[c["case_id"]][0], int(c["case_id"]))
        ):
            if self._kind(case["type"]) is None:
                skipped[case["type"]] += 1  # never opened
            elif self.rules.skip_statuses.search(case["status"].upper()):
                ended[case["status"]] += 1
            elif not limit or len(kept) < limit:
                detail = parse_case(self._case(case["case_id"]))
                detail["events"] = [e for e in detail["events"] if self._keep_event(e["label"])]
                kept.append({**case, **detail})
        kept.sort(key=lambda c: int(c["case_id"]))
        body = canonical_json({
            "day": day.isoformat(), "listed": listed,
            "skipped_types": dict(sorted(skipped.items())),
            "skipped_statuses": dict(sorted(ended.items())), "kept": len(kept), "cases": kept,
            **({"cut_courts": dict(sorted(self._cut.items()))} if self._cut else {}),
            **({"unasked_courts": sorted(self._unasked)} if self._unasked else {}),
        })  # fmt: skip
        return Fetched(self.source_id, f"{self._search_url}#filed={day}", self.client.now(), 200,
                       body, "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Names and addresses become pseudonyms (an award keeps its party's pseudonym); case
        numbers and ids become test values."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for n, case in enumerate(data["cases"], 1):
            case["case_id"] = str(9000000 + n)
            case["number"] = f"TEST-{n:04d}"
            real = [p["name"] for p in case["parties"]]
            for d in case["dispositions"]:
                for key in ("awarded_to", "awarded_against"):
                    d[key] = [
                        pseudonym("name", next((r for r in real if names_match(r, [v])), v))
                        for v in d[key]
                    ]
            for p in case["parties"]:
                p["name"] = pseudonym("name", p["name"])
                if p["address"]:
                    p["address"] = pseudonym("address", p["address"])
                if p["city_state_zip"]:
                    p["city_state_zip"] = "TESTVILLE, TX 75000"
        return canonical_json(data)

    def health(self) -> HealthReport:
        try:
            self._open()
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        return HealthReport(self.source_id, True, self.client.now(), "landing page answers")

    # -- rows ---------------------------------------------------------------------------
    def _judgments(self, case: Mapping[str, Any], today: date) -> list[dict[str, Any]]:
        """The case's judgments by date: from its dispositions, or (event_judgments) from the
        first event that is a judgment code when no disposition is one."""
        kind = self._kind(case["type"])
        out: list[dict[str, Any]] = []

        def add(entry: Mapping[str, Any], rule: JudgmentRule | None) -> None:
            on = us_date(entry["date"])
            if rule is None or rule.judgment_type is None or on is None or on > today:
                return
            amount = money(entry.get("amount"))
            jtype = rule.judgment_type
            if amount is None and (jtype == "money" or kind in ("tax", "foreclosure", "eviction")):
                jtype = "other"  # the page does not say that money was awarded
            out.append({"on": on, "amount": amount, "type": jtype, "entry": rule.entry_method,
                        "to": entry.get("awarded_to") or [],
                        "against": entry.get("awarded_against") or []})  # fmt: skip

        for d in case["dispositions"]:
            add(d, self.rules.judgment(d["label"]))
        if not out and self.config.event_judgments:
            for e in case["events"]:
                add(e, self.rules.event_judgment(e["label"]))
                if out:
                    break
        # A portal can print one judgment twice (once per party): the same date, amount and
        # sides is one judgment.
        unique = {(j["on"], j["amount"], j["type"], *j["to"], "/", *j["against"]): j for j in out}
        return sorted(unique.values(), key=lambda j: j["on"])

    def _parties(
        self, ctx: RecordContext, uid: str, case: Mapping[str, Any], judgments: list[dict[str, Any]]
    ) -> Iterator[tuple[NormalizedRow, tuple[str, str, str] | None]]:
        """Each party's rows; the case_party row comes with (name, role, party_id)."""
        named = [j for j in judgments if j["amount"] is not None and (j["to"] or j["against"])]
        seen: set[str] = set()
        for p in case["parties"]:
            side = p["role"].lower()
            role = side if side in ("plaintiff", "defendant") else "other"
            lost = [names_match(p["name"], j["against"]) for j in named]
            won = [names_match(p["name"], j["to"]) for j in named]
            if lost and all(lost) and not any(won):
                role = "debtor"
            elif won and all(won) and not any(lost):
                role = "creditor"
            party_id = stable_id(self.source_id, uid, role, clean(p["name"]))
            if party_id in seen:
                continue
            seen.add(party_id)
            addr = None
            if p["address"] or p["city_state_zip"]:
                city, state, zip5 = parse_city_state_zip(p["city_state_zip"])
                addr = normalized_address(p["address"] or None, city, state, zip5)
            if addr is not None:
                yield NormalizedRow("address", addr), None
            nc = classify(p["name"])
            yield ctx.fact(
                "party", party_id=party_id, raw_name=p["name"], party_kind=nc.party_kind,
                org_form=nc.org_form, org_name_norm=nc.org_name_norm,
                address_id=None if addr is None else addr["address_id"],
            ), None  # fmt: skip
            yield (ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role),
                   (p["name"], role, party_id))  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        cfg = self.config
        today = fetched.retrieved_at.astimezone(UTC).date()
        data = json.loads(fetched.content)
        cases = data["cases"]
        if cut := {k: data[k] for k in ("cut_courts", "unasked_courts") if k in data}:
            detail = {"day": data["day"], **cut}
            ctx = RecordContext(fetched, cfg.county_fips, f"day-{data['day']}", "day", detail)
            yield ctx.source_record()
            yield ctx.fact("data_issue", issue_code="search_capped", target_table="court_case",
                           detail=detail)  # fmt: skip
        numbers = [re.sub(r"\s+", "", c["number"].upper()) for c in cases]
        used = Counter(numbers)
        for case, number in zip(cases, numbers, strict=True):
            if self._kind(case["type"]) is None or not number:
                continue
            # Two cases of one day may carry one number (Montgomery's old tax suits): the site's
            # own case id then tells them apart.
            key = number if used[number] == 1 else f"{number}-{case['case_id']}"
            uid = f"{cfg.uid_prefix}:{key}"
            ctx = RecordContext(fetched, cfg.county_fips, key, "civil_case", case)
            yield ctx.source_record()
            court = re.sub(r"[^a-z0-9]+", "_", case["court"].lower()).strip("_")
            filed = us_date(case["filed"])
            yield ctx.fact(
                "court_case", case_uid=uid,
                court_id=f"{cfg.uid_prefix}.{court}" if court else cfg.uid_prefix,
                case_number_raw=case["number"], case_number_norm=number, case_type="civil",
                nature_of_suit=case["type"],
                filed_on=filed if filed is not None and filed <= today else None,
                closed_on=None, status=case["status"] or None,
            )  # fmt: skip
            judgments = self._judgments(case, today)
            people = []
            for row, person in self._parties(ctx, uid, case, judgments):
                yield row
                if person is not None:
                    people.append(person)
            yield from self._judgment_rows(ctx, uid, case, judgments, people, today)

    def _judgment_rows(
        self, ctx: RecordContext, uid: str, case: Mapping[str, Any],
        judgments: list[dict[str, Any]], people: list[tuple[str, str, str]], today: date,
    ) -> Iterator[NormalizedRow]:  # fmt: skip
        debtors = [pid for _, role, pid in people if role == "debtor"]
        defendants = [pid for _, role, pid in people if role == "defendant"]
        entered: list[tuple[date, str]] = []
        for i, j in enumerate(judgments):
            jid = f"{uid}:{j['on'].isoformat()}:{i}"
            entered.append((j["on"], jid))
            yield ctx.fact(
                "judgment", judgment_uid=jid, case_uid=uid, entered_on=j["on"],
                principal=j["amount"], interest=None, costs=None, rate=None,
                judgment_type=j["type"], lien_instrument_uid=None,
            )  # fmt: skip
            yield ctx.fact(
                "judgment_detail", judgment_uid=jid, entry_method=j["entry"],
                court_level=self.rules.court_level(case["court"]), service_method=None,
                served_on=None, defendant_appeared=None, defendant_represented=None,
                vacate_motion_on=None, vacate_result=None, appeal_filed_on=None,
                appeal_result=None,
            )  # fmt: skip
            if j["against"]:
                owed = [pid for name, role, pid in people
                        if role == "debtor" and names_match(name, j["against"])]  # fmt: skip
            else:
                owed = (debtors or defendants) if j["type"] in AGAINST_DEFENDANTS else []
            yield from obligor_rows(ctx, jid, owed)
        done: set[tuple[str, str, date]] = set()
        for e in (*case["dispositions"], *case["events"]):
            event, when = self.rules.event(e["label"]), us_date(e["date"])
            prior = [jid for on, jid in entered if when is not None and on <= when <= today]
            if event is None or when is None or not prior or (prior[-1], event, when) in done:
                continue
            done.add((prior[-1], event, when))
            yield ctx.fact("judgment_event", judgment_uid=prior[-1], event=event, event_date=when,
                           amount=None)  # fmt: skip


def adapter_for(cfg: OdysseyConfig) -> type[OdysseyPublicAccess]:
    return type(
        "OdysseyPublicAccess_" + cfg.source_id.replace(".", "_"),
        (OdysseyPublicAccess,),
        {"config": cfg, "source_id": cfg.source_id, "__module__": __name__},
    )


def all_odyssey_public_access_adapters(
    directory: Path = COURTS_DIR,
) -> list[type[OdysseyPublicAccess]]:
    return [adapter_for(load_config(p)) for p in config_paths(directory)]
