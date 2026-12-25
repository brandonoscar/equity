"""Kentucky county clerks' delinquent tax bill lists on kydtax.smllc.us (Software Management,
LLC): one PDF per county, `DTaxPDFs/<County>DTax.pdf`, "designed to identify for third party
purchasers the current year delinquent tax bills available for sale" (HB 262 of 2008).

Three printed layouts, told apart by the header line:
  before the sale   Bill# | YearType | Owner Name | Property Address | Map ID | Amount Due <date>
                    (Montgomery prints 'Bill#Type', '150R', with no year)
  after the sale    the same, then Purchaser | Assessment | Owed at Sale | Amount Due
  Edmonson's own    Bill No. | Owner Name | Property Address | Map Number | Account Balance

A bill's type follows its year: R real estate, P personal (tangible) property, A and B bills
issued later. The amount due is as of the date in the header; a mark may stand beside it or in
its place ('*Partial*', '* Pending *', '* Assigned *'). Bills marked paid or
exonerated, and credits, are left out. A bill whose purchaser is not the county was bought at
the sale: the owner owes that buyer."""

from __future__ import annotations

import re
from typing import Any

from equity.adapters.pdf_table import Text, page_texts, pdf_engine

HEADS = {
    "Bill#": "bill", "Bill#Type": "bill", "Bill No.": "bill", "YearType": "yeartype",
    "Owner Name": "owner", "Property Address": "address", "Property Address2": "address",
    "Map ID": "map_id", "Map Number": "map_id", "Purchaser": "purchaser",
    "Assessment": "assessment", "Owed at Sale": "owed_at_sale", "Amount Due": "amount",
    "Account Balance": "amount",
}  # fmt: skip
LEFT = ("yeartype", "owner", "address", "map_id", "purchaser")  # columns printed flush left
MONEY = ("assessment", "owed_at_sale", "amount")  # printed flush right
NEEDED = {"bill", "owner", "address", "map_id", "amount"}
GONE = {"paid", "exonerated"}
MARKS = {"partial", "pending", "assigned", "bankruptcy", "see clerk"}
_AMOUNT = re.compile(r"^\$?\s*(-?[\d,]*\.\d\d)?\s*(?:\*\s*([A-Za-z ]+?)\s*\*?)?$")
_BILL = re.compile(r"^(\d+)([A-Z]?)$")
_YEARTYPE = re.compile(r"^(\d{4})(\D?)$")
# A real estate map number has parts ('070.01-00-005.00'); a tangible account does not ('1692').
_PARCEL = re.compile(r"\d.*[-.]")


class KyDtaxError(ValueError):
    """The list is not laid out as described above."""


def _lines(pdf: bytes) -> list[list[Text]]:
    """Each printed line's runs, left to right. A step wider than a sliver starts a new run, so
    a long address does not swallow the map number beside it."""
    with pdf_engine("pdfminer"):
        texts = page_texts(pdf, gap=0.15)
    lines: dict[tuple[int, int], list[Text]] = {}
    for t in texts:
        if t.text.strip():
            lines.setdefault((t.page, round(t.y)), []).append(t)
    return [sorted(v, key=lambda t: t.x) for _k, v in sorted(lines.items(),
            key=lambda kv: (kv[0][0], -kv[0][1]))]  # fmt: skip


def _header(line: list[Text]) -> dict[str, Text] | None:
    """{column: its heading} when the line is a table header."""
    if not any(t.text.strip().startswith(("Bill#", "Bill No.")) for t in line):
        return None
    out: dict[str, Text] = {}
    for t in line:
        label = re.sub(r"\s+\d+/\d+/\d{4}$", "", t.text.strip())
        if label in HEADS:
            out[HEADS[label]] = t
        elif label != "Viewed" and _date(label) is None:
            raise KyDtaxError(f"an unknown column: {label!r}")
    if not out.keys() >= NEEDED:
        raise KyDtaxError(f"columns missing: {sorted(NEEDED - out.keys())}")
    return out


def _cells(line: list[Text], heads: dict[str, Text]) -> dict[str, str]:
    """The line's runs under their headings: flush-left columns by where they start, money by
    the heading whose right edge is nearest."""
    left = [(heads[c].x, c) for c in LEFT if c in heads]
    last = max(x for x, _c in left)
    money = [c for c in MONEY if c in heads]
    out: dict[str, str] = {}
    for t in line:
        text = t.text.strip()
        if t.x < left[0][0] - 3:
            col = "bill"
        elif t.x > last + 3 and _AMOUNT.match(text):
            end = t.end or t.x
            col = min(money, key=lambda c: abs((heads[c].end or heads[c].x) - end))
        else:
            col = max((x, c) for x, c in left if t.x >= x - 3)[1]
        out[col] = f"{out[col]} {text}" if col in out else text
    return out


def _date(text: str) -> str | None:
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)
    return f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}" if m else None


def ky_dtax(content: bytes) -> list[dict[str, Any]]:
    """The unpaid bills of one county's list; [] for the empty file a county posts between
    sales."""
    if not content.strip():
        return []
    lines = _lines(content)
    title = " ".join(t.text for line in lines[:4] for t in line)
    listed = next((d for line in lines[:4] if (d := _date(" ".join(t.text for t in line)))), None)
    m = re.search(r"\b(20\d\d) DELINQUENT TAX BILLS", title)
    # A list with no year on its bills holds the bills of the year before the sale.
    year = m.group(1) if m else str(int(listed[:4]) - 1) if listed else ""
    heads: dict[str, Text] | None = None
    rows: list[dict[str, Any]] = []
    for line in lines:
        new = _header(line)
        if new is not None:
            heads = new
            continue
        if heads is None:
            continue
        cells = _cells(line, heads)
        bill = _BILL.match(cells.get("bill", ""))
        if bill is None or not cells.get("owner"):
            continue  # a page footer or a note
        yt = _YEARTYPE.match(cells.get("yeartype", ""))
        if "yeartype" in heads and yt is None:
            raise KyDtaxError(f"bill {bill.group(1)}: no year")
        money = _AMOUNT.match(cells.get("amount", ""))
        if money is None or not money.group(0).strip():
            raise KyDtaxError(f"bill {bill.group(1)}: an unreadable amount")
        status = (money.group(2) or "").strip()
        if status.lower() in GONE or (money.group(1) or "").startswith("-"):
            continue  # settled, or a credit: nothing is owed
        if status and status.lower() not in MARKS:
            raise KyDtaxError(f"bill {bill.group(1)}: an unknown mark {status!r}")
        kind = yt.group(2) if yt else bill.group(2)
        map_id = cells.get("map_id", "")
        tax_year = yt.group(1) if yt else year
        purchaser = cells.get("purchaser", "")
        rows.append({
            "bill_key": f"{tax_year}{kind}-{bill.group(1)}",
            "bill": bill.group(1),
            "tax_year": tax_year,
            "bill_type": kind,
            "owner": cells["owner"],
            "property_address": cells.get("address", ""),
            "map_id": map_id,
            "parcel": map_id if kind != "P" and _PARCEL.search(map_id) else "",
            "purchaser": "" if purchaser.upper().endswith(" COUNTY") else purchaser,
            "assessment": cells.get("assessment", "").replace(",", ""),
            "amount_due": (money.group(1) or cells.get("owed_at_sale", "")).replace(",", ""),
            "status": status,
            "listed": listed,
            "office": "County Clerk, delinquent property tax",
        })  # fmt: skip
    if heads is None:
        raise KyDtaxError("no table header found")
    return rows
