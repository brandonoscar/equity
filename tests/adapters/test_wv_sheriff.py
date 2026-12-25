"""West Virginia sheriffs' tax search: paging a district, and which tickets are overdue."""

from __future__ import annotations

import csv
import io
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest

from equity.adapters.http import Response
from equity.adapters.registry import by_source_id
from equity.adapters.wv_sheriff import WvSheriffError, district_parts, export_overdue

AT = datetime(2026, 12, 23, tzinfo=UTC)
WINTER, SPRING = date(2026, 12, 23), date(2027, 4, 1)
PARCEL = "https://mapwv.gov/parcel/?pid=44-04-004G-0002-0008"
URL = "http://testcounty.softwaresystems.test"
FIRST, SECOND = "251.06 If paid by: 12/31/2026", "239.40 If paid by: 03/01/2027"
HEADS = ("Ticket", "Type", "Taxpayer Name", "Address", "Map/Parcel", "Half Yr Tax")


def _ticket(n: int, **more: Any) -> dict[str, Any]:
    return {"n": str(n), "year": "2026", "tax": "239.40", "due": (FIRST, SECOND), **more}


class Site:
    """A county's search holding `tickets` in district 04, two to a page."""

    def __init__(self, tickets: list[dict[str, Any]], **odd: Any) -> None:
        self.tickets, self.odd, self.page = tickets, odd, 1
        self.opened: list[str] = []

    def _resp(self, url: str, body: str) -> Response:
        return Response(url, 200, body.encode("latin-1"), "text/html", AT)

    def _list(self, url: str) -> Response:
        pages = max(1, (len(self.tickets) + 1) // 2)
        rows = "".join(
            f'<tr class="gbg"> <TD class=left><A href="TICKET.html?TPTYR={t["year"]}&amp;'
            f'TPTICK={t["n"]}&amp;TPSX={t.get("suffix", " ")}" target=_blank >x</a></TD>'
            f"<td><A href=\"javascript:popup(f, '{PARCEL}',"
            f'8,8)">RE-Info</A></td><td>TESTOWNER ANN</td><td align="right"> <div class="popup '
            f'tamount" id=div1A> <div id=div1> <TABLE> </TABLE> </div> {t["tax"]} </div> </td></tr>'
            for t in self.tickets[2 * self.page - 2 : 2 * self.page]
        )
        heads = "".join(
            f'<th class="th"><font>{h}</font></th>' for h in self.odd.get("heads", HEADS)
        )
        skipped = self.odd.get("skipped", 0)
        shown = self.odd.get("shown", self.page + skipped)
        back = '<A href="SEARCH.html?TASK=PREV">Previous</a>' if self.page > 1 else ""
        back = self.odd.get("back", back)
        return self._resp(url, f"<table><tr>{heads}</tr>{rows}</table>{back}"
                               f"Page     {shown} of &nbsp;    {pages + skipped}    ")  # fmt: skip

    def _payable(self, url: str) -> Response:
        """The payment list of map 4G: at most `cap` tickets, never the cancelled ones."""
        assert "SDIST=04" in url
        assert "SMAP=4G&" in url
        rows = ""
        for t in [t for t in self.tickets if not t.get("gone")][: self.odd.get("cap", 100)]:
            cents = "".join(
                f"{int(Decimal(d.split()[0]) * 100):09d}" if d != "none due" else "0" * 9
                for d in (*t["due"], "none due")
            )
            rows += (
                f"<tr class=wbg><td><A href=\"javascript:popup(f, 'ticketp.html?TPTYR={t['year']}"
                f"&amp;TPTICK={t['n']}&amp;TPSX={t.get('suffix', '')}"
                f"&amp;PAY=00001{t.get('flags', 'YNY')}"
                f"{cents}&amp;RND=1',8,7)\">x</A></td><td>Real</td><td>TESTOWNER ANN</td>"
                "<td>9 TEST ST</td><td>1.00</td></tr>"
            )
        return self._resp(url, f"<table><tr><th>Amount Due</th></tr>{rows}</table>")

    def post_form(self, url: str, fields: Mapping[str, str]) -> Response:
        assert url == f"{URL}/INDEX.html"
        assert (fields["SDIST"], fields["rpb"], fields["pub"], fields["lyear"]) == (
            "04",
            "R",
            "U",
            "",
        )
        self.page = 1
        return self._list(url)

    def get(self, url: str) -> Response:
        if url.endswith("/index.html"):
            return self._resp(url, '<SELECT name="SDIST"><OPTION value=" "> Any </OPTION>'
                                   '<OPTION value="04"> 04 - TEST </OPTION></SELECT>')  # fmt: skip
        if "searchp.html" in url:
            return self._payable(url)
        if "TASK=NEXT" in url:
            self.page += 1
            return self._list(url)
        assert " " not in url
        if url.endswith("%20"):  # another ticket to most counties' sites: an empty form
            return self._resp(url, '<td class="title">First Half:</td> <td> none due</td>')
        n = url.split("TPTICK=")[1].split("&")[0]
        t = next(t for t in self.tickets if t["n"] == n)
        self.opened.append(n)
        cells = {
            "Ticket Number": self.odd.get("number", n.zfill(10)) + " " + t.get("suffix", ""),
            "Account Number": t.get("account", "00032297"),
            "Owner Name": t.get("owner", "TESTOWNER ANN<br />TESTOWNER BEN<br />"),
            "In Care of": "",
            "Address": t.get("address", "9 TEST ST<br />APT 2<br />SPENCER WV 25276 1234"),
            "Lending Inst": "TEST BANK",
        }
        rows = "".join(
            f'<td class="title">{k}:</td> <td class="data">{v}</td>' for k, v in cells.items()
        )
        due = "This ticket has been Canceled." if t.get("gone") else "".join(
            f'<td class="title" nowrap>{k}:</td> <td class="pdata"> {v}</td>'
            for k, v in zip(("First Half", "Second Half"),
                            t.get("page_due", t["due"]), strict=True))  # fmt: skip
        due = (
            '<td class="title2">Special Disposition:</td> <td></td> </tr> <tr><td colspan="10">'
            f'&nbsp;</td><td colsapn="2">{t.get("note", "")}</td></tr> </table>{due}'
        )
        due += f'<td class="title">Total Due:</td> <td class="pdata">{t.get("total", "")}</td>'
        land = {"Map": "4G", "Parcel": "0002 &nbsp;0008 &nbsp;0003", "Book": "1545", "Page": "420",
                "Tax Class": "2"}  # fmt: skip
        body = (
            f'{rows}<td rowspan="4" class="title">Property:</td> <td class="data">LOT 9</td></tr>'
            '<tr><td class="data">TEST ACRES</td></tr>'
            + "".join(
                f'<td class="title">{k}:</td> <td class="data">{v}</td>' for k, v in land.items()
            )
            + f'{due}<td class="title">Total</td> <td class="data"> 90420</td>'
        )
        return self._resp(url, body)


def _export(site: Site, today: date = WINTER, **more: Any) -> list[dict[str, str]]:
    found = export_overdue(site, URL, {"district": "04"}, ("04",), today=today, **more)
    return list(csv.DictReader(io.StringIO(found.content.decode())))


def test_overdue_ticket() -> None:
    row = _export(Site([_ticket(8)]))[0]
    assert (row["Ticket"], row["Owner"], row["Owner 2"]) == (
        "2026-8",
        "TESTOWNER ANN",
        "TESTOWNER BEN",
    )
    assert (row["Mail Street"], row["Mail City"]) == ("9 TEST ST APT 2", "SPENCER")
    assert (row["Mail State"], row["Mail Zip"]) == ("WV", "25276-1234")
    assert (row["Parcel"], row["Property"]) == ("04004G000200080003", "LOT 9 TEST ACRES")
    assert (row["Overdue"], row["Second Half Due"]) == ("251.06", "239.40")
    assert (row["Good Through"], row["Lien Date"]) == ("2026-12-31", "2026-07-01")
    assert (row["Assessed Value"], row["Deed Book"], row["Deed Page"]) == ("90420", "1545", "420")


def test_only_the_late_halves_count() -> None:
    half = _ticket(9, due=("none due", SECOND))
    assert _export(Site([half])) == []
    assert [r["Overdue"] for r in _export(Site([half, _ticket(8)]), SPRING)] == ["239.40", "490.46"]
    assert _export(Site([_ticket(8)]), date(2026, 9, 30)) == []


def test_small_tickets_are_kept_but_not_opened() -> None:
    small = ("9.10 If paid by: 12/31/2026", "8.90 If paid by: 03/01/2027")
    site = Site([_ticket(1, due=small, flags="XXX"), _ticket(2), _ticket(3)])
    rows = _export(site, detail_from=Decimal(250))
    assert [(r["Ticket"], r["Overdue"], r["Read From"], r["Payable Online"]) for r in rows] == [
        ("2026-1", "9.10", "list", "N"),
        ("2026-2", "251.06", "ticket", "Y"),
        ("2026-3", "251.06", "ticket", "Y"),
    ]
    assert (rows[0]["Owner"], rows[0]["Mail Street"]) == ("TESTOWNER ANN", "9 TEST ST")
    assert rows[0]["Parcel"] == "04004G000200080000"
    assert site.opened == ["2", "3"]


def test_a_cut_payment_list_hides_only_small_tickets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("equity.adapters.wv_sheriff.PAY_ROWS", 1)
    site = Site([_ticket(1), _ticket(2, tax="9.00"), _ticket(3, tax="600.00")], cap=1)
    found = export_overdue(site, URL, {"district": "04"}, detail_from=Decimal(500), today=WINTER)
    assert found.hidden == 1
    assert site.opened == ["3"]
    assert found.content.count(b"2026-07-01") == 2


def test_a_ticket_certified_to_the_auditor_is_left_to_the_state_list() -> None:
    gone = "Certified to State Auditor- Delinquent"
    assert _export(Site([_ticket(8, due=(gone, gone))], cap=0)) == []


def test_cancelled_tickets_and_suffixes() -> None:
    site = Site([_ticket(1, gone=True, year="2017"), _ticket(2, suffix="A")])
    assert [r["Ticket"] for r in _export(site)] == ["2026-2-A"]


def test_parts_share_out_the_maps() -> None:
    parts = district_parts("04", 3)
    assert district_parts("04", 1) == [{"district": "04"}]
    got = []
    for params in parts:
        found = export_overdue(Site([_ticket(1), _ticket(2)]), URL, params, today=WINTER)
        got.append(found.content.count(b"2026-07-01"))
    assert sorted(got) == [0, 0, 2]


def test_empty_district() -> None:
    assert export_overdue(Site([]), URL, {"district": "04"}, today=WINTER).content == b""


@pytest.mark.parametrize(
    ("odd", "why"),
    [
        ({"heads": ("Ticket", "Name")}, "columns changed"),
        ({"shown": 7, "back": "TASK=PREV"}, "page 1 of the list is missing"),
        ({"number": "0000000077"}, "asked for ticket 2026-8"),
    ],
)
def test_other_pages_are_refused(odd: dict[str, Any], why: str) -> None:
    with pytest.raises(WvSheriffError, match=why):
        _export(Site([_ticket(8)], **odd))


def test_a_list_may_start_at_a_higher_page_number() -> None:
    """Braxton district 01 opens at 'Page 2 of 19' with nothing before it."""
    tickets = [_ticket(n) for n in range(1, 6)]
    got = _export(Site(tickets, skipped=1))
    assert sorted(r["Ticket"] for r in got) == [f"2026-{n}" for n in range(1, 6)]
    with pytest.raises(WvSheriffError, match="page 2 of the list is missing"):
        _export(Site(tickets, shown=1))


def test_unknown_district_and_unread_due_are_refused() -> None:
    with pytest.raises(WvSheriffError, match="not in the config"):
        export_overdue(Site([]), URL, {"district": "04"}, ("01",), today=WINTER)
    with pytest.raises(WvSheriffError, match="due reads"):
        _export(Site([_ticket(8, due=("call us", SECOND))], cap=0))


def test_a_partition_per_district() -> None:
    adapter = by_source_id("wv.roane.delinquent_taxes")()
    assert {"district": "01"} in list(adapter.partitions())


def test_an_empty_form_is_refused() -> None:
    with pytest.raises(WvSheriffError, match="empty form"):
        _export(Site([_ticket(8, owner="", account="", due=("none due", "none due"))], cap=0))


def test_a_ticket_that_takes_no_half_keeps_the_wording() -> None:
    pending = "<small>Lien Sale Pending<br>Payment Prohibited</sm"
    rows = _export(Site([
        _ticket(8, page_due=(pending, pending)),
        _ticket(9, page_due=("Must pay Total Due",) * 2, note="Previously Sold"),
    ]))  # fmt: skip
    assert [(r["Due Status"], r["Overdue"], r["Second Half Due"]) for r in rows] == [
        ("Lien Sale Pending Payment Prohibited", "251.06", "239.40"),
        ("Must pay Total Due", "251.06", "239.40"),
    ]
    assert [r["Special Disposition"] for r in rows] == ["", "Previously Sold"]
    alone = _export(Site([
        _ticket(8, page_due=(pending, pending)),
        _ticket(9, page_due=("Must pay Total Due",) * 2, total="490.46 If paid by: 12/31/2026"),
    ], cap=0))  # fmt: skip
    assert [(r["Overdue"], r["First Half Due"]) for r in alone] == [("", ""), ("490.46", "")]


def test_a_new_wording_needs_an_amount_on_the_payment_list() -> None:
    odd = _ticket(8, page_due=("Under Review",) * 2)
    assert [(r["Due Status"], r["Overdue"]) for r in _export(Site([odd]))] == [
        ("Under Review", "251.06")
    ]
    with pytest.raises(WvSheriffError, match="Under Review"):
        _export(Site([odd], cap=0))
