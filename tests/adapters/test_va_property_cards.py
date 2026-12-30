"""Virginia property cards: paging, the disclaimer, and parcel ids equal to the debt lists'."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import Response
from equity.adapters.rows import canonical_json
from equity.adapters.va_property_cards import (
    PREFIXES,
    PropertyCardError,
    cards,
    page_number,
    property_card_adapters,
    read_prefix,
)
from equity.adapters.va_treasurer import HEAD as HEAD_TICKETS
from equity.adapters.va_treasurer import NONE_FOUND, P, parcel_id

BASE = "https://example.gov/applications"
HIDDEN = '<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="{}" />'
HEAD = ("<tr><th>&nbsp;</th><th>Name</th><th>Property Address</th><th>Map ID</th>"
        "<th>Seq.</th></tr>")  # fmt: skip


def _row(i: int, name: str, street: str, pin: str, seq: str = "1") -> str:
    link = f"<a href=\"javascript:__doPostBack('gvResults','select${i}')\">Select</a>"
    return "<tr>" + "".join(f"<td>{c}</td>" for c in (link, name, street, pin, seq)) + "</tr>"


def _pager(current: int, last: int) -> str:
    cells = "".join(
        f"<td><span>{n}</span></td>" if n == current
        else f"<td><a href=\"javascript:__doPostBack('gvResults','Page${n}')\">{n}</a></td>"
        for n in range(1, last + 1)
    )  # fmt: skip
    return f'<tr><td colspan="5"><table><tr>{cells}</tr></table></td></tr>'


def _results(number: int, rows: list[str], last: int) -> str:
    pager = _pager(number, last) if last > 1 else ""
    return HIDDEN.format(f"page{number}") + f"<table>{HEAD}{''.join(rows)}{pager}</table>"


PAGES = {
    1: [_row(0, "TESTOWNER ONE &amp; TWO", "0", " 1HH068001 A   "),
        _row(1, "TESTOWNER THREE LLC", "10 TEST ST", "1HH068002")],
    2: [_row(0, "TESTOWNER FOUR", "12 TEST ST", "1HH068003", "1"),
        _row(1, "TESTOWNER FOUR", "12 TEST ST", "1HH068003", "2")],
}  # fmt: skip


class Site:
    """The site as it answers: a disclaimer, the search menu, the form, then the pages."""

    def __init__(self, disclaimer: bool = True, stuck: bool = False, last: int = 2) -> None:
        self.disclaimer, self.stuck, self.last = disclaimer, stuck, last
        self.posts: list[dict[str, str]] = []

    def _answer(self, text: str) -> Response:
        return Response(BASE, 200, text.encode(), "text/html", datetime.now(UTC))

    def get(self, url: str, params: Mapping[str, Any] | None = None) -> Response:
        name = "btnAccept" if self.disclaimer else "btnMapNum"
        return self._answer(HIDDEN.format("a") + f'<input name="{name}" value="I Accept" />')

    def post_form(self, url: str, data: Mapping[str, str]) -> Response:
        self.posts.append(dict(data))
        if "btnAccept" in data:
            assert url.endswith("/TXdisclaimer/Webform1.aspx")
            return self._answer(HIDDEN.format("b") + '<input name="btnMapNum" value="Map ID" />')
        if data.get("__EVENTARGUMENT", "").startswith("Page$"):
            number = 1 if self.stuck else int(data["__EVENTARGUMENT"][5:])
            return self._answer(_results(number, PAGES[number], self.last))
        if "txtGlobalMapSearch" in data:
            if data["txtGlobalMapSearch"] != "1":
                return self._answer(HIDDEN.format("c") + "NO RECORDS FOUND")
            return self._answer(_results(1, PAGES[1], self.last))
        assert data["btnMapNum"] == "Map ID"
        return self._answer(HIDDEN.format("c") + '<input name="txtGlobalMapSearch" value="" />')


@pytest.mark.parametrize("disclaimer", [True, False])
def test_every_page_of_a_prefix_is_read_in_order(disclaimer: bool) -> None:
    site = Site(disclaimer)
    got = read_prefix(site, BASE, "1")
    assert [c["Map ID"] for c in got] == ["1HH068001 A", "1HH068002", "1HH068003", "1HH068003"]
    assert got[0]["Name"] == "TESTOWNER ONE & TWO"
    assert site.posts[-1]["__EVENTARGUMENT"] == "Page$2"
    assert site.posts[-1]["__VIEWSTATE"] == "page1"  # each page is asked for from the last one


def test_a_prefix_without_cards_is_empty_and_a_limit_stops_the_paging() -> None:
    assert read_prefix(Site(), BASE, "Z") == []
    site = Site()
    assert len(read_prefix(site, BASE, "1", limit=2)) == 2
    assert not any(p.get("__EVENTARGUMENT") for p in site.posts)


def test_a_pager_that_does_not_move_stops_the_load() -> None:
    with pytest.raises(PropertyCardError, match="asked for page 2, got 1"):
        read_prefix(Site(stuck=True), BASE, "1")


def test_a_page_of_another_shape_is_refused() -> None:
    with pytest.raises(PropertyCardError, match="not the card list"):
        cards("<table><tr><th>Owner</th></tr></table>")
    with pytest.raises(PropertyCardError, match="without cards"):
        cards(f"<table>{HEAD}</table>")
    assert page_number("<table></table>") == 1


def test_owner_rows_carry_the_debt_lists_parcel_uid() -> None:
    adapters = {a.source_id: a for a in property_card_adapters()}
    buchanan = adapters["va.buchanan.property_cards"]
    request = FetchRequest({"prefix": "1"})
    rows = list(buchanan(Site()).normalize(buchanan(Site()).fetch(request)))  # type: ignore[call-arg]
    by = {t: [r.row for r in rows if r.table == t] for t in {r.table for r in rows}}
    assert [p["parcel_uid"] for p in by["parcel"]] == [
        f"51027-{parcel_id(x, False)}" for x in ("1HH068001 A", "1HH068002", "1HH068003")
    ]  # as va.buchanan.delinquent_taxes writes them
    assert len(by["owner_snapshot"]) == 3  # two cards of one parcel name its owner once
    assert [p["party_kind"] for p in by["party"]][1] == "org"
    assert [a["line1"] for a in by["address"]] == ["10 TEST ST", "12 TEST ST"]  # not '0'


def test_every_first_character_is_a_partition() -> None:
    adapter = property_card_adapters()[0]()
    parts = [p["prefix"] for p in adapter.partitions()]
    assert len(parts) == len(set(parts)) == len(PREFIXES) and parts[0] == "space"
    with pytest.raises(ValueError, match="bad map number prefix"):
        adapter.fetch(FetchRequest({"prefix": "12"}))


class TicketSite:
    """The treasurer's account search: one ticket list per account number."""

    def __init__(self, accounts: Mapping[str, list[tuple[str, str, str]]]) -> None:
        self.accounts = accounts

    def _answer(self, text: str) -> Response:
        return Response(BASE, 200, text.encode(), "text/html", datetime.now(UTC))

    def get(self, url: str, params: Mapping[str, Any] | None = None) -> Response:
        return self._answer(HIDDEN.format("a") + f'<input name="{P}btnAccount" value="Account" />')

    def post_form(self, url: str, data: Mapping[str, str]) -> Response:
        account = data.get(P + "txtAccount")
        if account is None:
            return self._answer(HIDDEN.format("b") + f'<input name="{P}txtAccount" value="" />'
                                f'<input name="{P}btnSearch" value="Search" />')  # fmt: skip
        found = self.accounts.get(account)
        if found is None:
            return self._answer(NONE_FOUND)
        heads = (*HEAD_TICKETS, "Description", "Map ID", "Balance")
        table = "<tr>" + "".join(f"<th>{h}</th>" for h in heads) + "</tr>"
        for year, owner, pin in found:
            cells = (f"RE{year}", "77", "1", account, f"12/05/{year}", owner, "LOT", pin, "$0.00")
            table += "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"
        return self._answer(f"<table>{table}</table>")


