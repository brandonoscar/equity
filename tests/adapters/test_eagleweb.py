"""Tyler EagleWeb guest-session adapter (src/equity/adapters/eagleweb.py), on synthetic pages
shaped like a county's (names are pseudonyms)."""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from datetime import UTC, date, datetime
from urllib.parse import parse_qs, urlsplit

import pytest

from equity.adapters import day_index as di
from equity.adapters import eagleweb as ew
from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.recorder_platform import CodeSpec

BASE = "https://rec.test/recorder/"
DAY = date(2025, 6, 2)
AT = datetime(2026, 12, 22, tzinfo=UTC)
CONFIG = di.DayIndexConfig(
    platform="eagleweb", source_id="wa.test.recorder_index", name="Test", state="WA",
    county_name="Spokane", county_fips="53063", base_url=BASE, first_day=None,
    index_lag_days=14, skip_names=frozenset(), codes={}, creditor_sides={},
    excluded=frozenset({"MARRIAGE"}), terms={},
)  # fmt: skip

FORM = (
    '<form action="docSearchPOST.jsp"><input name="RecordingDateIDStart">'
    '<input name="RecordingDateIDEnd">'
    '<input id="allTypesCB" type="checkbox" name="AllDocuments" value="ALL" CHECKED />'
    '<input type="hidden" name="docTypeTotal" value="132"></form>'
)
CONTRACT = (
    '<form action="../web/userContractAcceptPOST.jsp" method="POST">'
    '<input type="submit" name="accept" value="Accept"/>'
    '<input type="hidden" name="version" value="2.00"/></form>'
)


def _row(node: str, kind: str, number: str) -> str:
    return (
        f"<tr><td><strong><a href='../eagleweb/viewDoc.jsp?node={node}'>{kind}<br/>\n"
        f"{number}</a></strong></td><td><a href='../eagleweb/viewDoc.jsp?node={node}'>"
        "06/02/2025 10:34:47 AM <br>Grantor: <b>TESTOWNER, A, TESTOWNER, B</b></a></td></tr>"
    )


def _results(total: int, rows: list[str]) -> str:
    return (
        f"<p>{total} items found, displaying 1 to {len(rows)}.</p>"
        "<a href='docSearchResults.jsp?searchId=0&page=2'>2</a><table>" + "".join(rows) + "</table>"
    )


def _detail(grantors: list[str], grantees: list[str], ref: str = "") -> str:
    def side(head: str, roles: list[list[str]]) -> str:
        tables = "".join(
            "<table class='sortableDataTable'><tr><th>Role</th></tr>"
            + "".join(
                f'<tr class="tableRow1"><td><span class="text">{n} &nbsp;</span></td></tr>'
                for n in names
            )
            + "</table><br>"
            for names in roles
        )
        return f"<td><h3>{head}</h3>{tables}</td>"

    related = (
        "<h3>Related</h3><table class='sortableDataTable'><tr><th>Recording Number</th></tr>"
        f'<tr class="tableRow1"><td><span class="text">{ref}</span></td></tr></table>'
        if ref else ""
    )  # fmt: skip
    return (
        "<fieldset><table><tr>"
        + side("Grantors", [grantors[:1], grantors[1:]])
        + side("Grantees", [grantees])
        + "</tr><tr><td>"
        + related
        + "</td></tr></table></fieldset>"
        "<fieldset><table id = 'SelectedGroupLegal'><thead><tr><th>Calculated Legal&nbsp;</th>"
        "</tr></thead><tbody><tr><td><a class='selectable'>"
        '<span class="text" >Parcel: 12345.6789 LOT 1 TEST SUBDIVISION</span>&nbsp;</a></td>'
        "</tr></tbody></table></fieldset>"
    )


