"""Westchester County (NY) Clerk: money judgments docketed with the County Clerk.

Westchester Records Online (wro.westchesterclerk.com; config
config/courts_state/ny.westchester.civil_judgments.yaml) opens its Legal Records search from the
front page without an account ("Search" under Legal Records); only document images want one, and
none is read. The page asks the server through ASP.NET callbacks on legalsearch.aspx:

    GET  /                      the front page (session cookie, form fields)
    POST Login/Login.aspx       the page's own "Legal Records: Search" button -> legalsearch.aspx
    POST legalsearch.aspx       __CALLBACKID=__Page, __CALLBACKPARAM=<JSON>:
         {"judgmentSearch": {...}}  one row per judgment and defendant: file number, defendant,
                                plaintiff, file date, last amendment (date, code), type (JUD a
                                judgment of the Supreme or County Court, TRA a transcript from
                                another court, TAX an electronic state tax warrant)
         {"judgment": {...}}    one judgment: both sides' names and addresses, the amount, when
                                and where perfected, when docketed and filed, and its amendments
                                (date, text, amount: satisfactions, vacaturs, ...)

The answer is "<n>|<n characters of form state><JSON>"; an error starts with "e". The server
fails that way on a few judgments every time: when it still answers a search, such a judgment is
left as a data_issue 'judgment_unreadable' (file number, type, file date) and the day goes on.

Searching a day: with dates and no name the page itself searches for the name "_" (any). A search
from day D to day D answers D and the day after, so only rows filed on D are kept. At most
"displayCount" (1,000) rows come back, with the true number in "totalCount": a larger answer is
searched again by the first letters of the defendant's name; if those searches do not add up to
the total, the day carries a data_issue 'search_capped'.

Not read (data minimization, config `excluded_plaintiffs`): criminal fines and surcharges
("People of the State of New York", town justice courts), support and social services. A judgment
of Family Court (`excluded_courts`) shows its court only when opened, and is dropped then. State
tax warrants are ny.dtf.tax_warrants already. Counts of rows left out stay in the content. A money
judgment between two former spouses cannot be told from any other between two people, and stays.

Money judgments: under CPLR 5018 a New York money judgment is docketed with the County Clerk, and
a docketed judgment is a lien on the debtor's real property in the county for ten years (CPLR
5203). Rows: court_case (one per file number: the index number, or the clerk's T number for a
transcript), party with address and case_party, judgment (entered_on: the docketed date),
judgment_detail, judgment_obligor, claim_holder, judgment_lien_filing, judgment_event.
"""

from __future__ import annotations

import html
import json
import re
import string
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, ClassVar
from urllib.parse import urljoin, urlsplit, urlunsplit

import yaml

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient, drop_default_port
from equity.adapters.odyssey_public_access import SessionTransport
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import normalized_address, parse_city_state_zip
from equity.config import CONFIG_DIR, source_params
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

SOURCE_ID = "ny.westchester.civil_judgments"
CONFIG = "courts_state/ny.westchester.civil_judgments.yaml"
COUNTY = "36119"
SITE = "https://wro.westchesterclerk.com/"
LEGAL_BUTTON = "lnkLegal"
ANY_NAME = "_"  # what the page sends when only dates are given
BEGINS_WITH = "2"  # the page's own default match type
FIRST_LETTERS = string.ascii_uppercase + string.digits
MAX_PREFIX = 3
# Waits before a new session: at once, then through a short outage of the site.
SESSION_WAITS_S = (0.0, 60.0, 300.0, 900.0)
# The same for one judgment the site answers with its own error, which waiting may not cure.
RECORD_WAITS_S = (0.0, 60.0)
MAX_UNREAD = 3  # judgments a day the site cannot open; more is a fault to look at
HEALTH_DAY = date(2025, 2, 4)
EVENTS = ("satisfied", "partial_satisfaction", "vacated", "assigned", "renewed",
          "execution_issued", "ignore")  # fmt: skip
COLUMNS = ("File No", "Defendant Name", "Plaintiff Name", "File Date", "Town", "Last Amend",
           "Code", "Type", "Details")  # fmt: skip

