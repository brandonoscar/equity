"""Ohio courts on Benchmark (Pioneer Technology Group): judgments by the day a case was filed.

A court's site (config/courts_state/oh.<court>.<...>.yaml, platform benchmark_courts) has a public
search by filing date and court type, without an account. Every page loads Google's reCAPTCHA
library; whether a visitor must solve one is each court's choice, and shows as a box on the form.
Courts with a box are not read, and the adapter stops if one appears.

    GET  Home.aspx/Search               the form: hidden fields and the court types offered
    POST CourtCase.aspx/CaseSearch      cases filed on a day; the answer holds an empty table, or
                                        the case itself when there is only one. Asked twice: the
                                        day's end includes the next midnight, which is where the
                                        next day's cases without a time are
    POST Search.aspx/CaseSearch         the table's rows, 100 at a time: one per party, with the
                                        party's side, the case number, its status and its link
    GET  CourtCase.aspx/DetailsSummary  one case: type, filing date, parties and addresses
    GET  CourtCase.aspx/CaseDockets     its docket entries by day

Links belong to the session whose search made them.

Two kinds of court (config `kind`):

* liens (courts of common pleas): certificates of judgment, which make a judgment a lien on the
  debtor's land in the county (ORC 2329.02). No page prints an amount (it is only in the scanned
  certificate, which is not read), so the judgment is kept without one. Warren County's pages
  show no address either, so its list of rows is all that is read; the docket is opened only for
  a closed certificate, for the day it was released. Columbiana's and Wayne's case pages are
  read for the addresses (config `addresses`). Wayne files certificates among other
  miscellaneous cases, so only the case types that match config `causes` are kept.
* trial (municipal and county courts): a judgment is a docket entry that says who won, with the
  amount, costs and interest it states. An entry that grants a judgment without an amount is kept
  for a money claim only (data_issue 'judgment_amount_unread', with the amount claimed); in an
  eviction it is for possession alone unless it is on the second cause. The debtors are the
  parties on the other side (data_issue 'judgment_sides_assumed' when they are several, since
  the entry names no one).

Not read or not kept (data minimization): criminal and traffic cases are never asked for; birth
dates, attorneys, judges, employers, aliases and payments are not kept; of the docket only the
lines about a claim's amount, a judgment or its release. Child support and court-cost creditors
(config `excluded_creditors`) are counted, not kept.

Partitions: one per day the cases were filed. A judgment entered later on a case filed earlier
appears when that day is fetched again (a refresh), not before.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import urlencode, urljoin

import yaml

from equity.adapters.base import NormalizedRow
from equity.adapters.caselook_courts import (
    ATTR,
    COURTS_DIR,
    INPUT,
    LONG_NUMBER,
    CaseLook,
    CaseLookConfig,
    SessionLost,
    config_paths,
    day_of,
    load_config,
    money,
    percent,
    text,
)
from equity.adapters.http import Response
from equity.adapters.rows import RecordContext
from equity.matching.orgs import clean

PLATFORM = "benchmark_courts"
PAGE = 100  # rows asked for at a time
AJAX = {"X-Requested-With": "XMLHttpRequest",
        "Content-Type": "application/x-www-form-urlencoded"}  # fmt: skip

# A CAPTCHA box or picture on the page; the library's own script tag alone is not one.
_BOX = re.compile(
    r'(?i)g-recaptcha|h-captcha|cf-turnstile|<div id="WebCaptcha"|CaptchaImage|'
    r'<input[^>]*name="captcha"|just a moment'
)
_FORM = re.compile(r'(?s)<form[^>]*class="searchform".*?</form>')
_TYPES = re.compile(r'(?s)<select[^>]*id="courTypes"[^>]*>(.*?)</select>')
_OPTION = re.compile(r'(?s)<option[^>]*value="([^"]*)"[^>]*>(.*?)</option>')
_HEAD = re.compile(r"(?s)<th\b([^>]*)>")
_LINK = re.compile(r'href="([^"]*/CourtCase\.aspx/Details/(\d+)\?digest=([^"&]+)[^"]*)"')
_FOUND = re.compile(r">\s*Cases Found\s*</div>\s*(\d+)")
_CID = re.compile(r"var cid = (\d+)")
_DIGEST = re.compile(r"var caseDigest = '([^']+)'")
_NUMBER = re.compile(r"var caseNumber = '([^']+)'")
_FIELD = re.compile(
    r"(?s)(Case Type|Status|Clerk File Date):\s*</[^>]+>\s*(?:<[^>/][^>]*>\s*)*([^<]*)<"
)
_PARTIES = re.compile(r'(?s)<table[^>]*id="gridParties".*?</table>')
_TR = re.compile(r"(?s)<tr\b[^>]*>(.*?)</tr>")
_TH = re.compile(r"(?s)<th\b[^>]*>(.*?)</th>")
_TD = re.compile(r"(?s)<td\b[^>]*>(.*?)</td>")
_BR = re.compile(r"(?i)<br\s*/?>")
_DAY = re.compile(r"\d{1,2}/\d{1,2}/\d{4}")
_CODE = re.compile(r"(?:\d{4}|\d{2})? ?([A-Z][A-Z -]*?) ?\d+(?: [A-Z]{1,2})?")

_ABOUT = re.compile(
    r"JUDGE?MENT|SATISF|RELEASE|VACAT|AMOUNT CLAIMED|COMPLAINT FILED IN THE AMT", re.IGNORECASE
)
_AMOUNT = r"\$\s*([\d,]+(?:\.\d\d)?)"
# What the clerks type. Columbiana: "Judgment Docket Entry (001) Judgment For Plaintiff by Default
# Damages : $1,082.94"; "COURT ORDERS THAT THE DEFENDANT PAY THE PLAINTIFF $3000.00". Wayne:
# "JUDGMENT GRANTED IN FAVOR OF PLAINTIFF IN THE AMOUNT OF $163.76 PLUS COURT COSTS".
_STATED = (
    re.compile(
        r"JUDGE?MENT FOR (?:THE )?(?:PLAINTIFF|DEFENDANT)\b(?:(?!\$).)*?DAMAGES\s*:\s*" + _AMOUNT
    ),
    re.compile(r"JUDGE?MENT\b(?:(?!\$|CLAIM).)*?\b(?:AMOUNT|SUM|AMT)\s+OF\s+" + _AMOUNT),
    re.compile(r"\bPAY (?:TO )?(?:THE )?PLAINTIFFS?\b(?:(?!\$).){0,40}" + _AMOUNT),
)
_WON = re.compile(
    r"(?:\bFAVOR OF|\bJUDGE?MENT (?:GRANTED )?(?:FOR|TO)|\bPAY(?: TO)?) (?:THE )?"
    r"(PLAINTIFF|PLT|PLTF|DEFENDANT|DEFT?)\b"
)
_KIND = r"(?:DEFAULT|CONSENT|COGNOVIT|AGREED|AGREED/CONSENT|SUMMARY)"
_GRANTED = re.compile(
    rf"^(?:{_KIND} )?JUDGE?MENT (?:ENTRY )?GRANTED\b"
    rf"|^{_KIND} JUDGE?MENT ENTRY(?: GRANTED| FILED)?\W*$"
    rf"|^ENTRY (?:FOR|OF|GRANTING) {_KIND} JUDGE?MENT\b"
    r"|\bSECOND CAUSE\b.*\bJUDGE?MENT GRANTED TO (?:THE )?PLAINTIFF"
)
_NOT_ONE = re.compile(
    r"^(?:FILED |PLAINTIFF'?S? |DEFENDANT'?S? |AMENDED )*(?:MOTION|PRECIPE|PRAECIPE|"
    r"NOTICE|COP(?:Y|IES)|AFFIDAVIT|CERTIFICATE|HEARING|AMOUNT CLAIMED|"
    r"COMPLAINT|SATISFACTION|RELEASE)\b"
    r"|GARNISH|PROPOSED|FEE ASSESSED"
)
_CLAIMED = re.compile(
    r"\b(?:AMOUNT CLAIMED|COMPLAINT FILED IN THE AMT OF)\W+(?:IS |OF )?" + _AMOUNT, re.IGNORECASE
)
_RATE = re.compile(r"(\d{1,2}(?:\.\d+)?)\s*%")
_COSTS = re.compile(r"\bCOSTS OF " + _AMOUNT)
_SATISFIED = re.compile(
    r"^(?:NOTICE OF |OFFICIAL )*SATISFACTION(?: OF JUDGE?MENT\b.*|(?: FILED)?\W*)$"
    r"|^JUDGE?MENT (?:IS )?SATISFIED\b", re.IGNORECASE,
)  # fmt: skip
_VACATED = re.compile(r"^JUDGE?MENT (?:IS |HEREBY )*VACATED\b", re.IGNORECASE)
_RELEASED = re.compile(r"\bJUDGE?MENT\b.*\bRELEASED\b|^(?:RELEASE|SATISFACTION) OF\b.*"
                       r"\b(?:LIEN|JUDGE?MENT)\b", re.IGNORECASE)  # fmt: skip
# Words a docket line keeps in a test fixture; any other word becomes TEST.
_WORDS = re.compile(
    r"(?:a|against|agreed|amount|amt|and|annum|as|at|by|case|certificate|certificates|claimed|"
    r"cognovit|complaint|consent|copies|copy|cost|costs|court|damages|def|default|defendants?|"
    r"dismissed|docket|entry|favor|filed|for|from|granted|hearing|in|int|interest|is|issued|"
    r"judge?ment|lien|motion|notice|of|on|or|pay|per|plaintiffs?|plt|pltf|plus|precipe|rate|"
    r"release|released|s|same|satisfaction|satisfied|signed|state|sum|summary|that|the|to|"
    r"vacated|with)", re.IGNORECASE,
)  # fmt: skip
# The second cause of an eviction is the money owed; the first is possession of the property.
_SECOND = re.compile(r"\bSECOND CAUSE\b", re.IGNORECASE)
_POSSESSION = re.compile(r"FORCIBLE|EVICT|ESCROW|DETAIN", re.IGNORECASE)
_SMALL = re.compile(r"SMALL CLAIM|\(SC\)", re.IGNORECASE)


@dataclass(frozen=True)
class BenchmarkConfig(CaseLookConfig):
    addresses: bool = True  # whether the case page is worth opening for a lien
    causes: re.Pattern[str] | None = None  # the case types kept, where a court type mixes them


def load(path: Path) -> BenchmarkConfig:
    base = load_config(path)
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    causes = re.compile(d["causes"]) if d.get("causes") else None
    return BenchmarkConfig(**vars(base), addresses=bool(d["addresses"]), causes=causes)


# -- pages ----------------------------------------------------------------------------------
def side_of(said: str) -> str:
    """'PRIMARY DEF.' or 'DEBTOR' -> 'Defendant'; '' for judges, attorneys, employers and others."""
    word = said.upper()
    if re.search(r"ATT|JUDGE", word):
        return ""
    if re.search(r"\bDEF|\bDEBTOR", word):
        return "Defendant"
    return "Plaintiff" if re.search(r"\bPL(?:AIN|T)|\bCREDITOR", word) else ""


def listed_party(row: Mapping[str, Any]) -> dict[str, str] | None:
    """The party of a result row; None for an alias or someone who is not a side."""
    name, side = text(row["1"]), side_of(text(row["2"]))
    if not side or not name or name.endswith("(Alias)"):
        return None
    return {"side": side, "name": name, "address": "", "city": "", "outcome": ""}


def summary(page: str) -> dict[str, Any]:
    """Type, filing day and parties of a case's summary."""
    grid = _PARTIES.search(page)
    fields = {label: text(value) for label, value in _FIELD.findall(page)}
    if grid is None or "Clerk File Date" not in fields:
        raise SessionLost("not a case summary")
    head = [text(x) for x in _TH.findall(grid.group(0))]
    at = {name: head.index(name) for name in ("Type", "Party Name", "Address") if name in head}
    if not {"Type", "Party Name"} <= set(at):
        raise RuntimeError("the table of parties has changed")
    parties = []
    for tr in _TR.findall(grid.group(0)):
        cells = _TD.findall(tr)
        side = side_of(text(cells[at["Type"]])) if len(cells) > at["Party Name"] else ""
        # Aliases are listed in their own block under the name.
        name = text(cells[at["Party Name"]].split("</a>")[0]) if side else ""
        if not name:
            continue
        lines = [text(x) for x in _BR.split(cells[at["Address"]])] if "Address" in at else []
        lines = [x for x in lines if x]
        city = lines.pop() if lines and re.search(r"\b[A-Z]{2}\s+\d{5}", lines[-1]) else ""
        parties.append({"side": side, "name": name, "address": " ".join(lines), "city": city,
                        "outcome": ""})  # fmt: skip
    return {"filed": fields["Clerk File Date"], "cause": fields.get("Case Type", ""),
            "status": fields.get("Status", ""), "parties": parties}  # fmt: skip


