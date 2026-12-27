"""Clark County (NV) justice courts outside Las Vegas: civil judgments by the day a case was filed.

One CourtView portal (equivant, an older version than courtview_municipal.py reads) serves the
justice courts of Henderson, North Las Vegas, Boulder, Bunkerville, Goodsprings, Laughlin,
Mesquite, Moapa, Moapa Valley and Searchlight. Las Vegas Justice Court is not on it.

A session, as the portal's own pages open one:

    GET  home.page                    the notice, with its "accept the terms and search" button
    POST that button                  a form about the visitor's software; it is sent back with
                                      our own user agent and the rest left blank
    POST the page size menu           100 rows a page
    GET  the "Case Type" tab          a form: filed from, filed to, at most five case types
    POST that form                    cases filed on a day, one row per party
    GET  each case                    parties, the docket

A list stops at 250 rows and says "of 250": it is then asked for again one case type at a time,
and a single type that still reaches 250 by its plaintiffs only (about one row a case). If that
reaches 250 too it is read from both ends, by case number up and then down: the site sorts before it
cuts, so two lists that share a case hold every case. If they share none the day is an error, never
a short list.

The docket holds one "PARTY JUDGMENT INFORMATION" entry per judgment with labelled lines: judgment
amount, attorney fees, court costs, type, date, for whom and against whom. principal is the
judgment amount; costs are the court costs and the attorney fees together. Entries of the same
heading about a writ have no judgment type and are not judgments; nor is one "deferred" after
mediation, which is held back while the debtor pays. Events come from other docket
lines ("SATISFACTION OF JUDGMENT FILED").

North Las Vegas shows no docket, and a few cases elsewhere have no such entry. Their judgment is
the case's disposition ("DEFAULT JUDGMENT FOR PLAINTIFF", with its date): principal is empty
(data_issue 'judgment_amount_missing'), the type is 'other' unless it was by default or by consent,
and every defendant is an obligor (data_issue 'judgment_sides_assumed' when there are several). A
disposition for a defendant, or one set aside later, is no judgment. The case's Action, kept as its
nature of suit, says the size of the claim ("CIVIL 2500 OR LESS/$74 FILING FEE").

The page prints no party addresses. A defendant's is the one the court's own summons names: the
docket entry of its service, under the party's name. North Las Vegas therefore has none.

Not read or not kept (data minimization): criminal, traffic, eviction and constable cases are never
asked for; attorneys, aliases, telephone numbers, service details and payments are not kept.

Partitions: one per day the cases were filed. A judgment entered later on a case filed earlier
appears when that day is fetched again (a refresh), not before.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterator, Mapping, Sequence
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import urlencode

import yaml

from equity.adapters.base import NormalizedRow
from equity.adapters.caselook_courts import (
    ABOUT,
    ATTR,
    COURTS_DIR,
    INPUT,
    LONG_NUMBER,
    CaseLookConfig,
    SessionLost,
    config_paths,
    day_of,
    entry_method,
    load_config,
    money,
    text,
)
from equity.adapters.courtview_municipal import (
    FORM_POST,
    RESULTS,
    SATISFIED,
    CourtViewMunicipal,
    letters,
)
from equity.adapters.http import USER_AGENT
from equity.adapters.rows import RecordContext
from equity.matching.orgs import clean

PLATFORM = "nv_clark_justice"
MAX_TYPES = 5  # "No more than 5 Case Types may be selected."
ROW_CAP = 250
PLAINTIFFS = "PLNTF"

_FORM = re.compile(r'(?s)<form\b[^>]*action="([^"]*)"[^>]*>(.*?)</form>')
_MOVED = re.compile(r'(?s)<a\b[^>]*href="([^"]+)"[^>]*>\s*this link\s*</a>')
_BEGIN = re.compile(r"wicketSubmitFormById\('(\w+)',\s*'([^']+)',\s*'linkFrag:beginButton'")
_PAGE_SIZE = re.compile(r"(?s)<select\b[^>]*name=\"topSearchPanel:pageSize\"[^>]*?"
                        r"wicketAjaxPost\('([^']+)'")  # fmt: skip
_TAB = re.compile(
    r'(?s)<a\b[^>]*href="(\?x=[^"]+)"[^>]*>(?:(?!</a>).)*?Case Type\s*(?:</\w+>\s*)*</a>'
)
_SHOWING = re.compile(r"Showing (\d+) to (\d+) of (\d+)")
_ROW = re.compile(
    r'<td id="grid~row-\d+~cell-\d+"(?:(?!</td>).)*?'
    r'<a\b[^>]*href="(\?x=[^"]+)"[^>]*>((?:(?!</a>).)*)</a>',
    re.DOTALL,
)
_NEXT = re.compile(r'<a\b[^>]*href="(\?x=[^"]+)"[^>]*title="Go to next page"')
_SORT = re.compile(
    r'<th class="[^"]*\.caseNumber"[^>]*aria-sort="(\w+)"[^>]*>\s*<a\b[^>]*href="(\?x=[^"]+)"'
)
NUMBER = re.compile(r"\d{2}([A-Z]+)\d+\w*")
_HEADER = re.compile(
    r'(?s)<li class="caseHdrLabel[^>]*>(.*?)</li>\s*<li class="caseHdrInfo[^>]*>(.*?)</li>'
)
_DISPOSITIONS = re.compile(r'(?s)<div id="dispositionInfo".*?<tbody>(.*?)</tbody>')
_DISPOSITION = re.compile(
    r"(?s)<tr\b[^>]*>\s*<td[^>]*>(.*?)</td>\s*<td[^>]*>\s*(\d{1,2}/\d{1,2}/\d{4})\s*</td>"
)
_DEFERRED = re.compile(r"\bDEFER")  # held back while the debtor pays: not entered
_NOT_AWARDED = re.compile(
    r"\bNO JUDGMENT|\bDEFER|DISMISS|DENIED|SATISF|TRANSF|FOR (?:THE )?(?:DEFENDANT|TENANT)"
)
_UNDONE = re.compile(r"VACAT|SET(?:TING)? ASIDE")
_PARTY = re.compile(r'(?s)<div class="ptyInfoLabel">(.*?)</div>\s*<div class="ptyType">(.*?)</div>')
_DOCKET = re.compile(
    r'(?s)<td>\s*(\d{1,2}/\d{1,2}/\d{4})\s*</td>\s*<td class="formattedText">(.*?)</td>'
)
_ATTORNEY = re.compile(r"(?m)^\s*Attorney:.*$")
_LABELS = {"Judgment Amount": "amount", "Attorney Fees": "fees", "Court Costs": "costs",
           "Judgment Type": "type", "Judgment Date": "date", "Judgment For": "for",
           "Judgment Against": "against"}  # fmt: skip
_CITY_LINE = re.compile(r"^.+,\s*[A-Z]{2}\s+\d{5}(?:-\d{4})?$")
_STREET_LINE = re.compile(
    r"^\d|^P\.?\s*O\.?\s*BOX\b|^(?:APT|UNIT|STE|SUITE|BLDG|SPACE|SPC|LOT|#)\b"
)


def lines_of(raw: str) -> list[str]:
    parts = html.unescape(re.sub(r"<[^>]+>", "\n", raw)).split("\n")
    return [line for x in parts if (line := " ".join(x.split()))]


def result_page(page: str) -> tuple[int, int, int, dict[str, str], str | None]:
    """(first row, last row, rows in all, case number -> link, link of the next page)."""
    said = _SHOWING.search(page)
    if said is None:
        raise SessionLost("not a result page")
    first, last, total = map(int, said.groups())
    rows = [(number, html.unescape(link)) for link, shown in _ROW.findall(page)
            if NUMBER.fullmatch(number := text(shown))]  # fmt: skip
    if len(rows) != last - first + 1:
        raise SessionLost(f"{len(rows)} rows read of rows {first} to {last}")
    cases: dict[str, str] = {}
    for number, link in rows:
        cases.setdefault(number, link)
    after = _NEXT.search(page) if last < total else None
    if last < total and after is None:
        raise SessionLost(f"no page after row {last} of {total}")
    return first, last, total, cases, html.unescape(after.group(1)) if after else None


def judgment_entry(day: str, raw: str) -> dict[str, str] | None:
    """The labelled lines of a judgment's docket entry; None for any other entry."""
    lines = lines_of(raw)
    if not lines or lines[0].upper() != "PARTY JUDGMENT INFORMATION":
        return None
    found = dict.fromkeys(_LABELS.values(), "")
    last = ""
    for line in lines[1:]:
        label, colon, value = line.partition(":")
        if colon and label in _LABELS:
            last = _LABELS[label]
            found[last] = value.strip()
        elif colon and re.fullmatch(r"[A-Z][A-Za-z-]+(?: [A-Z][a-z]+)*", label):
            last = ""  # a label that is not kept (totals, balances)
        elif last in ("for", "against"):
            found[last] += " ; " + line  # a second party on its own line
    if not found["type"] or _DEFERRED.search(found["type"].upper()):
        return None
    fees, costs = money(found.pop("fees")), money(found["costs"])
    both = (fees or Decimal(0)) + (costs or Decimal(0))
    return {**found, "day": day, "type": found["type"].upper(),
            "costs": str(both) if fees is not None or costs is not None else ""}  # fmt: skip


