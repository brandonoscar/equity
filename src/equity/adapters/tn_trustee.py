"""Tennessee Trustee's Association tax search (tennesseetrustee.org): bills unpaid past their date.

    GET  /index.php?entity=<name>&state=TN   the search form; it ties the session to one county or
                                             city, so each partition opens its own session
    POST /search.php                         'show only unpaid', by map number and owner name
    GET  /taxcard.php?id=<n>                 one bill: owner, mailing address, property ID, values

Six counties and thirteen cities post their own bills here; for the others the site only links to
the county's own page. An answer holds at most 500 bills, newest year first, and does not say it
was cut. The map box matches the END of the map number ('1' finds 001, 011, 101) and the owner box
the start of the name, so a cut answer is asked again with one more character to the left, and a
whole map that is still cut is split by owner name. Every bill seen in a cut answer must come back
in the smaller ones: a few late ones that do not are counted as hidden, more than a few refuse the
partition, as do over MAX_GONE of all bills (this year's leave the list as people pay). A bill with
no map number (6 of Loudon's 3,992) is in no partition.

Some bills' own pages answer HTTP 500 (Trousdale's of 2016-2018, on 2026-12-23). Those bills are
kept with what the list shows: owner, address, amount. They get no parcel: the list prints
personal property ('00717P') as if it were the land. Over half of a partition's pages failing is
an outage, and refuses it.

Tennessee bills fall due October 1 and are delinquent on March 1 of the next year. Only unpaid
bills past that day, as of the date the site gives for its data, are kept and opened. Paid bills,
bills not late yet, and those marked Pending (being paid) or Dismissed are left out. The amount is
the tax still owed: the site does not show the interest (1.5% a month).

Lien Date is January 1 of the tax year, when the tax becomes a lien on real property (T.C.A.
67-5-2101; the same reading as tn.hamilton.delinquent_taxes).

Parcel Id is the Comptroller's GISLINK (tn.owners.parcels): county number, map, group and parcel.
A business's personal property ('04011P') and a special interest (a leasehold or a structure on
someone else's land: the last part of the property ID is not 000) get none.

No login or CAPTCHA. robots.txt answers 404, and the disclaimer, policies and terms of service
cover accuracy, refunds and fees, nothing on automated access or reuse (read 2026-12-23).
Used by equity.adapters.liens (`api: tn_trustee`).
"""

from __future__ import annotations

import csv
import html
import io
import re
import string
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal

from equity.adapters.gsa_search import Client, Export

FIELDS = ("Bill", "Receipt", "Tax Year", "Status", "Owner", "Mail Street", "Mail City",
          "Mail State", "Mail Zip", "Property Address", "Property Id", "Parcel Id", "County No",
          "Property Class", "Amount Due", "Tax Amount", "Assessed Value", "Lien Date",
          "As Of")  # fmt: skip
HEADS = ("Owner/Co-Owner", "Property Address", "Receipt Number", "Receipt Year", "Control Map",
         "Group", "Parcel", "Sl", "Subdivision")  # fmt: skip
MAX_ROWS = 500
MAP_CHARS = string.digits + string.ascii_uppercase + "-"
# A name search with a space loses its map filter, a comma finds every name, and an apostrophe is
# an error on the site, so none is sent.
NAME_CHARS = string.ascii_uppercase + string.digits + '&.-(#/"*'
MAX_NAME = 8  # characters of an owner's name tried before a slice is given up
MAX_LOST = 0.01  # share of a partition's late bills that may show only in a cut answer (or 2)
MAX_GONE = 0.05  # the same, of all its bills: this year's are being paid while we read
SKIPPED = {"PENDING", "DISMISSED"}
_ROW = re.compile(r"(?s)<tr>(.*?)</tr>")
_CELL = re.compile(r"(?s)<td[^>]*>(.*?)</td>")
_PROPERTY = re.compile(r"(\d{3})([A-Z]?) ?(?:([A-Z]) )?(\d{5}) 000")
_CITY = re.compile(r"(.*?),?\s+([A-Z]{2})\s+(\d{5})(?:-?\d{4})?")
_TAIL = re.compile(
    r"(?i)(inc|llc|l l c|lp|llp|ltd|co|corp|corporation|company|trust|partnership)\.?"
)
Bill = dict[str, str]


class TrusteeError(ValueError):
    """The site did not answer as the search does: nothing is loaded."""


def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", fragment)).split())


def _money(shown: str) -> Decimal:
    return Decimal(re.sub(r"[$,\s]", "", shown) or "0")


