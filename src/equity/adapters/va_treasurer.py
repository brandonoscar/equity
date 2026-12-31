"""Virginia county treasurers' "Real Estate Public Inquiry" (BAI software): overdue tax tickets.

    GET  REPublicInquiry/Webform1.aspx  forwards to a disclaimer the first time
    POST TRdisclaimer/Webform1.aspx     accepts it, for the session
    POST REPublicInquiry/Webform1.aspx  'Account No.', then one account number: every ticket
                                        that account ever had (ListTickets.aspx), or
                                        "NO TICKETS FOUND"

Accounts are numbered from 1 up, with gaps where a parcel was split or dropped, so a county is
read by walking the numbers. A ticket is one installment of one year's tax: department and year
(RE2026), ticket number, sequence, due date, the owner billed that year, a description, the map
number and the balance. The balance is what would be paid today: tax still due with the penalty
and interest the site works out for today's date.

One row per ticket with a balance above zero whose due date has passed. Owner is the name on
that ticket, Current Owner the one on the account's newest ticket: they differ when the parcel
was sold with taxes unpaid. The list has no mailing address. Tickets not yet due, paid tickets
and credits are left out. The pages that take a payment are never opened (they ask for an e-mail
address).
"""

from __future__ import annotations

import csv
import html
import io
import re
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation

from equity.adapters.gsa_search import Client, Export
from equity.adapters.http import Response

BLOCK = 500  # accounts in one partition
GAP = 400  # the last partition ends after this many unused numbers in a row
FIELDS = ("Ticket", "Department", "Tax Year", "Ticket Number", "Sequence", "Account", "Due Date",
          "Owner", "Current Owner", "Description", "Map Number", "Parcel", "Balance")  # fmt: skip
HEAD = ("Dept", "Ticket No.", "Seq.", "Account No.", "Due Date", "Name")
NONE_FOUND = "NO TICKETS FOUND"
BLOCKED = "ACCOUNT IS BLOCKED FROM INTERNET ACCESS"
PREPAID = "PRRE"  # Prince Edward's prepayment entries: no year, no due date, not a bill
P = "ctl00$MainContent$"

Ticket = dict[str, str]


class VaTreasurerError(ValueError):
    """The site did not answer as the inquiry does: nothing is loaded."""


def _text(cell: str) -> str:
    return " ".join(html.unescape(re.sub(r"(?s)<[^>]*>", " ", cell)).split())


def _page(resp: Response) -> str:
    if resp.status != 200:
        raise VaTreasurerError(f"HTTP {resp.status} from {resp.url}")
    return resp.content.decode("utf-8", errors="replace")


def _form(page: str) -> dict[str, str]:
    """The page's hidden and text fields: the session's state and the payment date."""
    out = {}
    for tag in re.findall(r"(?is)<input\b[^>]*>", page):
        at = {k.lower(): html.unescape(v) for k, v in re.findall(r'(?s)([\w-]+)="([^"]*)"', tag)}
        if at.get("name") and at.get("type", "text").lower() in ("hidden", "text"):
            out[at["name"]] = at.get("value", "")
    return out


def _button(page: str, name: str) -> dict[str, str]:
    m = re.search(rf'name="{re.escape(P + name)}" value="([^"]*)"', page)
    if m is None:
        raise VaTreasurerError(f"the page has no {name} button")
    return {P + name: html.unescape(m.group(1))}


def open_accounts(client: Client, base: str) -> dict[str, str]:
    """The fields of the account search form, after the disclaimer."""
    start = f"{base}/REPublicInquiry/Webform1.aspx"
    page = _page(client.get(start))
    if P + "btnAccept" in page:
        accept = {**_form(page), **_button(page, "btnAccept")}
        page = _page(client.post_form(f"{base}/TRdisclaimer/Webform1.aspx", accept))
    page = _page(client.post_form(start, {**_form(page), **_button(page, "btnAccount")}))
    if P + "txtAccount" not in page:
        raise VaTreasurerError("no account number search")
    return {**_form(page), **_button(page, "btnSearch")}


def parcel_id(map_number: str, split: bool = False) -> str:
    """The map number as county parcel layers write it, its groups joined by dashes: '61 A 37B' is
    61-A-37B. split: a second group of three characters is two groups, as in Lunenburg County
    ('004 050 11' is 004-05-0-11)."""
    groups = map_number.split()
    if split and len(groups) > 1 and len(groups[1]) == 3:
        groups[1] = f"{groups[1][:2]}-{groups[1][2]}"
    return "-".join(groups)


