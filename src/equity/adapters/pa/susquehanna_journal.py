"""Susquehanna County (PA) Legal Journal, on the county's own site: mortgages and deeds recorded.

The county's court page lists the bar association's weekly journal, a PDF per issue, since April
2016, on one page per span of years:

    GET /departments/court-of-common-pleas/legal-journals         links the pages by years
    GET /departments/court-of-common-pleas/legal-journals/<years> links the issues
    GET /getmedia/<guid>/<Month-D-YYYY>.pdf                        one issue

Each issue ends with the Recorder's list 'MORTGAGES AND DEEDS / RECORDED FROM <day> TO <day>', in
two columns (read with pdfminer: the built-in reader cannot decode the newer files):

    Information:                         Consideration: $125,000.00
    Mortgagor: DOE, JANE                 Mortgagee: EXAMPLE BANK
           2 - DOE, JOHN (AKA)                  2 - MORTGAGE ELECTRONIC REGISTRATION
                                                    SYSTEMS INC
    Locations: Parcel #                  Municipality
           1 - 123.00-1,023.00,000.      EXAMPLE TOWNSHIP

One partition per issue; the weekly refresh is a poll of the newest issues, stored rows dropped.

What the print does not say, and how it is read:
  - The recording day. Only the period is printed, a week or so, so recorded_on is its last day:
    the real day is up to a week earlier. source_record keeps the period.
  - No recording number, book or page of the recorder. The instrument cites where it was read:
    book_type 'law_journal', book the issue, page the PDF's page.
  - 'Information' is mostly empty. Where it names a kind of deed (config `deed_kinds`) that is
    the doc_type_raw: a deed of oil, gas or minerals is OTHER, as it does not convey the land. A
    lot or map there ends legal_desc_raw. A deed with nothing printed is DEED, of a kind unknown.
  - 'Consideration' is the price on a deed ('$1.00' on many) and the principal on a mortgage.
  - '(AKA)', '(FKA)', '(NKA)' and '(DBA)' after a name mark another name of a party on that side:
    the mark is dropped and the name kept as one more party. Other marks ('(ESTATE)') stay.
  - Satisfactions are not printed: a mortgage in this source may have been paid.
  - A line where the two columns touch and no mark shows where the right one starts is kept on the
    left, with data_issue 'columns_run_together'.
  - The archive has holes (no issue from 18 March 2023 to 29 August 2024), so no entry here is
    not proof that nothing was recorded.

Rows per entry: instrument, party, instrument_party (grantor and grantee; borrower and lender) and
instrument_parcel. A year misprinted in the period (too early or too late by one, against the
issue's own date) is put right, with data_issue 'recording_year_misprinted'. An entry whose two
sides do not read is counted ('row_unreadable'); an issue with more than one such entry in twenty,
or without a period, raises.
"""

from __future__ import annotations

import html
import json
import re
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar

import yaml

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.pdf_lists import pdf_lines
from equity.adapters.pdf_table import pdf_engine
from equity.adapters.recorder_platform import ChallengeError, challenge_marker, party_rows
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR, source_params
from equity.schema.ids import stable_id

CONFIG = CONFIG_DIR / "recorders" / "pa.susquehanna.journal_deeds.yaml"
SITE = "https://susqco.com"
INDEX = "/departments/court-of-common-pleas/legal-journals"
POLL_ISSUES = 4  # a weekly refresh reads the newest four, so a missed week is caught up
LONGEST_PERIOD = timedelta(days=45)
LONGEST_LAG = timedelta(days=60)  # from the period's last day to the issue's
MAX_UNREAD = 0.05  # share of one issue's entries that may be unreadable
COLUMN = 162.0  # points from the left column to the right one

