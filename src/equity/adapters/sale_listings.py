"""Rows of sheriff and commissioner sale listings that are not plain tables, for the lien
config `api: listing` (src/equity/adapters/liens.py). Each parser is a pure function of the
fetched bytes and returns one dict of text fields per sale, with dates as ISO text:

  okcounties      the OKCounties.org (KellPro) county sites' sheriff-sale page: each sale is a
                  run of <tr> 'Label: | value' pairs in one table, starting at the row whose
                  first cell holds 'Plaintiff:' and 'Defendant:' (one <div> each) and the second
                  the two names in the same order.
  county_sales    the Iowa county websites' sheriff-sale module (one vendor's page template):
                  each sale is a <div class="sheriffSalesRow"> whose child <div>s are classed
                  salesDate, salesAddress, salesAmount, salesNumber, salesName, salesCase,
                  salesResult...; or (Keokuk) a <div class="sheriffSale"> holding an <h3> date
                  and a <p> with the case number in <b>, the caption and the address. Counties
                  differ in which columns they show. A caption ('A vs B') is read from the page,
                  else from the notice PDF's file name, which the module builds from it
                  ('pennymac_loan_services_llc_vs_doe_et_al_56372.pdf').
  jcso_pdf        the Johnson County, IA Sheriff 'Sheriff Sale Listing' report printed to PDF
                  (text layer, no OCR): per sale a line 'date time Case PLAINTIFF', '--VS--',
                  one defendant per line, then 'Property Location', 'Attorney', 'Original Sale
                  Date', 'Judgment Amount', 'Redemption', 'Status', 'Sold To' and 'Price'.
  json            a JSON document: the list under `rows_key` (each item one sale).

No layout inference beyond these fixed markers: a page that changes its template yields no
rows (the health check then reports 'no rows').
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import date
from html.parser import HTMLParser
from typing import Any

from equity.adapters.pdf_lists import pdf_lines

MONTHS = {m: i for i, m in enumerate(("january", "february", "march", "april", "may", "june",
          "july", "august", "september", "october", "november", "december"), start=1)}  # fmt: skip
NUM_DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})\b")
LONG_DATE = re.compile(r"\b(" + "|".join(MONTHS) + r")\s+(\d{1,2}),?\s+(\d{4})\b", re.IGNORECASE)
BLOCK_TAGS = {"div", "p", "td", "th", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "br"}
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source",
             "wbr"}  # fmt: skip
CASE_NO = re.compile(r"^[A-Z]{2,6}-?[0-9][0-9A-Z-]{3,}$")
SOLD = re.compile(r"Sold to (?P<buyer>.+?) for \$\s*(?P<price>[0-9][0-9,]*(?:\.[0-9]{2})?)"
                  r"|Sold for \$\s*(?P<price2>[0-9][0-9,]*(?:\.[0-9]{2})?) to (?P<buyer2>.+?)$"
                  r"|Certificate of Purchase issued to (?P<buyer3>.+?) for \$\s*"
                  r"(?P<price3>[0-9][0-9,]*(?:\.[0-9]{2})?)",
                  re.IGNORECASE)  # fmt: skip
# Lines of an address cell that are not the address: links, sale outcomes, notes.
NOT_ADDRESS = re.compile(r"Property Details|SALE CANCEL|Cancel|Sold (?:to|for)|Postpone"
                         r"|Certificate of", re.IGNORECASE)  # fmt: skip
CAPTION_VS = re.compile(r"\s+vs?\.?\s+", re.IGNORECASE)
ZIP = re.compile(r"\b[0-9]{5}(?:-[0-9]{4})?\b")
# An Oklahoma district court case number: type, year (2 or 4 digits), sequence ('CJ-2026-14',
# 'CJ 15-147', 'CJ-2024-00087'), read as OSCN prints it: 'CJ-2015-147'.
OSCN_CASE = re.compile(r"\b(CJ|CS|CV|SC|FD|PB|TX)[- ]?([0-9]{4}|[0-9]{2})-([0-9]{1,6})\b")
PARCEL = re.compile(r"^[0-9][0-9A-Z]*(?:-[0-9A-Z]+){2,}$")  # starts with a digit: not a case no.


def first_date(text: str | None) -> str | None:
    """The first M/D/YY(YY) or 'Month D, YYYY' date in text, as ISO; two-digit years are
    20YY. None when there is none or it is not a real date."""
    s = text or ""
    num, long = NUM_DATE.search(s), LONG_DATE.search(s)
    try:
        if num and (long is None or num.start() < long.start()):
            y = int(num[3]) + (2000 if len(num[3]) == 2 else 0)
            return date(y, int(num[1]), int(num[2])).isoformat()
        if long:
            return date(int(long[3]), MONTHS[long[1].lower()], int(long[2])).isoformat()
    except ValueError:
        return None
    return None


def _key(label: str) -> str:
    """'Purchased by:' -> 'purchased_by'; 'Case #' -> 'case'."""
    return re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")


def _clean(text: str) -> str:
    return " ".join(text.split())


# --- OKCounties.org ------------------------------------------------------------------------


class _Cards(HTMLParser):
    """Rows of the page's sale table as cells, each cell a list of its <div> texts (or its
    whole text when it has no <div>) and the hrefs inside it."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[tuple[str, list[tuple[list[str], list[str]]]]] = []
        self._in_table = 0
        self._row: list[tuple[list[str], list[str]]] | None = None
        self._row_class = ""
        self._cell: list[str] | None = None  # text outside divs
        self._divs: list[str] | None = None
        self._div: list[str] | None = None
        self._hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "table" and "sale-table" in (a.get("class") or ""):
            self._in_table += 1
        elif not self._in_table:
            return
        elif tag == "tr":
            self._row, self._row_class = [], a.get("class") or ""
        elif tag in ("td", "th") and self._row is not None:
            self._cell, self._divs, self._hrefs = [], [], []
        elif tag == "div" and self._cell is not None:
            self._div = []
        elif tag == "a" and self._cell is not None and a.get("href"):
            self._hrefs.append(str(a["href"]))

    def handle_endtag(self, tag: str) -> None:
        if not self._in_table:
            return
        if tag == "table":
            self._in_table -= 1
        elif tag == "div" and self._div is not None and self._divs is not None:
            self._divs.append(_clean("".join(self._div)))
            self._div = None
        elif tag in ("td", "th") and self._cell is not None and self._row is not None:
            lines = self._divs if self._divs else [_clean("".join(self._cell))]
            self._row.append((lines, self._hrefs))
            self._cell = self._divs = None
        elif tag == "tr" and self._row is not None:
            self.rows.append((self._row_class, self._row))
            self._row = None

    def handle_data(self, data: str) -> None:
        if self._div is not None:
            self._div.append(data)
        elif self._cell is not None:
            self._cell.append(data)


