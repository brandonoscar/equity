"""Hamilton County (IN) Clerk: civil money judgments from the weekly Judgment Books.

The Clerk publishes the county's judgment docket as PDFs in a public file browser
(secure2.hamiltoncounty.in.gov/judgmentdocuments; config/courts_state/
in.hamilton.judgment_dockets.yaml), one folder per collection and year:

    Judgment Dockets       Circuit Court and Superior Courts 1, 2, 3 and 5, weekly from July 2015
    Small Claim Judgments  Superior Courts 4, 6 and 7 (4, 5 and 6 in 2016), weekly from 2016

Each week and court group has a "Judgment Book" PDF and an "Index" PDF. File names are typed
by hand ('2026 1204 Judgment Book(Hamilton County - D05)', '1-16-26 Index (...)', typos,
'(2)' copies, a week filed in the other collection), so nothing is read from a name: the
kind, court group and printed date come from the PDF's own header and footer.

Judgment Book: one entry per judgment entered in the judgment docket: the debtors ("Judgment
Against", one per line, long names wrapped), the creditors ("Judgment In Favor") and the
amount; the entered date (into the docket) and the signed date (the judgment's); the judgment
docket book and page (the year and MMDD of the docket week); the Record of Judgments and
Orders (RJO) book and page; details (court costs included?, interest start, period and rate,
pre-judgment interest, attorney fees); free-text remarks; and, in later years, "Amended?"
ORIG or AMND (an amended judgment, entered again at its first docket page).
Index: one entry per judgment debtor: the full name (aliases on lines that start with a
space: " AKA ..."), the debtor's address, the case, the dates, the docket page and the
creditors.

Reading (read_document): pdfminer.six glyph by glyph; each run of text goes to the column
whose header label is nearest (the columns moved a few points between 2015 and 2026; the RJO
"Book" label sits 2 points higher; Details sit 1.6 points above their row's baseline). Name
and creditor cells keep their printed lines with their geometry, so a wrapped name can be
told from two names at normalize time (split_cell) without fetching again.

Joining (normalize), within one partition: a book entry and the index entries of the same
judgment share the case number, signed date and docket book and page; when several judgments
share those, an index name goes to the judgment whose debtor text contains it (a name none
of them contains is left out, with a data_issue 'judgment_index_unmatched'). Debtor names
and addresses come from the index (the book's debtor column is narrow and its wraps are
ambiguous); a judgment with no index entry keeps the book's names, split by split_cell, with
no address, and a data_issue 'judgment_index_missing'. Creditors come from the index (a wider
column) when it has them, else from the book. Index entries with no book entry make a
judgment with no amount and a data_issue 'judgment_book_missing' (a week whose book is not
posted), except those of cumulative indexes (entries over more than CUMULATIVE_DAYS days:
the quarterly and annual indexes repeat the weekly ones, often of the previous year's folder),
which are dropped.

Kept: the case types in the config (Indiana Administrative Rule 8 codes: civil collection,
tort, plenary, mortgage foreclosure, miscellaneous civil, small claims, evictions). Criminal,
family, juvenile, probate, tax sale and court-business entries are dropped (see the config).

One judgment per docket entry: judgment_uid = case_uid:book-page:hash(signed date, debtor
text). An AMND entry is the same judgment amended (same docket page, signed date and
debtors): it replaces the ORIG entry when both are in the partition and keeps its uid
otherwise, so a later poll stores it as a new version. ORIG entries that share the key but
differ in amount are told apart by '#2', '#3' in amount order.

Rows: court_case (court from the case number: 29C01 circuit, 29D02 superior court 2; type
and nature of suit from the config), party and case_party (debtor, creditor; the debtor's
address from the index), judgment (entered_on: the signed date, else the entered date;
principal: the amount; costs: attorney fees when given; rate: the interest rate in percent as
a fraction, 8.00 -> 0.08; interest: none, since pre-judgment interest is 0.00 in every sampled
entry and its unit is not stated; type 'money' or the config's per case type),
judgment_detail (court level by the config, entry method unknown), judgment_obligor (each
debtor of the judgment: principal, liability unknown), claim_holder (each creditor: original
creditor from entry) and judgment_lien_filing (venue court, kind docketed, filed on the
entered date, "Judgment Docket <book> p. <page>; RJO <book> p. <page>": an Indiana money
judgment is a lien on the debtor's real estate in the county once entered and indexed in the
judgment docket, IC 34-55-9-2; the lien itself is not claimed here). A date after the PDF's
printed date is a typo and dropped; a judgment left with no date is a data_issue
'judgment_date_missing' instead of a judgment row.

Partitions: one per collection year folder, newest first, from the live listing. A refresh
poll ({"poll": <time>}, config/refresh.yaml append mode) reads the files of this year's and
last year's folders that changed in the last poll_days days (config/sources.yaml); rows
already stored are dropped (equity.lake.drop_known).
"""

from __future__ import annotations

import io
import json
import re
import urllib.parse
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from functools import cache
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import normalized_address, parse_line_city_zip
from equity.config import CONFIG_DIR, source_params
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

SOURCE_ID = "in.hamilton.judgment_dockets"
CONFIG = "courts_state/in.hamilton.judgment_dockets.yaml"
COUNTY = "18057"
# An index whose entries were entered over more days than this is a cumulative (quarterly or
# annual) index, not a weekly one: the weekly indexes of a year span at most 6 days.
CUMULATIVE_DAYS = 31
# judgment.judgment_type values (V0005 CHECK).
JUDGMENT_TYPES = ("money", "deficiency", "default", "consent", "other")

