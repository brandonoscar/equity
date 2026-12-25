"""GSA Corp. records searches (api: gsa_export): the search, its export and the Nevada configs."""

from __future__ import annotations

import urllib.parse
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

import pytest

from equity.adapters.base import FetchRequest
from equity.adapters.csv_parcels import CSV_DIR, csv_adapter_for, load_csv_config
from equity.adapters.gsa_search import (
    GsaSearchError,
    export_csv,
    export_parcels,
    sales_rows,
    search_form,
)
from equity.adapters.http import PoliteClient
from equity.adapters.liens import LIENS_DIR, LienConfigError, lien_adapter_for, load_lien_config

FORMS = """<form action="/search/u" method="post"><input name="token" value="no"></form>
<form role="search" action="/search/adv" method="post"><input type="hidden" name="token" value="tk">
<input name="query[parcel][strap_min]" value=""><input name="query[parcel][strap_max]" value="">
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
    assert (
        export_csv(Site(SALE, "No records found.").client(), "https://x.test", "s", {}).content
        == b""
    )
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


HEAD = (
    "<thead><tr><th>Instrument /<br>Official Record</th><th>Sale Date</th><th>QU</th>"
    "<th>Reason</th><th>Property ID</th><th>Price</th><th>Grantor /<br>Grantee</th></tr></thead>"
)


def _sale(number: str) -> str:
    return (
        f'<tr ><td><abbr title="Warranty Deed">WD</abbr> <a href="x">{number}</a></td>'
        '<td>Jan 30, 2026</td><td><abbr title="Unqualified">U</abbr/</td>'
        '<td><abbr title="Corrective">11</abbr/</td>'
        '<td><a href="/p">19-10-14-0284-0002-0130</a> <span>[</span><a>GIS</a>]</td>'
        '<td>$1,100</td><td><span title="Grantee">TESTOWNER B</span><br>'
        '<span title="Grantor">TESTOWNER A &amp; C</span></td></tr>'
    )


def _results(numbers: list[str], pages: int = 2, count: int = 61) -> str:
    rows = "".join(_sale(n) for n in numbers)
    return f"({count} results, page 1 of {pages})<table>{HEAD}<tbody>{rows}</tbody></table>"


class Paged(Site):
    second: tuple[str, ...] = ("61",)

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/search/adv/s/2"):
            return 200, _results(list(self.second)).encode(), ""
        return super().get(url, headers, timeout)


FULL = [str(n) for n in range(1, 61)]


def test_results_pages_are_read_when_the_export_is_empty() -> None:
    site = Paged("", _results(FULL))
    rows = _load("fl.gilchrist.property_sales", site, **{"from": "2026-01-01", "to": "2027-01-01"})
    deeds = _of(rows, "instrument")
    assert not _of(rows, "data_issue")
    assert len(deeds) == 61 and {d["doc_type"] for d in deeds} == {"DEED"}
    assert {d["consideration"] for d in deeds} == {Decimal("1100")}
    assert {str(d["recorded_on"]) for d in deeds} == {"2026-01-30"}
    assert {r["parcel_uid"] for r in _of(rows, "instrument_parcel")} == {"12041-191014028400020130"}
    names = {(p["raw_name"]) for p in _of(rows, "party")}
    assert names == {"TESTOWNER A & C", "TESTOWNER B"}
    assert {f["value_text"] for f in _of(rows, "instrument_fact")} == {"Corrective"}


def test_a_missing_page_row_or_a_changed_column_is_refused() -> None:
    for shown, count, message in (
        (FULL, 70, "pages hold 61 results, the search found 70"),
        (FULL, 60, "pages hold 61 results, the search found 60"),
        (FULL[:59], 61, "page 1 of 2 is not full"),
    ):
        site = Paged("", _results(shown, count=count))
        with pytest.raises(GsaSearchError, match=message):
            export_csv(site.client(), "https://x.test", "s", {}, pages=True)
    with pytest.raises(GsaSearchError, match="columns changed"):
        sales_rows(_results(["1"]).replace("Price", "Amount"))
    with pytest.raises(GsaSearchError, match="without a table"):
        sales_rows("<html></html>")


def test_a_sale_the_site_counts_but_does_not_list_is_an_issue() -> None:
    site = Paged("", _results(FULL, count=62))
    rows = _load("fl.gilchrist.property_sales", site, **{"from": "2026-01-01", "to": "2027-01-01"})
    (issue,) = _of(rows, "data_issue")
    assert issue["issue_code"] == "search_rows_missing"
    assert "'not_listed': 1" in str(issue["detail"]) or '"not_listed": 1' in str(issue["detail"])
    assert len(_of(rows, "instrument")) == 61


def test_an_empty_last_page_is_the_unlisted_sales() -> None:
    class Empty(Paged):
        def get(
            self, url: str, headers: Mapping[str, str], timeout: float
        ) -> tuple[int, bytes, str]:
            if url.endswith("/s/2"):
                return 200, b"<h3>Search Results</h3>", ""
            return super().get(url, headers, timeout)

    site = Empty("", _results(FULL, count=61))
    found = export_csv(site.client(), "https://x.test", "s", {}, pages=True)
    assert found.hidden == 1 and found.content.count(b"\n") == 61
    site = Empty("", _results(FULL[:59], count=61))  # the short page is the last with rows
    assert export_csv(site.client(), "https://x.test", "s", {}, pages=True).hidden == 2


def test_a_page_row_can_cite_book_and_page() -> None:
    (row,) = sales_rows(_results(["2500/9"]))
    assert (row["Instrument Number"], row["Book"], row["Page"]) == ("", "2500", "9")


def test_book_and_page_are_kept_when_there_is_no_instrument_number() -> None:
    head = SALE.splitlines()[0].replace('"Sale Note"', "Book,Page")
    row = (
        '28-06S-01W-1051-0001-0020,2017-02-03,100,,WD,"Warranty Deed",01,"Qualified by Deed",'
        '"TESTOWNER A","TESTOWNER B",1437,729\n'
    )
    site = Site(f"{head}\n{row}", "(1 result, page 1 of 1)")
    rows = _load("fl.franklin.property_sales", site, **{"from": "2017-01-01", "to": "2018-01-01"})
    (deed,) = _of(rows, "instrument")
    assert (deed["book"], deed["page"], deed["doc_type"]) == ("1437", "729", "DEED")
    assert [r["parcel_uid"] for r in _of(rows, "instrument_parcel")] == [
        "12037-2806S01W105100010020"
    ]


ROLL = (
    '"Property ID","Site Address","Site City","Owner Name","Mail Address 1","Mail Address 2",'
    '"Mail City","Mail State","Mail Zip","Total Land Value (h)","Building Value (h)",'
    '"Taxable Value (h)","Net Assessed Value (h)","Tax Year (h)","Use Code",'
    '"Use Code Description"\n'
    '001-08A-001,"0 T34N R55E","ELKO CITY","TESTOWNER A","9 TEST ST",,ELKO,NV,89801-2930,'
    "50000,100000,160000,56000,2027,200,House\n"
    '001-08A-002,"12 TEST ST","ELKO CITY","TESTOWNER B","9 TEST ST",,ELKO,NV,89801,0,0,0,0,2027,'
    "100,Vacant\n"
)


def _roll(site: Site, **params: str) -> list[tuple[str, dict[str, Any]]]:
    cls = csv_adapter_for(load_csv_config(CSV_DIR / "nv.elko.assessor_roll.yaml"))
    a = cls(site.client())  # type: ignore[arg-type]
    return [(r.table, dict(r.row)) for r in a.normalize(a.fetch(FetchRequest(params)))]


def test_a_county_roll_is_one_parcel_search(tmp_path: Any, monkeypatch: Any) -> None:
    monkeypatch.chdir(tmp_path)  # the whole file is cached under data/work while it is read
    site = Site(ROLL, "(3 results, page 1 of 1)")  # a parcel can be several results
    rows = _roll(site)
    form = site.posts[0][1]
    assert (form["type"], form["query[parcel][strap_min]"]) == ("r", "000")
    assert [p["parcel_uid"] for p in _of(rows, "parcel")] == ["32007-00108A001", "32007-00108A002"]
    values = {v["parcel_uid"]: v for v in _of(rows, "parcel_assessment")}
    assert values["32007-00108A001"]["appraised_total"] == "160000.00"
    assert values["32007-00108A001"]["assessed_value"] == "56000.00"
    assert "T34N" not in str(rows)  # house number 0: not a street address
    site = Site(ROLL, "(3 results, page 1 of 1)")
    _roll(site, limit="1")
    assert site.posts[0][1]["query[parcel][strap_max]"] == "001-083-020"


def test_a_roll_export_that_cannot_be_the_search_is_refused() -> None:
    every = {"query[parcel][strap_min]": "000"}
    for export, found, message in (
        (ROLL, "(1 results, page 1 of 1)", "2 rows for a search of 1"),
        ("\n", "(4,684 results, page 1 of 79)", "0 rows"),
        (ROLL + ROLL.split("\n", 1)[1], "(9 results, page 1 of 1)", "4 rows"),
        (ROLL, "", "without a count"),
    ):
        with pytest.raises(GsaSearchError, match=message):
            export_parcels(Site(export, found).client(), "https://x.test", every)
    with pytest.raises(GsaSearchError, match="needs a filter"):
        export_parcels(Site(ROLL, "").client(), "https://x.test", {})
