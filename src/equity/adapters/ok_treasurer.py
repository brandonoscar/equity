"""Oklahoma county treasurers' June resale documents, as rows for the lien config `api: listing`
(equity.adapters.liens). Most of the 77 treasurers post them on one platform
(oktaxrolls.com/county/<Name>), each as its own PDF, Word or text file, in a handful of report
layouts. Two pure functions of the file's bytes, one dict of text fields per property:

  resale_list(content)   property set for the June resale (68 O.S. 3125-3129): taxes unpaid for
                         three years, sold by the treasurer on the second Monday of June.
                         parcel, tax_id, owner, legal, situs, amount (tax, penalty and costs
                         due), list_date
  excess_list(content)   money left over from the resale, held a year for the former owner of
                         record (68 O.S. 3131): parcel, tax_id, owner, legal, situs, excess,
                         winning_bid, claimed (what the list prints in its claim columns),
                         list_date

list_date is the resale date the document prints (the first printed date that is a second
Monday of June), else its latest printed date, else blank: none is computed. lot_key is the tax
roll id, or the parcel id where the document prints no roll id. A document
whose layout is not one of those below gives no rows, as does a scan (no OCR is used). PDFs are
read with pdfminer, whose cells keep these reports' columns apart.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Callable, Iterator
from datetime import date
from typing import Any
from xml.etree import ElementTree

from equity.adapters.pdf_lists import pdf_lines
from equity.adapters.pdf_table import pdf_engine

Cell = tuple[float, str]
Line = list[Cell]
Row = dict[str, Any]

# Block and lot, or (Cimarron County) block alone: 0000-08-015-026-0-035-00, 0005-00-055-0-060-00
PARCEL = r"[0-9A-Z]{4}-[0-9A-Z]{2}-[0-9A-Z]{3}-(?:[0-9A-Z]{3}-)?[0-9A-Z]-[0-9A-Z]{3}-[0-9A-Z]{2}"
MONEY = r"[0-9][0-9,]*\.[0-9]{1,2}"
IS_PARCEL = re.compile(PARCEL)
IS_MONEY = re.compile(rf"\$?\s*({MONEY})")
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august",
          "september", "october", "november", "december")  # fmt: skip
PRINTED_DATE = re.compile(
    r"(?<![0-9/])([0-9]{1,2})/([0-9]{1,2})/([0-9]{4}|[0-9]{2})(?![0-9/])"
    rf"|({'|'.join(MONTHS)})\s+([0-9]{{1,2}})(?:st|nd|rd|th)?,?\s*([0-9]{{4}})",
    re.IGNORECASE,
)
DOCX = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _squeeze(text: str) -> str:
    return " ".join(text.split())


def _docx_lines(content: bytes) -> list[Line]:
    """A Word file's body: a table row is one line, its cells at x = 0, 100, 200...; any other
    paragraph is a line of one cell."""
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        body = ElementTree.fromstring(z.read("word/document.xml")).find(f"{DOCX}body")  # noqa: S314
    out: list[Line] = []

    def text(el: ElementTree.Element) -> str:
        return _squeeze(" ".join("".join(t.text or "" for t in p.iter(f"{DOCX}t"))
                                 for p in el.iter(f"{DOCX}p")))  # fmt: skip

    for block in body if body is not None else ():
        if block.tag == f"{DOCX}tbl":
            for tr in block.iter(f"{DOCX}tr"):
                cells = [text(tc) for tc in tr.findall(f"{DOCX}tc")]
                out.append([(100.0 * i, c) for i, c in enumerate(cells) if c])
        elif block.tag == f"{DOCX}p":
            t = _squeeze("".join(x.text or "" for x in block.iter(f"{DOCX}t")))
            out.append([(0.0, t)] if t else [])
    return [line for line in out if line]


def document_lines(content: bytes) -> list[Line]:
    """The document's printed lines, each its cells (x, text) left to right, blanks dropped."""
    if content[:4] == b"%PDF":
        with pdf_engine("pdfminer"):
            lines = [[(t.x, _squeeze(t.text)) for t in runs] for _, runs in pdf_lines(content)]
    elif content[:2] == b"PK":
        lines = _docx_lines(content)
    else:
        text = content.decode("utf-8", errors="replace")
        lines = [[(0.0, _squeeze(t))] for t in text.splitlines()]
    kept = [[(x, t) for x, t in line if t] for line in lines]
    return [line for line in kept if line]


def _join(line: Line) -> str:
    return " ".join(t for _, t in line)