CASE = re.compile(r"^(\d{2})([A-Z])(\d{2})-(\d{4})-([A-Z][A-Z0-9])-(\d{3,6})$")
DATE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_PAGE = re.compile(r"^Page\s+\d+\s+of\s+\d+$")
LINE_TOLERANCE = 2.0  # points: runs on baselines closer than this are one line (Details: 1.6)
RUN_GAP = 0.3  # a glyph more than this x the font size past the previous one starts a run


# -- reading a PDF --------------------------------------------------------------------------
@dataclass(frozen=True)
class Run:
    """A run of glyphs on one baseline: where it starts, where its first word and its last
    glyph end (for the word-wrap test), and its text."""

    page: int
    x: float
    y: float
    end: float
    first: float
    text: str


def pdf_runs(pdf: bytes) -> list[Run]:
    """Text runs of every page, read glyph by glyph with pdfminer.six (no layout analysis)."""
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LTChar, LTContainer, LTItem

    def glyphs(item: LTItem) -> Iterator[LTChar]:
        if isinstance(item, LTChar):
            yield item
        elif isinstance(item, LTContainer):
            for child in item:
                yield from glyphs(child)

    out: list[Run] = []
    for page_no, page in enumerate(extract_pages(io.BytesIO(pdf), laparams=None)):
        run: list[LTChar] = []
        for ch in glyphs(page):
            if run:
                last = run[-1]
                step = ch.matrix[4] - last.x1
                if abs(ch.matrix[5] - last.matrix[5]) > 0.5 or not (
                    -1.0 <= step <= RUN_GAP * max(last.size, 1.0)
                ):
                    out.append(_run(run, page_no))
                    run = []
            run.append(ch)
        if run:
            out.append(_run(run, page_no))
    return out


def _run(glyphs: list[Any], page: int) -> Run:
    text = "".join(g.get_text() for g in glyphs)
    first = glyphs[-1].x1
    seen = False
    for g in glyphs:
        if g.get_text().isspace():
            if seen:
                break
            continue
        seen = True
        first = g.x1
    return Run(page, round(float(glyphs[0].matrix[4]), 2), round(float(glyphs[0].matrix[5]), 2),
               round(float(glyphs[-1].x1), 2), round(float(first), 2), text)  # fmt: skip


# Header labels -> column. The second "Book" of a Judgment Book is the RJO book (its "RJO"
# label sits above it). The Index's second header row puts "Judgment In Favor" under
# "Address": that column holds the debtor's address above the case-number line and the
# creditor below it.
_LABELS = {
    "Judgment Against": "against", "Judgment In Favor": "favor", "Address": "address",
    "Entered": "entered", "Book": "book", "Details": "details", "Amended?": "amended",
}  # fmt: skip
_RULE = re.compile(r"^_+$")


def _anchors(runs: list[Run], top: float, bottom: float) -> dict[str, float]:
    """Column -> x of its header label, from the header rows between y top and bottom."""
    out: dict[str, float] = {}
    for r in sorted(runs, key=lambda r: r.x):
        if not bottom - 1 <= r.y <= top + 3:  # the RJO "Book" sits 2 points higher
            continue
        col = _LABELS.get(r.text.strip())
        if col == "book" and "book" in out:
            col = "rjo"
        if col == "favor" and "address" in out:
            continue
        if col is not None and col not in out:
            out[col] = r.x
    return out


def _lines(runs: list[Run]) -> list[list[Run]]:
    """Runs grouped into lines by baseline, top to bottom, each left to right."""
    out: list[list[Run]] = []
    for r in sorted(runs, key=lambda r: (-r.y, r.x)):
        if out and abs(out[-1][0].y - r.y) <= LINE_TOLERANCE:
            out[-1].append(r)
        else:
            out.append([r])
    return [sorted(line, key=lambda r: r.x) for line in out]


def _geo(r: Run) -> list[Any]:
    """A cell line as stored: [text, x, end, end of its first word]."""
    return [r.text, r.x, r.end, r.first]


