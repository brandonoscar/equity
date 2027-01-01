"""Tyler iTax: paging through the account list, what counts as past due, and what is refused."""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest

from equity.adapters.base import FetchRequest
from equity.adapters.http import Response
from equity.adapters.itax import ItaxError, account, export_delinquent, is_lien, unpaid
from equity.adapters.registry import by_source_id

AT = datetime(2026, 12, 23, tzinfo=UTC)
ID = "_ctl0_ContentPlaceHolder1_"
GRID = "_ctl0$ContentPlaceHolder1$dgResults$_ctl1$"
HEAD = ("Tax Year", "Due Date", "Statement#", "Half", "Tax Amount", "Interest", "Penalty",
        "Discount", "Total Due", "&nbsp;")  # fmt: skip
HALVES = [  # year, due, tax, interest, penalty, total
    ("2025", "5/31/2026", "$100.00", "$5.00", "$2.00", "$107.00"),
    ("2026", "11/30/2026", "$1,200.50", "$6.00", "$24.00", "$1,230.50"),
    ("2026", "6/1/2027", "$1,200.50", "$0.00", "$0.00", "$1,200.50"),
]


def _span(name: str, value: str) -> str:
    return f'<span id="{ID}{name}">{value}</span>'


def _payoff(account: str, halves: Sequence[tuple[str, ...]] = HALVES, head: Any = HEAD) -> str:
    rows = [[y, d, "9", "1st", t, i, p, "&nbsp;", s, "Add"] for y, d, t, i, p, s in halves]
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in [head, *rows])
    return (
        _span("lblTaxID", account)
        + _span("lblUnpaidheader", "<b>Total payoff amount as of 12/22/2026:</b>")
        + f'<table id="{ID}dgPayoff">{body}</table>'
    )