def okcounties(content: bytes) -> list[dict[str, Any]]:
    """One dict per sale: plaintiff, defendant, scheduled, location, case, account,
    appraisal, bid_start, purchased, purchased_by, legal_description, notes (the page's
    labels as field names), sale_date (ISO), court_code (the OSCN/ODCR court code in the case
    link, e.g. '021-')."""
    p = _Cards()
    p.feed(content.decode("utf-8", errors="replace"))
    p.close()
    out: list[dict[str, Any]] = []
    rec: dict[str, Any] | None = None
    for cls, cells in p.rows:
        labels = cells[0][0] if cells else []
        if "cell-header" in cls.split() or (labels and _key(labels[0]) == "plaintiff"):
            if len(cells) < 2:
                rec = None
                continue
            rec = {_key(k): v for k, v in zip(labels, cells[1][0], strict=False) if _key(k)}
            out.append(rec)
            continue
        if rec is None:
            continue
        for i in range(0, len(cells) - 1, 2):
            label = _key(" ".join(cells[i][0]))
            if not label:
                continue
            value_lines, hrefs = cells[i + 1]
            rec[label] = _clean(" ".join(value_lines))
            for h in hrefs:
                m = re.search(r"court_code=([0-9A-Za-z-]+)", h)
                if m:
                    rec["court_code"] = m.group(1)
    for r in out:
        r["sale_date"] = first_date(r.get("scheduled"))
        both = r.get("case") or r.get("case_parcel") or ""
        m = OSCN_CASE.search(both.upper())
        r["case_number"] = (f"{m[1]}-{int(m[2]) + (2000 if len(m[2]) == 2 else 0)}-{int(m[3])}"
                            if m else None)  # fmt: skip
        rest = both[m.end() :].strip() if m else ""
        account = r.get("account") or ""
        r["parcel"] = next((p for p in (rest, account) if PARCEL.match(p)), None)
        paid = r.get("purchased") or ""
        r["price_paid"] = paid if re.search(r"[0-9]", paid) else None  # '$' alone: not sold
    return out


