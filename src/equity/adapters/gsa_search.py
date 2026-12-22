"""GSA Corp. records search (`<county>-search.gsacorp.io`): one search, exported as one CSV.

Government Software Assurance Corp. (GSA) hosts the public search of county assessors and
treasurers: parcels, sales and property tax accounts. A search's results page links an export of
every result, so a county's delinquent tax accounts, or a year of its sales, are three requests:

    GET  <url>/                      the search page: each form carries a session `token`
    POST <url>/search/tax            type=t and the form's fields (tax accounts), or
         <url>/search/adv            type=s (sales): a results page, '(396 results, page 1 of 7)'
    GET  <url>/export/adv/<t|s>      the session's last search, all of it, as CSV

The export answers for the search the session made last, so it is checked against the count on the
results page: accounts for a tax search (an account with several bills has several rows), rows for a
sales search. A different count raises, so a cut-off or wrong file never loads. No limit was
met (82,583 sales in one file on 2026-12-22).

Amount filters are read as whole dollars: a minimum of 0.01 is read as 0 and returns every account.

Used by equity.adapters.liens (`api: gsa_export`). Not every county allows it: robots.txt
disallows the search for Garfield, Logan and Sedgwick CO, and Pueblo CO's terms prohibit commercial
use without written permission (read 2026-12-22).
"""

from __future__ import annotations

import csv
import html
import io
import re
from collections.abc import Mapping
from typing import Protocol

from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import PoliteClient, Response

SEARCH = {"t": "/search/tax", "s": "/search/adv"}
ACCOUNT = "Account ID"  # what a tax search counts
COUNT = re.compile(r"\(([\d,]+) results?\b")
NONE_FOUND = "No records found."
FIELD = re.compile(r"<input\b[^>]*?\bname=\"(query\[[^\"]+)\"", re.DOTALL)
TOKEN = re.compile(r"name=\"token\"\s+value=\"([^\"]+)\"")


MIN_INTERVAL_S = 2.0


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


def search_form(page: str, kind: str) -> dict[str, str]:
    """The search form's fields, all blank, with its token."""
    m = re.search(rf"<form\b[^>]*action=\"{SEARCH[kind]}\".*?</form>", page, re.DOTALL)
    token = TOKEN.search(m.group(0)) if m else None
    if m is None or token is None:
        raise GsaSearchError(f"no {SEARCH[kind]} form with a token on the search page")
    fields = {html.unescape(name): "" for name in FIELD.findall(m.group(0))}
    return {**fields, "token": html.unescape(token.group(1)), "type": kind}


def export_csv(client: Client, url: str, kind: str, search: Mapping[str, str]) -> bytes:
    """Every result of one search as CSV bytes; b'' when the search finds none."""
    base = url.rstrip("/")
    form = search_form(_page(client.get(f"{base}/"), "search page"), kind)
    unknown = sorted(set(search) - set(form))
    if unknown:
        raise GsaSearchError(f"the search form has no field {unknown}")
    page = _page(client.post_form(base + SEARCH[kind], {**form, **search}), "search")
    found = COUNT.search(page)
    if found is None:
        if NONE_FOUND in page:
            return b""
        raise GsaSearchError("results page without a count")
    want = int(found.group(1).replace(",", ""))
    resp = client.get(f"{base}/export/adv/{kind}")
    text = _page(resp, "export").removeprefix("\ufeff")
    rows = list(csv.DictReader(io.StringIO(text, newline="")))
    got = len({r.get(ACCOUNT) for r in rows}) if kind == "t" else len(rows)
    if got != want:
        raise GsaSearchError(f"export holds {got} results, the search found {want}")
    return resp.content
