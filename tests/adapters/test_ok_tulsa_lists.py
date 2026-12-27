"""Tulsa County, OK Treasurer resale lists (made-up parcels, owners and certificates)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import duckdb
import pytest

from equity import refresh
from equity.adapters import ok_tulsa_lists
from equity.adapters.base import Fetched
from equity.adapters.http import Response
from equity.adapters.ok_tulsa_lists import HEADER, tulsa_excess, tulsa_owned
from equity.adapters.pdf_table import Text
from equity.adapters.registry import by_source_id

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract

OWNED, EXCESS = "ok.tulsa.county_owned", "ok.tulsa.excess_proceeds"


def _grid(parcel: str, links: str, address: str = "UNKNOWN ADDRESS") -> bytes:
    heads = "".join(f"<th>{h}</th>" for h in HEADER)
    cells = "".join(f"<td>{c}</td>" for c in (parcel, "TEST ADDN<br/>LT 1", address, "6/8/2026",
                                              "&nbsp;"))  # fmt: skip
    return (f'<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="{parcel}" />{links}'
            f'<table><tr class="grid-column-header">{heads}</tr>'
            f'<tr class="grid-row-style">{cells}</tr></table>').encode()  # fmt: skip


def _link(n: int) -> str:
    return f'<a href="javascript:__doPostBack(&#39;GridView1&#39;,&#39;Page${n}&#39;)">{n}</a>'


class _Site:
    """Page 1 by GET; page n when the form is posted back with 'Page$n'."""

    def __init__(self) -> None:
        self.posted: list[dict[str, str]] = []

    def _page(self, url: str, body: bytes) -> Response:
        return Response(url, 200, body, "text/html", datetime(2026, 12, 23, tzinfo=UTC))

    def get(self, url: str, params: Any = None) -> Response:
        return self._page(url, _grid("10000-00-00-00010", _link(2)))

    def post_form(self, url: str, fields: dict[str, str]) -> Response:
        self.posted.append(fields)
        return self._page(url, _grid("10000-00-00-00020", _link(1), "2 TEST ST"))


def test_owned_reads_every_grid_page() -> None:
    adapter = by_source_id(OWNED)()
    adapter.client = site = _Site()  # type: ignore[attr-defined]
    rows = adapter.listing_rows("", None)  # type: ignore[attr-defined]
    assert [(r["parcel"], r["address"]) for r in rows] == [
        ("10000000000010", None), ("10000000000020", "2 TEST ST")]  # fmt: skip
    assert site.posted == [{"__VIEWSTATE": "10000-00-00-00010", "__EVENTTARGET": "GridView1",
                            "__EVENTARGUMENT": "Page$2"}]  # fmt: skip
    with pytest.raises(ValueError, match="tulsa_owned"):
        tulsa_owned(b"<th>Other</th>")


def _runs(x: float, *cells: str) -> list[Text]:
    return [Text(x, 44.0 + 100 * i, c, 0) for i, c in enumerate(cells)]


def test_excess_splits_a_name_ending_in_digits_from_its_amount(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    head = [*_runs(66, "AS OF:  DECEMBER 21, 2026"), *_runs(120, "YEAR", "CERTIFICATE #")]
    body = [*_runs(130, "TESTOWNER, ONE & TESTOWNER, TWO "),
            *_runs(141, "2026", "TRUST 9 7 972,596.3410000-00-00-00010", "23000012,596.34"),
            *_runs(152, "2026TESTOWNER1,000.50",
                   "10000-00-00-0002023000021,000.500.00")]  # fmt: skip
    monkeypatch.setattr(ok_tulsa_lists, "page_texts", lambda _pdf: [*body, *head])
    a, b = tulsa_excess(b"")
    assert a == {
        "year": "2026", "owner": "TESTOWNER, ONE & TESTOWNER, TWO TRUST 9 7 97",
        "excess": "2,596.34", "refunded": "0.00", "balance": "2,596.34",
        "parcel_no": "10000-00-00-00010", "parcel": "10000000000010", "certificate": "2300001",
        "list_date": "2026-12-21",
    }  # fmt: skip
    assert (b["owner"], b["refunded"], b["balance"]) == ("TESTOWNER", "1,000.50", "0.00")
    wrong = _runs(141, "2026TESTOWNER9.0010000-00-00-00010", "23000012,596.34")
    monkeypatch.setattr(ok_tulsa_lists, "page_texts", lambda _pdf: [*head, *wrong])
    with pytest.raises(ValueError, match="refund"):
        tulsa_excess(b"")


@pytest.mark.parametrize(("sid", "table"), [(OWNED, "tax_sale_event"), (EXCESS, "forced_sale")])
def test_recorded_fixture_and_wiring(
    sid: str, table: str, empty_db: duckdb.DuckDBPyConnection
) -> None:
    files = sorted((ADAPTER_FIXTURES / sid).glob("*.json"))
    check_contract(by_source_id(sid), files, empty_db)
    f = Fetched(sid, "file:x", datetime(2026, 12, 23, tzinfo=UTC), 200, files[0].read_bytes(),
                "application/json")  # fmt: skip
    rows = [(r.table, r.row) for r in by_source_id(sid)().normalize(f)]
    assert {r["doc_type"] for t, r in rows if t == "instrument"} == {"OTHER"}
    assert [r for t, r in rows if t == table]
    assert [r for t, r in rows if t == "instrument_parcel"]
    rule = refresh.rule_for(sid, refresh.rules())
    assert rule is not None and rule.mode == "listing"