def search_rows(page: str) -> list[Bill]:
    """The bills of one search answer."""
    page = re.sub(r"(?s)<!--.*?-->", "", page)
    if "captcha" in page.lower():
        raise TrusteeError("the site asks for a CAPTCHA: stop, do not work around it")
    heads = tuple(_text(h) for h in re.findall(r"(?s)<th[^>]*>(.*?)</th>", page))
    if not heads and "No Results Found" in _text(page) and "last updated" in page:
        return []
    if heads[:6] != HEADS[:6] or "Amount Due" not in heads:
        raise TrusteeError(f"not a search answer: columns {heads[:12]}")
    due, state = heads.index("Amount Due"), heads.index("Status")
    out = []
    for row in _ROW.findall(page[page.find("<tbody") : page.find("</tbody")]):
        cells = [_text(c) for c in _CELL.findall(row)]
        card = re.search(r'data-open-card="(\d+)"', row)
        if len(cells) == 1 or not cells:
            continue  # 'No data' line
        if card is None or len(cells) <= state or not re.fullmatch(r"\d{4}", cells[3]):
            raise TrusteeError("a results row is not a bill")
        out.append({"id": card.group(1), "receipt": cells[2], "year": cells[3], "map": cells[4],
                    "owner": cells[0], "address": cells[1], "due": cells[due],
                    "status": cells[state]})  # fmt: skip
    if len(out) > MAX_ROWS:
        raise TrusteeError(f"{len(out)} bills in one answer: the site's limit has changed")
    return out


def as_of(page: str) -> date:
    m = re.search(r"last updated:\s*([A-Z][a-z]+ \d{1,2}, \d{4})", _text(page))
    if m is None:
        raise TrusteeError("the answer gives no 'last updated' date")
    return datetime.strptime(m.group(1), "%B %d, %Y").replace(tzinfo=UTC).date()


def is_late(year: str, on: date) -> bool:
    """A bill of `year` is delinquent from March 1 of the next year."""
    return on >= date(int(year) + 1, 3, 1)


class _Search:
    """One county's or city's unpaid bills, asked for in answers small enough to be whole."""

    def __init__(self, client: Client, base: str, entity: str, state: str) -> None:
        self.client, self.base = client, base.rstrip("/")
        form = client.get(f"{self.base}/index.php?entity={entity}&state={state}")
        page = form.content.decode("utf-8", "replace")
        if 'action="search.php"' not in page or 'name="search[86:&gt;:0]"' not in page.replace(
            "[86:>:0]", "[86:&gt;:0]"
        ):
            raise TrusteeError(f"{entity}: no search form with 'show only unpaid'")
        self.whole: dict[str, Bill] = {}
        self.cut: dict[str, Bill] = {}
        self.updated: date | None = None

    def ask(self, map_end: str, owner: str = "") -> bool:
        """Read one answer; False when the site cut it."""
        fields = {f"search[{i}]": "" for i in (15, 30, 6, 8, 9, 11, 23, 26, 27)}
        fields |= {"years[1][]": "", "receipts[2:STRIPSEARCH][]": "", "showAll": "on",
                   "search[86:>:0]": "use", "search[6]": map_end, "search[15]": owner}  # fmt: skip
        page = self.client.post_form(f"{self.base}/search.php", fields).content
        text = page.decode("utf-8", "replace")
        rows = search_rows(text)
        for row in rows:
            if not row["map"].upper().endswith(map_end):
                raise TrusteeError(f"map {row['map']!r} does not end in {map_end!r}")
        if rows:
            self.updated = as_of(text)
        found = {r["id"]: r for r in rows}
        if len(rows) == MAX_ROWS:
            self.cut |= found
            return False
        self.whole |= found
        return True

    def by_map(self, map_end: str) -> None:
        if self.ask(map_end):
            return
        if len(map_end) >= 3:  # 001, 050J, 013-G: a whole map, or nearly
            self.by_owner(map_end, "")
            return
        for c in MAP_CHARS:
            self.by_map(c + map_end)

    def by_owner(self, map_end: str, start: str) -> None:
        if len(start) >= MAX_NAME:
            raise TrusteeError(f"map {map_end}: over {MAX_ROWS} bills for one owner name")
        for c in NAME_CHARS:
            if not self.ask(map_end, start + c):
                self.by_owner(map_end, start + c)


def _labelled(card: str) -> Iterator[tuple[str, str]]:
    """(label, value) of every two-cell line of a tax card; one-cell lines continue it."""
    label, lines = "", list[str]()
    for row in _ROW.findall(card):
        cells = [_text(c) for c in _CELL.findall(row)]
        if len(cells) == 1 and label:
            lines.append(cells[0])
            continue
        if label:
            yield label, "\n".join(p for p in lines if p)
        label, lines = (cells[0].rstrip(": "), [cells[1]]) if len(cells) == 2 else ("", [])
    if label:
        yield label, "\n".join(p for p in lines if p)


def parcel_id(county_no: str, property_id: str) -> str:
    """'56', '050J B 00206 000' -> '056050JB00206', the GISLINK without its spaces."""
    m = _PROPERTY.fullmatch(" ".join(property_id.split()))
    if m is None or not county_no.isdigit():
        return ""
    return county_no.zfill(3) + "".join(p or "" for p in m.groups())


