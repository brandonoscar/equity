"""Parsers for the Oklahoma County, OK Treasurer's lists, for the lien config `api: listing`
(equity.adapters.sale_listings.PARSERS):

  okco_delinquent   the September newspaper notice of real estate with taxes unpaid (68 O.S.
                    3106), a text PDF of seven columns a page: 'account / owner / Lot001
                    Blk002 / RE 2025 ...$1.00' under subdivision headings
  okco_excess       the resale excess money ledger (docs.oklahomacounty.org, ExcessMoney.asp)
  okco_owned        the county owned list (CountyOwnedList.asp): property no one bought at a
                    June resale

An account is printed as 01-234-5678; its parcel layer id is R012345678 (`parcel`). Pure
functions of the bytes. The server once answered with a page of no rows (2026-12-23, minutes after
one of 193, then failed), so a web page with none raises and is not loaded as an empty list.
"""

from __future__ import annotations

import html
import re
from calendar import month_name
from datetime import date
from typing import Any

from equity.adapters.pdf_table import page_texts

MONTHS = list(month_name)
COLUMNS = (18.0, 117.0, 217.0, 316.0, 416.0, 516.0, 616.0)  # left edges, in points
TOP = 1470.0  # page numbers and the running head stand above this line
ACCOUNT = re.compile(r"[0-9]{2}-[0-9]{3}-[0-9]{4}")
DUE = re.compile(r"(.*?)\s*\.\.\.\$([0-9,]+\.[0-9]{2})")
TAX = re.compile(r"(?:RE|SA|RF|(?:(?:RE|SA|RF) )?20[0-9]{2})"
                 r"(?:,(?:(?:RE|SA|RF) )?20[0-9]{2})*,?")  # fmt: skip
LEGAL = re.compile(r"(?:Lot|Blk)[0-9]")
ISSUE = re.compile(r"([A-Z][a-z]+) ([0-9]{1,2}) & [0-9]{1,2}, (20[0-9]{2})")
TOTALS = re.compile(r"(Count|Total): ?([0-9,]+)\.[0-9]{2}")
ROW = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S | re.I)
CELL = re.compile(r"<td\b[^>]*>(.*?)</td>", re.S | re.I)
TAG = re.compile(r"<[^>]+>")


def _notice_lines(pdf: bytes) -> tuple[str | None, list[str]]:
    """(first publication date, lines in reading order: page, column, down). Pages are put in
    the order of their printed numbers: the reader gives them in the file's object order, and
    an entry can run over from one page to the next."""
    issued: str | None = None
    number: dict[int, int] = {}
    lines = []
    for t in page_texts(pdf):
        text = " ".join(t.text.split())
        if t.y > TOP:
            m = ISSUE.search(text)
            if m and m[1] in MONTHS and issued is None:
                issued = date(int(m[3]), MONTHS.index(m[1]), int(m[2])).isoformat()
            if re.fullmatch(r"[0-9]{1,3}", text):
                number[t.page] = int(text)
        elif text:
            column = min(range(len(COLUMNS)), key=lambda i: abs(COLUMNS[i] - t.x))
            lines.append((t.page, column, -t.y, t.x, text))
    if issued is None:
        return None, []
    if sorted(number.values()) != list(range(1, len({x[0] for x in lines}) + 1)):
        raise ValueError("okco_delinquent: the notice's pages are not numbered 1 to the last")
    return issued, [x[4] for x in sorted((number[x[0]], *x[1:]) for x in lines)]