def docket(page: str) -> list[dict[str, str]]:
    """The entries about a claim's amount, a judgment or its release, oldest first."""
    if ">Entry" not in re.sub(r"\s+", "", page):
        raise SessionLost("not a docket")
    out = []
    for tr in _TR.findall(page):
        cells = [text(x) for x in _TD.findall(tr)]
        day = next((x for x in cells[:-1] if _DAY.fullmatch(x)), None)
        if day and _ABOUT.search(cells[-1]):
            out.append({"day": day, "text": LONG_NUMBER.sub("#", cells[-1])[:1500]})
    return out[::-1]


def judgment(line: str) -> dict[str, Any] | None:
    """What a docket entry states of a judgment it enters; None when it enters none."""
    said = " ".join(line.upper().split())
    if _NOT_ONE.search(said):
        return None
    stated = next((m for rx in _STATED if (m := rx.search(said))), None)
    if stated is None and not _GRANTED.search(said):
        return None
    won = _WON.search(said)
    lost = won is not None and won.group(1).startswith("DEF")
    if lost and stated is None:
        return None  # the claim failed: nobody owes anything
    after = said[stated.end() :] if stated else ""
    rate, costs = _RATE.search(after), _COSTS.search(after)
    how = next((m for w, m in (("DEFAULT", "default"), ("CONSENT", "consent"),
                               ("COGNOVIT", "confession"), ("AGREED", "agreed"),
                               ("SUMMARY", "summary")) if w in said),
               "unknown")  # fmt: skip
    return {
        "amount": money(stated.group(1)) if stated else None, "how": how,
        "defendant_won": lost, "for_money": bool(stated or _SECOND.search(said)),
        "rate": percent(rate.group(1)) if rate else None,
        "costs": money(costs.group(1)) if costs else None,
    }  # fmt: skip


