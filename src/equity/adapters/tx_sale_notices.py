"""Texas notices of trustee's sale, as county clerks post them: one PDF per notice.

Tex. Prop. Code 51.002: a deed-of-trust sale is held on the first Tuesday of a month (the first
Wednesday when that Tuesday is January 1 or July 4), and the notice is filed with the county clerk
and posted. The PDFs are law-firm letters in a few dozen layouts; many are scans whose text layer
was written by the clerk's scanner, so words can be misread. Each field is read by fixed rules:

  sale_date        the latest date printed, when it is a legal sale day; else no row (see sale_day)
  deed_of_trust_no the first recording number printed (instrument, document or clerk's file no.)
  original_amount  the note's original principal: what was lent, not what is owed
  grantors         the borrowers, ' | ' between names, only where a phrase marks them
  mortgagee        the current mortgagee, likewise
  sale_kind        'hoa' for an owners' association's sale under its assessment lien, whose
                   grantors are then the lot's owners and whose mortgagee is the association;
                   else 'trustee_power_of_sale'
  prop_*           the street address, only where the notice says it is the property's

A name that does not look like one (digits, or a lowercase word that is no connector) is left out.
A map or plan sheet linked among them (over MAX_PAGE_BYTES of page content), a PDF with no text
layer, and a tax or execution sale (an order of sale), give no row.
"""

from __future__ import annotations

import hashlib
import io
import re
from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

from pdfminer.high_level import extract_text
from pdfminer.pdfdocument import PDFDocument
from pdfminer.pdfpage import PDFPage
from pdfminer.pdfparser import PDFParser, PDFSyntaxError
from pdfminer.pdftypes import stream_value
from pdfminer.psparser import PSException

PAGES = 4  # a notice is one to four pages
MAX_PAGES = 300  # of a file that holds a month's notices (the largest seen has 113)
TITLE_WITHIN = 320  # characters: a clerk's stamp or an address block can stand above the title
# Page content, unpacked, past which a file is no letter: 230 notices held at most 170 KB, one map
# sheet 31 MB, and laying out its 100,000 pieces of text took all the memory the machine had.
MAX_PAGE_BYTES = 2_000_000

MONTHS = {m: i for i, m in enumerate(
    ("january", "february", "march", "april", "may", "june", "july", "august", "september",
     "october", "november", "december"), 1)}  # fmt: skip
_MONTH = "(" + "|".join(MONTHS) + ")"
_WORDS = re.compile(rf"\b{_MONTH}\s+(\d{{1,2}})\s*(?:st|nd|rd|th)?\s*[,.]?\s*(20\d\d)\b", re.I)
_SLASH = re.compile(r"\b(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(20\d\d)\b")
_DAY_OF = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)\s+day\s+of\s+{_MONTH}\s*,?\s*(20\d\d)\b", re.I)

TITLE = re.compile(r"notice\s+of\b.{0,60}?\bsale\b", re.I | re.S)
TRUST = re.compile(r"deed\s+of\s+trust|contract\s+lien|security\s+instrument|\btrustee", re.I)
NOT_TRUSTEE = re.compile(
    r"\border\s+of\s+sale\b|writ\s+of\s+execution|\bconstable['\u2019]?s?\s+sale", re.I
)

