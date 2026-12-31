"""Virginia commissioners of the revenue, "View Property Cards" (BAI software): the owner of
record of every parcel card. One YAML per county in config/property_cards/.

    GET  ViewPropertyCards/webform1.aspx   forwards to a disclaimer in some counties
    POST TXdisclaimer/Webform1.aspx        accepts it, for the session
    POST ViewPropertyCards/webform1.aspx   'Map ID', then the start of a map number: the cards
                                           whose number starts so, 25 a page, each with its
                                           owner, property address, map number and card number

A county is read one first character at a time (`PREFIXES`; the software pads some counties' map
numbers on the left with a space, which is one of them), page after page. The page links are
followed in order, and a page that does not carry the number asked for stops the load.

The map number is written as `va_treasurer.parcel_id` writes it, so a parcel here has the same
parcel_uid as in the county's va.<county>.delinquent_taxes list. The site prints one name per
card, cut at its column width. The card itself (values, mailing address) is a page of its own
per parcel and is not opened. The site prints no date: a row is what it showed on the day read.

A county without property cards (`accounts:` in its config, the last known account number) is read
from its treasurer's Real Estate Public Inquiry instead, account by account: the owner and map
number on the newest ticket (va_treasurer.export_owners). An account whose newest ticket is more
than OLD years back is left out: its parcel was split or merged away since.

Config keys: source_id, county_fips, url (the folder that holds ViewPropertyCards), split_map
(see va_treasurer.parcel_id), terms.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, ClassVar

import yaml

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.gsa_search import Client, session_client
from equity.adapters.http import USER_AGENT
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import norm_parcel_id, normalized_address
from equity.adapters.va_treasurer import _form, _page, _text, export_owners, parcel_id
from equity.adapters.va_treasurer import partitions as account_blocks
from equity.config import CONFIG_DIR
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

PREFIXES = " 0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
HEAD = ("", "Name", "Property Address", "Map ID", "Seq.")
FIELDS = ("Name", "Property Address", "Map ID", "Seq")
NONE_FOUND = "NO RECORDS FOUND"
MAX_PAGES = 4000
OLD = 2


class PropertyCardError(ValueError):
    """The site did not answer as the card search does: nothing is loaded."""


def cards(page: str) -> list[dict[str, str]]:
    """The cards on one results page."""
    if NONE_FOUND in page:
        return []
    heads = tuple(_text(h) for h in re.findall(r"(?is)<th\b[^>]*>(.*?)</th>", page))
    if heads != HEAD:
        if (card := single_card(page)) is not None:
            return [card]
        raise PropertyCardError(f"not the card list: {heads}")
    out = []
    for row in re.findall(r"(?is)<tr\b[^>]*>(.*?)</tr>", page):
        cells = re.findall(r"(?is)<td\b[^>]*>(.*?)</td>", row)
        if len(cells) == len(HEAD) and "'select$" in html.unescape(cells[0]):
            out.append(dict(zip(FIELDS, (_text(c) for c in cells[1:]), strict=True)))
    if not out:
        raise PropertyCardError("a card list without cards")
    return out


def single_card(page: str) -> dict[str, str] | None:
    """The card itself: the site opens it, without a list, when the search finds only one."""
    found = {k: re.search(rf'(?is)<span id="{k}"[^>]*>(.*?)</span>', page)
             for k in ("lblName", "lblAddress", "lblMapNum")}  # fmt: skip
    name, street, number = (_text(m.group(1)) if m else "" for m in found.values())
    if not (name and number):
        return None
    return dict(zip(FIELDS, (name, street, number, "1"), strict=True))


def page_number(page: str) -> int:
    """The number of the page shown: the one the pager prints without a link."""
    if "'Page$" not in html.unescape(page):
        return 1
    m = re.search(r"<span>(\d+)</span>", page)
    if m is None:
        raise PropertyCardError("the pager shows no current page")
    return int(m.group(1))


def _open_search(client: Client, base: str) -> dict[str, str]:
    """The fields of the map-number search form, after the disclaimer."""
    start = f"{base}/ViewPropertyCards/webform1.aspx"
    page = _page(client.get(start))
    m = re.search(r'name="btnAccept" value="([^"]*)"', page)
    if m:
        accept = {**_form(page), "btnAccept": html.unescape(m.group(1))}
        page = _page(client.post_form(f"{base}/TXdisclaimer/Webform1.aspx", accept))
    if 'name="btnMapNum"' not in page:
        raise PropertyCardError("no map number search")
    page = _page(client.post_form(start, {**_form(page), "btnMapNum": "Map ID"}))
    if 'name="txtGlobalMapSearch"' not in page:
        raise PropertyCardError("no map number field")
    return {**_form(page), "btnContinue": "Continue"}


def read_prefix(client: Client, base: str, prefix: str, limit: int = 0) -> list[dict[str, str]]:
    """Every card whose map number starts with the prefix, in the site's order."""
    base = base.rstrip("/")
    url = f"{base}/ViewPropertyCards/webform1.aspx"
    page = _page(client.post_form(url, {**_open_search(client, base),
                                        "txtGlobalMapSearch": prefix}))  # fmt: skip
    out = cards(page)
    number = 1
    while f"'Page${number + 1}'" in html.unescape(page):
        if limit and len(out) >= limit:
            return out[:limit]
        if number >= MAX_PAGES:
            raise PropertyCardError(f"{prefix!r}: more than {MAX_PAGES} pages")
        number += 1
        page = _page(client.post_form(url, {**_form(page), "__EVENTTARGET": "gvResults",
                                            "__EVENTARGUMENT": f"Page${number}"}))  # fmt: skip
        if page_number(page) != number:
            raise PropertyCardError(f"{prefix!r}: asked for page {number}, "
                                    f"got {page_number(page)}")  # fmt: skip
        out += cards(page)
    return out[:limit] if limit else out


