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
  ok_resale       an Oklahoma county treasurer's June resale list (equity.adapters.ok_treasurer).
  ok_excess       an Oklahoma county treasurer's list of money left over from the resale (same).
  okco_delinquent, okco_personal, okco_excess, okco_owned
                  the Oklahoma County, OK Treasurer's lists (equity.adapters.ok_county_lists).
  tulsa_owned     Tulsa County, OK parcels acquired at a tax resale, and tulsa_excess its
                  resale excess money PDF (equity.adapters.ok_tulsa_lists).
  orange_trust, trinity_resale
                  struck-off property, Orange and Trinity County, TX
                  (equity.adapters.tx_trust_lists).
  trustee_notice  one Texas notice of trustee's sale per PDF, with sites' all: true
                  (equity.adapters.tx_sale_notices).
  jeffco_sales    Jefferson County, TX notice of tax sale (equity.adapters.tx_jefferson_sales).
  hctax_sales, osage_sales, payne_sales
                  county tax and sheriff sale pages in TX and OK (equity.adapters.tx_ok_sales).
  json            a JSON document: the list under `rows_key` (each item one sale).
  clark_sales     the Clark County, NV Sheriff Civil Section's yearly sale pages
                  (clarkcountynv.gov, an Adobe Edge Delivery 'table' block: a <div
                  class="table ..."> whose child <div>s are rows of four <div> cells: sale date,
                  case number and property, law firm, status). The property cell is 'CASE /
                  ADDRESS' on one line (2013-2021 pages) or one line each for the case number,
                  street, 'CITY, NV ZIP' and 'APN: 123-45-678-901' (2022 on).
  accordion       a Drupal accordion of sale notices (the Thurston County, WA Sheriff's sale
                  page): each sale is a <button class="accordion-title"> 'Month D, YYYY -
                  ADDRESS, CITY (STATUS)' and a <div class="accordion-text"> of 'Label: value'
                  lines (Cause No., Public Notice of Sale, Redemption, Opening Bid, Sold For,
                  Sold To), under an <h2> section heading.
  wp_listings     WordPress REST posts (wp-json/wp/v2/<post type>): each post's id, slug, link,
                  post date, rendered title and the taxonomy terms in its class_list.
  label_tables    WordPress block tables of 'Label | value' rows, one sale a table (the San
                  Bernardino County, CA Sheriff's property sales page): 'Sale Date & Time' (a
                  struck <s> date is the old one), "Sheriff's No.", 'Court Case No.', then per
                  property a 'Property' or 'Property #n' row (more lines on <br> or on rows with
                  an empty label, 'APN: ...' among them) and its 'Sale Notice' link.
  yellowstone_sales   the Yellowstone County, MT Sheriff's sale schedule: a table of four cells
                  per sale (status, date and time; control number linked to the notice; address;
                  the court case number and what is sold).
  yellowstone_delinquent   the Yellowstone County, MT Treasurer's delinquent tax export (an
                  HTML table served as .xls): 'Tax Year - YYYY' heading rows, then tax code,
                  name, first and second half and total due.
  volusia_surplus the Volusia County, FL Clerk's 'TAX DEED SURPLUS' workbook printed to PDF:
                  columns by x position (see the function).
  countysuite_sales
                  one sale date of a Pennsylvania sheriff's CountySuite 'Sale Listings' page
                  (Teleosoft): a table with a header row (Case No., Case Participants, Attorney,
                  Property Address, Judgment, Status; past dates add Balance Due). A cell's
                  lines are its <br>s: the sheriff's number then '(court docket)'; plaintiff,
                  'vs.', defendant; street lines, 'CITY, PA ZIP', municipality, 'UPI#: parcel'
                  (Greene County: 'OPA/BRT#:');
                  the status then '(date)', which is the new sale date of a postponed sale and
                  the day a cancelled one was cancelled.
  in_tax_sale     an Indiana county's 'Notice of Real Property Tax Sale' (PDF or web page): one
                  form for every county, 'SALE_NO PARCEL $AMOUNT OWNER PROPERTY' run on in
                  columns (see the function).
  ca_default_docx a California county's published 'Property Tax Default (Delinquent) List' as a
                  Word file (Colusa): 'NO DEFAULT_NO APN ASSESSEE AMOUNT' lines set by tabs.
  ks_tax_notice   a Kansas county's delinquent real estate publication on its web page, run on
                  as 'OWNER PARCEL_NO(S) LEGAL AMOUNT' (Woodson; see the function).
  gulf_surplus    the Gulf County, FL Clerk's tax deed page: each case is a <div class="shadow
                  mb-2"> of labelled lines (Sale Date, Certificate No., Case No., Parcel ID,
                  Applicant, Owner, Location), its status in capitals and its surplus.
  edgecombe_foreclosures  the Edgecombe County, NC table of tax foreclosures: address,
                  township, parcel number, status and court file number
  putnam_lands    the Putnam County, FL Clerk's printable list of lands available for taxes:
                  each case is a <tr> 'T.D. <number>' and a name, then a <tr> with the legal
                  text, 'Parcel Number', the auction and available dates and a price.
  charleston_master  the Charleston County, SC Master-in-Equity's running list of foreclosure
                  sales: one <table> row a case, the first cell holding the sale date (and a
                  'REOPEN' date) and the case number.
  horry_master    the Horry County, SC Master-in-Equity's principal sale page: one <table> row
                  a case; the parcel number is in the 'Land Records' link.