_NAME = r"([A-Z][A-Za-z ,.&;'\u2019/-]{3,160}?)"  # the keywords ignore case, the name does not
GRANTORS = tuple(re.compile(p) for p in (
    rf"(?i:\bwith\s+){_NAME},?\s+(?i:(?:as\s+)?grantor\s*\(?s?\)?\s+and\b)",
    rf"(?i:original\s+mortgagor(?:\(s\)|s)?\s*:\s*){_NAME}\s+(?i:original\s+mortgagee)",
    rf"(?i:\bgrantor(?:\(s\)|s)?(?:\s*/\s*mortgagor(?:\(s\)|s)?)?\s*:\s*){_NAME}\s+"
    r"(?i:(?:(?:original|current|substitute)\s+)?(?:trustee|mortgagee|beneficiary|lender)\b)",
    rf"\b(?:19|20)\d\d,\s*{_NAME},?\s+(?i:(?:as\s+(?:grantor|borrower|mortgagor)[^,]{{0,30}},?\s+)?"
    r"executed\s+(?:and\s+delivered\s+)?(?:an?|that|the)\s+(?:certain\s+)?deed)",
    rf"(?i:\bexecuted\s+by\s+){_NAME},?\s+"
    r"(?i:securing|(?:as\s+)?grantor|to\s+secure|provides|secures|(?:in\s+)?the\s+original|"
    r"and\s+payable\s+to)\b",
    # 'Grantor: JANE TESTOWNER, 1 TEST ST, TESTVILLE, Texas 70000 Beneficiary: ...'
    rf"(?i:\bgrantor(?:\(s\)|s)?\s*:\s*){_NAME},?\s+(?=(?i:p\.?\s?o\.?\s+box\s+)?\d)",
    rf"(?i:\bthe\s+debtors?\s+(?:is|are)?\s*){_NAME}\.\s+\d\.",
    # a developer's lot: 'secured by Deed of Trust of even date therewith from JANE TESTOWNER, to
    # A TRUSTEE, Trustee' (the deed named before it is the developer's own)
    rf"(?i:\bdeed\s+of\s+trust\s+of\s+even\s+date\s+(?:t?here)?with,?\s+(?:executed\s+)?"
    rf"(?:(?:from|by)\s+)?){_NAME},?\s+(?i:to)\s+{_NAME},?\s+(?i:trustee)\b",
    rf"(?i:\bdeed\s+of\s+trust\s+dated\b[^:;]{{0,40}}?executed\s+by\s+){_NAME},?\s+(?i:to)\s+"
    rf"{_NAME},?\s+(?i:trustee)\b",
))  # fmt: skip
MORTGAGEES = tuple(re.compile(p) for p in (
    rf"(?i:\bcurrent\s+mortgagee\s*:\s*){_NAME}\s+(?i:mortgage\s+servicer|current|property|deed)\b",
    rf"[.)]\s+{_NAME}\s+(?i:is\s+the\s+current\s+mortgagee)\b",
    rf"(?i:\bmortgagee\s*:\s*){_NAME}\s+(?i:mortgage\s+servicer|trustee|note|property)\b",
    rf"(?i:\blender\s*:\s*){_NAME}\s+(?i:recording\s+information)\b",
))  # fmt: skip
# An owners' association's lien: 'a lien against the lots to secure payment of assessments'.
HOA = re.compile(r"\blien\b.{0,120}?\bsecur\w+\s+(?:the\s+)?payment\s+of\s+(?:\w+\s+){0,3}"
                 r"assessments\b|\bassessment\s+lien\b", re.I)  # fmt: skip
OWNERS = (re.compile(rf"(?i:\bwhereas,?\s+){_NAME}\s+(?i:(?:is|are)\s+the\s+(?:record\s+)?owners?"
                     r"\s+of)\b"),)  # fmt: skip
ASSOCIATIONS = (re.compile(rf"(?i:\bdesignating\s+){_NAME}\s*(?:,?\s*a/k/a\b.{{0,120}}?)?"
                           r"\((?i:the\s+)?[\"\u201c]Association"),)  # fmt: skip
NUMBER = re.compile(
    r"(?:instrument|document|clerk['\u2019]?s?(?:\s+(?:file|instrument|document))?|file)\s*"
    r"(?:no|number|num)?\s*\.?\s*:?\s*#?\s*((?:19|20)\d\d-?\d{3,7}|\d{4,8}-\d{3,7}|\d{5,10})\b",
    re.I)  # fmt: skip
AMOUNT = re.compile(
    r"original\s+principal\s+(?:amount|sum|balance)(?:\s+of)?\s*:?\s*(?:[A-Za-z ,/&-]{0,120}\(\s*)?"
    r"\$\s?(\d{1,3}(?:[,.]\d{3})+(?:\.\d\d)?)\b", re.I)  # fmt: skip
ADDRESS = re.compile(
    r"(?:commonly\s+known\s+as|property\s+address)\s*:?\s*(\d{1,6}\s[A-Za-z0-9 .#'-]{3,50}?),?\s+"
    r"([A-Z][A-Za-z ]{2,25}?),\s*(?:TX|Texas)\s+(\d{5})\b")  # fmt: skip