def printed_dates(text: str) -> list[date]:
    """Every M/D/YY(YY) or 'Month D, YYYY' date in text, in print order."""
    out: list[date] = []
    for m in PRINTED_DATE.finditer(text):
        if m.group(1):
            mo, d, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        else:
            mo = MONTHS.index(m.group(4).lower()) + 1
            d, y = int(m.group(5)), int(m.group(6))
        try:
            out.append(date(y + 2000 if y < 100 else y, mo, d))
        except ValueError:
            continue
    return out


def _is_resale_day(d: date) -> bool:
    """The second Monday of June, the day the statute sets for the resale."""
    return d.month == 6 and d.weekday() == 0 and 8 <= d.day <= 14


def _stamp(lines: list[Line], rows: list[Row]) -> list[Row]:
    """rows with list_date and lot_key (see the module docstring)."""
    dates = printed_dates("\n".join(_join(line) for line in lines))
    day = next((d for d in dates if _is_resale_day(d)), max(dates) if dates else None)
    for r in rows:
        r["list_date"] = day.isoformat() if day else None
        r["lot_key"] = r["tax_id"] or r["parcel"]
    return rows


def _amount(text: str) -> str | None:
    m = IS_MONEY.search(text)
    return m.group(1).replace(",", "") if m else None


def _name(text: str) -> str:
    """An owner as printed, without the '...' a report ends a cut-off name with."""
    return _squeeze(text).removesuffix("...").strip()


def _blocks(lines: list[Line], starts: Callable[[Line], bool]) -> Iterator[list[Line]]:
    block: list[Line] = []
    for line in lines:
        if starts(line):
            if block:
                yield block
            block = [line]
        elif block:
            block.append(line)
    if block:
        yield block


# --- resale lists ------------------------------------------------------------------------------


def _held_table(lines: list[Line]) -> list[Row]:
    """'List of Property Held for Resale': one line per property under Property Description,
    Situs Address, Current Owner, Tax ID (, school district), Total Due."""
    head = next((ln for ln in lines if any("Current Owner" in t for _, t in ln)), None)
    if head is None:
        return []
    x_situs, x_owner, x_tid = (next((x for x, t in head if t.startswith(label)), 0.0)
                               for label in ("Situs", "Current Owner", "Tax"))  # fmt: skip
    starts = [0.0, x_situs - 2, x_owner - 2, x_tid - 12, x_tid + 12]
    rows: list[Row] = []
    for printed in lines:
        # A cell cut off with '...' runs into the next one: 'WOODS SUBD... 23494'.
        line: Line = []
        for x, t in printed:
            col = max(i for i, s in enumerate(starts) if x >= s)
            for k, part in enumerate(re.split(r"\s*\.\.\.\s*", t)):
                if part:
                    line.append((x if k == 0 else starts[min(col + k, 4)] + 12, part))
        if not line:
            continue
        tid = next((t for x, t in line if abs(x - x_tid) < 12 and re.fullmatch(r"[0-9]+", t)), "")
        due = _amount(line[-1][1]) if re.fullmatch(IS_MONEY.pattern, line[-1][1]) else None
        if not tid or due is None:
            continue
        legal = _squeeze(" ".join(t for x, t in line if x < x_situs - 2))
        situs = _squeeze(" ".join(t for x, t in line if x_situs - 2 <= x < x_owner - 2))
        owner = _squeeze(" ".join(t for x, t in line if x_owner - 2 <= x < x_tid - 12))
        parcel = IS_PARCEL.fullmatch(legal)
        rows.append({"parcel": legal if parcel else None, "tax_id": tid,
                     "owner": _name(owner), "legal": None if parcel else legal.removesuffix(" -"),
                     "situs": situs or None, "amount": due})  # fmt: skip
    return rows