class Site:
    """An iTax site: accounts by number, delinquent when in `late` (account -> type)."""

    def __init__(self, total: int, late: Mapping[int, str], **odd: Any) -> None:
        self.total, self.late, self.odd = total, late, odd
        self.page = 0
        self.turns = 0
        self.opened: list[str] = []

    def _resp(self, url: str, body: str) -> Response:
        return Response(url, 200, body.encode(), "text/html", AT)

    def get(self, url: str) -> Response:
        if "detail.aspx" in url:
            acct = url.split("=")[1]
            self.opened.append(acct)
            if acct in self.odd.get("closed", ()):
                return self._resp(url, "<p>search</p>")
            return self._resp(
                url,
                ("" if self.odd.get("unlinked") else '<a href="payoff.aspx">Pay Taxes</a>')
                + _span("lblTaxID", acct)
                + _span("lblStatus", self._page_status(acct))
                + _span("lblOwners", "TESTOWNER A<br>TESTOWNER B &amp; C<br>")
                + _span("lblMailing", "C/O TESTOWNER D<br>9 TEST ST<br> HELENA, MT 596241420")
                + "<b>2026 Legal Records:</b> Geo Code: 05-1888-30-1-31-01-0000 Deed Book: M1 "
                "Property address: 14 TEST AVE, EAST HELENA MT 59635-1200 Subdivision: X "
                "Geo Code: 05-1888-30-1-31-02-0000 Property address: S TEST RD, HELENA MT",
            )
        if "payoff.aspx" in url:
            if self.opened[-1] in self.odd.get("assigned", ()):
                return self._resp(
                    url,
                    _span("lblUnpaidheader", "Total payoff amount as of 12/22/2026:")
                    + _span("lblAssignmentMessage", self.odd["sold"]),
                )
            return self._resp(url, _payoff(self.odd.get("payoff", self.opened[-1])))
        name = self.odd.get("box", "txtOwnerName")
        box = f'<input name="_ctl0:ContentPlaceHolder1:{name}" type="text" />'
        return self._resp(
            url,
            '<input type="hidden" name="__VIEWSTATE" value="a" />' + box + self.odd.get("home", ""),
        )

    def post_form(self, url: str, fields: Mapping[str, str]) -> Response:
        if url.endswith("default.aspx"):
            assert fields[f"_ctl0:ContentPlaceHolder1:{self.odd.get('box', 'txtOwnerName')}"] == "%"
            self.page = 1
        else:
            self.turns += 1
            assert set(fields) == {"__VIEWSTATE", "__EVENTTARGET", "__EVENTARGUMENT"}
            if not self.odd.get("stuck"):
                self.page = int(fields["__EVENTTARGET"].rsplit("p", 1)[1])
        return self._resp(url, self._list())

    def _list(self) -> str:
        pages, start = -(-self.total // 50), (self.page - 1) // 10 * 10 + 1
        link = '<a href="javascript:__doPostBack(&#39;{}p{}&#39;,&#39;&#39;)">{}</a>&nbsp;'
        pager = link.format(GRID, start - 1, "...") if start > 1 else ""
        for n in range(start, min(start + 10, pages + 1)):
            pager += f"<span>{n}</span>" if n == self.page else link.format(GRID, n, n)
        pager += link.format(GRID, start + 10, "...") if start + 10 <= pages else ""
        first, last = (self.page - 1) * 50 + 1, min(self.page * 50, self.total)
        rows = "".join(
            f'<tr bgcolor="White">\n<td width="70"><a href="detail.aspx?taxid={n}" target="_self">'
            f"{n}</a></td><td><font>{self._status(n)}</font></td><td>{self.late.get(n, 'RE')}</td>"
            "<td>TESTOWNER A</td><td>x</td><td>y</td></tr>"
            for n in range(first, last + 1 - int(self.odd.get("short", 0)))
        )
        return (
            f'<input type="hidden" name="__VIEWSTATE" value="p{self.page}" />Displaying records '
            f"{first} to {last} of {self.total:,}<table><tr><td>{pager}</td></tr>{rows}</table>"
        )

    def _page_status(self, acct: str) -> str:
        if acct in self.odd.get("assigned", ()):
            return "<font>Delinquent, Assignment Taken</font>"
        return self._status(int(acct))

    def _status(self, n: int) -> str:
        if n in self.late:
            return "Delinquent Bankruptcy" if n % 2 else "Delinquent"
        return str(self.odd.get("status", "Current" if n % 2 else "Paid"))


def _export(site: Site, **params: str) -> list[dict[str, str]]:
    content = export_delinquent(site, "https://itax.test/XMT/", params).content
    return list(csv.DictReader(io.StringIO(content.decode())))


def test_slices_cover_the_list_and_jump_ten_pages_at_a_time() -> None:
    late = {3: "RE", 501: "RE", 1204: "RE", 1230: "RE"}  # 25 pages
    got = []
    for i in range(3):
        site = Site(1230, late)
        got += [r["Account"] for r in _export(site, slice=str(i), slices="3")]
    assert got == ["3", "501", "1204", "1230"]
    assert site.turns == 10  # pages 11, then 17..25: not the 16 before them


def test_an_account_is_its_past_due_halves() -> None:
    (row, mobile) = _export(Site(60, {7: "RE", 52: "MH"}))
    assert row["Status"] == "Delinquent Bankruptcy"
    # The half due 6/1/2027 is not late on 12/22/2026.
    assert (row["Past Due"], row["Tax"], row["Interest"], row["Penalty"]) == (
        "1337.50", "1300.50", "11.00", "26.00"
    )  # fmt: skip
    assert (row["Oldest Due Date"], row["Tax Years"], row["As Of"]) == (
        "2026-05-31", "2025 2026", "2026-12-22"
    )  # fmt: skip
    assert row["Owner"] == "TESTOWNER A | TESTOWNER B & C"
    assert [row[f"Mail {f}"] for f in ("Street", "City", "State", "Zip")] == [
        "9 TEST ST", "HELENA", "MT", "59624"
    ]  # fmt: skip
    assert [row[f"Site {f}"] for f in ("Address", "City", "Zip")] == [
        "14 TEST AVE", "EAST HELENA", "59635"
    ]  # fmt: skip
    assert row["Geocodes"] == "05188830131010000 05188830131020000"
    assert mobile["Geocodes"] == ""  # the land under a mobile home is someone else's


@pytest.mark.parametrize(
    "sold",
    [
        "An assignment has been taken on this property.",
        "A Certificate of Purchase has been taken on this property.",
        # Lincoln and Albany County, WY, 2026-12-31. Lincoln prints a total beside this, and says
        # it is not current.
        "An active Certificate of Purchase exists for this property. For current payoff "
        "information, please contact the Lincoln County Treasurer at (555) 555-0100.",
        '<div align="center"><b>There is a tax lien attached to this parcel.</b><br>  Please call '
        "(555) 555-0100 for details and payoff information.</div>",
    ],
)
def test_an_assigned_tax_lien_has_no_amount(sold: str) -> None:
    (row,) = _export(Site(60, {8: "RE"}, assigned=("8",), sold=sold))
    assert (row["Status"], row["Past Due"]) == ("Delinquent, Assignment Taken", "")
    assert row["As Of"] == "2026-12-22"


@pytest.mark.parametrize(
    ("status", "lien"),
    [
        ("Paid", False),
        ("Current", False),
        ("Delinquent", True),
        ("Delinquent Bankruptcy", True),
        ("Current Assignment Taken", True),
        ("Current, Certificate of Purchase Taken", True),
    ],
)
def test_an_assigned_lien_counts_even_when_the_county_is_paid(status: str, lien: bool) -> None:
    assert is_lien(status) is lien


def test_nothing_due_yet_leaves_the_amount_blank() -> None:
    assert unpaid(_payoff("1", HALVES[2:]))["Past Due"] == ""
    assert unpaid("<p>no payoff</p>")["As Of"] == ""
    assert unpaid(_payoff("1", []).replace("12/22/2026", "1/1/0001"))["As Of"] == ""


@pytest.mark.parametrize(
    ("odd", "message"),
    [
        ({"home": '<div class="g-recaptcha">'}, "CAPTCHA"),
        ({"stuck": True}, "asked for page 2"),
        ({"box": "txtLot"}, "no owner or street search form"),
        ({"short": 1}, "49 rows on a page"),
        ({"status": "Assigned"}, "status \\['Assigned'\\]"),
        ({"payoff": "8"}, "names another account, not account 7's"),
        ({"payoff": ""}, "names no account, not account 7's"),
        ({"assigned": ("7",), "sold": ""}, "names no account, not account 7's"),
        ({"payoff": "", "unlinked": True}, "account 7's own page links to no payoff page"),
        ({"closed": ("7", "8", "9")}, "3 of 3 delinquent accounts did not open"),
    ],
)
def test_an_answer_that_is_not_the_search_is_refused(odd: dict[str, Any], message: str) -> None:
    with pytest.raises(ItaxError, match=message):
        _export(Site(60, {7: "RE", 8: "RE", 9: "RE"}, **odd))


def test_a_few_closed_pages_are_counted() -> None:
    site = Site(60, {7: "RE", 8: "RE"}, closed=("8",))
    found = export_delinquent(site, "https://itax.test/XMT", {})
    assert found.hidden == 1
    assert len(re.findall("TESTOWNER A", found.content.decode())) == 1


def test_a_county_config_loads_the_accounts() -> None:
    cls = by_source_id("mt.sweet_grass.delinquent_taxes")
    adapter: Any = cls(Site(60, {7: "RE", 52: "MH"}))  # type: ignore[call-arg]
    assert list(adapter.partitions()) == [
        {"slice": "0", "slices": "2"},
        {"slice": "1", "slices": "2"},
    ]
    rows = [(r.table, dict(r.row)) for r in adapter.normalize(adapter.fetch(FetchRequest({})))]
    liens = [r for t, r in rows if t == "instrument"]
    assert [r["principal_amount"] for r in liens] == [Decimal("1337.50")] * 2
    assert {r["doc_type"] for r in liens} == {"TAX_LIEN_STATE"}
    assert [r["parcel_uid"] for t, r in rows if t == "instrument_parcel"] == [
        "30097-05188830131010000", "30097-05188830131020000"
    ]  # fmt: skip


def test_a_geocode_without_its_last_digit() -> None:
    """Prairie County groups the end 3-2 and leaves out the last digit, a 0."""
    page = "Legal Records: Geo Code: 45-2293-20-1-03-020-30 Deed Book: 1 Geo Code: 45-2173-16-4"
    assert account(page)["Geocodes"] == "45229320103020300"


@pytest.mark.parametrize(
    ("shown", "geocodes"),
    [  # as Albany, Converse, Johnson and Goshen counties write it; the last is too short to be one
        ("05-1673-33-2-52-010.00", "16733325201000"),
        ("13-3769-17-1-00-0100097", "37691710001000"),
        ("1651.82.2.74.120.01", "51822741200100"),
        ("0724.61.1.02.832.84.00", "24611028328400"),
        ("05-1673-33-2-5", ""),
    ],
)
def test_a_wyoming_geocode_is_the_state_layers_14_digits(shown: str, geocodes: str) -> None:
    page = (
        f"Legal Records: Geo Code: {shown} Property address: 5 TEST ST, TESTVILLE 000000000 Lot: 1"
    )
    row = account(page, "WY")
    assert row["Geocodes"] == geocodes
    assert (row["Site Address"], row["Site City"], row["Site Zip"]) == (
        "5 TEST ST",
        "TESTVILLE",
        "",
    )


@pytest.mark.parametrize(
    ("legal", "site"),
    [
        ("9 TEST ST Subdivision: (1) X, Y", ("9 TEST ST", "", "")),
        ("9 HWY 2, RAY ND 58849 TRS: T1, R9", ("9 HWY 2", "RAY", "58849")),
        ("9 TEST ST, LARAMIE WY 820704258 Legal: X", ("9 TEST ST", "LARAMIE", "82070")),
        ("0 Subdivision: (0000) 0000", ("", "", "")),
        ("HIGHVIEW DR Lot: 103", ("", "", "")),
    ],
)
def test_a_site_address_ends_at_the_next_label(legal: str, site: tuple[str, ...]) -> None:
    row = account(f"Legal Records: Geo Code: Property address: {legal}", "ND")
    assert tuple(row[f"Site {f}"] for f in ("Address", "City", "Zip")) == site


def test_an_account_number_is_kept_for_real_estate_only() -> None:
    rows = _export(Site(60, {7: "RE", 52: "MH"}))
    assert [r["Real Account"] for r in rows] == ["7", ""]


def test_a_county_without_an_owner_search_is_listed_by_street() -> None:
    rows = _export(Site(60, {7: "RE", 52: "RE"}, box="txtStreetName"))
    assert [r["Account"] for r in rows] == ["7", "52"]
