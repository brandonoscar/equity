"""DEVNET wEdge property tax inquiry sites: a county's whole parcel list from the parcel search.

    GET  <url>/                              the search form
    POST <url>/Search/ExecuteParcelSearch    property_key: a parcel number's first characters
    GET  <url>/Search/ExportClientsListToCSV the session's last search, all of it, as CSV:
                                             Year, Property Account Number, Owner, Address, Type

A parcel is listed once, with the last tax year it was on the roll. The current roll is the year
most parcels carry; a number last on an older roll was split, joined or closed, and is dropped, and
one already on the next year's roll (a new split) is kept.

Only the search is read. robots.txt disallows the property pages (/parcel/*, /taxbill), which hold
the mailing address, values, tax due, tax sales and sales history; the search result link shows the
same page under a path that is not listed, and is not used to get round the rule.

Most wEdge sites carry a CAPTCHA and are out: 46 of the 48 IL and NV sites read on 2026-12-23. This
reader refuses a search page that has one, so it stops if a county turns it on.

Used by equity.adapters.csv_parcels (`csv.wedge_search`).
"""

from __future__ import annotations

import csv
import html
import io
import re
from collections import Counter
from collections.abc import Sequence

from equity.adapters.gsa_search import Client
from equity.adapters.http import Response

HEADER = ["Year", "Property Account Number", "Owner", "Address", "Type"]
FIELDS = ["Parcel", "Year", "Owner", "Site Address", "Site City"]
SEARCH = "/Search/ExecuteParcelSearch"
EXPORT = "/Search/ExportClientsListToCSV"
_FORM = re.compile(rf'(?s)action="{SEARCH}".*?</form>')
_NAME = re.compile(r'<input\b[^>]*\bname="([^"]+)"')
_CAPTCHA = re.compile(r"captcha|turnstile", re.IGNORECASE)
NONE_FOUND = "No Results Found"


class WedgeSearchError(ValueError):
    """The site did not answer as the search does: nothing is loaded."""


def _page(resp: Response, what: str) -> str:
    if resp.status != 200:
        raise WedgeSearchError(f"{what}: HTTP {resp.status} from {resp.url}")
    return resp.content.decode("utf-8-sig", errors="replace")


def split_address(cell: str, cities: Sequence[str]) -> tuple[str, str]:
    """(street, city) of '857 4TH ST CHARLESTON', by the config's city names. Some counties print
    the municipality, then the postal city, after two spaces ('9 HOLCOMB RD  HILLCREST ROCHELLE',
    'BYRON BYRON'): the postal city is kept. A street with no house number is no address."""
    names = sorted(cities, key=len, reverse=True)

    def strip(text: str) -> tuple[str, str]:
        hit = next((n for n in names if text == n or text.endswith(f" {n}")), "")
        return (text[: len(text) - len(hit)].strip(), hit) if hit else (text, "")

    street, _, tail = cell.strip().rpartition("  ")
    rest, city = strip(" ".join(tail.split()))
    if street and city:
        while rest and strip(rest)[1]:
            rest = strip(rest)[0]
    if not street or rest:  # not a street and then only city names
        street, city = strip(" ".join(cell.split()))
        while city and street.endswith(f" {city}"):
            street = street[: -len(city)].strip()
    street = " ".join(street.split())
    return (street if street[:1].isdigit() else ""), city


def export_parcels(client: Client, url: str, prefixes: Sequence[str], cities: Sequence[str]
                   ) -> bytes:  # fmt: skip
    """Every current parcel whose number starts with one of `prefixes`, as CSV."""
    base = url.rstrip("/")
    page = _page(client.get(f"{base}/"), "search page")
    form = _FORM.search(page)
    if form is None:
        raise WedgeSearchError("no parcel search form")
    if _CAPTCHA.search(page):
        raise WedgeSearchError("the search page carries a CAPTCHA: this county is out")
    blank = {html.unescape(name): "" for name in _NAME.findall(form.group(0))}
    if "property_key" not in blank:
        raise WedgeSearchError("the search form has no property_key")
    found: dict[str, dict[str, str]] = {}
    for prefix in prefixes:
        fields = {**blank, "search_tab": "parcel-search", "property_key": prefix}
        shown = _page(client.post_form(base + SEARCH, fields), f"search {prefix}")
        if NONE_FOUND in shown:
            raise WedgeSearchError(f"no parcel number starts with {prefix}")
        text = _page(client.get(base + EXPORT), f"export {prefix}")
        rows = csv.DictReader(io.StringIO(text, newline=""))
        if rows.fieldnames != HEADER:
            raise WedgeSearchError(f"export columns changed: {rows.fieldnames}")
        for r in rows:
            key = r["Property Account Number"].strip()
            if not key.startswith(prefix) or key in found:
                raise WedgeSearchError(f"the export for {prefix} is not that search's")
            found[key] = r
    years = Counter(r["Year"] for r in found.values()).most_common(1)
    if not years or not re.fullmatch(r"20\d\d", years[0][0]):
        raise WedgeSearchError(f"no current roll year in {len(found)} parcels")
    current = years[0][0]
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, FIELDS)
    writer.writeheader()
    for key, r in found.items():
        if r["Year"] >= current and r["Type"] == "Parcel":
            street, city = split_address(r["Address"], cities)
            writer.writerow(
                {
                    "Parcel": key,
                    "Year": r["Year"],
                    "Owner": " ".join(r["Owner"].split()),
                    "Site Address": street,
                    "Site City": city,
                }
            )
    return out.getvalue().encode()