class PropertyCards(Adapter):
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "html"
    pii_fields: ClassVar[tuple[str, ...]] = ("Name", "Property Address")
    config: ClassVar[Mapping[str, Any]]

    def __init__(self, client: Client | None = None) -> None:
        self._client = client

    def source_row(self) -> Mapping[str, Any]:
        t = self.config["terms"]
        return {
            "source_id": self.source_id,
            "kind": "assessor",
            "jurisdiction": self.config["county_fips"],
            "access_method": self.access_method,
            "base_url": self.config["url"],
            "terms_url": t["url"],
            "terms_summary": f"{t['summary']} | values: none (owner and property address only)",
            "terms_checked_on": str(t["checked_on"]),
            "robots_checked_on": str(t["robots_checked_on"]),
            "cost_model": t["cost_model"],
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        for p in PREFIXES:
            yield {"prefix": p.strip() or "space"}

    def fetch(self, request: FetchRequest) -> Fetched:
        name = request.params["prefix"]
        prefix = " " if name == "space" else name
        if prefix not in PREFIXES or len(prefix) != 1:
            raise ValueError(f"bad map number prefix {name!r}")
        client = self._client or session_client(USER_AGENT)  # a session per partition
        rows = read_prefix(client, self.config["url"], prefix,
                           int(request.params.get("limit") or 0))  # fmt: skip
        return Fetched(self.source_id, f"{self.config['url']}/ViewPropertyCards?map={name}",
                       datetime.now(UTC), 200, canonical_json({"cards": rows}),
                       "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.record import pseudonym  # imports the registry: only when recording

        data = json.loads(content)
        for r in data["cards"]:
            for f in cls.pii_fields:
                if r[f].strip():
                    r[f] = pseudonym(f, r[f])
        return canonical_json(data)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        fips = str(self.config["county_fips"])
        observed = fetched.retrieved_at.astimezone(UTC).date()
        parcels: dict[str, list[dict[str, str]]] = {}
        for r in json.loads(fetched.content)["cards"]:
            if int(r.get("Tax Year") or observed.year) < observed.year - OLD:
                continue
            pin = norm_parcel_id(parcel_id(r["Map ID"], bool(self.config.get("split_map"))))
            if pin.strip("-0"):
                parcels.setdefault(pin, []).append(r)
        for pin, rows in parcels.items():
            uid = f"{fips}-{pin}"
            ctx = RecordContext(fetched, fips, pin, "parcel", rows)
            yield ctx.source_record()
            # One map number can carry cards of unrelated owners: both are printed, so both are
            # kept, but an address is only the parcel's when its cards agree on it.
            streets = {" ".join(s.split()) for r in rows
                       if (s := r.get("Property Address", "")).strip("0 ")}  # fmt: skip
            street = streets.pop() if len(streets) == 1 else None
            situs = normalized_address(street, None, "VA", None) if street else None
            if situs is not None:
                yield NormalizedRow("address", situs)
            yield ctx.fact("parcel", parcel_uid=uid, parid_raw=rows[0]["Map ID"],
                           situs_address_id=situs["address_id"] if situs else None,
                           land_use_code=None, land_use_desc=None, zoning=None)  # fmt: skip
            seen: set[str] = set()
            for r in rows:  # a parcel with several cards repeats its owner on each
                name = r["Name"]
                if not clean(name) or clean(name) in seen:
                    continue
                seen.add(clean(name))
                nc = classify(name)
                year = int(r.get("Tax Year") or observed.year)  # a ticket names that year's owner
                party_id = stable_id(self.source_id, pin, "owner", str(len(seen)), clean(name))
                yield ctx.fact("party", party_id=party_id, raw_name=name,
                               party_kind=nc.party_kind, org_form=nc.org_form,
                               org_name_norm=nc.org_name_norm, address_id=None)  # fmt: skip
                yield ctx.fact("owner_snapshot", parcel_uid=uid, owner_seq=len(seen),
                               party_id=party_id, deed_book=None, deed_page=None,
                               owner_type=None,
                               observed_on=min(observed, date(year, 12, 31)))  # fmt: skip

    def health(self) -> HealthReport:
        client = self._client or session_client(USER_AGENT)
        n = len(read_prefix(client, self.config["url"], "1", limit=25))
        return HealthReport(self.source_id, n == 25, datetime.now(UTC), f"{n} cards on a page")


class NewestTicketOwners(PropertyCards):
    """The same rows from the treasurer's tickets, for a county without property cards."""

    pii_fields: ClassVar[tuple[str, ...]] = ("Name",)

    def partitions(self) -> Iterator[dict[str, str]]:
        yield from account_blocks(int(self.config["accounts"]))

    def fetch(self, request: FetchRequest) -> Fetched:
        client = self._client or session_client(USER_AGENT)
        rows = export_owners(client, self.config["url"], request.params)
        return Fetched(self.source_id, f"{self.config['url']}/REPublicInquiry"
                       f"?accounts={request.params['from']}-{request.params.get('to', '')}",
                       datetime.now(UTC), 200, canonical_json({"cards": rows}),
                       "application/json")  # fmt: skip

    def health(self) -> HealthReport:
        client = self._client or session_client(USER_AGENT)
        n = len(export_owners(client, self.config["url"], {"from": "1", "to": "20", "limit": "1"}))
        return HealthReport(self.source_id, n == 1, datetime.now(UTC), f"{n} account read")


def property_card_adapters(root: Path | None = None) -> list[type[Adapter]]:
    out: list[type[Adapter]] = []
    for path in sorted((root or CONFIG_DIR / "property_cards").glob("*.yaml")):
        cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
        if cfg["source_id"] != path.stem:
            raise ValueError(f"{path.name}: source_id must be the file name")
        name = "".join(p.title() for p in re.split(r"[._]", cfg["source_id"]))
        base = NewestTicketOwners if "accounts" in cfg else PropertyCards
        out.append(type(name, (base,), {"source_id": cfg["source_id"], "config": cfg,
                                                 "__module__": __name__}))  # fmt: skip
    return out
