"""Tyler iTax county tax sites (itax.tylertech.com/<County><ST>): the accounts marked delinquent.

    GET  <url>/                       the search form
    POST <url>/default.aspx           owner name '%' (street name '%' where a county has no
                                      owner search): every account, 50 a page
    POST <url>/list.aspx              the pager (__doPostBack), ten pages a jump
    GET  <url>/detail.aspx?taxid=<n>  one account: owners, mailing address, geocodes, deed
    GET  <url>/payoff.aspx            the account last opened: each unpaid half-year with its due
                                      date, tax, interest and penalty, as of the site's last update

The list gives a status per account: Paid, Current (nothing past due), Delinquent, and in some
counties 'Delinquent Bankruptcy' or 'Current Assignment Taken' (the county is paid up, by someone
who now holds its tax lien; Wyoming writes 'Certificate of Purchase Taken'). Only the delinquent and
assigned ones are opened. The past-due balance is the sum of the halves whose due date is before the
as-of date; the payoff total also counts the half that is not due yet, and is not used.

The account page can say more than the list: 'Delinquent, Assignment Taken' is a tax lien someone
has paid the county for. Its payoff page names no account and gives no breakdown (Lincoln County, WY
prints a total and sends people to the treasurer for the current one), so the amount is left blank.

The list is read in slices of its pages, so a long county can be resumed. The site updates each
evening: an account that moves between slices is read twice or, rarely, missed until the next load.

A real estate (RE) account's geocode is its parcel: Montana's 17 digits, or in Wyoming the county's
two and then the 14 of the state's parcel layer. North Dakota prints no geocode: there the account
number is the parcel's (Real Account, blank on other types). Mobile home (MH), personal property
(PP) and other accounts print the geocode of the land they stand on, whose owner may be someone
else: it is dropped.

No login, CAPTCHA or terms of use, and robots.txt answers 404 (checked 2026-12-23).
Used by equity.adapters.liens (`api: itax`).
"""

from __future__ import annotations

import csv
import html
import io
import re
import urllib.parse
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal

from equity.adapters.gsa_search import Client, Export
from equity.adapters.http import Response

FIELDS = ("Account", "Status", "Type", "Owner", "Mail Street", "Mail City", "Mail State",
          "Mail Zip", "Site Address", "Site City", "Site Zip", "Geocodes", "Real Account",
          "Past Due", "Tax", "Interest", "Penalty", "Oldest Due Date", "Tax Years",
          "As Of")  # fmt: skip
_DUE = FIELDS[FIELDS.index("Past Due") :]
PAGE_ROWS = 50
_STATUS = re.compile(r"(Paid|Current|Delinquent)\b.*")
ASSIGNED = "has been taken on this property"  # an assignment, or a certificate of purchase
MAX_CLOSED = 0.05  # share of a slice's delinquent accounts whose own page may not open (or 2)
PAYOFF = ["Tax Year", "Due Date", "Statement#", "Half", "Tax Amount", "Interest", "Penalty",
          "Discount", "Total Due"]  # fmt: skip
SEARCH_BOXES = ("txtOwnerName", "txtStreetName")  # '%' in either lists every account
_BOX = "_ctl0:ContentPlaceHolder1:"
_ID = "_ctl0_ContentPlaceHolder1_"
_SHOWN = re.compile(r"Displaying records ([\d,]+) to ([\d,]+) of ([\d,]+)")
_ROW = re.compile(r'(?s)<tr[^>]*>\s*<td[^>]*><a href="detail\.aspx\?taxid=([^"&]+)"(.*?)</tr>')
_LINK = re.compile(r"__doPostBack\('([^']*\$dgResults\$[^']*)',''\)\">([^<]*)</a>")
_GEO = re.compile(r"Geo Code:\s*(\d\d-\d{4}-\d\d-\d-\d\d-(?:\d\d-\d{4}|\d{3}-\d\d))(?![\d-])")
_GEO_WY = re.compile(r"Geo Code:\s*(\d\d[\d.-]{12,})")
_SITUS = re.compile(
    r"Property address:\s*([1-9][^,]*?)"
    r"(?:,\s*([^,]*?)(?:\s+(?:MT|ND|WY))?(?:\s+(\d{5})(?:-?\d+)?)?)?"
    r"\s*(?=Geo Code:|Subdivision:|Lot:|Block:|TRS:|Legal:|Acres:|Deed Book:|Instru#:|Doc Type:|$)"
)
_CITY = re.compile(r"(.*?),?\s+([A-Z]{2})\s+(\d{5})(?:-?\d{4})?")


class ItaxError(ValueError):
    """The site did not answer as the search does: nothing is loaded."""


def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", fragment)).split())


def _span(page: str, name: str) -> str | None:
    """The inner HTML of the page's labelled value, None when the page has no such label."""
    m = re.search(rf'(?s)<span id="{_ID}{name}"[^>]*>(.*?)</span>', page)
    return m.group(1) if m else None