class Site:
    def __init__(self, pages: dict[str, str], contract: bool = False) -> None:
        self.pages = pages
        self.contract = contract
        self.calls: list[tuple[str, str, dict[str, str]]] = []

    def _answer(self, method: str, url: str, form: dict[str, str]) -> tuple[int, bytes, str]:
        self.calls.append((method, url, form))
        path = urlsplit(url).path.rsplit("/", 1)[-1]
        if path == "robots.txt":
            return 404, b"", "text/html"
        if path == "":  # the splash page (web/)
            body = "<p>Disclaimer</p>"
        elif path == "loginPOST.jsp":
            body = CONTRACT if self.contract else "<p>Document Search</p>"
        elif path == "userContractAcceptPOST.jsp":
            body = "<p>Document Search</p>"
        elif path == "docSearch.jsp":
            body = FORM
        elif path == "docSearchPOST.jsp":
            body = self.pages["results1"]
        elif path == "docSearchResults.jsp":
            body = self.pages["results" + parse_qs(urlsplit(url).query)["page"][0]]
        else:
            body = self.pages[parse_qs(urlsplit(url).query)["node"][0]]
            if body.startswith("HTTP "):
                return int(body[5:]), b"<p>Error</p>", "text/html"
        return 200, body.encode("latin-1"), "text/html"

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        return self._answer("GET", url, {})

    def post(self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
             ) -> tuple[int, bytes, str]:  # fmt: skip
        return self._answer("POST", url, {k: v[0] for k, v in parse_qs(body.decode()).items()})


def _adapter(site: Site) -> di.DayIndexAdapter:
    cls = type("T", (ew.EagleWeb,), {"source_id": CONFIG.source_id, "config": CONFIG})
    client = PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                          post_transport=site.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    adapter: di.DayIndexAdapter = cls(client=client)
    return adapter


def test_eagleweb_reads_a_day_as_a_guest_with_pages_and_detail_pages() -> None:
    site = Site({
        "results1": _results(3, [_row("DOC1", "Deed Of Trust", "7000001"),
                                 _row("DOC2", "Marriage", "9000001")]),
        "results2": _results(3, [_row("DOC3", "Reconveyance", "7000002")]),
        "DOC1": _detail(["TESTOWNER A", "TESTOWNER B"], ["TESTLENDER BANK"]),
        "DOC3": _detail(["TESTTRUSTEE CO"], ["TESTOWNER A"], ref="6999999"),
    }, contract=True)  # fmt: skip
    found = _adapter(site).search(DAY)
    assert (found.total, found.read, found.pages) == (3, 3, 2)
    assert [d["code"] for d in found.docs] == ["DEED OF TRUST", "RECONVEYANCE"]
    trust = found.docs[0]
    assert (trust["number"], trust["filed"]) == ("7000001", "06/02/2025")
    assert trust["grantors"] == ["TESTOWNER A", "TESTOWNER B"]  # two role tables, one side
    assert trust["grantees"] == ["TESTLENDER BANK"]
    assert trust["legal"] == ["Parcel: 12345.6789 LOT 1 TEST SUBDIVISION"]
    assert found.docs[1]["refs"] == ["6999999"]
    # the guest login, the terms of usage, the one-day search; an excluded type is never read
    login = next(c for c in site.calls if c[1].endswith("loginPOST.jsp"))
    assert login[2] == {"submit": "Public Login", "guest": "true"}
    assert any(c[1].endswith("userContractAcceptPOST.jsp") for c in site.calls)
    search = next(c for c in site.calls if c[1].endswith("docSearchPOST.jsp"))[2]
    assert search == {"RecordingDateIDStart": "06/02/2025", "RecordingDateIDEnd": "06/02/2025",
                      "AllDocuments": "ALL", "docTypeTotal": "132"}  # fmt: skip
    assert not any("node=DOC2" in c[1] for c in site.calls)


def test_eagleweb_reads_an_empty_day_and_refuses_an_answer_without_a_count() -> None:
    empty = Site({"results1": "<p>No results found</p>"})
    found = _adapter(empty).search(DAY)
    assert (found.total, found.read, found.docs) == (0, 0, [])
    broken = Site({"results1": "<p>Session expired</p>"})
    with pytest.raises(di.SearchRefused, match="no result count"):
        _adapter(broken).search(DAY)