_TAG = re.compile(r"(?s)<(script|style).*?</\1>|<[^>]+>")
_ROW = re.compile(r"(?s)<tr[^>]*>(.*?)</tr>")
_CELL = re.compile(r"(?s)<t[dh][^>]*>(.*?)</t[dh]>")
_OPEN = re.compile(r"onclick=\"(\w+)\(this,'([^']*)','([^']*)'\)")
_INPUT = re.compile(r"(?i)<input[^>]*>")
_ATTR = re.compile(r'(\w+)="([^"]*)"')
_TITLE = re.compile(r"(?is)<title[^>]*>(.*?)</title>")
_CHALLENGE = re.compile(r"(?i)captcha|turnstile|just a moment")
_DAY = re.compile(r"^(\d{4})/(\d{2})/(\d{2})\b")


class SessionLost(RuntimeError):
    """The site answered with an error or a page instead of a search answer."""


class CallbackError(SessionLost):
    """The server failed on this one question; its page says no more."""


class Unanswered(RuntimeError):
    """The server failed on one question each time it was asked."""


@dataclass(frozen=True)
class WestchesterConfig:
    base_url: str
    first_day: date
    index_lag_days: int
    excluded_plaintiffs: tuple[re.Pattern[str], ...]
    excluded_courts: tuple[re.Pattern[str], ...]
    amendments: tuple[tuple[re.Pattern[str], str], ...]
    court_levels: tuple[tuple[re.Pattern[str], str], ...]
    terms: Mapping[str, Any]


def load_config() -> WestchesterConfig:
    d = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))
    amendments = tuple((re.compile(k, re.IGNORECASE), str(v)) for k, v in d["amendments"].items())
    if any(v not in EVENTS for _, v in amendments):
        raise ValueError(f"{CONFIG}: amendments map to {EVENTS}")
    return WestchesterConfig(
        base_url=str(d["base_url"]), first_day=date.fromisoformat(str(d["first_day"])),
        index_lag_days=int(d["index_lag_days"]),
        excluded_plaintiffs=tuple(re.compile(x, re.IGNORECASE) for x in d["excluded_plaintiffs"]),
        excluded_courts=tuple(re.compile(x, re.IGNORECASE) for x in d["excluded_courts"]),
        amendments=amendments,
        court_levels=tuple((re.compile(k, re.IGNORECASE), str(v))
                           for k, v in d["court_levels"].items()),
        terms=d["terms"],
    )  # fmt: skip


# -- fields ---------------------------------------------------------------------------------
def text(fragment: Any) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", str(fragment or ""))).split())


def day_of(value: Any) -> date | None:
    """'2025/02/04 10:15 AM' -> date(2025, 2, 4); a missing or impossible date -> None."""
    m = _DAY.match(text(value))
    if m is None:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def money(value: Any) -> Decimal | None:
    try:
        d = Decimal(text(value).replace(",", "").replace("$", "")).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None
    return d if d.is_finite() and d >= 0 else None


def address(value: Any) -> dict[str, Any] | None:
    """'12 MAIN ST 4B<br/>YONKERS NY&nbsp;10701' -> an address row."""
    lines = [text(x) for x in re.split(r"(?i)<br\s*/?>", str(value or ""))]
    lines = [x for x in lines if x]
    if not lines:
        return None
    city, state, zip5 = parse_city_state_zip(lines[-1])
    if city is None:
        return normalized_address(" ".join(lines), None, None, None)
    return normalized_address(" ".join(lines[:-1]) or None, city, state, zip5)


def amendments(fragment: Any) -> list[dict[str, str]]:
    """The judgment's amendment table: date, text, amount."""
    out = []
    for row in _ROW.findall(str(fragment or "")):
        cells = [text(c) for c in _CELL.findall(row)]
        if len(cells) == 4 and day_of(cells[1]):
            out.append({"date": cells[1], "text": cells[2], "amount": cells[3]})
    return out


def form_fields(page: str) -> dict[str, str]:
    """The page's ASP.NET state fields, all a callback needs."""
    out = {}
    for tag in _INPUT.findall(page):
        a = {k.lower(): html.unescape(v) for k, v in _ATTR.findall(tag)}
        if a.get("name", "").startswith("__"):
            out[a["name"]] = a.get("value", "")
    return out


def js_date(day: date) -> str:
    """A date as the page's serializer writes it (escaped slashes added by ask())."""
    return f"/Date({int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp() * 1000)})/"


def answer(body: str) -> dict[str, Any]:
    """The JSON of a callback's answer."""
    if body.startswith("e"):  # ASP.NET's mark for a callback that failed on the server
        raise CallbackError(f"not a callback answer: {body[:40]!r}")
    head, bar, rest = body.partition("|")
    if not bar or not head.isdigit():
        raise SessionLost(f"not a callback answer: {body[:40]!r}")
    try:
        data = json.loads(rest[int(head) :])
    except json.JSONDecodeError as exc:
        raise SessionLost("a callback answer without JSON") from exc
    if not isinstance(data, dict):
        raise SessionLost("a callback answer that is not an object")
    return data