def test_without_cards_the_newest_ticket_names_the_owner() -> None:
    surry = {a.source_id: a for a in property_card_adapters()}["va.surry.parcel_owners"]
    site = TicketSite({
        "1": [("2024", "TESTOWNER OLD", "15 8G"), ("2026", "TESTOWNER NEW", "15 8G")],
        "3": [("2009", "TESTOWNER GONE", "15 8H")],  # no ticket since: split or merged away
    })  # fmt: skip
    adapter = surry(site)  # type: ignore[call-arg]
    got = adapter.fetch(FetchRequest({"from": "1", "to": "4"}))
    got = replace(got, retrieved_at=datetime(2026, 12, 28, tzinfo=UTC))
    rows = list(adapter.normalize(got))
    assert [r.row["parcel_uid"] for r in rows if r.table == "owner_snapshot"] == ["51181-15-8G"]
    assert [r.row["raw_name"] for r in rows if r.table == "party"] == ["TESTOWNER NEW"]


def test_two_accounts_under_one_map_number_keep_both_owners_and_their_years() -> None:
    surry = {a.source_id: a for a in property_card_adapters()}["va.surry.parcel_owners"]
    site = TicketSite({
        "1": [("2025", "TESTOWNER ONE", "15 8G")],
        "2": [("2026", "TESTOWNER TWO", "15 8G")],
    })  # fmt: skip
    adapter = surry(site)  # type: ignore[call-arg]
    got = adapter.fetch(FetchRequest({"from": "1", "to": "2"}))
    got = replace(got, retrieved_at=datetime(2026, 12, 28, tzinfo=UTC))
    rows = [r.row for r in adapter.normalize(got) if r.table == "owner_snapshot"]
    # The 2025 ticket says who owned it in 2025, not who owns it on the day it was read.
    assert [r["observed_on"] for r in rows] == [date(2025, 12, 31), date(2026, 12, 28)]
    assert [r["owner_seq"] for r in rows] == [1, 2]


