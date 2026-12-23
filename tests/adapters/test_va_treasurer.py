"""Virginia treasurers' real estate inquiry (equity.adapters.va_treasurer), on a fake site."""

from __future__ import annotations

import csv
import io
from collections.abc import Mapping
from datetime import UTC, date, datetime

import pytest

from equity.adapters.http import Response
from equity.adapters.va_treasurer import (
    BLOCKED,
    GAP,
    NONE_FOUND,
    VaTreasurerError,
    export_overdue,
    parcel_id,
    partitions,
)

URL = "https://eservices.testcounty.example/applications"
TODAY = date(2026, 12, 23)
M = "ctl00$MainContent$"
HEADS = ("&nbsp;Dept", "Ticket No.", "Seq.", "Account No.", "Due Date", "Name", "Description",
         "Map ID", "Balance", "&nbsp;")  # fmt: skip
STATE = '<input type="hidden" name="__VIEWSTATE" value="{}" />'


def _row(year: int, due: str, balance: str, owner: str = "TESTOWNER ANN", acct: int = 7) -> str:
    cells = (f"RE{year}", "120", "1", str(acct), due, owner, "LOT 5", "61   A   37B", balance, "")
    return "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"


class Site:
    """Accounts by number; the session is dropped before each account in `expire`."""

    def __init__(self, accounts: Mapping[int, list[str]], heads: tuple[str, ...] = HEADS) -> None:
        self.accounts, self.heads = accounts, heads
        self.expire: list[int] = []
        self.accepted = 0
        self.asked: list[int] = []

    def _resp(self, url: str, body: str, status: int = 200) -> Response:
        return Response(url, status, body.encode(), "text/html", datetime.now(UTC))

    def _disclaimer(self, url: str) -> Response:
        accept = f'<input type="submit" name="{M}btnAccept" value="I Accept These Terms" />'
        return self._resp(url, STATE.format("d") + accept)

    def get(self, url: str) -> Response:
        assert url == f"{URL}/REPublicInquiry/Webform1.aspx"
        return self._disclaimer(url)

    def post_form(self, url: str, fields: Mapping[str, str]) -> Response:
        if "TRdisclaimer" in url:
            assert fields[M + "btnAccept"] == "I Accept These Terms"
            assert fields["__VIEWSTATE"] == "d"
            self.accepted += 1
            button = f'<input type="submit" name="{M}btnAccount" value="Account No." />'
            return self._resp(url, STATE.format("m") + button)
        if fields.get(M + "btnAccount"):
            form = f'<input name="{M}txtAccount" type="text" />'
            form += f'<input type="submit" name="{M}btnSearch" value="Search" />'
            return self._resp(url, STATE.format("a") + form)
        assert fields["__VIEWSTATE"] == "a"
        assert fields[M + "btnSearch"] == "Search"
        number = int(fields[M + "txtAccount"])
        if number in self.expire:
            self.expire.remove(number)
            return self._disclaimer(url)
        self.asked.append(number)
        rows = self.accounts.get(number)
        if rows == [BLOCKED]:
            return self._resp(url, f"<div>{BLOCKED}</div>")
        if rows is None:
            return self._resp(url, f"<div>{NONE_FOUND}</div>")
        heads = "".join(f"<th>{h}</th>" for h in self.heads)
        return self._resp(url, f"<table><tr>{heads}</tr>{''.join(rows)}</table>")


def _export(site: Site, start: int = 7, end: str = "7", limit: str = "") -> list[dict[str, str]]:
    params = {"from": str(start), "to": end, "limit": limit}
    found = export_overdue(site, URL, params, today=TODAY)
    return list(csv.DictReader(io.StringIO(found.content.decode())))