def test_eagleweb_configs_are_registered() -> None:
    classes = ew.eagleweb_adapters()
    assert all(c.config.platform == "eagleweb" for c in classes)
    assert dataclasses.is_dataclass(CONFIG)


def test_eagleweb_reads_labelled_fields_and_seller_buyer_columns() -> None:
    fields = (
        '<span class="fieldLabel">Document Number</span><br/><span class="field">'
        '<span class="text">7000009</span></span>'
        '<fieldset><legend>Names</legend><table class="tableHtmlLayout"><tbody><tr><td>'
        '<span class="fieldLabel" style="text-align:left;">Grantor(s)</span><br/>'
        '<span class="field"><span class="text">TESTOWNER A<br/>TESTOWNER B</span></span>'
        '</td><td><span class="fieldLabel">Grantee(s)</span><br/><span class="field">'
        '<span class="text">TESTLENDER BANK</span></span></td></tr></tbody></table></fieldset>'
        '<span class="fieldLabel">Related Document #</span><br/><span class="field">'
        '<span class="text">6999998</span></span>'
    )
    got = ew.parse_detail(fields)
    assert got["grantors"] == ["TESTOWNER A", "TESTOWNER B"]
    assert got["grantees"] == ["TESTLENDER BANK"]
    assert got["refs"] == ["6999998"]
    columns = (
        "<fieldset><legend>Names</legend><table class='sortableDataTable'><tr><th>OWNER/SELLER"
        "</th><th>BUYER/SECOND PARTY</th></tr><tr><td><span class='text'>TESTOWNER C</span>"
        "</td><td><span class='text'>TESTOWNER D</span></td></tr></table></fieldset>"
    )
    got = ew.parse_detail(columns)
    assert (got["grantors"], got["grantees"]) == (["TESTOWNER C"], ["TESTOWNER D"])


def test_eagleweb_reads_role_columns_under_names_by_place() -> None:
    def names(first: str, second: str) -> str:
        return (
            f"<fieldset><legend>Names</legend><table class='sortableDataTable'><tr><th>{first}"
            f"</th><th>{second}</th></tr><tr><td><span class='text'>TESTOWNER E</span></td>"
            "<td><span class='text'>TESTLENDER F</span></td></tr></table></fieldset>"
        )

    for first, second in (("DEBTOR", "SECURED PARTY"), ("SIGNER", "PARTY NAMED"), ("ALL", "ALL")):
        got = ew.parse_detail(names(first, second))
        assert (got["grantors"], got["grantees"]) == (["TESTOWNER E"], ["TESTLENDER F"])
    # Broomfield CO's own layout: one single-column table per side under the legend
    split = (
        "<fieldset><legend>Names</legend><table class='tableHtmlLayout'><tr><td>"
        "<table><tr><th>GRANTOR/DEBTOR</th></tr><tr><td><span class='text'>TESTOWNER E</span>"
        "</td></tr><tr><td><span class='text'>TESTOWNER G</span></td></tr></table></td><td>"
        "<table><tr><th>DEBTOR LENDER</th></tr><tr><td><span class='text'>TESTLENDER F</span>"
        "</td></tr></table></td></tr></table></fieldset>"
    )
    got = ew.parse_detail(split)
    assert got["grantors"] == ["TESTOWNER E", "TESTOWNER G"]
    assert got["grantees"] == ["TESTLENDER F"]
    # a role table under any other heading, or a third party column, is not read by place
    other = names("DEBTOR", "SECURED PARTY").replace("<legend>Names", "<legend>Quickdocs")
    assert ew.parse_detail(other)["grantors"] == []
    three = names("SIGNER", "PARTY NAMED").replace("</th></tr>", "</th><th>WITNESS</th></tr>")
    assert ew.parse_detail(three)["grantors"] == []


