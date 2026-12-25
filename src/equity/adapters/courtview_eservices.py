"""Ohio clerks of courts on CourtView eServices (equivant): judgment liens by the day filed.

In Ohio a certificate of judgment filed with a county's clerk of the common pleas court makes the
judgment a lien on the debtor's land in that county (ORC 2329.02), and a state tax lien is filed
the same way. Both are case types of the clerk's public search. A county's site
(config/courts_state/oh.<county>.judgment_liens.yaml, platform courtview) answers without a login,
key or CAPTCHA:

    GET  <base> and <base>api/portal/PUBLIC   the home page (opens the session)
    GET  <base>search.page?prtlCd=PUBLIC      a form that asks what the browser is
    POST that form, every field blank         the search page
    POST its Court Department choice          (Allen only: common pleas or probate)
    GET  its Case Type tab                    a form: filed from, filed to, case types
    POST that form for one day                the day's cases, one row per party, 25 rows a page
    GET  each case's link                     header, parties with addresses, lien and judgments

Links and form actions are opaque (?x=...) and belong to the session. The Case Type form can be
posted again for the next day, so a session is opened once and again only when it lapses; a day
with no filing is one request.

What is read. Auglaize, Meigs and Washington print the lien as labelled fields (court, county,
case number and date of the judgment, released date; for a tax lien its amount, rendered and
released dates) and the judgment's amount, interest rate and costs as a table. Allen prints
neither: its clerk writes the same fields into one docket entry ("Court: ... Rendered Dt: ...
Jdgmt Amt: ...", since about 2022 "RENDERED DATE: ... JUDGMENT AMOUNT: ..."). Some liens show no
amount at all, Allen's tax liens and some of Meigs' older ones among them (data_issue
'judgment_amount_missing'). Where the released field is blank, a docket entry that files a release
gives the date; a partial release is not read.

A search over a range of several years answers with no rows and no message, so only single days
are asked for.

Rows per case: court_case (court oh.<county>.ccp), creditor and debtor as party with address and
case_party, and per amount the certificate shows: judgment (entered_on: the day the judgment was
rendered; the filing day when none is printed), judgment_detail, judgment_obligor, claim_holder
and judgment_lien_filing (filing_kind certificate, filed_on the case's file date). A released date
is a judgment_lien_filing of kind release: the lien was released, which does not say that the
judgment was paid.

Partitions: one per day filed, first_day through index_lag_days ago. A release entered later
appears when that day is fetched again.

Hancock's case page prints its parties without saying who is creditor and who is debtor: the kind
comes from the day's result list, by name (a name the list does not have is left out: data_issue
'party_role_unread'). Its clerk writes court, date, amount and rate into one docket entry
("Original Court: ... Rendered Dt: ... Jdgmt Aount: ...") for judgments of the county's own common
pleas court; certificates from other courts, and tax liens, show no amount.

Never read or stored: dates of birth, attorneys, aliases, docket text other than the fields named
above, serial and tax account numbers, parties of other kinds (children, witnesses) and images.
"""

from __future__ import annotations

import html
import json
import re
import urllib.parse
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar

import yaml

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.countysuite import JUDGMENT_TYPES, key, text
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import PoliteClient, Response
from equity.adapters.in_hamilton_judgments import rate
from equity.adapters.psi_prothonotary import dollars, plain, us_date
from equity.adapters.recorder_platform import ChallengeError, challenge_marker
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import normalized_address
from equity.config import CONFIG_DIR, source_params
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

COURTS_DIR = CONFIG_DIR / "courts_state"
PLATFORM = "courtview"
FORM_TYPE = {"Content-Type": "application/x-www-form-urlencoded"}
SESSION_TRIES = 2
MAX_PAGES = 200  # a day's result pages; more means the pager is looping
# A party kind as the site prints it -> case_party.role. Other kinds are not kept.
ROLES = {"creditor": "creditor", "plaintiff": "plaintiff", "debtor": "debtor",
         "defendant": "defendant"}  # fmt: skip