def grid_cells(
    data: Mapping[str, Any], columns: tuple[str, ...] = COLUMNS
) -> list[tuple[list[str], str]]:
    """The result grid's rows: (cells, HTML). Raises when its columns are not the known ones."""
    rows = _ROW.findall(str(data.get("gridHTML") or ""))
    if not rows:
        return []
    header = tuple(text(c) for c in _CELL.findall(rows[0]))[1:]
    if header != columns:
        raise RuntimeError(f"unknown grid columns: {header}")
    out = []
    for row in rows[1:]:
        cells = [text(c) for c in _CELL.findall(row)]
        if len(cells) != len(columns) + 1:
            raise RuntimeError(f"unknown grid row ({len(cells)} cells)")
        out.append((cells, row))
    return out


def listing(data: Mapping[str, Any]) -> list[dict[str, str]]:
    """A judgment search's rows."""
    out = []
    for cells, row in grid_cells(data):
        link = _OPEN.search(row)
        if link is None:
            raise RuntimeError("a judgment grid row without its link")
        out.append({"file_no": cells[1], "defendant": cells[2], "plaintiff": cells[3],
                    "filed": cells[4], "type": cells[8], "token": link.group(2),
                    "detail": link.group(3)})  # fmt: skip
    return out


class WestchesterTransport(SessionTransport):
    """The site stands behind a TLS front and names its own pages http://: its redirects are
    followed on https. Another host's http:// is still refused."""

    def follow(self, url: str, target: str) -> str:
        new = urlsplit(super().follow(url, target))
        if new.scheme == "http" and new.hostname == urlsplit(url).hostname:
            new = new._replace(scheme="https", netloc=new.hostname or "")
        return drop_default_port(urlunsplit(new))

    def forget(self) -> None:
        """Drop the session: inside one the front page opens on another search."""
        self.jar.clear()


class WroSession:
    """The site's session for one of its searches (Legal Records, Land Records). The adapter
    that uses it sets `client` and `source_id` and calls start_session()."""

    source_id: ClassVar[str]
    button: ClassVar[str]  # the front page's button that opens the search
    script: ClassVar[str]  # a text only the opened search page has
    search_page: ClassVar[str]
    client: PoliteClient

    def start_session(self, client: PoliteClient | None) -> None:
        transport = WestchesterTransport()
        self.client = client or PoliteClient(
            min_interval_s=float(source_params(self.source_id)["min_interval_s"]),
            timeout_s=180.0, transport=transport.get, post_transport=transport.post,
        )  # fmt: skip
        self._forget = transport.forget
        self._form: dict[str, str] | None = None

    def _page(self, status: int, content: bytes, what: str) -> str:
        page = content.decode("utf-8", "replace")
        # A callback's answer holds case names; only a whole page can be a challenge.
        if not page[:1].isdigit() and _CHALLENGE.search(page):
            raise RuntimeError(f"{self.source_id}: the site now shows a challenge ({what}); stop")
        if status != 200:
            raise SessionLost(f"HTTP {status} for {what}")
        return page

    def _open(self) -> dict[str, str]:
        """The search page as the front page's button opens it, without an account."""
        first = self.client.get(SITE)
        front = self._page(first.status, first.content, "the front page")
        if self.button not in front:
            raise SessionLost(f"the front page has no {self.button} button")
        fields = {**form_fields(front), "__EVENTTARGET": self.button, "__EVENTARGUMENT": ""}
        r = self.client.post_form(urljoin(SITE, "Login/Login.aspx"), fields)
        page = self._page(r.status, r.content, "the search page")
        if self.script not in page:
            title = _TITLE.search(page)
            shown = " ".join(title.group(1).split())[:80] if title else f"{len(page)} characters"
            raise SessionLost(f"the search did not open (the page shown: {shown})")
        return form_fields(page)

    def ask(
        self, question: Mapping[str, Any], waits: tuple[float, ...] | None = None
    ) -> dict[str, Any]:
        """One callback, with a new session when the site has dropped the old one."""
        # The page's serializer escapes the slashes of a date, and the server wants them so.
        param = json.dumps(question, separators=(",", ":")).replace("/", "\\/")
        for wait in (*(SESSION_WAITS_S if waits is None else waits), None):
            try:
                if self._form is None:
                    self._form = self._open()
                r = self.client.post_form(urljoin(SITE, self.search_page), {
                    **self._form, "__EVENTTARGET": "", "__EVENTARGUMENT": "",
                    "__CALLBACKID": "__Page", "__CALLBACKPARAM": param,
                })  # fmt: skip
                return answer(self._page(r.status, r.content, "a callback"))
            except SessionLost as exc:
                self._form = None
                self._forget()
                if wait is None:
                    kind = Unanswered if isinstance(exc, CallbackError) else RuntimeError
                    raise kind(f"{self.source_id}: {exc}") from exc
                self.client.sleep(wait)
        raise AssertionError("unreachable")


