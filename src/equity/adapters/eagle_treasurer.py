"""Tyler EagleWeb county treasurer sites (<county>-treasurer.tylerhost.net/treasurer): the accounts
that owe property tax from past years.

    GET  <url>/web/login.jsp                     the public button ("no username or password")
    POST <url>/web/loginPOST.jsp                 guest=true: a session and the search form
    POST <url>/treasurerweb/searchPOST.jsp       account number 'R001*': at most 1,000 accounts
    GET  <url>/treasurerweb/searchResults.jsp    the same accounts by balance, largest first
    GET  <url>/treasurerweb/account.jsp?account=<id>            owners, addresses, parcel, legal
    GET  <url>/treasurerweb/account.jsp?account=<id>&action=tx  per tax year: tax, interest,
                                                 penalty, other charges, tax lien, lien interest

A site without the balance ranking (Morgan CO) is refused. Once a county has posted its new roll
(December or January) nearly every account carries a balance, and the late ones no longer come
first: the read stops with that message, and the county is read again after its late day.

A search shows no more than 1,000 accounts, so account numbers are walked by prefix, one character
longer wherever a search is full. After a digit only digits follow (the numbers are a letter or two
and then digits; `prefixes` in the config lists how they begin). Within a prefix the accounts are
read by balance until the first few that owe nothing: the rest of the county is never opened.

Past Due counts the tax years whose last day to pay has gone by (Colorado: 15 June of the next
year). A newer bill that is still unpaid is Not Yet Late, and an account with only that is left out.
Lien Due and Lien Interest are a tax lien already sold at the county's sale; the page does not say
who holds it.

The county is read in slices of its prefixes, so a long one can be resumed.

No password, account, CAPTCHA or ban on automation, and robots.txt answers 404 (checked 2026-12-23).
A site whose login page does not offer the public button is refused.
Used by equity.adapters.liens (`api: eagle_treasurer`).
"""

from __future__ import annotations

import csv
import html
import io
import re
import string
import urllib.parse
from collections.abc import Iterator, Mapping, Sequence
from datetime import date
from decimal import Decimal

from equity.adapters.gsa_search import Client, Export
from equity.adapters.http import Response

FIELDS = ("Account", "Parcel Number", "Owner", "Mail Street", "Mail City", "Mail State",
          "Mail Zip", "Site Address", "Legal", "Past Due", "Tax Due", "Interest Due",
          "Penalty Due", "Misc Due", "Lien Due", "Lien Interest Due", "Tax Years",
          "Oldest Tax Year", "Not Yet Late")  # fmt: skip
SUMMARY = ["Tax Year", "Tax Due", "Interest Due", "Penalty Due", "Misc Due", "Lien Due",
           "Lien Interest Due", "Total Due"]  # fmt: skip
# The first day a tax year's bill is late in full: (month, day) of the year after the tax year.
LATE_FROM = {"CO": (6, 16)}
CAP = 1000  # accounts a search shows at most
PAGE_ROWS = 20
CLEAR = 3  # accounts in a row that owe nothing: the balances are done
NEW_ROLL = 25  # accounts of a slice that owe only a bill not yet late: the new roll is posted
_NEXT = string.digits + string.ascii_uppercase
_FOUND = re.compile(r'pagebanner">\s*(One|[\d,]+) items? found')
_LINK = re.compile(r"""account\.jsp\?account=([^'"&]+)['"]""")
_FIELD = re.compile(r'name="((?:Tax|Account|Situs)\w+)"')
_CITY = re.compile(r"(.*?)\s*,?\s+([A-Z]{2})\s+(\d{5})(?:-?\d{4})?")


class EagleTreasurerError(ValueError):
    """The site did not answer as the search does: nothing is loaded."""


def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", fragment)).split())


def _page(resp: Response) -> str:
    if resp.status != 200:
        raise EagleTreasurerError(f"HTTP {resp.status} from {resp.url}")
    try:
        return resp.content.decode("utf-8")
    except UnicodeDecodeError:  # legal descriptions carry a Windows half and quarter sign
        return resp.content.decode("cp1252", errors="replace")


def _money(cell: str) -> Decimal:
    value = Decimal(re.sub(r"[^\d.]", "", cell) or "0")
    return -value if cell.startswith(("-", "(")) else value


