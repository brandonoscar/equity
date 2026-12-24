"""Pennsylvania county legal journals on palegalads.org: judgments and liens entered each week.

A county bar association publishes the county's official legal journal. The Conference of County
Legal Journals hosts the issues, free and without a login, on one site:

    GET /legal-ads/<county>-county/page/<n>      ten issues a page, newest first
    GET /legal-ads/<county>-county/<issue>       one issue's page, with the link to its PDF
    GET /journals/pdf/<file>.pdf                 the issue

One partition per issue (config/courts_state/*.yaml, platform pa_legal_journal); the weekly refresh
is a poll of the newest issues, stored rows dropped (config/refresh.yaml, append). Read with
pdfminer: the PDFs are typeset text in two columns.

The Montgomery County Law Reporter's section 'JUDGMENTS AND LIENS ENTERED', 'Week Ending <day>':

    DOE, JANE: JOHN - ACME BANK, N.A.; 202612345; Certification of Judgment; $1,234.56.
    UNITED STATES INTERNAL REV. - entered claims against:
    Roe, Richard; 202670812; $405,570.00.

The debtor stands first, in capitals, then the creditor, the prothonotary's number, how the
judgment was entered, and its amount. Under an 'entered (municipal) claims against' heading the
creditor is the heading and the entry is a tax or municipal claim. An entry starts at its
column's left edge and its further lines are indented, in every issue since 2016.

What the print does not say, and how it is read:
  - The entry day. Only the week is printed, so entered_on is the last day of that week: the real
    day is up to a week earlier.
  - Parties after a colon are more parties on that side. A lone word there ('DOE, JANE: JOHN') is
    a given name printed without its surname: it is stored with the surname before it.
  - '$POSSESSION' and '$WRIT/EXEC' in place of an amount: a judgment without an amount.
  - Judgments entered in a suit already on the docket (most defaults) and satisfactions are not in
    this section, so a judgment here with no 'satisfied' event may have been paid.

Entries of one issue with the same number and amount are one judgment owed by every debtor named.
Mechanics lien claims are not judgments and are left out, as on the county viewers. An issue where
more than one entry in twenty cannot be read, or without the section, raises.

Rows per number: court_case (court pa.<county>.ccp), party and case_party (creditors, debtors), and
per judgment: judgment, judgment_detail, judgment_obligor, claim_holder and judgment_lien_filing
(42 Pa.C.S. 4303(a), as in psi_prothonotary.py).
"""

from __future__ import annotations

import html
import json
import re
import urllib.parse
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar, Protocol

import yaml

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.countysuite import (
    COURT_LEVELS,
    ENTRY_METHODS,
    FILING_KINDS,
    JUDGMENT_TYPES,
    Category,
    key,
)
from equity.adapters.http import PoliteClient
from equity.adapters.pdf_lists import pdf_lines
from equity.adapters.pdf_table import Text, pdf_engine
from equity.adapters.recorder_platform import ChallengeError, challenge_marker
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR, source_params
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

PLATFORM = "pa_legal_journal"
COURTS_DIR = CONFIG_DIR / "courts_state"
SITE = "https://www.palegalads.org"
MAX_UNREAD = 0.05  # share of a section's entries that may be unreadable
MAX_LIST_PAGES = 200
POLL_ISSUES = 4  # a weekly refresh reads the newest four, so a missed week is caught up