def served_addresses(raw: str) -> dict[str, tuple[str, str]]:
    """{the party's name, letters only: (street, "city, ST zip")} from a summons entry: the lines
    after its cost are the name, the street and the city. A line that is not part of a street (an
    agent's name) is left out; without a street there is no address."""
    lines = lines_of(raw)
    at = next((i for i, x in enumerate(lines) if x.startswith("Cost Per:")), None)
    if at is None or len(lines) < at + 4:
        return {}
    end = next((i for i in range(at + 2, len(lines)) if _CITY_LINE.match(lines[i].upper())), None)
    if end is None:
        return {}
    street = [x for x in lines[at + 2 : end] if _STREET_LINE.match(x.upper())]
    if not street:
        return {}
    return {letters(lines[at + 1]): (" ".join(street), lines[end])}


def disposed(page: str) -> dict[str, str] | None:
    """The first judgment among the case's dispositions that no later one set aside."""
    found: dict[str, str] | None = None
    table = _DISPOSITIONS.search(page)
    for raw, day in _DISPOSITION.findall(table.group(1)) if table else []:
        label = text(raw).upper()
        if _UNDONE.search(label):
            found = None
        elif found is None and "JUDGMENT" in label and not _NOT_AWARDED.search(label):
            found = {"type": label, "date": day}
    return found