def read_document(pdf: bytes) -> dict[str, Any]:
    """A Judgment Book or Index as data: its kind, court group, printed date, column header
    positions and entries. Each entry holds the cells of one judgment (a Book) or one debtor
    of a judgment (an Index); name and creditor cells keep each printed line with its
    geometry, so a name wrapped onto two lines can be told from two names (see split_cell).
    A PDF that is not one of these reports reads as kind None with no entries."""
    runs = pdf_runs(pdf)
    by_page: dict[int, list[Run]] = {}
    for r in runs:
        by_page.setdefault(r.page, []).append(r)
    doc: dict[str, Any] = {"kind": None, "court_group": None, "printed_on": None,
                           "pages": len(by_page), "columns": {}, "entries": []}  # fmt: skip
    entries: list[dict[str, Any]] = doc["entries"]
    cur: dict[str, Any] | None = None
    tail = False
    for page in sorted(by_page):
        prs = by_page[page]
        head = next((r for r in prs if r.text.strip() == "Judgment Against"), None)
        sub = next((r for r in prs if r.text.strip() == "Case Number"), None)
        if head is None or sub is None or sub.y >= head.y:
            continue
        cols = _anchors(prs, head.y, sub.y)
        if "against" not in cols or "entered" not in cols:
            continue
        if doc["kind"] is None:
            doc["columns"] = cols
            above = [r for r in prs if r.y > head.y + 20]
            texts = [r.text.strip() for r in sorted(above, key=lambda r: (-r.y, r.x))]
            doc["kind"] = ("book" if "Judgment Book" in texts
                           else "index" if "Index" in texts else None)  # fmt: skip
            group = [t for t in texts if t and t not in
                     ("Judgment Book", "Index", "Printed Date:", "RJO")]  # fmt: skip
            doc["court_group"] = " ".join(" ".join(group).split()) or None
        footer = [r for r in prs if _PAGE.match(r.text.strip())]
        floor = max(r.y for r in footer) + 2 if footer else float("-inf")
        if footer and doc["printed_on"] is None:
            near = [r.text.strip() for r in prs if abs(r.y - footer[0].y) <= LINE_TOLERANCE]
            on = [t for t in near if DATE.match(t)]
            doc["printed_on"] = on[0] if on else None
        names = sorted(cols, key=lambda c: cols[c])
        for line in _lines([r for r in prs if floor < r.y < sub.y - 6]):
            cells: dict[str, list[Run]] = {}
            for r in line:
                if not r.text.strip() or _RULE.match(r.text.strip()):
                    continue
                col = min(names, key=lambda c: abs(cols[c] - r.x))
                cells.setdefault(col, []).append(r)
            text = {c: " ".join(" ".join(r.text for r in rs).split()) for c, rs in cells.items()}
            against, entered = text.get("against", ""), text.get("entered", "")
            if CASE.match(against):
                if cur is None or "case" in cur:
                    continue
                cur.update(case=against, signed=entered or None, page=text.get("book") or None)
                if doc["kind"] == "book":
                    cur.update(amount=text.get("favor") or None,
                               rjo_page=text.get("rjo") or None)  # fmt: skip
                tail = True
            elif DATE.match(entered) and "against" in cells:
                cur = {"entered": entered, "book": text.get("book") or None,
                       "against": [], "favor": []}  # fmt: skip
                if doc["kind"] == "book":
                    cur.update(rjo_book=text.get("rjo") or None, details=[], remarks=[],
                               amended=text.get("amended") or None)  # fmt: skip
                else:
                    cur["address"] = []
                entries.append(cur)
                tail = False
            elif cur is None:
                continue
            if CASE.match(against):
                pass
            elif tail and doc["kind"] == "book":
                cur["remarks"] += [r.text.strip() for r in cells.get("against", [])]
            elif tail:
                cur["favor"] += [_geo(r) for r in cells.get("address", [])]
            else:
                cur["against"] += [_geo(r) for r in cells.get("against", [])]
                if doc["kind"] == "book":
                    cur["favor"] += [_geo(r) for r in cells.get("favor", [])]
                else:
                    cur["address"] += [r.text for r in cells.get("address", [])]
            if doc["kind"] == "book" and "details" in text:
                cur["details"].append(text["details"])
    # An entry cut off before its case-number line (a damaged last page) is not a judgment.
    doc["entries"] = [e for e in entries if "case" in e]
    return doc


# -- splitting a cell into names ------------------------------------------------------------
# Where a wrapped line's first word would have fit on the line above: a line pair whose
# (width of the upper line + width of the lower line's first word) is below the edge is two
# names. Measured on 12 books and indexes of 2015-2026 (points, relative to the cell's left
# edge): book debtors wrap from 123.9 and are separate up to 122.3; book creditors wrap from
# 121.7 and are separate up to 112.8; index creditors wrap from 175.8 and are separate up to
# 167.8. Index debtors are never split (one debtor per index entry).
BOOK_AGAINST_EDGE = 123.0
BOOK_FAVOR_EDGE = 117.0
INDEX_FAVOR_EDGE = 172.0
_ALIAS = re.compile(r"^(?:A\s*/\s*K\s*/\s*A|D\s*/\s*B\s*/\s*A|F\s*/\s*K\s*/\s*A|N\s*/\s*K\s*/\s*A|"
                    r"T\s*/\s*A|AKA|DBA|FKA|NKA)\b", re.IGNORECASE)  # fmt: skip
# A line ending in one of these goes on (a name is never printed ending with them).
_CONNECTOR = re.compile(r"(?:[,&/-]|\b(?:AND|OF|FOR|THE|AS|TO|BY|AKA|DBA|FKA|NKA|C/O))\s*:?$",
                        re.IGNORECASE)  # fmt: skip
# "Surname, Given": a comma followed by a word that is not an entity form starts a new
# person's name even past the edge ("Banks, Roschelle Bonita" / "Banks, Terry Lee").
_PERSON_COMMA = re.compile(
    r",\s*(?!(?:LLC|L\.L\.C|INC|CORP|CO|COMPANY|LTD|LP|LLP|PC|P\.C|PLLC|NA|N\.A|PA|P\.A)\b)"
    r"[A-Z]", re.IGNORECASE)  # fmt: skip


def continues(upper: Sequence[Any], lower: Sequence[Any], edge: float) -> bool:
    """True when cell line `lower` ([text, x, end, first]) goes on the name of `upper`."""
    text = str(lower[0])
    if text[:1].isspace() or _ALIAS.match(text.strip()):
        return True
    if _CONNECTOR.search(str(upper[0]).strip()):
        return True
    width = float(upper[2]) - float(upper[1]) + float(lower[3]) - float(lower[1])
    if width < edge:
        return False  # its first word would have fit above: a new name
    return not _PERSON_COMMA.search(text)


def split_cell(lines: Sequence[Sequence[Any]], edge: float) -> list[str]:
    """A cell's printed lines -> its names: a wrapped line or an alias line (' AKA ...')
    joins the name above it; any other line starts a new name."""
    names: list[str] = []
    upper: Sequence[Any] | None = None
    for line in lines:
        text = " ".join(str(line[0]).split())
        if not text:
            continue
        if upper is not None and names and continues(upper, line, edge):
            names[-1] = f"{names[-1]} {text}"
        else:
            names.append(text)
        upper = line
    return names


def index_name(lines: Sequence[Sequence[Any]]) -> str:
    """An index entry's debtor: its lines joined (wraps and ' AKA ...' lines)."""
    return " ".join(" ".join(str(line[0]) for line in lines).split())


