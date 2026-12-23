"""A public table on a FAST Enterprises taxpayer portal ('/tap/_/'), read page by page.

Used for Oregon's delinquent taxpayer list (or.dor.delinquent_taxpayers). No login: the link
opens a guest session, and the page's own script then makes two kinds of request:

    GET  /tap/_/?Link=<name>       the shell: session cookie, version token (setVerLast)
    GET  /tap/_/?Load=1&...        JSON whose `manager` html holds the first page of the table
    POST /tap/_/SelectTablePage    TABLE_VIEW__ (table id), TABLE_PAGE__ (1..n): JSON `html`

Each reply's Fast-Ver-Last header is the token the next request must carry. The portal names a
CAPTCHA vendor in its settings on every page ('captchaType'); that is not a challenge. A reply
that does hold one (a CAPTCHA element or script), or that is not the expected JSON, stops the
read: it is never answered or worked around.
"""

from __future__ import annotations

import json
import re
import time
import urllib.parse
import uuid
from collections.abc import Mapping
from html import unescape
from typing import Any

from equity.adapters.http import AccessDenied, PoliteClient
from equity.adapters.tyler_selfservice import SessionTransport

_VER = re.compile(r"setVerLast\('([^']+)',\s*'([^']+)'\)")
_CHALLENGE = re.compile(r"data-sitekey|class=\"[^\"]*h-captcha|class=\"[^\"]*g-recaptcha|"
                        r"<(?:script|iframe)[^>]*captcha", re.I)  # fmt: skip
_TABLE = re.compile(
    r"<table id=\"([^\"]+)\"[^>]*\bDocPagedTable\b[^>]*data-fast-rowcount=\"(\d+)\""
)
_ROW = re.compile(r"<tr data-row=\"\d+\" id=\"([^\"]+)-\d+\"[^>]*>(.*?)</tr>", re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_PAGES = re.compile(r"\b\d+ of (\d+)\b")


class TapError(RuntimeError):
    """The portal's reply is not the table this module reads."""


def table_page(html: str) -> tuple[str, int, int, list[list[str]]]:
    """(table id, row count, page count, rows of cell text) of the paged table in `html`."""
    if _CHALLENGE.search(html):
        raise AccessDenied("the portal served a CAPTCHA; stop using this host")
    table = _TABLE.search(html)
    if table is None:
        raise TapError("no paged table in the reply")
    pages = _PAGES.search(html)
    rows = [[" ".join(unescape(re.sub(r"<[^>]+>", " ", c)).split()) for c in _CELL.findall(body)]
            for owner, body in _ROW.findall(html) if owner == table[1]]  # fmt: skip
    return table[1], int(table[2]), int(pages[1]) if pages else 1, rows


def _html(content: bytes) -> str:
    try:
        reply = json.loads(content)
    except ValueError as err:
        raise TapError("the reply is not JSON") from err
    if "html" in reply:
        return str(reply["html"])
    return "".join(str(c.get("manager", "")) for c in reply.get("contents") or [])


def read_table(client: PoliteClient, url: str, columns: list[str], limit: int | None = None
               ) -> list[dict[str, Any]]:  # fmt: skip
    """Every row of the paged table behind `url` ('.../tap/_/?Link=X') as a dict of `columns`.
    A full read that does not return the row count the portal states is an error."""
    session = SessionTransport()
    client.transport, client.post_transport = session.get, session.post
    base = url.split("?", 1)[0]
    shell = client.get(url)
    ver = _VER.search(shell.content.decode("utf-8", "replace"))
    if shell.status != 200 or ver is None:
        raise TapError(f"HTTP {shell.status}: no version token in the shell page")
    token, source = ver.groups()
    window = "FWDC.WND-" + "-".join(re.findall("....", uuid.uuid4().hex)[:3])
    sent = 0

    def state(trigger: str) -> dict[str, str]:
        nonlocal sent
        sent += 1
        return {"FAST_SCRIPT_VER__": "1", "FAST_VERLAST__": token, "FAST_VERLAST_SOURCE__": source,
                "FAST_CLIENT_WHEN__": str(int(time.time() * 1000)), "FAST_CLIENT_WINDOW__": window,
                "FAST_CLIENT_AJAX_ID__": str(sent), "FAST_CLIENT_TRIGGER__": trigger}  # fmt: skip

    def read(status: int, content: bytes, headers: Mapping[str, str]
             ) -> tuple[str, int, int, list[list[str]]]:  # fmt: skip
        nonlocal token, source
        if status != 200:
            raise TapError(f"HTTP {status} from {base}")
        if headers.get("fast-ver-last"):
            token = headers["fast-ver-last"]
            source = headers.get("fast-ver-source", "fwdcAjaxSuccessHeader")
        return table_page(_html(content))

    first = client.get(base + "?" + urllib.parse.urlencode({"Load": "1", **state("InitPage")}))
    table, total, pages, rows = read(first.status, first.content, session.last_headers)
    for n in range(2, pages + 1):
        if limit and len(rows) >= limit:
            break
        resp = client.post_form(base + "SelectTablePage", {
            "LASTFOCUSFIELD__": "", "DOC_MODAL_ID__": "0", "TABLE_VIEW__": table,
            "TABLE_PAGE__": str(n), **state(""), "FAST_CLIENT_SOURCE_ID__": ""})  # fmt: skip
        rows += read(resp.status, resp.content, session.last_headers)[3]
    if any(len(r) != len(columns) for r in rows):
        raise TapError(f"a row does not have {len(columns)} columns")
    if not limit and len(rows) != total:
        raise TapError(f"read {len(rows)} rows, the portal states {total}")
    return [{k: v or None for k, v in zip(columns, r, strict=True)} for r in rows[:limit]]