def case_page(number: str, page: str) -> dict[str, Any]:
    """What is kept of a case page."""
    head = {text(k).rstrip(":"): text(v) for k, v in _HEADER.findall(page)}
    if "File Date" not in head or number not in text(page):
        raise SessionLost("not the page of the case asked for")
    judgments, docket = [], []
    addresses: dict[str, tuple[str, str]] = {}
    for day, raw in _DOCKET.findall(page):
        addresses |= served_addresses(raw)
        entry = judgment_entry(day, raw)
        if entry is not None:
            judgments.append(entry)
        elif "JUDGMENT INFORMATION" in text(raw).upper():
            continue  # a writ on the judgment, or its return
        elif ABOUT.search(line := text(_ATTORNEY.sub("", raw))):
            line = re.sub(r"\s*Receipt: \d+\s+Date: \S+$", "", line)
            docket.append({"day": day, "text": LONG_NUMBER.sub("#", line)})
    parties = []
    for name, side in _PARTY.findall(page):
        street, city = addresses.get(letters(text(name)), ("", ""))
        parties.append({"side": text(side).lstrip("- ").strip(), "name": text(name),
                        "outcome": "", "address": street, "city": city})  # fmt: skip
    awarded = disposed(page)
    judged = next((j["date"] for j in judgments if money(j["amount"])), "")
    return {"number": number, "filed": head["File Date"], "status": head.get("Case Status", ""),
            "cause": head.get("Action", ""), "judged": judged or (awarded or {}).get("date", ""),
            "disposition": None if judged else awarded, "parties": parties,
            "judgments": judgments, "docket": docket}  # fmt: skip


