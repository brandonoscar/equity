"""TaxSifter (Aumentum, formerly TerraScan) county assessor sites: the Sales Search, read whole.

    GET  <url>/                              the disclaimer
    POST <url>/Disclaimer.aspx               "I Agree" (accuracy and liability only, in every
                                             county configured); a session cookie remembers it
    GET  <url>/SalesSearch/SalesSearch.aspx  the form (ASP.NET WebForms)
    POST the same                            '65 records found.', 50 rows a page
    POST the same, __EVENTTARGET = a pager link   the next page

One row per parcel and sale, newest first: parcel, date, sale document, owner, situs, state use
code, acres, price. A sale of several parcels has one row per parcel, each with the whole price.

The Owner column is the parcel's owner today, not the buyer (a parcel sold twice shows one name on
both rows), so it is never read as a party of the sale; it is dropped here and never stored.

Host: <county><state>-taxsifter.publicaccessnow.com. Grant WA is open too (its sales come from
wa.grant.parcel_sales). Adams and Okanogan WA ask the user to promise no commercial contact with
the people listed, and are not read. The linked REETSifter sites (excise tax affidavits) could not
be read: robots.txt (2026-12-23).

Used by equity.adapters.liens (`api: taxsifter`).
"""

from __future__ import annotations

import csv
import html
import io
import re
from datetime import UTC, date, datetime

from equity.adapters.gsa_search import Client, Export
from equity.adapters.http import Response

FIELDS = ("Parcel Number", "Date", "Document Type", "Document Number", "Street", "City", "Zip",
          "StateCode",
          "Acres", "Price", "Unnumbered Parcel")  # fmt: skip
HEADS = ["Parcel Number", "Date", "Sale Document", "Owner", "Situs", "StateCode", "Acres", "Price"]
PAGE_ROWS = 50
_BOX = "ctl00$cphContent$"
_COUNT = re.compile(r'class="resultCount">\s*([\d,]+) records? found')
# 'SWD 303812'; most counties print no type. Words alone are a type: 'DEATH CERT', 'SEG-REQ'.
_TYPED = re.compile(r"([A-Z&]{1,6})\s+(\S*\d.*)")
_SITUS = re.compile(r"(\d[^,]*?)(?:,\s*([A-Za-z][A-Za-z .]*?)?\s*(\d{5})?)?")
_PAGER = re.compile(r'<a id="cphContent_(lbNumberedLink\d+|lbForwardLink)"[^>]*>([^<]*)<')
_SHOWN = re.compile(r'class="selected">\s*<a id="cphContent_lbNumberedLink\d+"[^>]*>(\d+)<')


class TaxSifterError(ValueError):
    """The site did not answer as the search does: nothing is loaded."""


def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", fragment)).split())


def _attr(tag: str, name: str) -> str | None:
    m = re.search(rf'\b{name}="([^"]*)"', tag)
    return html.unescape(m.group(1)) if m else None


def _document(cell: str) -> tuple[str, str]:
    """(kind, number) of a Sale Document cell."""
    if not any(c.isdigit() for c in cell):
        return cell, ""
    typed = _TYPED.fullmatch(cell)
    return (typed.group(1), typed.group(2)) if typed else ("", cell)


def _situs(cell: str) -> dict[str, str]:
    """'13 PINE ST, REPUBLIC 99166' in parts. Only a value that starts with a house number is an
    address: a few cells hold an owner's name instead, and are dropped."""
    m = _SITUS.fullmatch(cell)
    street, city, zip5 = m.groups() if m else ("", "", "")
    return {"Street": street, "City": city or "", "Zip": zip5 or ""}


def form_fields(page: str) -> dict[str, str]:
    """What a browser would send: hidden and text boxes, and the shown choice of each drop-down
    that has any (the server refuses a value for an empty one)."""
    out: dict[str, str] = {}
    for tag in re.findall(r"<input\b[^>]*>", page):
        name = _attr(tag, "name")
        if name and _attr(tag, "type") in ("hidden", "text"):
            out[name] = _attr(tag, "value") or ""
    for head, body in re.findall(r"(?s)(<select\b[^>]*>)(.*?)</select>", page):
        name, options = _attr(head, "name"), re.findall(r"<option\b[^>]*>", body)
        if name and options and "multiple=" not in head:
            shown = next((o for o in options if "selected=" in o), options[0])
            out[name] = _attr(shown, "value") or ""
    return out