_ISSUE_NUMBER = re.compile(r"Vol\D*(\d+)\D+(\d+)\D*$", re.I)
_PDF = re.compile(r'(?:href|src|data)="([^"#]+\.pdf)', re.I)
_SECTION = re.compile(r"JUDGMENTS AND LIENS ENTERED")
_NO_FILE = re.compile(r'(?:href|data)="[^"]*/journals/pdf/(?:#[^"]*)?"', re.I)
_NOT_PRINTED = re.compile(r"^not available\b", re.I)  # the week's list missed the press
_WEEK = re.compile(r"Week Ending ([A-Z][a-z]+ \d{1,2}, \d{4})")
_CAPTION = re.compile(r"Defendant.{0,3} Name Appears|First in Capital Letters", re.I)
_CLAIMS = re.compile(r"(?P<who>.+?) ?- ?entered (?P<what>[a-z ]*?claims?) against:?")
# The last part is the amount, or in capitals what the judgment is for ('POSSESSION').
_ENTRY = re.compile(
    r"(?P<debtors>[^;]+?)(?: - (?P<creditors>[^;]+?))?; ?(?P<number>(?:19|20)\d{7}); ?"
    r"(?:(?P<kind>[^;$]+); ?)?(?:\$ ?|(?=[A-Z]{4}[A-Z ./]*$))(?P<amount>[^;]*?)\.?"
)
_MONEY = re.compile(r"([\d,]+)(?:\. ?(\d\d))?")
_FURNITURE = re.compile(r"^— ?\d+ ?—$|^Copyright ©|LAW REPORTER|^\d{1,2}/\d{1,2}/\d{4}|^Vol\. ?\d")


@dataclass(frozen=True)
class JournalConfig:
    path: Path
    source_id: str
    county: str
    fips: str
    slug: str
    oldest_issue: tuple[int, int]
    column_split: float
    entry_edges: tuple[float, float]
    kinds: tuple[tuple[str, Category], ...]
    claims: tuple[tuple[str, str], ...]
    excluded_words: tuple[str, ...]
    terms: Mapping[str, Any]

    def category(self, kind: str) -> Category | None:
        """The first configured prefix the printed kind starts with; None when none does."""
        k = key(kind)
        return next((c for prefix, c in self.kinds if k.startswith(prefix)), None)

    def claim_kind(self, who: str, what: str) -> str:
        """What a claim under a heading is, by the first configured word in the heading."""
        text = key(f"{who} {what}")
        return next((name for word, name in self.claims if word in text), key(what))


def load_config(path: Path) -> JournalConfig:
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    if d.get("platform") != PLATFORM:
        raise ValueError(f"{path}: platform is not {PLATFORM}")
    kinds: list[tuple[str, Category]] = []
    for name, spec in d["kinds"].items():
        c = Category(**(spec or {}))
        if c.court_level not in COURT_LEVELS or c.entry_method not in ENTRY_METHODS:
            raise ValueError(f"{path}: {name!r}: unknown court_level or entry_method")
        if c.filing_kind not in FILING_KINDS or c.judgment_type not in JUDGMENT_TYPES:
            raise ValueError(f"{path}: {name!r}: unknown filing_kind or judgment_type")
        kinds.append((key(name), c))
    fips = str(d["fips"])
    if not re.fullmatch(r"42\d{3}", fips):
        raise ValueError(f"{path}: fips is a Pennsylvania county code")
    volume, number = (int(x) for x in d["oldest_issue"])
    left, right = (float(x) for x in d["entry_edges"])
    return JournalConfig(
        path=path, source_id=str(d["source_id"]), county=str(d["county"]), fips=fips,
        slug=str(d["slug"]), oldest_issue=(volume, number),
        column_split=float(d["column_split"]), entry_edges=(left, right), kinds=tuple(kinds),
        claims=tuple((key(k), key(v)) for k, v in d["claims"].items()),
        excluded_words=tuple(key(x) for x in d["excluded_words"]), terms=d["terms"],
    )  # fmt: skip


def config_paths(directory: Path = COURTS_DIR) -> list[Path]:
    rx = re.compile(rf"^platform:\s*{PLATFORM}\s*$", re.MULTILINE)
    return sorted(p for p in directory.glob("*.yaml") if rx.search(p.read_text(encoding="utf-8")))


# -- reading the site and the page --------------------------------------------------------
def issue_number(slug: str) -> tuple[int, int] | None:
    """'Montgomery-County,-Vol.-163,-Issue-01' -> (163, 1); None when the title has no number."""
    m = _ISSUE_NUMBER.search(slug)
    return (int(m.group(1)), int(m.group(2))) if m else None


def issue_links(page: str, slug: str) -> list[str]:
    """The issues an index page lists, in page order."""
    rx = re.compile(rf'href="[^"]*/legal-ads/{re.escape(slug)}/([^"/]+)"')
    return list(dict.fromkeys(html.unescape(x) for x in rx.findall(page)))