def late(tax_year: int, state: str, today: date) -> bool:
    month, day = LATE_FROM[state]
    return today >= date(tax_year + 1, month, day)


class Site:
    """A public session on one county's site."""

    def __init__(self, client: Client, url: str) -> None:
        self.client, self.base = client, url.rstrip("/")
        login = _page(client.get(f"{self.base}/web/login.jsp"))
        if re.search(r"captcha|turnstile", login, re.IGNORECASE):
            raise EagleTreasurerError("the login page carries a CAPTCHA: this county is out")
        if 'name="guest"' not in login:
            raise EagleTreasurerError("the login page offers no public button")
        home = _page(client.post_form(f"{self.base}/web/loginPOST.jsp",
                                      {"submit": "Login", "guest": "true"}))  # fmt: skip
        form = re.search(r'(?s)name="docSearch"(.*?)</form>', home)
        names = _FIELD.findall(form.group(1)) if form else []
        if "AccountId" not in names:
            raise EagleTreasurerError("no account search form")
        self.fields = {n: "Standard Search" if n.endswith("SearchType") else "" for n in names}

    def search(self, account: str) -> tuple[str, int]:
        """(results page, accounts found) for an account number, `*` standing for any ending."""
        page = _page(self.client.post_form(f"{self.base}/treasurerweb/searchPOST.jsp",
                                           {**self.fields, "AccountId": account}))  # fmt: skip
        found = _FOUND.search(page)
        if found is None:
            if "Nothing found to display" not in page:
                raise EagleTreasurerError(f"no result count for {account}")
            return page, 0
        return page, 1 if found.group(1) == "One" else int(found.group(1).replace(",", ""))

    def leaves(self, prefix: str) -> Iterator[str]:
        """Account patterns that together match every account that begins with the prefix, each
        short enough to be shown."""
        count = self.search(prefix + "*")[1]
        if count >= CAP:
            if self.search(prefix)[1]:  # an account whose whole number is the prefix
                yield prefix
            for char in string.digits if prefix[-1].isdigit() else _NEXT:
                yield from self.leaves(prefix + char)
        elif count:
            yield prefix + "*"

    def by_balance(self, pattern: str) -> Iterator[str]:
        """The pattern's accounts, the largest balance first."""
        page, count = self.search(pattern)
        if count > 1:
            number = re.search(r"searchId=(\d+)", page)
            if number is None:
                raise EagleTreasurerError(f"no search number for {pattern}")
            if (
                "<option value='Balance'" not in page
            ):  # Morgan CO: the list comes in no useful order
                raise EagleTreasurerError("the results do not sort by balance")
            for at in range(1, -(-count // PAGE_ROWS) + 1):
                page = _page(self.client.get(
                    f"{self.base}/treasurerweb/searchResults.jsp?searchId={number.group(1)}"
                    f"&sort=Balance&dir=dsc&page={at}"))  # fmt: skip
                shown = list(dict.fromkeys(_LINK.findall(page)))
                if len(shown) != min(PAGE_ROWS, count - (at - 1) * PAGE_ROWS):
                    raise EagleTreasurerError(f"{len(shown)} accounts on page {at} of {pattern}")
                yield from shown
        elif count:
            yield from _LINK.findall(page)[:1]

    def account(self, account: str, action: str = "") -> str:
        page = _page(self.client.get(f"{self.base}/treasurerweb/account.jsp?account={account}"
                                     + (f"&action={action}" if action else "")))  # fmt: skip
        if "Tax Account" not in page:
            raise EagleTreasurerError(f"account {account} did not open")
        return page


def balances(page: str) -> dict[int, list[Decimal]]:
    """Tax year -> the amounts of SUMMARY after the year, from a transaction page."""
    table = re.search(r"(?s)<table class='account'>(.*?)</table>", page)
    if table is None:
        if "Transaction Details" in page:
            return {}
        raise EagleTreasurerError("transaction page without a summary")
    head = [_text(c) for c in re.findall(r"(?s)<th[^>]*>(.*?)</th>", table.group(1))]
    if head != SUMMARY:
        raise EagleTreasurerError(f"summary columns changed: {head}")
    out: dict[int, list[Decimal]] = {}
    for row in re.findall(r"(?s)<tr[^>]*>(.*?)</tr>", table.group(1).split("<tbody>")[-1]):
        cells = [_text(c) for c in re.findall(r"(?s)<td[^>]*>(.*?)</td>", row)]
        if len(cells) == len(SUMMARY) and cells[0].isdigit():
            old = out.get(int(cells[0]), [Decimal(0)] * (len(SUMMARY) - 1))
            out[int(cells[0])] = [a + _money(c) for a, c in zip(old, cells[1:], strict=True)]
    return out


def details(page: str) -> dict[str, str]:
    """Owners, addresses, parcel number and legal description from an account page."""
    cells = {
        _text(label): value
        for label, value in re.findall(
            r"(?s)<div class='label thead-label d-table-cell[^>]*>(.*?)</div>"
            r"<fieldset[^>]*><legend></legend><div[^>]*>(.*?)</div></fieldset>",
            re.sub(r">\s+<", "><", page),
        )
    }
    if "Account Id" not in cells:
        raise EagleTreasurerError("account page without its number")
    mail = [t for p in re.split(r"<br\s*/?>", cells.get("Address", "")) if (t := _text(p))]
    city = _CITY.fullmatch(mail[-1]) if mail else None
    owners = [t for p in re.split(r"<br\s*/?>", cells.get("Owners", "")) if (t := _text(p))]
    return {
        "Account": _text(cells["Account Id"]),
        "Parcel Number": _text(cells.get("Parcel Number", "")),
        "Owner": " | ".join(owners),
        "Mail Street": mail[-2] if city and len(mail) > 1 else "",
        "Mail City": city.group(1) if city else "",
        "Mail State": city.group(2) if city else "",
        "Mail Zip": city.group(3) if city else "",
        "Site Address": _text(cells.get("Situs Address", "")),
        "Legal": _text(cells.get("Legal", "")),
    }


def debt(years: Mapping[int, list[Decimal]], state: str, today: date) -> dict[str, str] | None:
    """The past-due columns of a row, None when nothing is late."""
    old = {y: a for y, a in years.items() if late(y, state, today) and a[-1] > 0}
    if not old:
        return None
    new = sum(a[-1] for y, a in years.items() if not late(y, state, today))
    sums = [sum((a[i] for a in old.values()), Decimal(0)) for i in range(len(SUMMARY) - 1)]
    return {"Past Due": str(sums[-1]),
            **{name: str(v) for name, v in zip(SUMMARY[1:-1], sums[:-1], strict=True)},
            "Tax Years": " ".join(str(y) for y in sorted(old)),
            "Oldest Tax Year": str(min(old)), "Not Yet Late": str(new or "")}  # fmt: skip


def export_overdue(client: Client, url: str, params: Mapping[str, str], prefixes: Sequence[str],
                   state: str, today: date) -> Export:  # fmt: skip
    """The accounts with past-due tax on slice `slice` of `slices` of the county's prefixes, as CSV
    (b'' for none). `limit` stops after that many."""
    if state not in LATE_FROM:
        raise EagleTreasurerError(f"no late date is known for {state}")
    limit = int(params.get("limit") or 0)
    part, parts = int(params.get("slice", 0)), int(params.get("slices", 1))
    site = Site(client, url)
    rows: dict[str, dict[str, str]] = {}
    unripe = 0
    for at, pattern in enumerate(p for start in prefixes for p in site.leaves(start)):
        if at % parts != part:
            continue
        clear = 0
        for number in site.by_balance(pattern):
            years = balances(site.account(number, "tx"))
            clear = 0 if any(a[-1] > 0 for a in years.values()) else clear + 1
            if clear == CLEAR or (limit and len(rows) >= limit):
                break
            owed = debt(years, state, today)
            if owed is None:
                unripe += clear == 0
                if unripe >= NEW_ROLL:
                    raise EagleTreasurerError("the new roll is posted: read after its late day")
                continue
            row = details(site.account(number))
            if row["Account"] != urllib.parse.unquote(number):
                raise EagleTreasurerError(f"asked for account {number}, got {row['Account']}")
            rows[row["Account"]] = {**row, **owed}
        if limit and len(rows) >= limit:
            break
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, FIELDS)
    writer.writeheader()
    writer.writerows(rows.values())
    return Export(out.getvalue().encode() if rows else b"", 0)