class WestchesterJudgments(WroSession, Adapter):
    source_id: ClassVar[str] = SOURCE_ID
    button: ClassVar[str] = LEGAL_BUTTON
    script: ClassVar[str] = "judgmentSearch"
    search_page: ClassVar[str] = "legalsearch.aspx"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = ("name",)  # scrub_fixture also replaces addresses

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = load_config()
        self.start_session(client)

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id, "kind": "court", "jurisdiction": COUNTY,
            "access_method": self.access_method, "base_url": self.config.base_url,
            "terms_url": t["url"], "terms_summary": t["summary"],
            "terms_checked_on": t["checked_on"], "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }  # fmt: skip

    # -- fetching ---------------------------------------------------------------------------
    @property
    def search_url(self) -> str:
        return urljoin(self.config.base_url, "legalsearch.aspx")

    def partitions(self) -> Iterator[dict[str, str]]:
        """One partition per file date, newest first."""
        day = self.client.now().astimezone(UTC).date() - timedelta(days=self.config.index_lag_days)
        while day >= self.config.first_day:
            yield {"day": day.isoformat()}
            day -= timedelta(days=1)

    def ask_dates(self, first: date, last: date, name: str, kind: str) -> dict[str, Any]:
        """A search of one kind of record ("monetory", "LPML") between two file dates."""
        kinds = dict.fromkeys(("monetory", "declarotory", "LPML", "ML", "OtherLiens"), False)
        return self.ask({"judgmentSearch": {
            **kinds, kind: True, "indexno": "", "year": "", "lastname": name, "firstname": "",
            "searhtype": BEGINS_WITH, "advancesearch": False, "plaintiffsearch": False,
            "defendantsearch": True, "startdate": js_date(first), "enddate": js_date(last),
        }})  # fmt: skip

    def search(self, day: date, name: str = ANY_NAME) -> tuple[list[dict[str, str]], int]:
        """(rows, true number of rows) for a search from `day` to `day`."""
        data = self.ask_dates(day, day, name, "monetory")
        rows, total = listing(data), int(data.get("totalCount") or 0)
        if len(rows) < min(total, int(data.get("displayCount") or 0)):
            raise RuntimeError(f"{self.source_id}: {len(rows)} rows shown of {total} on {day}")
        return rows, total

    def day_rows(self, day: date, prefix: str = "") -> tuple[list[dict[str, str]], int, int]:
        """(rows, how many were read, true number), split by the defendant's first letters."""
        rows, total = self.search(day, prefix or ANY_NAME)
        if len(rows) >= total or len(prefix) >= MAX_PREFIX:
            return rows, len(rows), total
        out, read = [], 0
        for letter in FIRST_LETTERS:
            more, n, _ = self.day_rows(day, prefix + letter)
            out.extend(more)
            read += n
        return (out, read, total) if read else (rows, len(rows), total)

    def excluded(self, row: Mapping[str, str]) -> str | None:
        if row["type"] == "TAX":
            return "state tax warrant"
        for rx in self.config.excluded_plaintiffs:
            if rx.search(row["plaintiff"]):
                return rx.pattern
        return None

    def judgment(
        self, row: Mapping[str, str], waits: tuple[float, ...] | None = None
    ) -> dict[str, Any]:
        """One judgment, only the fields kept (no attorney, no image reference)."""
        d = self.ask({"judgment": {"judgmentNo": row["token"], "detailId": row["detail"]}}, waits)
        if "judgNo" not in d:
            raise RuntimeError(f"{self.source_id}: a judgment without its number")

        def side(x: Mapping[str, Any]) -> dict[str, str]:
            return {"name": text(x.get("name")), "address": str(x.get("address") or "")}

        return {
            "judgment_no": d["judgNo"], "file_no": row["file_no"], "type": row["type"],
            "filed": text(d.get("dateTimeFiled")), "docketed": text(d.get("docketedDatetime")),
            "perfected": text(d.get("perfectedDatetime")),
            "where_perfected": text(d.get("wherePerfected")),
            "transcript_filed_in": text(d.get("transcriptFiledIn")),
            "amount": text(d.get("amount")), "plaintiff": side(d.get("plaintiff") or {}),
            "defendants": [side(x) for x in d.get("defendent") or []],
            "amendments": amendments(d.get("amendments")),
        }  # fmt: skip

    def readable(self, row: Mapping[str, str], day: date) -> dict[str, Any] | None:
        """The judgment, or None when the site fails on it and still answers other questions."""
        try:
            return self.judgment(row, RECORD_WAITS_S)
        except Unanswered:
            self.search(day)  # waits out an outage, and raises when the whole site is down
        try:
            return self.judgment(row, RECORD_WAITS_S[:1])
        except Unanswered:
            return None

    def fetch(self, request: FetchRequest) -> Fetched:
        day = date.fromisoformat(request.params["day"])
        rows, read, total = self.day_rows(day)
        mine = {r["token"]: r for r in rows if day_of(r["filed"]) == day}
        left_out: dict[str, int] = {}
        wanted = []
        for r in mine.values():
            why = self.excluded(r)
            if why is None:
                wanted.append(r)
            else:
                left_out[why] = left_out.get(why, 0) + 1
        wanted.sort(key=lambda r: (r["file_no"], r["defendant"], r["plaintiff"]))
        limit = int(request.params.get("limit") or 0)
        found: list[dict[str, Any]] = []
        unread: list[dict[str, str]] = []
        for r in wanted[:limit] if limit else wanted:
            j = self.readable(r, day)
            if j is None:
                unread.append({k: r[k] for k in ("file_no", "type", "filed")})
                if len(unread) > MAX_UNREAD:
                    raise RuntimeError(f"{self.source_id}: over {MAX_UNREAD} unread on {day}")
                continue
            court = f"{j['where_perfected']} {j['transcript_filed_in']}"
            if any(rx.search(court) for rx in self.config.excluded_courts):
                left_out["court"] = left_out.get("court", 0) + 1
            else:
                found.append(j)
        body = {
            "day": day.isoformat(), "listed": read, "total": total, "left_out": left_out,
            "judgments": found, **({"unread": unread} if unread else {}),
        }  # fmt: skip
        return Fetched(self.source_id, self.search_url, self.client.now(), 200,
                       canonical_json(body), "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.record import pseudonym

        data = json.loads(content)
        for j in data["judgments"]:
            for x in (j["plaintiff"], *j["defendants"]):
                x["name"] = pseudonym("name", x["name"]) if x["name"] else ""
                if x["address"]:
                    x["address"] = pseudonym("ADDRESS", x["address"]) + "<br/>TESTVILLE NY 10999"
        return canonical_json(data)

    def health(self) -> HealthReport:
        try:
            rows, total = self.search(HEALTH_DAY)
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        return HealthReport(self.source_id, bool(rows), self.client.now(),
                            f"{total} rows filed from {HEALTH_DAY}",
                            tuple(sorted(rows[0])) if rows else ())  # fmt: skip

    # -- normalizing ------------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        if data["listed"] != data["total"]:
            day = {k: data[k] for k in ("day", "listed", "total")}
            ctx = RecordContext(fetched, COUNTY, f"day-{data['day']}", "westchester_day", day)
            yield ctx.source_record()
            yield ctx.fact("data_issue", issue_code="search_capped", target_table="judgment",
                           detail=day)  # fmt: skip
        for n, u in enumerate(data.get("unread", ())):
            ctx = RecordContext(fetched, COUNTY, f"unread-{data['day']}-{n}",
                                "westchester_unread", u)  # fmt: skip
            yield ctx.source_record()
            yield ctx.fact("data_issue", issue_code="judgment_unreadable",
                           target_table="judgment", detail=u)  # fmt: skip
        cases: set[str] = set()
        for j in data["judgments"]:
            yield from self._judgment(fetched, j, cases)

    def court_level(self, j: Mapping[str, Any]) -> str:
        for rx, level in self.config.court_levels:
            if rx.search(j["where_perfected"]):
                return level
        return "other"

    def _judgment(
        self, fetched: Fetched, j: Mapping[str, Any], cases: set[str]
    ) -> Iterator[NormalizedRow]:
        number = j["file_no"]
        uid = f"ny.westchester:{number}"
        jid = f"{uid}:J{j['judgment_no']}"
        filed = day_of(j["filed"])
        entered = day_of(j["docketed"]) or filed
        transcript = j["type"] == "TRA"
        court = j["where_perfected"]
        ctx = RecordContext(fetched, COUNTY, str(j["judgment_no"]), "westchester_judgment", j)
        yield ctx.source_record()
        if entered is None:
            yield ctx.fact("data_issue", issue_code="judgment_date_missing",
                           target_table="judgment", detail={"judgment_uid": jid})  # fmt: skip
            return
        if uid not in cases:
            cases.add(uid)
            yield ctx.fact(
                "court_case", case_uid=uid,
                court_id=f"ny.westchester.{'transcripts' if transcript else 'supreme'}",
                case_number_raw=number, case_number_norm=number,
                case_type=f"Transcript of judgment: {court}" if transcript and court
                else ("Transcript of judgment" if transcript else "Judgment"),
                nature_of_suit=None, filed_on=None, closed_on=None, status=None,
            )  # fmt: skip
        amount = money(j["amount"])
        yield ctx.fact(
            "judgment", judgment_uid=jid, case_uid=uid, entered_on=entered,
            principal=amount or None, interest=None, costs=None, rate=None,
            judgment_type="money", lien_instrument_uid=None,
        )  # fmt: skip
        yield ctx.fact(
            "judgment_detail", judgment_uid=jid, entry_method="unknown",
            court_level=self.court_level(j), service_method=None, served_on=None,
            defendant_appeared=None, defendant_represented=None, vacate_motion_on=None,
            vacate_result=None, appeal_filed_on=None, appeal_result=None,
        )  # fmt: skip
        debtors: dict[str, str] = {}
        for x in j["defendants"]:
            pid = self.party_id(uid, "debtor", x)
            if pid is not None and pid not in debtors:
                debtors[pid] = x["name"]
                yield from self._party(ctx, uid, "debtor", pid, x)
                yield ctx.fact("judgment_obligor", judgment_uid=jid, party_id=pid,
                               role="principal", liability="unknown",
                               liable_amount=None)  # fmt: skip
        holder = self.party_id(uid, "creditor", j["plaintiff"])
        if holder is not None:
            yield from self._party(ctx, uid, "creditor", holder, j["plaintiff"])
            yield ctx.fact(
                "claim_holder", claim_uid=jid, claim_kind="judgment", holder_party_id=holder,
                holder_type="original_creditor", held_from=entered, via="original", via_uid=None,
                attorney_party_id=None,
            )  # fmt: skip
        yield ctx.fact(
            "judgment_lien_filing", judgment_uid=jid, county_fips=COUNTY, venue="court",
            filing_kind="transcript" if transcript else "docketed", filed_on=filed or entered,
            instrument_uid=None, index_reference=f"Westchester County Clerk {number}",
        )  # fmt: skip
        for a in j["amendments"]:
            yield from self._event(ctx, jid, a)

    def _event(self, ctx: RecordContext, jid: str, a: Mapping[str, str]) -> Iterator[NormalizedRow]:
        event = next((e for rx, e in self.config.amendments if rx.search(a["text"])), None)
        if event == "ignore":
            return
        if event is None:
            yield ctx.fact("data_issue", issue_code="judgment_amendment_unmapped",
                           target_table="judgment_event",
                           detail={"judgment_uid": jid, **a})  # fmt: skip
            return
        yield ctx.fact("judgment_event", judgment_uid=jid, event=event,
                       event_date=day_of(a["date"]), amount=money(a["amount"]) or None)  # fmt: skip

    def party_id(self, uid: str, role: str, x: Mapping[str, str]) -> str | None:
        name = clean(x["name"])
        return stable_id(self.source_id, uid, role, name) if name else None

    def _party(
        self, ctx: RecordContext, uid: str, role: str, party_id: str, x: Mapping[str, str]
    ) -> Iterator[NormalizedRow]:
        addr = address(x["address"])
        if addr is not None:
            yield NormalizedRow("address", addr)
        nc = classify(x["name"])
        yield ctx.fact(
            "party", party_id=party_id, raw_name=x["name"], party_kind=nc.party_kind,
            org_form=nc.org_form, org_name_norm=nc.org_name_norm,
            address_id=None if addr is None else addr["address_id"],
        )  # fmt: skip
        yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)