_YEARS = re.compile(rf'href="({re.escape(INDEX)}/[^"/?#]+)"')
_FILE = re.compile(r'href="/getmedia/([^"?#]+\.pdf)', re.I)
_NAMED = re.compile(r"([A-Za-z]{3,9})[-_ ]+(\d{1,2})[-_, ]+(20\d\d)")
_DAY = r"[A-Z]+ \d{1,2},? \d{4}"
_PERIOD = re.compile(rf"RECORDED FROM ({_DAY}) TO ({_DAY})")
_HEAD = re.compile(r"[^A-Z]?INFORMATION:")
_ITEM = re.compile(r"\d+ ?- ?(.*)")
_OPENING = re.compile(r"[^A-Z]?INFORMATION: ?(?P<about>.*?) ?CONSIDERATION: ?(?P<amount>.*)")
_COMMA = re.compile(r",(?=[A-Z])")  # some issues are set too tight for the space to be read
_PARCEL = re.compile(r"(\d{3})\.(\d\d)-(\d)[.,](\d{3})[.,](\d\d)[.,](\d{3})[.,]?")
_PLACE = re.compile(rf"({_PARCEL.pattern}|N[/I]A)(?: (.+))?")  # the town can stand close by
# A left-hand name is the first party also where its label is printed as the other side's.
_LABEL = re.compile(r"(MORTGAGOR|GRANTOR|MORTGAGEE|GRANTEE)\b:? ?(.*)")
# The foot and head of a page, when an entry runs over it.
_FURNITURE = re.compile(
    r"\u2022|\bVOL\. ?\d|LEGAL JOURNAL|MORTGAGES AND DEEDS|^\*|\*$|(?:\b[A-Z] ){4}"
)
_ALIAS = re.compile(r" ?\((?:AKA|FKA|NKA|DBA)\)$| (?:AKA|FKA|NKA|DBA)(?=\)$)")
_LABELS = {"MORTGAGOR": ("MORTGAGE", "MORTGAGEE"), "MORTGAGEE": ("MORTGAGE", "MORTGAGEE"),
           "GRANTOR": ("DEED", "GRANTEE"), "GRANTEE": ("DEED", "GRANTEE")}  # fmt: skip

# A long name on the left can touch the right column's text and be read as one run with it.
_RIGHT = re.compile(r" ?(?=(?:GRANTEE|MORTGAGEE):|(?<=\D )\d+ - [A-Z])")

Line = tuple[int, Sequence[tuple[float, str, float]]]  # PDF page, (x, text, end) of each run


def load_config(path: Path = CONFIG) -> dict[str, Any]:
    d: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return d


def printed_day(text: str) -> date:
    """'DECEMBER 23, 2021' or 'Dec 23 2021'."""
    month, day, year = re.sub(r"[,\s]+", " ", text).split()
    return (
        datetime.strptime(f"{month[:3].title()} {day} {year}", "%b %d %Y")
        .replace(tzinfo=UTC)
        .date()
    )


def printed_amount(text: str) -> str | None:
    """'$125,000.00', also misprinted '$125.000.00': the last two digits after a point are cents."""
    m = re.fullmatch(r"\$? ?(\d[\d.,]*?)[.,]?(?:\.(\d\d))?", text)
    if m is None:
        return None
    return f"{re.sub(r'[.,]', '', m[1])}.{m[2] or '00'}"


def issue_day(file: str) -> date | None:
    m = _NAMED.search(file.rsplit("/", 1)[-1])
    try:
        return printed_day(" ".join(m.groups())) if m else None
    except ValueError:
        return None


def _before(printed: date, limit: date, longest: timedelta) -> date | None:
    """The printed day, or the same day a year later or earlier where the year is misprinted, that
    is at most `longest` before the limit."""
    for years in (0, 1, -1):
        try:
            day = printed.replace(year=printed.year + years)
        except ValueError:  # 29 February
            continue
        if timedelta(0) <= limit - day <= longest:
            return day
    return None