def test_eagleweb_stops_on_the_check_human_page() -> None:
    from equity.adapters.recorder_platform import challenge_marker

    page = '<html><body id="PAGE_CHECK_HUMAN"><div id="middle">Verify</div></body></html>'
    assert challenge_marker(page) == 'id="PAGE_CHECK_HUMAN"'
    assert challenge_marker('<body id="PAGE_DOC_SEARCH">') is None


def test_eagleweb_reads_role_columns_with_no_heading_by_place_only_when_nothing_else_named() -> (
    None
):
    # Lassen CA: one single-column table per side, headed by the type's roles, no legend
    def page(first: str, second: str, extra: str = "") -> str:
        return (
            "<table class='tableHtmlLayout'><tr><td><table><tr><th>" + first + "</th></tr><tr><td>"
            "<span class='text'>TESTOWNER E</span></td></tr></table></td><td><table><tr><th>"
            + second
            + "</th></tr><tr><td><span class='text'>TESTLENDER F</span></td></tr>"
            "<tr><td><span class='text'>TESTLENDER G</span></td></tr></table></td></tr></table>"
            "<h3>Legal</h3><table><tr><th>Legal</th></tr><tr><td>&nbsp;</td></tr></table>" + extra
        )

    for first, second in (("Debtor", "Creditor"), ("Taxpayer Named", "Taxing Authority"),
                          ("Decedent", "Petitioner And or Beneficiaries")):  # fmt: skip
        got = ew.parse_detail(page(first, second))
        assert (got["grantors"], got["grantees"]) == (
            ["TESTOWNER E"],
            ["TESTLENDER F", "TESTLENDER G"],
        )
    # a page whose columns name a side keeps reading them, and the role pair is left alone
    named = page("Debtor", "Creditor", "<table><tr><th>Grantor</th><th>Grantee</th></tr><tr><td>"
                 "TESTOWNER H</td><td>TESTLENDER I</td></tr></table>")  # fmt: skip
    got = ew.parse_detail(named)
    assert (got["grantors"], got["grantees"]) == (["TESTOWNER H"], ["TESTLENDER I"])
    # one role column alone, or a skipped label beside it, is not read
    lone = page("Debtor", "Book")
    assert ew.parse_detail(lone)["grantors"] == []


def test_eagleweb_refuses_typed_instruments_without_parties_but_not_an_image_batch() -> None:
    deed = CodeSpec("DEED", "grantor", "grantee")
    scans = CodeSpec("OTHER", "other", "other")
    config = dataclasses.replace(CONFIG, codes={"DEED": deed, "SCANNED IMAGES": scans})
    bare = "<fieldset><table><tr><td>no parties</td></tr></table></fieldset>"

    def adapter(kind: str) -> di.DayIndexAdapter:
        rows = [_row(f"D{i}", kind, f"70000{i}") for i in range(6)]
        site = Site({"results1": _results(6, rows), **{f"D{i}": bare for i in range(6)}})
        cls = type("T", (ew.EagleWeb,), {"source_id": CONFIG.source_id, "config": config})
        client = PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                              post_transport=site.post, sleep=lambda _s: None,
                              now=lambda: AT)  # fmt: skip
        built: di.DayIndexAdapter = cls(client=client)
        return built

    assert len(adapter("Scanned Images").search(DAY).docs) == 6
    with pytest.raises(di.SearchRefused, match="no party read from 6"):
        adapter("Deed").search(DAY)