def text_key(text: str) -> str:
    """Letters and digits only, upper case: wraps and punctuation do not matter."""
    return re.sub(r"[^A-Z0-9]", "", text.upper())


# -- fields ---------------------------------------------------------------------------------
def us_date(value: str | None) -> date | None:
    """'9/22/2026' -> date; blank or malformed -> None."""
    m = DATE.match((value or "").strip())
    if m is None:
        return None
    try:
        return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
    except ValueError:
        return None


def money(value: str | None) -> Decimal | None:
    """'$9,529.02' -> Decimal('9529.02'); blank, malformed or negative -> None."""
    text = (value or "").strip().replace(",", "").replace("$", "")
    if not text:
        return None
    try:
        amount = Decimal(text).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None
    return amount if amount >= 0 else None


def rate(value: str | None) -> Decimal | None:
    """Interest rate in percent -> fraction ('8.00' -> 0.08); 0, blank or >= 100 -> None."""
    pct = money(value)
    if pct is None or pct == 0 or pct >= 100:
        return None
    return (pct / 100).quantize(Decimal("0.000001"))


def details(lines: Sequence[str]) -> dict[str, str]:
    """['Interest Rate: 8.00', 'Interest Begins:'] -> {'Interest Rate': '8.00',
    'Interest Begins': ''}."""
    out: dict[str, str] = {}
    for line in lines:
        label, sep, value = str(line).partition(":")
        if sep:
            out.setdefault(" ".join(label.split()), value.strip())
    return out


def case_type(case: str) -> str | None:
    m = CASE.match(case)
    return m.group(5) if m else None


def case_uid(case: str) -> str:
    """Indiana case numbers are unique statewide (county, court, year-month, type, number)."""
    return f"in.hamilton:{case}"


def court_id(case: str) -> str:
    """'29C01-...' -> 'in.hamilton.circuit'; '29D02-...' -> 'in.hamilton.superior.2'."""
    m = CASE.match(case)
    if m is None:
        return "in.hamilton.unknown_court"
    letter, number = m.group(2), int(m.group(3))
    if letter == "C":
        return "in.hamilton.circuit" if number == 1 else f"in.hamilton.circuit.{number}"
    if letter == "D":
        return f"in.hamilton.superior.{number}"
    return f"in.hamilton.{letter.lower()}{number:02d}"


_CITY_ST_ZIP = re.compile(r"^(?P<rest>.+?)\s*,\s*(?P<st>[A-Z]{2})\.?\s+(?P<zip>\d{5})(?:-?\d{4})?$",
                          re.IGNORECASE)  # fmt: skip
_CARE_OF = re.compile(r"^C\s*/\s*O\b.*?(?=\b\d)", re.IGNORECASE)
_BOX = re.compile(r"^(?P<line>(?:P\s*O\s+)?BOX\s+\S+)\s+(?P<city>.+)$", re.IGNORECASE)


def address_parts(lines: Sequence[str]) -> tuple[str, str | None, str, str] | None:
    """An index address ('16589 Main Farm Dr Fortville, IN' / '46040') -> (street, city,
    state, zip5); a care-of name before the house number is dropped. None when the text
    does not end in 'CITY, ST ZIP'."""
    text = " ".join(" ".join(lines).split())
    m = _CITY_ST_ZIP.match(text)
    if m is None:
        return None
    rest = _CARE_OF.sub("", m.group("rest").replace(".", "")).strip()
    rest = re.sub(r"#\s*(?=\w)", "# ", rest)  # '#312' -> '# 312', a unit on the street line
    zip5 = m.group("zip")
    box = _BOX.match(rest)
    if box is not None:
        line, city = box.group("line"), box.group("city")
    else:
        line, city, _ = parse_line_city_zip(f"{rest} {zip5}")
    return line, city, m.group("st").upper(), zip5


def address(lines: Sequence[str]) -> dict[str, Any] | None:
    parts = address_parts(lines)
    return None if parts is None else normalized_address(*parts)


# -- config ---------------------------------------------------------------------------------
@dataclass(frozen=True)
class HamiltonConfig:
    source_id: str
    base_url: str
    collections: tuple[str, ...]
    case_types: Mapping[str, str]
    judgment_types: Mapping[str, str]
    level_by_case_type: Mapping[str, str]
    level_by_court: Mapping[str, str]
    terms: Mapping[str, Any]
    use_restrictions: tuple[str, ...]


@cache
def load_config() -> HamiltonConfig:
    import yaml

    from equity.schema.enums import VOCABULARIES

    d = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))
    levels = d["court_levels"]
    cfg = HamiltonConfig(
        source_id=str(d["source_id"]),
        base_url=str(d["base_url"]),
        collections=tuple(str(c) for c in d["collections"]),
        case_types={str(k): str(v) for k, v in d["case_types"].items()},
        judgment_types={str(k): str(v) for k, v in (d.get("judgment_types") or {}).items()},
        level_by_case_type={str(k): str(v) for k, v in levels["case_types"].items()},
        level_by_court={str(k): str(v) for k, v in levels["courts"].items()},
        terms=dict(d["terms"]),
        use_restrictions=tuple(str(t) for t in d.get("use_restrictions") or ()),
    )
    bad = sorted(set(cfg.judgment_types.values()) - set(JUDGMENT_TYPES))
    if bad:
        raise ValueError(f"{CONFIG}: judgment_types names unknown types {bad}")
    known = set(VOCABULARIES[("judgment_detail", "court_level")])
    bad = sorted({*cfg.level_by_case_type.values(), *cfg.level_by_court.values()} - known)
    if bad:
        raise ValueError(f"{CONFIG}: court_levels names unknown levels {bad}")
    return cfg


