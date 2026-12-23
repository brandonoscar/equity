"""Davidson County (Nashville, TN) Circuit Court Clerk: civil judgments from the free CaseSearch.

The clerk's public General CaseSearch (config/courts_state/tn.davidson.circuit_judgments.yaml)
opens for every visitor by itself: its first page signs the visitor in as the built-in GUEST and
shows a search form, with no account, key, CAPTCHA or fee. (The paid CaseLink subscription is a
different door and is not used.) Every step is one form post to one address, and the answer is a
small page whose script fills in the form:

    login      the two posts the first page sends for everyone
    search     party name (left blank), office Circuit, file date from and to. One row per case:
               docket number, file date, description (the case type), both sides' style names.
               Over 1,000 matches the site says so and answers with no row, so a day range that
               is too wide is split, never cut short
    case page  opened once per session, then read for one docket number at a time: the docket
               entries (date, code, text) and the numbered plaintiffs and defendants

Partitions are 14-day windows of file date, newest first. A judgment entered later on an older case
appears when that window is fetched again.

What a judgment is here. The clerk indexes each money judgment as an entry of code J: the order it
rests on, the parties it runs against by number, and the amount ("JUDGMENT AWARDED-D1   1,234.56";
"FINAL ORDER-D1.D2 1,234.56"). Entries of one day and amount are one judgment, owed by everyone
named. An entry of code JE ("AWARD JUDGMENT AGAINST D1") with no J entry that day is a judgment
with no amount. The plaintiff is the creditor of a judgment against defendants, and the defendant
of one against plaintiffs; when the day's orders name which of several ("IN FAVOR OF P2"), those.
Orders without a J or JE entry are not read as judgments.

What happened to it. EX (an execution, including a bank or wage garnishment) is an
execution_issued event on the latest earlier judgment against that party. SJ ("SATISFACTION OF
JUDGMENT - D1.D2") is a satisfied event on that judgment when it names everyone who owes it, and
data_issue 'judgment_satisfied_for_some' when it does not. JAR takes an award back ("JUDGMENT
AWARDED -1,234.56"): a vacated event on the judgment of that amount. When the case's closing is
set aside after a judgment the case is open again, which may or may not undo the judgment:
data_issue 'case_reopened_after_judgment', no event.

Left out: case types not in the config's keep list (injury, family, probate, sealed kinds, and
settlements a court approves), cases with no judgment, and counsel. No address is shown on the
page this reads. A Tennessee judgment is a lien on land only once a certified copy is recorded with
the register of deeds (Tenn. Code Ann. 25-5-101), so no judgment_lien_filing row is written.

Rows per case with a judgment: court_case, party and case_party, and per judgment: judgment,
judgment_detail, judgment_obligor, claim_holder and judgment_event.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, timedelta
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any, ClassVar

import yaml

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient, Response
from equity.adapters.recorder_platform import ChallengeError, challenge_marker
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR, source_params
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

SOURCE_ID = "tn.davidson.circuit_judgments"
CONFIG = CONFIG_DIR / "courts_state" / f"{SOURCE_ID}.yaml"
GUEST = "GUEST"  # the visitor name the site's own first page fills in for everyone
MARK = "\xfe"  # separates the changed fields a post carries
VALUE = "\xfd"  # separates the values of one column in an answer
MAIN, INQUIRY = "LVP.GUEST.MAIN", "LVP.GUEST.INQUIRY"
SEARCH_COLUMNS = {"101": "office", "102": "number", "104": "filed", "105": "type"}


@dataclass(frozen=True)
class CircuitConfig:
    county: str
    fips: str
    base_url: str
    office: str
    devpath: str
    first_day: date
    index_lag_days: int
    window_days: int
    health_day: date
    keep_types: tuple[str, ...]
    drop_types: tuple[str, ...]
    terms: Mapping[str, Any]

    def keeps(self, case_type: str) -> bool:
        k = " ".join(case_type.split()).upper()
        return any(w in k for w in self.keep_types) and not any(w in k for w in self.drop_types)


@lru_cache(maxsize=1)
def load_config(path: Path = CONFIG) -> CircuitConfig:
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    return CircuitConfig(
        county=str(d["county"]), fips=str(d["fips"]), base_url=str(d["base_url"]),
        office=str(d["office"]), devpath=str(d["devpath"]),
        first_day=date.fromisoformat(str(d["first_day"])),
        index_lag_days=int(d["index_lag_days"]), window_days=int(d["window_days"]),
        health_day=date.fromisoformat(str(d["health_day"])),
        keep_types=tuple(str(x).upper() for x in d["keep_types"]),
        drop_types=tuple(str(x).upper() for x in d["drop_types"]), terms=d["terms"],
    )  # fmt: skip


# -- reading the answers --------------------------------------------------------------------
_STRING = r'"((?:[^"\\]|\\.)*)"'
_CELL = re.compile(r'PutFormVar\("P_(10\d)_(\d+)",' + _STRING)
_COLUMN = re.compile(r'PutMvals\("([A-Z]+_\d+)",' + _STRING + r",(\d+)")
_NUMBER = re.compile(r"MainForm\.P_21\.value=" + _STRING)
_ALERT = re.compile(r"(?i)(?:\bmsg=|alert\()" + _STRING)
_STATE = re.compile(r"AuxForm\.([A-Z]+)\.value=" + _STRING)
_HIDDEN = re.compile(r'<input type="?hidden"? name="([A-Z]+)"(?: value="([^"]*)")?>')
_MOVED = re.compile(r'self\.location="(/gsapdfs/[^"]+)"')
_COOKIE = re.compile(r"SetDC\('([0-9A-F]+)'")
_ESCAPE = re.compile(r"\\(.)")
_US_DATE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")
_JUDGMENT = re.compile(r"-\s*((?:[PD]\d+[.,&\s]*)+)\s*\$?([\d,]*\.\d\d)\s*$")
_SIDES = re.compile(r"\b([PD])(\d+)\b")
_AGAINST = re.compile(r"\b(?:AGAINST|AGST|A/G)\b\.?\s*((?:[PD]\d+[.,&\s]*)+)")
_TAKEN_BACK = re.compile(r"-\s*\$?([\d,]*\.\d\d)\s*$")
_FAVOR = re.compile(r"\bFAVOR OF\s*((?:[PD]\d+[.,&\s]*)+)")
_MISSING = "Information not found"


def _within(rows: list[dict[str, str]], first: date, last: date) -> bool:
    """Every listed case has a number and a filing date inside the dates asked for."""
    days = [us_date(r.get("filed", "")) for r in rows]
    return all(d is not None and first <= d <= last for d in days) and all(
        r.get("number") for r in rows
    )


class SessionLost(RuntimeError):
    """The visitor session has ended; a new one is opened."""


def unescape(v: str) -> str:
    return " ".join(_ESCAPE.sub(r"\1", v).split())


def us_date(v: str) -> date | None:
    m = _US_DATE.fullmatch(v.strip())
    if m is None:
        return None
    try:
        return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
    except ValueError:
        return None


def alerts(page: str) -> list[str]:
    return [t for t in (a.replace("\\n", " ").strip() for a in _ALERT.findall(page)) if t]


def read_search(page: str) -> list[dict[str, str]]:
    """The result rows. The site numbers them; a gap means part of the answer is missing."""
    rows: dict[int, dict[str, str]] = {}
    for column, n, v in _CELL.findall(page):
        if column in SEARCH_COLUMNS:
            rows.setdefault(int(n), {})[SEARCH_COLUMNS[column]] = unescape(v)
    if sorted(rows) != list(range(1, len(rows) + 1)):
        raise ValueError(f"search rows are not numbered 1 to {len(rows)}")
    return [rows[n] for n in sorted(rows)]


def read_case(page: str) -> dict[str, Any]:
    """Docket entries and both sides' names, in the clerk's numbering (P1, P2; D1, D2)."""
    columns: dict[str, list[str]] = {}
    for name, v, n in _COLUMN.findall(page):
        values = v.split(VALUE)[1:]
        if len(values) < int(n):
            raise ValueError(f"column {name} has {len(values)} of {n} values")
        columns[name] = [unescape(x) for x in values[: int(n)]]
    dates, codes, texts = (columns.get(k, []) for k in ("TRN_1", "TRN_2", "TRN_3"))
    return {
        "entries": [list(e) for e in zip(dates, codes, texts, strict=True)],
        "plaintiffs": columns.get("NFO_3", []), "defendants": columns.get("NFO_8", []),
    }  # fmt: skip


# -- judgments --------------------------------------------------------------------------------
@dataclass
class Judgment:
    entered: date
    amount: Decimal | None
    debtors: list[str]  # "D1", "P2"
    creditors: list[str] = field(default_factory=list)
    entry_method: str = "unknown"

    def uid(self, case_uid: str) -> str:
        cents = "none" if self.amount is None else str(int(self.amount * 100))
        return f"{case_uid}:J{self.entered:%Y%m%d}-{cents}"


def sides(v: str) -> list[str]:
    return [a + str(int(n)) for a, n in _SIDES.findall(v)]


def entry_method(texts: Sequence[str]) -> str:
    """How the judgment came about, when the same day's orders say it."""
    t = " | ".join(texts)
    for word, method in ((r"\bDEFAULT\b", "default"), (r"\bAGREED\b", "agreed"),
                         (r"\bSUMMARY JUDGMENT\b|\bMSJ\b", "summary"),
                         (r"\bTRIAL\b|\bVERDICT\b", "trial")):  # fmt: skip
        if re.search(word, t):
            return method
    return "unknown"


