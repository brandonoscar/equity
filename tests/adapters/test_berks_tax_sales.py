"""Berks County PA tax sale sold lists. Offline, invented names."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from equity.adapters import berks_tax_sales as b
from equity.adapters.base import FetchRequest
from equity.adapters.berks_deeds import SiteChanged
from equity.adapters.http import PoliteClient
from equity.adapters.registry import by_source_id

SID = "pa.berks.tax_sale_sold"
Line = tuple[int, list[SimpleNamespace]]


def _line(*runs: tuple[int, str]) -> Line:
    return 1, [SimpleNamespace(x=x, text=t) for x, t in runs]


HEAD = _line((11, "Auction"), (65, "Parcel Number"), (116, "Situs"), (174, "District"),
             (230, "Previous Owner"), (326, "Name"), (404, "Email"), (681, "Phone #"),
             (721, " Winning Bid "))  # fmt: skip


def _sold(pin: str, bid: str) -> Line:
    return _line((10, "110"), (62, pin), (116, "1 TEST ST"), (174, "TEST TWP"),
                 (230, "TESTOWNER ANN"), (326, "TESTBUYER LLC"), (404, "x@example.com"),
                 (672, "(555) 555-0100"), (718, "$ "), (732, bid))  # fmt: skip


def _list(total: str = "3,500.00") -> list[Line]:
    return [
        _line((8, "Upset Sold List"), (719, "09/29/2023")),
        _line((8, "Sale Date:"), (56, "09/15/23")),
        HEAD,
        _sold("15530600000001", "1,000.00"),
        HEAD,
        _sold("1530600000002", "2,500.00"),
        _line((8, "Total"), (40, "2"), (718, "$"), (732, total)),
    ]


def _client(page: str) -> PoliteClient:
    def get(url: str, headers: object, timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", ""
        return 200, page.encode(), ""

    return PoliteClient(transport=get, sleep=lambda s: None)


def test_sold_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(b, "pdf_lines", lambda _: _list())
    names = ("2023-Upset-Sale-Sold-List", "2022-Judicial-Sale-Sold-List", "2026-Upset-Conditions")
    page = "".join(f'<a href="/getmedia/x/{n}.pdf">x</a>' for n in names)
    adapter = by_source_id(SID)(_client(page))
    fetched = adapter.fetch(FetchRequest({"poll": "first"}))
    # The undated 2022 judicial list is not read, and no contact detail is kept.
    sold = json.loads(fetched.content)["rows"]
    assert [r["parcel_id"] for r in sold] == ["15530600000001", "01530600000002"]
    assert b"example.com" not in fetched.content and b"555" not in fetched.content
    rows = list(adapter.normalize(fetched))
    assert {str(r.row["recorded_on"]) for r in rows if r.table == "instrument"} == {"2023-09-15"}
    events = [r.row for r in rows if r.table == "tax_sale_event"]
    assert sorted(float(e["amount"]) for e in events) == [1000, 2500]
    assert {r.row["role"] for r in rows if r.table == "instrument_party"} == {
        "debtor",
        "creditor",
        "other",
    }


def test_a_list_with_another_total_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(b, "pdf_lines", lambda _: _list("9,999.00"))
    with pytest.raises(SiteChanged, match="do not add up"):
        b.sold_rows(b"", "2023-Upset")


def test_a_list_with_only_its_print_date_gives_no_event(monkeypatch: pytest.MonkeyPatch) -> None:
    lines = [_line((8, "PRINTED: 9/30/2022")), HEAD, _sold("15530600000001", "1.00")]
    monkeypatch.setattr(b, "pdf_lines", lambda _: lines)
    [row] = b.sold_rows(b"", "2022-Upset")
    assert (row["list_date"], row["sale_date"]) == ("2022-09-30", "")


def test_fixture_names_are_invented() -> None:
    for path in (Path(__file__).parents[1] / "fixtures" / "adapters" / SID).glob("*.json"):
        for row in json.loads(path.read_text(encoding="utf-8"))["rows"]:
            assert row["buyer"].startswith("TEST") and row["previous_owner"][:4] in ("TEST", "")