# What follows a borrower's name: marital status or capacity, not part of it.
STATUS = re.compile(
    r",?\s+(?:an?\s+(?:un)?married|a\s+single|an?\s+Texas|husband\s+and\s+wife|wife\s+and\s+husband"
    r"|single|unmarried|married|and\s+(?:his\s+)?(?:wife|husband)$|as\s+)\b.*$"
    r"|,?\s+and\s+spouse$|,?\s+(?:his\s+)?(?:wife|husband)$",
    re.I,
)
# The same between two names: 'JOHN DOE AND JANE DOE, HUSBAND AND WIFE'.
COUPLE = re.compile(
    r",?\s+(?:husband\s+and\s+wife|wife\s+and\s+husband"
    r"|an?\s+(?:(?:un)?married|single)\s+(?:man|woman|person|couple))\b,?", re.I)  # fmt: skip
NOT_A_NAME = re.compile(
    r"\b(?:grantors?|mortgag\w+|trustees?|deeds?|instrument|recorded|notice|sale|nominee"
    r"|electronic|whose|with|to)\b|^(?:wife|husband)\b", re.I)  # fmt: skip
NOT_SALE_DATE = re.compile(r"matur|(?:dated|recorded|executed|filed)(?: (?:on|as of))?\W*$", re.I)
CONNECTORS = frozenset({"and", "of", "for", "the", "de", "la", "del", "van", "von", "as", "a"})
COMPANY = re.compile(r"\b(?:LLC|L\.L\.C|INC|CORP|LP|L\.P|LTD|TRUST|BANK|N\.A|COMPANY|FUND|"
                     r"ASSOCIATION|PARTNERS|ESTATE)\b", re.I)  # fmt: skip


def dates(text: str) -> Iterator[tuple[date, str]]:
    """Every date printed ('January 5, 2027', '1/5/2027', '5th day of January, 2027'), each with
    the words before it."""
    found = [(m, m[3], MONTHS[m[1].lower()], m[2]) for m in _WORDS.finditer(text)]
    found += [(m, m[3], int(m[1]), m[2]) for m in _SLASH.finditer(text)]
    found += [(m, m[3], MONTHS[m[2].lower()], m[1]) for m in _DAY_OF.finditer(text)]
    for m, year, month, day in found:
        try:
            yield date(int(year), month, int(day)), text[max(0, m.start() - 60) : m.start()]
        except ValueError:  # a misread day ('June 34')
            continue


def is_sale_day(day: date) -> bool:
    """The first Tuesday of the month, or the Wednesday after a Tuesday January 1 or July 4."""
    if day.weekday() == 1:
        return day.day <= 7
    before = day - timedelta(days=1)
    return day.weekday() == 2 and (before.month, before.day) in ((1, 1), (7, 4))


def sale_day(text: str) -> date | None:
    """The latest date printed, when it is a legal sale day. A later date that is none means the
    sale date was misread, and an older first Tuesday (a deed of trust's date) must not stand in
    for it. Dates given as the loan's maturity or the instrument's own are not looked at. A last
    date over a year past the one before it is a maturity or a misread year: it is passed over
    when the one before is a sale day itself with another date in the half year before it."""
    days = sorted({d for d, before in dates(text) if not NOT_SALE_DATE.search(before)})
    if not days:
        return None
    if is_sale_day(days[-1]):
        return days[-1]
    if len(days) > 2:
        earlier, sale, last = days[-3:]
        if is_sale_day(sale) and (last - sale).days > 365 and (sale - earlier).days < 183:
            return sale
    return None


def clean_name(raw: str) -> str | None:
    """The name without marital status or capacity; None when it does not read as a name."""
    text = STATUS.sub("", " ".join(raw.split())).strip(" ,.;/-&")
    words = re.findall(r"[A-Za-z][\w.'\u2019-]*", text)
    if len(words) < 2 or len(text) > 120:
        return None
    if any(w[0].islower() and w not in CONNECTORS for w in words):
        return None
    if NOT_A_NAME.search(text):
        return None
    return text


def _names(raw: str) -> list[str]:
    raw = COUPLE.sub(" ", raw)
    parts = (
        [raw]
        if COMPANY.search(raw)
        else re.split(r"\s*;\s*|\s+(?:and|AND|&)\s+(?:wife,?\s+|WIFE,?\s+)?", raw)
    )
    names = [clean_name(p) for p in parts]
    if None in names:  # 'JOHN AND JANE DOE': the first part alone is no full name
        names = [clean_name(raw)]
    return [n for n in names if n]