OWED_TO = ("creditor", "plaintiff")
OWED_BY = ("debtor", "defendant")
# The rendering court as printed -> judgment_detail.court_level.
COURT_LEVEL_WORDS = (("COMMON PLEAS", "other"), ("MUNI", "municipal"), ("COUNTY", "county"))


@dataclass(frozen=True)
class CaseType:
    name: str
    judgment_type: str


@dataclass(frozen=True)
class CourtviewConfig:
    path: Path
    source_id: str
    county: str
    fips: str
    base_url: str
    first_day: date
    index_lag_days: int
    health_day: date
    department: str | None
    case_types: Mapping[str, CaseType]  # by the search form's code
    terms: Mapping[str, Any]


def load_config(path: Path, platform: str = PLATFORM) -> CourtviewConfig:
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    if d.get("platform") != platform:
        raise ValueError(f"{path}: platform is not {platform}")
    types = {str(k): CaseType(str(v["name"]), str(v["judgment_type"]))
             for k, v in d["case_types"].items()}  # fmt: skip
    if not types or any(t.judgment_type not in JUDGMENT_TYPES for t in types.values()):
        raise ValueError(f"{path}: case_types need a name and a judgment_type")
    fips = str(d["fips"])
    if not re.fullmatch(r"39\d{3}", fips):
        raise ValueError(f"{path}: fips is an Ohio county code")
    return CourtviewConfig(
        path=path, source_id=str(d["source_id"]), county=str(d["county"]), fips=fips,
        base_url=str(d["base_url"]), first_day=date.fromisoformat(str(d["first_day"])),
        index_lag_days=int(d["index_lag_days"]),
        health_day=date.fromisoformat(str(d["health_day"])),
        department=str(d["department"]) if d.get("department") else None, case_types=types,
        terms=d["terms"],
    )  # fmt: skip


def config_paths(directory: Path = COURTS_DIR, platform: str = PLATFORM) -> list[Path]:
    rx = re.compile(rf"^platform:\s*{platform}\s*$", re.MULTILINE)
    return sorted(p for p in directory.glob("*.yaml") if rx.search(p.read_text(encoding="utf-8")))