def test_cards_of_one_map_number_that_disagree_give_no_address() -> None:
    adapter = {a.source_id: a for a in property_card_adapters()}["va.buchanan.property_cards"]()
    card = {"Map ID": "1HH068001 A", "Name": "TESTOWNER ONE", "Property Address": "10 TEST ST"}
    other = {**card, "Name": "TESTOWNER TWO", "Property Address": "99 TEST RD"}
    same = {**other, "Property Address": "10  TEST ST"}

    def addresses(*cards: dict[str, str]) -> list[Any]:
        got = Fetched("va.buchanan.property_cards", BASE, datetime(2026, 12, 28, tzinfo=UTC), 200,
                      canonical_json({"cards": list(cards)}), "application/json")  # fmt: skip
        return [r.row["line1"] for r in adapter.normalize(got) if r.table == "address"]

    assert addresses(card, same) == ["10 TEST ST"]
    assert addresses(card, other) == []


def test_a_search_with_one_match_opens_the_card_without_a_list() -> None:
    card = (
        '<span id="lblAddress" class="x">12 TEST ST</span><span id="lblName" class="x">'
        'TESTOWNER, ONE   </span><span id="lblMapNum" class="x">BB000001    A  </span>'
    )
    assert cards(card) == [
        {"Name": "TESTOWNER, ONE", "Property Address": "12 TEST ST", "Map ID": "BB000001 A",
         "Seq": "1"}]  # fmt: skip
    with pytest.raises(PropertyCardError):
        cards('<span id="lblName"></span><span id="lblMapNum"></span>')
