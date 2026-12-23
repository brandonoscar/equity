"""GSA Corp. records search (`<county>-search.gsacorp.io`): one search, exported as one CSV.

Government Software Assurance Corp. (GSA) hosts the public search of county assessors and
treasurers: parcels, sales and property tax accounts. A search's results page links an export of
every result, so a county's delinquent tax accounts, or a year of its sales, are three requests:

    GET  <url>/                      the search page: each form carries a session `token`
    POST <url>/search/tax            type=t and the form's fields (tax accounts), or
         <url>/search/adv            type=s (sales) or r (parcels): a results page,
                                      '(396 results, page 1 of 7)'
    GET  <url>/export/adv/<t|s|r>     the session's last search, all of it, as CSV

The export answers for the search the session made last, so it is checked against the count on the
results page: accounts for a tax search (an account with several bills has several rows), rows for a
sales search. A different count raises, so a cut-off or wrong file never loads. No limit was
met (82,583 sales in one file on 2026-12-22).

Some counties' sales export is an empty file though the search finds sales (Eureka NV; Gilchrist,
Suwannee and Wakulla FL on 2026-12-22). For those (`read: pages`) the results pages are read
instead, 60 rows each, GET <url>/search/adv/s/<page>, into the export's own column names.
There the count can include a sale no page lists (Eureka counts 26 for 2022-06-06 and lists 25): if
every page before the last one with rows is full and at most MAX_HIDDEN of the count is missing,
the rows are kept and the shortfall is returned, to be recorded as a data_issue.

Amount filters are read as whole dollars: a minimum of 0.01 is read as 0 and returns every account.

Used by equity.adapters.liens (`api: gsa_export`) and, for a county's whole roll (parcels, owners,
mailing addresses, values), equity.adapters.csv_parcels (`csv.gsa_search`).

Not every county allows it: robots.txt disallows the search for Garfield, Logan and Sedgwick CO, and
Pueblo CO's terms prohibit commercial use without written permission (read 2026-12-22;
docs/sources/vendor-platforms.md has the rest).
"""

from __future__ import annotations

import csv
import html
import io
import re
from collections.abc import Mapping
from datetime import datetime
from typing import NamedTuple, Protocol

from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import PoliteClient, Response

SEARCH = {"t": "/search/tax", "s": "/search/adv"}
PARCEL = "Property ID"
ACCOUNT = "Account ID"  # what a tax search counts
COUNT = re.compile(r"\(([\d,]+) results?\b")
NONE_FOUND = "No records found."
FIELD = re.compile(r"<input\b[^>]*?\bname=\"(query\[[^\"]+)\"", re.DOTALL)
TOKEN = re.compile(r"name=\"token\"\s+value=\"([^\"]+)\"")


MIN_INTERVAL_S = 2.0
PAGE_ROWS = 60
BOOK_PAGE = re.compile(r"(\w+)/(\w+)")  # '2500/9' in place of an instrument number
MAX_HIDDEN = 0.03  # share of a paged search's count that may be listed on no page (or 2 rows)


PAGES = re.compile(r"\bpage 1 of (\d+)\)")
# results page header -> export column; Grantor and Grantee share a cell in some counties
PAGE_COLUMNS = {"Property ID": "Property ID", "Price": "Sale Price", "Grantor": "Seller Name",
                "Grantee": "Buyer Name"}  # fmt: skip
PAGE_FIELDS = ("Property ID", "Sale Date", "Sale Price", "Instrument Number", "Book", "Page",
               "Instrument Code", "Instrument Description", "Seller Name", "Buyer Name",
               "qu_cd", "qu_dscr", "Reason Code", "Reason Description")  # fmt: skip


class Export(NamedTuple):
    """The results as CSV bytes (b'' for none) and how many the search counted but did not list."""

    content: bytes
    hidden: int = 0


class GsaSearchError(ValueError):
    """The site did not answer as the search does: nothing is loaded."""


class Client(Protocol):
    def get(self, url: str) -> Response: ...
    def post_form(self, url: str, fields: Mapping[str, str]) -> Response: ...


def session_client(user_agent: str) -> PoliteClient:
    """A client that keeps the search page's session cookie: the token belongs to it, and the
    export answers for the session's last search."""
    t = CookieTransport()
    return PoliteClient(min_interval_s=MIN_INTERVAL_S, timeout_s=120.0, user_agent=user_agent,
                        transport=t.get, post_transport=t.post)  # fmt: skip


def _page(resp: Response, what: str) -> str:
    if resp.status != 200:
        raise GsaSearchError(f"{what}: HTTP {resp.status} from {resp.url}")
    return resp.content.decode("utf-8", errors="replace")


def export_parcels(client: Client, url: str, search: Mapping[str, str]) -> bytes:
    """Every parcel of an advanced search ("Find Parcels") as CSV, one row per parcel. The search
    needs at least one filter. Its count is of results, and a parcel can be several (20 results,
    18 parcels), so the file can only be checked to hold no more parcels than that, each once."""
    base = url.rstrip("/")
    form = search_form(_page(client.get(f"{base}/"), "search page"), "s") | {"type": "r"}
    unknown = sorted(set(search) - set(form))
    if unknown or not any(search.values()):
        raise GsaSearchError(f"a parcel search needs a filter the form has, not {unknown}")
    found = COUNT.search(_page(client.post_form(base + SEARCH["s"], {**form, **search}), "search"))
    if found is None:
        raise GsaSearchError("results page without a count")
    resp = client.get(f"{base}/export/adv/r")
    text = _page(resp, "export").removeprefix("\ufeff")
    ids = [r.get(PARCEL) for r in csv.DictReader(io.StringIO(text, newline=""))]
    if not ids or len(ids) != len(set(ids)) or len(ids) > int(found.group(1).replace(",", "")):
        raise GsaSearchError(f"export holds {len(ids)} rows for a search of {found.group(1)}")
    return resp.content


