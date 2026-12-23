"""QPayBill tax search: splitting cut answers, which bills are kept, and the bill's own page."""

from __future__ import annotations

import csv
import html
import io
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

import pytest

from equity.adapters.http import Response
from equity.adapters.qpaybill import QPayBillError, export_unpaid
from equity.adapters.registry import by_source_id

AT = datetime(2026, 12, 23, tzinfo=UTC)
URL = "https://testtreasurer.qpaybill.test"
BOX = "ctl00$MainContent$"
HEADS = ("Notice No.", "Name / Property Address", "Year", "Description", "Identification No.",
         "Type", "Status", "Payment Date", "Amount", "", "")  # fmt: skip


def _bill(n: int, owner: str, **more: Any) -> dict[str, Any]:
    return {"n": f"{n:09d}", "owner": owner, "status": "Unpaid", "kind": "RealEstate", **more}


class Site:
    """A county site holding `bills` of 2024: 25 a page, at most 100, by owner."""

    def __init__(self, bills: list[dict[str, Any]], **odd: Any) -> None:
        self.bills, self.odd = sorted(bills, key=lambda b: str(b["owner"])), odd
        self.asked: list[str] = []
        self.opened: list[str] = []

    def _resp(self, url: str, body: str) -> Response:
        return Response(url, 200, body.encode(), "text/html", AT)

    def _form(self, name: str, grid: str = "", note: str = "") -> str:
        value = f'value="{html.escape(name)}" ' if name else ""
        return (
            f'{self.odd.get("top", "")}<input type="hidden" name="__VIEWSTATE" value="a&amp;b" />'
            f'<span id="ctl00_MainContent_lblError" style="x">{note}</span>'
            '<option value="2024">2024</option>'
            f'<input name="{BOX}txtCriteriaBox" type="text" {value}/>{grid}'
        )

    def get(self, url: str) -> Response:
        if "Details" not in url:
            return self._resp(url, self._form(""))
        n = url.split("receiptNo=")[1].split("&")[0]
        bill = next(b for b in self.bills if b["n"] == n)
        self.opened.append(n)
        shown = {
            "lblReceiptNo": self.odd.get("receipt", n),
            "lblName": bill["owner"],
            "lblMapNo": "073-08-14-016 001",
            "lblDorNo": "99123",
            "lblPropAddress": "9 TEST ST",
            "LabelAddress": bill.get(
                "mail", "C/O TESTOWNER<br>PO BOX 9<br>UNION      SC 29379 1234"
            ),
            "lblDesc": "LOT 9",
            "lblPenalty": "$7.62",
            "lblCost": "$1,105.00",
            "lblMarketVal": "12,700",
            "lblNoticeIssueDate": bill.get("issued", "09/26/24"),
        }
        spans = (f'<span id="ctl00_MainContent_{k}">{v}</span>' for k, v in shown.items())
        return self._resp(url, "".join(spans))

    def post_form(self, url: str, fields: Mapping[str, str]) -> Response:
        assert fields["__VIEWSTATE"] == "a&b"
        assert fields[BOX + "PaidStatus"] == "radUnpaidButton"
        assert fields[BOX + "ddlYearList"] == "2024"
        if self.odd.get("deaf"):
            return self._resp(url, self._form(""))
        name = fields[BOX + "txtCriteriaBox"]
        page = int((fields["__EVENTARGUMENT"] or "Page$1").split("$")[1])
        if page == 1:
            self.asked.append(name)
        hits = [b for b in self.bills if name == "%" or str(b["owner"]).startswith(name.strip())]
        note = "Too many hits. Please use more specific search terms." if len(hits) > 100 else ""
        hits = hits[:100]
        rows = "".join(
            f'<tr class="{"gvrow" if i % 2 else "gvaltrow"}"><td>{b["n"]}</td>'
            f"<td>{b['owner']}<br/>9 TEST ST</td><td>2024</td><td>LOT ...</td><td>073</td>"
            f"<td>{b['kind']}</td><td>{b['status']}</td><td> </td><td>$1,163.41</td>"
            f'<td><a href="TaxesDetailsType4.aspx?receiptNo={b["n"]}&amp;recID=7">View</a></td>'
            "<td></td></tr>"
            for i, b in enumerate(hits[(page - 1) * 25 : page * 25])
        )
        pages = -(-len(hits) // 25)
        links = "".join(
            f'<a href="javascript:__doPostBack(&#39;g&#39;,&#39;Page${p}&#39;)">{p}</a>'
            for p in range(1, pages + 1)
            if p != page
        )
        heads = "".join(f"<th>{h}</th>" for h in self.odd.get("heads", HEADS))
        grid = (
            f'<table class="gridview" id="ctl00_MainContent_gvSearchResults"><tr>{heads}</tr>{rows}'
            f'<tr class="pager"><td><table><tr>{links}</tr></table></td></tr></table>'
        )
        if not hits:
            none = "<tr><td>No records matched the search criteria provided.</td></tr>"
            grid = f'<table id="ctl00_MainContent_gvSearchResults">{none}</table>'
        return self._resp(url, self._form(name, grid, note))


def _rows(site: Site, **params: str) -> list[dict[str, str]]:
    content = export_unpaid(site, URL, {"year": "2024", **params}).content
    return list(csv.DictReader(io.StringIO(content.decode())))


def test_a_bill_is_read_from_the_list_and_its_own_page() -> None:
    (row,) = _rows(Site([_bill(7, "TESTOWNER ONE")]))
    assert row == {
        "Bill": "2024-000000007", "Notice": "000000007", "Tax Year": "2024", "Status": "Unpaid",
        "Owner": "TESTOWNER ONE", "Mail Street": "PO BOX 9", "Mail City": "UNION",
        "Mail State": "SC", "Mail Zip": "29379", "Property Address": "9 TEST ST",
        "Map Number": "073-08-14-016 001", "Tax Id": "99123", "Description": "LOT 9",
        "Amount Due": "1163.41", "Penalty": "7.62", "Cost": "1105.00", "Market Value": "12700",
        "Issue Date": "2024-09-26", "Lien Date": "2023-12-31",
    }  # fmt: skip


def test_a_county_names_the_first_column_its_own_way() -> None:
    assert len(_rows(Site([_bill(7, "TESTOWNER ONE")], heads=("Receipt No.", *HEADS[1:])))) == 1


def test_a_bill_without_a_mailing_address_or_issue_date() -> None:
    (row,) = _rows(Site([_bill(7, "TESTOWNER ONE", mail="", issued="")]))
    assert (row["Mail Street"], row["Mail City"], row["Issue Date"]) == ("", "", "")


def test_paid_bills_are_left_out_and_sold_ones_kept() -> None:
    site = Site([_bill(1, "A", status="Paid"), _bill(2, "B", status="Sold at Tax Sale")])
    assert [r["Status"] for r in _rows(site)] == ["Sold at Tax Sale"]
    assert site.opened == ["000000002"]
    assert export_unpaid(Site([]), URL, {"year": "2024"}).content == b""


def test_an_answer_of_a_few_pages_is_read_whole() -> None:
    site = Site([_bill(n, f"TESTOWNER {n:03d}") for n in range(99)])
    assert len(_rows(site)) == 99
    assert site.asked == ["%"]


def test_a_cut_answer_is_split_by_the_owners_name() -> None:
    bills = [_bill(n, f"TESTOWNER {n:03d}") for n in range(130)] + [_bill(900, "1ST TEST LLC")]
    site = Site(bills)
    assert len(_rows(site)) == 131
    assert "TESTOWNER 0" in site.asked
    assert not any(set(q) & set("%_'") for q in site.asked[1:])


def test_a_sample_does_not_split() -> None:
    site = Site([_bill(n, f"TESTOWNER {n:03d}") for n in range(130)])
    assert len(_rows(site, limit="3")) == 3
    assert (site.asked, len(site.opened)) == (["%"], 3)


def test_bills_seen_only_in_a_cut_answer_are_counted_or_refused() -> None:
    many = [_bill(n, f"TESTOWNER {n:03d}") for n in range(130)]
    export = export_unpaid(Site([*many, _bill(900, "*TEST")]), URL, {"year": "2024"})
    assert export.hidden == 1
    with pytest.raises(QPayBillError, match="3 of 133 bills show only in answers that were cut"):
        export_unpaid(
            Site([*many, *(_bill(900 + n, f"*TEST {n}") for n in range(3))]), URL, {"year": "2024"}
        )


def test_a_trailing_space_is_trimmed_by_the_site_and_does_not_loop() -> None:
    names = [f"M {c}{n}" for c in "AB" for n in range(60)]
    assert len(_rows(Site([_bill(n, o) for n, o in enumerate(names)]))) == 120


def test_one_name_with_over_a_hundred_bills_is_refused() -> None:
    with pytest.raises(QPayBillError, match="over 100 bills for one owner name"):
        _rows(Site([_bill(n, "TESTOWNER " * 4) for n in range(101)]))


@pytest.mark.parametrize(
    ("odd", "error"),
    [
        ({"deaf": True}, "did not search"),
        ({"top": "<div class='g-recaptcha'></div>"}, "CAPTCHA"),
        ({"heads": ("Notice No.", "Name")}, "columns changed"),
        ({"receipt": "1"}, "the page is not bill"),
    ],
)
def test_a_page_that_is_not_the_answer_is_refused(odd: dict[str, Any], error: str) -> None:
    with pytest.raises(QPayBillError, match=error):
        _rows(Site([_bill(7, "TESTOWNER ONE")], **odd))


def test_an_unknown_status_kind_or_year_is_refused() -> None:
    with pytest.raises(QPayBillError, match="Under Appeal"):
        _rows(Site([_bill(7, "TESTOWNER ONE", status="Under Appeal")]))
    with pytest.raises(QPayBillError, match="a Vehicle bill"):
        _rows(Site([_bill(7, "TESTOWNER ONE", kind="Vehicle")]))
    with pytest.raises(QPayBillError, match="no search form that offers 1999"):
        export_unpaid(Site([]), URL, {"year": "1999"})


def test_a_partition_is_a_tax_year_that_is_late() -> None:
    adapter = by_source_id("sc.union.delinquent_taxes")()
    years = [p["year"] for p in adapter.partitions()]  # type: ignore[attr-defined]
    assert (len(years), int(years[-1])) == (10, datetime.now(UTC).year - 1)