ORDERS = frozenset({"J", "JE", "FO", "O", "AO"})
# A default or agreed judgment is stored as that type; any other award of an amount as money.
JUDGMENT_TYPES = {"default": "default", "agreed": "consent"}
KEPT_CODES = frozenset({"J", "JE", "JAR", "EX", "SJ"})  # stored with the case's record


@dataclass
class Docket:
    """What a case's entries say about its judgments."""

    judgments: list[Judgment] = field(default_factory=list)
    events: list[tuple[Judgment, str, date]] = field(default_factory=list)
    issues: dict[str, int] = field(default_factory=dict)  # entries not read, by reason

    def note(self, issue: str) -> None:
        self.issues[issue] = self.issues.get(issue, 0) + 1

    def owed_by(self, who: Sequence[str], by: date) -> Judgment | None:
        """The latest judgment entered by then against any of these parties."""
        found = [j for j in self.judgments if j.entered <= by and set(who) & set(j.debtors)]
        return found[-1] if found else None


def day_judgments(on: date, todays: Sequence[tuple[str, str]], docket: Docket) -> list[Judgment]:
    mine: list[Judgment] = []
    for t in (t for code, t in todays if code == "J"):
        m = _JUDGMENT.search(t)
        if m is None:
            docket.note("judgment_entry_unread")
            continue
        amount = Decimal(m.group(2).replace(",", "")) or None
        same = next((j for j in mine if j.amount == amount), None)
        if same is None:
            mine.append(same := Judgment(on, amount, []))
        same.debtors += [s for s in sides(m.group(1)) if s not in same.debtors]
    if not mine:
        named = [
            s for code, t in todays if code == "JE" for m in _AGAINST.finditer(t)
            for s in sides(m.group(1))
        ]  # fmt: skip
        if named:
            mine.append(Judgment(on, None, list(dict.fromkeys(named))))
    orders = [t for code, t in todays if code in ORDERS]
    favored = [s for t in orders for m in _FAVOR.finditer(t) for s in sides(m.group(1))]
    for j in mine:
        j.creditors = [s for s in dict.fromkeys(favored) if s not in j.debtors]
        j.entry_method = entry_method(orders)
    return mine


