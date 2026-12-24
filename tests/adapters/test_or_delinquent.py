"""Oregon's delinquent taxpayer list: each debtor is pressed for lien numbers and tax lines, and
a page that shows someone else stops the load."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.or_delinquent import (
    OregonDelinquentTaxpayers,
    PageChanged,
    parse_debtor,
    parse_list,
)
from equity.adapters.tyler_selfservice import SessionTransport

LISTED = {
    101: ("TESTOWNER A. ONE", "", "", "SALEM", "OR", "1,200.50"),
    102: ("TESTOWNER &amp; TWO LLC", "TESTOWNER SPOUSE", "TESTCO; TESTCO SHOP", "RENO", "NV",
          "50,000.00"),
}  # fmt: skip
OPENED = {
    101: ("77, 1234", [("", "Personal Income", "200.50"),
                       ("TESTOWNER BUILDERS INC", "Withholding", "1,000.00")]),
    102: ("", [("TESTCO", "Corporate Activity Tax", "50,000.00")]),
}  # fmt: skip


def _head(ids: str, names: tuple[str, ...]) -> str:
    return "".join(f'<th id="Dd-{i}-CH" scope="col"><button type="button">{n}</button></th>'
                   for i, n in zip(ids, names, strict=True))  # fmt: skip


def _page(opened: int | None = None, number: int = 2, last: str = "Amount Due") -> str:
    name = LISTED[opened][0] if opened else ""
    liens, lines = OPENED[opened] if opened else ("", [])
    fields = "".join(
        f'<span id="caption2_{key}" class="CTE">{label}</span>'
        f'<input type="text" name="{key}"  id="{key}" class="DFI" value="{value}" disabled>'
        for key, label, value in (("Dd-5", "Name", name), ("Dd-a", "Lien Ids", liens)))  # fmt: skip
    detail = "".join(
        f'<tr data-row="{i}" id="Dd-f-{i}">' + "".join(f"<td>{c}</td>" for c in line) + "</tr>"
        for i, line in enumerate(lines, start=1))  # fmt: skip
    rows = "".join(
        f'<tr data-row="{i}" id="Dd-q-{i}"><td><a id="l_Dd-k-{i}" data-linkid="Dd-k-{i}">'
        f"{row[0]}</a></td>" + "".join(f"<td>{c}</td>" for c in row[1:]) + "</tr>"
        for i, row in LISTED.items())  # fmt: skip
    return (fields + _head("cde", ("Business Name", "Tax Type", "Amount Due")) + detail
            + f"<a>Page {number} of 2</a>"
            + _head("klmnop", ("Name", "Spouse", "Alias/DBA", "City", "State", last))
            + rows)  # fmt: skip


def _site(monkeypatch: pytest.MonkeyPatch, wrong: bool = False) -> list[str]:
    pressed: list[str] = []

    def get(self: SessionTransport, url: str, headers: Mapping[str, str],
            timeout: float) -> tuple[int, bytes, str]:  # fmt: skip
        self.last_headers = {}
        if url.endswith("robots.txt"):
            return 404, b"", ""
        if "Load=1" not in url:
            return 200, b"<script>FWDC.setVerLast('1.A', 'HTML');</script>", ""
        menu = '<a id="l_x" data-linkid="Df-3-22"><span>Delinquent Taxpayer List</span></a>'
        return 200, json.dumps({"contents": [{"pagetitle": "x"}, {"manager": menu}]}).encode(), ""

    def post(self: SessionTransport, url: str, headers: Mapping[str, str], body: bytes,
             timeout: float) -> tuple[int, bytes, str]:  # fmt: skip
        self.last_headers = {}
        if url.endswith("SelectTablePage"):
            assert b"TABLE_VIEW__=Dd-q&TABLE_PAGE__=" in body
            return 200, json.dumps({"html": _page()}).encode(), ""
        link = re.search(rb"EVENT__=([\w-]+)", body)
        assert link is not None
        pressed.append(link[1].decode())
        if pressed[-1] == "Df-3-22":
            return 200, json.dumps({"html": _page(number=1)}).encode(), ""
        row = 102 if wrong else int(pressed[-1].rsplit("-", 1)[1])
        return 200, json.dumps({"html": _page(row)}).encode(), ""

    monkeypatch.setattr(SessionTransport, "get", get)
    monkeypatch.setattr(SessionTransport, "post", post)
    monkeypatch.setattr("time.sleep", lambda s: None)
    monkeypatch.setattr("equity.adapters.http.PoliteClient._wait_turn", lambda *a, **k: None)
    return pressed


def test_each_debtor_is_opened(monkeypatch: pytest.MonkeyPatch) -> None:
    pressed = _site(monkeypatch)
    a = OregonDelinquentTaxpayers()
    assert list(a.partitions()) == [{"page": "1"}, {"page": "2"}]
    f = a.fetch(FetchRequest({"page": "2"}))
    assert pressed[-2:] == ["Dd-k-101", "Dd-k-102"]
    one, two = json.loads(f.content)["rows"]
    assert one["lien_ids"] == "77, 1234" and one["business1"] == "TESTOWNER BUILDERS INC"
    assert one["lines"].startswith(" | Personal Income | 200.50; TESTOWNER BUILDERS INC | ")
    # the debtor's own trade name is not another party
    assert two["businesses"] == 0 and two["name"] == "TESTOWNER & TWO LLC"
    rows = list(a.normalize(f))
    liens = {r.row["doc_type_raw"]: r.row for r in rows if r.table == "instrument"}
    assert set(liens) == {"Personal Income; Withholding",
                          "Corporate Activity Tax (no lien number shown)"}  # fmt: skip
    first = liens["Personal Income; Withholding"]
    assert first["doc_type"] == "TAX_LIEN_STATE" and first["principal_amount"] == Decimal("1200.50")
    names = {r.row["party_id"]: r.row["raw_name"] for r in rows if r.table == "party"}
    parties = {(names[r.row["party_id"]], r.row["role"])
               for r in rows if r.table == "instrument_party"}  # fmt: skip
    assert parties == {
        ("TESTOWNER A. ONE", "debtor"), ("TESTOWNER BUILDERS INC", "other"),
        ("TESTOWNER & TWO LLC", "debtor"), ("TESTOWNER SPOUSE", "other"),
        ("Oregon Department of Revenue", "creditor"),
    }  # fmt: skip
    assert a.health().ok


def test_someone_elses_page_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    _site(monkeypatch, wrong=True)
    with pytest.raises(PageChanged, match="not the one pressed"):
        OregonDelinquentTaxpayers().fetch(FetchRequest({"page": "2"}))


def test_a_changed_page_stops_the_load(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(PageChanged, match="columns"):
        parse_list(_page(last="Balance"))
    with pytest.raises(PageChanged, match="lien numbers"):
        parse_debtor("<p>nothing</p>")
    _site(monkeypatch)
    with pytest.raises(PageChanged, match="page 3"):
        OregonDelinquentTaxpayers().fetch(FetchRequest({"page": "3"}))


def test_recorded_fixture_reads() -> None:
    root = (Path(__file__).resolve().parents[1] / "fixtures" / "adapters"
            / "or.dor.delinquent_taxpayers")  # fmt: skip
    paths = list(root.glob("*.json"))
    assert paths
    for path in paths:
        f = Fetched("or.dor.delinquent_taxpayers", path.as_uri(),
                    datetime(2026, 12, 23, tzinfo=UTC), 200, path.read_bytes(),
                    "application/json")  # fmt: skip
        rows = [r for r in OregonDelinquentTaxpayers().normalize(f) if r.table == "instrument"]
        assert len(rows) == len(json.loads(path.read_bytes())["rows"]) > 0
