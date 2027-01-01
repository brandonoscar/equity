"""Dauphin County PA's upset tax sale list: its owners, its districts and its mobile homes."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from equity.adapters.registry import by_source_id

from .test_liens import _pdf, _rows_of, _trailed
from .test_tax_sale_lists import _fixture_rows

SOURCE = "pa.dauphin.upset_sale"


def _sale(y: int, number: str, parcel: str, owners: list[str], price: str) -> list[Any]:
    return [(22, y, number), (101, y, parcel), (216, y, owners[0]), (440, y, "1 TEST ST"),
            (693, y, price),
            *((216, y - 14 * i, o) for i, o in enumerate(owners[1:], 1))]  # fmt: skip


def _rows() -> list[tuple[str, dict[str, Any]]]:
    pdf = _pdf([
        (22, 760, "Sale Year :2026"), (333, 760, "Advertisement List"),
        (689, 750, "9/28/2026 15:52:31"), (344, 740, "Dauphin County"),
        (353, 730, "Date: 09/28/2026"), (23, 720, "Flags Selected: "),
        (25, 710, "CITY OF HARRISBURG"), (175, 710, "- Ward 01"),
        (22, 700, "Sale Number"), (110, 700, "Parcel Number"), (212, 700, "Name"),
        *_sale(680, "3", "01-007-052-000-0000",
               ["TESTOWNER ANN", "TESTOWNER BO", "TESTOWNER BO"], "14,905.00"),
        *_sale(630, "17", "01-032-022-000-0000",
               ["TESTOWNER HOMES C/O ROE", "C/O ROE", "ROE ESQ", "TESTOWNER LLC ATTN: TAX"],
               "60,362.94"),
        (23, 560, "Totals for "), (77, 560, "CITY OF HARRISBURG"), (693, 560, "75,267.94"),
        (25, 540, "DERRY TWP"),
        *_sale(520, "401", "25-008-008-044-0044", ["TESTOWNER CY"], "512.10"),
        (23, 500, "Totals for "), (77, 500, "DERRY TWP"), (693, 500, "512.10"),
        (23, 480, "Grand Total"), (679, 480, "75,780.04"),
        (23, 460, "Parcel Count :"), (95, 460, "3"),
    ])  # fmt: skip
    cls = by_source_id(SOURCE)
    return _rows_of(cls, {cls.config["url"]: _trailed(pdf)})  # type: ignore[attr-defined]


def test_each_property_is_one_debt_of_the_amount_printed() -> None:
    debts = [r for t, r in _rows() if t == "instrument"]
    assert [r["principal_amount"] for r in debts] == [
        Decimal("14905.00"), Decimal("60362.94"), Decimal("512.10")]  # fmt: skip
    assert {str(r["recorded_on"]) for r in debts} == {"2026-09-28"}


def test_a_contact_or_a_lawyer_under_the_owner_is_no_owner() -> None:
    names = [r["raw_name"] for t, r in _rows() if t == "party" and "Claim" not in r["raw_name"]]
    assert names == ["TESTOWNER ANN", "TESTOWNER BO", "TESTOWNER HOMES", "TESTOWNER LLC",
                     "TESTOWNER CY"]  # fmt: skip


def test_a_mobile_home_is_not_tied_to_the_lot_it_stands_on() -> None:
    """The county roll has '25-008-008' for the park; the home's own number keeps its ending."""
    lots = [r["parcel_uid"] for t, r in _rows() if t == "instrument_parcel"]
    assert lots == ["42043-01-007-052", "42043-01-032-022", "42043-25-008-008-044-0044"]


def test_the_recorded_rows_join_the_county_roll() -> None:
    lots = [r["parcel_uid"] for t, r in _fixture_rows(SOURCE) if t == "instrument_parcel"]
    assert len(lots) == 15 and all(len(p) == len("42043-01-007-052") for p in lots)