def _first(patterns: tuple[re.Pattern[str], ...], text: str) -> list[str]:
    for p in patterns:
        for m in p.finditer(text):
            names = _names(m[1])
            if names:
                return names
    return []


def notice_row(text: str) -> dict[str, Any] | None:
    """The notice's fields, or None when the text is no trustee's sale notice with a sale day."""
    text = " ".join(text.split())
    if not TITLE.search(text) or not TRUST.search(text) or NOT_TRUSTEE.search(text):
        return None
    day = sale_day(text)
    if day is None:
        return None
    number, amount, addr = NUMBER.search(text), AMOUNT.search(text), ADDRESS.search(text)
    hoa = bool(HOA.search(text))
    mortgagee = _first(ASSOCIATIONS if hoa else MORTGAGEES, text)
    return {
        "sale_kind": "hoa" if hoa else "trustee_power_of_sale",
        "sale_date": day.isoformat(),
        "deed_of_trust_no": number[1] if number and not hoa else None,
        "original_amount": re.sub(r"[,.](?=\d{3})", "", amount[1]) if amount else None,
        "grantors": " | ".join(_first(OWNERS if hoa else GRANTORS, text)) or None,
        "mortgagee": mortgagee[0] if mortgagee else None,
        "prop_line1": addr[1].strip() if addr else None,
        "prop_city": addr[2].strip() if addr else None,
        "prop_zip": addr[3] if addr else None,
    }


def pdf_pages(content: bytes) -> list[str]:
    """The text of each page, as far as MAX_PAGES; [] for a sheet too large to be a notice, and
    a file of several notices is read up to such a sheet."""
    size, pages = 0, 0
    for n, page in enumerate(PDFPage.create_pages(PDFDocument(PDFParser(io.BytesIO(content))))):
        size = size if n < PAGES else 0
        size += sum(len(stream_value(part).get_data()) for part in page.contents)
        if n == MAX_PAGES or size > MAX_PAGE_BYTES:
            break
        pages = n + 1
    if size > MAX_PAGE_BYTES and pages < PAGES:
        return []
    return extract_text(io.BytesIO(content), maxpages=pages).split("\f")[:pages]


def pdf_text(content: bytes) -> str:
    """The text of a PDF's first pages; '' for a sheet too large to be a notice."""
    return "\f".join(pdf_pages(content)[:PAGES])


def split_notices(pages: list[str]) -> list[str]:
    """The texts of the notices in one file. A file of up to PAGES pages is one notice. A longer
    one is a month's notices scanned together (Bastrop, Atascosa) when a later page opens with
    the title; a page so opening that reads as no notice by itself belongs to the one before."""
    if len(pages) <= PAGES:
        return ["\f".join(pages)]
    found: list[list[str]] = []
    for page in pages:
        title = TITLE.search(" ".join(page.split()))
        if not found or (title and title.start() < TITLE_WITHIN):
            found.append([page])
        else:
            found[-1].append(page)
    out: list[list[str]] = []
    for part in found:
        if out and notice_row("\f".join(part[:PAGES])) is None:
            out[-1] += part
        else:
            out.append(part)
    return ["\f".join(part[:PAGES]) for part in out]


def trustee_notice(content: bytes) -> list[dict[str, Any]]:
    """Listing parser: the notices in a PDF, keyed by the file's hash and, after the first, their
    place in it. A later one that names nobody and no recording number is not told from a page
    of the one before it, and is left out."""
    if not content.startswith(b"%PDF"):
        return []
    try:
        texts = split_notices(pdf_pages(content))
    except (PDFSyntaxError, PSException, ValueError, KeyError, TypeError):
        return []  # a damaged file on the page is skipped, as a scan without text is
    key = hashlib.sha256(content).hexdigest()[:16]
    rows: list[dict[str, Any]] = []
    for n, text in enumerate(texts):
        row = notice_row(text)
        if row is None or {"notice_key": None, **row} in rows:
            continue
        if n and not (row["grantors"] or row["deed_of_trust_no"]):
            continue
        rows.append({"notice_key": None, **row})
    return [{**r, "notice_key": key if i == 0 else f"{key}-{i + 1}"} for i, r in enumerate(rows)]
