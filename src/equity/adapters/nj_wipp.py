"""New Jersey towns' tax pages on Edmunds' WIPP: tax sale certificates and overdue property tax.

One site serves every town, by its four-digit municipality code. The page is a GWT program that
asks the server in GWT's own text format, a POST of numbers and a string table:

    taxBlqIdSearch(town, key, '', forward)  20 accounts from a block/lot/qualifier key on
    getTaxAcct(town, key)                   one account

so a town is read by walking its accounts in block order. An account holds the owner and mailing
address, the property's location and class, two or more years of quarterly bills with what is
still owed, and the tax sale certificates open on the lot.

Rows are debts, never the roll of owners (the State publishes that list without names):
  certificate  one per tax sale certificate: its number, sale date, holder, the years and kinds of
               charge sold, the sale amount and the charges added since. Amount is the two
               together, as the page shows them: no interest or penalty, which the page says to
               ask the tax office for.
  tax          one per account and tax year with quarters unpaid more than GRACE days after
               their due date, $10 or more in all. Amount is those quarters' balance,
               Interest what the site adds.
An owner's name the town has blanked (Daniel's Law) is left blank, with the mailing address.

The settings call the page makes first (getParams) is never made: its answer carries the towns'
payment settings, which are nobody's business here.
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol

from equity.adapters.gsa_search import Export
from equity.adapters.http import Response

SMALL = 1000  # cents; a town may write off a balance under $10 (N.J.S.A. 40A:5-17.1)
GRACE = 10  # days after a due date before a quarter counts as overdue (N.J.S.A. 54:4-67)
SERVICE = "wipp.client.WippService"
# The version ids of the page's program, sent to every visitor; the layouts below belong to them.
POLICY = "D5E8FE1926F7761CD5A2EA6F4F52F53E"  # pragma: allowlist secret
PERMUTATION = "74CFD9D97640680C1F89AF1F018E6189"  # pragma: allowlist secret
STRING = "java.lang.String/2004016611"
FIELDS = ("Ref", "Kind", "Town", "Account", "Pin", "Block", "Lot", "Qualifier", "Owner",
          "Mail Line 1", "Mail Line 2", "Mail City", "Mail State", "Mail Zip", "Location", "Class",
          "Bankruptcy", "In Tax Sale", "Tax Year", "Date", "Amount", "Interest", "Certificate",
          "Sale Date", "Sale Amount", "Later Charges", "Charge Types", "Years In Sale",
          "Creditor", "Label")  # fmt: skip
# Each class's fields in the order sent: S a string, N a number, B a flag, O another object.
_U1, _U2 = "O" * 12 + "N" * 48 + "O" * 12 + "N" * 24, "O" * 12 + "N" * 45 + "O" * 9 + "N" * 18
LAYOUTS = {
    "wipp.client.TaxAcct/3843328572": "SSSSNSOSNSSOSOOSSSSNSSSSSSSSBNNOOSSSSNNNONN",
    "wipp.client.LienAcct/3408838471": "SSSNSSNNNNONS",
    "wipp.client.SpAssmtAcct/2369684592": "SSSNSONONONNSNNN",
    "wipp.client.SpChargesAcct/2450361322": "SNSSSNNNNNOONN",
    "wipp.client.UtilAcct/710951893": (
        "SNSSSNSNOONNONNONONNSNONNNN" + _U1 + "BNNOOSNSNOONNONNOSNNONNNN" + _U2
        + "BNNSSSSSSSNSOONSNOONNONNONONNSNNONNNN" + _U1 + "BNNNNSNOONNONNONONNSNONNNN" + _U1
        + "BNN"
    ),
}  # fmt: skip
OWNER_AT, LINE1_AT, LINE2_AT, CITY_AT, ZIP_AT = 21, 22, 23, 20, 24
KEY_AT, BILLS_AT, LIENS_AT, CLASS_AT, PLACE_AT = 5, 6, 14, 26, 27
BANKRUPT_AT, IN_SALE_AT = 4, 39
YES = 89  # 'Y'
# Block, its suffix, lot, its suffix, qualifier. A few suffixes are the town's own (Vineland's
# "1-2" for a second address on a lot); they are kept, and name no lot of the State's.
_KEY = re.compile(r"(?=.{29}$)([ \w]{5})(.{4})([ \w]{5})(.{4})(.{11})")


class WippError(ValueError):
    """The site did not answer as its own page expects: nothing is loaded."""


class Client(Protocol):
    def post_bytes(self, url: str, body: bytes, headers: Mapping[str, str]) -> Response: ...


def request(module: str, method: str, args: tuple[str | bool, ...]) -> bytes:
    """One call in GWT's request format (version 7)."""
    table = [module, POLICY, SERVICE, method]

    def at(text: str) -> str:
        if text not in table:
            table.append(text)
        return str(table.index(text) + 1)

    kinds = [at("Z" if isinstance(a, bool) else STRING) for a in args]
    values = [str(int(a)) if isinstance(a, bool) else at(a) for a in args]
    parts = ["7", "0", str(len(table)), *table, "1", "2", "3", "4", str(len(args)), *kinds]
    return ("|".join([*parts, *values]) + "|").encode()


