"""Ohio courts on the older CaseLook (Henschen & Associates, recordSearch.php): civil judgments.

The three Butler County Area Courts (config/courts_state/oh.butler_area*.yaml, platform
caselook_forms) share one site, docket.bcohio.gov. It keeps the same facts as CaseLook v3
(src/equity/adapters/caselook_courts.py, which normalizes them) behind a form post:

    GET  /                                      the session cookie
    GET  recordSearch.php?k=acceptAgreement...  past the notice, to the search form
    POST recordSearch.php                       cases filed on a day at one court
    GET  recordSearch.php?k=caseMulti...        one case: parties, disposition, judgment date,
                                                amount (with cents), rate, date satisfied
    GET  recordSearch.php?k=docketMulti...      its docket, read only for a judged case

The search takes no case type, so a day's list also names criminal and traffic cases. Only
civil case numbers (config `case_types`) are opened, and nothing of the others is kept.

The case page prints one disposition for the whole case. How it went for each party is read
from the docket's own lines ("JUDGMENT: J-DEFAULT DOE, JOHN IN THE AMOUNT OF $1,234.50 ..."),
matched to the case's parties by name. Without such a line, a default judgment is read as
against the defendants; any other names no debtor, so the defendants are assumed to be and
flagged (data_issue 'judgment_sides_assumed').

robots.txt closes only /quickCheck.php. Partitions, retries and what is left out: as
caselook_courts.
"""

from __future__ import annotations

import html
import re
from datetime import date
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import urljoin

from equity.adapters.caselook_courts import (
    ABOUT,
    ATTR,
    COURTS_DIR,
    CUT_NUMBER,
    ENDED,
    INPUT,
    LONG_NUMBER,
    PER_PAGE,
    SIDE,
    CaseLook,
    CaseLookConfig,
    SessionLost,
    config_paths,
    day_of,
    load_config,
    text,
)

PLATFORM = "caselook_forms"
FORM = "recordSearch.php"

_ACCEPT = re.compile(r'href="([^"]*k=acceptAgreement[^"]*)"')
_FORM = re.compile(r"(?s)<form\b[^>]*recordSearch\.php.*?</form>")
_MATCHES = re.compile(r"(\d+)\s+match(?:es)?\b", re.IGNORECASE)
_HIT = re.compile(r'(?s)class="fullCaseNumber">(.*?)</span>.*?href="([^"]*k=caseMulti[^"]*)"')
_PAGE = re.compile(r'href="([^"]*k=page[^"]*?&(?:amp;)?p=(\d+))"')
_TITLE = re.compile(r"(?s)<h3[^>]*>\s*Case Information:(.*?)</h3>")
_CELL = re.compile(r"(?s)<h4[^>]*>(.*?)</h4>|<th[^>]*>(.*?)</th>\s*<td[^>]*>(.*?)</td>")
_DAY = re.compile(
    r'(?s)class="docketEntryDate">\s*(\d{1,2}/\d{1,2}/\d{4})\s*</div>(.*?)'
    r'(?=<div class="docketEntryDate"|\Z)'
)
_ITEM = re.compile(r"(?s)<li\b[^>]*>(.*?)</li>")
_OUTCOME = re.compile(
    r"^JUDGE?MENT:\s+([A-Z]+(?:-[A-Z]+)*)\s+(.+?),?\s+(?:IN\s+(?:THE\s+)?(?:AMOUNT\s+)?)?OF\s+\$",
    re.IGNORECASE,
)


def docket_lines(page: str) -> list[dict[str, str]]:
    """The docket's entries about a judgment, with the day they were made."""
    if 'id="docketInformation"' not in page:
        raise SessionLost("not a docket page")
    out = []
    for day, block in _DAY.findall(page):
        for item in _ITEM.findall(block):
            line = text(CUT_NUMBER.sub("", item))
            if ABOUT.search(line):
                out.append({"day": day, "text": LONG_NUMBER.sub("#", line)})
    return out