def court_level(cfg: HamiltonConfig, case: str) -> str:
    m = CASE.match(case)
    if m is None:
        return "other"
    return cfg.level_by_case_type.get(m.group(5)) or cfg.level_by_court.get(m.group(2), "other")


# -- fetching helpers -----------------------------------------------------------------------
def listed_at(value: Any) -> datetime | None:
    """'/Date(1775286540000)/' (the file manager's JSON dates) -> an aware datetime."""
    m = re.search(r"-?\d+", str(value or ""))
    return None if m is None else datetime.fromtimestamp(int(m.group(0)) / 1000, UTC)


def changed_since(item: Mapping[str, Any], since: datetime) -> bool:
    """A listed file created (uploaded) or modified at or after `since`."""
    times = [t for t in (listed_at(item.get("Created")), listed_at(item.get("Modified"))) if t]
    return bool(times) and max(times) >= since


def join_key(entry: Mapping[str, Any]) -> tuple[str, str, str, str]:
    """What a book entry and its index entries share: case, signed date (else entered),
    docket book and page."""
    return (str(entry.get("case")), str(entry.get("signed") or entry.get("entered")),
            str(entry.get("book")), str(entry.get("page")))  # fmt: skip


def limit_files(files: list[dict[str, Any]], n: int) -> list[dict[str, Any]]:
    """The first n entries of each book and the index entries of those judgments (fixtures);
    with no book, the first n entries of each index."""
    keep = {join_key(e) for f in files if f.get("kind") == "book" for e in f["entries"][:n]}
    out = []
    for f in files:
        entries = f.get("entries") or []
        if f.get("kind") == "book":
            entries = entries[:n]
        elif keep:
            entries = [e for e in entries if join_key(e) in keep]
        else:
            entries = entries[:n]
        out.append({**f, "entries": entries})
    return out


def entered_span(entries: Sequence[Mapping[str, Any]]) -> int:
    """Days between the first and last entered date of a document's entries."""
    days = sorted(d for e in entries if (d := us_date(e.get("entered"))) is not None)
    return (days[-1] - days[0]).days if days else 0


# -- normalizing helpers --------------------------------------------------------------------
@dataclass
class Judgment:
    """One judgment of a case, from its book entry (and the index entries joined to it)."""

    case: str
    key: tuple[str, str, str, str]
    against: str  # the debtor text (book, else index names), for the uid and the join
    book: dict[str, Any] | None  # the kept book entry (AMND over ORIG)
    entries: list[dict[str, Any]]  # every book entry merged into it
    ordinal: int = 1
    index: list[dict[str, Any]] | None = None
    file: str | None = None
    unmatched: list[dict[str, Any]] = field(default_factory=list)  # index rows (attach_index)

    def uid(self) -> str:
        case, signed, book, page = self.key
        h = stable_id(SOURCE_ID, signed, text_key(self.against))[:10]
        return f"{case_uid(case)}:{book}-{page}:{h}" + (f"#{self.ordinal}" if self.ordinal > 1
                                                         else "")  # fmt: skip