def search_form(page: str, kind: str) -> dict[str, str]:
    """The search form's fields, all blank, with its token."""
    m = re.search(rf"<form\b[^>]*action=\"{SEARCH[kind]}\".*?</form>", page, re.DOTALL)
    token = TOKEN.search(m.group(0)) if m else None
    if m is None or token is None:
        raise GsaSearchError(f"no {SEARCH[kind]} form with a token on the search page")
    fields = {html.unescape(name): "" for name in FIELD.findall(m.group(0))}
    return {**fields, "token": html.unescape(token.group(1)), "type": kind}


def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", fragment)).split())


def _coded(cell: str) -> tuple[str, str]:
    """('WD', 'Warranty Deed') of <abbr title="Warranty Deed">WD</abbr>."""
    m = re.search(r'(?s)<abbr title="([^"]*)"\s*>([^<]*)', cell)
    return (_text(m.group(2)), _text(m.group(1))) if m else ("", "")


def sales_rows(page: str) -> list[dict[str, str]]:
    """The sales on one results page, under the export's column names."""
    m = re.search(r"(?s)<thead>(.*?)</thead>\s*<tbody>(.*?)</tbody>", page)
    if m is None:
        raise GsaSearchError("results page without a table")
    heads = [_text(h) for h in re.findall(r"(?s)<th\b[^>]*>(.*?)</th>", m.group(1))]
    needed = {"Instrument / Official Record", "Sale Date", "Property ID", "Price"}
    both = "Grantor / Grantee" in heads
    if not needed <= set(heads) or not (both or {"Grantor", "Grantee"} <= set(heads)):
        raise GsaSearchError(f"results columns changed: {heads}")
    rows = []
    for tr in re.findall(r"(?s)<tr\b[^>]*>(.*?)</tr>", m.group(2)):
        cells = dict(zip(heads, re.findall(r"(?s)<td\b[^>]*>(.*?)</td>", tr), strict=True))
        row = dict.fromkeys(PAGE_FIELDS, "")
        for head, name in PAGE_COLUMNS.items():
            row[name] = _text(cells.get(head, ""))
        row["Property ID"] = row["Property ID"].split(" [")[0].strip()
        row["Sale Price"] = row["Sale Price"].replace("$", "").replace(",", "")
        day = _text(cells["Sale Date"])
        row["Sale Date"] = (
            datetime.strptime(f"{day} +0000", "%b %d, %Y %z").date().isoformat() if day else ""
        )
        doc = cells["Instrument / Official Record"]
        row["Instrument Code"], row["Instrument Description"] = _coded(doc)
        row["Instrument Number"] = _text(re.sub(r"(?s)<abbr\b.*?</abbr>", "", doc))
        if cited := BOOK_PAGE.fullmatch(row["Instrument Number"]):
            row["Instrument Number"] = ""
            row["Book"], row["Page"] = cited.groups()
        row["qu_cd"], row["qu_dscr"] = _coded(cells.get("QU", ""))
        row["Reason Code"], row["Reason Description"] = _coded(cells.get("Reason", ""))
        if both:
            for title, name in (("Grantor", "Seller Name"), ("Grantee", "Buyer Name")):
                hit = re.search(rf'(?s)<span title="{title}">(.*?)</span>',
                                cells["Grantor / Grantee"])  # fmt: skip
                row[name] = _text(hit.group(1)) if hit else ""
        rows.append(row)
    return rows


def _read_pages(client: Client, base: str, first: str, want: int) -> Export:
    pages = PAGES.search(first)
    if pages is None:
        raise GsaSearchError("results page without a page count")
    last = int(pages.group(1))
    rows = sales_rows(first)
    for n in range(2, last + 1):
        page = _page(client.get(f"{base}{SEARCH['s']}/s/{n}"), f"page {n}")
        if "<table" not in page and "Search Results" in page:
            continue  # past the end: the count's unlisted sales made too many pages
        if len(rows) != PAGE_ROWS * (n - 1):
            raise GsaSearchError(f"page {n - 1} of {last} is not full")
        rows += sales_rows(page)
    if not 0 <= want - len(rows) <= max(2, want * MAX_HIDDEN):
        raise GsaSearchError(f"the pages hold {len(rows)} results, the search found {want}")
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, PAGE_FIELDS)
    writer.writeheader()
    writer.writerows(rows)
    return Export(out.getvalue().encode(), want - len(rows))


def export_csv(client: Client, url: str, kind: str, search: Mapping[str, str],
               *, pages: bool = False) -> Export:  # fmt: skip
    """Every result of one search as CSV. With `pages`
    (sales only) they are read from the results pages, for a site whose export is empty."""
    base = url.rstrip("/")
    form = search_form(_page(client.get(f"{base}/"), "search page"), kind)
    unknown = sorted(set(search) - set(form))
    if unknown:
        raise GsaSearchError(f"the search form has no field {unknown}")
    page = _page(client.post_form(base + SEARCH[kind], {**form, **search}), "search")
    found = COUNT.search(page)
    if found is None:
        if NONE_FOUND in page:
            return Export(b"")
        raise GsaSearchError("results page without a count")
    want = int(found.group(1).replace(",", ""))
    if pages:
        return _read_pages(client, base, page, want)
    resp = client.get(f"{base}/export/adv/{kind}")
    text = _page(resp, "export").removeprefix("\ufeff")
    rows = list(csv.DictReader(io.StringIO(text, newline="")))
    got = len({r.get(ACCOUNT) for r in rows}) if kind == "t" else len(rows)
    if got != want:
        raise GsaSearchError(f"export holds {got} results, the search found {want}")
    return Export(resp.content)