def join_runs(runs: Sequence[Text]) -> str:
    """The runs of one line as text. The typesetting breaks a run where it tightens two letters
    ('V' 'ALLEY'): runs that touch are one word, runs apart are two."""
    out = ""
    end: float | None = None
    for r in runs:
        if out and (end is None or r.x - end > 0.5) and not out.endswith(" "):
            out += " "
        out += r.text
        end = r.end
    return " ".join(out.split())


def page_shift(starts: Sequence[float], edges: tuple[float, float]) -> float:
    """How far right of the usual place a page's two columns are set (some issues are set on a
    wider margin): 0 unless no line starts at the usual left edge and lines start at both edges
    of the same two columns moved over."""
    at = Counter(round(x) for x in starts)
    left, right = (round(e) for e in edges)

    def lines(x: int) -> int:
        return at[x - 1] + at[x] + at[x + 1]

    if lines(left) >= 3:
        return 0.0
    moved = [d for d in range(-25, 41) if lines(left + d) >= 3 and lines(right + d) >= 3]
    if not moved:
        return 0.0
    # The leftmost: further right stand the entries' indented lines.
    near = [d for d in moved if d <= moved[0] + 2]
    return float(max(near, key=lambda d: at[left + d] + at[right + d]))


def column_lines(pdf: bytes, split: float, edges: tuple[float, float]) -> list[tuple[float, str]]:
    """(x of its first glyph, text) of every line, each page's left column before its right, the
    page moved back to the usual margin."""
    with pdf_engine("pdfminer"):
        lines = pdf_lines(pdf)
    pages: dict[int, list[list[Text]]] = {}
    for page, runs in lines:
        pages.setdefault(page, []).append([r for r in runs if r.text.strip()])
    out = []
    for _, page_lines in sorted(pages.items()):
        shift = page_shift(_starts(page_lines, split), edges)
        for right in (False, True):
            for runs in page_lines:
                side = [r for r in runs if (r.x - shift >= split) == right]
                text = join_runs(side)
                if text:
                    out.append((side[0].x - shift, text))
    return out


def _starts(page_lines: Sequence[Sequence[Text]], split: float) -> list[float]:
    """Where the lines of both columns start: a line's first run, and any run that stands well
    clear of the one before it."""
    out = []
    for runs in page_lines:
        end: float | None = None
        for r in runs:
            if end is None or (r.x >= split and r.x - end > 5):
                out.append(r.x)
            end = r.end
    return out


def printed_amount(value: str) -> Decimal | None:
    """'1,234.56' -> 1234.56; words in the amount's place and zero -> None."""
    m = _MONEY.match(value.strip())
    if m is None:
        return None
    return Decimal(f"{m.group(1).replace(',', '')}.{m.group(2) or '00'}") or None


def names(side: str) -> list[str]:
    """'DOE, JANE: JOHN: ACME LLC' -> ['DOE, JANE', 'DOE, JOHN', 'ACME LLC'] (module docstring)."""
    out: list[str] = []
    surname = ""
    for part in (" ".join(p.split()) for p in side.split(":")):
        if not part:
            continue
        if "," in part:
            surname = part.split(",", 1)[0]
        elif " " not in part and surname:
            part = f"{surname}, {part}"
        out.append(part)
    return list(dict.fromkeys(out))


def _week_without_section(lines: Sequence[tuple[float, str]]) -> date | None:
    """The week of an issue printed without the judgments section (Vol. 158 No. 52 goes from
    EXECUTIONS ISSUED to SUITS BROUGHT). None when no line speaks of judgments and liens but
    those two sections are not both there: the page is not as it was."""
    text = [t for _, t in lines]
    if any("JUDGMENTS AND LIENS" in t.upper() for t in text) or "EXECUTIONS ISSUED" not in text:
        return None
    if "SUITS BROUGHT" not in text:
        return None
    for t in text[text.index("SUITS BROUGHT") :]:
        if m := _WEEK.search(t):
            return datetime.strptime(m.group(1), "%B %d, %Y").date()  # noqa: DTZ007 (a day)
    return None


