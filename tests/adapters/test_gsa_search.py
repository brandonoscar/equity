"""GSA Corp. records searches (api: gsa_export): the search, its export and the Nevada configs."""

from __future__ import annotations

import urllib.parse
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

import pytest

from equity.adapters.base import FetchRequest
from equity.adapters.gsa_search import GsaSearchError, export_csv, search_form
from equity.adapters.http import PoliteClient
from equity.adapters.liens import LIENS_DIR, LienConfigError, lien_adapter_for, load_lien_config

FORMS = """<form action="/search/u" method="post"><input name="token" value="no"></form>
<form role="search" action="/search/adv" method="post"><input type="hidden" name="token" value="tk">
<input name="query[sale][dos_min]" type="date" value=""><input
 name="query[sale][dos_max]" type="date" value=""></form>
<form role="search" action="/search/tax" method="post"><input type="hidden" name="token" value="tk">
<input
 name="query[acct][delq_min]"
 value=""></form>"""
TAX = """"Account Type","Account ID",Owner,"Site Address","Delinquent Balance","Delinquent Since","Bill Year"
"Real Estate",001-000-01,"TESTOWNER A","1 TEST ST, AUSTIN","4,464.29",2023,2027
"Real Estate",001-000-02,"TESTOWNER B",", AUSTIN",440.06,,2026
"Real Estate",001-000-02,"TESTOWNER B",", AUSTIN",440.06,,2026
"Personal Property",MH000001,"TESTOWNER C","2 TEST ST, AUSTIN",12.50,2026,2027
"""  # noqa: E501
SALE = (
    '"Property ID","Sale Date","Sale Price","Instrument Number","Instrument Code",'
    '"Instrument Description","Transaction Code","Transaction Description","Seller Name",'
    '"Buyer Name","Sale Note"\n'
    '001-000-01,2026-06-10,25000,1001,GBS,"GRANT BARGAIN SALE DEED",VAL,"VALID SALE",'
    '"TESTOWNER A","TESTOWNER B","free text"\n'
    '001-000-02,2026-06-11,0,1002,ZZZ,"NEW KIND",NSY,"NON SALE",,"TESTOWNER C",\n'
)


class Site:
    def __init__(self, export: str, found: str) -> None:
        self.export, self.found = export, found
        self.posts: list[tuple[str, dict[str, str]]] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", ""
        return 200, (self.export if "/export/" in url else FORMS).encode(), ""

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        form = dict(urllib.parse.parse_qsl(body.decode(), keep_blank_values=True))
        self.posts.append((url, form))
        return 200, f"<h3>Search Results</h3><div>{self.found}</div>".encode(), ""

    def client(self) -> PoliteClient:
        return PoliteClient(min_interval_s=0, transport=self.get, post_transport=self.post,
                            sleep=lambda s: None)  # fmt: skip


def _load(source: str, site: Site, **params: str) -> list[tuple[str, dict[str, Any]]]:
    a = lien_adapter_for(load_lien_config(LIENS_DIR / f"{source}.yaml"))(site.client())
    return [(r.table, dict(r.row)) for r in a.normalize(a.fetch(FetchRequest(params)))]


def _of(rows: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in rows if t == table]


def test_delinquent_accounts_are_one_lien_each() -> None:
    site = Site(TAX, "(3 results, page 1 of 1)")
    rows = _load("nv.lander.delinquent_taxes", site, file="all")
    url, form = site.posts[0]
    assert url.endswith("/search/tax")
    assert form == {"query[acct][delq_min]": "1", "token": "tk", "type": "t"}
    liens = {r["instrument_number"]: r for r in _of(rows, "instrument")}
    assert set(liens) == {"001-000-01", "001-000-02", "MH000001"}  # two bills, one lien
    assert liens["001-000-01"]["principal_amount"] == Decimal("4464.29")
    assert liens["001-000-02"]["principal_amount"] == Decimal("440.06")
    assert liens["001-000-01"]["legal_desc_raw"] == "1 TEST ST, AUSTIN, NV"
    lots = {r["parcel_uid"] for r in _of(rows, "instrument_parcel")}
    assert lots == {"32015-001-000-01", "32015-001-000-02"}  # personal property names no parcel
    assert not _of(rows, "address")
    roles = [r["role"] for r in _of(rows, "instrument_party")]
    assert (roles.count("debtor"), roles.count("creditor")) == (3, 3)


