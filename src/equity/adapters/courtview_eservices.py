"""Ohio courts on CourtView eServices (equivant): civil judgments and judgment liens.

A court's portal (config/courts_state/oh.<court>.*.yaml, platform courtview_eservices) has a
public search of cases by filing date and case type, without an account. Each court decides
whether visitors must solve a CAPTCHA: the portal's own settings say so, and only a court whose
settings say no is read. The adapter reads that setting in every session and stops if it changes.

A session, as the portal's own page opens one:

    GET  search.page?prtlCd=PUBLIC    a form about the visitor's software; it is sent back with
                                      our own user agent and the rest left blank
    GET  api/portal/PUBLIC            the public portal's settings (the CAPTCHA switch)
    GET  search.page?prtlCd=PUBLIC    the search; its "Case Type" tab takes the filing dates
    (a clerk's portal of several courts asks for the court first: config `court`)
    POST that tab's form              cases filed on a day, 25 rows a page, one row per party
    GET  each case                    parties and addresses, the judgment, the docket

All pages of a day's list are read before a case is opened: after that the site answers a request
for the next page with an empty one. The rows read are checked against the site's own count
("Showing 126 to 136").

Two kinds of court (config `kind`):

* trial (municipal courts): the docket holds one "CIVIL JUDGMENT INFORMATION" entry per judgment
  with labelled lines: amount, court costs, type (default, consent), date, for whom and against
  whom. An entry of type SATISFACTION, or a docket line "SATISFACTION OF JUDGMENT FILED", is a
  satisfied event on the day it was filed. In a case with several judgments the entry does not
  say which one was satisfied: no event is made (data_issue 'satisfaction_unmatched').
  An entry whose sides cannot be tied to the case's parties is not kept (data_issue
  'judgment_sides_unread'). The same entry printed twice is kept once.
* liens (Courts of Common Pleas, case type CJ or JD): each case is one certificate of judgment filed
  with the clerk, which makes the judgment a lien on the debtor's land in the county (Ohio
  R.C. 2329.02). The page gives the court and the day the judgment was rendered, its amount,
  interest and costs, and the day the lien was released (a satisfied event). A state tax lien
  (case type TL) states a tax amount instead, or none (Allen County). Auglaize County prints a
  certificate as a table; Allen County writes it out in a docket entry, in one of two forms, and
  tells a release by a docket line as well.

Not read or not kept (data minimization): criminal, traffic, domestic relations and appeal cases
are never asked for; birth dates, attorneys, aliases, payments and tax account numbers are not
kept, nor the free-text payment terms. Child support and court-cost creditors (config
`excluded_creditors`) are counted, not kept.

Partitions: one per day the cases were filed. A judgment entered later on a case filed earlier
appears when that day is fetched again (a refresh), not before.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator, Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import urlencode, urljoin

from equity.adapters.base import NormalizedRow
from equity.adapters.caselook import (
    ABOUT,
    ATTR,
    COURTS_DIR,
    INPUT,
    LONG_NUMBER,
    CaseLook,
    CaseLookConfig,
    SessionLost,
    config_paths,
    day_of,
    entry_method,
    load_config,
    money,
    percent,
    text,
)
from equity.adapters.http import USER_AGENT
from equity.adapters.rows import RecordContext, canonical_json
from equity.matching.orgs import clean

PLATFORM = "courtview_eservices"
SEARCH = "search.page?prtlCd=PUBLIC"
RESULTS = "searchresults.page"  # the address the links ("?x=...") of a session are read from
FORM_POST = {"Content-Type": "application/x-www-form-urlencoded"}

_FORM = re.compile(r'(?s)<form\b[^>]*action="([^"]*)"[^>]*>(.*?)</form>')
_LINK = re.compile(r'(?s)<a\b[^>]*href="(\?x=[^"]+)"[^>]*>(.*?)</a>')
# A case number is "2024 CJ 0012" or "JD 2024 0012"; it is the text of one link in each row.
NUMBER_FORM = r"(?:\d{4} [A-Z]+|[A-Z]+ \d{4}) \S+"
_ROW = re.compile(
    r'<td id="grid~row-\d+~cell-\d+"(?:(?!</td>).)*?'
    r'<a\b[^>]*href="(\?x=[^"]+)"[^>]*>((?:(?!</a>).)*)</a>',
    re.DOTALL,
)
_DEPARTMENT = re.compile(
    r'(?s)<select\b[^>]*name="sdeptCd"[^>]*wicketAjaxPost\(\'([^\']+)\'.*?</select>'
)
_OPTION = re.compile(r'(?s)<option\b[^>]*value="([^"]*)"[^>]*>(.*?)</option>')
_SHOWING = re.compile(r"Showing (\d+) to (\d+)")
_NEXT = re.compile(r"id=\"nextPaginationLink\"[^>]*wicketAjaxGet\('([^']+)'")
_HEADER = re.compile(
    r"Case Type:(.*?)Case Status:(.*?)File Date:\s*(\d{1,2}/\d{1,2}/\d{4})", re.DOTALL
)
_PARTY = re.compile(
    r'(?s)<span class="pty-name[^>]*>(.*?)</span>\s*<span class="pty-cd[^>]*>(.*?)</span>'
    r'(.*?)(?=<span class="pty-name|<div class="full-case-disp-panel"|\Z)'
)
_STREET = re.compile(r'(?s)<div class="addrLn\d">(.*?)</div>')
_CITY = re.compile(r'(?s)<div class="state-city-zip">(.*?)</div>')
_DOCKET = re.compile(
    r'(?s)<td>\s*(\d{1,2}/\d{1,2}/\d{4})\s*</td><td class="formattedText">(.*?)</td>'
)
_LIEN = re.compile(r'(?s)class="judgementTbl"(.*?)(?=class="judgementTbl"|id="dktInfo"|\Z)')
_PAIR = re.compile(r'(?s)<li class="lienLabel">(.*?)</li>\s*<li class="lienInfo">(.*?)</li>')
_AWARDS = re.compile(r'(?s)<table[^>]*summary="Table displaying the Judgments.*?</table>')
_TABLE_ROW = re.compile(r'(?s)<tr class="row\w+">(.*?)</tr>')
_CELL = re.compile(r"(?s)<td\b[^>]*>(.*?)</td>")
_ENTRY_LABEL = re.compile(
    r"(?<!\S)(Court|County|St|Rendered Dt|Case #|Foreign #|Execution #|Jdgmt Amt|Interest|Per"
    r"|From Date|Cost|Filed|Rels Dt):"
)
_ATTORNEY = re.compile(r"(?m)^.*\(Attorney\) on behalf of .*$")
AWARD_COLUMNS = ["Amount", "Interest", "Per", "From Date", "Cost"]

_SATISFIED = re.compile(
    r"^(?:OFFICIAL\s+|NOTICE\s+OF\s+)?SATISFACTION(?:\s+OF\s+JUDGE?MENT)?\s+FILED\b", re.IGNORECASE
)
_RELEASED = re.compile(
    r"^(?:NOTICE\s+OF\s+)?(?:RELEASE\s+AND\s+SATISFACTION|SATISFACTION\s+AND\s+RELEASE|RELEASE"
    r"|SATISFACTION)\s+OF\s+(?:JUDGE?MENT|LIEN)\b.*\bFILED\b",
    re.IGNORECASE,
)
_ANNUAL = re.compile(r"^(?:ANNUM|ANNUAL|YEAR)?$", re.IGNORECASE)
CREDITOR_SIDES = ("CREDITOR",)
DEBTOR_SIDES = ("DEBTOR",)


def letters(name: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", name.upper())


def result_page(page: str) -> tuple[int, int, dict[str, str], str | None]:
    """(first row, last row, case number -> link, link of the next page) of a list page."""
    said = _SHOWING.search(page)
    if said is None:
        raise SessionLost("not a result page")
    first, last = int(said.group(1)), int(said.group(2))
    links = [(text(said), html.unescape(link)) for link, said in _ROW.findall(page)]
    rows = [(number, link) for number, link in links if re.fullmatch(NUMBER_FORM, number)]
    if len(rows) != last - first + 1:
        raise SessionLost(f"{len(rows)} rows read of rows {first} to {last}")
    cases: dict[str, str] = {}
    for number, link in rows:
        cases.setdefault(number, link)
    after = _NEXT.search(page)
    return first, last, cases, html.unescape(after.group(1)) if after else None


def judgment_entry(day: str, raw: str) -> dict[str, str] | None:
    """The labelled lines of a "CIVIL JUDGMENT INFORMATION" docket entry; None for others."""
    lines = [" ".join(x.split()) for x in html.unescape(re.sub(r"<[^>]+>", "\n", raw)).split("\n")]
    found: dict[str, str] = {}
    last = ""
    for line in lines:
        label, colon, value = line.partition(":")
        if colon and label in ("Judgment Amount", "Court Costs", "Judgment Type", "Judgment Date",
                               "Judgment For", "Judgment Against"):  # fmt: skip
            found[label], last = value.strip(), label
        elif colon and re.fullmatch(r"[A-Z][A-Za-z]+( [A-Z][a-z]+)?", label):
            last = ""  # a label that is not kept (terms, balances, referee)
        elif line and last in ("Judgment For", "Judgment Against"):
            found[last] += " ; " + line  # a second party on its own line
    if "Judgment Type" not in found:
        return None
    return {"day": day, "type": found["Judgment Type"].upper(),
            "date": found.get("Judgment Date", ""), "amount": found.get("Judgment Amount", ""),
            "costs": found.get("Court Costs", ""), "for": found.get("Judgment For", ""),
            "against": found.get("Judgment Against", "")}  # fmt: skip


def liens(page: str) -> list[dict[str, Any]]:
    """The certificates of judgment (or tax liens) a case page prints."""
    out = []
    for block in _LIEN.findall(page):
        fields = {text(k): text(v) for k, v in _PAIR.findall(block)}
        awards = []
        for table in _AWARDS.findall(block):
            heads = [text(x) for x in re.findall(r"(?s)<th\b.*?</th>", table)]
            if heads != AWARD_COLUMNS:
                raise RuntimeError(f"the award table has changed: {heads}")
            for row in _TABLE_ROW.findall(table):
                awards.append(dict(zip(AWARD_COLUMNS, map(text, _CELL.findall(row)), strict=True)))
        out.append({
            "court": fields.get("Court", ""), "county": fields.get("County", ""),
            "rendered": fields.get("Rendered Date", ""), "case": fields.get("Case #", ""),
            "released": fields.get("Released", ""), "tax_amount": fields.get("Tax Amount", ""),
            "tax_rendered": fields.get("Tax Lien Rendered", ""),
            "tax_released": fields.get("Tax Lien Released", ""), "awards": awards,
        })  # fmt: skip
    return out


def lien_entry(raw: str) -> dict[str, Any] | None:
    """A certificate of judgment written out in a docket entry (Allen County), as liens() reads
    the table of other courts; None for other entries and for a form left blank."""
    said = html.unescape(re.sub(r"<[^>]+>", "", raw))
    if said.startswith("Court:") and "Jdgmt Amt:" in said:  # filed until about 2023
        said = re.sub(r"(?m)^(Title|Attorney):.*$", "", said)
        parts = _ENTRY_LABEL.split(said)
        old = {k: " ".join(v.split()) for k, v in zip(parts[1::2], parts[2::2], strict=True)}
        found = {"court": old["Court"], "county": old.get("County", ""),
                 "case": old.get("Case #", ""), "rendered": old.get("Rendered Dt", ""),
                 "released": old.get("Rels Dt", "")}  # fmt: skip
        award = [old["Jdgmt Amt"], old.get("Interest", ""), old.get("Per", ""),
                 old.get("From Date", ""), old.get("Cost", "")]  # fmt: skip
    elif said.startswith("RENDERED DATE:") and "JUDGMENT AMOUNT:" in said:
        new = {k: v.strip() for k, _, v in (x.partition(":") for x in said.split("\n"))}
        case, _, court = new.get("ORIGINAL CASE", "").partition(" ")
        if case in ("CV", "CVF", "CVG", "CVI"):  # a number with spaces: the court is what follows
            m = re.match(r"([A-Z]+ \d{4} \d+)\s*(.*)", new["ORIGINAL CASE"])
            case, court = (m.group(1), m.group(2)) if m else (new["ORIGINAL CASE"], "")
        found = {"court": court.strip(), "county": "", "case": case,
                 "rendered": new["RENDERED DATE"], "released": ""}  # fmt: skip
        award = [new["JUDGMENT AMOUNT"], new.get("INTEREST", ""), new.get("PER", ""),
                 new.get("INTEREST START DATE", ""), new.get("TOTAL COST", "")]  # fmt: skip
    else:
        return None
    if not award[0]:
        return None
    return {**found, "tax_amount": "", "tax_rendered": "", "tax_released": "",
            "awards": [dict(zip(AWARD_COLUMNS, award, strict=True))]}  # fmt: skip


def case_page(number: str, page: str) -> dict[str, Any]:
    """What is kept of a case page."""
    head = _HEADER.search(text(page))
    if head is None or number not in text(page):
        raise SessionLost("not the page of the case asked for")
    parties = []
    for name, side, rest in _PARTY.findall(page):
        city = _CITY.search(rest)
        parties.append({
            "side": text(side).lstrip("- ").strip(), "name": text(name), "outcome": "",
            "address": " ".join(filter(None, map(text, _STREET.findall(rest)))),
            "city": text(city.group(1)).replace(" ,", ",").strip(", ") if city else "",
        })  # fmt: skip
    judgments, docket, written = [], [], list[dict[str, Any]]()
    for day, raw in _DOCKET.findall(page):
        entry = judgment_entry(day, raw)
        lien = lien_entry(raw)
        if entry is not None:
            judgments.append(entry)
        elif lien is not None:
            if lien not in written:
                written.append(lien)
        elif ABOUT.search(line := text(_ATTORNEY.sub("", raw))):
            line = re.sub(r"\s*Receipt: \d+\s+Date: \S+$", "", line)
            docket.append({"day": day, "text": LONG_NUMBER.sub("#", line)})
    return {"number": number, "filed": head.group(3), "status": head.group(2).strip(),
            "cause": "", "judged": next((j["date"] for j in judgments if money(j["amount"])), ""),
            "parties": parties, "judgments": judgments, "docket": docket,
            "liens": liens(page) or written}  # fmt: skip


def rate_of(award: Mapping[str, str]) -> Decimal | None:
    """'9%' a year -> 0.09; a rate per anything else, or '*' (statutory), -> None."""
    said = award["Interest"].rstrip("% ")
    return percent(said) if _ANNUAL.match(award["Per"]) else None


class CourtViewEServices(CaseLook):
    """Base class; adapter_for() makes one subclass per court config."""

    source_id: ClassVar[str] = "courtview_eservices.base"
    pii_fields: ClassVar[tuple[str, ...]] = ("name", "address", "city", "text", "for", "against")
    max_rows: ClassVar[int | None] = None  # every page of a day's list is read

    # -- fetching ---------------------------------------------------------------------------
    def _url(self, link: str) -> str:
        return urljoin(self.config.base_url, link)

    def _open(self) -> list[tuple[str, str]]:
        """A session with the "Case Type" search open: its address and the fields it sends."""
        page = self._get(self._url(SEARCH))
        form = _FORM.search(page)
        if form is None or "navigatorUserAgent" not in form.group(2):
            raise SessionLost("no visitor form")
        names = [dict(ATTR.findall(tag)).get("name") for tag in INPUT.findall(form.group(2))]
        fields = {n: "" for n in names if n}
        fields |= {"navigatorUserAgent": USER_AGENT, "navigatorCookieEnabled": "true",
                   "navigatorJavaEnabled": "false"}  # fmt: skip
        self._page(self.client.post_form(self._url(html.unescape(form.group(1))), fields))
        settings = json.loads(self.client.get(self._url("api/portal/PUBLIC")).content)
        if settings.get("recaptchaInd") is not False or settings.get("isActive") is False:
            raise RuntimeError(f"{self.source_id}: the public search now asks for a CAPTCHA; stop")
        page = self._get(self._url(SEARCH))
        if picker := _DEPARTMENT.search(page):  # a clerk's portal of several courts
            courts = {text(name): html.unescape(v) for v, name in _OPTION.findall(picker.group(0))}
            if self.config.court not in courts:
                raise RuntimeError(f"{self.source_id}: the portal does not offer the court")
            page = self._page(self.client.post_form(
                self._url("search.page" + html.unescape(picker.group(1))),
                {"sdeptCd": courts[self.config.court]},
            ))  # fmt: skip
        tab = next((link for link, name in _LINK.findall(page) if text(name) == "Case Type"), None)
        if tab is None:
            raise SessionLost("no case type search")
        page = self._get(self._url("search.page" + html.unescape(tab)))
        form = next((f for f in _FORM.finditer(page) if "fileDateRange" in f.group(2)), None)
        if form is None:
            raise RuntimeError(f"{self.source_id}: the search form has changed")
        options = re.findall(r'<option\b[^>]*value="([^"]*)"', form.group(2))
        offered = {html.unescape(c).strip(): html.unescape(c) for c in options}
        if missing := set(self.config.case_types) - set(offered):
            raise RuntimeError(f"{self.source_id}: case types not offered: {sorted(missing)}")
        hidden = [(n, "") for n in re.findall(r'name="([^"]*_hf_0)"', form.group(2))]
        anything = [(n, " ") for n in re.findall(r'<select\b[^>]*name="([^"]+)"', form.group(2))
                    if n != "caseCd"]  # fmt: skip
        return [("action", "search.page" + html.unescape(form.group(1))), *hidden,
                *(("caseCd", offered[c]) for c in self.config.case_types),
                *anything, ("submitLink", "Search")]  # fmt: skip

    def day_cases(self, day: date) -> tuple[int, dict[str, str]]:
        """(rows listed, case number -> link) for the cases filed on a day."""
        if self._form is None:
            self._form = self._open()
        (_, action), *fields = self._form
        said = f"{day:%m/%d/%Y}"
        body = urlencode([("fileDateRange:dateInputBegin", said),
                          ("fileDateRange:dateInputEnd", said), *fields])  # fmt: skip
        page = self._page(self.client.post_bytes(self._url(action), body.encode(), FORM_POST))
        if "No records found" in page:
            return 0, {}
        total, cases, after = 0, dict[str, str](), "first"
        while after:
            if total:
                page = self._get(self._url(RESULTS + after))
            first, last, found, link = result_page(page)
            if first != total + 1:
                raise SessionLost(f"rows {first} to {last} after row {total}")
            total, after = last, link or ""
            for number, address in found.items():
                cases.setdefault(number, address)
        return total, cases

    def wanted(self, number: str) -> bool:
        return self.case_type(number) in self.config.case_types

    def case_type(self, number: str) -> str:
        if not re.fullmatch(NUMBER_FORM, number):
            raise RuntimeError(f"{self.source_id}: a case number of an unknown form")
        return next(word for word in number.split() if word.isalpha())

    def read_case(self, number: str, link: str) -> dict[str, Any]:
        return case_page(number, self._get(self._url(RESULTS + link)))

    def excluded(self, case: Mapping[str, Any]) -> bool:
        if self.case_type(case["number"]) == "TL":
            return False  # a state tax lien is the State's own claim
        owed_to = [p["name"] for p in case["parties"]
                   if p["side"].upper() in (*CREDITOR_SIDES, "PLAINTIFF")]  # fmt: skip
        return any(rx.search(clean(n)) for rx in self.config.excluded_creditors for n in owed_to)

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        # The base class replaces names, addresses and the words of docket lines; a judgment's
        # "For" and "Against" lines are written again from the replaced names.
        real, data = json.loads(content), json.loads(super().scrub_fixture(content))
        for before, after in zip(real["cases"], data["cases"], strict=True):
            pairs = list(zip(before["parties"], after["parties"], strict=True))
            for j, out in zip(before["judgments"], after["judgments"], strict=True):
                for side in ("for", "against"):
                    line = letters(j[side])
                    out[side] = " ; ".join(
                        f"{new['name']} - {new['side']}" for old, new in pairs
                        if len(letters(old["name"])) > 2 and letters(old["name"]) in line
                    )  # fmt: skip
        return canonical_json(data)

    # -- normalizing ------------------------------------------------------------------------
    def _trial(self, ctx: RecordContext, case: Mapping[str, Any]) -> Iterator[NormalizedRow]:
        yield ctx.source_record()
        entries: list[dict[str, str]] = []
        for j in case["judgments"]:
            same = {k: v for k, v in j.items() if k != "day"}
            if money(j["amount"]) and day_of(j["date"]) and all(
                same != {k: v for k, v in e.items() if k != "day"} for e in entries
            ):  # fmt: skip
                entries.append(j)
        jids: list[str] = []
        seen: set[tuple[str, str]] = set()
        for n, j in enumerate(entries, start=1):
            debtors, creditors = self.named(case, j["against"]), self.named(case, j["for"])
            entered, amount = day_of(j["date"]), money(j["amount"])
            if not debtors or entered is None:
                yield ctx.fact(
                    "data_issue", issue_code="judgment_sides_unread", target_table="judgment",
                    detail={"case": case["number"], "judgment": n, "type": j["type"]},
                )  # fmt: skip
                continue
            jid = f"{self.case_uid(case)}:J{n}"
            for row in self._case(ctx, case, debtors, creditors, jid):
                # A second judgment repeats neither the case nor the parties it shares.
                if (key := (row.table, repr(sorted(row.row.items())))) not in seen:
                    seen.add(key)
                    yield row
            jids.append(jid)
            yield from self._money(ctx, case, jid, entered, amount, money(j["costs"]), None)
            small = self.case_type(case["number"]) == "CVI"
            yield self._detail(ctx, jid, "small_claims" if small else self.config.court_level,
                               entry_method([j["type"]]))  # fmt: skip
        done = [day_of(j["day"]) for j in case["judgments"] if j["type"] == "SATISFACTION"]
        for x in case["docket"]:
            if _SATISFIED.search(x["text"]) and "PARTIAL" not in x["text"].upper():
                done.append(day_of(x["day"]))
        if done and len(jids) == 1:
            yield ctx.fact("judgment_event", judgment_uid=jids[0], event="satisfied",
                           event_date=min(d for d in done if d), amount=None)  # fmt: skip
        elif done and jids:
            yield ctx.fact("data_issue", issue_code="satisfaction_unmatched",
                           target_table="judgment_event",
                           detail={"case": case["number"], "judgments": len(jids)})  # fmt: skip

    def named(self, case: Mapping[str, Any], said: str) -> list[Any]:
        """The parties of the case that a judgment's "For" or "Against" line names."""
        line = letters(said)
        return [p for p in case["parties"] if len(letters(p["name"])) > 2
                and letters(p["name"]) in line]  # fmt: skip

    def _certificate(self, ctx: RecordContext, case: Mapping[str, Any]) -> Iterator[NormalizedRow]:
        yield ctx.source_record()
        filed = day_of(case["filed"])
        parties = [p for p in case["parties"] if clean(p["name"])]
        debtors = [p for p in parties if p["side"].upper() in DEBTOR_SIDES]
        creditors = [p for p in parties if p["side"].upper() in CREDITOR_SIDES]
        if filed is None or not debtors:
            code = "judgment_sides_unread" if filed else "judgment_date_missing"
            yield ctx.fact("data_issue", issue_code=code, target_table="judgment",
                           detail={"case": case["number"]})  # fmt: skip
            return
        lien = case["liens"][0] if case["liens"] else None
        awards = lien["awards"] if lien else []
        tax = money(lien["tax_amount"]) if lien else None
        # One award per certificate; several are kept without an amount rather than added up.
        award = awards[0] if len(awards) == 1 and len(case["liens"]) == 1 else None
        amount = (money(award["Amount"]) if award else None) or tax or None
        rendered = day_of(lien["rendered"]) or day_of(lien["tax_rendered"]) if lien else None
        entered = rendered if rendered is not None and rendered <= filed else filed
        jid = f"{self.case_uid(case)}:J1"
        named = {
            **case,
            "judged": f"{entered:%m/%d/%Y}",
            "cause": "STATE TAX" if self.case_type(case["number"]) == "TL" else "",
        }
        yield from self._case(ctx, named, debtors, creditors, jid)
        yield from self._money(ctx, case, jid, entered, amount,
                               money(award["Cost"]) if award else None,
                               rate_of(award) if award else None)  # fmt: skip
        yield self._detail(ctx, jid, self.config.court_level, "unknown")
        if amount is None:
            yield ctx.fact("data_issue", issue_code="judgment_amount_unread",
                           target_table="judgment",
                           detail={"judgment_uid": jid, "awards": len(awards)})  # fmt: skip
        # The judgment the certificate is of: its court and case number, as printed.
        of = f" (of {lien['court']} {lien['case']})" if lien and lien["case"] else ""
        yield ctx.fact(
            "judgment_lien_filing", judgment_uid=jid, county_fips=self.config.fips, venue="court",
            filing_kind="certificate", filed_on=filed, instrument_uid=None,
            index_reference=f"{self.config.name} {case['number']}{of}",
        )  # fmt: skip
        released = day_of(lien["released"]) or day_of(lien["tax_released"]) if lien else None
        if released is None:
            days = [day_of(x["day"]) for x in case["docket"] if _RELEASED.search(x["text"])
                    and not re.search(r"PARTIAL|\bAS TO\b", x["text"], re.IGNORECASE)]  # fmt: skip
            released = min((d for d in days if d), default=None)
        if released is not None:
            yield ctx.fact("judgment_event", judgment_uid=jid, event="satisfied",
                           event_date=released, amount=None)  # fmt: skip


def adapter_for(cfg: CaseLookConfig) -> type[CourtViewEServices]:
    return type(
        "CourtView_" + cfg.source_id.replace(".", "_"), (CourtViewEServices,),
        {"config": cfg, "source_id": cfg.source_id, "__module__": __name__},
    )  # fmt: skip


def all_courtview_eservices_adapters(
    directory: Path = COURTS_DIR,
) -> list[type[CourtViewEServices]]:
    return [adapter_for(load_config(p)) for p in config_paths(directory, PLATFORM)]
