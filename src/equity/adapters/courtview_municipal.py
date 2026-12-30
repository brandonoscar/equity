"""Municipal courts on CourtView eServices (equivant): civil judgments by the day a case was filed.

A court's portal (config/courts_state/oh.<court>.municipal_civil_judgments.yaml, platform
courtview_municipal) has a public search by filing date and case type, without an account.
Judgment liens on the same software (Courts of Common Pleas) are courtview_eservices.py's; a
municipal court prints its judgments otherwise, in the docket. Each court decides whether visitors
must solve a CAPTCHA, and its portal's own settings say so: the adapter reads them in every
session and stops if the CAPTCHA is on.

A session, as the portal's own page opens one:

    GET  search.page?prtlCd=PUBLIC    a form about the visitor's software; it is sent back with
                                      our own user agent and the rest left blank
    GET  api/portal/PUBLIC            the public portal's settings (the CAPTCHA switch)
    GET  search.page?prtlCd=PUBLIC    the search; its "Case Type" tab takes the filing dates
    POST that tab's form              cases filed on a day, 25 rows a page, one row per party
    GET  each case                    parties and addresses, the judgment, the docket

All pages of a day's list are read before a case is opened: after that the site answers a request
for the next page with an empty one. The rows read are checked against the site's own count
("Showing 126 to 136").

The docket holds one "CIVIL JUDGMENT INFORMATION" entry per judgment with labelled lines: amount,
court costs, type (default, consent), date, for whom and against whom. An entry of type
SATISFACTION, or a docket line "SATISFACTION OF JUDGMENT FILED", is a satisfied event on the day it
was filed. In a case with several judgments the entry does not say which one was satisfied: no
event is made (data_issue 'satisfaction_unmatched'). An entry whose sides cannot be tied to the
case's parties is not kept (data_issue 'judgment_sides_unread'). The same entry printed twice is
kept once.

A clerk can stop writing that entry: Auglaize's did about September 2024. A case without one is
read from the docket lines that file a judgment, dated the day they were filed (docket_judgments):

* a default, consent or agreed judgment entry, or an entry that gives the plaintiff judgment or a
  sum of money, is a judgment against the defendants it names, or all of them when it names none;
* "JUDGMENT ENTRY FILED." alone does not say who won. It is a judgment against the defendant when
  there is one defendant (or the line names one) and the docket also holds a certificate of
  judgment, a notice to the judgment debtor or a satisfaction. Otherwise it is not kept
  (data_issue 'judgment_sides_unread');
* most lines print no amount: the judgment is kept without one (data_issue
  'judgment_amount_unread'). In an eviction it may be for possession alone, so none is kept.

Not read or not kept (data minimization): criminal and traffic cases are never asked for; birth
dates, attorneys, aliases, payments and the free-text payment terms are not kept. Child support
and court-cost creditors (config `excluded_creditors`) are counted, not kept.

Partitions: one per day the cases were filed. A judgment entered later on a case filed earlier
appears when that day is fetched again (a refresh), not before.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator, Mapping
from datetime import date
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import urlencode, urljoin

from equity.adapters.base import NormalizedRow
from equity.adapters.caselook_courts import (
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
    text,
)
from equity.adapters.http import USER_AGENT
from equity.adapters.rows import RecordContext, canonical_json
from equity.matching.orgs import clean

PLATFORM = "courtview_municipal"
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
_SHOWING = re.compile(r"Showing (\d+) to (\d+)")
_NEXT = re.compile(r"id=\"nextPaginationLink\"[^>]*wicketAjaxGet\('([^']+)'")
# When a day's rows fill the last page, its "Next" link leads to an empty page: the page the
# pager says it is on is its last, the row count is blank and "Next" is no longer a link.
_EMPTY_LAST = re.compile(
    r'(?s)<div class="data-table-status" id="\w+">\s*</div>.*?'
    r'<option selected="selected" value="\d+">(\d+)</option>\s*</select>\s*'
    r'<span class="btn btn-link" id="nextPaginationLink">'
)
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
_ATTORNEY = re.compile(r"(?m)^.*\(Attorney\) on behalf of .*$")
SATISFIED = re.compile(
    r"^(?:OFFICIAL\s+|NOTICE\s+OF\s+)?SATISFACTION(?:\s+OF\s+JUDGE?MENT(?:\s+AND\s+COURT\s+COSTS)?)?"
    r"\s+FILED\b", re.IGNORECASE)  # fmt: skip
# A docket line that files a judgment, and how it says the judgment came about.
_FILES = re.compile(
    r"^(?:FAX:\s*)?(?:(?:(?:DEFAULT|CONSENT|AGREED)\s+)?JUDGE?MENT\s+ENTRY\b"
    r"|ENTRY\s+(?:FOR|OF|GRANTING)\s+DEFAULT\s+JUDGE?MENT\b"
    r"|JOURNAL\s+ENTRY\s+(?:FILED\.?\s*)?\(\s*(?:JUDGE?MENT\s+BY\s+DEFAULT|DEFAULT\s+JUDGE?MENT)\b"
    r"|JOURNAL\s+ENTRY\b.*?\bPLAINTIFFS?\s+RECOVERS?\s+(?:OF|FROM)\b)", re.IGNORECASE)  # fmt: skip
_HOW = re.compile(
    r"\b(DEFAULT|CONSENT|AGREED)\s+JUDGE?MENT\b|\bJUDGE?MENT\s+BY\s+(DEFAULT)\b", re.IGNORECASE
)
_WON = re.compile(
    r"\bPLAINTIFFS?\s+RECOVERS?\b|\bIN\s+FAVOR\s+OF\s+(?:THE\s+)?PLAINTIFFS?\b"
    r"|\b(?:JUDGE?MENT|AWARDED|GRANTED|RENDERED)\s+(?:TO|FOR)\s+(?:THE\s+)?PLAINTIFFS?\b",
    re.IGNORECASE)  # fmt: skip
_LOST = re.compile(
    r"\b(?:DENIED|OVERRULED|VACAT\w*|SET\s+ASIDE|DISMISS\w*"
    r"|(?:FOR|IN\s+FAVOR\s+OF)\s+(?:THE\s+)?DEFENDANTS?)\b", re.IGNORECASE)  # fmt: skip
_SUM = re.compile(r"\b(?:SUM|AMOUNT)\s+OF\s+\$\s*([\d,]+(?:\.\d\d)?)", re.IGNORECASE)
_ONLY = re.compile(r"\bAS\s+TO\b(.*?)(?:\bONLY\b|\bFILED\b|$)", re.IGNORECASE)
# What a clerk files only when somebody owes on a judgment.
_OWED = re.compile(
    r"^CERTIFICATE\s+OF\s+JUDGE?MENT\s+(?:ISSUED|RETURNED)\b"
    r"|\bNOTICES?\s+TO\s+JUDGE?MENT\s+DEBTOR\b", re.IGNORECASE)  # fmt: skip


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


def ends_before(page: str, number: int) -> bool:
    """Whether `page` is the empty page a full last page links to, as page `number`."""
    said = _EMPTY_LAST.search(page)
    return said is not None and int(said.group(1)) == number and not _ROW.search(page)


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


def says_name(line: str, name: str) -> bool:
    """Whether a docket line has every word of a party's name, in any order, initials aside."""
    said, words = (re.findall(r"[A-Z0-9]+", x.upper().replace("'", "")) for x in (line, name))
    return any(len(w) > 1 for w in words) and {w for w in words if len(w) > 1} <= set(said)


