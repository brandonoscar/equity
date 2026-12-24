"""Colorado's delinquent taxpayer lists: each debtor is opened for an address and tax lines, and a
listed total keeps the lines that make it up."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.co_delinquent import (
    ColoradoDelinquentTaxpayers,
    PageChanged,
    debtor_row,
    own_lines,
    parse_debtor,
    us_address,
)
from equity.adapters.tyler_selfservice import SessionTransport

LINES = [("Indiv Income", "12/31/2019", "100.00"), ("Indiv Income", "12/31/2020", "50.25"),
         ("Sales Tax", "03/31/2021", "7.00"), ("Withholding", "06/30/2021", "9.00")]  # fmt: skip
LISTED = {
    1: ("TESTOWNER A. ONE", "TESTOWNER SPOUSE", "150.25"),
    2: ("TESTOWNER A. ONE", "TESTOWNER SPOUSE", "100.00"),
    3: ("TESTOWNER A. ONE", "TESTOWNER SPOUSE", "999.00"),
}
ADDRESS = {"street": "1 TEST ST", "street2": "UNIT 2", "city": "DENVER", "state": "CO",
           "zip": "802020001"}  # fmt: skip


def _page(opened: int | None = None, last: str = "Amount Due") -> str:
    name = LISTED[opened][0] if opened else ""
    values = (name, "", *ADDRESS.values()) if opened else ("",) * 7
    labels = ("Name", "", "Address", "", "", "", "")
    fields = "".join(
        f'<span id="caption2_Dc-{i}5" class="CTE">{label}</span>'
        f'<input type="text" name="Dc-{i}5"  id="Dc-{i}5" value="{value}"  disabled>'
        for i, (label, value) in enumerate(zip(labels, values, strict=True), start=2))  # fmt: skip
    detail = "".join(
        f'<tr data-row="{i}" id="Dc-d5-{i}">' + "".join(f"<td>{c}</td>" for c in line) + "</tr>"
        for i, line in enumerate(LINES if opened else [], start=1))  # fmt: skip
    head = "".join(f'<th id="Dc-{i}-CH"><button type="button">{n}</button></th>'
                   for i, n in enumerate(("Name", "Spouse/DBA", last)))  # fmt: skip
    rows = "".join(
        f'<tr data-row="{i}" id="Dc-l5-{i}"><td><a data-linkid="Dc-i5-{i}">{row[0]}</a></td>'
        + "".join(f"<td>{c}</td>" for c in row[1:]) + "</tr>"
        for i, row in LISTED.items())  # fmt: skip
    return f"{fields}{detail}<a>Page 1 of 1</a>{head}{rows}"


def _site(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    pressed: list[str] = []
    menu = '<a data-linkid="Dg-1"><span>Delinquent Taxpayer Lists</span></a>'
    lists = ('<a data-linkid="Dc-1">List of delinquent persons</a>'
             '<a data-linkid="Dc-2">List of delinquent businesses</a>')  # fmt: skip

    def get(self: SessionTransport, url: str, headers: Mapping[str, str],
            timeout: float) -> tuple[int, bytes, str]:  # fmt: skip
        self.last_headers = {}
        if url.endswith("robots.txt"):
            return 404, b"", ""
        if "Load=1" not in url:
            return 200, b"<script>FWDC.setVerLast('1.A', 'HTML');</script>", ""
        return 200, json.dumps({"contents": [{"manager": menu}]}).encode(), ""

    def post(self: SessionTransport, url: str, headers: Mapping[str, str], body: bytes,
             timeout: float) -> tuple[int, bytes, str]:  # fmt: skip
        self.last_headers = {}
        link = re.search(rb"EVENT__=([\w-]+)", body)
        assert link is not None
        pressed.append(key := link[1].decode())
        page = lists if key == "Dg-1" else _page(
            int(key.rsplit("-", 1)[1]) if key.startswith("Dc-i5") else None)  # fmt: skip
        return 200, json.dumps({"html": page}).encode(), ""

    monkeypatch.setattr(SessionTransport, "get", get)
    monkeypatch.setattr(SessionTransport, "post", post)
    monkeypatch.setattr("time.sleep", lambda s: None)
    monkeypatch.setattr("equity.adapters.http.PoliteClient._wait_turn", lambda *a, **k: None)
    return pressed


def test_each_listed_total_is_one_debt(monkeypatch: pytest.MonkeyPatch) -> None:
    pressed = _site(monkeypatch)
    a = ColoradoDelinquentTaxpayers()
    assert list(a.partitions()) == [{"list": "persons", "page": "1"},
                                    {"list": "businesses", "page": "1"}]  # fmt: skip
    f = a.fetch(FetchRequest({"list": "persons", "page": "1"}))
    assert pressed[-4:] == ["Dc-1", "Dc-i5-1", "Dc-i5-2", "Dc-i5-3"]
    income, year, other = json.loads(f.content)["rows"]
    assert (income["first_period"], income["last_period"]) == ("2019-12-31", "2020-12-31")
    assert year["lines"] == "Indiv Income | 2019-12-31 | 100.00"
    assert other["unmatched_total"] == "999.00" and other["lines"].count("|") == 8
    rows = list(a.normalize(f))
    debts = [r.row for r in rows if r.table == "instrument"]
    # one person's three rows stay three debts
    assert sorted(d["principal_amount"] for d in debts) == [
        Decimal("100.00"), Decimal("150.25"), Decimal("999.00")]  # fmt: skip
    assert {d["doc_type"] for d in debts} == {"TAX_LIEN_STATE"}
    names = {r.row["party_id"]: r.row["raw_name"] for r in rows if r.table == "party"}
    assert {(names[r.row["party_id"]], r.row["role"])
            for r in rows if r.table == "instrument_party"} == {
        ("TESTOWNER A. ONE", "debtor"), ("TESTOWNER SPOUSE", "other"),
        ("Colorado Department of Revenue", "creditor"),
    }  # fmt: skip
    address = next(r.row for r in rows if r.table == "address")
    assert address["zip5"] == "80202" and address["city"] == "DENVER"
    assert a.health().ok


def test_a_list_keeps_its_own_kind_of_tax() -> None:
    lines = [{"tax_type": t, "period": p, "amount_due": d} for t, p, d in LINES]
    assert own_lines("persons", "150.25", lines) == lines[:2]
    assert own_lines("businesses", "16.00", lines) == lines[2:]
    assert own_lines("businesses", "9.00", lines) == lines[3:]
    assert own_lines("persons", "1.00", lines) is None


def test_a_foreign_address_is_kept() -> None:
    page = parse_debtor(_page(1))
    page["address"] = ["1 TEST ST", "", "TEST CITY", "01", "2904"]
    shown = {"Name": "TESTOWNER A. ONE", "Spouse/DBA": "", "Amount Due": "150.25"}
    row = debtor_row("persons", shown, page)
    assert (row["city"], row["state"], row["zip"]) == ("TEST CITY", None, None)
    assert row["foreign_region"] == "01 2904"
    assert us_address("CO", "80202") and not us_address("ON", "M5V2T6")


def test_a_changed_page_stops_the_load(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(PageChanged, match="name or address"):
        parse_debtor("<p>nothing</p>")
    _site(monkeypatch)
    monkeypatch.setitem(ADDRESS, "state", "DENVER")
    with pytest.raises(PageChanged, match="order expected"):
        ColoradoDelinquentTaxpayers().fetch(FetchRequest({"list": "persons", "page": "1"}))
    monkeypatch.setitem(LISTED, 1, ("SOMEONE", "", "150.25"))
    a = ColoradoDelinquentTaxpayers()
    with pytest.raises(PageChanged, match="no debtors"):
        a.fetch(FetchRequest({"list": "persons", "page": "5"}))


def test_recorded_fixture_reads() -> None:
    root = (Path(__file__).resolve().parents[1] / "fixtures" / "adapters"
            / "co.dor.delinquent_taxpayers")  # fmt: skip
    paths = list(root.glob("*.json"))
    assert paths
    for path in paths:
        f = Fetched("co.dor.delinquent_taxpayers", path.as_uri(),
                    datetime(2026, 12, 23, tzinfo=UTC), 200, path.read_bytes(),
                    "application/json")  # fmt: skip
        rows = [r for r in ColoradoDelinquentTaxpayers().normalize(f) if r.table == "instrument"]
        assert len(rows) == len(json.loads(path.read_bytes())["rows"]) > 0