def _lines(fragment: str | None) -> list[str]:
    parts = (_text(p) for p in re.split(r"<br\s*/?>", fragment or ""))
    return [p for p in parts if p]


def _hidden(page: str) -> dict[str, str]:
    out = {}
    for tag in re.findall(r"<input\b[^>]*>", page):
        name = re.search(r'\bname="(__[^"]*)"', tag)
        if name:
            value = re.search(r'\bvalue="([^"]*)"', tag)
            out[name.group(1)] = html.unescape(value.group(1)) if value else ""
    return out


def _page(resp: Response) -> str:
    if resp.status != 200:
        raise ItaxError(f"HTTP {resp.status} from {resp.url}")
    return resp.content.decode("utf-8", errors="replace")


def _money(cell: str) -> Decimal:
    return Decimal(cell.replace("$", "").replace(",", "") or "0")


def _day(cell: str) -> date:
    return datetime.strptime(f"{cell} +0000", "%m/%d/%Y %z").astimezone(UTC).date()


def is_lien(status: str) -> bool:
    """Tax is past due, or was and someone holds the county's lien by assignment."""
    return bool(re.match("Delinquent", status) or re.search("Assignment|Certificate of P", status))


def list_rows(page: str) -> tuple[list[tuple[str, str, str]], int, int]:
    """([(account, status, type)], number of the first row, accounts the search found)."""
    shown = _SHOWN.search(_text(page))
    if shown is None:
        raise ItaxError("results page without a count")
    first, last, total = (int(g.replace(",", "")) for g in shown.groups())
    rows = []
    for account, rest in _ROW.findall(page):
        cells = [_text(c) for c in re.findall(r"(?s)<td[^>]*>(.*?)</td>", rest)]
        if len(cells) < 2 or not _STATUS.fullmatch(cells[0]):
            raise ItaxError(f"a results row with status {cells[:1]}")
        rows.append((urllib.parse.unquote(html.unescape(account)).strip(), cells[0], cells[1]))
    if len(rows) != last - first + 1:
        raise ItaxError(f"{len(rows)} rows on a page of records {first} to {last}")
    return rows, first, total


def _turn(client: Client, base: str, page: str, number: int, want: int) -> tuple[str, int]:
    """One step from page `number` toward page `want`: straight there when the pager shows it,
    else to the next ten."""
    links = _LINK.findall(html.unescape(page))
    target = next((t for t, label in links if label == str(want)), None)
    step = want
    if target is None:
        step = (number - 1) // 10 * 10 + 11
        target = next((t for t, label in reversed(links) if label == "..."), None)
    if target is None or step > want:
        raise ItaxError(f"no link from page {number} to page {want}")
    fields = {**_hidden(page), "__EVENTTARGET": target, "__EVENTARGUMENT": ""}
    page = _page(client.post_form(f"{base}/list.aspx", fields))
    if list_rows(page)[1] != (step - 1) * PAGE_ROWS + 1:
        raise ItaxError(f"asked for page {step}, got another")
    return page, step


def unpaid(page: str) -> dict[str, str]:
    """The past-due halves of a payoff page, summed. A closed account's page is dated 1/1/0001."""
    as_of = re.search(r"as of (\d+/\d+/[1-9]\d{3})", _text(_span(page, "lblUnpaidheader") or ""))
    table = re.search(rf'(?s)<table[^>]*id="{_ID}dgPayoff"[^>]*>(.*?)</table>', page)
    if as_of is None or table is None:
        day_text = _day(as_of.group(1)).isoformat() if as_of else ""
        return {**dict.fromkeys(_DUE, ""), "As Of": day_text}
    rows = [[_text(c) for c in re.findall(r"(?s)<td[^>]*>(.*?)</td>", tr)]
            for tr in re.findall(r"(?s)<tr[^>]*>(.*?)</tr>", table.group(1))]  # fmt: skip
    if rows[0][:9] != PAYOFF:
        raise ItaxError(f"payoff columns changed: {rows[0]}")
    day = _day(as_of.group(1))
    late = [r for r in rows[1:] if len(r) >= 9 and r[1] and _day(r[1]) < day]
    if not late:
        return {**dict.fromkeys(_DUE, ""), "As Of": day.isoformat()}
    return {
        "Past Due": str(sum(_money(r[8]) for r in late)),
        "Tax": str(sum(_money(r[4]) for r in late)),
        "Interest": str(sum(_money(r[5]) for r in late)),
        "Penalty": str(sum(_money(r[6]) for r in late)),
        "Oldest Due Date": min(_day(r[1]) for r in late).isoformat(),
        "Tax Years": " ".join(sorted({r[0] for r in late})),
        "As Of": day.isoformat(),
    }