def docket_judgments(
    parties: list[dict[str, str]], docket: list[tuple[str, str]]
) -> list[dict[str, str]]:
    """The judgments that docket lines (day, words) file, in the shape of judgment_entry.
    `against` is blank when the docket does not tell who owes."""
    owing = [p for p in parties if p["side"].upper().startswith("DEFENDANT")]
    owed = [p for p in parties if p["side"].upper().startswith("PLAINTIFF")]
    proved = any(_OWED.search(line) or SATISFIED.search(line) for _, line in docket)
    out: list[dict[str, str]] = []
    for day, line in docket:
        how, lost = _HOW.search(line), _LOST.search(line)
        won = how or _WON.search(line)
        if not _FILES.search(line) or (lost and not won):
            continue
        only = _ONLY.search(line)
        named = [p for p in owing if says_name(only.group(1) if only else line, p["name"])]
        against = named if named or only else owing
        if lost or not (won or (proved and len(against) == 1)):
            against = []
        sums = set(_SUM.findall(line))
        kind = next(g for g in how.groups() if g).upper() if how else ""
        entry = {
            "day": day, "type": f"{kind} JUDGMENT".strip(), "date": day,
            "amount": sums.pop() if len(sums) == 1 else "", "costs": "", "read_from": "docket",
            "for": " ; ".join(f"{p['name']} - {p['side']}" for p in owed),
            "against": " ; ".join(f"{p['name']} - {p['side']}" for p in against),
        }  # fmt: skip
        # The same judgment filed again: the line that prints the amount is the one kept.
        again = (n for n, e in enumerate(out) if e["against"] == entry["against"]
                 and (not e["amount"] or entry["amount"] in ("", e["amount"])))  # fmt: skip
        same = next(again, None)
        if same is None:
            out.append(entry)
        elif entry["amount"] and not out[same]["amount"]:
            out[same] = entry
    return out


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
    judgments, docket = [], []
    lines: list[tuple[str, str]] = []
    for day, raw in _DOCKET.findall(page):
        entry = judgment_entry(day, raw)
        if entry is not None:
            judgments.append(entry)
            continue
        lines.append((day, line := text(_ATTORNEY.sub("", raw))))
        if ABOUT.search(line):
            line = re.sub(r"\s*Receipt: \d+\s+Date: \S+$", "", line)
            docket.append({"day": day, "text": LONG_NUMBER.sub("#", line)})
    if not any(money(j["amount"]) for j in judgments):
        judgments += docket_judgments(parties, lines)
    judged = (j["date"] for j in judgments if money(j["amount"]) or "read_from" in j)
    return {"number": number, "filed": head.group(3), "status": head.group(2).strip(),
            "cause": "", "judged": next(judged, ""),
            "parties": parties, "judgments": judgments, "docket": docket}  # fmt: skip