def decode(text: str) -> Any:
    """The object in an answer: lists, texts, numbers, ISO dates, a class's fields as a tuple."""
    if not text.startswith("//OK["):
        raise WippError(f"the site answered {text[:120]!r}")
    # A long answer is cut in pieces that JavaScript joins again.
    body = text[4:].replace("].concat([", ",").replace('"+"', "")
    start = body.find('["')
    if start < 0:
        return None if re.match(r"\[0,\[\],", body) else _bad("no string table")
    end = body.rindex("]", 0, body.rindex("]"))
    tokens = re.findall(r"'[^']*'|[^,\[\]\s]+", body[:start])
    names = json.loads(re.sub(r"\\x([0-9A-Fa-f]{2})", r"\\u00\1", body[start : end + 1]))
    seen: list[Any] = []

    def number() -> int:
        return int(tokens.pop())

    def string() -> str:
        n = number()
        return str(names[n - 1]) if n > 0 else ""

    def value(kind: str) -> Any:
        if kind == "O":
            return thing()
        if kind == "S":
            return string()
        token = tokens.pop()
        return token if token.startswith("'") else float(token) if "." in token else int(token)

    def thing() -> Any:
        n = number()
        if n <= 0:
            return seen[-n - 1] if n else None
        name, at = names[n - 1], len(seen)
        seen.append(None)
        out: Any
        if name.startswith("java.util.ArrayList/"):
            out = [thing() for _ in range(number())]
        elif name == STRING:
            out = string()
        elif name.startswith("java.lang.Integer/"):
            out = number()
        elif name.startswith("wipp.client.Day/"):
            day, month, year = number(), number(), number()
            out = f"{year:04d}-{month:02d}-{day:02d}"
        elif name in LAYOUTS:
            out = (name, *(value(k) for k in LAYOUTS[name]))
        else:
            _bad(f"an unknown kind of record: {name}")
        seen[at] = out
        return out

    try:
        found = thing()
    except (IndexError, ValueError) as err:
        raise WippError(f"the answer does not fit the known layout: {err}") from err
    return found if not tokens else _bad(f"{len(tokens)} values left over")


def _bad(why: str) -> Any:
    raise WippError(why)


def split_key(key: str) -> tuple[str, str, str]:
    """'  264  02    6  02           ' -> ('264.02', '6.02', ''), as the State's PAMS_PIN has it."""
    m = _KEY.fullmatch(key)
    if m is None:
        raise WippError(f"not a block/lot/qualifier key: {key!r}")
    block, block_sub, lot, lot_sub, qualifier = (x.strip() for x in m.groups())
    return (block + (f".{block_sub}" if block_sub else ""),
            lot + (f".{lot_sub}" if lot_sub else ""), qualifier)  # fmt: skip


def block_key(block: str) -> str:
    """The key just before every lot of a block: '264.02' -> '  264  02' and spaces."""
    whole, _, sub = block.partition(".")
    return f"{whole:>5}{sub:>4}".ljust(29) if block else ""


def money(cents: int) -> str:
    return f"{'-' if cents < 0 else ''}{abs(cents) // 100}.{abs(cents) % 100:02d}"


def _city_state(text: str) -> tuple[str, str]:
    """'EDISON, NJ' -> ('EDISON', 'NJ'); a line that does not end in a state stays whole."""
    line = " ".join(text.split())
    m = re.fullmatch(r"(.+?),? ([A-Z]{2})", line)
    return (m.group(1), m.group(2)) if m else (line, "")