def owners_of(first: str, second: str) -> tuple[str, str]:
    """(owner, who takes the mail) of a bill's owner and co-owner/agent."""
    if re.match(r"(?i)c/o\b", second):  # not an owner
        return first, second
    if second.startswith("&") or _TAIL.fullmatch(second):  # the rest of one name
        return f"{first} {second}", ""
    return " | ".join(o for o in (first, second) if o), ""


def listed_only(bill: Bill) -> dict[str, str]:
    """What the results list alone tells of a bill whose own page the site cannot show."""
    first, _, second = bill["owner"].partition(" / ")
    owner, care_of = owners_of(first.strip(), second.strip())
    return {"Owner": owner, "Mail Street": care_of}


def tax_card(page: str, bill: Bill) -> dict[str, str]:
    """What the bill's own page adds to its line in the list."""
    card: dict[str, str] = {}
    for label, value in _labelled(re.sub(r"(?s)<!--.*?-->", "", page)):
        card.setdefault(label, value)
    if (card.get("Receipt Year"), card.get("Receipt Number")) != (bill["year"], bill["receipt"]):
        raise TrusteeError(f"card {bill['id']} is not receipt {bill['receipt']} of {bill['year']}")
    mail = card.get("Owner's Address", "").split("\n")  # street / 'Lafayette, TN' / 370830000
    if len(mail) > 1 and re.fullmatch(r"\d{5}(-?\d{4})?", mail[-1]):
        mail[-2:] = [f"{mail[-2]} {mail[-1]}"]
    city = _CITY.fullmatch(mail[-1])
    owner, care_of = owners_of(card.get("Owner", ""), card.get("Co-Owner/Agent", ""))
    if care_of:
        mail[0] = f"{care_of}, {mail[0]}"
    number = card.get("County #", "")
    prop = " ".join(card.get("Property ID", "").split())
    return {
        "Owner": owner,
        "Mail Street": ", ".join(mail[:-1] if city else mail),
        "Mail City": city.group(1) if city else "",
        "Mail State": city.group(2) if city else "",
        "Mail Zip": city.group(3) if city else "",
        "Property Id": prop,
        "County No": number,
        "Parcel Id": parcel_id(number, prop),
        "Property Class": card.get("Type", ""),
        "Tax Amount": re.sub(r"[$,]", "", card.get("Tax Amount", "")),
        "Assessed Value": re.sub(r"[$,]", "", card.get("Assessed Value", "")),
    }


def export_unpaid(client: Client, base: str, search: Mapping[str, str]) -> Export:
    """The late unpaid bills of `entity` whose map number ends in one of the characters `ends`
    ('A-Z' for any letter), as CSV; `limit` opens only the first few, for a sample."""
    found = _Search(client, base, search["entity"], search.get("state", "TN"))
    ends = search["ends"].replace("A-Z", string.ascii_uppercase)
    for c in ends:
        found.by_map(c)
    lost = {i: b for i, b in found.cut.items() if i not in found.whole}
    bills = found.whole | lost
    if len(lost) > max(2, MAX_GONE * len(bills)):
        raise TrusteeError(f"{len(lost)} of {len(bills)} bills show only in answers that were cut")
    late = []
    for bill in bills.values():
        status = bill["status"].upper()
        if status not in SKIPPED | {"UNPAID"}:
            raise TrusteeError(f"a bill with status {bill['status']!r}")
        assert found.updated is not None
        if status == "UNPAID" and is_late(bill["year"], found.updated):
            late.append(bill)
    unseen = sum(b["id"] in lost for b in late)
    if unseen > max(2, MAX_LOST * len(late)):
        raise TrusteeError(f"{unseen} of {len(late)} late bills show only in answers that were cut")
    late.sort(key=lambda b: (b["year"], int(b["id"])))
    out = io.StringIO()
    writer = csv.DictWriter(out, FIELDS, lineterminator="\n")
    writer.writeheader()
    broken = 0
    for bill in late[: int(search.get("limit", len(late)))]:
        resp = client.get(f"{found.base}/taxcard.php?id={bill['id']}")
        if resp.status >= 500:
            broken += 1
            if broken > max(2, len(late) // 2):
                raise TrusteeError(f"HTTP {resp.status} for {broken} of {len(late)} tax cards")
        page = resp.content.decode("utf-8", "replace")
        writer.writerow({
            "Bill": f"{bill['year']}-{bill['receipt']}", "Receipt": bill["receipt"],
            "Tax Year": bill["year"], "Status": bill["status"],
            "Property Address": bill["address"], "Amount Due": f"{_money(bill['due']):.2f}",
            "Lien Date": f"{bill['year']}-01-01",
            "As Of": found.updated.isoformat() if found.updated else "",
            **(tax_card(page, bill) if resp.status < 500 else listed_only(bill)),
        })  # fmt: skip
    return Export(out.getvalue().encode(), hidden=unseen)