def read_period(lines: Sequence[Line], issue: date) -> tuple[date, date, bool]:
    """(first day, last day, was a year misprinted) of the recordings the issue lists."""
    for _, runs in lines:
        if m := _PERIOD.search(" ".join(" ".join(t for _, t, _ in runs).upper().split())):
            printed = printed_day(m[1]), printed_day(m[2])
            last = _before(printed[1], issue, LONGEST_LAG)
            first = _before(printed[0], last, LONGEST_PERIOD) if last else None
            if last is None or first is None:
                raise ValueError(f"the recording period reads {printed[0]} to {printed[1]}")
            return first, last, (first, last) != printed
    raise ValueError("no recording period is printed")


def _add(items: list[str], text: str) -> None:
    """One more line of a side: a numbered item, or the rest of the one before."""
    if m := _ITEM.fullmatch(text):
        items.append(m[1].strip())
    elif items and items[-1].endswith("-"):
        items[-1] += text
    elif items:
        items[-1] = f"{items[-1]} {text}".strip()


def _entry_at(page: int, amount: str | None, about: str | None) -> dict[str, Any]:
    return {"page": page, "kind": None, "amount": amount, "from": [], "to": [], "parcels": [],
            "places": [], "about": about, "run_on": False}  # fmt: skip


def read_entries(lines: Sequence[Line]) -> list[dict[str, Any]]:
    """The entries of the list. The left column starts where 'Information:' stands, the right one
    where its 'Consideration:' stands; the pages' numbers and titles between entries are not at
    an item's place, or come after the locations, and are left out."""
    out: list[dict[str, Any]] = []
    e: dict[str, Any] | None = None
    left = right = 0.0
    state = ""
    opening: list[tuple[float, str]] = []  # a long 'Information:' runs on to a second line
    begun = ""  # as does a long first party: the label whose other side is still to come
    for page, runs in lines:
        cells = [
            (x, " ".join(_COMMA.sub(", ", t.upper()).split())) for x, t, _ in runs if t.strip()
        ]
        if not cells:
            continue
        x, head = cells[0]
        if opening and _LABEL.match(head):  # no 'Consideration:' is printed at all
            e = _entry_at(page, None, None)
            out.append(e)
            left, right = opening[0][0], opening[0][0] + COLUMN
            state, begun, opening = "parties", "", []
        if _HEAD.match(head) or opening:
            cells = [*opening, *cells]
            x = cells[0][0]
            if not opening and not any("CONSIDERATION:" in t for _, t in cells):
                opening = cells
                continue
            opening = []
            m = _OPENING.fullmatch(" ".join(t for _, t in cells))
            if m is None:
                raise ValueError("an entry has no consideration")
            amounts = [a for a, t in cells[1:] if t.startswith("CONSIDERATION:")]
            left, right = x, amounts[0] if amounts else x + COLUMN
            amount = printed_amount(m["amount"])
            e = _entry_at(page, amount, m["about"] or None)
            out.append(e)
            state, begun = "parties", ""
            continue
        if e is None or _FURNITURE.search(" ".join(t for _, t in cells)):
            continue
        ours = " ".join(t for a, t in cells if a < right - 3)
        theirs = " ".join(t for a, t in cells if a >= right - 3)
        if any(a < right - 3 and end > right + 3 for a, _, end in runs) and state == "parties":
            two = [m for m in _RIGHT.finditer(ours) if m.start() > 0]
            if two:
                ours, theirs = (
                    ours[: two[-1].start()].rstrip(),
                    f"{ours[two[-1].end() :]} {theirs}".strip(),
                )
            else:
                e["run_on"] = True
        label = _LABEL.fullmatch(ours)
        if label and state == "parties" and e["kind"] is None:
            kind, other = _LABELS[label[1]]
            if theirs.startswith(other):
                e["kind"] = kind
                e["from"].append(label[2])
                e["to"].append(theirs[len(other) :].lstrip(": "))
            elif not theirs and not begun:
                begun = label[1]
                e["from"].append(label[2])
        elif begun and e["kind"] is None and theirs.startswith(_LABELS[begun][1]):
            e["kind"], other = _LABELS[begun]
            _add(e["from"], ours)
            e["to"].append(theirs[len(other) :].lstrip(": "))
        elif begun and e["kind"] is None and not theirs and x >= left + 12:
            _add(e["from"], ours)
        elif ours.startswith(("LOCATIONS:", "NO MUNICIPALITY INFORMATION")):
            state = "places"
        elif state == "places":
            m = _ITEM.fullmatch(ours)
            if m and x < left + 30:
                place = _PLACE.fullmatch(m[1])
                number = m[1] if place is None else "N/A" if place[1] == "NIA" else place[1]
                e["parcels"].append(number)
                e["places"].append(theirs or (place[place.re.groups] or "" if place else ""))
        elif e["kind"] and x >= left + 12:  # an item or the rest of one is indented
            for side, text in (("from", ours), ("to", theirs)):
                if text:
                    _add(e[side], text)
    if opening:
        raise ValueError("an entry has no consideration")
    return out