def _without_court_lists(lines: Sequence[tuple[float, str]]) -> bool:
    """An issue printed with its notices but none of the court's lists (Vol. 157 No. 15, April
    2020, the courts being closed)."""
    text = [t for _, t in lines]  # the headings are in capitals; the contents page is not
    lists = ("JUDGMENTS AND LIENS", "EXECUTIONS ISSUED", "SUITS BROUGHT")
    return "ESTATE NOTICES" in text and not any(name in t for t in text for name in lists)


def read_section(lines: Sequence[tuple[float, str]], edges: tuple[float, float],
                 cfg: JournalConfig) -> dict[str, Any]:  # fmt: skip
    """The judgments and liens section of an issue: its entries, and how many lines of entry
    shape could not be read."""
    start = next((i for i, (_, t) in enumerate(lines) if _SECTION.search(t)), None)
    if start is None and (missed := _week_without_section(lines)):
        return {"entries": [], "unread": 0, "left_out": 0, "not_printed": [missed.isoformat()]}
    if start is None and _without_court_lists(lines):
        return {"entries": [], "unread": 0, "left_out": 0, "not_printed": [], "no_lists": True}
    if start is None:
        raise ValueError("no section 'JUDGMENTS AND LIENS ENTERED'")
    entries: list[tuple[date | None, str]] = []
    week: date | None = None
    not_printed: list[str] = []
    stray = 0
    for x, text in lines[start + 1 :]:
        if _FURNITURE.search(text):
            continue
        if _NOT_PRINTED.search(text) and week is not None:
            not_printed.append(week.isoformat())
            continue
        if m := _WEEK.search(text):
            week = datetime.strptime(m.group(1), "%B %d, %Y").date()  # noqa: DTZ007 (a day)
        elif any(abs(x - e) <= 4 for e in edges):
            entries.append((week, text))
        elif any(0 < x - e <= 15 for e in edges):
            if entries:
                entries[-1] = (entries[-1][0], f"{entries[-1][1]} {text}")
        elif text.isupper():
            break  # the next section's centered heading
        elif not _CAPTION.search(text):
            stray += 1  # neither an entry nor its further line: the page is not as it was
    read: list[dict[str, Any]] = []
    unread, left_out = stray, 0
    who = kind_under = ""
    for week_ending, text in entries:
        if m := _CLAIMS.fullmatch(text):
            who, kind_under = m["who"].strip(), cfg.claim_kind(m["who"], m["what"])
            continue
        m = _ENTRY.fullmatch(text)
        if m is None or week_ending is None or not (m["creditors"] or who):
            unread += 1
            continue
        kind = key(m["kind"] or (kind_under if not m["creditors"] else ""))
        if any(w in kind for w in cfg.excluded_words):
            left_out += 1
            continue
        amount = printed_amount(m["amount"])
        read.append({
            "number": m["number"], "week_ending": week_ending.isoformat(), "kind": kind,
            "amount": str(amount) if amount is not None else None,
            "amount_word": None if amount is not None else m["amount"].strip() or None,
            "debtors": names(m["debtors"]),
            "creditors": names(m["creditors"]) if m["creditors"] else [who],
        })  # fmt: skip
    return {"entries": read, "unread": unread, "left_out": left_out,
            "not_printed": not_printed}  # fmt: skip


class JournalConfigLike(Protocol):
    """What the site's code needs of a county's config."""

    @property
    def slug(self) -> str: ...
    @property
    def fips(self) -> str: ...
    @property
    def oldest_issue(self) -> tuple[int, int]: ...
    @property
    def terms(self) -> Mapping[str, Any]: ...


class NotPosted(RuntimeError):
    """The issue has its page on the site, but no file was put up with it."""


def not_posted_rows(fetched: Fetched, fips: str, issue: str, table: str,
                    code: str = "issue_not_posted") -> Iterator[NormalizedRow]:  # fmt: skip
    said = {"issue": issue}
    ctx = RecordContext(fetched, fips, f"issue-{issue}", "journal_issue", said)
    yield ctx.source_record()
    yield ctx.fact("data_issue", issue_code=code, target_table=table, detail=said)