class CourtViewMunicipal(CaseLook):
    """Base class; adapter_for() makes one subclass per court config."""

    source_id: ClassVar[str] = "courtview_municipal.base"
    pii_fields: ClassVar[tuple[str, ...]] = ("name", "address", "for", "against")
    max_rows: ClassVar[int | None] = None  # every page of a day's list is read

    # -- fetching ---------------------------------------------------------------------------
    def _url(self, link: str) -> str:
        return urljoin(self.config.base_url, link)

    def _open(self) -> list[tuple[str, str]]:
        """A session with the "Case Type" search open: its address and the fields it sends."""
        # With the last session's cookies the site skips the visitor form.
        if self.cookies is not None:
            self.cookies.clear()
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
        total, pages, cases, after = 0, 0, dict[str, str](), "first"
        while after:
            pages += 1
            if total:
                page = self._get(self._url(RESULTS + after))
                if ends_before(page, pages):
                    break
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

    def small_claims(self, number: str) -> bool:
        return self.case_type(number) == "CVI"

    def method(self, judgment_type: str) -> str:
        """judgment_detail.entry_method for a judgment's printed type."""
        return entry_method([judgment_type])

    def excluded(self, case: Mapping[str, Any]) -> bool:
        owed_to = [p["name"] for p in case["parties"]
                   if p["side"].upper() in ("PLAINTIFF",)]  # fmt: skip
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
            if (money(j["amount"]) or "read_from" in j) and day_of(j["date"]) and all(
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
            if amount is None:
                yield ctx.fact(
                    "data_issue", issue_code="judgment_amount_unread", target_table="judgment",
                    detail={"case": case["number"], "judgment": n, "type": j["type"]},
                )  # fmt: skip
                if self.case_type(case["number"]) == "CVG":
                    continue  # an eviction: it may be for possession alone
            jid = f"{self.case_uid(case)}:J{n}"
            for row in self._case(ctx, case, debtors, creditors, jid):
                # A second judgment repeats neither the case nor the parties it shares.
                if (key := (row.table, repr(sorted(row.row.items())))) not in seen:
                    seen.add(key)
                    yield row
            jids.append(jid)
            yield from self._money(ctx, case, jid, entered, amount, money(j["costs"]), None)
            small = self.small_claims(case["number"])
            yield self._detail(ctx, jid, "small_claims" if small else self.config.court_level,
                               self.method(j["type"]))  # fmt: skip
        done = [day_of(j["day"]) for j in case["judgments"] if j["type"] == "SATISFACTION"]
        for x in case["docket"]:
            if SATISFIED.search(x["text"]) and "PARTIAL" not in x["text"].upper():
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


def adapter_for(cfg: CaseLookConfig) -> type[CourtViewMunicipal]:
    return type(
        "CourtView_" + cfg.source_id.replace(".", "_"), (CourtViewMunicipal,),
        {"config": cfg, "source_id": cfg.source_id, "__module__": __name__},
    )  # fmt: skip


def all_courtview_municipal_adapters(
    directory: Path = COURTS_DIR,
) -> list[type[CourtViewMunicipal]]:
    return [adapter_for(load_config(p)) for p in config_paths(directory, PLATFORM)]