def debts(
    town: str, account: tuple[Any, ...], today: date, collector: str = ""
) -> list[dict[str, str]]:
    """The certificates and overdue years of one account."""
    a = account[1:]
    key = a[KEY_AT]
    block, lot, qualifier = split_key(key)
    pin = "_".join(x for x in (town, block, lot, qualifier) if x)
    owner = " ".join(a[OWNER_AT].split())
    hidden = not owner or re.search(r"REDACT|DANIEL'?S LAW", owner, re.IGNORECASE)
    city, state = _city_state(a[CITY_AT])
    base = {
        "Town": town, "Account": a[0].strip(), "Pin": pin, "Block": block, "Lot": lot,
        "Qualifier": qualifier, "Owner": "" if hidden else owner,
        "Mail Line 1": "" if hidden else " ".join(a[LINE1_AT].split()),
        "Mail Line 2": "" if hidden else " ".join(a[LINE2_AT].split()),
        "Mail City": "" if hidden else city.strip(), "Mail State": "" if hidden else state,
        "Mail Zip": "" if hidden else a[ZIP_AT].strip(),
        "Location": " ".join(a[PLACE_AT].split()), "Class": a[CLASS_AT].strip(),
        "Bankruptcy": "Y" if a[BANKRUPT_AT] == YES else "",
        "In Tax Sale": "Y" if a[IN_SALE_AT] == YES else "",
    }  # fmt: skip
    out = []
    for lien in a[LIENS_AT] or ():
        _, _key, number, _town, _, holder, kinds, _, _, _, sold, on, later, years = lien
        number, years = " ".join(number.split()), years.strip()
        out.append({**base, "Kind": "certificate", "Ref": f"{pin}-C-{number}-{on}", "Date": on,
                    "Amount": money(sold + later), "Certificate": number, "Sale Date": on,
                    "Sale Amount": money(sold), "Later Charges": money(later),
                    "Charge Types": " ".join(kinds.split()), "Creditor": " ".join(holder.split()),
                    "Label": "Tax sale certificate",
                    "Years In Sale": " ".join(re.findall(r"\d{4}", years))})  # fmt: skip
    late = (today - timedelta(days=GRACE)).isoformat()
    for year in a[BILLS_AT] or ():
        owed = [q for q in year if q[4] > 0 and q[1] < late]
        if sum(q[4] for q in owed) >= SMALL:
            out.append({**base, "Kind": "tax", "Ref": f"{pin}-T-{owed[0][0]}",
                        "Tax Year": owed[0][0], "Date": min(q[1] for q in owed),
                        "Amount": money(sum(q[4] for q in owed)),
                        "Interest": money(sum(q[5] for q in owed)), "Creditor": collector,
                        "Label": "Unpaid property tax"})  # fmt: skip
    return out


class Town:
    """One town's accounts on the site."""

    def __init__(self, client: Client, base: str, town: str) -> None:
        self.client, self.town = client, town
        self.module = f"{base.rstrip('/')}/wipp/"

    def _ask(self, method: str, *args: str | bool) -> Any:
        resp = self.client.post_bytes(
            self.module + "wipp", request(self.module, method, (self.town, *args)),
            {"Content-Type": "text/x-gwt-rpc; charset=utf-8", "X-GWT-Permutation": PERMUTATION,
             "X-GWT-Module-Base": self.module})  # fmt: skip
        if resp.status != 200:
            raise WippError(f"HTTP {resp.status} from {resp.url}")
        return decode(resp.content.decode("utf-8", errors="replace"))

    def keys(self, start: str = "", end: str = "") -> Iterator[str]:
        """Account keys in the site's order, from block `start` up to but not in block `end`."""
        last, stop = block_key(start), block_key(end)
        while True:
            found = [row[0] for row in self._ask("taxBlqIdSearch", last, "", True) or ()]
            found = found[1:] if found[:1] == [last] else found  # a page repeats its start
            for key in found:
                if key <= last:
                    raise WippError(f"the accounts are out of order at {key!r}")
                if stop and key > stop:
                    return
                yield key
                last = key
            if not found:
                return

    def account(self, key: str) -> tuple[Any, ...]:
        found = self._ask("getTaxAcct", key)
        if not isinstance(found, tuple) or found[KEY_AT + 1] != key:
            raise WippError(f"asked for account {key!r}, got another")
        return found


def partitions(starts: list[str]) -> list[dict[str, str]]:
    """Runs of blocks: from each start up to the next one, the last with no end."""
    return [{"from": s, "to": e} for s, e in zip(starts, [*starts[1:], ""], strict=True)]


def export_debts(
    client: Client, base: str, town: str, params: Mapping[str, str], collector: str = "",
    today: date | None = None,
) -> Export:  # fmt: skip
    """The debts in a run of blocks, as CSV; `limit` stops after that many. collector is owed the
    tax; a certificate's holder is owed the certificate."""
    site, now = Town(client, base, town), today or datetime.now(UTC).date()
    limit, count = int(params.get("limit") or 0), 0
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, FIELDS, restval="", lineterminator="\n")
    writer.writeheader()
    for key in site.keys(params.get("from", ""), params.get("to", "")):
        for row in debts(town, site.account(key), now, collector):
            writer.writerow(row)
            count += 1
        if limit and count >= limit:
            break
    return Export(out.getvalue().encode() if count else b"")