def _letters(name: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", name.upper())


def party_outcomes(lines: list[dict[str, str]], names: list[str]) -> dict[str, str]:
    """Name -> the outcome code of the docket's latest judgment line for that party."""
    found: dict[str, tuple[date, str]] = {}
    for line in lines:
        said, day = _OUTCOME.search(line["text"]), day_of(line["day"])
        if said is None or day is None:
            continue
        stated = _letters(said.group(2))
        for name in names:
            full = _letters(name)
            # The clerk's line may cut a long name short, or add a "DBA".
            same = len(stated) > 3 and (full.startswith(stated) or stated.startswith(full))
            if full and same and (name not in found or day >= found[name][0]):
                found[name] = (day, said.group(1).upper())
    return {name: code for name, (_, code) in found.items()}


def case_page(page: str) -> dict[str, Any]:
    """What is kept of a case page, in the shape caselook_courts.case_page() gives."""
    title = _TITLE.search(page)
    if title is None:
        raise SessionLost("not a case page")
    parties: list[dict[str, str]] = []
    fields: dict[tuple[str, str], str] = {}
    section = ""
    for heading, raw_label, raw in _CELL.findall(page[title.end() :]):
        if heading:
            section = text(heading).split(" ")[0]
            continue
        label, value = text(raw_label), text(raw)
        side = SIDE.match(label)
        if side is not None:
            parties.append({"side": side.group(1), "name": value, "address": "", "city": "",
                            "outcome": ""})  # fmt: skip
        elif label == "Address:" and parties:
            parties[-1]["address"] = value
        elif label == "C/S/Z:" and parties:
            parties[-1]["city"] = value
        else:
            fields.setdefault((section, label), value)

    def of(section: str, label: str) -> str:
        return fields.get((section, label), "")

    return {
        "number": text(title.group(1)), "filed": of("Miscellaneous", "Filing Date:"),
        "judged": of("Disposition", "Judgment Date:"), "amount": of("Disposition", "Amount:"),
        "satisfied": of("Disposition", "Satisfied:"),
        "claimed": of("Miscellaneous", "Claim Amount:"),
        "rate": of("Disposition", "Interest Rate:"),
        "cause": of("Miscellaneous", "Cause of Action:"),
        "disposition": of("Disposition", "Disposition:"), "parties": parties,
    }  # fmt: skip


class CaseLookForms(CaseLook):
    """Base class; adapter_for() makes one subclass per court config."""

    source_id: ClassVar[str] = "caselook_forms.base"

    def _open(self) -> list[tuple[str, str]]:
        """Past the notice to the search form: the fields a search sends, without a date."""
        page = self._get(self.config.base_url)
        if accept := _ACCEPT.search(page):
            page = self._get(urljoin(self.config.base_url, html.unescape(accept.group(1))))
        form = _FORM.search(page)
        if form is None:
            raise SessionLost("no search form")
        fields: dict[str, str] = {}
        courts = set()
        for tag in INPUT.findall(form.group(0)):
            a = {k: html.unescape(v) for k, v in ATTR.findall(tag)}
            if a.get("name") == "searchAgency[]":
                courts.add(a.get("value"))
            elif a.get("type", "text") in ("text", "hidden") and a.get("name"):
                fields[a["name"]] = a.get("value", "")
        if self.config.court not in courts or not fields.get("k"):
            raise RuntimeError(f"{self.source_id}: the search form has changed")
        fields |= {"searchAgency[]": self.config.court, "searchBlock": str(PER_PAGE)}
        return list(fields.items())

    def day_cases(self, day: date) -> tuple[int, dict[str, str]]:
        """(rows found, case number -> record link) for the cases opened on a day."""
        if self._form is None:
            self._form = self._open()
        query = dict(self._form) | {
            "searchFMonth": str(day.month), "searchFDay": str(day.day),
            "searchFYear": str(day.year),
        }  # fmt: skip
        page = self._page(self.client.post_form(urljoin(self.config.base_url, FORM), query))
        said = _MATCHES.search(text(page))
        if said is None:
            raise SessionLost("not a result page")
        total, n, hits = int(said.group(1)), 0, 0
        cases: dict[str, str] = {}
        self._where, self._lists = {}, set()
        while True:
            hits += self._shows(n, page, cases)
            n += 1
            if hits >= total or n not in self._pages:
                break
            page = self._get(self._pages[n])
        if hits != total:
            raise RuntimeError(f"{self.source_id}: {hits} rows read of {total} on {day}")
        return total, cases

    def _hits(self, page: str) -> list[tuple[str, str]]:
        base = self.config.base_url
        return [(text(number), urljoin(base, html.unescape(link)))
                for number, link in _HIT.findall(page)]  # fmt: skip

    def _shows(self, n: int, page: str, cases: dict[str, str] | None = None) -> int:
        self._pages = {int(p): urljoin(self.config.base_url, html.unescape(link))
                       for link, p in _PAGE.findall(page)}  # fmt: skip
        return super()._shows(n, page, cases)

    def case(self, link: str) -> dict[str, Any]:
        link = self._live(link)
        found = case_page(self._get(link))
        found["docket"] = []
        if not found["judged"]:
            return found
        found["docket"] = docket_lines(self._get(link.replace("k=caseMulti", "k=docketMulti")))
        parties, whole = found["parties"], found["disposition"].upper()
        said = party_outcomes(found["docket"], [p["name"] for p in parties])
        for p in parties:
            p["outcome"] = said.get(p["name"], "")
            if not said and (
                ENDED.search(whole) or ("DEFAULT" in whole and p["side"].startswith("Defendant"))
            ):
                p["outcome"] = whole
        return found


def adapter_for(cfg: CaseLookConfig) -> type[CaseLookForms]:
    return type(
        "CaseLookForms_" + cfg.source_id.replace(".", "_"), (CaseLookForms,),
        {"config": cfg, "source_id": cfg.source_id, "__module__": __name__},
    )  # fmt: skip


def all_caselook_forms_adapters(directory: Path = COURTS_DIR) -> list[type[CaseLookForms]]:
    return [adapter_for(load_config(p)) for p in config_paths(directory, PLATFORM)]