def read_issue(lines: Sequence[Line], day: date) -> dict[str, Any]:
    """The list of the issue of `day`. An entry whose two sides do not read is counted."""
    text = " ".join(t for _, runs in lines for _, t, _ in runs).upper()
    if not _HEAD.search(text) and "RECORDED FROM" not in text:
        return {"entries": [], "no_list": True}  # some issues, as at a year's end, print none
    first, last, misprint = read_period(lines, day)
    found = read_entries(lines)
    entries = [e for e in found if e["kind"]]
    if len(found) - len(entries) > MAX_UNREAD * len(found) or not entries:
        raise ValueError(f"{len(found) - len(entries)} of {len(found)} entries do not read")
    return {"recorded_from": first.isoformat(), "recorded_to": last.isoformat(),
            "year_misprinted": misprint,
            "unread": len(found) - len(entries), "entries": entries}  # fmt: skip


def parcel_number(text: str) -> str | None:
    """'123.00-1,023.00,000.' (a point for a comma in some issues) -> '12300102300000'."""
    m = _PARCEL.fullmatch(text)
    return "".join(m.groups()) if m else None


class SusquehannaJournalDeeds(Adapter):
    source_id: ClassVar[str] = "pa.susquehanna.journal_deeds"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = ("from", "to")
    # Each refresh poll is a new part; rows already stored are dropped (equity.lake).
    append_polls: ClassVar[bool] = True

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = load_config()
        params = source_params(self.source_id)
        self.client = client or PoliteClient(
            min_interval_s=float(params["min_interval_s"]), timeout_s=120.0, retries=4,
            backoff_s=10.0,
        )  # fmt: skip

    def source_row(self) -> Mapping[str, Any]:
        t = self.config["terms"]
        return {
            "source_id": self.source_id, "kind": "recorder",
            "jurisdiction": self.config["county"], "access_method": self.access_method,
            "base_url": SITE + INDEX, "terms_url": t["url"],
            "terms_summary": str(t["summary"]), "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"], "cost_model": t["cost_model"],
        }  # fmt: skip

    # -- fetching -------------------------------------------------------------------------
    def _get(self, url: str) -> bytes:
        resp = self.client.get(url)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} on {url}")
        return resp.content

    def _page(self, path: str) -> str:
        page = self._get(SITE + path).decode("utf-8", errors="replace")
        marker = challenge_marker(page)
        if marker is not None:
            raise ChallengeError(f"{self.source_id}: {marker} on {path}")
        return page

    def issues(self) -> list[tuple[date, str]]:
        """(day of issue, file) of every issue posted, newest first."""
        years = list(dict.fromkeys(_YEARS.findall(self._page(INDEX))))
        if not years:
            raise RuntimeError(f"{self.source_id}: the index links no years")
        found: dict[str, date] = {}
        for path in years:
            for raw in _FILE.findall(self._page(path)):
                file = html.unescape(raw)
                if (day := issue_day(file)) is not None:
                    found[file] = day
        if not found:
            raise RuntimeError(f"{self.source_id}: the index lists no issues")
        return sorted(((d, f) for f, d in found.items()), reverse=True)

    def partitions(self) -> Iterator[dict[str, str]]:
        for day, file in self.issues():
            if day >= self.config["first_day"]:
                yield {"issue": day.isoformat(), "file": file}

    def _issue(self, day: str, file: str) -> dict[str, Any]:
        pdf = self._get(f"{SITE}/getmedia/{file}")
        if not pdf:  # the county's file is empty (11 April 2025)
            return {"issue": day, "entries": [], "no_list": True}
        with pdf_engine("pdfminer"):
            lines = [(page, [(r.x, r.text, r.end or r.x) for r in runs])
                     for page, runs in pdf_lines(pdf)]  # fmt: skip
        try:
            return {"issue": day, **read_issue(lines, date.fromisoformat(day))}
        except ValueError as exc:
            raise ValueError(f"{self.source_id}: issue of {day}: {exc}") from exc

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: issue and file, or poll (a refresh: the newest POLL_ISSUES issues); limit
        (fixtures: the first and last N entries)."""
        p = request.params
        if "poll" in p:
            url = SITE + INDEX
            wanted = [(d.isoformat(), f) for d, f in self.issues()[:POLL_ISSUES]]
        else:
            url = f"{SITE}/getmedia/{p['file']}"
            wanted = [(p["issue"], p["file"])]
        issues = [self._issue(day, file) for day, file in wanted]
        if limit := int(p.get("limit") or 0):
            for i in issues:
                if len(i["entries"]) > 2 * limit:
                    i["entries"] = i["entries"][:limit] + i["entries"][-limit:]
        content = canonical_json({"issues": issues})
        return Fetched(self.source_id, url, self.client.now(), 200, content, "application/json")

    def health(self) -> HealthReport:
        try:
            found = self.issues()
        except (RuntimeError, OSError, ValueError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        return HealthReport(self.source_id, True, self.client.now(),
                            f"{len(found)} issues, the newest of {found[0][0]}",
                            ("issue",))  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.record import pseudonym

        data = json.loads(content)
        for e in (e for issue in data["issues"] for e in issue["entries"]):
            for side in ("from", "to"):
                e[side] = [pseudonym("name", n) for n in e[side]]
        return canonical_json(data)

    # -- normalizing ----------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        today = fetched.retrieved_at.astimezone(UTC).date()
        done: set[str] = set()
        for issue in json.loads(fetched.content)["issues"]:
            if issue.get("no_list"):
                ctx = RecordContext(fetched, self.config["county"], f"issue-{issue['issue']}",
                                    "journal_issue", issue)  # fmt: skip
                yield ctx.source_record()
                yield ctx.fact("data_issue", issue_code="list_not_printed",
                               target_table="instrument", detail=issue)  # fmt: skip
                continue
            if "recorded_to" not in issue:  # stored before 2026-12-24: the parties' key names
                issue = {**issue, "recorded_from": issue["from"], "recorded_to": issue["to"]}
            on = date.fromisoformat(issue["recorded_to"])
            if issue["unread"] or issue["year_misprinted"]:
                said = {k: issue[k] for k in ("issue", "recorded_from", "recorded_to", "unread",
                                              "year_misprinted")}  # fmt: skip
                ctx = RecordContext(fetched, self.config["county"], f"issue-{issue['issue']}",
                                    "journal_issue", said)  # fmt: skip
                yield ctx.source_record()
                wrongs = {"row_unreadable": issue["unread"],
                          "recording_year_misprinted": issue["year_misprinted"]}  # fmt: skip
                for code, wrong in wrongs.items():
                    if wrong:
                        yield ctx.fact("data_issue", issue_code=code,
                                       target_table="instrument", detail=said)  # fmt: skip
            alike: Counter[str] = Counter()
            for e in issue["entries"]:
                same = stable_id(issue["recorded_from"], issue["recorded_to"], e["kind"],
                                 str(e["amount"]), *e["from"], "/", *e["to"], "/",
                                 *e["parcels"])  # fmt: skip
                alike[same] += 1  # two entries alike in one issue are two documents
                key = same if alike[same] == 1 else f"{same}-{alike[same]}"
                if key in done:  # the period printed again in the next issue
                    continue
                done.add(key)
                yield from self._entry(fetched, today, issue, key, on, e)

    def doc_type(self, section: str, about: str | None) -> tuple[str, str]:
        """(doc_type_raw, doc_type) of an entry of the section, by the words beside it."""
        if section == "DEED":
            for name, kind in self.config["deed_kinds"].items():
                if about and re.search(rf"\b(?:{kind['words']})\b", about):
                    return str(name), str(kind["doc_type"])
        return section, str(self.config["doc_types"][section]["doc_type"])

    def _entry(self, fetched: Fetched, today: date, issue: Mapping[str, Any], key: str, on: date,
               e: Mapping[str, Any]) -> Iterator[NormalizedRow]:  # fmt: skip
        fips = self.config["county"]
        said = {**e, "recorded_from": issue["recorded_from"],
                "recorded_to": issue["recorded_to"]}  # fmt: skip
        ctx = RecordContext(fetched, fips, key, "journal_entry", said)
        yield ctx.source_record()
        if on > today:
            yield ctx.fact("data_issue", issue_code="recorded_after_retrieval",
                           target_table="instrument", detail={"on": on.isoformat()})  # fmt: skip
            return
        uid = f"{self.source_id}:{key}"
        amount = Decimal(e["amount"]) if e["amount"] else None
        mortgage = e["kind"] == "MORTGAGE"
        raw_type, doc_type = self.doc_type(e["kind"], e["about"])
        parcels = [n for n in e["parcels"] if n not in ("", "N/A")]
        legal = [" ".join(x for x in (n, p) if x and x != "N/A")
                 for n, p in zip(e["parcels"], e["places"], strict=True)]  # fmt: skip
        if raw_type == e["kind"]:
            legal.append(e["about"] or "")
        yield ctx.fact(
            "instrument", instrument_uid=uid, instrument_number=None, book_type="law_journal",
            book=f"Susquehanna County Legal Journal {issue['issue']}", page=str(e["page"]),
            doc_type_raw=raw_type, doc_type=doc_type, recorded_on=on, recorded_seq=None,
            executed_on=None, consideration=None if mortgage else amount or None,
            principal_amount=amount or None if mortgage else None, max_secured_amount=None,
            maturity_date=None, amount_source="index" if mortgage and amount else None,
            legal_desc_raw="; ".join(dict.fromkeys(x for x in legal if x)) or None,
        )  # fmt: skip
        sides = (("grantor", "borrower" if mortgage else "grantor", e["from"]),
                 ("grantee", "lender" if mortgage else "grantee", e["to"]))  # fmt: skip
        yield from party_rows(
            ctx, self.source_id, key, uid,
            [(side, role, [_ALIAS.sub("", n) for n in names]) for side, role, names in sides],
            frozenset(),
        )  # fmt: skip
        if amount is None:
            yield ctx.fact("data_issue", issue_code="amount_unreadable",
                           target_table="instrument", detail={"page": e["page"]})  # fmt: skip
        if e["run_on"]:
            yield ctx.fact("data_issue", issue_code="columns_run_together",
                           target_table="party", detail={"page": e["page"]})  # fmt: skip
        if not parcels and mortgage:
            yield ctx.fact("data_issue", issue_code="no_parcel_number",
                           target_table="instrument_parcel",
                           detail={"doc_type": doc_type})  # fmt: skip
        numbers = {n: parcel_number(n) for n in dict.fromkeys(parcels)}
        for n in dict.fromkeys(x for x in numbers.values() if x):
            yield ctx.fact("instrument_parcel", instrument_uid=uid, parcel_uid=f"{fips}-{n}",
                           method="index_parcel_id", evidence={"parcel_id": n})  # fmt: skip
        if odd := [n for n, read in numbers.items() if read is None]:
            yield ctx.fact("data_issue", issue_code="unparsable_parcel_number",
                           target_table="instrument_parcel", detail={"parcels": odd})  # fmt: skip