def test_only_late_unpaid_tickets_with_the_current_owner() -> None:
    rows = [
        _row(2024, "12/5/2024", "$0.00"),
        _row(2025, "6/5/2025", "$1,238.12"),
        _row(2026, "12/7/2026", "$ -41.96"),
        _row(2027, "6/5/2027", "$99.00", "TESTOWNER BOB &amp; CO"),
    ]
    site = Site({7: rows})
    (row,) = _export(site)
    assert row == {
        "Ticket": "RE2025-120-1", "Department": "RE", "Tax Year": "2025", "Ticket Number": "120",
        "Sequence": "1", "Account": "7", "Due Date": "2025-06-05", "Owner": "TESTOWNER ANN",
        "Current Owner": "TESTOWNER BOB & CO", "Description": "LOT 5",
        "Map Number": "61 A 37B", "Parcel": "61-A-37B", "Balance": "1238.12"}  # fmt: skip


def test_a_blocked_account_is_counted_not_guessed() -> None:
    site = Site({7: [BLOCKED], 8: [_row(2025, "6/5/2025", "$5.00", acct=8)]})
    found = export_overdue(site, URL, {"from": "7", "to": "8"}, today=TODAY)
    assert (found.hidden, found.content.count(b"RE2025")) == (1, 1)


def test_parcel_ids_as_the_county_layers_write_them() -> None:
    assert parcel_id("42A16 9 3") == "42A16-9-3"
    assert parcel_id("004 050 11", split=True) == "004-05-0-11"
    assert parcel_id("052A 010 5", split=True) == "052A-01-0-5"


def test_a_prepayment_entry_is_not_a_bill() -> None:
    prepaid = _row(2025, "1/1/0001", "$0.00").replace("RE2025", "PRRE")
    assert _export(Site({7: [prepaid]})) == []
    assert len(_export(Site({7: [prepaid, _row(2025, "6/5/2025", "$5.00")]}))) == 1


def test_a_ticket_due_today_is_not_late() -> None:
    assert _export(Site({7: [_row(2026, "12/23/2026", "$5.00")]})) == []


def test_a_block_is_read_whole_across_gaps_and_a_lost_session() -> None:
    site = Site({n: [_row(2025, "6/5/2025", "$5.00", acct=n)] for n in (1, 3)})
    site.expire = [3]
    assert [r["Account"] for r in _export(site, 1, "4")] == ["1", "3"]
    assert site.asked == [1, 2, 3, 4]
    assert site.accepted == 2


def test_the_last_block_ends_after_a_run_of_unused_numbers() -> None:
    site = Site({501: [_row(2025, "6/5/2025", "$5.00", acct=501)]})
    assert len(_export(site, 501, "")) == 1
    assert site.asked[-1] == 501 + GAP


def test_limit_stops_early() -> None:
    site = Site({n: [_row(2025, "6/5/2025", "$5.00", acct=n)] for n in range(1, 9)})
    assert len(_export(site, 1, "8", "2")) == 2
    assert site.asked == [1, 2]


@pytest.mark.parametrize(
    ("rows", "heads", "what"),
    [
        ([_row(2025, "6/5/2025", "$5.00", acct=8)], HEADS, "got 8"),
        ([_row(2025, "soon", "$5.00")], HEADS, "reads"),
        ([_row(2025, "6/5/2025", "call us")], HEADS, "reads"),
        ([], HEADS, "without tickets"),
        ([_row(2025, "6/5/2025", "$5.00")], (*HEADS[:7], "Class", *HEADS[8:]), "columns changed"),
        ([_row(2025, "6/5/2025", "$5.00")], ("x",), "not the ticket list"),
    ],
)
def test_an_unexpected_page_loads_nothing(
    rows: list[str], heads: tuple[str, ...], what: str
) -> None:
    with pytest.raises(VaTreasurerError, match=what):
        _export(Site({7: rows}, heads))


def test_partitions_cover_every_number_and_the_last_is_open() -> None:
    assert partitions(1200) == [
        {"from": "1", "to": "500"}, {"from": "501", "to": "1000"},
        {"from": "1001", "to": ""}]  # fmt: skip


def test_a_credit_in_brackets_is_not_owed() -> None:
    rows = [_row(2024, "12/5/2024", "$12.00"), _row(2025, "12/5/2025", "($1,714.10)")]
    assert [r["Balance"] for r in _export(Site({7: rows}))] == ["12.00"]