def book_judgments(books: list[tuple[str, dict[str, Any]]]) -> list[Judgment]:
    """Book entries -> judgments: entries with the same case, signed date, docket page and
    debtor text are one judgment; an AMND entry (the latest entered) replaces the others,
    else each distinct amount is its own judgment."""
    groups: dict[tuple[Any, ...], list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    for name, e in books:
        against = " ".join(str(line[0]) for line in e.get("against") or [])
        groups[(*join_key(e), text_key(against))].append((name, e))
    out: list[Judgment] = []
    for gkey in sorted(groups):
        members = groups[gkey]
        order = sorted(members, key=lambda m: (us_date(m[1].get("entered")) or date.min,
                                               canonical_json(m[1])))  # fmt: skip
        amended = [m for m in order if str(m[1].get("amended") or "").upper() == "AMND"]
        if amended:
            picks = [amended[-1]]
        else:
            by_amount: dict[Decimal | None, tuple[str, dict[str, Any]]] = {}
            for m in order:
                by_amount.setdefault(money(m[1].get("amount")), m)
            picks = [by_amount[a] for a in sorted(by_amount, key=lambda a: (a is None, a or 0))]
        for i, (name, e) in enumerate(picks, start=1):
            against = " ".join(" ".join(str(line[0]) for line in e["against"]).split())
            out.append(Judgment(str(e["case"]), join_key(e), against, e,
                                [m[1] for m in order], i, None, name))  # fmt: skip
    return out


def attach_index(
    judgments: list[Judgment], rows: list[dict[str, Any]], to: set[int] | None = None
) -> list[dict[str, Any]]:
    """Give each judgment its index rows (same join key; when the key has several judgments,
    the rows whose name the judgment's debtor text contains). A row whose key has judgments
    but whose name none of them contains is kept on the first as unmatched (a name the index
    spells differently). `to`: only to the judgments with these ids, nothing unmatched (the
    cumulative indexes). Returns the rows of keys no book judgment has."""
    by_key: dict[tuple[str, str, str, str], list[Judgment]] = defaultdict(list)
    for j in judgments:
        by_key[j.key].append(j)
    left: list[dict[str, Any]] = []
    for row in rows:
        same = by_key.get(join_key(row), [])
        if not same:
            left.append(row)
            continue
        js = same
        if len(same) > 1:
            name = text_key(index_name(row.get("against") or []))
            js = [j for j in same if name and name in text_key(j.against)]
        if to is not None:
            js = [j for j in js if id(j) in to]
        elif not js:
            same[0].unmatched.append(row)
        for j in js:
            j.index = [*(j.index or []), row]
    return left


def index_judgments(rows: list[dict[str, Any]]) -> list[Judgment]:
    """Index rows that no book entry took -> one judgment per join key (no amount)."""
    groups: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[join_key(row)].append(row)
    out = []
    for key in sorted(groups):
        members = groups[key]
        against = " ".join(index_name(r.get("against") or []) for r in members)
        out.append(Judgment(key[0], key, against, None, [], 1, members, None))
    return out


def _unique(names: Iterator[str]) -> list[str]:
    seen: set[str] = set()
    out = []
    for name in names:
        k = clean(name)
        if k and k not in seen:
            seen.add(k)
            out.append(name)
    return out


def _deduped(rows: Iterator[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[bytes] = set()
    out = []
    for r in rows:
        k = canonical_json({k: v for k, v in r.items() if k != "file"})
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out


# Pseudonymizing a cell line keeps what the split rules read: leading spaces and an alias
# marker, and a trailing connector.
_KEEP_HEAD = re.compile(r"^(\s*(?:(?:A/K/A|D/B/A|F/K/A|N/K/A|AKA|DBA|FKA|NKA)\b\s*)?)",
                        re.IGNORECASE)  # fmt: skip
_KEEP_TAIL = re.compile(r"(\s*(?:,|&|\b(?:and|of|for|AKA|DBA))\s*)$", re.IGNORECASE)


def _scrub_line(field: str, text: str) -> str:
    from equity.adapters.record import pseudonym  # the recorder imports the registry

    head = _KEEP_HEAD.match(text)
    pre = head.group(1) if head else ""
    body = text[len(pre) :]
    tail = _KEEP_TAIL.search(body)
    post = tail.group(1) if tail else ""
    core = body[: len(body) - len(post)] if post else body
    return pre + (pseudonym(field, core) if core.strip() else core) + post


def _scrub_address(lines: Sequence[str]) -> list[str]:
    """Street (and any care-of name) pseudonymized; city, state and ZIP kept, as the other
    court fixtures keep them."""
    from equity.adapters.record import pseudonym

    parts = address_parts(lines)
    if parts is None:
        return [pseudonym("ADDRESS", " ".join(lines))] if any(x.strip() for x in lines) else []
    street, city, state, zip5 = parts
    return [f"{pseudonym('ADDRESS', street)} {city or ''}, {state} {zip5}".replace("  ", " ")]


class HamiltonJudgmentDockets(Adapter):
    source_id: ClassVar[str] = SOURCE_ID
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    # Each refresh poll is a new part; rows already stored are dropped (equity.lake).
    append_polls: ClassVar[bool] = True

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = load_config()
        params = source_params(SOURCE_ID)
        self.poll_days = int(params["poll_days"])
        self.client = client or PoliteClient(
            min_interval_s=float(params["min_interval_s"]), timeout_s=180.0, retries=4,
            backoff_s=10.0,
        )  # fmt: skip

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        tags = self.config.use_restrictions
        restricted = f"RESTRICTED[{','.join(tags)}] " if tags else ""
        return {
            "source_id": self.source_id,
            "kind": "court",
            "jurisdiction": COUNTY,
            "access_method": "bulk",
            "base_url": self.config.base_url,
            "terms_url": t["url"],
            "terms_summary": restricted + str(t["summary"]),
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }

    # -- fetching -----------------------------------------------------------------------
    def listing(self, folder: str) -> list[dict[str, Any]]:
        """A folder's entries from the file manager (folder '' is the root)."""
        url = self.config.base_url + "FileManagerData/Read"
        resp = self.client.post_form(url, {"target": folder})
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} listing {folder!r}")
        data = json.loads(resp.content.decode("utf-8-sig"))
        if not isinstance(data, list):
            raise RuntimeError(f"listing {folder!r} is not a list")
        return [x for x in data if isinstance(x, dict)]

    def folders(self) -> list[str]:
        """Every year folder of the configured collections, newest year first."""
        root = {str(x.get("Name")): x for x in self.listing("") if x.get("IsDirectory")}
        missing = [c for c in self.config.collections if c not in root]
        if missing:
            raise RuntimeError(f"collections not listed: {missing}")
        out = [str(x["Path"]) for c in self.config.collections
               for x in self.listing(str(root[c]["Path"])) if x.get("IsDirectory")]  # fmt: skip
        return sorted(out, key=lambda p: (p.rsplit("/", 1)[-1], p), reverse=True)

    def partitions(self) -> Iterator[dict[str, str]]:
        """One per collection year folder, newest year first."""
        for folder in self.folders():
            yield {"folder": folder}

    def document(self, item: Mapping[str, Any]) -> dict[str, Any]:
        """One listed PDF, downloaded and read (an unreadable file is kept as an error)."""
        path = str(item["Path"])
        url = self.config.base_url + "documents/" + urllib.parse.quote(path)
        meta: dict[str, Any] = {
            "path": path, "name": str(item.get("Name") or ""), "size": item.get("Size"),
            "created": (c.isoformat() if (c := listed_at(item.get("Created"))) else None),
            "modified": (m.isoformat() if (m := listed_at(item.get("Modified"))) else None),
        }  # fmt: skip
        resp = self.client.get(url)
        if resp.status >= 500:
            raise RuntimeError(f"HTTP {resp.status} from {url}")
        if resp.status != 200:
            return {**meta, "error": f"HTTP {resp.status}"}
        try:
            doc = read_document(resp.content)
        except Exception as exc:  # pdfminer raises many kinds on a damaged or non-PDF file
            return {**meta, "error": f"unreadable: {type(exc).__name__}"}
        return {**meta, **doc}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: folder (a collection year folder) or poll (an ISO time: the files of this
        and last year's folders changed in the poll_days before it); match (a regex on file
        names) and limit (the first N judgments of each book) for fixtures."""
        p = request.params
        base = self.config.base_url + "FileManagerData/Read"
        if "poll" in p:
            at = datetime.fromisoformat(p["poll"]).astimezone(UTC)
            since = at - timedelta(days=self.poll_days)
            years = {str(at.year), str(at.year - 1)}
            items = [x for folder in self.folders() if folder.rsplit("/", 1)[-1] in years
                     for x in self.listing(folder) if changed_since(x, since)]  # fmt: skip
            head: dict[str, Any] = {"poll": p["poll"], "since": since.isoformat()}
            url = f"{base}?poll={urllib.parse.quote(p['poll'])}"
        elif "folder" in p:
            items = self.listing(p["folder"])
            head = {"folder": p["folder"]}
            url = f"{base}?target={urllib.parse.quote(p['folder'])}"
        else:
            raise ValueError("params need folder or poll")
        items = [x for x in items if not x.get("IsDirectory")
                 and str(x.get("Extension") or "").lower() == ".pdf"]  # fmt: skip
        if "match" in p:
            rx = re.compile(p["match"], re.IGNORECASE)
            items = [x for x in items if rx.search(str(x.get("Name") or ""))]
            url += f"&match={urllib.parse.quote(p['match'])}"
        files = [self.document(x) for x in sorted(items, key=lambda x: str(x["Path"]))]
        if "limit" in p:
            files = limit_files(files, int(p["limit"]))
            url += f"&limit={int(p['limit'])}"
        body = canonical_json({**head, "files": files})
        return Fetched(self.source_id, url, self.client.now(), 200, body, "application/json")

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Pseudonyms for every debtor and creditor line, remark and street; the geometry the
        split rules read stays as printed."""
        from equity.adapters.record import pseudonym

        data = json.loads(content)
        for f in data["files"]:
            for e in f.get("entries") or []:
                for col in ("against", "favor"):
                    e[col] = [[_scrub_line(col, line[0]), *line[1:]] for line in e.get(col, [])]
                if "remarks" in e:
                    e["remarks"] = [pseudonym("remarks", t) for t in e["remarks"]]
                if "address" in e:
                    e["address"] = _scrub_address(e["address"])
        return canonical_json(data)

    def health(self) -> HealthReport:
        """Live: both collections list their year folders and the newest lists PDFs."""
        try:
            folders = self.folders()
            items = self.listing(folders[0]) if folders else []
        except (RuntimeError, OSError, ValueError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        pdfs = [x for x in items if str(x.get("Extension") or "").lower() == ".pdf"]
        shape = tuple(sorted(pdfs[0])) if pdfs else ()
        return HealthReport(self.source_id, bool(pdfs), self.client.now(),
                            f"{len(folders)} year folders; {len(pdfs)} PDFs in {folders[0]}"
                            if folders else "no year folders", shape)  # fmt: skip

    # -- normalizing --------------------------------------------------------------------
    def judgments(self, data: Mapping[str, Any]) -> list[Judgment]:
        """Every judgment of the partition's kept case types, book entries joined to index
        entries (see the module docstring)."""
        cfg = self.config
        books: list[tuple[str, dict[str, Any]]] = []
        weekly: list[dict[str, Any]] = []
        cumulative: list[dict[str, Any]] = []
        for f in data.get("files") or []:
            printed = us_date(f.get("printed_on"))
            kept = [_dated(e, printed) for e in f.get("entries") or []
                    if case_type(str(e.get("case") or "")) in cfg.case_types]  # fmt: skip
            if f.get("kind") == "book":
                books += [(str(f.get("name") or ""), e) for e in kept]
            elif f.get("kind") == "index":
                big = entered_span(f.get("entries") or []) > CUMULATIVE_DAYS
                (cumulative if big else weekly).extend(kept)
        found = book_judgments(books)
        weekly_rows, cumulative_rows = _deduped(iter(weekly)), _deduped(iter(cumulative))
        left = attach_index(found, weekly_rows)
        bare = {id(j) for j in found if not j.index}
        attach_index(found, cumulative_rows, to=bare)
        return found + index_judgments(left)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        by_case: dict[str, list[Judgment]] = defaultdict(list)
        for j in self.judgments(data):
            by_case[j.case].append(j)
        for case in sorted(by_case):
            yield from self._case(fetched, case, sorted(by_case[case], key=Judgment.uid))

    def _case(self, fetched: Fetched, case: str, js: list[Judgment]) -> Iterator[NormalizedRow]:
        cfg = self.config
        uid = case_uid(case)
        raw = [{"book": j.entries, "index": j.index or []} for j in js]
        ctx = RecordContext(fetched, COUNTY, case, "judgment_docket_case", raw)
        yield ctx.source_record()
        ctype = case_type(case)
        yield ctx.fact(
            "court_case", case_uid=uid, court_id=court_id(case), case_number_raw=case,
            case_number_norm=case, case_type=ctype,
            nature_of_suit=cfg.case_types.get(ctype or ""), filed_on=None, closed_on=None,
            status=None,
        )  # fmt: skip
        parties: dict[tuple[str, str], tuple[str, dict[str, Any] | None]] = {}
        per_judgment: list[tuple[Judgment, list[str], list[str]]] = []
        for j in js:
            debtors, creditors = self._names(j)
            for name, addr in debtors:
                key = ("debtor", clean(name))
                if key[1] and (key not in parties or parties[key][1] is None):
                    parties[key] = (name, addr)
            for name in creditors:
                key = ("creditor", clean(name))
                if key[1] and key not in parties:
                    parties[key] = (name, None)
            per_judgment.append((j, [clean(n) for n, _ in debtors], [clean(n) for n in creditors]))
        for (role, _), (name, addr) in sorted(parties.items()):
            yield from self._party(ctx, uid, role, name, addr)
        for j, debtor_keys, creditor_keys in per_judgment:
            yield from self._judgment(ctx, j, debtor_keys, creditor_keys)

    def _names(self, j: Judgment) -> tuple[list[tuple[str, dict[str, Any] | None]], list[str]]:
        """(debtors with their addresses, creditors) of a judgment: the index's, else the
        book's."""
        if j.index:
            debtors: list[tuple[str, dict[str, Any] | None]] = []
            seen: set[str] = set()
            for row in j.index:
                name = index_name(row.get("against") or [])
                if clean(name) and clean(name) not in seen:
                    seen.add(clean(name))
                    debtors.append((name, address(row.get("address") or [])))
            creditors = _unique(
                n for row in j.index for n in split_cell(row.get("favor") or [], INDEX_FAVOR_EDGE)
            )
            if creditors or j.book is None:
                return debtors, creditors
            return debtors, _unique(iter(split_cell(j.book.get("favor") or [], BOOK_FAVOR_EDGE)))
        assert j.book is not None  # an index-only judgment always has index rows
        names = split_cell(j.book.get("against") or [], BOOK_AGAINST_EDGE)
        return ([(n, None) for n in _unique(iter(names))],
                _unique(iter(split_cell(j.book.get("favor") or [], BOOK_FAVOR_EDGE))))  # fmt: skip

    def _judgment(
        self, ctx: RecordContext, j: Judgment, debtors: list[str], creditors: list[str]
    ) -> Iterator[NormalizedRow]:
        cfg = self.config
        uid = case_uid(j.case)
        jid = j.uid()
        src = j.book or (j.index or [{}])[0]
        if j.book is None:
            yield ctx.fact("data_issue", issue_code="judgment_book_missing",
                           target_table="judgment",
                           detail={"judgment_uid": jid, "docket": list(j.key[2:])})  # fmt: skip
        elif not j.index:
            yield ctx.fact("data_issue", issue_code="judgment_index_missing", target_table="party",
                           detail={"judgment_uid": jid, "file": j.file})  # fmt: skip
        if j.unmatched:
            yield ctx.fact("data_issue", issue_code="judgment_index_unmatched",
                           target_table="party",
                           detail={"judgment_uid": jid, "docket": list(j.key[2:]),
                                   "rows": len(j.unmatched)})  # fmt: skip
        entered = us_date(src.get("signed")) or us_date(src.get("entered"))
        if entered is None:
            yield ctx.fact("data_issue", issue_code="judgment_date_missing",
                           target_table="judgment",
                           detail={"judgment_uid": jid, "docket": list(j.key[2:])})  # fmt: skip
            return
        d = details(j.book.get("details") or []) if j.book else {}
        principal = money(src.get("amount")) if j.book else None
        fees = money(d.get("Attorney Fees"))
        costs = fees if fees else None
        if j.book is not None and not principal and not costs:
            return  # no money: not a money judgment
        ctype = case_type(j.case) or ""
        yield ctx.fact(
            "judgment", judgment_uid=jid, case_uid=uid, entered_on=entered,
            principal=principal or None, interest=None, costs=costs,
            rate=rate(d.get("Interest Rate")),
            judgment_type=cfg.judgment_types.get(ctype, "money"), lien_instrument_uid=None,
        )  # fmt: skip
        yield ctx.fact(
            "judgment_detail", judgment_uid=jid, entry_method="unknown",
            court_level=court_level(cfg, j.case), service_method=None, served_on=None,
            defendant_appeared=None, defendant_represented=None, vacate_motion_on=None,
            vacate_result=None, appeal_filed_on=None, appeal_result=None,
        )  # fmt: skip
        for name in sorted(set(debtors)):
            yield ctx.fact("judgment_obligor", judgment_uid=jid,
                           party_id=stable_id(self.source_id, uid, "debtor", name),
                           role="principal", liability="unknown", liable_amount=None)  # fmt: skip
        for name in sorted(set(creditors)):
            yield ctx.fact(
                "claim_holder", claim_uid=jid, claim_kind="judgment",
                holder_party_id=stable_id(self.source_id, uid, "creditor", name),
                holder_type="original_creditor", held_from=entered, via="original",
                via_uid=None, attorney_party_id=None,
            )  # fmt: skip
        docketed = sorted(on for e in (j.entries or j.index or [])
                          if (on := us_date(e.get("entered"))) is not None)  # fmt: skip
        if docketed:
            ref = f"Judgment Docket {j.key[2]} p. {j.key[3]}"
            if j.book and j.book.get("rjo_book") and j.book.get("rjo_page"):
                ref += f"; RJO {j.book['rjo_book']} p. {j.book['rjo_page']}"
            yield ctx.fact(
                "judgment_lien_filing", judgment_uid=jid, county_fips=COUNTY, venue="court",
                filing_kind="docketed", filed_on=docketed[0], instrument_uid=None,
                index_reference=ref,
            )  # fmt: skip

    def _party(
        self, ctx: RecordContext, uid: str, role: str, name: str, addr: dict[str, Any] | None
    ) -> Iterator[NormalizedRow]:
        if addr is not None:
            yield NormalizedRow("address", addr)
        nc = classify(name)
        party_id = stable_id(self.source_id, uid, role, clean(name))
        yield ctx.fact(
            "party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
            org_form=nc.org_form, org_name_norm=nc.org_name_norm,
            address_id=None if addr is None else addr["address_id"],
        )  # fmt: skip
        yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)


def _dated(entry: dict[str, Any], printed: date | None) -> dict[str, Any]:
    """The entry with any date after the document's printed date blanked (a typo)."""
    if printed is None:
        return entry
    out = dict(entry)
    for k in ("entered", "signed"):
        d = us_date(out.get(k))
        if d is not None and d > printed:
            out[k] = None
    return out