def _property_list(lines: list[Line]) -> list[Row]:
    """'<year> Resale Property List': a block per property: bid and system numbers, the name,
    the legal description, the parcel id, a line per tax year, then the totals, the total due
    being the fourth."""

    def starts(line: Line) -> bool:
        head = _join(line)
        return re.match(r"[0-9]+ 20[0-9]{4,7}(?: [0-9]+)? \S", head) is not None and (
            not re.search(rf"\s{MONEY}$", head)
        )

    rows: list[Row] = []
    for block in _blocks(lines, starts):
        first = _join([c for c in block[0] if c[0] < 255])
        m = re.match(r"([0-9]+) (20[0-9]{4,7})(?: [0-9]+)? (.*)", first)
        text = "\n".join(_join(line) for line in block)
        parcel = IS_PARCEL.search(text)
        total = next((re.findall(MONEY, _join(ln)) for ln in block
                      if re.search(r"Total", _join(ln))), [])  # fmt: skip
        if not m or not parcel or len(total) < 4:
            continue
        legal = [t for ln in block for x, t in ln
                 if 255 <= x < 340 and not re.fullmatch(r"[0-9 ]+|R|REAL", t)
                 and not re.search(r"Total|\.[0-9]{2}$|^Page|^[0-9/]+ [0-9:]+", t)]  # fmt: skip
        rows.append({"parcel": parcel.group(0), "tax_id": m.group(1), "owner": _name(m.group(3)),
                     "legal": _squeeze(" ".join(legal)) or None, "situs": None,
                     "amount": total[3].replace(",", "")})  # fmt: skip
    return rows


def _labelled(lines: list[Line]) -> list[Row]:
    """'Parcel ID: ... / name / Legal Description: ... / Total Due: $...' blocks, with or
    without a 'Tax ID:' line."""
    rows: list[Row] = []
    row: Row = {}
    part = ""
    for text in map(_join, lines):
        squeezed = re.sub(r"\s*-\s*", "-", text)
        if m := re.match(r"Tax ID:\s*([0-9]+)", text):
            row, part = {"tax_id": m.group(1)}, ""
        elif m := re.match(rf"Parcel ID:\s*({PARCEL})", squeezed):
            row = {"tax_id": row.get("tax_id") if "parcel" not in row else None,
                   "parcel": m.group(1), "owner": "", "legal": ""}  # fmt: skip
            part = "owner"
        elif m := re.match(r"Legal Description:\s*(.*)", text):
            part = "legal"
            if row:
                row["legal"] = m.group(1)
        elif (m := re.match(rf"Total Due:\s*\$?\s*({MONEY})", text)) and row.get("parcel"):
            rows.append({"parcel": row["parcel"], "tax_id": row["tax_id"],
                         "owner": _name(row["owner"]), "legal": _squeeze(row["legal"]) or None,
                         "situs": None, "amount": m.group(1).replace(",", "")})  # fmt: skip
            row, part = {}, ""
        elif part and row:
            row[part] = f"{row[part]} {text}"
    return rows


def _notice(lines: list[Line]) -> list[Row]:
    """Bryan County's newspaper notice: a parcel id line, 'TID: <n> <name>', the legal
    description, 'TY 2022-2025 - TOTAL TAX, PENALTY, COST DUE: $...'."""
    rows: list[Row] = []

    def starts(line: Line) -> bool:
        return re.fullmatch(PARCEL, re.sub(r"\s*-\s*", "-", _join(line))) is not None

    for block in _blocks(lines, starts):
        texts = [_join(line) for line in block]
        tid = re.match(r"TID:?\s*([0-9]+)\s+(.*)", texts[1]) if len(texts) > 1 else None
        end = next((i for i, t in enumerate(texts) if re.search(r"COST DUE:", t)), None)
        due = _amount(texts[end].split("COST DUE:")[1]) if end is not None else None
        if not tid or due is None:
            continue
        rows.append({"parcel": re.sub(r"\s*-\s*", "-", texts[0]), "tax_id": tid.group(1),
                     "owner": _name(tid.group(2)), "legal": _squeeze(" ".join(texts[2:end])),
                     "situs": None, "amount": due})  # fmt: skip
    return rows


def _tracts(lines: list[Line]) -> list[Row]:
    """Delaware County's notice (form S.A.&I. 280): 'TRACT n', 'TID: <n> <name>', the legal
    description, a line per tax year and the tract's total."""
    rows: list[Row] = []
    for block in _blocks(lines, lambda ln: re.fullmatch(r"TRACT [0-9]+", _join(ln)) is not None):
        texts = [_join(line) for line in block]
        tid = re.match(r"TID:\s*([0-9]+)\s+(.*)", texts[1]) if len(texts) > 1 else None
        years = [i for i, t in enumerate(texts) if re.match(r"REAL 20[0-9]{2} ", t)]
        # The total follows the last tax year: four figures, the last one the sum.
        total = re.findall(MONEY, texts[years[-1] + 1]) if years and years[-1] + 1 < len(texts) \
            else []  # fmt: skip
        if not tid or len(total) != 4:
            continue
        rows.append({"parcel": None, "tax_id": tid.group(1), "owner": _name(tid.group(2)),
                     "legal": _squeeze(" ".join(texts[2:years[0]])) or None, "situs": None,
                     "amount": total[3].replace(",", "")})  # fmt: skip
    return rows