class JournalSite(Adapter):
    """One county's journal on palegalads.org: its issues and their PDFs."""

    access_method: ClassVar[str] = "html"
    config: ClassVar[Any]  # a JournalConfigLike

    @property
    def place(self) -> JournalConfigLike:
        return self.config  # type: ignore[no-any-return]

    def __init__(self, client: PoliteClient | None = None) -> None:
        params = source_params(self.source_id)
        self.client = client or PoliteClient(
            min_interval_s=float(params["min_interval_s"]), timeout_s=120.0, retries=4,
            backoff_s=10.0,
        )  # fmt: skip

    def source_row(self) -> Mapping[str, Any]:
        t = self.place.terms
        return {
            "source_id": self.source_id, "kind": "court", "jurisdiction": self.place.fips,
            "access_method": self.access_method, "base_url": self.index_url(1),
            "terms_url": t["url"], "terms_summary": str(t["summary"]),
            "terms_checked_on": t["checked_on"], "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }  # fmt: skip

    # -- fetching -------------------------------------------------------------------------
    def index_url(self, page: int) -> str:
        return f"{SITE}/legal-ads/{self.place.slug}" + (f"/page/{page}" if page > 1 else "")

    def _get(self, url: str) -> bytes:
        resp = self.client.get(url)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} on {url}")
        return resp.content

    def _pdf(self, issue: str) -> tuple[str, bytes]:
        """An issue's PDF and its address. Some links lead to the site's 'Page Not Found' page."""
        url = self.pdf_url(issue)
        pdf = self._get(url)
        if b"<title>Page Not Found" in pdf[:2000]:
            raise NotPosted(f"{self.source_id}: {issue}: its PDF is not on the site")
        return url, pdf

    def _page(self, url: str) -> str:
        page = self._get(url).decode("utf-8", errors="replace")
        marker = challenge_marker(page)
        if marker is not None:
            raise ChallengeError(f"{self.source_id}: {marker} on {url}")
        return page

    def issues(self) -> Iterator[str]:
        """The issues from oldest_issue on, newest first. An issue put up twice is read once; one
        whose title has no number is kept."""
        seen: set[str] = set()
        numbers: set[tuple[int, int]] = set()
        for page in range(1, MAX_LIST_PAGES + 1):
            new = [s for s in issue_links(self._page(self.index_url(page)), self.place.slug)
                   if s not in seen]  # fmt: skip
            if not new:
                if page == 1:
                    raise RuntimeError(f"{self.source_id}: the index lists no issues")
                return
            seen.update(new)
            old = 0
            for slug in new:
                number = issue_number(slug)
                if number is not None:
                    if number < self.place.oldest_issue:
                        old += 1
                        continue
                    if number in numbers:
                        continue
                    numbers.add(number)
                yield slug
            if old == len(new):
                return  # a whole page before the window: the rest is older

    def pdf_url(self, issue: str) -> str:
        page = self._page(f"{self.index_url(1)}/{urllib.parse.quote(issue, safe='')}")
        links = [html.unescape(x) for x in _PDF.findall(page) if "/journals/" in x]
        if not links and _NO_FILE.search(page):
            raise NotPosted(f"{self.source_id}: {issue} was put up without its PDF")
        if not links:
            raise RuntimeError(f"{self.source_id}: {issue} links no PDF")
        # The page writes its link as .../../journals/pdf/<file>.
        return f"{SITE}/journals/" + links[0].split("/journals/", 1)[1]

    def health(self) -> HealthReport:
        try:
            found = issue_links(self._page(self.index_url(1)), self.place.slug)
        except (RuntimeError, OSError, ValueError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        return HealthReport(self.source_id, bool(found), self.client.now(),
                            f"{len(found)} issues on the first page",
                            ("issue",) if found else ())  # fmt: skip


class LegalJournalJudgments(JournalSite):
    """Base class; adapter_for() makes one subclass per county config."""

    source_id: ClassVar[str] = "pa_legal_journal.base"
    adapter_version: ClassVar[str] = "1"
    pii_fields: ClassVar[tuple[str, ...]] = ("debtors", "creditors")
    # Each refresh poll is a new part; rows already stored are dropped (equity.lake).
    append_polls: ClassVar[bool] = True
    config: ClassVar[JournalConfig]

    def partitions(self) -> Iterator[dict[str, str]]:
        """One partition per issue."""
        for issue in self.issues():
            yield {"issue": issue}

    def read_issue(self, issue: str) -> tuple[str, dict[str, Any]]:
        """(the PDF's address, its section read) of one issue."""
        cfg = self.config
        try:
            url, pdf = self._pdf(issue)
        except NotPosted:
            none = {"entries": [], "unread": 0, "left_out": 0, "not_printed": []}
            return f"{self.index_url(1)}/{issue}", {**none, "not_posted": True}
        body = read_section(
            column_lines(pdf, cfg.column_split, cfg.entry_edges), cfg.entry_edges, cfg
        )
        total = len(body["entries"]) + body["left_out"] + body["unread"]
        empty = total == 0 and not body["not_printed"] and not body.get("no_lists")
        if empty or body["unread"] > max(MAX_UNREAD * total, 1):
            raise ValueError(f"{self.source_id}: {issue}: {body['unread']} of {total} entries "
                             "could not be read")  # fmt: skip
        return url, body

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: issue (its title in the site's links) or poll (a refresh: the newest
        POLL_ISSUES issues); limit (fixtures: the first N entries)."""
        p = request.params
        if "poll" in p:
            url = self.index_url(1)
            issues = issue_links(self._page(url), self.config.slug)[:POLL_ISSUES]
            if not issues:
                raise RuntimeError(f"{self.source_id}: the index lists no issues")
            read = {i: self.read_issue(i)[1] for i in issues}
        else:
            url, body = self.read_issue(p["issue"])
            read = {p["issue"]: body}
        if limit := p.get("limit"):
            read = {i: {**b, "entries": b["entries"][: int(limit)]} for i, b in read.items()}
            url += f"#limit={int(limit)}"
        content = canonical_json({"issues": [{"issue": i, **b} for i, b in read.items()]})
        return Fetched(self.source_id, url, self.client.now(), 200, content, "application/json")

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.record import pseudonym

        data = json.loads(content)
        for e in (e for issue in data["issues"] for e in issue["entries"]):
            for side in ("debtors", "creditors"):
                e[side] = [pseudonym("name", n) for n in e[side]]
        return canonical_json(data)

    # -- normalizing ----------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        by_number: dict[str, list[Mapping[str, Any]]] = {}
        for issue in json.loads(fetched.content)["issues"]:
            if issue.get("not_posted"):
                yield from not_posted_rows(fetched, self.config.fips, issue["issue"], "judgment")
            if issue.get("no_lists"):
                yield from not_posted_rows(fetched, self.config.fips, issue["issue"], "judgment",
                                           "issue_without_court_lists")  # fmt: skip
            for e in issue["entries"]:
                by_number.setdefault(e["number"], []).append(e)
            for week in issue.get("not_printed", ()):
                # "Not available during time of print", or no section: that week is missing here.
                said = {"issue": issue["issue"], "week_ending": week}
                ctx = RecordContext(fetched, self.config.fips, f"week-{week}", "journal_week",
                                    said)  # fmt: skip
                yield ctx.source_record()
                yield ctx.fact("data_issue", issue_code="week_not_printed",
                               target_table="judgment", detail=said)  # fmt: skip
        for number, entries in by_number.items():
            yield from self._case(fetched, number, entries)

    def _case(self, fetched: Fetched, number: str,
              entries: Sequence[Mapping[str, Any]]) -> Iterator[NormalizedRow]:  # fmt: skip
        cfg = self.config
        prefix = f"pa.{cfg.county.lower()}"
        case_no = f"{number[:4]}-{number[4:]}"
        uid = f"{prefix}:{case_no}"
        ctx = RecordContext(fetched, cfg.fips, number, "journal_entry",
                            {"number": number, "entries": list(entries)})  # fmt: skip
        yield ctx.source_record()
        yield ctx.fact(
            "court_case", case_uid=uid, court_id=f"{prefix}.ccp", case_number_raw=number,
            case_number_norm=case_no, case_type=entries[0]["kind"] or None, nature_of_suit=None,
            filed_on=None, closed_on=None, status=None,
        )  # fmt: skip
        parties: dict[tuple[str, str], str] = {}
        for e in entries:
            for role, side in (("creditor", "creditors"), ("debtor", "debtors")):
                for name in e[side]:
                    if ck := clean(name):
                        parties.setdefault((role, ck), name)
        for (role, ck), name in sorted(parties.items()):
            nc = classify(name)
            party_id = stable_id(self.source_id, uid, role, ck)
            yield ctx.fact(
                "party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
                org_form=nc.org_form, org_name_norm=nc.org_name_norm, address_id=None,
            )  # fmt: skip
            yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)
        judgments: dict[str | None, list[Mapping[str, Any]]] = {}
        for e in entries:
            judgments.setdefault(e["amount"], []).append(e)
        for i, rows in enumerate(judgments.values(), 1):
            yield from self._judgment(ctx, uid, f"{uid}:J{i}", rows)

    def _judgment(self, ctx: RecordContext, uid: str, jid: str,
                  rows: Sequence[Mapping[str, Any]]) -> Iterator[NormalizedRow]:  # fmt: skip
        cfg = self.config
        first = rows[0]
        cat = cfg.category(first["kind"])
        if cat is None:
            yield ctx.fact("data_issue", issue_code="case_category_unmapped",
                           target_table="court_case",
                           detail={"case_uid": uid, "category": first["kind"]})  # fmt: skip
            cat = Category()
        entered = max(date.fromisoformat(r["week_ending"]) for r in rows)
        amount = Decimal(first["amount"]) if first["amount"] else None
        yield ctx.fact(
            "judgment", judgment_uid=jid, case_uid=uid, entered_on=entered, principal=amount,
            interest=None, costs=None, rate=None, judgment_type=cat.judgment_type,
            lien_instrument_uid=None,
        )  # fmt: skip
        yield ctx.fact(
            "judgment_detail", judgment_uid=jid, entry_method=cat.entry_method,
            court_level=cat.court_level, service_method=None, served_on=None,
            defendant_appeared=None, defendant_represented=None, vacate_motion_on=None,
            vacate_result=None, appeal_filed_on=None, appeal_result=None,
        )  # fmt: skip
        for ck in sorted({clean(n) for r in rows for n in r["debtors"]} - {""}):
            yield ctx.fact("judgment_obligor", judgment_uid=jid,
                           party_id=stable_id(self.source_id, uid, "debtor", ck),
                           role="principal", liability="unknown", liable_amount=None)  # fmt: skip
        for ck in sorted({clean(n) for r in rows for n in r["creditors"]} - {""}):
            yield ctx.fact(
                "claim_holder", claim_uid=jid, claim_kind="judgment",
                holder_party_id=stable_id(self.source_id, uid, "creditor", ck),
                holder_type="original_creditor", held_from=entered, via="original",
                via_uid=None, attorney_party_id=None,
            )  # fmt: skip
        yield ctx.fact(
            "judgment_lien_filing", judgment_uid=jid, county_fips=cfg.fips, venue="court",
            filing_kind=cat.filing_kind, filed_on=entered, instrument_uid=None,
            index_reference=f"{cfg.county} County Prothonotary {uid.split(':', 1)[1]}",
        )  # fmt: skip


def adapter_for(cfg: JournalConfig) -> type[LegalJournalJudgments]:
    return type(
        "LegalJournal_" + cfg.source_id.replace(".", "_"),
        (LegalJournalJudgments,),
        {"config": cfg, "source_id": cfg.source_id, "__module__": __name__},
    )


def all_legal_journal_adapters(directory: Path = COURTS_DIR) -> list[type[LegalJournalJudgments]]:
    return [adapter_for(load_config(p)) for p in config_paths(directory)]