def sales_rows(page: str) -> list[dict[str, str]]:
    """The sales on one results page, without the owner."""
    m = re.search(r'(?s)<table[^>]*class="dataGrid"[^>]*>(.*?)</table>', page)
    if m is None:
        raise TaxSifterError("results page without a table")
    heads = [_text(h) for h in re.findall(r"(?s)<th\b[^>]*>(.*?)</th>", m.group(1))]
    if heads != HEADS:
        raise TaxSifterError(f"results columns changed: {heads}")
    rows = []
    for tr in re.findall(r"(?s)<tr\b[^>]*>(.*?)</tr>", m.group(1)):
        cells = [_text(c) for c in re.findall(r"(?s)<td\b[^>]*>(.*?)</td>", tr)]
        if len(cells) != len(HEADS):
            if cells and cells != ["Multiple Parcels in Sale"] and any(cells):
                raise TaxSifterError(f"a results row of {len(cells)} cells")
            continue
        got = dict(zip(HEADS, cells, strict=True))
        day = datetime.strptime(f"{got['Date']} +0000", "%m/%d/%Y %z").astimezone(UTC).date()
        kind, number = _document(got["Sale Document"])
        rows.append({
            "Parcel Number": got["Parcel Number"], "Date": day.isoformat(),
            "Document Type": kind, "Document Number": number, **_situs(got["Situs"]),
            "StateCode": got["StateCode"], "Acres": got["Acres"],
            "Price": got["Price"].replace("$", "").replace(",", ""),
            # a sale with no document number is told apart by its parcel
            "Unnumbered Parcel": "" if number else got["Parcel Number"],
        })  # fmt: skip
    return rows


def _decoded(resp: Response) -> str:
    return resp.content.decode("utf-8", errors="replace")


def _page(client: Client, url: str, fields: dict[str, str]) -> str:
    resp = client.post_form(url, fields)
    if resp.status != 200:
        raise TaxSifterError(f"HTTP {resp.status} from {resp.url}")
    return _decoded(resp)


def _next(page: str, number: int) -> str:
    """The pager link that leads to page `number` from the page before it."""
    links = [(link, _text(label)) for link, label in _PAGER.findall(page)]
    for link, label in links:
        if label == str(number) or link == "lbForwardLink":
            return _BOX + str(link)
    raise TaxSifterError(f"no link to page {number}")


def export_sales(client: Client, url: str, first: date, last: date) -> Export:
    """Every sale dated first..last as CSV (b'' for none). Checked against the site's count."""
    base = url.rstrip("/")
    home = client.get(f"{base}/")
    text = _decoded(home)
    if home.status != 200 or "TaxSifter" not in text:
        raise TaxSifterError(f"no TaxSifter page: HTTP {home.status} from {home.url}")
    if "btnAgree" in text:  # asked once per session
        _page(client, f"{base}/Disclaimer.aspx",
              {**form_fields(text), _BOX + "btnAgree": "I Agree"})  # fmt: skip
    search = f"{base}/SalesSearch/SalesSearch.aspx"
    fields = form_fields(_decoded(client.get(search)))
    if not {_BOX + "txtdateFrom", _BOX + "txtdateTo"} <= set(fields):
        raise TaxSifterError("no sales search form")
    for box, day in (("txtdateFrom", first), ("txtdateTo", last)):
        fields[_BOX + box] = f"{day.month}/{day.day}/{day.year}"
    page = _page(client, search, {**fields, _BOX + "searchbutton": "Search"})
    count = _COUNT.search(page)
    if count is None:
        raise TaxSifterError("results page without a count")
    want = int(count.group(1).replace(",", ""))
    if want == 0:
        return Export(b"")
    rows = sales_rows(page)
    pages = -(-want // PAGE_ROWS)
    for n in range(2, pages + 1):
        if len(rows) != PAGE_ROWS * (n - 1):
            raise TaxSifterError(f"page {n - 1} of {pages} is not full")
        target = _next(page, n)
        page = _page(client, search, {**form_fields(page), "__EVENTTARGET": target,
                                      "__EVENTARGUMENT": ""})  # fmt: skip
        shown = _SHOWN.search(page)
        if shown is None or int(shown.group(1)) != n:
            raise TaxSifterError(f"asked for page {n}, got {shown and shown.group(1)}")
        rows += sales_rows(page)
    if len(rows) != want:
        raise TaxSifterError(f"the pages hold {len(rows)} sales, the search found {want}")
    if any(not first.isoformat() <= r["Date"] <= last.isoformat() for r in rows):
        raise TaxSifterError("the search returned a sale outside the dates asked for")
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, FIELDS)
    writer.writeheader()
    writer.writerows(rows)
    return Export(out.getvalue().encode())
