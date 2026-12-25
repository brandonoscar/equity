"""DEVNET wEdge parcel lists: the search, its export, the roll year, and the address split."""

from __future__ import annotations

import csv
import io
import urllib.parse
from collections.abc import Mapping
from typing import Any

import pytest

from equity.adapters.base import FetchRequest
from equity.adapters.csv_parcels import CSV_DIR, csv_adapter_for, load_csv_config
from equity.adapters.devnet_wedge import WedgeSearchError, export_parcels, split_address
from equity.adapters.http import PoliteClient

HOME = (
    '<form action="/Search/ExecuteParcelSearch" method="post">'
    '<input type="hidden" name="search_tab" value="parcel-search"><input name="property_key">'
    '<input name="owner_name"></form><form action="/Search/ExecuteMobileHomeSearch">'
    '<input name="other"></form>'
)
HEAD = '"Year","Property Account Number","Owner","Address","Type"\r\n'
ROWS = [
    '"2025","01-0-00001-000","TESTOWNER, A","12 TEST ST  BYRON BYRON","Parcel"',
    '"2025","01-0-00002-000","TESTOWNER, B"," TEST RD  BYRON BYRON","Parcel"',
    '"2025","02-0-00001-000","TESTOWNER, C","    ","Parcel"',
    '"2026","02-0-00002-000","TESTOWNER, D","14 TEST ST BYRON ","Parcel"',
    '"2016","02-0-00003-000","TESTOWNER, E","15 TEST ST BYRON ","Parcel"',
]


class Site:
    """A wEdge site: the export is the last search's, as on the real one."""

    def __init__(self, home: str = HOME, head: str = HEAD, stale: bool = False) -> None:
        self.home, self.head, self.stale = home, head, stale
        self.posts: list[dict[str, str]] = []
        self.gets: list[str] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        self.gets.append(urllib.parse.urlsplit(url).path)
        if url.endswith("/robots.txt"):
            return 404, b"", "text/plain"
        if url.endswith("/ExportClientsListToCSV"):
            key = "0" if self.stale else self.posts[-1]["property_key"]
            hits = [r for r in ROWS if r.split('","')[1].startswith(key)]
            return 200, (self.head + "\r\n".join(hits)).encode(), "text/csv"
        return 200, self.home.encode(), "text/html"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        assert url.endswith("/Search/ExecuteParcelSearch")
        form = dict(urllib.parse.parse_qsl(body.decode(), keep_blank_values=True))
        self.posts.append(form)
        hit = any(r.split('","')[1].startswith(form["property_key"]) for r in ROWS)
        return 200, b"<table>" if hit else b"No Results Found", "text/html"

    def client(self) -> PoliteClient:
        return PoliteClient(
            min_interval_s=0, transport=self.get, post_transport=self.post, sleep=lambda s: None
        )


def _export(site: Site, *prefixes: str) -> list[dict[str, str]]:
    data = export_parcels(site.client(), "https://x.test", prefixes, ["BYRON"])
    return list(csv.DictReader(io.StringIO(data.decode())))


def test_the_list_is_the_current_roll() -> None:
    site = Site()
    rows = _export(site, "01", "02")
    assert [p["property_key"] for p in site.posts] == ["01", "02"]
    assert site.posts[0] == {
        "search_tab": "parcel-search",
        "property_key": "01",
        "owner_name": "",
    }
    # Last on the 2016 roll: gone. Already on the 2026 one: kept, though most are on 2025's.
    assert [r["Parcel"] for r in rows] == [
        "01-0-00001-000", "01-0-00002-000", "02-0-00001-000", "02-0-00002-000"
    ]  # fmt: skip
    assert [(r["Site Address"], r["Site City"]) for r in rows] == [
        ("12 TEST ST", "BYRON"), ("", "BYRON"), ("", ""), ("14 TEST ST", "BYRON")
    ]  # fmt: skip
    # The property pages are disallowed by robots.txt and never asked for.
    assert set(site.gets) == {"/robots.txt", "/", "/Search/ExportClientsListToCSV"}


@pytest.mark.parametrize(
    ("site", "prefixes", "message"),
    [
        (Site(HOME + '<div class="g-recaptcha">'), ["01"], "CAPTCHA"),
        (Site("<p>Closed</p>"), ["01"], "no parcel search form"),
        (Site(head='"Year","Parcel"\r\n'), ["01"], "columns changed"),
        (Site(), ["01", "7"], "no parcel number starts with 7"),
        (Site(stale=True), ["02"], "not that search's"),
        (Site(), ["0", "01"], "not that search's"),  # overlapping prefixes: a parcel twice
    ],
)
def test_an_answer_that_is_not_the_search_is_refused(
    site: Site, prefixes: list[str], message: str
) -> None:
    with pytest.raises(WedgeSearchError, match=message):
        _export(site, *prefixes)


@pytest.mark.parametrize(
    ("cell", "street", "city"),
    [
        ("857 4TH ST CHARLESTON ", "857 4TH ST", "CHARLESTON"),
        ("9 HOLCOMB RD  HILLCREST ROCHELLE", "9 HOLCOMB RD", "ROCHELLE"),
        ("9 OREGON TRL  OREGON OREGON", "9 OREGON TRL", "OREGON"),
        ("104 W TEST  LEAF RIVER LEAF RIVER", "104 W TEST", "LEAF RIVER"),
        ("104 W TEST ST", "104 W TEST ST", ""),
        (" TEST & TIMBER RDS  POLO POLO", "", "POLO"),
        ("    ASHMORE ", "", "ASHMORE"),
        ("", "", ""),
    ],
)
def test_the_city_ends_the_address(cell: str, street: str, city: str) -> None:
    cities = ["CHARLESTON", "HILLCREST", "ROCHELLE", "OREGON", "LEAF RIVER", "RIVER", "POLO",
              "ASHMORE"]  # fmt: skip
    assert split_address(cell, cities) == (street, city)


def test_a_county_config_loads_the_list(tmp_path: Any, monkeypatch: Any) -> None:
    monkeypatch.chdir(tmp_path)  # the whole file is cached under data/work while it is read
    site = Site()
    cls = csv_adapter_for(load_csv_config(CSV_DIR / "il.coles.parcels.yaml"))
    adapter = cls(site.client())  # type: ignore[arg-type]
    rows = [(r.table, dict(r.row)) for r in adapter.normalize(adapter.fetch(FetchRequest({})))]
    assert [p["property_key"] for p in site.posts] == ["0"]
    assert [r["parcel_uid"] for t, r in rows if t == "parcel"] == [
        "17029-01000001000",
        "17029-01000002000",
        "17029-02000001000",
        "17029-02000002000",
    ]