def okco_delinquent(content: bytes) -> list[dict[str, Any]]:
    """One dict per account: account, parcel, owner (blank on the few entries whose land is
    described with no 'Lot000 Blk000' line, where name and land run together in `legal`),
    legal, subdivision (the heading above it), taxes ('RE 2025,SA 2025' as printed), tax_year
    (the latest), amount and list_date (first publication). The notice prints its own count and
    total; a reading that does not add up to them raises."""
    issued, lines = _notice_lines(content)
    if issued is None:
        return []
    totals: dict[str, int] = {}
    heading: list[str] = []
    subdivision: str | None = None
    out: list[dict[str, Any]] = []
    i = 0
    while i < len(lines):
        if not ACCOUNT.fullmatch(lines[i]):
            m = TOTALS.fullmatch(lines[i])
            if m:
                totals[m[1]] = int(m[2].replace(",", ""))
                heading = []
            else:
                heading.append(lines[i])
            i += 1
            continue
        account, body = lines[i], []
        i += 1
        due = None
        while i < len(lines) and not ACCOUNT.fullmatch(lines[i]):
            body.append(lines[i])
            i += 1
            due = DUE.fullmatch(body[-1])
            if due:
                break
        if due is None:
            continue
        body.pop()
        taxes = [due[1]] if due[1] else []
        # a long list of years runs over several lines, the first of them naming the tax
        while body and TAX.fullmatch(body[-1]) and not (taxes and taxes[0][:2].isalpha()):
            taxes.insert(0, body.pop())
        if heading:
            title = " ".join(heading)
            subdivision = None if title.startswith("!NO") else title  # '!NO ADDN'
            heading = []
        at = next((n for n, s in enumerate(body) if LEGAL.match(s)), 0)
        years = re.findall(r"20[0-9]{2}", " ".join(taxes))
        out.append({
            "account": account, "parcel": "R" + account.replace("-", ""),
            "owner": " ".join(body[:at]) or None, "legal": " ".join(body[at:]) or None,
            "subdivision": subdivision, "taxes": " ".join(taxes) or None,
            "tax_year": max(years) if years else None, "amount": due[2], "list_date": issued,
        })  # fmt: skip
    cents = sum(int(re.sub(r"[.,]", "", r["amount"])) for r in out)
    if totals.get("Count") != len(out) or abs(totals.get("Total", 0) * 100 - cents) > 100:
        raise ValueError(f"okco_delinquent: read {len(out)} rows and {cents} cents, the notice "
                         f"prints {totals}")  # fmt: skip
    return out


def _cells(row: str) -> list[str]:
    """A row's cells; a <br> between two owners becomes ' | '."""
    return [" ".join(html.unescape(TAG.sub(" ", re.sub(r"<br\s*/?>", " | ", c, flags=re.I)))
                     .split()).strip("| ") for c in CELL.findall(row)]  # fmt: skip


def _some(name: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not rows:
        raise ValueError(f"{name}: the page lists nothing (server fault or a new layout)")
    return rows


def okco_excess(content: bytes) -> list[dict[str, Any]]:
    """One dict per account and resale year: resale_year, account, parcel, owner, excess,
    paid (picked up), balance."""
    out = []
    for row in ROW.findall(content.decode("utf-8", "replace")):
        c = _cells(row)
        if len(c) == 6 and re.fullmatch(r"20[0-9]{2}", c[0]) and re.fullmatch(r"[0-9]{9}", c[1]):
            out.append({"resale_year": c[0], "account": c[1], "parcel": f"R{c[1]}",
                        "owner": c[2], "excess": c[3], "paid": c[4], "balance": c[5],
                        "entry": f"{c[0]}-{c[1]}"})  # fmt: skip
    return _some("okco_excess", out)


def okco_owned(content: bytes) -> list[dict[str, Any]]:
    """One dict per property: parcel_no as printed (quarter section and account), parcel,
    sale_time ('N/A' while no bid is scheduled), initial_bid, suggested_bid, address."""
    out = []
    for row in ROW.findall(content.decode("utf-8", "replace")):
        c = _cells(row)
        if len(c) == 7 and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{3}-[0-9]{4}", c[1]):
            out.append({"parcel_no": c[1], "parcel": "R" + c[1][5:].replace("-", ""),
                        "sale_time": c[3], "initial_bid": c[4], "suggested_bid": c[5],
                        "address": c[6]})  # fmt: skip
    return _some("okco_owned", out)