def read_docket(entries: Sequence[Sequence[str]]) -> Docket:
    docket = Docket()
    days: dict[date, list[tuple[str, str]]] = {}
    for on_text, code, t in entries:
        on = us_date(on_text)
        if on is not None:
            days.setdefault(on, []).append((code, t.upper()))
        elif code in ("J", "JE"):
            docket.note("judgment_date_missing")
    for on in sorted(days):
        docket.judgments += day_judgments(on, days[on], docket)
    for on in sorted(days):
        for code, t in days[on]:
            if code == "EX":
                j = docket.owed_by(sides(t.rsplit("-", 1)[-1]), on)
                if j is None:
                    docket.note("writ_without_judgment")
                else:
                    docket.events.append((j, "execution_issued", on))
            elif code == "SJ":
                who = sides(t)
                j = docket.owed_by(who, on)
                if j is None:
                    docket.note("satisfaction_without_judgment")
                elif "PARTIAL" in t or not set(j.debtors) <= set(who):
                    docket.note("judgment_satisfied_for_some")
                else:
                    docket.events.append((j, "satisfied", on))
            elif code == "JAR":
                m = _TAKEN_BACK.search(t)
                amount = Decimal(m.group(1).replace(",", "")) if m else None
                gone = [x for x in docket.judgments if x.entered <= on and x.amount == amount]
                if amount is None or not gone:
                    docket.note("award_taken_back_unmatched")
                else:
                    docket.events.append((gone[-1], "vacated", on))
            elif (code == "CLOSED" and "SET ASIDE" in t
                  and any(x.entered <= on for x in docket.judgments)):  # fmt: skip
                docket.note("case_reopened_after_judgment")
    return docket


