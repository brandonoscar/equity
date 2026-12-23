"""Ohio clerks of courts on CaseLook (Henschen & Associates): judgment liens by the day filed.

The same records as courtview_eservices.py (certificates of judgment, a lien on the debtor's land
in that county under ORC 2329.02), from another vendor's search. That module's rows, config fields
and session handling are used; only the pages differ. A county's site
(config/courts_state/oh.<county>.judgment_liens.yaml, platform caselook) answers without a login,
key or CAPTCHA:

    GET <base>search/<agency>                 the accuracy disclaimer, with its Continue link
    GET <base>search/<agency>?accept=...      the search form (its _token)
    GET <base>records/<agency>?fileDate=...   the day's cases, one card per party
    GET <base>record/<agency>/<id>            parties with addresses, amount, judgment date
    GET <base>docket/<agency>/<id>            the docket, where releases are entered

Case ids change with every search. A day with no filing is one request.

What is read. The amount is the page's "Claim Amount". Crawford's clerk moved to a new system in
August 2025, and every lien sampled since then shows $0.00 there: no amount is stored and a
data_issue 'judgment_amount_missing' says so. No interest rate, costs of the judgment or
rendering court is shown (the fees listed are the clerk's own for the filing). A release has no
field of its own: it is a docket entry, in the clerk's words, and only an entry that opens as a
release or satisfaction of the judgment or lien counts. One limited to a property is not read as a
release of the lien.

CaseLook also serves other Ohio clerks; those checked ask for a CAPTCHA
(docs/sources/vendor-platforms.md) and are not read.
"""

from __future__ import annotations

import html
import re
import urllib.parse
from datetime import date
from pathlib import Path
from typing import Any, ClassVar

from equity.adapters.courtview_eservices import (
    COURTS_DIR,
    ROLES,
    SESSION_TRIES,
    CourtviewConfig,
    CourtviewEservices,
    config_paths,
    load_config,
)
from equity.adapters.psi_prothonotary import plain, us_date
from equity.adapters.recorder_platform import ChallengeError

PLATFORM = "caselook"
PER_PAGE = 250  # the largest page the form offers; a busier day has more pages

_S = re.DOTALL
_ACCEPT = re.compile(r'href="([^"]*\?accept=[^"]*)"')
_TOKEN = re.compile(r'name="_token"\s+value="([^"]*)"')
_FOUND = re.compile(r"(\d+) Match(?:es)? Found")
_CARD = re.compile(r"card--results-case(.*?)(?=card--results-case|$)", _S)
_TITLE = re.compile(r"</span>\s*([^<]*?)\s*</h4>")
_RECORD = re.compile(r'href="([^"]*/record/[^"]*)"')
_LABEL = re.compile(r"<label[^>]*>([^<]*?):?</label>\s*([^<]*)")
_PARTY_CARD = re.compile(r'card--parties-.*?<h4 class="mb-0">(.*?)</h4>(.*?)(?=card--|$)', _S)
_PARTY = re.compile(r"<label>\s*(?:Plaintiff|Defendant) \d+:</label>(.*?)"
                    r"(?=<label>\s*(?:Plaintiff|Defendant) \d+:</label>|$)", _S)  # fmt: skip
_DOCKET_DAY = re.compile(r'card--docket-entry-group.*?<h4 class="mb-0">(.*?)</h4>(.*?)'
                         r"(?=card--docket-entry-group|$)", _S)  # fmt: skip
_TR = re.compile(r"<tr\b[^>]*>(.*?)</tr>", _S)
_JUDGMENT = r"(?:JUDGMENT|JUDGEMENT|JDGMT|LIEN|CERT|C OF J)"
_RELEASE = re.compile(
    rf"^(?:{_JUDGMENT} )?SATISFIED (?:&|AND) RELEASED\b"
    rf"|^REL(?:EASE)? (?:OF|AND|&) (?:SATISFACTION OF )?{_JUDGMENT}"
    rf"|^SATISFACTION (?:OF|AND|&) (?:RELEASE OF )?{_JUDGMENT}"
    r"|^(?:JUDGMENT )?LIEN RELEASED?\b"
)
_LIMITED = re.compile(r"PARTIAL|REAL ESTATE|PROPERTY|\bAS TO\b|\bONLY\b")


def is_release(entry: str) -> bool:
    """Whether a docket entry files a release of the whole lien."""
    e = " ".join(entry.upper().split())
    return _RELEASE.match(e) is not None and _LIMITED.search(e) is None


def read_cards(page: str) -> list[dict[str, str]]:
    """The result cards, one per party: case number, date filed and the case's link."""
    cards = []
    for body in _CARD.findall(page):
        title, link = _TITLE.search(body), _RECORD.search(body)
        labels = {k: v.strip() for k, v in _LABEL.findall(body)}
        if title is None or link is None or "Date Filed" not in labels:
            raise ValueError("a result card without its case number, link or date filed")
        cards.append({"number": plain(title.group(1)), "filed": labels["Date Filed"],
                      "link": html.unescape(link.group(1))})  # fmt: skip
    return cards


