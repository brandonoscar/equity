"""Wayne County (Honesdale) PA Tax Claim Bureau sale lists, one source per list (`LISTS`):
properties left unsold at the upset and judicial tax sales, offered from the repository
(72 P.S. 5860.626-627) or at private sale (5860.613).

The county's Tax Services site (Grandjean & Braverman) needs no login and shows no CAPTCHA. A
list is a DevExpress grid of ten rows a page whose pager has an 'All' choice:
    GET  /SaleLists/<list>          the page: the grid's state and its row count
    POST /SaleLists/<list>Partial   the pager's own 'All' callback: every row
The rows read must equal the count the page prints, or the read fails.

A row is a sale number (its year first), control number, owner and tax map number, and on the
repository list the price asked. No tax amount and no list date is printed: the price is not the
debt, so the lien has no amount (the price goes with the tax_sale_event), and each row is dated by
the day the list was read. Owners are printed last name first, couples in one text. No layer of
Wayne County parcels is loaded, so the tax map number is kept as printed, blanks removed.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any, ClassVar

from equity.adapters.base import Fetched, FetchRequest, HealthReport
from equity.adapters.http import PoliteClient
from equity.adapters.liens import LienAdapter, LienConfig
from equity.adapters.rows import canonical_json

HOST = "https://taxservices.waynecountypa.gov"
MIN_INTERVAL_S = 3.0
# list -> (source id, page, document name, the grid's columns in order)
LISTS: dict[str, tuple[str, str, str, tuple[str, ...]]] = {
    "repository": (
        "pa.wayne.repository_list", "RepositorySaleList", "repository sale list",
        ("tax_map", "sale_number", "control_number", "owner", "sale_price"),
    ),
    "private": (
        "pa.wayne.private_sale_list", "PrivateSaleList", "private sale list",
        ("sale_number", "control_number", "owner", "tax_map"),
    ),
}  # fmt: skip

# DevExpress callback arguments: each is its length, a bar and its text.
_ALL_ROWS = "12|PAGERONCLICK5|PSP-1"
_GRID = re.compile(r'id="(gv\w+)_DXMainTable"')
_STATE = re.compile(r"'callbackState':'([^']*)'")
_ROUTE = re.compile(r"'routes':\{'0':'(/SaleLists/\w+)'")
_COUNT = re.compile(r"Page \d+ of \d+ \((\d+) items\)")
_ROW = re.compile(r'<tr id="gv\w+_DXDataRow\d+"[^>]*>(.*?)</tr>', re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_TAG = re.compile(r"<[^>]+>")


class SiteChanged(RuntimeError):
    """The site answered something other than the grid the adapter knows."""


def grid_request(page: str) -> tuple[str, dict[str, str], int]:
    """(path, form fields, rows to expect) of the grid's 'All' page-size callback."""
    grid, state = _GRID.search(page), _STATE.search(page)
    route, count = _ROUTE.search(page), _COUNT.search(page)
    if not (grid and state and route and count):
        raise SiteChanged("no sale list grid on the page")
    held: dict[str, object] = {
        "keys": [],
        "callbackState": state[1],
        "groupLevelState": {},
        "selection": "",
    }
    fields = {
        "DXCallbackName": grid[1],
        "__DXCallbackArgument": f"c0:KV|2;[];GB|{len(_ALL_ROWS)};{_ALL_ROWS};",
        grid[1]: html.escape(json.dumps(held, separators=(",", ":"))),
    }
    return route[1], fields, int(count[1])


def grid_rows(answer: str, columns: tuple[str, ...]) -> list[dict[str, str | None]]:
    """One dict per data row. The callback answers a JavaScript string: its quotes are escaped."""
    out: list[dict[str, str | None]] = []
    for block in _ROW.findall(answer.replace("\\'", "'")):
        cells = [" ".join(html.unescape(_TAG.sub("", c)).split()) for c in _CELL.findall(block)]
        if len(cells) != len(columns):
            raise SiteChanged(f"a row of {len(cells)} cells, not {len(columns)}")
        out.append({k: v or None for k, v in zip(columns, cells, strict=True)})
    return out