class ClarkJustice(CourtViewMunicipal):
    """Base class; adapter_for() makes the subclass that carries the config."""

    source_id: ClassVar[str] = "nv_clark_justice.base"
    searches: ClassVar[tuple[tuple[str, ...], ...]] = ()  # case types asked for together

    # -- fetching ---------------------------------------------------------------------------
    def _submit(self, link: str, fields: Sequence[tuple[str, str]]) -> str:
        url = self._url("search.page" + html.unescape(link))
        return self._page(self.client.post_bytes(url, urlencode(fields).encode(), FORM_POST))

    def _open(self) -> list[tuple[str, str]]:
        """A session with the "Case Type" search open: its address and its fixed fields."""
        if self.cookies is not None:
            self.cookies.clear()
        page = self._get(self._url("home.page"))
        if (moved := _MOVED.search(page)) and "beginButton" not in page:
            page = self._get(self._url("home.page" + html.unescape(moved.group(1))))
        begin = _BEGIN.search(page)
        if begin is None:
            raise SessionLost("no button to the search")
        url = self._url("home.page" + html.unescape(begin.group(2)))
        sent = {f"{begin.group(1)}_hf_0": "", "linkFrag:beginButton": "1"}
        page = self._page(self.client.post_form(url, sent))
        form = _FORM.search(page)
        if form is not None and "navigatorUserAgent" in form.group(2):
            names = [dict(ATTR.findall(tag)).get("name") for tag in INPUT.findall(form.group(2))]
            blank = {n: "" for n in names if n}
            page = self._submit(form.group(1), list({
                **blank, "navigatorUserAgent": USER_AGENT, "navigatorCookieEnabled": "true",
                "navigatorJavaEnabled": "false",
            }.items()))  # fmt: skip
        size, tab = _PAGE_SIZE.search(page), _TAB.search(page)
        if size is None or tab is None:
            raise SessionLost("no case type search")
        self._submit(size.group(1), [("topSearchPanel:pageSize", "3")])
        page = self._get(self._url("search.page" + html.unescape(tab.group(1))))
        form = next((f for f in _FORM.finditer(page) if "fileDateRange" in f.group(2)), None)
        if form is None:
            raise RuntimeError(f"{self.source_id}: the search form has changed")
        options = re.findall(r'<option\b[^>]*value="([^"]*)"', form.group(2))
        self._offered = {html.unescape(c).strip(): html.unescape(c) for c in options}
        if missing := {*self.config.case_types, PLAINTIFFS} - set(self._offered):
            raise RuntimeError(f"{self.source_id}: case types not offered: {sorted(missing)}")
        hidden = [(n, "") for n in re.findall(r'name="([^"]*_hf_0)"', form.group(2))]
        return [("action", form.group(1)), *hidden]

    def _search(self, day: date, types: Sequence[str], party: str) -> str:
        """The first page of one search's list."""
        assert self._form is not None
        (_, action), *fields = self._form
        said = f"{day:%m/%d/%Y}"
        return self._submit(action, [
            *fields, ("fileDateRange:dateInputBegin", said), ("fileDateRange:dateInputEnd", said),
            *(("caseCd", self._offered[c]) for c in types), ("statCd", " "),
            ("ptyCd", self._offered[party] if party.strip() else party), ("submitLink", "Search"),
        ])  # fmt: skip

    def _rows(self, page: str) -> dict[str, str]:
        """Case number -> link, of a list from its first page to its last."""
        seen, cases, total = 0, dict[str, str](), 1
        while seen < total:
            first, last, total, found, after = result_page(page)
            if first != seen + 1:
                raise SessionLost(f"rows {first} to {last} after row {seen}")
            seen = last
            for number, link in found.items():
                cases.setdefault(number, link)
            if after:
                page = self._get(self._url(RESULTS + after))
        return cases

    def _list(
        self, day: date, types: Sequence[str], party: str = " "
    ) -> tuple[int, dict[str, str]]:
        """(rows, case number -> link) of one search: the whole list, however it has to be asked."""
        page = self._search(day, types, party)
        if "NO RECORDS FOUND" in text(page).upper():
            return 0, {}
        total = result_page(page)[2]
        if total < ROW_CAP:
            return total, self._rows(page)
        if len(types) > 1:
            parts = [self._list(day, [c]) for c in types]
        elif not party.strip():
            parts = [self._list(day, types, PLAINTIFFS)]
        else:
            return self._both_ends(day, types, party, page)
        return sum(n for n, _ in parts), {k: v for _, part in parts for k, v in part.items()}

    def _both_ends(
        self, day: date, types: Sequence[str], party: str, page: str
    ) -> tuple[int, dict[str, str]]:
        """A list cut at the site's cap, read by case number up and then down."""
        up = _SORT.search(page)
        if up is None or up.group(1) != "ascending":
            raise RuntimeError(f"{self.source_id}: a list is not in the order of its case numbers")
        low = self._rows(page)
        again = _SORT.search(self._search(day, types, party))
        if again is None:
            raise SessionLost("no case number column")
        page = self._get(self._url(RESULTS + html.unescape(again.group(2))))
        down = _SORT.search(page)
        if down is None or down.group(1) != "descending":
            raise SessionLost("the list was not turned round")
        high = self._rows(page)
        if not low.keys() & high.keys():
            raise RuntimeError(f"{self.source_id}: {day}: {types[0]} lists more plaintiffs than "
                               f"twice the site's cap of {ROW_CAP}")  # fmt: skip
        cases = high | low
        return len(cases), cases

    def day_cases(self, day: date) -> tuple[int, dict[str, str]]:
        if self._form is None:
            self._form = self._open()
        total, cases = 0, dict[str, str]()
        for types in self.searches:
            rows, found = self._list(day, types)
            total += rows
            cases |= found
        return total, cases

    def case_type(self, number: str) -> str:
        m = NUMBER.fullmatch(number)
        if m is None:
            raise RuntimeError(f"{self.source_id}: a case number of an unknown form")
        return m.group(1)

    def wanted(self, number: str) -> bool:
        return True  # only civil and small-claims types are asked for

    def read_case(self, number: str, link: str) -> dict[str, Any]:
        return case_page(number, self._get(self._url(RESULTS + link)))

    def small_claims(self, number: str) -> bool:
        return self.case_type(number).startswith("A")

    def method(self, judgment_type: str) -> str:
        for word, method in (("STIPULAT", "agreed"), ("CONFESS", "confession"),
                             ("SUMMARY", "summary")):  # fmt: skip
            if word in judgment_type:
                return method
        return entry_method([judgment_type])

    # -- normalizing ------------------------------------------------------------------------
    def _trial(self, ctx: RecordContext, case: Mapping[str, Any]) -> Iterator[NormalizedRow]:
        said = case["disposition"]
        if said is None:
            yield from super()._trial(ctx, case)
            return
        yield ctx.source_record()
        parties = [p for p in case["parties"] if clean(p["name"])]
        debtors = [p for p in parties if p["side"].upper() == "DEFENDANT"]
        creditors = [p for p in parties if p["side"].upper() == "PLAINTIFF"]
        entered = day_of(said["date"])
        if not debtors or entered is None:
            yield ctx.fact("data_issue", issue_code="judgment_sides_unread",
                           target_table="judgment",
                           detail={"case": case["number"], "type": said["type"]})  # fmt: skip
            return
        jid = f"{self.case_uid(case)}:J1"
        yield from self._case(ctx, case, debtors, creditors, jid)
        how = self.method(said["type"])
        kind = {"default": "default", "consent": "consent", "agreed": "consent",
                "confession": "consent"}.get(how, "other")  # fmt: skip
        yield ctx.fact(
            "judgment", judgment_uid=jid, case_uid=self.case_uid(case), entered_on=entered,
            principal=None, interest=None, costs=None, rate=None, judgment_type=kind,
            lien_instrument_uid=None,
        )  # fmt: skip
        small = self.small_claims(case["number"])
        yield self._detail(ctx, jid, "small_claims" if small else self.config.court_level, how)
        yield ctx.fact("data_issue", issue_code="judgment_amount_missing",
                       target_table="judgment", detail={"judgment_uid": jid})  # fmt: skip
        if len(debtors) > 1:
            yield ctx.fact("data_issue", issue_code="judgment_sides_assumed",
                           target_table="judgment_obligor",
                           detail={"judgment_uid": jid, "outcomes": [said["type"]]})  # fmt: skip
        done = [day_of(x["day"]) for x in case["docket"] if SATISFIED.search(x["text"])
                and "PARTIAL" not in x["text"].upper()]  # fmt: skip
        if done:
            yield ctx.fact("judgment_event", judgment_uid=jid, event="satisfied",
                           event_date=min(d for d in done if d), amount=None)  # fmt: skip


def adapter_for(cfg: CaseLookConfig, searches: Sequence[Sequence[str]]) -> type[ClarkJustice]:
    groups = tuple(tuple(map(str, g)) for g in searches)
    if any(len(g) > MAX_TYPES for g in groups) or sorted(c for g in groups for c in g) != sorted(
        cfg.case_types
    ):
        raise ValueError(f"{cfg.source_id}: searches must hold every case type once, "
                         f"at most {MAX_TYPES} together")  # fmt: skip
    return type(
        "ClarkJustice_" + cfg.source_id.replace(".", "_"), (ClarkJustice,),
        {"config": cfg, "source_id": cfg.source_id, "searches": groups, "__module__": __name__},
    )  # fmt: skip


def all_nv_clark_justice_adapters(directory: Path = COURTS_DIR) -> list[type[ClarkJustice]]:
    out = []
    for path in config_paths(directory, PLATFORM):
        d: Mapping[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
        out.append(adapter_for(load_config(path), d["searches"]))
    return out