def read_record(page: str, docket: str) -> dict[str, Any]:
    """The kept fields of a case, from its page and its docket's."""
    parties = []
    for title, body in _PARTY_CARD.findall(page):
        role = ROLES.get(plain(title).lower().rstrip("s"))
        for party in _PARTY.findall(body) if role else []:
            labels = {k: plain(v) for k, v in _LABEL.findall(party)}
            name = plain(party.split("<br", 1)[0])
            if name:
                # "Sate" is the page's own spelling.
                lines = [labels.get("Address", ""), labels.get("City/Sate/ZIP", "")]
                parties.append({"role": role, "name": name, "address": [x for x in lines if x]})
    labels = {k: plain(v) for k, v in _LABEL.findall(page)}
    released = [plain(on) for on, body in _DOCKET_DAY.findall(docket)
                if any(is_release(plain(tr)) for tr in _TR.findall(body))]  # fmt: skip
    lien = {"Rendered Date": labels["Judgment Date"]} if labels.get("Judgment Date") else {}
    amount = labels.get("Claim Amount", "")
    amounts = [{"Amount": amount, "Interest": "", "Per": "", "Cost": ""}] if amount else []
    return {"filed": labels.get("File Date", ""), "status": "", "parties": parties, "lien": lien,
            "amounts": amounts, "docket_released": released}  # fmt: skip


class Caselook(CourtviewEservices):
    """Base class; adapter_for() makes one subclass per county config. The config's `department`
    is the agency number in the site's paths; its one case type is the form's code."""

    source_id: ClassVar[str] = "caselook.base"
    record_kind: ClassVar[str] = "caselook_case"
    search_page: ClassVar[str] = "records"

    # Cases of a day with several result pages, read while their page was open.
    _early: dict[str, dict[str, Any]] = {}  # noqa: RUF012 (search() gives each its own)

    def _open_session(self) -> str:
        """Accepts the disclaimer and returns the search form's token."""
        if self._transport is not None:
            self._transport.jar.clear()
        path = f"search/{self.config.department}"
        accept = _ACCEPT.search(self._get("", path, "disclaimer"))
        if accept is None:
            raise RuntimeError(f"{self.source_id}: no Continue link on the disclaimer")
        token = _TOKEN.search(self._get("", accept.group(1), "search form"))
        if token is None:
            raise RuntimeError(f"{self.source_id}: no search form after the disclaimer")
        return token.group(1)

    def _submit(self, form: str, day: date) -> str:
        """The day's result page; `form` is the session's token."""
        (code,) = self.config.case_types
        query = urllib.parse.urlencode([
            ("_token", form), ("searchType-case", "11"), ("fileDate", day.isoformat()),
            ("caseTypes[]", f'["{code}"]'), ("perPage", str(PER_PAGE)),
            ("agencyId", str(self.config.department)),
        ])  # fmt: skip
        page = self._get("", f"records/{self.config.department}?{query}", f"search {day}")
        if _FOUND.search(plain(page)) is None:
            raise RuntimeError(f"{self.source_id}: search {day} did not answer with its results")
        return page

    def search(self, day: date) -> dict[str, str]:
        """{case number: its link} for every lien filed on `day`. A lapsed session is opened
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
        found = _FOUND.search(plain(page))
        cards = read_cards(page)
        # The next pages belong to the session's last search. A case's link works only until the
        # next results page is asked for, so a page's cases are read before it is left.
        self._early = {}
        number, more = 1, cards
        while found is not None and len(cards) < int(found.group(1)):
            for c in more:
                if c["number"] not in self._early:
                    self._early[c["number"]] = self.case(c["number"], c["link"])
            number += 1
            path = f"records/{self.config.department}?page={number}"
            more = read_cards(self._get("", path, f"search {day} page {number}"))
            if not more:
                break
            cards += more
        if found is None or int(found.group(1)) != len(cards):
            raise RuntimeError(f"{self.source_id}: search {day} lists {len(cards)} cards, not all")
        cases: dict[str, str] = {}
        for c in cards:
            if us_date(c["filed"]) != day:
                raise RuntimeError(f"{self.source_id}: search {day} listed {c['filed']}")
            cases.setdefault(c["number"], c["link"])
        return cases

    def case(self, number: str, link: str) -> dict[str, Any]:
        if number in self._early:
            return self._early.pop(number)
        page = self._get("", link, f"case {number}")
        docket = self._get("", link.replace("/record/", "/docket/"), f"docket {number}")
        kept = read_record(page, docket)
        if not kept["parties"] or "Judgment Date" not in page:
            self._form = None
            raise RuntimeError(f"{self.source_id}: no case page for {number}")
        (kind,) = self.config.case_types.values()
        return {"type": kind.name, **kept}


def adapter_for(cfg: CourtviewConfig) -> type[Caselook]:
    if cfg.department is None or len(cfg.case_types) != 1:
        raise ValueError(f"{cfg.path}: department (the agency number) and one case type needed")
    return type(
        "Caselook_" + cfg.source_id.replace(".", "_"),
        (Caselook,),
        {"config": cfg, "source_id": cfg.source_id, "__module__": __name__},
    )


def all_caselook_adapters(directory: Path = COURTS_DIR) -> list[type[Caselook]]:
    return [adapter_for(load_config(p, PLATFORM)) for p in config_paths(directory, PLATFORM)]