No layout inference beyond these fixed markers: a page that changes its template yields no
rows (the health check then reports 'no rows').
"""

from __future__ import annotations

import csv
import hashlib
import html
import io
import itertools
import json
import re
import zipfile
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from html.parser import HTMLParser
from typing import Any
from xml.etree import ElementTree

from python_calamine import CalamineWorkbook

from equity.adapters.ky_dtax import ky_dtax
from equity.adapters.ok_county_lists import (
    okco_delinquent,
    okco_excess,
    okco_owned,
    okco_personal,
)
from equity.adapters.ok_treasurer import excess_list, resale_list
from equity.adapters.ok_tulsa_lists import tulsa_excess, tulsa_owned
from equity.adapters.pdf_lists import pdf_lines
from equity.adapters.pdf_table import flow_text, page_texts, pdf_engine
from equity.adapters.tx_jefferson_sales import jeffco_sales
from equity.adapters.tx_ok_sales import hctax_sales, osage_sales, payne_sales
from equity.adapters.tx_sale_notices import trustee_notice
from equity.adapters.tx_trust_lists import orange_trust, trinity_resale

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


def select_dates(content: bytes, name: str) -> dict[str, str]:
    """{option value: ISO date} of the page's <select> with that name; an option whose text is
    not a date is left out."""
    page = content.decode("utf-8", "replace")
    select = re.search(rf'<select[^>]*\bname="{re.escape(name)}"[^>]*>(.*?)</select>', page,
                       re.S | re.I)  # fmt: skip
    pairs = re.findall(r'<option[^>]*\bvalue="([^"]+)"[^>]*>([^<]*)', select[1] if select else "")
    return {v: day for v, text in pairs if (day := first_date(html.unescape(text)))}


def latest_rows(rows: list[dict[str, Any]], spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The rows of each key's latest date, with the key's first date in the field `first`."""
    days: dict[Any, list[str]] = {}
    for r in rows:
        days.setdefault(r[spec["key"]], []).append(r[spec["date"]])
    return [{**r, spec["first"]: min(days[r[spec["key"]]])}
            for r in rows if r[spec["date"]] == max(days[r[spec["key"]]])]  # fmt: skip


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
    a bare '$' or a figure with a misplaced point ('$123.456.78') -> None."""
    if re.search(r"[0-9]\.[0-9]{3}\.[0-9]", text or ""):
        return None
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
        if date_iso and date_iso >= "2060":  # Mahaska: 12/31/2069 stands for no date set
            date_iso = None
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


def json_rows(
    content: bytes, rows_key: str | None = None, key_field: str | None = None
) -> list[dict[str, Any]]:
    """The list of objects under rows_key (or the document itself when it is a list). With
    key_field, an object of objects ({"<parcel>": {...}}): each key goes in that field."""
    data = json.loads(content)
    rows = data.get(rows_key) if isinstance(data, dict) and rows_key else data
    if key_field and isinstance(rows, dict):
        rows = [{**v, key_field: k} for k, v in rows.items() if isinstance(v, dict)]
    return [dict(r) for r in rows or [] if isinstance(r, dict)]


# --- Clark County, NV Sheriff Civil Section (div table) ------------------------------------


class _DivTable(HTMLParser):
    """The first <div class="table ..."> block: its child <div>s are rows, their child <div>s
    cells, each cell a list of its text lines (a line ends at <p>, <br> or <div>)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[list[str]]] = []
        self._depth = 0  # open <div>s from the table block down (1 = the block itself)
        self._done = False
        self._row: list[list[str]] | None = None
        self._cell: list[str] | None = None
        self._line: list[str] = []

    def _flush(self) -> None:
        text = _clean("".join(self._line))
        self._line = []
        if text and self._cell is not None:
            self._cell.append(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if not self._depth:
            classes = (dict(attrs).get("class") or "").split()
            if tag == "div" and "table" in classes and not self._done:
                self._depth = 1
            return
        if tag in BLOCK_TAGS:
            self._flush()
        if tag != "div":
            return
        self._depth += 1
        if self._depth == 2:
            self._row = []
        elif self._depth == 3:
            self._cell = []

    def handle_endtag(self, tag: str) -> None:
        if not self._depth:
            return
        if tag in BLOCK_TAGS:
            self._flush()
        if tag != "div":
            return
        if self._depth == 3 and self._cell is not None and self._row is not None:
            self._row.append(self._cell)
            self._cell = None
        elif self._depth == 2 and self._row is not None:
            self.rows.append(self._row)
            self._row = None
        elif self._depth == 1:
            self._done = True
        self._depth -= 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._depth and tag == "br":
            self._flush()

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._line.append(data)


APN = re.compile(r"^APN\s*[:#]?\s*([0-9][0-9-]{7,})", re.IGNORECASE)
# A Clark County case number as one token: district court 'A-24-000123-C', 'A600123',
# '06-A500123'; justice court '25CN000123'; federal '2:18-CV-00123-ABC-DEF', '22-10123-ABC'.
CLARK_CASE = re.compile(r"^[0-9A-Z][0-9A-Z:-]*$", re.IGNORECASE)
MONEY = re.compile(r"\$\s*([0-9][0-9,]*(?:\.[0-9]{2})?)")


def _clark_case(text: str) -> str | None:
    """text as a case number when it is one token with at least five digits and a letter or a
    dash ('A-24-000123-C', 'A-13-600123- C', '25CN000123'); not a street number or a ZIP."""
    token = re.sub(r"\s*-\s*", "-", text.strip()).upper()
    digits = sum(c.isdigit() for c in token)
    return token if CLARK_CASE.match(token) and digits >= 5 and not token.isdigit() else None


def _clark_property(lines: list[str]) -> tuple[str | None, str | None]:
    """(case number, property text) of a 'Case Info/Property' cell: 'CASE / ADDRESS, LV, NV'
    or 'CASE; ...' on one line, its <br> breaks only wrapping (2013-2021 pages), or the case
    number on its own line (one of the first two) and the property one line each (2022 on)."""
    if not lines:
        return None, None
    m = re.match(r"^([^/;]*?)\s*[/;]\s*(.*)$", lines[0])
    head = re.split(r"[\s|]+", re.sub(r"\s*-\s*", "-", m.group(1)).strip())[0] if m else ""
    case = _clark_case(head) if head else None
    if m and case:
        return case, _clean(" ".join([m.group(2), *lines[1:]]))
    for i, line in enumerate(lines[:2]):
        case = _clark_case(line)
        if case:
            return case, ", ".join(lines[:i] + lines[i + 1 :])
    return None, ", ".join(lines)


def clark_sales(content: bytes) -> list[dict[str, Any]]:
    """One dict per sale row: sale_date (ISO), case_number, apn ('125-18-000-123', 2025 on),
    property (the cell's text after the case number), address (the property when it starts
    with a house number: 'street, City, NV ZIP'; None for a chose in action, personal
    property or raw land), firm (law firm and phone), status ('[[CANCELLED]]' read as
    'CANCELLED'; 'SOLD' for a result '$424,428.25 - PLTF/CREDITOR'S ATTY', whose bid and
    buyer are price and buyer), and
    sale_key: the case number and the APN, or a digest of the property text when there is no
    APN (a case can sell several properties; a sale continued to a later date keeps its key)."""
    p = _DivTable()
    p.feed(content.decode("utf-8", errors="replace"))
    p.close()
    out: list[dict[str, Any]] = []
    for row in p.rows:
        if len(row) < 2:
            continue
        sale_date = first_date(" ".join(row[0]).replace("//", "/"))
        apn = next((m.group(1) for m in map(APN.match, row[1]) if m), None)
        case, prop = _clark_property([x for x in row[1] if not APN.match(x)])
        prop = _clean((prop or "").replace("*", "")).strip(" ,") or None
        if sale_date is None and case is None and apn is None:
            continue  # the header row ('Date', 'Case Info/Property', ...)
        address = None
        if prop and re.match(r"[0-9]", prop):
            address = re.sub(r",?\s*\bNV\.?\s+([0-9]{5})", r", NV \1", prop.replace(";", ","))
        status = _clean(" ".join(row[3]).replace("[[", "").replace("]]", "")) if len(row) > 3 \
            else ""  # fmt: skip
        money = MONEY.match(status)
        digest = hashlib.sha256(prop.upper().encode()).hexdigest()[:10] if prop else None
        key = [x for x in (case, apn or digest) if x]
        out.append({
            "sale_key": "-".join(key) if key else None,
            "sale_date": sale_date,
            "case_number": case,
            "apn": apn,
            "property": prop,
            "address": address,
            "firm": (_clean(" ".join(row[2])) or None) if len(row) > 2 else None,
            "status": "SOLD" if money else (status or None),
            "price": money.group(1).replace(",", "") if money else None,
            "buyer": (_clean(status[money.end() :].lstrip(" -")) or None) if money else None,
        })  # fmt: skip
    return out


# --- Thurston County, WA Sheriff (Drupal accordion) ----------------------------------------


class _Accordion(HTMLParser):
    """Each accordion item as (section, title, item id, body lines): the section is the last
    <h2> above it, the title its <button class="accordion-title">, the body the lines of the
    <div class="accordion-text"> after it (a line ends at <p>, <br> or <div>)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.items: list[dict[str, Any]] = []
        self._section = ""
        self._heading: list[str] | None = None
        self._title: list[str] | None = None
        self._last_title: str | None = None
        self._item: dict[str, Any] | None = None
        self._depth = 0  # open <div>s inside the current accordion-text
        self._line: list[str] = []

    def _flush(self) -> None:
        text = _clean("".join(self._line))
        self._line = []
        if text and self._item is not None:
            self._item["lines"].append(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        classes = (a.get("class") or "").split()
        if self._item is not None:
            if tag in BLOCK_TAGS:
                self._flush()
            if tag == "div":
                self._depth += 1
            return
        if tag == "h2":
            self._heading = []
        elif tag == "button" and "accordion-title" in classes:
            self._title = []
        elif tag == "div" and "accordion-text" in classes:
            self._item = {"section": self._section or None, "title": self._last_title,
                          "item": a.get("id"), "lines": []}  # fmt: skip
            self._last_title = None
            self._depth = 1

    def handle_endtag(self, tag: str) -> None:
        if self._item is not None:
            if tag in BLOCK_TAGS:
                self._flush()
            if tag == "div":
                self._depth -= 1
                if self._depth == 0:
                    self.items.append(self._item)
                    self._item = None
            return
        if tag == "h2" and self._heading is not None:
            self._section = _clean("".join(self._heading))
            self._heading = None
        elif tag == "button" and self._title is not None:
            self._last_title = _clean("".join(self._title)) or None
            self._title = None

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._item is not None and tag == "br":
            self._flush()

    def handle_data(self, data: str) -> None:
        if self._item is not None:
            self._line.append(data)
        elif self._title is not None:
            self._title.append(data)
        elif self._heading is not None:
            self._heading.append(data)


DASHES = "-\u2013\u2014"  # hyphen, en dash, em dash
TITLE_DATE = re.compile(r"^\s*(?:" + "|".join(MONTHS) + r")\s+[0-9]{1,2},?\s+[0-9]{4}\s*["
                        + DASHES + r"]+\s*",
                        re.IGNORECASE)  # fmt: skip
ACCORDION_LABELS = {"cause_no": "cause_no", "public_notice_of_sale": "notice_name",
                    "redemption": "redemption", "opening_bid": "opening_bid",
                    "sold_for": "sold_for", "sold_to": "sold_to"}  # fmt: skip


def accordion(content: bytes) -> list[dict[str, Any]]:
    """One dict per accordion item: item (the item's id on the page), section (the heading
    above: 'REAL PROPERTY', 'PERSONAL PROPERTY SALES'), title, sale_date (ISO, from the title),
    property (the title after its date, remarks removed), address (the property, or what
    follows 'LOCATED AT' in it, when it starts with a house number: 'street, City'), status
    (the title's remarks: '(CANCELLED)', '- CONTINUED TO 01/02/2026', '; '-joined), cause_no,
    notice_name (the public notice's link text), redemption, opening_bid, sold_for, sold_to,
    and price (what it sold for: a dollar figure, or the opening bid when it 'Sold For:
    opening bid')."""
    p = _Accordion()
    p.feed(content.decode("utf-8", errors="replace"))
    p.close()
    out: list[dict[str, Any]] = []
    for it in p.items:
        title = it["title"] or ""
        rest = TITLE_DATE.sub("", title, count=1)
        pieces = re.split(r"\s+[" + DASHES + r"/]+\s+", rest)
        remarks = [x for piece in pieces[1:] for x in [re.sub(r"\(([^)]*)\)", "", piece)]
                   if x.strip()]  # fmt: skip
        remarks = [_clean(x) for x in remarks]
        remarks += [_clean(x) for x in re.findall(r"\(([^)]*)\)", rest)]
        prop = _clean(re.sub(r"\(([^)]*)\)", "", pieces[0])).strip(" ,") or None
        located = re.split(r"\bLOCATED AT\s+", prop or "", maxsplit=1, flags=re.IGNORECASE)
        addr = located[-1].strip() if prop else None
        fields: dict[str, str | None] = dict.fromkeys(ACCORDION_LABELS.values())
        for line in it["lines"]:
            label, sep, value = line.partition(":")
            if not sep:  # 'Cause No. 25-2-00123-34' has no colon
                m = re.match(r"^\s*(Cause No)\.?\s*(.*)$", line, re.IGNORECASE)
                if not m:
                    continue
                label, value = m.group(1), m.group(2)
            key = ACCORDION_LABELS.get(_key(label))
            if key and fields[key] is None:
                fields[key] = _clean(value) or None
        sold, bid = fields["sold_for"] or "", fields["opening_bid"] or ""
        price = MONEY.search(sold) or (MONEY.search(bid) if "opening bid" in sold.lower()
                                       else None)  # fmt: skip
        out.append({
            "item": it["item"],
            "section": it["section"],
            "title": title or None,
            "sale_date": first_date(title),
            "property": prop,
            "address": addr if addr and re.match(r"[0-9]", addr) else None,
            "status": "; ".join(x for x in remarks if x) or None,
            **fields,
            "price": price.group(1).replace(",", "") if price else None,
        })  # fmt: skip
    return out


# --- WordPress REST posts --------------------------------------------------------------------


def wp_listings(content: bytes) -> list[dict[str, Any]]:
    """One dict per post of a WordPress REST list (wp-json/wp/v2/<type>): id, slug, link,
    posted (the post date, ISO), modified (ISO date), title (rendered, entities decoded), and
    one field per taxonomy in its class_list ('county-hood-river' -> county 'Hood River';
    'property_types-28-day-real-property-notice-sheriffs-sale' -> property_types '28 Day
    Real Property Notice Sheriffs Sale'; the first term of each taxonomy)."""
    data = json.loads(content)
    out: list[dict[str, Any]] = []
    for post in data if isinstance(data, list) else []:
        if not isinstance(post, dict):
            continue
        title = post.get("title")
        rendered = title.get("rendered") if isinstance(title, dict) else title
        text = re.sub(r"\s+,", ",", re.sub(r"<[^>]+>", " ", html.unescape(str(rendered or ""))))
        classes = post.get("class_list") or []
        classes = list(classes.values()) if isinstance(classes, dict) else list(classes)
        terms: dict[str, str] = {}
        for c in classes:
            tax, sep, slug = str(c).partition("-")
            known = isinstance(post.get(tax), list)  # a taxonomy the post lists term ids for
            if sep and known and slug and tax not in terms:
                terms[tax] = " ".join(w.capitalize() for w in slug.split("-") if w)
        out.append({
            "id": str(post["id"]) if post.get("id") is not None else None,
            "slug": post.get("slug") or None,
            "link": post.get("link") or None,
            "posted": str(post.get("date") or "")[:10] or None,
            "modified": str(post.get("modified") or "")[:10] or None,
            "title": _clean(text) or None,
            **terms,
        })  # fmt: skip
    return out


# --- Volusia County, FL Clerk 'Tax Deed Surplus' workbook printed to PDF -------------------

# Each money column by the x where its runs start (the figures are right-aligned under the
# column heads); the owner name is printed from x 110 and the certificate from x 415.
VOLUSIA_COLUMNS = (("deposit", 480.0), ("fee", 585.0), ("balance_after_fee", 645.0),
                   ("refund_per_order", 730.0), ("amount_paid", 780.0), ("holds", 860.0),
                   ("remaining_balance", 905.0), ("remit_to_state", 1005.0),
                   ("_end", 1060.0))  # fmt: skip
VOLUSIA_CERT = re.compile(r"^[0-9]{1,6}-[0-9]{2}$")
NAME_X = (100.0, 415.0)


def _volusia_cells(runs: list[Any]) -> dict[str, str]:
    """A printed line's cells: received (a date left of the names), name, cert, and each money
    column; a cell printed '-' (nothing) is left out."""
    cells: dict[str, str] = {}
    for t in runs:
        text = _clean(t.text.replace("$", ""))
        if not text or text == "-":
            continue
        if t.x < NAME_X[0]:
            key = "received"
        elif t.x < NAME_X[1]:
            key = "name"
        elif t.x < VOLUSIA_COLUMNS[0][1]:
            key = "cert"
        else:
            spans = itertools.pairwise(VOLUSIA_COLUMNS)
            key = next((k for (k, x0), (_n, x1) in spans if x0 <= t.x < x1), "")
            if not key:
                continue
        cells[key] = _clean(f"{cells.get(key, '')} {text}")
    return cells


def volusia_surplus(content: bytes) -> list[dict[str, Any]]:
    """One dict per deposit of surplus from a tax deed sale on the Volusia County, FL Clerk's
    'TAX DEED SURPLUS' list (a workbook printed to PDF, 23 pages on 2026-12-15): received (ISO,
    the date the surplus was received), cert (the tax certificate, '6912-20'), owners (the
    property owner names, ' | '-joined, as printed), deposit, fee (FS 197.552),
    balance_after_fee, refund_per_order, amount_paid, holds ('X' when marked),
    remaining_balance, remit_to_state (ISO: the date the balance goes to the State as
    unclaimed), and as_of (ISO, the balance date printed at the head of each page).

    The workbook prints a long owner name on several lines, its last line on the deposit's
    line and the others above it: a line holding only a name is the start of the next name.
    More owners of the same certificate are printed on lines of their own below the deposit
    (the certificate and '-' in every money column, sometimes the date): they are added to the
    deposit's owners. Page heads (the clerk's account line, title, the fee formula, column
    heads), the page number and print date, and the closing totals are not rows."""
    out: list[dict[str, Any]] = []
    pending: list[str] = []  # name lines above the line they belong to
    as_of: str | None = None
    for _page, runs in pdf_lines(content):
        cells = _volusia_cells(runs)
        texts = [t.text.strip() for t in runs]
        # the account line at each page head: '680-2089008 | 10/31/2026 | 3,950,328.46'
        if texts and re.fullmatch(r"[0-9]{3}-[0-9]{7}", texts[0]) and len(texts) >= 2:
            as_of = first_date(texts[1]) or as_of
            continue
        if set(cells) == {"name"}:
            pending.append(cells["name"])
            continue
        cert = cells.get("cert", "")
        if not VOLUSIA_CERT.match(cert):
            # a head, total or footer line; name lines above it run on to the next page's
            # first deposit (no head line holds only a name)
            continue
        name = _clean(" ".join([*pending, cells.get("name", "")]))
        pending = []
        if "deposit" not in cells:  # another owner of a deposit listed above
            row = next((r for r in reversed(out) if r["cert"] == cert), None)
            if row is not None and name:
                row["owners"] = f"{row['owners']} | {name}" if row["owners"] else name
            continue
        out.append({
            "received": first_date(cells.get("received")),
            "cert": cert,
            "owners": name or None,
            **{k: cells.get(k) for k, _x in VOLUSIA_COLUMNS[:-1]},
        })  # fmt: skip
    for r in out:
        r["remit_to_state"] = first_date(r["remit_to_state"])
        r["as_of"] = as_of
    return out


# --- San Bernardino County, CA Sheriff (WordPress block tables) ----------------------------


def _text_lines(fragment: str) -> list[str]:
    """The text of an HTML fragment, one line per text run, blank lines left out."""
    text = html.unescape(re.sub(r"<[^>]+>", "\n", fragment))
    return [line for line in (_clean(x) for x in text.split("\n")) if line]


GULF_LABELS = {"Sale Date": "sale_date", "Certificate No.": "certificate", "Case No.": "case_no",
               "Parcel ID": "parcel_id", "Applicant": "applicant", "Owner": "owner",
               "Location": "property_address"}  # fmt: skip


def gulf_surplus(content: bytes) -> list[dict[str, Any]]:
    """One dict per case marked 'surplus' on the Gulf County, FL Clerk's tax deed page:
    sale_date (ISO), certificate, case_no (as printed, '2025-003' or 'TD#2026-13'), parcel_id,
    applicant (the certificate holder), owner, property_address (lines joined by a space) and
    surplus ('$5,788.56'). A case with another status is not a row."""
    out: list[dict[str, Any]] = []
    for block in content.decode("utf-8", "replace").split('<div class="shadow mb-2">')[1:]:
        row: dict[str, Any] = {}
        status = field = None
        for line in _text_lines(block):
            if line in GULF_LABELS:
                field = GULF_LABELS[line]
            elif line.lower() == "surplus":
                status, field = "surplus", None
            elif re.fullmatch(r"\$[0-9][0-9,]*\.[0-9]{2}", line):
                row["surplus"] = line
                break
            elif field:
                row[field] = f"{row[field]} {line}" if field in row else line
        if status and row.get("case_no") and row.get("surplus"):
            row["sale_date"] = first_date(row.get("sale_date"))
            out.append(row)
    return out


def putnam_lands(content: bytes) -> list[dict[str, Any]]:
    """One dict per case on the Putnam County, FL Clerk's list of lands available for taxes:
    case_no ('2018-0003254'), name, legal, parcel_id, auction_date and available_date (ISO)
    and price ('$1,787.30')."""
    out: list[dict[str, Any]] = []
    for block in re.split(r"(?=<tr><td>T\.D\. )", content.decode("utf-8", "replace"))[1:]:
        lines = _text_lines(block)
        text = " ".join(lines)
        parcel = re.search(r"Parcel Number ([0-9A-Z-]+)", text)
        dates = re.search(r"Auction date: (\S+) Available for Purchase: (\S+)", text)
        price = re.search(r"Estimated Purchase Price: (\$[0-9,]+\.[0-9]{2})", text)
        if len(lines) < 3 or not (parcel and dates and price):
            continue
        out.append({
            "case_no": lines[0].removeprefix("T.D. "),
            "name": lines[1],
            "legal": lines[2],
            "parcel_id": parcel.group(1),
            "auction_date": first_date(dates.group(1)),
            "available_date": first_date(dates.group(2)),
            "price": price.group(1),
        })  # fmt: skip
    return out


def _table_rows(content: bytes) -> list[list[str]]:
    """The <td> cells (inner HTML) of every table row of a page."""
    page = content.decode("utf-8", "replace")
    return [
        re.findall(r"(?is)<td[^>]*>(.*?)</td>", row)
        for row in re.findall(r"(?is)<tr\b.*?</tr>", page)
    ]


def _cell(fragment: str) -> str:
    """A cell's text on one line; tags inside a word ('1<sup>st</sup>') leave no space."""
    text = re.sub(r"(?i)<(?:br|/p|/div)\b[^>]*>", " ", fragment)
    return _clean(html.unescape(re.sub(r"<[^>]+>", "", text)).replace("\ufffd", " "))


def edgecombe_foreclosures(content: bytes) -> list[dict[str, Any]]:
    """One dict per parcel on Edgecombe County, NC's tax foreclosure list: address, township,
    parcel_no ('4738-71-6101'; the list adds '-00'), status, case_no and the sale_date a status
    'SALE 1/20/2027' gives. A suit over several parcels prints 'Ct 1', 'Ct 2' after its number."""
    out: list[dict[str, Any]] = []
    for row in _table_rows(content):
        cells = [_cell(c) for c in row]
        if len(cells) < 5:
            continue
        parcel = re.match(r"([0-9]{4}-[0-9]{2}-[0-9]{4})\b", cells[2])
        case = re.match(r"[0-9]{2}CV[0-9]+-[0-9]+", cells[4])
        if not parcel or not case:
            continue
        out.append({
            "address": cells[0] or None,
            "township": cells[1] or None,
            "parcel_no": parcel.group(1),
            "status": cells[3] or None,
            "case_no": case.group(0),
            "sale_date": first_date(cells[3]),
        })  # fmt: skip
    return out


# Counties whose parcel numbers on Kania's list are the statewide roll's own id (its parno);
# the others print the roll's alternate id or a local number, which names no lot there.
KANIA_ROLL_COUNTIES = frozenset({
    "Anson", "Catawba", "Cherokee", "Cleveland", "Cumberland", "Mecklenburg", "Polk", "Rowan",
    "Rutherford", "Surry", "Transylvania", "Union",
})  # fmt: skip


def kania_foreclosures(content: bytes) -> list[dict[str, Any]]:
    """One dict per suit on the Kania Law Firm's list of NC tax foreclosure sales (JSON rows of
    {options, value}): county, address, parcel_no as printed (', ' between several), roll_parcel
    (the same where the county's numbers are the statewide roll's), case_no, sale_date, bid_ends
    (ISO), opening_bid, current_bid and property_type. No owner or plaintiff is printed."""
    out: list[dict[str, Any]] = []
    for item in json.loads(content):
        row = {k: str(v or "") for k, v in item["value"].items()}
        parts = [_cell(p) for p in re.split(r"(?i)<br\s*/?>", row["parcel"])]
        parcels = ", ".join(p for p in parts if re.search(r"[0-9]", p))
        county = _cell(row["county"])
        out.append({
            "county": county,
            "taxing_unit": f"Taxing unit in {county} County NC (named in the court file)",
            "address": _cell(row["address"]) or None,
            "parcel_no": parcels or None,
            "roll_parcel": (parcels or None) if county in KANIA_ROLL_COUNTIES else None,
            "case_no": _cell(row["courtfile"]),
            "sale_date": first_date(_cell(row["saledatetime"])),
            "bid_ends": first_date(_cell(row["closedate"])),
            "opening_bid": _cell(row["openingbid"]) or None,
            "current_bid": _cell(row["currentbid"]) or None,
            "property_type": _cell(row["propertytype"]) or None,
        })  # fmt: skip
    return out


def _harnett_rows(content: bytes) -> Iterator[dict[str, str]]:
    """The rows of a Harnett County, NC tax download: a CSV that writes numbers and dates as
    Excel text formulas ('="0532"')."""
    for row in csv.DictReader(io.StringIO(content.decode("utf-8-sig", "replace"))):
        yield {k: re.sub(r'^="(.*)"$', r"\1", v or "").strip() for k, v in row.items() if k}


def harnett_sales(content: bytes) -> list[dict[str, Any]]:
    """One dict per parcel and deed in Harnett County's 'Sale Info' file, for deeds dated from
    HARNETT_FIRST_DAY: parcel_no, deed_book, deed_page, deed_type, deed_date (ISO), price (None
    when 0: none stated), grantor, grantee, instrument_no and qualified_code."""
    out: list[dict[str, Any]] = []
    for row in _harnett_rows(content):
        deed_date = first_date(row["DeedDateRaw"])
        if deed_date is None or deed_date < HARNETT_FIRST_DAY:
            continue
        out.append({
            "parcel_no": row["ParcelNumber"],
            "deed_book": row["DeedBook"],
            "deed_page": row["DeedPage"],
            "deed_type": row["InstrumentType"] or None,
            "deed_date": deed_date,
            "price": row["SalePrice"] if row["SalePrice"].strip("0.") else None,
            "grantor": row["GrantorName"] or None,
            "grantee": row["GranteeName"] or None,
            "instrument_no": row["DeedInstrumentNumber"] or None,
            "qualified_code": row["QualifiedCode"] or None,
        })  # fmt: skip
    return out


HARNETT_FIRST_DAY = "2016-12-11"  # the project's data window; the file goes back decades
NOT_A_NAME = re.compile(r"[0-9]|\bC/O\b|%|\bATTN\b", re.IGNORECASE)


def harnett_delinquent(content: bytes) -> list[dict[str, Any]]:
    """One dict per bill in Harnett County's 'Delinquent Accounts' file: levy_date (1 January of
    the tax year, when the lien attaches), bill_no, parcel_no, owner, owner2 (None when the
    second name line is an address or a care-of), address, mail_*, original_bill and total_due."""
    return [{
        "levy_date": f"{row['Tax Year']}-01-01",
        "bill_no": f"{row['Tax Year']}-{row['BillNumber']}",
        "parcel_no": row["ParcelNumber"],
        "owner": row["AccountName1"] or None,
        "owner2": None if NOT_A_NAME.search(row["AccountName2"]) else row["AccountName2"] or None,
        "address": row["PropertyAddress"] or None,
        "mail_line1": row["AccountAddress1"] or None,
        "mail_line2": row["AccountAddress2"] or None,
        "mail_city": row["AccountCity"] or None,
        "mail_state": row["AccountState"] or None,
        "mail_zip": row["AccountZipCode"] or None,
        "original_bill": row["OriginalBillamount"] or None,
        "total_due": row["TotalDue"] or None,
    } for row in _harnett_rows(content)]  # fmt: skip


def harnett_pins(content: bytes) -> list[dict[str, Any]]:
    """parcel_no and pin ('0506-12-3456.000') of every parcel in Harnett County's 'Parcel Info'
    file; a parcel whose PIN is a placeholder is left out."""
    return [
        {"parcel_no": row["ParcelNumber"], "pin": row["PinNumber"]}
        for row in _harnett_rows(content)
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{4}(\.[0-9]{3})?", row["PinNumber"])
    ]


def charleston_master(content: bytes) -> list[dict[str, Any]]:
    """One dict per case on the Charleston County, SC Master-in-Equity's running list:
    sale_date (ISO, the first date printed), reopen_date, case_no ('26-02776'), plaintiff,
    defendant, tms (the first tax map number; a sale of two parcels prints two), address,
    judgment (the first amount; a first bid may follow it), lien ('1st', 'HOA LIEN') and
    area. Heading and blank rows have no case number and are not rows."""
    out: list[dict[str, Any]] = []
    for row in _table_rows(content):
        cells = [_cell(c) for c in row]
        if len(cells) < 8:
            continue
        case = re.search(r"\b([0-9]{2}-[0-9]{5})$", cells[0])
        dates = re.findall(r"\b([0-9]{2})-([0-9]{2})-([0-9]{2})\b", cells[0])
        if not case or not dates:
            continue
        iso = [first_date(f"{m}/{d}/{y}") for m, d, y in dates]
        reopened = "REOPEN" in cells[0].upper()
        tms = re.match(r"([0-9]{10})\b", cells[3])
        amount = re.search(r"\$\s*([0-9][0-9,]*\.[0-9]{2})", cells[4])
        out.append({
            "sale_date": iso[0],
            "reopen_date": iso[-1] if reopened else None,
            "case_no": case.group(1),
            "plaintiff": cells[1] or None,
            "defendant": cells[2] or None,
            "tms": tms.group(1) if tms else None,
            "address": re.sub(r"^(?:[0-9]{10}\W*)+", "", cells[3]) or None,
            "judgment": amount.group(1) if amount else None,
            "lien": cells[5] or None,
            "area": cells[7] or None,
        })  # fmt: skip
    return out


def horry_master(content: bytes) -> list[dict[str, Any]]:
    """One dict per case on the Horry County, SC Master-in-Equity's principal sale page:
    case_no ('2026CP2600299'), address, pin and tms (whichever the row's 'Land Records' link
    holds), judgment, lien ('Mortgage', 'HOA'), deficiency ('Yes' or 'No') and sale_date (ISO,
    the 'Monday, January 4, 2027' at the head of the page). The page names no party."""
    out: list[dict[str, Any]] = []
    head = re.search(r"\b[A-Z][a-z]+day, ([A-Z][a-z]+ [0-9]{1,2}, [0-9]{4})",
                     content.decode("utf-8", "replace"))  # fmt: skip
    sale_date = first_date(head.group(1)) if head else None
    for row in _table_rows(content):
        cells = [_cell(c) for c in row]
        if len(cells) < 9 or not re.fullmatch(r"(?i)[0-9]{4}CP[0-9]{7}", cells[0]):
            continue
        link = re.search(r"LandRecords/\?(PIN|TMS)=([0-9]+)", row[3])
        out.append({
            "case_no": cells[0].upper(),
            "address": cells[2] or None,
            "pin": link.group(2) if link and link.group(1) == "PIN" else None,
            "tms": link.group(2) if link and link.group(1) == "TMS" else None,
            "judgment": cells[6] or None,
            "lien": cells[7] or None,
            "deficiency": cells[8] or None,
            "sale_date": sale_date,
        })  # fmt: skip
    return out


class _LabelTables(HTMLParser):
    """Each <table class="has-fixed-layout">: its rows, each row its cells, each cell a dict of
    lines (text lines; <br> ends one), struck (the text inside <s>, <del> or <strike>) and
    hrefs (the links inside it)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[dict[str, Any]]]] = []
        self._table: list[list[dict[str, Any]]] | None = None
        self._row: list[dict[str, Any]] | None = None
        self._cell: dict[str, Any] | None = None
        self._line: list[str] = []
        self._struck = 0

    def _flush(self) -> None:
        text = _clean("".join(self._line))
        self._line = []
        if text and self._cell is not None:
            self._cell["lines"].append(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "table" and "has-fixed-layout" in (a.get("class") or "").split():
            self._table = []
        elif self._table is None:
            return
        elif tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell, self._line = {"lines": [], "struck": "", "hrefs": []}, []
        elif self._cell is None:
            return
        elif tag in ("s", "del", "strike"):
            self._struck += 1
        elif tag == "a" and a.get("href"):
            self._cell["hrefs"].append(str(a["href"]))
        elif tag == "br":
            self._flush()

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "br" and self._cell is not None:
            self._flush()

    def handle_endtag(self, tag: str) -> None:
        if self._table is None:
            return
        if tag in ("s", "del", "strike") and self._struck:
            self._struck -= 1
        elif tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._flush()
            self._row.append(self._cell)
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self._table.append(self._row)
            self._row = None
        elif tag == "table":
            self.tables.append(self._table)
            self._table = None

    def handle_data(self, data: str) -> None:
        if self._cell is None:
            return
        if self._struck:
            self._cell["struck"] = _clean(f"{self._cell['struck']} {data}")
        else:
            self._line.append(data)


SB_APN = re.compile(r"^APN\s*[:#]?\s*(.+)$", re.IGNORECASE)
SB_PROPERTY = re.compile(r"^property(?:_[0-9]+)?$")


def _sb_property(lines: list[str], notice: str | None) -> dict[str, Any]:
    printed = " ".join(m.group(1) for m in map(SB_APN.match, lines) if m)
    apns = [a for a in re.split(r"[;,\s]+", printed) if re.match(r"[0-9]", a)]
    text = _clean(" ".join(line for line in lines if not SB_APN.match(line))) or None
    address = None
    if text and re.match(r"[0-9]", text) and not re.search(r"\bVIN\b", text):
        address = re.sub(r",?\s*\bCA\.?\s+([0-9]{5})\b", r", CA \1", text)
    return {"property": text, "address": address, "apn": "; ".join(apns) or None,
            "notice_url": notice}  # fmt: skip


def label_tables(content: bytes) -> list[dict[str, Any]]:
    """One dict per property of each sale table: sale_key (the sheriff's number and the
    property's place in the table, '2026002827-2'), sheriff_no, case_number (as printed,
    '25STCP01529/CIVRS2509553'), sale_date (ISO: the first date not struck out, else the struck
    one), struck_date (ISO, the struck-out date), sale_text (the 'Sale Date & Time' cell without
    its struck text: '01/19/2027 AT 10:00AM - rescheduled from 10/19/2026', 'POSTPONED DATE
    TBD'), status ('POSTPONED' when the cell says so, else 'SCHEDULED'), property (its lines
    other than the APN), address (the property when it starts with a house number and is not a
    vehicle: 'street, CITY, CA ZIP'), apn ('; '-joined when several, as printed) and notice_url
    (the property's 'Sale Notice' link)."""
    p = _LabelTables()
    p.feed(content.decode("utf-8", errors="replace"))
    p.close()
    out: list[dict[str, Any]] = []
    for table in p.tables:
        head: dict[str, Any] = {}
        props: list[tuple[list[str], str | None]] = []
        last = ""
        for row in table:
            if len(row) < 2:
                continue
            label, cell = _key(" ".join(row[0]["lines"])), row[1]
            text = _clean(" ".join(cell["lines"]))
            if label.startswith("sale_date"):
                struck = first_date(cell["struck"])
                status = "POSTPONED" if "POSTPONE" in text.upper() else "SCHEDULED"
                head.update(sale_date=first_date(text) or struck, struck_date=struck,
                            sale_text=text or None, status=status)  # fmt: skip
            elif label.startswith("sheriff"):
                head["sheriff_no"] = text or None
            elif label.startswith("court_case"):
                head["case_number"] = text or None
            elif SB_PROPERTY.match(label):
                props.append((list(cell["lines"]), None))
                last = "property"
                continue
            elif label == "" and last == "property" and props and cell["lines"]:
                props[-1][0].extend(cell["lines"])
                continue
            elif label.startswith("sale_notice") and props and props[-1][1] is None:
                props[-1] = (props[-1][0], cell["hrefs"][0] if cell["hrefs"] else None)
            last = label
        if not head.get("sheriff_no"):
            continue
        for n, (lines, notice) in enumerate(props, start=1):
            out.append({"sale_key": f"{head['sheriff_no']}-{n}", "sheriff_no": None,
                        "case_number": None, "sale_date": None, "struck_date": None,
                        "sale_text": None, "status": None, **head,
                        **_sb_property(lines, notice)})  # fmt: skip
    return out


# --- CountySuite Sheriff (Teleosoft) -------------------------------------------------------

CS_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
CS_CELL = re.compile(r"<t([hd])[^>]*>(.*?)</t\1>", re.S | re.I)
CS_BREAK = re.compile(r"<br\s*/?>", re.I)
CS_TAG = re.compile(r"<[^>]+>")
CS_COLUMNS = {"case_no", "case_participants", "property_address", "judgment", "status"}
CS_CITY = re.compile(r"^(?P<city>.*?),?\s+PA(?:\s+(?P<zip>[0-9][0-9A-Z-]*))?$")
CS_UPI = re.compile(r"^(?:UPI|OPA/BRT)\s*#?\s*:?\s*(.*)$", re.I)
CS_ZERO = re.compile(r"\$?\s*0*(?:\.0*)?")
# Greene County prints the result in the status: 'THIRD PARTY $40,000'.
CS_SOLD = re.compile(r"\bTHIRD PARTY\s+\$\s*([0-9][0-9,]*(?:\.[0-9]{2})?)", re.I)
# The court docket in the case cell: 'CV 2021-10234', '2026-20814', '21-10234'. Anything else
# there (a judgment's date and amount, a list of dockets) is kept as printed only.
CS_DOCKET = re.compile(r"^\(((?:[A-Z]{2} )?(?:[0-9]{4}|[0-9]{2})-[0-9]{4,6})\)$")
CS_PARCEL = re.compile(r"^[0-9][0-9A-Z]*\.?(?:-+[0-9A-Z]*(?:\.[0-9A-Z]*)?)+$")


def _cs_lines(cell: str) -> list[str]:
    parts = (_clean(html.unescape(CS_TAG.sub(" ", x))) for x in CS_BREAK.split(cell))
    return [x for x in parts if x]


def _cs_parcels(text: str) -> list[str]:
    """The parcel numbers of a UPI line, as printed ('23-0Q12G-090.-000000'). Several are listed
    with '&', 'AND', ';' or ', '; a long list is cut off mid-number ('120-S4-A539-0000 &
    120-S4-A540-': the last is dropped). Centre County prints commas inside the number and
    building notes after it ('28-003-,055-,0000-;SF;ASP;2BDR;2-STORY': no parcel number has
    fewer than five digits)."""
    listed = [p.strip() for p in re.split(r"[&;]| AND |, ", text) if p.strip()]
    if len(listed) > 1 and listed[-1].endswith("-"):
        listed.pop()
    pins = [p.split()[0].replace(",", "").rstrip("-") for p in listed]
    return [p for p in dict.fromkeys(pins)
            if CS_PARCEL.match(p) and sum(ch.isdigit() for ch in p) >= 5]  # fmt: skip


def _cs_property(lines: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {"street": None, "city": None, "zip": None, "municipality": None,
                           "upi": None, "parcels": None}  # fmt: skip
    street: list[str] = []
    for line in lines:
        upi, city = CS_UPI.match(line), CS_CITY.match(line)
        if upi:
            out["upi"] = upi[1] or None
            out["parcels"] = " & ".join(_cs_parcels(upi[1])) or None
        elif city and out["city"] is None:
            out["city"] = city["city"] or None
            out["zip"] = city["zip"] if ZIP.fullmatch(city["zip"] or "") else None  # or a typo
        elif out["city"] is None:
            street.append(line)
        else:
            out["municipality"] = line
    # 'C/O' and 'AKA' lines are not the property's street, nor is Cumberland County's extra
    # municipality line ('Hampden - Township'); a unit line ('APT D') follows the street.
    town = out["municipality"] or ""
    own = [x for x in street if not re.match(r"(?:C/O|A/?K/?A)\b", x, re.I)
           and x.replace(" - ", " ") != town]  # fmt: skip
    out["street"] = " ".join(own) or None
    return out


def countysuite_sales(content: bytes) -> list[dict[str, Any]]:
    """One dict per sale of one sale date; the date is not in this page (the config's `options`
    adds it). `sale_no` is the sheriff's number without the 'ED-' it carries on some dates."""
    page = content.decode("utf-8", "replace")
    names: list[str] = []
    out: list[dict[str, Any]] = []
    for row in CS_ROW.findall(page):
        cells = CS_CELL.findall(row)
        if cells and all(kind.lower() == "h" for kind, _ in cells):
            names = [_key(_clean(html.unescape(CS_TAG.sub(" ", c)))) for _, c in cells]
            continue
        if not set(names) >= CS_COLUMNS or len(cells) != len(names):
            continue
        c = {n: _cs_lines(cell) for n, (_, cell) in zip(names, cells, strict=True)}
        case, who, status = c["case_no"], c["case_participants"], c["status"]
        owed = " ".join(c["judgment"]).strip()
        if not case:
            continue
        at = next((i for i, x in enumerate(who) if x.lower() in ("vs.", "vs", "v.")), None)
        docket = CS_DOCKET.match(case[1]) if len(case) > 1 else None
        out.append({
            "sale_no": re.sub(r"^ED-", "", case[0]),
            "docket": docket[1] if docket else None,
            "case_note": " ".join(case[1:]) or None,
            "plaintiff": " ".join(who[:at]) or None if at is not None else None,
            "defendant": " ".join(who[at + 1:]) or None if at is not None else None,
            "attorney": next(iter(c.get("attorney", [])), None),
            **_cs_property(c["property_address"]),
            # Greene County prints $0.00 on every sale: no amount given, not a judgment of zero.
            "judgment": None if CS_ZERO.fullmatch(owed) else owed,
            "status": status[0] if status else None,
            "status_date": first_date(" ".join(status[1:])),
            "sold_for": sold[1] if (sold := CS_SOLD.search(" ".join(status))) else None,
        })  # fmt: skip
    return out


# --- in_tax_sale (Indiana county tax sale notices) --------------------------------------------

_IN_ITEM = re.compile(r"(?<![0-9])([0-9]{9}) (\S+) \$([0-9][0-9,]*\.[0-9]{2})(?= )")
_IN_STATE_PIN = re.compile(r"^[0-9]{2}-[0-9]{2}-[0-9]{2}-[0-9]{3}-[0-9]{3}\.[0-9]{3}-[0-9]{3}$")
_IN_TOGETHER = re.compile(
    r"\s*(?:[0-9][0-9A-Z.]*-[0-9A-Z.-]+,?\s+(?:and\s+)?)+"
    r"are to be sold and redeemed together\.?\s*$"
)
_IN_ZIP = re.compile(r"\bIN ([0-9]{5})(?:-[0-9]{4})?$")
# Where a legal description or an address begins after the owner's name.
_IN_LEGAL = {
    "PT", "LOT", "LOTS", "L", "ORIG", "OP", "TBE", "BEG", "SEC", "SEC.", "SUB", "ADD",
    "ADDN", "BLK", "MDL", "MID", "NW", "NE", "SW", "SE", "TR", "TRACT", "UNIT", "ACRE",
    "ACRES", "VAC", "REAR", "OFF", "BEHIND", "ACROSS", "STATE", "US", "COUNTY", "CO", "CR",
    "SR", "HWY", "PO",
}  # fmt: skip
_IN_STREET = {
    "RD", "ROAD", "ST", "STREET", "AVE", "AVENUE", "DR", "DRIVE", "LN", "LANE", "CT",
    "COURT", "BLVD", "PL", "PLACE", "WAY", "CIR", "CIRCLE", "TRL", "TRAIL", "PIKE", "PKWY",
    "TER", "TERRACE", "HWY", "HIGHWAY", "SUB", "ADD", "ADDN", "ADDITION", "HEIGHTS", "HGTS",
    "PARK", "ACRES", "LOT", "LOTS", "PT", "TRACT", "UNIT", "BLK", "BLOCK", "SEC", "CONTRACT",
}  # fmt: skip


_IN_FORM = {
    "LLC", "LLC.", "INC", "INC.", "CORP", "CORP.", "LP", "LLP", "LTD", "LTD.",
}  # fmt: skip
_IN_SMALL = {
    "a", "and", "as", "by", "c/o", "de", "del", "des", "di", "du", "et", "al", "etal",
    "for", "in", "la", "le", "of", "or", "the", "u/w", "van", "von", "ux",
}  # fmt: skip
_IN_AFTER_NAME = re.compile(
    r"\s+(?:adj(?:acent)?\.? to|(?:husband|wife) (?:and|&) (?:husband|wife)|h/w|an? indiana corp"
    r"|jt[ /](?:tn|tnts|cm)|jt w/|tn/|tn cm|eq sh)",
    re.I,
)
# Printed in every notice: a file whose text breaks or garbles it breaks names too.
_IN_INTACT = "Certificate of Existence or Foreign Registration Statement"


def _in_owner(text: str) -> str | None:
    """The owner at the start of 'OWNER property', or None when nothing printed marks where
    the name ends. The name runs to the first house number, lot or acreage figure or legal
    word ('PT', 'LOT', 'NW'); when a street or plat word stands before that mark ('Kopp, Ryan
    & Jennifer Wolf Creek Rd Brookville'), part of the address would be read as the name. A
    name also ends at its entity form ('LLC', unless '&' follows) and at 'adj to'."""
    after = _IN_AFTER_NAME.search(text)
    if after:
        text = f"{text[: after.start()]} 0"  # 0: a mark where the name ends
    words = text.split()
    for i, w in enumerate(words):
        bare = w.strip(",;()").upper()
        if i and bare in _IN_FORM and words[i + 1 : i + 2] not in (["&"], ["and"], ["AND"]):
            words[i + 1 :] = ["0"]
        if bare in _IN_STREET and i:
            return None
        if (w[0].isdigit() and "%" not in w) or (i >= 2 and bare in _IN_LEGAL):
            name = words[:i]
            if any(any(c.isdigit() for c in n) or n.startswith(("*", "(")) for n in name):
                return None
            if any(n[0].islower() and n.strip(",.") not in _IN_SMALL for n in name):
                return None  # 'Test owner, Bob': the file breaks words
            if len(name) > 2 and len(name[-2]) == 1 and name[-1] in ("N", "S", "E", "W"):
                name.pop()  # 'Testowner, Bob E W 14th St': an initial, then the street's W
            return " ".join(name).rstrip(" ,;&") if len(name) >= 2 else None
    return None


def in_tax_sale(content: bytes) -> list[dict[str, Any]]:
    """One dict per property of an Indiana 'Notice of Real Property Tax Sale' (IC 6-1.1-24-3),
    the one form the county auditors print (PDF or web page): sale_no (county, year, number:
    '272600012'), parcel as printed, state_parcel (only the 18-digit state form), amount (what
    must be paid), owner (None when the text does not show where the name ends, or when the
    file's text breaks words: see _IN_INTACT), description
    (all that is printed after the amount: owner, legal description, property address),
    prop_zip, together (the sentence naming parcels sold as one) and listed_on (the notice's
    'Dated:'). A notice whose items fall short of its own 'Total Properties' by more than 5
    percent raises: a file read in part is not a shorter list."""
    if content[:5] == b"%PDF-":
        with pdf_engine("pdfminer"):  # most counties' files: the built-in reader sees no text
            raw = " ".join(t.text.strip() for t in page_texts(content))
    else:
        page = re.sub(rb"(?is)<(script|style)\b.*?</\1>|<[^>]+>", b" ", content)
        raw = html.unescape(page.decode("utf-8", "replace"))
    text = re.sub(r"(?<=[0-9]-) (?=[0-9])", "", re.sub(r"\s+", " ", raw))  # a number cut at '-'
    dated = re.search(r"\bDated: ?([0-9]{1,2}/[0-9]{1,2}/[0-9]{4})", text)
    total = re.search(r"\bTotal Properties: ?([0-9]+)", text)
    intact = _IN_INTACT in text
    hits = list(_IN_ITEM.finditer(text))
    out: dict[str, dict[str, Any]] = {}
    for m, nxt in itertools.zip_longest(hits, hits[1:]):
        body = text[m.end() : nxt.start() if nxt else len(text)]
        body = re.split(r"\bTotal Properties:|\bI hereby certify\b", body)[0].strip()
        together = _IN_TOGETHER.search(body)
        desc = body[: together.start()].strip() if together else body
        zip5 = _IN_ZIP.search(desc)
        out[m[1]] = {
            "sale_no": m[1],
            "parcel": m[2],
            "state_parcel": m[2] if _IN_STATE_PIN.match(m[2]) else None,
            "amount": m[3],
            "owner": _in_owner(desc) if intact else None,
            "description": desc or None,
            "prop_zip": zip5[1] if zip5 else None,
            "together": together[0].strip() if together else None,
            "listed_on": first_date(dated[1]) if dated else None,
        }
    if total and len(out) < 0.95 * int(total[1]):
        raise ValueError(f"notice lists {total[1]} properties, {len(out)} read")
    return list(out.values())


_KS_ROW = re.compile(
    r"(?:^|(?<=\.[0-9]{2})) ?(.+?) ((?:[A-Z]{2}[0-9]{3,6}(?:[A-Z][0-9]?)? )+)"
    r"(.*?) ?\$?([0-9][0-9,]*\.[0-9]{2})(?= |$)"
)


def ks_tax_notice(content: bytes) -> list[dict[str, Any]]:
    """The county treasurer's list 'bid off to the county' (K.S.A. 79-2303) posted as text: after
    the treasurer's signature, each owner, the county's parcel numbers ('YC4109 YC4110'), a
    short legal description and the amount, up to 'Grand Totals'. One dict per amount: owner,
    care_of, parcels, legal, amount and listed_on (the 'record as of' date)."""
    page = re.sub(rb"(?is)<(script|style)\b.*?</\1>", b" ", content)
    text = html.unescape(re.sub(r"<[^>]+>", " ", page.decode("utf-8", "replace")))
    text = " ".join(text.replace("\u2011", "-").split())
    listed = re.search(r"RECORD AS OF ([A-Z]+ [0-9]{1,2}, [0-9]{4})", text, re.I)
    body = re.search(r".*COUNTY TREASURER (.+?) Grand Totals?:", text)
    out = []
    for m in _KS_ROW.finditer(body[1] if body else ""):
        owner, _, care_of = m[1].partition(" C/O ")
        out.append(
            {
                "owner": owner.strip(),
                "care_of": care_of.strip() or None,
                "parcels": m[2].strip(),
                "legal": m[3].strip() or None,
                "amount": m[4],
                "listed_on": first_date(listed[1].title()) if listed else None,
            }
        )
    return out


# --- ks_tax_petition (Kansas tax foreclosure petitions and sale notices) ------------------------

_KS_PARCEL = re.compile(r"^Parcel (?:No|Number) ?[.:]* ?([0-9]+)$", re.I)
_KS_LABELS = {
    "tax_id": r"(?:Tax ID(?: ?(?:No\b|Number|#))?|Tract No\b) ?[.:]*",
    "legal": r"Legal Description ?:",
    "location": r"Approximate (?:Location|Address) ?:",
    "years": r"(?:Delinquent Years|Years Delinquent) ?:",
    "amount": r"(?:Redemption|Delinquent) (?:Amount|Costs?) ?:",
    "owner": r"(?:Current )?Owners?(?:\(s\))?(?: of Record)? ?:",
}
_KS_LABEL = re.compile("|".join(f"(?P<{k}>{v})" for k, v in _KS_LABELS.items()), re.I)
# The exhibit's heading, which every page repeats, wherever the page breaks; and the next exhibit's.
_KS_HEAD = re.compile(r"^EXH?IBIT\b", re.I)
_KS_NOTE = re.compile(
    r"^\(?(?:The |All )?(?:Redemption )?(?:Amounts|Totals|Costs) (?:shown|listed|are)"
    r"|^\(?Parcels not",
    re.I,
)
_KS_NOTE_END = re.compile(r"(?:owed|due|amounts?|office)[.)]*$", re.I)
_KS_ASIDE = re.compile(r"^The United States of America may|^Tax ID No\. containing", re.I)
_KS_PLACE = re.compile(r"^(?P<line1>.+?), ?(?P<city>[A-Za-z. ]+), KS(?: (?P<zip>[0-9]{5}))?$", re.I)
_KS_CAMA = re.compile(
    r"^([0-9]{3})([0-9]{2})([0-9])([0-9]{2})([0-9]{2})([0-9]{3})([0-9]{2})([0-9])$"
)


def ks_tax_petition(content: bytes) -> list[dict[str, Any]]:
    """Exhibit A of a Kansas tax foreclosure petition or notice of judicial sale (K.S.A.
    79-2801 ff.), the one form of the law firm that files them for many counties. One dict per
    parcel still owing: case_no, parcel_no (its number in the case), tax_id as printed,
    state_parcel (the state's 16-digit parcel number, only where tax_id is one, written as the
    county's own parcel layer writes it), legal, location with line1, city and zip, years, amount
    (to redeem, estimated at filing), owner, care_of and listed_on (the clerk's filing stamp). A
    parcel marked REDEEMED or DROPPED prints no amount and is left out; one whose amount
    cannot be read raises, so a shorter list is never taken for a paid one."""
    with pdf_engine("pdfminer"):  # reads every county's fonts and page order
        lines = flow_text(content).split("\n")
    text = "\n".join(lines)
    case = re.search(r"CASE NUMBER: ?(\S+)", text)
    filed = re.search(r"\b(20[0-9]{2}) ([A-Z][a-z]{2}) ([0-9]{1,2}) [AP]M [0-9]", text)
    listed = None
    if filed:
        stamp = datetime.strptime(" ".join(filed.groups()), "%Y %b %d").replace(tzinfo=UTC)
        listed = stamp.date().isoformat()
    out: list[dict[str, Any]] = []
    row: dict[str, str] | None = None
    field: str | None = None
    note = False
    for line in itertools.chain(
        itertools.dropwhile(lambda x: not _KS_HEAD.match(x), lines), ["Parcel No. 0"]
    ):
        parcel = _KS_PARCEL.match(line)
        if parcel:
            note = False
            if row and (row.get("legal") or row.get("amount")):
                out.append(_ks_parcel(row, case[1] if case else None, listed))
            row, field = {"parcel_no": parcel[1]}, None
            continue
        if note or _KS_NOTE.match(line):  # the page's note, one to three lines long
            note = not _KS_NOTE_END.search(line)
            continue
        if _KS_ASIDE.match(line):
            field = None
        if row is None or (field is None and not _KS_LABEL.search(line)) or _KS_HEAD.match(line):
            continue
        marks = list(_KS_LABEL.finditer(line))
        if field and (marks[0].start() if marks else len(line)):
            row[field] = f"{row[field]} {line[: marks[0].start()] if marks else line}".strip()
        for m, nxt in itertools.zip_longest(marks, marks[1:]):
            field = str(m.lastgroup)
            row[field] = line[m.end() : nxt.start() if nxt else len(line)].strip()
    return out


def _ks_parcel(row: dict[str, str], case_no: str | None, listed: str | None) -> dict[str, Any]:
    amount = re.match(r"\$? ?([0-9][0-9,]*(?:\.[0-9]{1,2})?)\b", row.get("amount", ""))
    if not amount:
        raise ValueError(f"parcel {row['parcel_no']}: no amount in {row.get('amount')!r}")
    tax_id = row.get("tax_id", "")
    digits = re.sub(r"[-.]", "", tax_id)
    digits = digits[:16] if re.fullmatch(r"[0-9]{18}", digits) else digits  # HP: '...-0-01'
    cama = _KS_CAMA.match(digits)
    pin = digits if cama else None
    if cama and (case_no or "").startswith("CR"):  # Crawford's layer: '019-204-19-0-40-45-004.00-0'
        pin = "019-{}-{}-{}-{}-{}-{}.{}-{}".format(*cama.groups())
    place = _KS_PLACE.match(row.get("location", ""))
    owner, _, care_of = re.sub(
        r",? ?(?:\bC/O |%) ?", "\t", row.get("owner", ""), flags=re.I
    ).partition("\t")
    return {
        "case_no": case_no,
        "parcel_no": row["parcel_no"],
        "tax_id": tax_id or None,
        "state_parcel": pin,
        "legal": row.get("legal") or None,
        "location": row.get("location") or None,
        "line1": place["line1"] if place else None,
        "city": place["city"].strip() if place else None,
        "zip": place["zip"] if place else None,
        "years": row.get("years", "").rstrip(" ;") or None,
        "amount": amount[1],
        "owner": owner.strip(" ,") or None,
        "care_of": care_of.strip() or None,
        "listed_on": listed,
    }


class _Rows(HTMLParser):
    """Every <tr> of the page as its <td> texts (a <br> or a block tag is a space) and the
    texts of the <b> elements and links in it."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[tuple[list[str], list[str]]] = []
        self._cells: list[str] = []
        self._bold: list[str] = []
        self._in_cell = False
        self._in_bold = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self._cells, self._bold, self._in_cell = [], [], False
        elif tag == "td":
            self._cells.append("")
            self._in_cell = True
        elif tag == "b" and self._in_cell:
            self._bold.append("")
            self._in_bold = True
        elif tag in BLOCK_TAGS and self._in_cell:
            self._cells[-1] += " "

    def handle_endtag(self, tag: str) -> None:
        if tag == "tr" and self._cells:
            self.rows.append(([_clean(c) for c in self._cells], [_clean(b) for b in self._bold]))
            self._cells, self._bold = [], []
        elif tag == "td":
            self._in_cell = False
        elif tag == "b":
            self._in_bold = False

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cells[-1] += data
            if self._in_bold:
                self._bold[-1] += data


def _rows(content: bytes) -> _Rows:
    p = _Rows()
    p.feed(content.decode("utf-8", errors="replace"))
    p.close()
    return p


YS_CONTROL = re.compile(r"^[0-9]{8}[a-z]?$")
YS_CASE = re.compile(r"^[A-Z]{2} ?[0-9]{2} ?[0-9]+$")
YS_TAX_CODE = re.compile(r"\bTax Code #\s*([0-9A-Z]+)")
YS_BID = re.compile(r"Opening Bid:?\s*\$\s*([0-9][0-9,]*(?:\.[0-9]{2})?)", re.IGNORECASE)
YS_STATUS = re.compile(r"\s*[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}.*$")


def yellowstone_sales(content: bytes) -> list[dict[str, Any]]:
    """One dict per control number (the sheriff's), read from its latest sale date; the page keeps
    the earlier rows of a postponed sale: earlier_dates (theirs, ISO, ', '-joined), status (as
    printed before the date: 'Sale Completed', 'Cancelled', or None), outcome (the status, with
    'postponed' when the notes say the sale was postponed), sale_date (ISO), address,
    case_number (None for an abandoned mobile home, which has none), kind ('REAL PROPERTY' or
    'PERSONAL PROPERTY', the one named first in the notes), tax_code (a mobile home's),
    opening_bid and notes (the whole cell)."""
    found: dict[str, list[dict[str, Any]]] = {}
    for cells, bold in _rows(content).rows:
        if len(cells) != 4 or not YS_CONTROL.match(cells[1]):
            continue
        when, control, address, notes = cells
        status = YS_STATUS.sub("", when).strip() or None
        kinds = re.findall(r"\b(?:REAL|PERSONAL) PROPERTY\b", notes)
        case = next((b for b in bold if YS_CASE.match(b)), None)
        tax, bid = YS_TAX_CODE.search(notes), YS_BID.search(notes)
        moved = re.search(r"\bPOSTPONED\b", notes)
        found.setdefault(control, []).append({
                    "control_number": control, "status": status,
                    "outcome": _clean(f"{status or ''} {'postponed' if moved else ''}") or None,
                    "sale_date": first_date(when), "address": address or None,
                    "case_number": case, "kind": kinds[0] if kinds else None,
                    "tax_code": tax.group(1) if tax else None,
                    "opening_bid": bid.group(1) if bid else None, "notes": notes})  # fmt: skip
    out: list[dict[str, Any]] = []
    for sales in found.values():
        sales.sort(key=lambda r: r["sale_date"] or "", reverse=True)
        earlier = [r["sale_date"] for r in sales[1:] if r["sale_date"]]
        out.append({**sales[0], "earlier_dates": ", ".join(earlier) or None})
    return out


def yellowstone_delinquent(content: bytes) -> list[dict[str, Any]]:
    """One dict per tax code and tax year: tax_code, tax_year, owner, first_half, second_half,
    total_due (the year's lines added: a code can have two lines in a year, whose difference
    the list does not explain), lines (how many) and as_of (ISO, 'Current as of')."""
    year: str | None = None
    listed: str | None = None
    found: dict[tuple[str, str], dict[str, Any]] = {}
    for cells, _bold in _rows(content).rows:
        if len(cells) == 1:
            title = re.search(r"Tax Year - ([0-9]{4})", cells[0])
            year = title.group(1) if title else year
            if "Current as of" in cells[0]:
                listed = first_date(cells[0].split("Current as of", 1)[1])
            continue
        if len(cells) != 5 or year is None or not re.match(r"^[A-Z]?[0-9]+[A-Z]*$", cells[0]):
            continue
        halves = [Decimal(c.replace(",", "") or "0") for c in cells[2:]]
        row = found.setdefault((cells[0], year), {
            "tax_code": cells[0], "tax_year": year, "owner": cells[1] or None,
            "first_half": Decimal(0), "second_half": Decimal(0), "total_due": Decimal(0),
            "lines": 0, "as_of": listed})  # fmt: skip
        for key, value in zip(("first_half", "second_half", "total_due"), halves, strict=True):
            row[key] += value
        row["lines"] += 1
    return [{k: f"{v:.2f}" if isinstance(v, Decimal) else str(v) if k == "lines" else v
             for k, v in row.items()} for row in found.values()]  # fmt: skip


def rightful_owner(content: bytes) -> list[dict[str, Any]]:
    """Delaware Superior Court 'Project Rightful Owner' (courts.delaware.gov): sheriff's sale
    money held for former owners, one table row each: last and first name (or one business name
    across both columns), sale property, court-held amount, sale date, case number."""
    out: list[dict[str, Any]] = []
    for body in re.findall(r"<tr[^>]*>(.*?)</tr>", content.decode("utf-8", "replace"), re.S):
        cells = re.findall(r"<td([^>]*)>(.*?)</td>", body, re.S)
        text = [_clean(html.unescape(re.sub(r"<[^>]+>", " ", c))) for _, c in cells]
        if len(cells) == 5 and 'colspan="2"' in cells[0][0]:
            text.insert(1, "")  # a business name fills both name columns
        if len(text) != 6 or first_date(text[4]) is None:
            continue  # the header and the letter headings
        last, first, address, amount, sold, case = text
        out.append({"owner": f"{last}, {first}" if first else last, "case_number": case,
                    "sale_address": None if address in ("", "N/A") else address,
                    "held_amount": amount, "sale_date": first_date(sold)})  # fmt: skip
    return out


WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
CA_DEFAULT = re.compile(r"(\d+) (DEF\d+) (\d{3}-\d{3}-\d{3}-\d{3}) (\S.*?) \$? ?([\d,]+\.\d{2})")


def ca_default_docx(content: bytes) -> list[dict[str, Any]]:
    """One dict per parcel of a California 'Property Tax Default (Delinquent) List' in Word:
    item, default_number, apn, assessee, amount. A numbered line that does not read whole stops
    the load: it would be a parcel left out."""
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        root = ElementTree.fromstring(z.read("word/document.xml"))  # noqa: S314
    out: list[dict[str, Any]] = []
    for par in root.iter(f"{WORD}p"):
        text = _clean("".join(
            " " if el.tag == f"{WORD}tab" else el.text or ""
            for el in par.iter() if el.tag in (f"{WORD}t", f"{WORD}tab")
        ))  # fmt: skip
        if m := CA_DEFAULT.fullmatch(text):
            keys = ("item", "default_number", "apn", "assessee", "amount")
            out.append(dict(zip(keys, m.groups(), strict=True)))
        elif re.search(r"\bDEF\d{6}", text):
            raise ValueError(f"unread line of the default list after item {len(out)}")
    return out


_NOT_NAMED = re.compile(
    r"(?i)^(?:(?:the )?unknown (?:spouse|heirs|tenant|part)|(?:et|at)\.? ?al"
    r"|[a-z]+ (?:spouse of|tenants?)\b)"  # 'UNKOWN TENANT #1'
)
_SUFFIX = re.compile(r"(?i)^(?:jr|sr|ii|iii|iv|llc|l\.l\.c|inc|corp|lp|ltd|deceased|trustees?)\b")


def _sale_defendants(text: str, sep: str) -> str | None:
    """The defendants a sale list names, joined with ' | ': no 'et al.', unknown spouse, heirs
    or tenant, and no alias after A/K/A. A dead owner's estate gives 'Estate of NAME'."""
    out: list[str] = []
    for part in re.split(sep, _clean(text)):
        estate = re.search(r"(?i)\bestate of ([^,;]+)", part)
        name = f"Estate of {estate.group(1)}" if estate else part
        name = re.split(r"(?i),? \b(?:[afn]/k/a|et\.? al|at\.? al)\b", name)[0].strip(" ,.;")
        if out and _SUFFIX.match(name):
            out[-1] += f", {name}"
        elif name and not _NOT_NAMED.match(name) and name not in out:
            out.append(name)
    for k, name in enumerate(out[:-1]):  # 'JOHN & MARY DOE': the surname is printed once
        if " " not in name and " " in out[k + 1]:
            out[k] = f"{name} {out[k + 1].split()[-1]}"
    return " | ".join(out) or None


def taylor_foreclosures(content: bytes) -> list[dict[str, Any]]:
    """Taylor County FL Clerk's active foreclosure sales: one card per case of label and value
    (Status, Sale Date, Case Number, Judgement Amount, Parties, Address)."""
    out: list[dict[str, Any]] = []
    for card in re.split(
        r"(?i)<label[^>]*>\s*Status\s*</label>", content.decode("utf-8", "replace")
    )[1:]:
        pairs = re.findall(
            r"(?is)<label[^>]*>(.*?)</label>\s*<(strong|a)\b[^>]*>(.*?)</\2>", card)  # fmt: skip
        cell = {_cell(k).lower(): _cell(v) for k, _, v in pairs}
        status = re.match(r"(?is)\s*<strong[^>]*>(.*?)</strong>", card)
        if re.fullmatch(r"[0-9]{2}-[0-9]+ C[AC]", cell.get("case number", "")):
            address = cell.get("address")
            out.append({
                "case_no": cell["case number"],
                "status": _cell(status.group(1)) if status else None,
                "sale_date": first_date(cell.get("sale date")),
                "judgment": cell.get("judgement amount") or None,
                "defendants": _sale_defendants(cell.get("parties", ""), r";"),
                "address": address or None,
            })  # fmt: skip
    return out


def _page_lines(content: bytes) -> list[str]:
    """A page's visible text, one line per text run, without its scripts and styles."""
    page = content.decode("utf-8", "replace")
    page = re.sub(r"(?is)<(script|style)\b.*?</\1>", "", page)
    lines = (_clean(x.replace("\u200b", "")) for x in _text_lines(page))
    return [line for line in lines if line]


def calhoun_foreclosures(content: bytes) -> list[dict[str, Any]]:
    """Calhoun and Dixie County FL Clerks' foreclosure sales: status, sale_date, case_no,
    judgment, address and parcel_id of each card, and from 'PLAINTIFF VS DEFENDANT; ...'
    (Dixie) plaintiff and defendants."""
    labels = {"Status": "status", "Sale Date": "sale_date", "Case Number": "case_no",
              "Judgement Amount": "judgment", "Address": "address",
              "Parcel ID": "parcel_id", "Parties": "parties"}  # fmt: skip
    out: list[dict[str, Any]] = []
    lines = _page_lines(content)
    for label, value in itertools.pairwise(lines):
        if label == "Status":
            out.append({})
        if label in labels and out and value not in labels:
            out[-1].setdefault(labels[label], value)
    rows = [r for r in out if r.get("case_no")]
    for r in rows:
        r["sale_date"] = first_date(r.get("sale_date"))
        sides = re.split(r"(?i)\s+vs?\.?\s+", r.pop("parties", ""), maxsplit=1)
        if len(sides) == 2:
            r["plaintiff"], r["defendants"] = sides[0], _sale_defendants(sides[1], ";")
    return rows


def holmes_foreclosures(content: bytes) -> list[dict[str, Any]]:
    """Holmes County FL Clerk's foreclosure sales: 'CASE - PLAINTIFF v. DEFENDANT; ...', then
    a sale date, final judgment, parcel id and address, the last two often blank."""
    labels = {"SALE DATE": "sale_date", "FINAL JUDGMENT AMOUNT": "judgment",
              "PARCEL ID": "parcel_id", "PROPERTY ADDRESS": "address"}  # fmt: skip
    out: list[dict[str, Any]] = []
    field = None
    for line in _page_lines(content):
        case = re.match(r"([0-9]{2}-[0-9]+ C[AC])\s*[\u2013-]\s*(.+?)\s+vs?\.\s+(.+)$", line)
        label = re.match(r"([A-Z ]+):\s*(.*)$", line)
        if case:
            out.append({"case_no": case[1], "plaintiff": case[2],
                        "defendants": _sale_defendants(
                            re.split(r"(?i),? and all other persons", case[3])[0],
                            r";|, (?:and )?(?=[\w.]+ [\w.]+)")})  # fmt: skip
            field = None
        elif label and label[1] in labels and out:
            field = labels[label[1]]
            if label[2]:
                out[-1][field] = label[2]
        elif field and out:
            wanted = r"[0-9]" if field != "judgment" else r"\$"
            if field == "sale_date" or re.match(wanted, line):
                out[-1].setdefault(field, line)
            field = None
    return [{**r, "sale_date": first_date(r.get("sale_date"))} for r in out]


def holmes_tax_deeds(content: bytes) -> list[dict[str, Any]]:
    """Holmes County FL Clerk's coming tax deed sales: case ('TD 2024-378'), name (usually a
    surname alone, not said whose), parcel_id, opening_bid (None while 'COMING SOON') and
    sale_date. A sale date before the page's own update date is a misprint and left out."""
    text = "\n".join(_page_lines(content))
    updated = first_date((re.search(r"(?i)updated:?\s*([0-9/]+)", text) or ["", ""])[1]) or ""
    out: list[dict[str, Any]] = []
    for m in re.finditer(
        r"TD ?([0-9]{4}-[0-9]+) (.+)\nPARCEL ID:\s*([0-9][0-9A-Z.-]+)\nOPENING BID: ?\$(.*)\n"
        r"SALE DATE: ?([0-9/]+)", text):  # fmt: skip
        day = first_date(m[5]) or ""
        out.append({
            "case_no": f"TD {m[1]}",
            "name": _clean(m[2]),
            "parcel_id": m[3],
            "opening_bid": m[4].strip() if m[4].strip()[:1].isdigit() else None,
            "sale_date": day if day >= updated else None,
        })  # fmt: skip
    return out


def robeson_auctions(content: bytes) -> list[dict[str, Any]]:
    """Robeson County NC's tax foreclosure auctions: parcel, file_no, owner, opening_bid,
    assessed and the auction's date. 'Heirs of NAME' is a dead owner: 'Estate of NAME'."""
    text = " ".join(_page_lines(content))
    day = re.search(r"([A-Z][a-z]+ [0-9]{1,2}, [0-9]{4}) [0-9]{1,2}:[0-9]{2} a\.m\.", text)
    out: list[dict[str, Any]] = []
    for block in re.split(r"Parcel #\s*(?=[0-9])", text)[1:]:
        m = re.match(r"([0-9A-Z]+) File #\s*(\S+)\s*[\u2013-]\s*(.+?) Opening Bid: \$([0-9,.]+)",
                     block)  # fmt: skip
        if not m:
            continue
        value = re.search(r"Assessed Value: \$([0-9,.]+)", block)
        out.append({
            "parcel": m[1],
            "file_no": m[2],
            "owner": _sale_defendants(re.sub(r"(?i)^heirs of ", "Estate of ", m[3]), ";"),
            "opening_bid": m[4],
            "assessed": value[1] if value else None,
            "sale_date": first_date(day[1]) if day else None,
        })  # fmt: skip
    return out


def suwannee_foreclosures(content: bytes) -> list[dict[str, Any]]:
    """Suwannee County FL Clerk's foreclosure sale list, a Word file with one table: case
    number, sale date, defendant(s)."""
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        body = z.read("word/document.xml").decode("utf-8")
    out: list[dict[str, Any]] = []
    for row in re.findall(r"(?s)<w:tr[ >].*?</w:tr>", body):
        cells = [
            _clean(html.unescape(" ".join("".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", p))
                                          for p in re.findall(r"(?s)<w:p[ >].*?</w:p>", c))))
            for c in re.findall(r"(?s)<w:tc>.*?</w:tc>", row)
        ]  # fmt: skip
        if len(cells) == 3 and re.fullmatch(r"[0-9]{4}-C[AC]-[0-9]+", cells[0]):
            names = _sale_defendants(cells[2], r"[,;] ?| (?:&|and) ")
            out.append(
                {"case_no": cells[0], "sale_date": first_date(cells[1]), "defendants": names}
            )
    return out


FIRST_SALE = "2016-12-11"  # the project's data window


def _catawba_table(content: bytes) -> Iterator[dict[str, str]]:
    """Catawba County NC's open-data parcel file (CATCO_Parcels.csv, ';' between fields)."""
    text = content.decode("utf-8-sig", "replace")
    for row in csv.DictReader(io.StringIO(text), delimiter=";"):
        yield {k: (v or "").strip() for k, v in row.items() if k}


def catawba_parcels(content: bytes) -> list[dict[str, Any]]:
    """The county's account number (lrk) and PIN of each parcel; an account with two PINs ties
    none."""
    pins: dict[str, set[str]] = {}
    for r in _catawba_table(content):
        if r["lrk"] and r["PIN"]:
            pins.setdefault(r["lrk"], set()).add(r["PIN"])
    return [{"account": k, "pin": next(iter(v))} for k, v in pins.items() if len(v) == 1]


def catawba_last_sales(content: bytes) -> list[dict[str, Any]]:
    """Each parcel's last sale since the data window opened: pin, sale_date, price and, only
    when the parcel's deed has the sale's date, the deed's book and page (a later deed without
    a sale, a gift or a correction, is another instrument)."""
    out: list[dict[str, Any]] = []
    for r in _catawba_table(content):
        if r["PIN"] and r["sale_date"] >= FIRST_SALE:
            same = r["sale_date"] == r["deed_date"]
            out.append({
                "pin": r["PIN"],
                "sale_date": r["sale_date"],
                "price": r["sale_amoun"] or None,
                "book": (r["deed_bk"] or None) if same else None,
                "page": (r["deed_pg"] or None) if same else None,
            })  # fmt: skip
    return out


def catawba_delinquent(content: bytes) -> list[dict[str, Any]]:
    """Catawba County NC's advertised tax liens: owner, account, amount on each line."""
    out: list[dict[str, Any]] = []
    for _, spans in pdf_lines(content):
        cells = [_clean(s.text) for s in spans]
        if len(cells) == 3 and cells[1].isdigit() and re.fullmatch(r"[0-9.]+", cells[2]):
            out.append({"owner": cells[0], "account": cells[1], "amount": cells[2]})
    return out


_DAVIDSON_COLUMN = 365.0  # the page's second column is the first, this much to the right
_DAVIDSON_PARCEL = re.compile(r"[0-9]{5}[0-9A-Z]{4}[0-9]{4}[A-Z]?")


def davidson_parcel(text: str) -> str | None:
    """A Davidson County NC parcel number as the state roll's altparno prints it: 13 digits or
    letters and an optional last letter. A number the county's spreadsheet cut to 12 digits
    gets its leading zero back; one turned into '1.13E+12' is lost."""
    number = text.strip().upper()
    if re.fullmatch(r"[0-9]{12}", number):
        number = "0" + number
    return number if _DAVIDSON_PARCEL.fullmatch(number) else None


def davidson_tax_liens(content: bytes) -> list[dict[str, Any]]:
    """Davidson County NC's advertised tax liens, printed in two columns: account, owner,
    legal description, acreage code, parcel number, amount."""
    out: list[dict[str, Any]] = []
    for _, spans in pdf_lines(content):
        for shift in (0.0, _DAVIDSON_COLUMN):
            cell: dict[str, str] = {}
            for s in spans:
                x = s.x - shift
                if not 30 <= x < 30 + _DAVIDSON_COLUMN:
                    continue
                name = next(n for n, end in (("account", 60), ("owner", 150), ("legal", 275),
                                             ("acres", 295), ("parcel_no", 362), ("amount", 999))
                            if x < end)  # fmt: skip
                cell[name] = _clean(f"{cell.get(name, '')} {s.text}")
            if (cell.get("account", "").isdigit() and cell.get("parcel_no")
                    and re.fullmatch(r"\$[0-9,]+\.[0-9]{2}", cell.get("amount", ""))):  # fmt: skip
                out.append({**cell, "parcel": davidson_parcel(cell["parcel_no"])})
    return out


def davidson_foreclosures(content: bytes) -> list[dict[str, Any]]:
    """Davidson County NC's tax foreclosure slides, one parcel a page: address, parcel_no,
    parcel, tax_value, and opening_bid and sale_date where the county runs the sale itself."""
    pages: dict[int, list[str]] = {}
    for page, spans in pdf_lines(content):
        line = _clean("".join(s.text for s in spans).replace("\uf097", " "))
        pages.setdefault(page, []).append(line)
    out: list[dict[str, Any]] = []
    for lines in pages.values():
        text = " ".join(lines)
        tax_id = re.search(r"Tax Id\s*([0-9][0-9A-Za-z]+)", text)
        if not tax_id:
            continue
        value = re.search(r"Tax\s*Value.*?\$\s*([0-9,]+(?:\.[0-9]{2})?)", text)
        bid = re.search(r"Open(?:ing)?\s*Bid\s*\$\s*([0-9,]+(?:\.[0-9]{2})?)", text)
        sale = re.search(r"Sale\s*Date\s*(.*)$", text)
        out.append({
            "address": lines[0],
            "parcel_no": tax_id.group(1).upper(),
            "parcel": davidson_parcel(tax_id.group(1)),
            "tax_value": value.group(1) if value else None,
            "opening_bid": bid.group(1) if bid else None,
            "sale_date": first_date(sale.group(1)) if sale else None,
        })  # fmt: skip
    return out


NEW_HANOVER_COLUMNS = (
    "parcel_no", "district", "class", "land_use", "legal", "address", "city", "sale_date",
    "price", "book", "page", "instrument", "seller", "buyer",
)  # fmt: skip


def new_hanover_sales(content: bytes) -> list[dict[str, Any]]:
    """New Hanover County NC's yearly sales workbook, zipped. Most years have no title row; the
    2023 one names the columns (PARCEL ... SELLER, BUYER), the same fourteen in every year. A
    row with no deed book or page is dropped (its instrument cannot be told apart)."""
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        name = next(n for n in z.namelist() if n.lower().endswith(".xlsx"))
        book = CalamineWorkbook.from_filelike(io.BytesIO(z.read(name)))
    out: list[dict[str, Any]] = []
    for cells in book.get_sheet_by_index(0).to_python():
        if len(cells) != len(NEW_HANOVER_COLUMNS):
            raise ValueError(f"New Hanover sales: {len(cells)} columns, not 14")
        text = [
            c.isoformat()[:10] if isinstance(c, date)
            else str(int(c)) if isinstance(c, float) and c.is_integer()
            else str(c).strip()
            for c in cells
        ]  # fmt: skip
        row = {k: v or None for k, v in zip(NEW_HANOVER_COLUMNS, text, strict=True)}
        if row["parcel_no"] != "PARCEL" and row["book"] and row["page"]:
            out.append(row)
    return out


_GASTON_LABELS = {
    "owner": "owner", "parcel": "parcel", "parcel number": "parcel",
    "physical address": "address", "sale date": "sale_date", "starting bid": "starting_bid",
    "starting bid amount": "starting_bid", "current bid": "current_bid",
    "file number": "file_no",
}  # fmt: skip


def gaston_tax_sales(content: bytes) -> list[dict[str, Any]]:
    """Gaston County NC's tax foreclosure sale pages: a block of 'Label: value' lines a
    property ('Owner:', 'Parcel:', 'Sale Date:', 'Current Bid:', 'File Number:'), then a line
    with how it ended ('Sale Closed-Property Sold', 'Settled- Property Redeemed'). One row per
    parcel ('185759 & 185760' is two; a sale of many lots lists them as '147701 - address').
    outcome: OPEN, SOLD, ENDED (settled, redeemed or cancelled before a sale), or UNSTATED
    (on the page of previous sales with no outcome printed)."""
    title = re.search(rb"(?is)<title>\s*(.{0,60})", content)
    open_state = "UNSTATED" if title and title[1].startswith(b"Previous") else "OPEN"
    text = re.sub(r"(?s)<(script|style)\b.*?</\1>", "", content.decode("utf-8", "replace"))
    text = re.sub(r"(?i)<(?:br|/?p|/?div|/?li|/?h\d|/?ul|/?ol|/?tr|/?td)\b[^>]*>", "\n", text)
    text = html.unescape(re.sub(r"<[^>]+>", "", text)).replace("\xa0", " ")
    text = re.sub(r"[\u200b\ufeff]", "", text)
    out: list[dict[str, Any]] = []
    row: dict[str, Any] | None = None
    for line in (" ".join(ln.split()) for ln in text.split("\n")):
        label, colon, value = line.partition(":")
        name = _GASTON_LABELS.get(re.sub(r"\s*(?:#|\(.*?\))", "", label).strip().lower())
        if colon and name:
            if name == "owner":
                row = dict.fromkeys(_GASTON_LABELS.values())
                row["status"], row["lots"] = None, []
                out.append(row)
            if row is not None:
                row[name] = value.strip() or None
        elif row is not None and re.match(r"(?i)sale closed|settled|sale cancel", line):
            row["status"] = line
            row = None
        elif row is not None and (lot := re.match(r"(\d{6}) - \d", line)):
            row["lots"].append(lot[1])
    done: list[dict[str, Any]] = []
    for r in out:
        day = re.match(r"([A-Z][a-z]+ \d{1,2})(?:st|nd|rd|th)?,? (\d{4})", r["sale_date"] or "")
        when = datetime.strptime(f"{day[1]} {day[2]}", "%B %d %Y") if day else None  # noqa: DTZ007
        r["sale_day"] = when.date().isoformat() if when else None
        for f in ("starting_bid", "current_bid"):
            bid = re.match(r"\$\s*([\d,]+(?:\.\d\d)?)", r[f] or "")
            r[f] = bid[1].replace(",", "") if bid else None
        ended = (r["status"] or "").lower()
        if not ended and "cancel" in (r["sale_date"] or "").lower():
            ended = r["status"] = "Sale Cancelled"
        r["outcome"] = "SOLD" if "property sold" in ended else "ENDED" if ended else open_state
        lots = [*re.findall(r"\d{6}", r["parcel"] or ""), *r.pop("lots")]
        if len(set(lots)) > 1:  # one bid for all the lots, no lot's own
            r["starting_bid"] = r["current_bid"] = None
        for lot in dict.fromkeys(lots) or [None]:
            done.append({**r, "parcel": lot})
    return done


PARSERS: dict[str, Callable[[bytes], list[dict[str, Any]]]] = {
    "okcounties": okcounties,
    "county_sales": county_sales,
    "jcso_pdf": jcso_pdf,
    "clark_sales": clark_sales,
    "accordion": accordion,
    "wp_listings": wp_listings,
    "label_tables": label_tables,
    "rightful_owner": rightful_owner,
    "volusia_surplus": volusia_surplus,
    "countysuite_sales": countysuite_sales,
    "in_tax_sale": in_tax_sale,
    "ca_default_docx": ca_default_docx,
    "ks_tax_notice": ks_tax_notice,
    "ks_tax_petition": ks_tax_petition,
    "ky_dtax": ky_dtax,
    "ok_resale": resale_list,
    "ok_excess": excess_list,
    "okco_delinquent": okco_delinquent,
    "okco_excess": okco_excess,
    "okco_owned": okco_owned,
    "okco_personal": okco_personal,
    "jeffco_sales": jeffco_sales,
    "orange_trust": orange_trust,
    "trinity_resale": trinity_resale,
    "trustee_notice": trustee_notice,
    "tulsa_excess": tulsa_excess,
    "tulsa_owned": tulsa_owned,
    "hctax_sales": hctax_sales,
    "osage_sales": osage_sales,
    "payne_sales": payne_sales,
    "yellowstone_sales": yellowstone_sales,
    "yellowstone_delinquent": yellowstone_delinquent,
    "gulf_surplus": gulf_surplus,
    "edgecombe_foreclosures": edgecombe_foreclosures,
    "kania_foreclosures": kania_foreclosures,
    "harnett_sales": harnett_sales,
    "gaston_tax_sales": gaston_tax_sales,
    "calhoun_foreclosures": calhoun_foreclosures,
    "catawba_delinquent": catawba_delinquent,
    "holmes_foreclosures": holmes_foreclosures,
    "holmes_tax_deeds": holmes_tax_deeds,
    "robeson_auctions": robeson_auctions,
    "catawba_last_sales": catawba_last_sales,
    "catawba_parcels": catawba_parcels,
    "davidson_foreclosures": davidson_foreclosures,
    "davidson_tax_liens": davidson_tax_liens,
    "new_hanover_sales": new_hanover_sales,
    "suwannee_foreclosures": suwannee_foreclosures,
    "taylor_foreclosures": taylor_foreclosures,
    "harnett_delinquent": harnett_delinquent,
    "harnett_pins": harnett_pins,
    "putnam_lands": putnam_lands,
    "charleston_master": charleston_master,
    "horry_master": horry_master,
}