# -- reading the pages --------------------------------------------------------------------
_S = re.DOTALL
_FORM = re.compile(r"<form\b.*?</form>", _S)
_ACTION = re.compile(r'<form\b[^>]*\baction="([^"]*)"', _S)
_INPUT = re.compile(r'<input\b[^>]*\bname="([^"]*)"', _S)
_HIDDEN = re.compile(r'<input\b[^>]*\btype="hidden"[^>]*\bname="([^"]*)"', _S)
_SELECT = re.compile(r'<select\b[^>]*\bname="caseCd"[^>]*>(.*?)</select>', _S)
_OPTION = re.compile(r'<option\b[^>]*\bvalue="([^"]*)"', _S)
_TAB = re.compile(r'<a\b[^>]*?\bhref="(\?x=[^"]*)"[^>]*>\s*(?:<span>)?\s*Case Type\s*<', _S)
_DEPARTMENT = re.compile(r"name=\"sdeptCd\"[^>]*?wicketAjaxPost\('([^']+)'", _S)
_NEXT = re.compile(r"id=\"nextPaginationLink\"[^>]*?wicketAjaxGet\('([^']+)'", _S)
_TH = re.compile(r"<th\b[^>]*>(.*?)</th>", _S)
_TR = re.compile(r"<tr\b[^>]*>(.*?)</tr>", _S)
_TD = re.compile(r"<td\b[^>]*>(.*?)</td>", _S)
_LINK = re.compile(r'href="(\?x=[^"]*)"')
_HEADER = re.compile(r'caseHdrLabel[^>]*>(.*?)</li>\s*<li class="caseHdrInfo[^>]*>(.*?)</li>', _S)
_PARTY = re.compile(
    r'<span class="pty-name[^>]*>(.*?)</span>\s*<span class="pty-cd[^>]*>(.*?)</span>(.*?)'
    r'(?=<span class="pty-name|</section>|$)',
    _S | re.IGNORECASE,
)
_ADDRESS = re.compile(r'<div class="(?:addrLn\d|state-city-zip)">(.*?)</div>', _S)
_LIEN = re.compile(r'<li class="lienLabel">(.*?)</li>\s*<li class="lienInfo">(.*?)</li>', _S)
_JUDGMENTS = re.compile(r"<span>Judgments:</span>.*?</table>", _S)
_ENTRY_CELL = re.compile(r'<td class="formattedText">(.*?)</td>', _S)
_LAST_LINE = re.compile(r"^(?P<city>[^,]+?),?\s+(?P<st>[A-Z]{2})\s+(?P<zip>\d{5})(?:-?\d{4})?\b")
# Hancock's page names its parties without saying which is which: a party's block, up to its aliases
# and attorneys.
_NAMED = re.compile(
    r'<span class="pty-name[^>]*>(.*?)</span>(.*?)(?=pty-affl|pty-ptyAtty|<span class="pty-name|$)',
    _S,
)
_ONE_ADDRESS = re.compile(r'<div class="state-city-zip">.*?</div>', _S)
# Allen's docket entry, in its older and its newer wording, and Hancock's: every label they print,
# so that each value ends where the next label begins, and the field each kept one is.
_ENTRY = ("Court", "County", "St", "Rendered Dt", "Case #", "Foreign #", "Execution #",
          "Jdgmt Amt", "Interest", "Per", "From Date", "Cost", "Title", "Attorney", "Filed",
          "Rels Dt", "RENDERED DATE", "ORIGINAL CASE", "FR", "JUDGMENT AMOUNT", "INTEREST", "PER",
          "INTEREST START DATE", "TOTAL COST", "JUDGMENT TOTAL WITH COSTS", "FILED",
          "Original Court", "Original Court Case Number", "Interest Rate",
          "Interest Start Date", "Jdgmt Aount")  # as printed  # fmt: skip
_ENTRY_RX = re.compile(r"(?:^|(?<=\s))(" + "|".join(map(re.escape, _ENTRY)) + r"):")
_ENTRY_LIEN = {"Court": "Court", "FR": "Court", "ORIGINAL CASE": "Court",
               "Original Court": "Court",
               "Rendered Dt": "Rendered Date", "RENDERED DATE": "Rendered Date",
               "Rels Dt": "Released"}  # fmt: skip
_ENTRY_AMOUNT = {"Jdgmt Amt": "Amount", "Jdgmt Aount": "Amount", "JUDGMENT AMOUNT": "Amount",
                 "Interest": "Interest", "INTEREST": "Interest", "Interest Rate": "Interest",
                 "Per": "Per", "PER": "Per", "Cost": "Cost",
                 "TOTAL COST": "Cost"}  # fmt: skip
# Docket entries that file a release of the whole lien.
_RELEASE = re.compile(
    r"^(?:RELEASE (?:OF LI?EI?N|OF JUDGMENT|CERT(?:IFICATE)? OF JUDGMENT|AND SATISFACTION OF)"
    r"|JUDGMENT LIEN RELEASE|CERTIFICATE OF JUDGMENT RELEASE|(?:[A-Z]+[_-])?LIEN RELEASE)\b"
)
_PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*%")
LIEN_FIELDS = ("Court", "Rendered Date", "Released", "Tax Amount",
               "Tax Lien Rendered", "Tax Lien Released")  # fmt: skip


def search_form(page: str) -> str | None:
    """The Case Type tab's form, or None when the page is not that tab."""
    return next((f for f in _FORM.findall(page) if "fileDateRange:dateInputBegin" in f), None)