class BenchmarkCourt(CaseLook):
    """Base class; adapter_for() makes one subclass per court config."""

    source_id: ClassVar[str] = "benchmark_courts.base"
    config: ClassVar[BenchmarkConfig]
    max_rows: ClassVar[int | None] = None  # every row of a day is read
    plain_words: ClassVar[re.Pattern[str]] = _WORDS
    _rows: dict[str, list[dict[str, str]]]  # case number -> parties the list shows
    _status: dict[str, str]

    # -- fetching ---------------------------------------------------------------------------
    def _url(self, path: str) -> str:
        return urljoin(self.config.base_url, path)

    def _page(self, r: Response) -> str:
        page = r.content.decode("utf-8", "replace")
        if _BOX.search(page):
            raise RuntimeError(f"{self.source_id}: the site now shows a CAPTCHA; stop")
        if r.status != 200:
            raise SessionLost(f"HTTP {r.status}")
        return page

    def _open(self) -> list[tuple[str, str]]:
        """A new session: the search form's hidden fields, with our court types."""
        if self.cookies is not None:
            self.cookies.clear()
        page = self._get(self._url("Home.aspx/Search"))
        form, types = _FORM.search(page), _TYPES.search(page)
        if form is None or types is None:
            raise SessionLost("no search form")
        offered = {text(name): value for value, name in _OPTION.findall(types.group(1))}
        if missing := set(self.config.case_types) - set(offered):
            raise RuntimeError(f"{self.source_id}: court types not offered: {sorted(missing)}")
        fields = {}
        for tag in INPUT.findall(form.group(0)):
            a = {k: html.unescape(v) for k, v in ATTR.findall(tag)}
            if a.get("type") == "hidden" and a.get("name"):
                fields[a["name"]] = a.get("value", "")
        if not {"openedFrom", "openedTo", "courtTypes"} <= set(fields):
            raise RuntimeError(f"{self.source_id}: the search form has changed")
        fields |= {"type": "All",
                   "courtTypes": ",".join(offered[c] for c in self.config.case_types)}  # fmt: skip
        return list(fields.items())

    def day_cases(self, day: date) -> tuple[int, dict[str, str]]:
        """(rows listed, case number -> "id digest") for the cases filed on a day.

        The site searches from midnight to the next midnight, both included, so a day's answer
        also holds the next day's cases that carry no time. That midnight alone is asked for
        too, and its cases are left to their own day.
        """
        total, cases = self._listed(day, day)
        if cases:
            rows, status = self._rows, self._status
            _, next_day = self._listed(day + timedelta(days=1), day)
            self._rows, self._status = rows, status
            cases = {number: link for number, link in cases.items() if number not in next_day}
        return total, cases

    def _listed(self, first: date, last: date) -> tuple[int, dict[str, str]]:
        """What the site lists from `first` 00:00 to the midnight that ends `last`."""
        if self._form is None:
            self._form = self._open()
        opened, to = (f"{d.month}/{d.day}/{d.year}" for d in (first, last))
        fields = {**dict(self._form), "openedFrom": opened, "openedTo": to}
        r = self.client.post_form(self._url("CourtCase.aspx/CaseSearch"), fields)
        page = self._page(r)
        self._rows, self._status = {}, {}
        found = _FOUND.search(page)
        if found and int(found.group(1)) == 0:
            return 0, {}
        if 'id="gridSearchResults"' not in page:
            only = [rx.search(page) for rx in (_NUMBER, _CID, _DIGEST)]
            if not all(only):
                raise SessionLost("not a result page")
            number, cid, digest = (html.unescape(m.group(1)) for m in only if m)
            return 1, {text(number): f"{cid} {digest}"}
        columns = _HEAD.findall(page)
        order = next((i for i, a in enumerate(columns) if "caseNumberCol" in a), None)
        if order is None:
            raise RuntimeError(f"{self.source_id}: the table of results has changed")
        cases: dict[str, str] = {}
        total, seen = 1, 0
        while seen < total:
            got = self._table(len(columns), order, seen)
            total = int(got["recordsTotal"])
            for row in got["data"]:
                link = _LINK.search(html.unescape(str(row["3"])))
                number = text(row["3"])
                if link is None or not number:
                    raise SessionLost("a result row without its case")
                cases.setdefault(number, f"{link.group(2)} {link.group(3)}")
                self._status[number] = text(row["4"]).upper()
                if (p := listed_party(row)) and p not in self._rows.setdefault(number, []):
                    self._rows[number].append(p)
            if len(got["data"]) != min(PAGE, total - seen):
                raise SessionLost(f"{len(got['data'])} rows after row {seen} of {total}")
            seen += len(got["data"])
        return total, cases

    def _table(self, columns: int, order: int, start: int) -> Any:
        ask = {"draw": str(start // PAGE + 1), "start": str(start), "length": str(PAGE),
               "search[value]": "", "search[regex]": "false",
               "order[0][column]": str(order), "order[0][dir]": "desc"}  # fmt: skip
        for i in range(columns):
            ask |= {f"columns[{i}][data]": str(i), f"columns[{i}][name]": "",
                    f"columns[{i}][searchable]": "true", f"columns[{i}][orderable]": "true",
                    f"columns[{i}][search][value]": "",
                    f"columns[{i}][search][regex]": "false"}  # fmt: skip
        url = self._url("Search.aspx/CaseSearch")
        page = self._page(self.client.post_bytes(url, urlencode(ask).encode(), AJAX))
        try:
            return json.loads(page)
        except ValueError as exc:
            raise SessionLost("not a table of results") from exc

    def wanted(self, number: str) -> bool:
        return True  # only the config's court types are asked for

    def case_type(self, number: str) -> str:
        m = _CODE.fullmatch(number)
        if m is None:
            raise RuntimeError(f"{self.source_id}: a case number of an unknown form")
        return re.sub(r"[ -]", "", m.group(1))

    def _part(self, name: str, link: str) -> str:
        cid, digest = link.split(" ", 1)
        return self._get(self._url(f"CourtCase.aspx/{name}/{cid}?digest={digest}"))

    def read_case(self, number: str, link: str) -> dict[str, Any]:
        status = self._status.get(number, "")
        case: dict[str, Any] = {"number": number, "judged": "", "docket": []}
        liens = self.config.kind == "liens"
        if liens and not self.config.addresses and self._rows.get(number):
            case |= {"filed": "", "cause": "", "status": status, "parties": self._rows[number]}
        else:
            case |= summary(self._part("DetailsSummary", link))
        if not liens or case["status"].upper() != "OPEN":
            case["docket"] = docket(self._part("CaseDockets", link))
        entered = [(x["day"], j) for x in case["docket"] if (j := judgment(x["text"]))]
        if not liens and entered:
            case["judged"] = entered[0][0]
        return case

    def _day(self, day: date, limit: int, read: dict[str, Any], failed: Any) -> Any:
        body = super()._day(day, limit, read, failed)
        for case in body["cases"]:
            case["filed"] = case["filed"] or f"{day:%m/%d/%Y}"  # a certificate read off the list
            if day_of(case["filed"]) not in (day, None):
                raise RuntimeError(f"{self.source_id}: {day}: a case filed on another day")
        if (causes := self.config.causes) is not None:
            of_type = [c for c in body["cases"] if causes.search(c["cause"])]
            body["left_out"]["other_type"] = len(body["cases"]) - len(of_type)
            body["cases"] = of_type
        return body

    # -- normalizing ------------------------------------------------------------------------
    def _certificate(self, ctx: RecordContext, case: Mapping[str, Any]) -> Iterator[NormalizedRow]:
        yield ctx.source_record()
        filed = day_of(case["filed"])
        debtors = [p for p in case["parties"] if p["side"] == "Defendant" and clean(p["name"])]
        if filed is None or not debtors:
            code = "judgment_date_missing" if filed is None else "judgment_sides_unread"
            yield ctx.fact("data_issue", issue_code=code, target_table="judgment",
                           detail={"case": case["number"]})  # fmt: skip
            return
        creditors = [p for p in case["parties"] if p["side"] == "Plaintiff" and clean(p["name"])]
        jid = f"{self.case_uid(case)}:J1"
        yield from self._case(ctx, case, debtors, creditors, jid)
        yield from self._money(ctx, case, jid, filed, None, None, None)
        yield self._detail(ctx, jid, self.config.court_level, "unknown")
        yield ctx.fact(
            "judgment_lien_filing", judgment_uid=jid, county_fips=self.config.fips, venue="court",
            filing_kind="certificate", filed_on=filed, instrument_uid=None,
            index_reference=f"{self.config.name} {case['number']}",
        )  # fmt: skip
        for x in case["docket"]:
            if _RELEASED.search(x["text"]):
                yield ctx.fact("judgment_event", judgment_uid=jid, event="satisfied",
                               event_date=day_of(x["day"]), amount=None)  # fmt: skip
                break

    def _trial(self, ctx: RecordContext, case: Mapping[str, Any]) -> Iterator[NormalizedRow]:
        yield ctx.source_record()
        found = [(day_of(x["day"]), j) for x in case["docket"] if (j := judgment(x["text"]))]
        stated: list[tuple[date | None, dict[str, Any]]] = []
        for day, j in found:
            # The magistrate's and the judge's entries state one judgment twice.
            if j["amount"] and all(j["amount"] != other["amount"] for _, other in stated):
                stated.append((day, j))
        if not stated:
            eviction = _POSSESSION.search(case["cause"])
            stated = [x for x in found if x[1]["for_money"] or not eviction][:1]
        sides = {s: [p for p in case["parties"] if p["side"] == s and clean(p["name"])]
                 for s in ("Defendant", "Plaintiff")}  # fmt: skip
        jids: list[str] = []
        seen: set[tuple[str, str]] = set()
        for n, (day, j) in enumerate(stated, start=1):
            debtors, creditors = sides["Defendant"], sides["Plaintiff"]
            if j["defendant_won"]:
                debtors, creditors = creditors, debtors
            if not debtors or day is None:
                yield ctx.fact("data_issue", issue_code="judgment_sides_unread",
                               target_table="judgment",
                               detail={"case": case["number"], "judgment": n})  # fmt: skip
                continue
            jid = f"{self.case_uid(case)}:J{n}"
            for row in self._case(ctx, case, debtors, creditors, jid):
                # A second judgment repeats neither the case nor the parties it shares.
                if (key := (row.table, repr(sorted(row.row.items())))) not in seen:
                    seen.add(key)
                    yield row
            jids.append(jid)
            yield from self._money(ctx, case, jid, day, j["amount"], j["costs"], j["rate"])
            small = _SMALL.search(case["cause"]) or self.case_type(case["number"]) == "CVI"
            yield self._detail(ctx, jid, "small_claims" if small else self.config.court_level,
                               j["how"])  # fmt: skip
            if len(debtors) > 1:
                yield ctx.fact(
                    "data_issue", issue_code="judgment_sides_assumed",
                    target_table="judgment_obligor",
                    detail={"judgment_uid": jid, "outcomes": []},
                )  # fmt: skip
            if j["amount"] is None:
                claimed = self.claimed(case)
                yield ctx.fact(
                    "data_issue", issue_code="judgment_amount_unread", target_table="judgment",
                    detail={"judgment_uid": jid, "claimed": str(claimed) if claimed else None},
                )  # fmt: skip
        yield from self._ends(ctx, case, jids)

    def claimed(self, case: Mapping[str, Any]) -> Decimal | None:
        """The amount the complaint asks for, as the docket gives it."""
        said = (m for x in case["docket"] if (m := _CLAIMED.search(x["text"])))
        first = next(said, None)
        return money(first.group(1)) if first else None

    def _ends(
        self, ctx: RecordContext, case: Mapping[str, Any], jids: list[str]
    ) -> Iterator[NormalizedRow]:
        for event, rx in (("satisfied", _SATISFIED), ("vacated", _VACATED)):
            days = [d for x in case["docket"] if rx.search(x["text"])
                    and "PARTIAL" not in x["text"].upper() and (d := day_of(x["day"]))]  # fmt: skip
            if days and len(jids) == 1:
                yield ctx.fact("judgment_event", judgment_uid=jids[0], event=event,
                               event_date=min(days), amount=None)  # fmt: skip
            elif days and jids:
                yield ctx.fact("data_issue", issue_code="satisfaction_unmatched",
                               target_table="judgment_event",
                               detail={"case": case["number"], "judgments": len(jids)})  # fmt: skip


def adapter_for(cfg: BenchmarkConfig) -> type[BenchmarkCourt]:
    return type(
        "Benchmark_" + cfg.source_id.replace(".", "_"), (BenchmarkCourt,),
        {"config": cfg, "source_id": cfg.source_id, "__module__": __name__},
    )  # fmt: skip


def all_benchmark_courts_adapters(directory: Path = COURTS_DIR) -> list[type[BenchmarkCourt]]:
    return [adapter_for(load(p)) for p in config_paths(directory, PLATFORM)]
