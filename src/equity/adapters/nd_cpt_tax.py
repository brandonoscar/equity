"""North Dakota county tax search by Counties Providing Technology (ndpropertytax.org/tax):
the parcels with a tax still unpaid after its last due date.

    POST <url>/ParcelList.asp   cid=<county>, ParcelNo='<digit>*' (the wildcard search the page
                                documents): every parcel whose number begins with the digit
    GET  <url>/Parcel.asp       pid, cid, tid=4: 'Unpaid Taxes', a row per unpaid tax year with net
                                tax, discount or penalty and interest, special assessment, its
                                penalty, advertising and total, as of the end of this month
                                (a second block gives next month's figures and is not read)
                                tid=0: taxpayer/owner with the mailing address, real estate or
                                mobile home, property address

The unpaid page also shows the bill just printed: a December page has nearly every parcel's new
tax on it. A North Dakota tax for year Y falls due on 1 March and 15 October of Y+1 (N.D.C.C.
57-20-01), so only the years whose 15 October has passed on the page's as-of date are read, and the
owner page is opened only for those parcels. The parcel numbers are read in slices of the sorted
list, so a county can be resumed.

No login, CAPTCHA or terms of use beyond an as-is disclaimer; robots.txt answers 404 (checked
2026-12-23). Used by equity.adapters.liens (`api: nd_cpt`).
"""

from __future__ import annotations

import html
import re
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any, Protocol

from equity.adapters.http import Response

_SEARCH = ("ppName", "pAddress", "sName", "tName", "rName", "pName", "bName", "lName")
_PID = re.compile(r"Parcel\.asp\?pid=([0-9A-Za-z.-]+)&")
HEAD = ["Year", "Net Tax", "DIS/PN/IN", "Special Asmt", "Special Asmt Penalty", "Advertising",
        "Total Due"]  # fmt: skip
_AS_OF = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")
_CITY = re.compile(r"(.*?),?\s+([A-Z]{2})\s+(\d{5})(?:-?\d{4})?")
_STREET = re.compile(r"\d|^(?:P\.?\s?O\.?\s|C/O\b|%|ATTN\b)")


class NdCptError(ValueError):
    """The site did not answer as the search does: nothing is loaded."""


class Client(Protocol):
    def get(self, url: str, params: Mapping[str, str] | None = None) -> Response: ...

    def post_form(self, url: str, fields: Mapping[str, str]) -> Response: ...


def _page(resp: Response) -> str:
    if resp.status != 200:
        raise NdCptError(f"HTTP {resp.status} from {resp.url}")
    return resp.content.decode("cp1252", errors="replace")


def _text(fragment: str) -> str:
    shown = html.unescape(re.sub(r"<[^>]*>", " ", fragment)).replace("\xa0", " ")
    return " ".join(shown.split())


def _money(cell: str) -> Decimal:
    return Decimal(cell.replace("$", "").replace(",", "") or "0")


def parcel_numbers(client: Client, url: str, cid: str) -> list[str]:
    """Every parcel number of the county, sorted."""
    found: set[str] = set()
    for digit in "0123456789":
        page = _page(client.post_form(f"{url}/ParcelList.asp", {
            **dict.fromkeys(_SEARCH, ""), "cid": cid, "ParcelNo": f"{digit}*",
            "Button1": "Search"}))  # fmt: skip
        found.update(_PID.findall(page))
    if not found:
        raise NdCptError(f"no parcel listed for county {cid}")
    return sorted(found)


def unpaid(page: str) -> dict[str, str] | None:
    """The years past their last due date on an 'Unpaid Taxes' page, summed; None when none is."""
    start = page.find("Unpaid Taxes")
    if start < 0:
        raise NdCptError("no 'Unpaid Taxes' table on the page")
    cells = [_text(c) for c in re.findall(r"(?s)<td[^>]*>(.*?)(?=<t[dr]\b|</t[dr]|</table)",
                                          page[start:])]  # fmt: skip
    cells = [c for c in cells if c]
    try:
        at = next(i for i in range(len(cells)) if cells[i : i + 7] == HEAD) + 7
    except StopIteration:
        raise NdCptError(f"unpaid tax columns changed: {cells[:8]}") from None
    if cells[at : at + 1] and cells[at].startswith("No Unpaid"):
        return None
    years: list[list[str]] = []
    day: date | None = None
    while at < len(cells) and day is None:  # 'As of' stands between the years when there are two
        shown = _AS_OF.fullmatch(cells[at].removeprefix("As of").strip())
        if shown:
            day = date(int(shown.group(3)), int(shown.group(1)), int(shown.group(2)))
        elif re.fullmatch(r"\d{4}", cells[at]):
            years.append(cells[at : at + 7])
            at += 6
        elif cells[at] != "As of":
            raise NdCptError(f"unexpected cell {cells[at]!r} among the unpaid taxes")
        at += 1
    if not years or day is None:
        raise NdCptError(f"{len(years)} unpaid years without an as-of date")
    late = [y for y in years if day > date(int(y[0]) + 1, 10, 15)]
    if not late:
        return None
    return {
        "past_due": str(sum(_money(y[6]) for y in late)),
        "net_tax": str(sum(_money(y[1]) for y in late)),
        "penalty_interest": str(sum(_money(y[2]) for y in late)),
        "special_assessment": str(sum(_money(y[3]) + _money(y[4]) for y in late)),
        "advertising": str(sum(_money(y[5]) for y in late)),
        "tax_years": " ".join(sorted(y[0] for y in late)),
        "as_of": day.isoformat(),
    }


def owner(page: str) -> dict[str, str]:
    """Taxpayer, mailing address, kind of property and property address of a parcel's page."""
    block = re.search(r'(?s)Taxpayer #.*?class="rText">(.*?)<tr', page)
    if block is None:
        raise NdCptError("no taxpayer on the page")
    lines = [t for t in (_text(p) for p in re.split(r"<br\s*/?>", block.group(1))) if t]
    city = _CITY.fullmatch(lines[-1]) if lines else None
    names = list(lines[: -1 if city else None])
    cut = next((i for i, line in enumerate(names) if i and _STREET.search(line)), len(names))
    kind = re.search(r"(?s)Re/Mh:\s*<font[^>]*>(.*?)</font>", page)
    situs = re.search(r'(?s)Property Address</td>.*?class="rText">(.*?)</td>', page)
    return {
        "owner": " ".join(names[:cut]),
        "mail_street": names[-1] if city and cut < len(names) else "",
        "mail_city": city.group(1) if city else "",
        "mail_state": city.group(2) if city else "",
        "mail_zip": city.group(3) if city else "",
        "kind": _text(kind.group(1)) if kind else "",
        "site_address": _text(situs.group(1)) if situs else "",
    }


def delinquent(
    client: Client, url: str, cid: str, numbers: list[str], limit: int | None = None
) -> list[dict[str, Any]]:
    """A row for each of the parcels with a tax past its last due date."""
    rows: list[dict[str, Any]] = []
    for pid in numbers:
        params = {"pid": pid, "cid": cid}
        owed = unpaid(_page(client.get(f"{url}/Parcel.asp", {**params, "tid": "4"})))
        if owed is None:
            continue
        who = owner(_page(client.get(f"{url}/Parcel.asp", {**params, "tid": "0"})))
        real = who["kind"].upper().startswith("REAL")
        rows.append({"parcel": pid, "land_parcel": pid if real else "", **who, **owed})
        if limit and len(rows) >= limit:
            break
    return rows