def read_rows(page: str) -> list[dict[str, str]]:
    """One result page: a row per party, by column label, with the case's link."""
    labels = [plain(h) for h in _TH.findall(page)]
    rows = []
    for tr in _TR.findall(page):
        cells = _TD.findall(tr)
        link = _LINK.search(tr)
        if link is None or len(cells) != len(labels):
            continue
        row = dict(zip(labels, map(plain, cells), strict=True))
        rows.append({"number": row["Case Number"], "filed": row["File Date"],
                     "link": html.unescape(link.group(1)), "name": row.get("Party/Company", ""),
                     "kind": row.get("Party Type", "")})  # fmt: skip
    return rows


def docket_fields(entry: str) -> dict[str, str]:
    """Allen's and Hancock's 'Court: X ... Rendered Dt: ... Jdgmt Amt: 914.90 ...' as
    {label: value}; blank values and entries of any other kind give nothing."""
    parts = _ENTRY_RX.split(entry)
    out = {k: v.strip() for k, v in zip(parts[1::2], parts[2::2], strict=True) if v.strip()}
    return out if {"Rendered Dt", "RENDERED DATE", "Rels Dt"} & set(out) else {}


def docket_entries(page: str) -> Iterator[tuple[str, str]]:
    """(date, text) of every docket row. Meigs prints a description cell before the text."""
    for tr in _TR.findall(page):
        first = _TD.search(tr)
        if first is not None and us_date(plain(first.group(1))) is not None:
            for cell in _ENTRY_CELL.findall(tr):
                yield plain(first.group(1)), plain(cell)


def unlabelled_parties(page: str, listed: Mapping[str, str]) -> tuple[list[dict[str, Any]], int]:
    """(parties, how many names the result list does not explain) of a page that prints names
    without their kind. `listed`: the kind the day's result list gives each name of the case."""
    kinds = {key(name): kind.lower() for name, kind in listed.items()}
    parties: list[dict[str, Any]] = []
    unread = 0
    for raw, rest in _NAMED.findall(page):
        name = plain(raw)
        kind = kinds.get(key(name))
        if not name:
            continue
        if kind is None:
            unread += 1
        elif kind in ROLES:
            last = _ONE_ADDRESS.search(rest)  # the first address, where a party has several
            lines = [plain(x) for x in _ADDRESS.findall(rest[: last.end()] if last else "")]
            parties.append({"role": ROLES[kind], "name": name, "address": [x for x in lines if x]})
    return parties, unread


def read_case(page: str, listed: Mapping[str, str] | None = None) -> dict[str, Any]:
    """The kept fields of a case's page. `listed`: see unlabelled_parties."""
    head = {plain(k).rstrip(":"): plain(v) for k, v in _HEADER.findall(page)}
    parties = []
    for name, kind, rest in _PARTY.findall(page):
        role = ROLES.get(plain(kind).lstrip("- ").lower())
        if role and plain(name):
            lines = [plain(x) for x in _ADDRESS.findall(rest)]
            parties.append({"role": role, "name": plain(name), "address": [x for x in lines if x]})
    unread = 0
    if 'class="pty-cd' not in page:
        parties, unread = unlabelled_parties(page, listed or {})
    printed = {plain(k): plain(v) for k, v in _LIEN.findall(page)}
    lien = {k: printed[k] for k in LIEN_FIELDS if printed.get(k)}
    amounts = []
    table = _JUDGMENTS.search(page)
    if table is not None:
        labels = [plain(h) for h in _TH.findall(table.group(0))]
        for tr in _TR.findall(table.group(0)):
            cells = [plain(c) for c in _TD.findall(tr)]
            if len(cells) == len(labels) and any(cells):
                row = dict(zip(labels, cells, strict=True))
                amounts.append({k: row.get(k, "") for k in ("Amount", "Interest", "Per", "Cost")})
    released = []
    for on, entry in docket_entries(page):
        if _RELEASE.match(entry.upper()) and "PARTIAL" not in entry.upper():
            released.append(on)
        fields = docket_fields(entry)
        for label, kept in _ENTRY_LIEN.items():
            if label in fields:
                lien.setdefault(kept, fields[label])
        row = {k: "" for k in ("Amount", "Interest", "Per", "Cost")}
        row |= {kept: fields[label] for label, kept in _ENTRY_AMOUNT.items() if label in fields}
        if row["Amount"] and row not in amounts:
            amounts.append(row)
    return {"type": head.get("Case Type", ""), "status": head.get("Case Status", ""),
            "filed": head.get("File Date", ""), "parties": parties, "lien": lien,
            "amounts": amounts, "docket_released": released,
            **({"unread_parties": unread} if unread else {})}  # fmt: skip