def resale_list(content: bytes) -> list[Row]:
    """The properties of a June resale list (see the module docstring)."""
    lines = document_lines(content)
    text = "\n".join(_join(line) for line in lines)
    layout: Callable[[list[Line]], list[Row]] | None = None
    if "Current Owner" in text:
        layout = _held_table
    elif "Resale Property List" in text:
        layout = _property_list
    elif "COST DUE:" in text:
        layout = _notice
    elif re.search(r"^TRACT [0-9]+$", text, re.MULTILINE):
        layout = _tracts
    elif "Total Due:" in text:
        layout = _labelled
    return _stamp(lines, layout(lines)) if layout else []


# --- excess lists ------------------------------------------------------------------------------


def _excess_row(owner: str, excess: str, **more: str | None) -> Row:
    base: Row = {"parcel": None, "tax_id": None, "legal": None, "situs": None,
                 "winning_bid": None, "claimed": None}  # fmt: skip
    return {**base, "owner": _name(owner), "excess": excess.replace(",", ""), **more}


def _breakdown(lines: list[Line]) -> list[Row]:
    """'Resale Breakdown <year>': 'Tax ID: ... Parcel ID: ... Legal: ...', the owner, the
    bidder and bid, a line per tax year and 'Totals:' ending in the excess."""
    rows: list[Row] = []
    for block in _blocks(lines, lambda ln: _join(ln).startswith("Tax ID:")):
        head = re.match(r"Tax ID:\s*([0-9]+) Parcel ID:\s*(\S+)(?: Legal:\s*(.*))?",
                        _join(block[0]))  # fmt: skip
        totals = next((re.findall(MONEY, _join(ln)) for ln in block
                       if _join(ln).startswith("Totals:")), [])  # fmt: skip
        bid = next((m for ln in block if (m := re.match(rf"Winning Bid:\s*({MONEY})", _join(ln)))),
                   None)  # fmt: skip
        if not head or len(totals) != 4 or len(block) < 2:
            continue
        owner = " ".join(t for x, t in block[1] if x < 250)
        parcel = head.group(2)
        rows.append(_excess_row(owner, totals[3], tax_id=head.group(1),
                                parcel=parcel if IS_PARCEL.fullmatch(parcel) else None,
                                legal=head.group(3),
                                winning_bid=_amount(bid.group(1)) if bid else None))  # fmt: skip
    return rows


def _by_name(lines: list[Line]) -> list[Row]:
    """'Resale Breakdown By Name': 'Name on Taxroll: <owner> Bidder Name & Amt: <bidder> <bid>',
    a line per tax year, and under the last a line of totals whose last figure is the excess.
    A block counts only when bid - excess = the block's taxes, penalty and costs."""
    rows: list[Row] = []
    for block in _blocks(lines, lambda ln: _join(ln).startswith("Name on Taxroll:")):
        head = re.match(rf"Name on Taxroll:\s*(.*?)\s*Bidder Name & Amt:.*?({MONEY})$",
                        _join(block[0]))  # fmt: skip
        years = [ln for ln in block if re.fullmatch(r"20[0-9]{2}", ln[0][1])]
        sums = next((ln for ln in block[1:] if all(re.fullmatch(MONEY, t) for _, t in ln)), None)
        if not head or not years or not sums or sums[-1][0] < 640:
            continue
        cents = [round(float(t.replace(",", "")) * 100) for _, t in sums]
        bid = round(float(head.group(2).replace(",", "")) * 100)
        if bid - cents[-1] != sum(cents[:-1]):
            continue
        tid = next((t for x, t in years[0][1:] if re.fullmatch(r"[0-9]+", t)), None)
        note = next((t for ln in block for _, t in ln if re.search(r"[A-Za-z]+ [0-9]+/[0-9]+/", t)),
                    None)  # fmt: skip
        rows.append(_excess_row(head.group(1), sums[-1][1], tax_id=tid, claimed=note,
                                winning_bid=head.group(2).replace(",", "")))  # fmt: skip
    return rows