def test_parcel_numbers_are_keyed_as_the_parcel_layers() -> None:
    row = TAX.splitlines()[0] + '\n"Real Estate",{},"TESTOWNER A","1 TEST ST",5.00,2026,2027\n'
    for county, account, uid in (("humboldt", "02-0061-04", "32013-02006104"),
                                 ("elko", "010-13E-008", "32007-01013E008")):  # fmt: skip
        site = Site(row.format(account), "(1 result, page 1 of 1)")
        rows = _load(f"nv.{county}.delinquent_taxes", site, file="all")
        assert [r["parcel_uid"] for r in _of(rows, "instrument_parcel")] == [uid]


def test_sales_ask_for_the_partition_days_and_only_mapped_codes_are_deeds() -> None:
    site = Site(SALE, "(2 results, page 1 of 1)")
    rows = _load("nv.lander.property_sales", site, **{"from": "2016-12-11", "to": "2017-01-01"})
    url, form = site.posts[0]
    assert url.endswith("/search/adv")
    assert form["query[sale][dos_min]"] == "2016-12-11"
    assert form["query[sale][dos_max]"] == "2016-12-31"
    docs = {r["doc_type_raw"]: r for r in _of(rows, "instrument")}
    assert docs["GRANT BARGAIN SALE DEED"]["doc_type"] == "DEED"
    assert docs["GRANT BARGAIN SALE DEED"]["consideration"] == Decimal("25000")
    assert docs["NEW KIND"]["doc_type"] == "OTHER"
    assert docs["NEW KIND"]["consideration"] is None
    assert [r["value_text"] for r in _of(rows, "instrument_fact")].count("VALID SALE") == 1
    assert "free text" not in str(rows)


def test_sales_partitions_start_on_the_first_day() -> None:
    a = lien_adapter_for(load_lien_config(LIENS_DIR / "nv.humboldt.property_sales.yaml"))()
    parts = list(a.partitions())
    assert parts[0] == {"from": "2016-12-11", "to": "2017-01-01"}
    assert parts[1] == {"from": "2017-01-01", "to": "2018-01-01"}


def test_an_export_that_is_not_the_search_is_refused() -> None:
    with pytest.raises(GsaSearchError, match="export holds 3 results, the search found 396"):
        export_csv(Site(TAX, "(396 results, page 1 of 7)").client(), "https://x.test", "t", {})
    with pytest.raises(GsaSearchError, match="without a count"):
        export_csv(Site(TAX, "").client(), "https://x.test", "t", {})
    with pytest.raises(GsaSearchError, match="no field"):
        export_csv(Site(TAX, "").client(), "https://x.test", "t", {"query[nope]": "1"})
    assert export_csv(Site(SALE, "No records found.").client(), "https://x.test", "s", {}) == b""
    with pytest.raises(GsaSearchError, match="no /search/tax form"):
        search_form("<html></html>", "t")


def test_a_missing_column_or_half_a_date_window_is_an_error(tmp_path: Any) -> None:
    site = Site(TAX.replace("Delinquent Since", "Since"), "(3 results, page 1 of 1)")
    with pytest.raises(LienConfigError, match="no column"):
        _load("nv.lander.delinquent_taxes", site, file="all")
    text = (LIENS_DIR / "nv.lander.property_sales.yaml").read_text()
    path = tmp_path / "z.yaml"
    path.write_text(text.replace("first_day: 2016-12-11\n", ""))
    with pytest.raises(LienConfigError, match="first_day together"):
        load_lien_config(path)