# --- Iowa county websites -------------------------------------------------------------------


class _SaleBlocks(HTMLParser):
    """Each sale block (class sheriffSalesRow, not header; or sheriffSale) as its text lines,
    per salesX field lines, struck-through and bold texts, hrefs, and the heading above it."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[dict[str, Any]] = []
        self._heading: list[str] | None = None
        self._last_heading = ""
        self._depth = 0  # open elements inside the current block
        self._block: dict[str, Any] | None = None
        self._field: str | None = None
        self._field_depth = 0
        self._strike = 0
        self._bold: list[str] | None = None
        self._line: list[str] = []

    def _flush(self) -> None:
        text = _clean("".join(self._line))
        self._line = []
        if text and self._block is not None:
            self._block["lines"].append(text)
            if self._field:
                self._block["fields"].setdefault(self._field, []).append(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        classes = (a.get("class") or "").split()
        if self._block is None:
            if tag in ("h2", "h3"):
                self._heading = []
            if tag == "div" and (("sheriffSalesRow" in classes and "header" not in classes)
                                 or "sheriffSale" in classes):  # fmt: skip
                self._block = {"lines": [], "fields": {}, "strike": [], "bold": [], "hrefs": [],
                               "section": self._last_heading}  # fmt: skip
                self._depth = 1
            return
        if tag in BLOCK_TAGS:
            self._flush()
        if tag in VOID_TAGS:
            return
        self._depth += 1
        field = next((c for c in classes if c.startswith("sales") and len(c) > 5), None)
        if field and self._field is None:
            self._field, self._field_depth = field[5:].lower(), self._depth
        if tag == "h3" and self._field is None:
            self._field, self._field_depth = "heading", self._depth
        if tag in ("strike", "s", "del"):
            self._strike += 1
        if tag in ("b", "strong"):
            self._bold = []
        if tag == "a" and a.get("href"):
            self._block["hrefs"].append(str(a["href"]))

    def handle_endtag(self, tag: str) -> None:
        if self._block is None:
            if tag in ("h2", "h3") and self._heading is not None:
                self._last_heading = _clean("".join(self._heading))
                self._heading = None
            return
        if tag in ("strike", "s", "del"):
            if not self._strike:  # a stray </strike> with no opening tag is ignored
                return
            self._strike -= 1
        if tag in BLOCK_TAGS:
            self._flush()
        if tag in ("b", "strong") and self._bold is not None:
            text = _clean("".join(self._bold))
            if text:
                self._block["bold"].append(text)
            self._bold = None
        if tag in VOID_TAGS:
            return
        if self._field is not None and self._depth == self._field_depth:
            self._field = None
        self._depth -= 1
        if self._depth <= 0:
            self._flush()
            self.blocks.append(self._block)
            self._block = None

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._block is not None and tag == "br":
            self._flush()

    def handle_data(self, data: str) -> None:
        if self._block is None:
            if self._heading is not None:
                self._heading.append(data)
            return
        if self._strike:
            if data.strip():
                self._block["strike"].append(_clean(data))
            return
        self._line.append(data)
        if self._bold is not None:
            self._bold.append(data)


def _first_number(text: str | None) -> str | None:
    """The first money figure in text, digits only: '71,942.76 plus interest' -> '71942.76';
    a bare '$' -> None."""
    m = re.search(r"[0-9][0-9,]*(?:\.[0-9]{1,2})?", text or "")
    return m.group(0).replace(",", "") if m else None


def caption_from_file(href: str | None) -> str | None:
    """The 'plaintiff vs defendant' caption the module put in a notice's file name, upper
    case with words for underscores: '/files/sheriff_sales/acme_bank_vs_doe_et_al_56372.pdf'
    -> 'ACME BANK VS DOE ET AL'. None when the name holds no ' vs '."""
    m = re.search(r"/([^/]+?)(?:_[0-9]+)?\.pdf$", href or "", re.IGNORECASE)
    if not m:
        return None
    text = _clean(m.group(1).replace("_", " ")).upper()
    return text if re.search(r"\bVS\b", text) and len(text.split()) >= 3 else None


def county_sales(content: bytes) -> list[dict[str, Any]]:
    """One dict per sale: section (the heading above: 'Upcoming Sales', 'Past Sales'...),
    sale_date (ISO; a struck-through date is the old one), case_number, caption and
    caption_source ('page' or 'file_name'), address (street line, then 'City, ST ZIP'),
    amount_text, buyer and price ('Sold to X for $Y'), status ('cancelled' when the block says
    so, else the salesResult text), parcel (the property link's parcel id) and notice_url."""
    p = _SaleBlocks()
    p.feed(content.decode("utf-8", errors="replace"))
    p.close()
    out: list[dict[str, Any]] = []
    for b in p.blocks:
        f: dict[str, list[str]] = b["fields"]
        lines: list[str] = b["lines"]
        text = " ".join(lines)
        date_lines = f.get("date") or f.get("heading") or []
        notice = next((h for h in b["hrefs"] if re.search(r"/sheriff_sales/.+\.pdf$", h,
                                                           re.IGNORECASE)), None)  # fmt: skip
        case = next((c.split()[0] for c in (f.get("number") or f.get("case") or [])), None)
        if case is None:
            case = next((x for x in b["bold"] if CASE_NO.match(x)), None)
        names = f.get("name") or []
        caption: str | None = names[0] if names else None
        source = "page" if caption else None
        if caption is None:  # Keokuk: the caption is the line after the case number
            caption = next((x for x in lines if CAPTION_VS.search(f" {x} ") and x != case
                            and len(x.split()) >= 3), None)  # fmt: skip
            source = "page" if caption else None
        if caption is None:
            caption = caption_from_file(notice)
            source = "file_name" if caption else None
        addr_lines = f.get("address")
        if addr_lines is None and caption in lines:  # Keokuk: address lines after the caption
            addr_lines = [x for x in lines[lines.index(caption) + 1 :]
                          if not re.search(r"Sheriff Sale Details", x, re.IGNORECASE)]  # fmt: skip
        addr = [x for x in addr_lines or [] if not NOT_ADDRESS.search(x)]
        amount = " ".join(f.get("amount") or [])
        amount = re.sub(r"^\s*Judgment Amount:\s*", "", amount, flags=re.IGNORECASE)
        sold = next((m for m in map(SOLD.search, lines) if m), None)
        parcel = next((m.group(1) for h in b["hrefs"]
                       for m in [re.search(r"(?:parcelid|KeyValue)=([0-9A-Za-z.-]+)", h)]
                       if m), None)  # fmt: skip
        result = " ".join(f.get("result") or [])
        date_iso = first_date(" ".join(date_lines)) or first_date(" ".join(b["strike"]))
        cancelled = re.search(r"cancel", text + " " + " ".join(b["strike"]), re.IGNORECASE)
        key = case or (re.sub(r".*/", "", notice) if notice else None)
        out.append({
            "sale_key": key or (f"{date_iso} {addr[0]}" if date_iso and addr else None),
            "section": b["section"] or None,
            "sale_date": date_iso,
            "case_number": case,
            "caption": caption,
            "caption_source": source,
            "address": ", ".join(addr) or None,
            "amount_text": amount or None,
            "judgment_amount": _first_number(amount),
            "buyer": (sold["buyer"] or sold["buyer2"] or sold["buyer3"]).strip() if sold else None,
            "price": (sold["price"] or sold["price2"] or sold["price3"]) if sold else None,
            "status": "cancelled" if cancelled else (result or None),
            "parcel": parcel,
            "notice_url": notice,
        })  # fmt: skip
    return out


# --- Johnson County, IA Sheriff Sale Listing (PDF) -----------------------------------------

JCSO_LABELS = ("Property Location", "Attorney", "Original Sale Date", "Judgment Amount",
               "Redemption", "Status", "Sold To", "Price")  # fmt: skip


def jcso_pdf(content: bytes) -> list[dict[str, Any]]:
    """One dict per sale: sale_date (ISO), plaintiff, defendants (' | '-joined; lines naming
    an address or a ZIP, which the report mixes in, are dropped), property_location,
    attorney, original_sale_date (ISO), judgment_amount, redemption, status, sold_to,
    price."""
    out: list[dict[str, Any]] = []
    rec: dict[str, Any] | None = None
    names: list[str] = []
    seen_vs = False
    for _page, runs in pdf_lines(content):
        texts = [t.text for t in runs]
        if "Case" in texts and texts.index("Case") >= 1:
            at = texts.index("Case")
            names, seen_vs = [], False
            rec = {"sale_date": first_date(texts[0]),
                   "plaintiff": _clean(" ".join(texts[at + 1 :])) or None}  # fmt: skip
            out.append(rec)
            continue
        if rec is None:
            continue
        first = _clean(texts[0]) if texts else ""
        if first in JCSO_LABELS or (len(texts) > 1 and _clean(texts[0]) == "Sold To"):
            label = None
            for t in texts:
                s = _clean(t)
                if s in JCSO_LABELS:
                    label = _key(s)
                    rec.setdefault(label, None)
                elif label is not None:
                    rec[label] = _clean(f"{rec[label] or ''} {s}")
            if first == "Property Location" and "defendants" not in rec:
                rec["defendants"] = " | ".join(_defendants(names)) or None
            continue
        if first == "--VS--":
            seen_vs = True
            continue
        if first.startswith("Printed:") or first == "Sheriff Sale Listing":
            continue
        if not seen_vs:  # a plaintiff printed on two lines
            rec["plaintiff"] = _clean(f"{rec['plaintiff'] or ''} {first}")
        elif "property_location" not in rec:
            names.append(" ".join(t.text for t in runs))
    for r in out:
        r["original_sale_date"] = first_date(r.get("original_sale_date"))
        loc = r.get("property_location")  # '1 MAIN ST, SOLON, IOWA 52333' -> '..., IA 52333'
        r["property_location"] = re.sub(r",\s*IOWA\s+([0-9]{5})", r", IA \1", loc) if loc else None
    return out


def _defendants(lines: list[str]) -> list[str]:
    """Defendant lines with wrapped lines rejoined (a line printed to the edge ends in a
    blank), and lines that hold an address (a ZIP code, or starting with a house number)
    dropped."""
    joined: list[str] = []
    carry = ""
    for line in lines:
        carry = f"{carry}{line}"
        if line.endswith(" "):
            continue
        joined.append(_clean(carry))
        carry = ""
    if carry.strip():
        joined.append(_clean(carry))
    return [n for n in joined if n and not ZIP.search(n) and not re.match(r"[0-9]", n)]


def json_rows(content: bytes, rows_key: str | None = None) -> list[dict[str, Any]]:
    """The list of objects under rows_key (or the document itself when it is a list)."""
    data = json.loads(content)
    rows = data.get(rows_key) if isinstance(data, dict) and rows_key else data
    return [dict(r) for r in rows or [] if isinstance(r, dict)]


PARSERS: dict[str, Callable[[bytes], list[dict[str, Any]]]] = {
    "okcounties": okcounties,
    "county_sales": county_sales,
    "jcso_pdf": jcso_pdf,
}