def _parcel_table(lines: list[Line]) -> list[Row]:
    """One line per property holding a parcel id, the owner (first cell with letters) and the
    excess (the money after the parcel; the last such, so a bid column before it is the bid).
    An owner too long for its cell wraps onto the lines just above and below."""
    # LeFlore County's first column is the lot's number in the sale, not the tax roll id.
    numbered = any("RESALE #" in _join(line) for line in lines)
    rows: list[Row] = []
    for i, line in enumerate(lines):
        at = next((k for k, (_, t) in enumerate(line) if IS_PARCEL.search(t)), None)
        if at is None:
            continue
        parcel = IS_PARCEL.search(line[at][1])
        assert parcel is not None
        left = [t for _, t in line[:at]] + [line[at][1][: parcel.start()].strip()]
        right = [line[at][1][parcel.end() :].strip()] + [t for _, t in line[at + 1 :]]
        moneys = [m for t in right if (m := _amount(t)) and re.fullmatch(r"\$?\s*[0-9.,]+", t)]
        glued = [m for t in left if (m := _amount(t)) and re.fullmatch(r"\$?\s*[0-9.,]+", t)]
        names = [t for t in left if re.search(r"[A-Za-z]{2}", t)]
        if not names:  # after the parcel, or wrapped around it
            names = [t for t in right if re.search(r"[A-Za-z]{2}", t)][:1]
            if not names and 0 < i < len(lines) - 1:
                names = [_join(ln) for ln in (lines[i - 1], lines[i + 1])
                         if not re.search(r"[0-9]", _join(ln))]  # fmt: skip
        ids = [t for t in (*left, *right) if re.fullmatch(r"[0-9]{2,6}", t)]
        amounts = moneys or glued
        if not names or not amounts:
            continue
        owner = " ".join(names)
        # 'DOE, JANE 302 N 1ST ST TOWN, OK 74403': the mailing address follows the name.
        owner = re.split(r"\s(?=[0-9]|P\.?\s?O\.? BOX)", owner, maxsplit=1)[0]
        rows.append(_excess_row(owner, amounts[-1], parcel=parcel.group(0),
                                tax_id=ids[0] if ids and not numbered else None,
                                winning_bid=amounts[0] if len(amounts) > 1 else None))  # fmt: skip
    return rows


def _numbered(lines: list[Line]) -> list[Row]:
    """Carter County: '#<tax id> <owner> <legal> $<excess>', more lots of the same bill on
    lines with no number, then 'SITUS: <address>'."""
    rows: list[Row] = []
    for block in _blocks(lines, lambda ln: re.fullmatch(r"#[0-9]+", ln[0][1]) is not None):
        lots = [ln for ln in block if re.fullmatch(rf"\$\s*{MONEY}", ln[-1][1]) and len(ln) > 2]
        situs = next((t.removeprefix("SITUS:").strip() for ln in block for _, t in ln
                      if t.startswith("SITUS:")), None)  # fmt: skip
        if not lots:
            continue
        cents = sum(round(float(_amount(ln[-1][1]) or "0") * 100) for ln in lots)
        legal = " ".join(ln[-2][1] for ln in lots)
        rows.append(_excess_row(block[0][1][1], f"{cents / 100:.2f}", legal=legal, situs=situs,
                                tax_id=block[0][0][1][1:]))  # fmt: skip
    return rows


def _paid_to(lines: list[Line]) -> list[Row]:
    """Garvin County: tax paid, tax id, owner, date sold, amount sold for, excess, then who
    claimed it and when; a long owner wraps onto the lines above and below."""
    rows: list[Row] = []
    for i, line in enumerate(lines):
        text = _join(line)
        m = re.match(rf"\$\s*{MONEY} ([0-9]+)(?: (.*?))? ([0-9/]+/20[0-9]{{2}}) \$\s*({MONEY}) "
                     rf"\$\s*({MONEY})(.*)", text)  # fmt: skip
        if not m:
            continue
        owner = m.group(2) or " ".join(
            t for ln in lines[max(i - 1, 0) : i + 2] if ln is not line for x, t in ln if x < 300
        )
        if owner.strip():
            rows.append(_excess_row(owner, m.group(5), tax_id=m.group(1),
                                    claimed=m.group(6).strip() or None,
                                    winning_bid=m.group(4).replace(",", "")))  # fmt: skip
    return rows


def excess_list(content: bytes) -> list[Row]:
    """The properties of a resale excess list (see the module docstring)."""
    lines = document_lines(content)
    text = "\n".join(_join(line) for line in lines)
    rows: list[Row] = []
    if "Breakdown By Name for" in text:
        rows = _by_name(lines)
    elif "Winning Bid:" in text:
        rows = _breakdown(lines)
    else:
        for layout in (_numbered, _paid_to, _parcel_table):
            rows = rows or layout(lines)
    return _stamp(lines, [r for r in rows if float(r["excess"]) > 0])