def address(lines: Sequence[str]) -> dict[str, Any] | None:
    """['12 ELM ST', 'MARIETTA, OH 45750'] as an address row; None when the last line is not a
    city, state and ZIP."""
    m = _LAST_LINE.match(lines[-1].upper()) if lines else None
    if m is None:
        return None
    return normalized_address(" ".join(lines[:-1]) or None, m.group("city").strip(), m.group("st"),
                              m.group("zip"))  # fmt: skip


def court_level(court: str) -> str:
    k = key(court)
    return next((level for word, level in COURT_LEVEL_WORDS if word in k), "other")


def yearly_rate(a: Mapping[str, str]) -> Decimal | None:
    """The interest rate as a fraction ('8.00%', '24.990', 'PLUS INTEREST AT THE RATE OF 7%');
    None when it is stated per day or month, or not as a number."""
    if any(word in key(a["Per"]) for word in ("DAY", "DIEM", "MONTH")):
        return None
    m = _PERCENT.search(a["Interest"])
    return rate(m.group(1) if m else a["Interest"].strip() or None)


class CourtviewEservices(Adapter):
    """Base class; adapter_for() makes one subclass per county config."""

    source_id: ClassVar[str] = "courtview.base"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    record_kind: ClassVar[str] = "courtview_case"
    search_page: ClassVar[str] = "search.page"
    pii_fields: ClassVar[tuple[str, ...]] = ("name", "address")
    config: ClassVar[CourtviewConfig]

    def __init__(self, client: PoliteClient | None = None) -> None:
        params = source_params(self.source_id)
        self._transport: CookieTransport | None = None
        self._form: str | None = None  # the open session's Case Type form
        self._listed: dict[str, dict[str, str]] = {}  # case -> party name -> its kind, last search
        if client is None:
            self._transport = CookieTransport()
            # Meigs drops a connection now and then: retried, spaced further apart.
            client = PoliteClient(
                min_interval_s=float(params["min_interval_s"]), timeout_s=120.0, retries=4,
                backoff_s=10.0, transport=self._transport.get,
                post_transport=self._transport.post,
            )  # fmt: skip
        self.client = client

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id, "kind": "court", "jurisdiction": self.config.fips,
            "access_method": self.access_method, "base_url": self.config.base_url,
            "terms_url": t["url"], "terms_summary": str(t["summary"]),
            "terms_checked_on": t["checked_on"], "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }  # fmt: skip

    # -- fetching -------------------------------------------------------------------------
    def partitions(self) -> Iterator[dict[str, str]]:
        """One partition per day filed, first_day through index_lag_days ago."""
        last = self.client.now().astimezone(UTC).date() - timedelta(days=self.config.index_lag_days)
        day = self.config.first_day
        while day <= last:
            yield {"day": day.isoformat()}
            day += timedelta(days=1)

    def _body(self, resp: Response, what: str) -> str:
        page = resp.content.decode("utf-8", errors="replace")
        marker = challenge_marker(page)
        if marker is not None:
            raise ChallengeError(f"{self.source_id}: {marker} on {what}")
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} on {what}")
        return page

    def _get(self, page: str, link: str, what: str) -> str:
        url = urllib.parse.urljoin(self.config.base_url + page, html.unescape(link))
        return self._body(self.client.get(url), what)

    def _post(self, link: str, fields: Sequence[tuple[str, str]], what: str) -> str:
        url = urllib.parse.urljoin(self.config.base_url + "search.page", html.unescape(link))
        body = urllib.parse.urlencode(fields).encode()
        return self._body(self.client.post_bytes(url, body, FORM_TYPE), what)

    def _open_session(self) -> str:
        """Walks from the home page to the Case Type form, as the site's own links do."""
        if self._transport is not None:
            self._transport.jar.clear()
        self._get("", "", "home page")
        self._get("", "api/portal/PUBLIC", "portal")
        page = self._get("", "search.page?prtlCd=PUBLIC", "search page")
        if "navigatorAppName" in page:
            action = _ACTION.search(page)
            assert action is not None
            blank = [(html.unescape(n), "") for n in _INPUT.findall(page[action.start() :])]
            page = self._post(action.group(1), blank, "browser form")
        if self.config.department is not None:
            choose = _DEPARTMENT.search(page)
            if choose is None:
                raise RuntimeError(f"{self.source_id}: no Court Department choice")
            page = self._post(
                choose.group(1), [("sdeptCd", self.config.department)], "court department"
            )
        tab = _TAB.search(page)
        if tab is None:
            raise RuntimeError(f"{self.source_id}: no Case Type tab on the search page")
        form = search_form(self._get("search.page", tab.group(1), "Case Type tab"))
        if form is None:
            raise RuntimeError(f"{self.source_id}: no file date fields on the Case Type tab")
        return form

    def _submit(self, form: str, day: date) -> str:
        """The first result page for `day`."""
        select = _SELECT.search(form)
        codes = {v.strip(): v for v in map(html.unescape, _OPTION.findall(
            select.group(1) if select else ""))}  # fmt: skip
        missing = set(self.config.case_types) - set(codes)
        if missing:
            raise RuntimeError(f"{self.source_id}: case types not offered: {sorted(missing)}")
        stamp = f"{day:%m/%d/%Y}"
        fields = [(html.unescape(n), "") for n in _HIDDEN.findall(form)]
        if self.config.department is not None and 'name="sdeptCd"' in form:
            fields.append(("sdeptCd", self.config.department))
        fields += [("fileDateRange:dateInputBegin", stamp), ("fileDateRange:dateInputEnd", stamp)]
        fields += [("caseCd", codes[c]) for c in self.config.case_types]
        fields += [("statCd", " "), ("ptyCd", " "), ("submitLink", "Search")]
        action = _ACTION.search(form)
        assert action is not None
        page = self._post(action.group(1), fields, f"search {day}")
        if "Search Results" not in plain(page) or stamp not in page:
            raise RuntimeError(f"{self.source_id}: search {day} did not answer with its results")
        return page

    def search(self, day: date) -> dict[str, str]:
        """{case number: its link} for every case filed on `day`. A lapsed session is opened
        again once."""
        page = ""
        for attempt in range(SESSION_TRIES):
            try:
                if self._form is None:
                    self._form = self._open_session()
                page = self._submit(self._form, day)
                break
            except ChallengeError:
                raise
            except RuntimeError:
                self._form = None
                if attempt + 1 == SESSION_TRIES:
                    raise
        cases: dict[str, str] = {}
        self._listed = {}
        for _ in range(MAX_PAGES):
            for r in read_rows(page):
                if us_date(r["filed"]) != day:
                    raise RuntimeError(f"{self.source_id}: search {day} listed {r['filed']}")
                cases.setdefault(r["number"], r["link"])
                self._listed.setdefault(r["number"], {})[r["name"]] = r["kind"]
            more = _NEXT.search(page)
            if more is None:
                return cases
            page = self._get("searchresults.page", more.group(1), f"next page of {day}")
        raise RuntimeError(f"{self.source_id}: {day} has more than {MAX_PAGES} result pages")

    def case(self, number: str, link: str) -> dict[str, Any]:
        """The kept fields of one case, read from its page."""
        page = self._get("searchresults.page", link, f"case {number}")
        if "caseDetailHeader" not in page:
            self._form = None
            raise RuntimeError(f"{self.source_id}: no case page for {number}")
        return read_case(page, self._listed.get(number))

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (cases filed that day); limit (fixtures: the first N cases)."""
        day = date.fromisoformat(request.params["day"])
        limit = int(request.params["limit"]) if request.params.get("limit") else None
        listed = self.search(day)
        kept = []
        for number, link in sorted(listed.items())[:limit]:
            kept.append({"number": number, **self.case(number, link)})
        url = f"{self.config.base_url}{self.search_page}?filed={day.isoformat()}" + (
            f"&limit={limit}" if limit is not None else ""
        )
        body = {"day": day.isoformat(), "listed": len(listed), "cases": kept}
        return Fetched(self.source_id, url, self.client.now(), 200, canonical_json(body),
                       "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.record import pseudonym

        data = json.loads(content)
        for c in data["cases"]:
            for p in c["parties"]:
                p["name"] = pseudonym("name", p["name"])
                p["address"] = [pseudonym("address", x) for x in p["address"][:-1]] + [
                    x if _LAST_LINE.match(x.upper()) else pseudonym("address", x)
                    for x in p["address"][-1:]
                ]
        return canonical_json(data)

    def health(self) -> HealthReport:
        day = self.config.health_day
        try:
            cases = self.search(day)
        except (RuntimeError, OSError, ValueError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        return HealthReport(self.source_id, bool(cases), self.client.now(),
                            f"{len(cases)} liens filed {day}", ())  # fmt: skip

    # -- normalizing ----------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        for c in json.loads(fetched.content)["cases"]:
            yield from self._case(fetched, c)

    def _case(self, fetched: Fetched, c: Mapping[str, Any]) -> Iterator[NormalizedRow]:
        cfg = self.config
        number = text(c["number"])
        uid = f"oh.{cfg.county.lower()}:{number}"
        ctx = RecordContext(fetched, cfg.fips, number, self.record_kind, c)
        filed = us_date(c["filed"])
        yield ctx.source_record()
        yield ctx.fact(
            "court_case", case_uid=uid, court_id=f"oh.{cfg.county.lower()}.ccp",
            case_number_raw=number, case_number_norm=number, case_type=text(c["type"]) or None,
            nature_of_suit=None, filed_on=filed, closed_on=None, status=text(c["status"]) or None,
        )  # fmt: skip
        ids: dict[str, list[str]] = {role: [] for role in ROLES.values()}
        seen: set[tuple[str, str]] = set()
        for p in c["parties"]:
            role, ck = p["role"], clean(p["name"])
            if not ck or (role, ck) in seen:
                continue
            seen.add((role, ck))
            adr = address(p["address"])
            if adr is not None:
                yield NormalizedRow("address", adr)
            nc = classify(p["name"])
            party_id = stable_id(self.source_id, uid, role, ck)
            ids[role].append(party_id)
            yield ctx.fact(
                "party", party_id=party_id, raw_name=p["name"], party_kind=nc.party_kind,
                org_form=nc.org_form, org_name_norm=nc.org_name_norm,
                address_id=adr["address_id"] if adr else None,
            )  # fmt: skip
            yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)
        if c.get("unread_parties"):
            yield ctx.fact("data_issue", issue_code="party_role_unread", target_table="case_party",
                           detail={"case_uid": uid, "names": c["unread_parties"]})  # fmt: skip
        kind = next((t for t in cfg.case_types.values() if key(t.name) == key(c["type"])), None)
        if kind is None or filed is None:
            yield ctx.fact("data_issue", issue_code="case_category_unmapped",
                           target_table="court_case",
                           detail={"case_uid": uid, "category": text(c["type"])})  # fmt: skip
            return
        yield from self._judgments(ctx, uid, c, filed, kind, ids)

    def _judgments(
        self, ctx: RecordContext, uid: str, c: Mapping[str, Any], filed: date, kind: CaseType,
        ids: Mapping[str, list[str]],
    ) -> Iterator[NormalizedRow]:  # fmt: skip
        cfg, lien = self.config, c["lien"]
        number = uid.split(":", 1)[1]
        rendered = us_date(lien.get("Rendered Date") or lien.get("Tax Lien Rendered"))
        if rendered is not None and rendered > filed:
            yield ctx.fact("data_issue", issue_code="judgment_date_after_filing",
                           target_table="judgment",
                           detail={"case_uid": uid, "rendered": rendered.isoformat(),
                                   "filed": filed.isoformat()})  # fmt: skip
            rendered = None
        entered = rendered or filed
        amounts = c["amounts"] or [{"Amount": lien.get("Tax Amount", ""), "Interest": "",
                                    "Per": "", "Cost": ""}]  # fmt: skip
        # The labelled field where it is filled in; the docket's release entries where it is not.
        printed = [lien[k] for k in ("Released", "Tax Lien Released") if k in lien]
        released = [d for x in printed or c["docket_released"] if (d := us_date(x)) is not None]
        reference = f"{cfg.county} County Clerk of Courts {number}"
        for n, a in enumerate(amounts, start=1):
            jid = f"{uid}:J{n}"
            principal = dollars(a["Amount"])
            if principal is None:
                yield ctx.fact("data_issue", issue_code="judgment_amount_missing",
                               target_table="judgment", detail={"judgment_uid": jid})  # fmt: skip
            yield ctx.fact(
                "judgment", judgment_uid=jid, case_uid=uid, entered_on=entered,
                principal=principal, interest=None, costs=dollars(a["Cost"]),
                rate=yearly_rate(a), judgment_type=kind.judgment_type, lien_instrument_uid=None,
            )  # fmt: skip
            yield ctx.fact(
                "judgment_detail", judgment_uid=jid, entry_method="unknown",
                court_level=court_level(lien.get("Court", "")), service_method=None,
                served_on=None, defendant_appeared=None, defendant_represented=None,
                vacate_motion_on=None, vacate_result=None, appeal_filed_on=None,
                appeal_result=None,
            )  # fmt: skip
            for party_id in [x for role in OWED_BY for x in ids[role]]:
                yield ctx.fact(
                    "judgment_obligor", judgment_uid=jid, party_id=party_id, role="principal",
                    liability="unknown", liable_amount=None,
                )  # fmt: skip
            for party_id in [x for role in OWED_TO for x in ids[role]]:
                yield ctx.fact(
                    "claim_holder", claim_uid=jid, claim_kind="judgment",
                    holder_party_id=party_id, holder_type="original_creditor", held_from=entered,
                    via="original", via_uid=None, attorney_party_id=None,
                )  # fmt: skip
            yield ctx.fact(
                "judgment_lien_filing", judgment_uid=jid, county_fips=cfg.fips, venue="court",
                filing_kind="certificate", filed_on=filed, instrument_uid=None,
                index_reference=reference,
            )  # fmt: skip
            if released:
                yield ctx.fact(
                    "judgment_lien_filing", judgment_uid=jid, county_fips=cfg.fips, venue="court",
                    filing_kind="release", filed_on=max(released),
                    instrument_uid=None, index_reference=reference,
                )  # fmt: skip


def adapter_for(cfg: CourtviewConfig) -> type[CourtviewEservices]:
    return type(
        "Courtview_" + cfg.source_id.replace(".", "_"),
        (CourtviewEservices,),
        {"config": cfg, "source_id": cfg.source_id, "__module__": __name__},
    )


def all_courtview_adapters(directory: Path = COURTS_DIR) -> list[type[CourtviewEservices]]:
    return [adapter_for(load_config(p)) for p in config_paths(directory)]
