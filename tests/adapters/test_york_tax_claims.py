"""York County PA delinquent tax claim listing. Offline, invented names."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from equity.adapters import york_tax_claims as y
from equity.adapters.base import FetchRequest
from equity.adapters.berks_deeds import SiteChanged
from equity.adapters.http import PoliteClient
from equity.adapters.pdf_table import Text
from equity.adapters.registry import by_source_id

Line = tuple[int, list[Text]]


def _line(*runs: tuple[float, str]) -> Line:
    return 0, [Text(x, 0.0, t, 0, end=x + 5.0 * len(t)) for x, t in runs]


def _year(year: str, balance: str, left: tuple[str, str, str] = ("", "", "")) -> list[Line]:
    rows = [("County", "0.00"), ("School", balance), ("Municipal", "0.00")]
    out = []
    for n, (body, due) in enumerate(rows):
        runs = [(11.0, left[n])] if left[n] else []
        runs += [(170.0, year)] if n == 0 else []
        out.append(_line(*runs, (200.0, body), (292.0, "999.00"), (750.0, due)))
    return [*out, _line((200.0, "*TOTAL:"), (292.0, "999.00"), (750.0, balance))]


def _listing(grand: str) -> list[Line]:
    first, second = "01-001-01-0023.A0-C0001", "01-002-01-0020.00-00000"
    return [
        _line((335, "AS OF BUSINESS DATE 12/23/2026")),
        _line((11, "TAX DIST CODE/NAME :"), (72, "01")),
        *_year("2025", "2,522.36", (first, "TESTOWNER LLC", "9 TEST ST")),
        *_year("2024", "0.00"),
        # the parcel goes on after a page break
        *_year("2023", "100.00", (first, "TESTOWNER LLC", "9 TEST ST")),
        _line((200, "**TOTAL:"), (750, "2,622.36")),
        *_year("2025", "0.00", (second, "TESTOWNER ANN", "23 TEST ST")),
        *_year("2025", "2,522.36", ("TOTAL FOR DISTRICT BY YEAR:", "TOTAL PARCEL COUNT:", "")),
        *_year("2025", "2,522.36", ("GRAND TOTAL FOR YEAR:", "PARCEL CNT:", "")),
        _line((200, "**TOTAL:"), (750, grand)),
    ]  # fmt: skip


def test_open_years_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(y, "pdf_lines", lambda _: _listing("2,622.36"))
    rows = y.claim_rows(b"", "x")
    assert [(r["tax_year"], r["balance"]) for r in rows] == [
        ("2025", "2522.36"), ("2023", "100.00"),
    ]  # fmt: skip
    assert {(r["owner"], r["situs"], r["as_of"]) for r in rows} == {
        ("TESTOWNER LLC", "9 TEST ST", "2026-12-23")
    }


def test_a_different_grand_total_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(y, "pdf_lines", lambda _: _listing("9,999.99"))
    with pytest.raises(SiteChanged, match="the listing prints 9999"):
        y.claim_rows(b"", "x")


def test_load(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(y, "pdf_lines", lambda _: _listing("2,622.36"))
    page = '<a href="/DocumentCenter/View/1911/Delinquent-Tax-Claim-Listing-PDF">x</a>'

    def get(url: str, headers: object, timeout: float) -> tuple[int, bytes, str]:
        return (404, b"", "") if url.endswith("robots.txt") else (200, page.encode(), "")

    adapter = by_source_id("pa.york.delinquent_taxes")(
        PoliteClient(transport=get, sleep=lambda s: None)
    )
    rows = [
        r for p in adapter.partitions() for r in adapter.normalize(adapter.fetch(FetchRequest(p)))
    ]
    liens = [r.row for r in rows if r.table == "instrument"]
    assert sorted(float(r["principal_amount"]) for r in liens) == [100.0, 2522.36]
    # the id of pa.york.parcels
    assert {r.row["parcel_uid"] for r in rows if r.table == "instrument_parcel"} == {
        "42133-01001010023A0C0001"
    }


@pytest.mark.parametrize("sid", ["pa.york.delinquent_taxes", "pa.lancaster.delinquent_taxes"])
def test_fixture_names_are_invented(sid: str) -> None:
    root = Path(__file__).parents[1] / "fixtures" / "adapters" / sid
    for path in root.glob("*.json"):
        for row in json.loads(path.read_text(encoding="utf-8"))["rows"]:
            assert row["owner"].startswith("TEST")