class DavidsonCircuit(Adapter):
    source_id: ClassVar[str] = SOURCE_ID
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = load_config()
        if client is None:
            interval = float(source_params(self.source_id)["min_interval_s"])
            client = PoliteClient(min_interval_s=interval, timeout_s=120.0)
        self.client = client
        self._main: dict[str, str] | None = None
        self._case: dict[str, str] | None = None
        self._posts = 1

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id, "kind": "court", "jurisdiction": self.config.fips,
            "access_method": self.access_method, "base_url": self.config.base_url,
            "terms_url": t["url"], "terms_summary": str(t["summary"]),
            "terms_checked_on": t["checked_on"], "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }  # fmt: skip

    # -- the visitor session ----------------------------------------------------------------
    def _page(self, resp: Response, what: str) -> str:
        page = resp.content.decode("latin-1")
        marker = challenge_marker(page)
        if marker is not None:
            raise ChallengeError(f"{self.source_id}: {marker} on {what}")
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} on {what}")
        return page

    def _post(self, fields: Mapping[str, str], what: str) -> str:
        """One form post; an answer the site wrote to a temporary page is read from there."""
        body = "&".join(
            f"{k}={urllib.parse.quote(v.encode('latin-1'), safe='')}" for k, v in fields.items()
        ).encode("ascii")
        url = self.config.base_url + "/cgi-bin/webshell.asp"
        resp = self.client.post_bytes(
            url, body, {"Content-Type": "application/x-www-form-urlencoded"}
        )
        page = self._page(resp, what)
        moved = _MOVED.search(page)
        if moved is not None:
            page = self._page(self.client.get(self.config.base_url + moved.group(1)), what)
        if "not Logged in" in page or "Cannot read Process item" in page:
            raise SessionLost(f"{self.source_id}: the session ended on {what}")
        return page

    def _open(self) -> dict[str, str]:
        """Open the visitor session and its search form, as the first page does for everyone."""
        now = self.client.now()
        handle = str(int(now.timestamp() * 1000) + now.day)
        visitor = {"GATEWAY": "GATEWAY", "APPID": "clnk", "DEVPATH": self.config.devpath,
                   "OPERCODE": GUEST, "PASSWD": GUEST, "WEBIOHANDLE": handle}  # fmt: skip
        first = self._post({**visitor, "XGATEWAY": "XWTK.MFA.LOGIN", "XEVENT": "MFA",
                            "FORGOT": "false", "TRUST": ""}, "opening")  # fmt: skip
        if not first.strip().startswith("SUBMIT"):
            raise RuntimeError(f"{self.source_id}: the site no longer opens for a visitor")
        menu = self._post({**visitor, "CGISCRIPT": "webshell.asp", "FINDDEFKEY": "",
                           "XEVENT": "VERIFY", "BROWSER": "NOBLOCKTEST*", "MYPARENT": "px",
                           "WEBWORDSKEY": "SAMPLE"}, "menu")  # fmt: skip
        base = dict(_HIDDEN.findall(menu.partition('id="mmain"')[2]))
        hub = self._post({**base, "FINDDEFKEY": MAIN, "XEVENT": "STDHUB", "WINDOWNAME": "update",
                          "GATEWAY": "WIN*CLNK.MAIN"}, "search form")  # fmt: skip
        state = _COOKIE.search(hub)
        if not base or state is None:
            raise RuntimeError(f"{self.source_id}: the search form did not open")
        v = bytes.fromhex(state.group(1)).decode("latin-1").split(VALUE)
        main = {**base, "CURRPROCESS": MAIN, "FINDDEFKEY": MAIN, "PARENT": "STDHUB*update",
                "WINDOWNAME": "update", "CHANGED": "1", "CURRPANEL": "1", "NPKEYS": "0",
                "STDID": v[1], "APPID": v[2], "DEVAPPID": v[3], "DEVPATH": v[4],
                "OPERCODE": v[5], "WEBIOHANDLE": v[6], "HUBFILE": v[7],
                "WEBEVENTPATH": v[8]}  # fmt: skip
        self._post(self._read(main, v[1]), "search form")
        self._main, self._case = main, None
        return main

    def _read(self, form: Mapping[str, str], record: str) -> dict[str, str]:
        """The post a page makes to fill itself in with one record."""
        return {**form, **self._numbered(), "STDID": record, "XEVENT": "READREC", "GATEWAY": "FL",
                "CURRVAL": "1", "PREVVAL": "0", "LINENBR": "0", "NEEDRECORDS": "-1",
                "CHANGED": "0", "TARGET": "postback", "WCVARS": "", "WCVALS": ""}  # fmt: skip

    def _numbered(self) -> dict[str, str]:
        self._posts += 1
        return {"SUBMITCOUNT": str(self._posts)}

    def _search(self, first: date, last: date) -> str:
        main = self._main or self._open()
        values = {"P_23": "ALL", "P_30": self.config.office,
                  "P_26": f"{first:%m/%d/%Y}", "P_27": f"{last:%m/%d/%Y}"}  # fmt: skip
        return self._post({
            **main, **self._numbered(), "XEVENT": "POSTBACK", "CODEITEMNM": "WTKCB_20",
            "PREVVAL": "", "CURRVAL": "Search", "GATEWAY": "PB,NOLOCK,1,1", "NEEDRECORDS": "1",
            "TARGET": "postback", "WCVARS": "".join(k + MARK for k in values),
            "WCVALS": "".join(v + MARK for v in values.values()),
        }, f"search {first}")  # fmt: skip

    def _case_page(self, number: str) -> str:
        """One case. The case page is opened once per session, then read for each number."""
        main = self._main or self._open()
        if self._case is None:
            opened = self._post({
                **main, **self._numbered(), "APPID": "pubcir", "DEVAPPID": "",
                "DEVPATH": self.config.devpath.rpartition("/")[0] + "/PUB.CIRCUIT",
                "STDID": number, "XEVENT": "STDHUB", "GATEWAY": "CP*" + MAIN,
                "FINDDEFKEY": INQUIRY, "NEEDRECORDS": "0", "TARGET": "_self", "WCVARS": "",
                "WCVALS": "",
            }, "case page")  # fmt: skip
            state = dict(_STATE.findall(opened.partition("function StateVars")[2]))
            if not state:
                raise RuntimeError(f"{self.source_id}: the case page did not open")
            self._case = {**main, **state, "CURRPROCESS": INQUIRY, "FINDDEFKEY": INQUIRY}
        return self._post(self._read(self._case, number), "case")

    # -- fetching -----------------------------------------------------------------------------
    def partitions(self) -> Iterator[dict[str, str]]:
        """Windows of window_days, newest first, from index_lag_days ago back to first_day.
        They are counted from first_day, so a window's dates never move."""
        cfg = self.config
        last = self.client.now().astimezone(UTC).date() - timedelta(days=cfg.index_lag_days)
        starts = []
        day = cfg.first_day
        while day <= last:
            starts.append(day)
            day += timedelta(days=cfg.window_days)
        for start in reversed(starts):
            end = min(start + timedelta(days=cfg.window_days - 1), last)
            yield {"from": start.isoformat(), "to": end.isoformat()}

    def search(self, first: date, last: date) -> list[dict[str, str]]:
        """Every Circuit case filed first through last."""
        try:
            page = self._search(first, last)
        except SessionLost:
            self._main = None
            page = self._search(first, last)
        rows = read_search(page)
        if not _within(rows, first, last):
            # Now and then the site answers with other dates (seen twice in about 100 windows,
            # 2026-12-23; the same search was right minutes later). Asked once more in a new
            # session; a second wrong answer is an error.
            self._main = None
            page = self._search(first, last)
            rows = read_search(page)
        said = alerts(page)
        if any("exceeded" in a for a in said):
            if first == last:
                raise RuntimeError(f"{self.source_id}: {first} alone is over the site's limit")
            middle = first + (last - first) // 2
            return self.search(first, middle) + self.search(middle + timedelta(days=1), last)
        if said and not rows and not any("no " in a.lower() for a in said):
            raise RuntimeError(f"{self.source_id}: search {first} to {last}: {said[0][:80]}")
        if not _within(rows, first, last):
            raise RuntimeError(f"{self.source_id}: search {first} answered another date")
        if len({r["number"] for r in rows}) != len(rows):
            raise RuntimeError(f"{self.source_id}: search {first} repeats a case")
        return rows

    def case(self, number: str) -> dict[str, Any] | None:
        """One case's docket and parties; None when the site says it has no docket for it."""
        try:
            page = self._case_page(number)
        except SessionLost:
            self._main = None
            page = self._case_page(number)
        shown = _NUMBER.search(page)
        if shown is None:
            said = alerts(page)
            if any(_MISSING in a for a in said):
                return None
            raise RuntimeError(f"{self.source_id}: no case in the answer: {said[:1]}")
        if unescape(shown.group(1)) != number:
            raise RuntimeError(f"{self.source_id}: asked for one case, answered another")
        return read_case(page)

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: from, to (file dates); limit (fixtures: the first N cases with a judgment)."""
        first, last = (date.fromisoformat(request.params[k]) for k in ("from", "to"))
        limit = int(request.params["limit"]) if request.params.get("limit") else None
        listed = self.search(first, last)
        wanted = [r for r in listed if self.config.keeps(r["type"])]
        kept: list[dict[str, Any]] = []
        missing: list[str] = []
        read = 0
        for r in wanted:
            if limit is not None and len(kept) >= limit:
                break
            data = self.case(r["number"])
            read += 1
            if data is None:
                missing.append(r["number"])
            elif any(code in ("J", "JE") for _, code, _ in data["entries"]):
                kept.append({**r, **data})
        body = {"from": first.isoformat(), "to": last.isoformat(), "listed": len(listed),
                "read": read, "missing": missing, "cases": kept}  # fmt: skip
        url = f"{self.config.base_url}/public/?office={self.config.office}&from={first}&to={last}"
        url += f"&limit={limit}" if limit is not None else ""
        return Fetched(self.source_id, url, self.client.now(), 200, canonical_json(body),
                       "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.record import pseudonym

        data = json.loads(content)
        for c in data["cases"]:
            for side in ("plaintiffs", "defendants"):
                c[side] = [pseudonym("name", n) for n in c[side]]
            c["entries"] = [[on, code, _plain_words(code, t)] for on, code, t in c["entries"]
                            if code in ORDERS | KEPT_CODES]  # fmt: skip
        return canonical_json(data)

    def health(self) -> HealthReport:
        day = self.config.health_day
        try:
            rows = self.search(day, day)
        except (RuntimeError, OSError, ValueError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        shape = tuple(sorted(rows[0])) if rows else ()
        return HealthReport(self.source_id, bool(rows), self.client.now(),
                            f"{len(rows)} cases filed {day}", shape)  # fmt: skip

    # -- normalizing ----------------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        for c in data["cases"]:
            yield from self._case_rows(fetched, c)

    def _case_rows(self, fetched: Fetched, c: Mapping[str, Any]) -> Iterator[NormalizedRow]:
        cfg, number = self.config, str(c["number"])
        uid = f"tn.{cfg.county.lower()}.circuit:{number}"
        docket = read_docket(c["entries"])
        kept = {**c, "entries": [e for e in c["entries"] if e[1] in KEPT_CODES]}
        ctx = RecordContext(fetched, cfg.fips, number, "caselink_case", kept)
        yield ctx.source_record()
        yield ctx.fact(
            "court_case", case_uid=uid, court_id=f"tn.{cfg.county.lower()}.circuit",
            case_number_raw=number, case_number_norm=number, case_type=c["type"] or None,
            nature_of_suit=None, filed_on=us_date(c["filed"]), closed_on=None, status=None,
        )  # fmt: skip
        names = {f"{letter}{i}": n
                 for letter, side in (("P", "plaintiffs"), ("D", "defendants"))
                 for i, n in enumerate(c[side], 1) if clean(n)}  # fmt: skip
        parties = {("plaintiff" if s[0] == "P" else "defendant", s) for s in names}
        good: list[Judgment] = []
        unknown = 0
        for j in docket.judgments:
            unknown += sum(s not in names for s in j.debtors)
            j.debtors = [s for s in j.debtors if s in names]
            if not j.debtors:
                continue
            other = "D" if j.debtors[0][0] == "P" else "P"
            j.creditors = [s for s in j.creditors if s in names] or [
                s for s in names if s[0] == other]  # fmt: skip
            good.append(j)
            parties |= {("debtor", s) for s in j.debtors} | {("creditor", s) for s in j.creditors}
        written: set[tuple[str, str]] = set()
        for role, s in sorted(parties):
            pid = self._party_id(uid, role, names[s])
            if (role, pid) in written:
                continue
            written.add((role, pid))
            nc = classify(names[s])
            yield ctx.fact(
                "party", party_id=pid, raw_name=names[s], party_kind=nc.party_kind,
                org_form=nc.org_form, org_name_norm=nc.org_name_norm, address_id=None,
            )  # fmt: skip
            yield ctx.fact("case_party", case_uid=uid, party_id=pid, role=role)
        for j in good:
            yield from self._judgment(ctx, uid, j, names)
        shown = {id(j) for j in good}
        for jid, event, on in sorted({(j.uid(uid), event, on) for j, event, on in docket.events
                                      if id(j) in shown}):  # fmt: skip
            yield ctx.fact("judgment_event", judgment_uid=jid, event=event, event_date=on,
                           amount=None)  # fmt: skip
        issues = {**docket.issues, "judgment_party_not_listed": unknown}
        for code, n in sorted(issues.items()):
            if n:
                yield ctx.fact("data_issue", issue_code=code, target_table="judgment",
                               detail={"case_uid": uid, "entries": n})  # fmt: skip

    def _party_id(self, uid: str, role: str, name: str) -> str:
        return stable_id(self.source_id, uid, role, clean(name))

    def _judgment(self, ctx: RecordContext, uid: str, j: Judgment, names: Mapping[str, str]
                  ) -> Iterator[NormalizedRow]:  # fmt: skip
        jid = j.uid(uid)
        yield ctx.fact(
            "judgment", judgment_uid=jid, case_uid=uid, entered_on=j.entered, principal=j.amount,
            interest=None, costs=None, rate=None,
            judgment_type=JUDGMENT_TYPES.get(j.entry_method, "money"), lien_instrument_uid=None,
        )  # fmt: skip
        yield ctx.fact(
            "judgment_detail", judgment_uid=jid, entry_method=j.entry_method,
            court_level="circuit", service_method=None, served_on=None, defendant_appeared=None,
            defendant_represented=None, vacate_motion_on=None, vacate_result=None,
            appeal_filed_on=None, appeal_result=None,
        )  # fmt: skip
        for pid in sorted({self._party_id(uid, "debtor", names[s]) for s in j.debtors}):
            yield ctx.fact("judgment_obligor", judgment_uid=jid, party_id=pid, role="principal",
                           liability="unknown", liable_amount=None)  # fmt: skip
        for pid in sorted({self._party_id(uid, "creditor", names[s]) for s in j.creditors}):
            yield ctx.fact(
                "claim_holder", claim_uid=jid, claim_kind="judgment", holder_party_id=pid,
                holder_type="original_creditor", held_from=j.entered, via="original",
                via_uid=None, attorney_party_id=None,
            )  # fmt: skip


# A fixture keeps only words of the court's own vocabulary; any other word could be a name.
_WORDS = re.compile(
    r"ORDER|FINAL|AGREED|JUDGMENT|AWARD(?:ED)?|RECORD|AGAINST|AGST|IN|FAVOR|OF|FOR|TO|DEFAULT"
    r"|SUMMARY|TRIAL|SATISFACTION|EXECUTION|BANK|GRANT(?:ING)?|BY|AND|THE"
)


def _plain_words(code: str, t: str) -> str:
    if code in ("J", "JAR"):  # an order, party numbers and an amount
        return t
    return re.sub(r"[A-Za-z][A-Za-z']*(?!\d)",
                  lambda m: m[0] if _WORDS.fullmatch(m[0].upper()) else "X", t)  # fmt: skip