def tickets(page: str, account: int) -> list[Ticket]:
    """An account's ticket list, oldest first."""
    if NONE_FOUND in page:
        return []
    heads = tuple(_text(h) for h in re.findall(r"(?is)<th\b[^>]*>(.*?)</th>", page))
    if heads[:6] != HEAD or "Balance" not in heads:
        raise VaTreasurerError(f"account {account}: not the ticket list: {heads}")
    at = heads.index("Balance")
    if heads[at - 1] != "Map ID":
        raise VaTreasurerError(f"account {account}: the list's columns changed: {heads}")
    out, prepaid = [], False
    for row in re.findall(r"(?is)<tr\b[^>]*>(.*?)</tr>", page):
        cells = [_text(c) for c in re.findall(r"(?is)<td\b[^>]*>(.*?)</td>", row)]
        if len(cells) == len(heads) and cells[0] == PREPAID:
            prepaid = True
            continue
        if len(cells) != len(heads) or not re.fullmatch(r"[A-Z]+\d{4}", cells[0]):
            continue
        if cells[3].lstrip("0") not in ("", str(account)):
            raise VaTreasurerError(f"asked for account {account}, got {cells[3]}")
        try:
            due = datetime.strptime(cells[4], "%m/%d/%Y").replace(tzinfo=UTC).date()
            shown = re.sub(r"[$,\s]", "", cells[at])  # "($1,714.10)" is a credit
            balance = Decimal(re.sub(r"^\((.+)\)$", r"-\1", shown))
        except (ValueError, InvalidOperation) as err:
            raise VaTreasurerError(f"account {account}: ticket {cells[:3]} reads {err}") from err
        out.append({"Ticket": "-".join(cells[:3]), "Department": cells[0][:-4],
                    "Tax Year": cells[0][-4:], "Ticket Number": cells[1], "Sequence": cells[2],
                    "Account": str(account), "Due Date": due.isoformat(), "Owner": cells[5],
                    "Description": cells[at - 2], "Map Number": cells[at - 1],
                    "Balance": f"{balance:.2f}"})  # fmt: skip
    if not out and not prepaid:
        raise VaTreasurerError(f"account {account}: a ticket list without tickets")
    return sorted(out, key=lambda t: (t["Due Date"], t["Ticket"]))


def partitions(last: int) -> list[dict[str, str]]:
    """Blocks of account numbers up to the last known one; the final block has no end."""
    starts = range(1, last + 1, BLOCK)
    return [{"from": str(s), "to": str(s + BLOCK - 1) if s != starts[-1] else ""} for s in starts]


def export_overdue(
    client: Client, base: str, params: Mapping[str, str], today: date | None = None,
    split: bool = False,
) -> Export:  # fmt: skip
    """The overdue tickets of a block of accounts, as CSV; hidden counts the accounts that the
    treasurer blocks from the internet."""
    base, now = base.rstrip("/"), today or datetime.now(UTC).date()
    limit = int(params.get("limit") or 0)
    account, last = int(params["from"]), int(params.get("to") or 0)
    search = f"{base}/REPublicInquiry/Webform1.aspx"
    form = open_accounts(client, base)
    out = io.StringIO()
    writer = csv.DictWriter(out, FIELDS)
    writer.writeheader()
    count = empty = hidden = 0
    while account <= last if last else empty < GAP:
        page = _page(client.post_form(search, {**form, P + "txtAccount": str(account)}))
        if P + "btnAccept" in page or P + "btnAccount" in page:  # the session ran out
            form = open_accounts(client, base)
            page = _page(client.post_form(search, {**form, P + "txtAccount": str(account)}))
        blocked = BLOCKED in page
        hidden += blocked
        found = [] if blocked else tickets(page, account)
        empty = 0 if found or blocked else empty + 1
        for t in found:
            if Decimal(t["Balance"]) > 0 and t["Due Date"] < now.isoformat():
                parcel = parcel_id(t["Map Number"], split)
                writer.writerow({**t, "Current Owner": found[-1]["Owner"], "Parcel": parcel})
                count += 1
        if limit and count >= limit:
            break
        account += 1
    return Export(out.getvalue().encode() if count else b"", hidden)


def export_owners(client: Client, base: str, params: Mapping[str, str]) -> list[dict[str, str]]:
    """The owner and map number on the newest ticket of every account in a block, paid or not:
    the owner list of a county whose site has no property cards (va_property_cards)."""
    base = base.rstrip("/")
    limit = int(params.get("limit") or 0)
    account, last = int(params["from"]), int(params.get("to") or 0)
    search = f"{base}/REPublicInquiry/Webform1.aspx"
    form = open_accounts(client, base)
    out: list[dict[str, str]] = []
    empty = 0
    while account <= last if last else empty < GAP:
        page = _page(client.post_form(search, {**form, P + "txtAccount": str(account)}))
        if P + "btnAccept" in page or P + "btnAccount" in page:  # the session ran out
            form = open_accounts(client, base)
            page = _page(client.post_form(search, {**form, P + "txtAccount": str(account)}))
        blocked = BLOCKED in page
        found = [] if blocked else tickets(page, account)
        empty = 0 if found or blocked else empty + 1
        if found:
            newest = found[-1]
            row = {"Account": str(account), "Name": newest["Owner"]}
            out.append({**row, "Map ID": newest["Map Number"], "Tax Year": newest["Tax Year"]})
        if limit and len(out) >= limit:
            break
        account += 1
    return out