def _geocode(shown: str, state: str) -> str:
    """The state's 17 digits. Prairie County's site writes 45-2293-20-1-03-020-30 for
    45229320103020300: without the last digit, which is 0 (182 of 186 are state parcels so)."""
    digits = re.sub(r"\D", "", shown)
    return (
        digits[2:16].ljust(14, "0") * (len(digits) >= 14)
        if state == "WY"
        else digits.ljust(17, "0")
    )


def account(detail: str, state: str = "MT") -> dict[str, str]:
    """Owners, mailing address and geocodes of an account page."""
    legal = _text(detail[detail.find("Legal Records:") :]) if "Legal Records:" in detail else ""
    mail = _lines(_span(detail, "lblMailing"))
    city = _CITY.fullmatch(mail[-1]) if mail else None
    situs = _SITUS.search(legal)
    shown = _GEO_WY.findall(legal) if state == "WY" else _GEO.findall(legal)
    town, zip5 = (situs.group(2) or "", situs.group(3) or "") if situs else ("", "")
    return {
        "Owner": " | ".join(_lines(_span(detail, "lblOwners"))),
        "Mail Street": mail[-2] if city and len(mail) > 1 else "",
        "Mail City": city.group(1) if city else "",
        "Mail State": city.group(2) if city else "",
        "Mail Zip": city.group(3) if city else "",
        "Site Address": situs.group(1) if situs else "",
        "Site City": town,
        "Site Zip": zip5 if zip5.strip("0") else "",
        "Geocodes": " ".join(dict.fromkeys(_geocode(g, state) for g in shown)),
    }


def export_delinquent(client: Client, url: str, params: Mapping[str, str]) -> Export:
    """The delinquent accounts on slice `slice` of `slices` of the list's pages, as CSV (b'' for
    none). `limit` stops after that many."""
    base, limit = url.rstrip("/"), int(params.get("limit") or 0)
    part, parts = int(params.get("slice", 0)), int(params.get("slices", 1))
    home = _page(client.get(f"{base}/"))
    box = next((b for b in SEARCH_BOXES if f'name="{_BOX}{b}"' in home), None)
    if box is None:
        raise ItaxError("no owner or street search form")
    if re.search(r"captcha|turnstile", home, re.IGNORECASE):
        raise ItaxError("the search page carries a CAPTCHA: this county is out")
    page = _page(client.post_form(f"{base}/default.aspx", {
        **_hidden(home), _BOX + box: "%", _BOX + "btnSearch": "Search"}))  # fmt: skip
    total = list_rows(page)[2]
    pages = -(-total // PAGE_ROWS)
    first, last = part * pages // parts + 1, (part + 1) * pages // parts
    late: dict[str, tuple[str, str]] = {}
    number = 1
    for want in range(first, last + 1):
        while number != want:
            page, number = _turn(client, base, page, number, want)
        for acct, status, kind in list_rows(page)[0]:
            if is_lien(status):
                late.setdefault(acct, (status, kind))
        if limit and len(late) >= limit:
            break
    rows, closed = [], 0
    for acct, (status, kind) in list(late.items())[: limit or None]:
        detail = _page(client.get(f"{base}/detail.aspx?taxid={urllib.parse.quote(acct)}"))
        if _text(_span(detail, "lblTaxID") or "") != acct:
            closed += 1  # the site shows the search page instead
            continue
        payoff = _page(client.get(f"{base}/payoff.aspx"))
        # Once a tax lien is assigned the page names no account and gives no breakdown. Each
        # county words the notice its own way, under the same label.
        shown = _span(payoff, "lblTaxID")
        notice = _text(_span(payoff, "lblAssignmentMessage") or "") or ASSIGNED in payoff
        if _text(shown or "") != acct and not (shown is None and notice):
            # One line each: a public log repeats the line that raised, not the message
            # (equity.build_report).
            if _text(shown or ""):
                raise ItaxError(f"the payoff page names another account, not account {acct}'s")
            if 'href="payoff.aspx"' not in detail:
                raise ItaxError(f"account {acct}'s own page links to no payoff page")
            raise ItaxError(f"the payoff page names no account, not account {acct}'s")
        row = {"Account": acct, "Status": _text(_span(detail, "lblStatus") or "") or status,
               "Type": kind, "Real Account": acct, **account(detail, base[-2:]),
               **unpaid(payoff)}  # fmt: skip
        if kind != "RE":  # a mobile home's or business's geocode is the land it stands on
            row["Geocodes"] = row["Real Account"] = ""
        rows.append(row)
    if closed > max(2, MAX_CLOSED * len(late)):
        raise ItaxError(f"{closed} of {len(late)} delinquent accounts did not open")
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, FIELDS)
    writer.writeheader()
    writer.writerows(rows)
    return Export(out.getvalue().encode() if rows else b"", closed)