def _config(name: str) -> LienConfig:
    source_id, page, title, columns = LISTS[name]
    event = {"stage": "offered", "date": "listed", "certificate": "sale_number"}
    if "sale_price" in columns:
        event["amount"] = "sale_price"
    return LienConfig({
        "source_id": source_id,
        "state": "PA",
        "county_fips": "42127",
        "api": "csv",
        "url": f"{HOST}/SaleLists/{page}",
        "date_field": "listed_on",
        "single_partition": True,
        "uid": "tax_map",
        "doc_type": "TAX_LIEN_STATE",
        "doc_type_raw": f"Wayne County PA tax claim {title}",
        "parties": [
            {"role": "debtor", "name": "owner"},
            {"role": "creditor", "const": "Wayne County Tax Claim Bureau", "person_names": False},
        ],
        "parcel": {"kind": "pin", "field": "tax_map", "county_fips": "42127",
                   "rewrite": {"pattern": " ", "replace": ""}},
        "tax_sale_events": [event],
        "terms": {
            "url": f"{HOST}/",
            "summary": (
                f"Wayne County PA Tax Claim Bureau {title}, public, no login, CAPTCHA or fee; the "
                "site 'provides public access to property tax data'. No terms of use there; "
                "the county's Copyright Notices page (www.waynecountypa.gov/site/copyright) holds "
                "only 'All rights reserved' notices. The host's robots.txt address answers an "
                "ordinary web page with no rules."
            ),
            "checked_on": "2026-12-23",
            "robots_checked_on": "2026-12-23",
            "cost_model": "free",
        },
    })  # fmt: skip


class WayneSaleList(LienAdapter):
    list_name: ClassVar[str]

    def __init__(self, client: PoliteClient | None = None) -> None:
        super().__init__(client or PoliteClient(min_interval_s=MIN_INTERVAL_S, timeout_s=120.0))

    def _page(self) -> str:
        r = self.client.get(str(self.config["url"]))
        if r.status != 200:
            raise SiteChanged(f"{self.source_id}: HTTP {r.status}")
        return r.content.decode("utf-8", "replace")

    def partitions(self) -> Iterator[dict[str, str]]:
        yield {"list": "all"}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: limit (rows), for fixtures."""
        now = datetime.now(UTC)
        path, fields, expected = grid_request(self._page())
        r = self.client.post_form(HOST + path, fields)
        if r.status != 200:
            raise SiteChanged(f"{self.source_id}: HTTP {r.status}")
        rows = grid_rows(r.content.decode("utf-8", "replace"), LISTS[self.list_name][3])
        if len(rows) != expected:
            raise SiteChanged(f"{self.source_id}: read {len(rows)} of {expected} rows")
        for row in rows:
            row["listed_on"] = now.date().isoformat()
        if request.params.get("limit"):
            rows = rows[: int(request.params["limit"])]
        url = str(self.config["url"])
        body = canonical_json({"url": url, "rows": rows})
        return Fetched(self.source_id, url, now, 200, body, "application/json")

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            _, _, expected = grid_request(self._page())
        except (SiteChanged, OSError) as exc:
            return HealthReport(self.source_id, False, now, str(exc))
        return HealthReport(self.source_id, True, now, f"ok: {expected} rows")


def wayne_sale_list_adapters() -> tuple[type[LienAdapter], ...]:
    """One adapter class per list in LISTS."""
    out: list[type[LienAdapter]] = []
    for name in LISTS:
        cfg: Any = _config(name)
        attrs = {"source_id": cfg["source_id"], "config": cfg, "list_name": name,
                 "pii_fields": cfg.pii_fields}  # fmt: skip
        out.append(type(f"WayneSaleList_{name}", (WayneSaleList,), attrs))
    return tuple(out)