def test_eagleweb_keeps_a_document_whose_page_fails_with_a_data_issue() -> None:
    rows = [_row(f"DOC{n}", "Deed Of Trust", f"70000{n:02d}") for n in range(12)]
    pages = {f"DOC{n}": _detail(["TESTOWNER A"], ["TESTLENDER BANK"]) for n in range(12)}
    pages["DOC3"] = "HTTP 500"
    pages["DOC7"] = "HTTP 404"
    site = Site({"results1": _results(12, rows), **pages})
    found = _adapter(site).search(DAY)
    assert found.read == 12
    broken = next(d for d in found.docs if d["number"] == "7000003")
    assert broken["detail_error"] == "HTTP 500" and broken["grantors"] == []
    assert sum(c[1].endswith("node=DOC3") for c in site.calls) == 1  # not retried
    # more than a tenth of the pages failing (and more than 2) refuses the day
    assert next(d for d in found.docs if d["number"] == "7000007")["detail_error"] == "HTTP 404"
    for n in (4, 5):
        pages[f"DOC{n}"] = "HTTP 500"
    with pytest.raises(di.SearchRefused, match="4 of 12 document pages failed"):
        _adapter(Site({"results1": _results(12, rows), **pages})).search(DAY)
    # a 403 is a refusal, not a missing page: it stops the day
    pages = {f"DOC{n}": _detail(["TESTOWNER A"], ["TESTLENDER BANK"]) for n in range(12)}
    pages["DOC1"] = "HTTP 403"
    with pytest.raises(RuntimeError, match="HTTP 403"):
        _adapter(Site({"results1": _results(12, rows), **pages})).search(DAY)


def test_eagleweb_reads_a_one_document_day_written_in_words() -> None:
    assert ew.parse_total("<p>You searched for: ...</p> One item found. 1") == 1
    assert ew.parse_total("<p>12 items found</p>") == 12
    assert ew.parse_total("<p>No results found</p>") == 0
    assert ew.parse_total("<p>Search</p>") is None


def test_eagleweb_keeps_a_document_id_with_hyphens_whole() -> None:
    # Benton WA's back-converted documents; cut at the hyphen, every one asked for the same page.
    page = "".join(
        f"<td><strong>Deed<br/>\n{n}</strong></td>"
        f"<td><a href='../eagleweb/viewDoc.jsp?node=DOCC-HistConv-{n}'>x</a></td>"
        for n in (1001, 1002)
    )
    assert [r["node"] for r in ew.parse_rows(page)] == ["DOCC-HistConv-1001", "DOCC-HistConv-1002"]


def test_eagleweb_reads_the_price_the_date_and_the_parcels_a_county_prints() -> None:
    def field(label: str, value: str) -> str:
        return (f'<span class="fieldLabel" style="x">{label}</span><span class="field" style="x">'
                f'<span class="text" >{value}&nbsp;</span></span>')  # fmt: skip

    page = (
        field("Consideration", "$68,000.00") + field("Document Date", "05/30/2025")
        + _detail(["TESTOWNER A"], ["TESTOWNER B"])
        + "<table class='sortableDataTable'><tr><th>Parcel Number</th></tr>"
        "<tr><td>0000061204&nbsp;</td></tr><tr><td>00016209X1</td></tr></table>"
    )  # fmt: skip
    assert ew.parse_extras(page) == {
        "amount": "$68,000.00", "executed": "05/30/2025", "parcels": ["0000061204", "00016209X1"],
    }  # fmt: skip
    site = Site({"results1": _results(1, [_row("DOC1", "Warranty Deed", "7000001")]), "DOC1": page})
    codes = {"WARRANTY DEED": CodeSpec("DEED", "grantor", "grantee", name="WARRANTY DEED")}
    config = dataclasses.replace(CONFIG, codes=codes, parcel_strip_zeros=True)
    adapter = _adapter(site)
    type(adapter).config = config
    fetched = adapter.fetch(FetchRequest({"day": str(DAY)}))
    rows = list(adapter.normalize(fetched))
    (doc,) = [r.row for r in rows if r.table == "instrument"]
    assert str(doc["consideration"]) == "68000.00"
    assert str(doc["executed_on"]) == "2025-05-30"
    parcels = [r.row["parcel_uid"] for r in rows if r.table == "instrument_parcel"]
    assert parcels == ["53063-61204", "53063-00016209X1"]
    masked = type(adapter).scrub_fixture(fetched.content).decode()
    assert "0000061204" not in masked and "TESTPARCEL1" in masked
