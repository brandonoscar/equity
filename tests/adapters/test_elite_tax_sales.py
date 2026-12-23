"""Elite Revenue Solutions (PA) tax sale results. Offline, invented names."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from equity.adapters import elite_tax_sales as e
from equity.adapters.pdf_table import Text


def _line(*runs: tuple[float, str]) -> tuple[int, list[Text]]:
    return 0, [Text(x, 0.0, t, 0) for x, t in runs]


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("Sold to bidder #282 for $22,000.00", ("sold", "22,000.00")),
        ("sold bidder 112; $182,000", ("sold", "182,000")),
        ("SOLD - $6000 (#279)", ("sold", "6000")),
        ("SOLD $16, 005.92 / BIDDER # 5", ("sold", "16,005.92")),
        ("Sold to bidder $50 for $2,000.00", ("sold", "2,000.00")),
        ("Sold to bidder #999 for #9,999.99", ("sold", "9,999.99")),
        ("Sold to bidder #147 for the minimum bid", ("sold", "1,500.00")),
        ("$15,500.00 4 252", ("sold", "15,500.00")),
        ("Sold to bidder #6 for $2.500.00", ("sold", "")),
        ("NO BID", ("no bid", "")),
        ("NO BID NOT SOLD Upset Sale 2026", ("no bid", "")),
        ("The bid paid by the Test Land Bank", ("taken by a land bank", "")),
        ("BIDDER FORFIET", ("sale fell through", "")),
        ("Continued until October 24, 2022", ("continued", "")),
        ("Removed - tax paid", ("removed", "")),
        ("", ("result not stated", "")),
    ],
)
def test_outcome(printed: str, expected: tuple[str, str]) -> None:
    assert e.outcome(printed, "1,500.00") == expected


def test_parcel_key() -> None:
    assert e.parcel_key("schuylkill", "2-15-96(1)") == "02-15-0096.001"
    assert e.parcel_key("schuylkill", "4-23-11.") == "04-23-0011.000"
    assert e.parcel_key("schuylkill", "05-17-0036.000") == "05-17-0036.000"
    assert e.parcel_key("lehigh", "17-641645325037-1") == "17-641645325037-0000001"
    assert e.parcel_key("luzerne", "01-I9SE4 -016-011-000") == "01-I9SE4-016-011-000"
    assert e.parcel_key("scranton", "340-14512-050-02201/43232") == "340-14512-050-02201"


def test_rows_with_a_missing_cell_and_glued_columns(monkeypatch: pytest.MonkeyPatch) -> None:
    lines = [
        _line((52, "Sale Number"), (198, "Parcel")),
        _line((47, "18-0021 TESTTOWN BORO"), (230, "01-I9SE4 -023-00A-000"), (358, "TESTOWNER A"),
              (579, "1 TEST ST"), (735, "$   "), (767, "1,331.24"), (813, "NO BID")),
        _line((47, "18-0022 TESTTOWN BORO"), (230, "01-I9SE4 -023-00B-000"), (579, "2 TEST ST"),
              (735, "$ 2,000.00 SOLD $3,000 / BIDDER #7")),
    ]  # fmt: skip
    monkeypatch.setattr(e, "pdf_lines", lambda _, advance: lines)
    first, second = e.result_rows(b"", "luzerne", "upset", "2018-09-27")
    assert first["sale_no"] == "18-0021" and first["municipality"] == "TESTTOWN BORO"
    assert (first["owner"], first["situs"]) == ("TESTOWNER A", "1 TEST ST")
    assert (first["upset_price"], first["bid"]) == ("1,331.24", "")
    assert (second["owner"], second["situs"], second["bid"]) == ("", "2 TEST ST", "3,000")
    assert second["result"] == "Upset tax sale, sold"
    with pytest.raises(e.SiteChanged, match="no rows"):
        e.result_rows(b"", "lehigh", "upset", "2018-09-19")


def test_price_and_result_on_the_next_line(monkeypatch: pytest.MonkeyPatch) -> None:
    lines = [
        _line((51, "17-3311 TESTOWNER B 01-J9NE1 -T01-163-000 3 TEST DR  00000-000000")),
        _line((51, "$1,555.74   SOLD  $2,000.00")),
    ]
    monkeypatch.setattr(e, "pdf_lines", lambda _, advance: lines)
    (row,) = e.result_rows(b"", "luzerne", "upset", "2017-04-27")
    assert (row["owner"], row["situs"]) == ("TESTOWNER B", "3 TEST DR")
    assert (row["upset_price"], row["bid"]) == ("1,555.74", "2,000.00")


def test_buyer_named_in_place_of_a_result(monkeypatch: pytest.MonkeyPatch) -> None:
    lines = [
        _line((26, "TEST TWP"), (149, "19-13-0555.000"), (235, "TESTOWNER C"), (394, "4 TEST DR"),
              (518, "$ 915.00  $ 1,915.00 "), (710, "TESTBUYER Upset Sale 2026")),
    ]  # fmt: skip
    monkeypatch.setattr(e, "pdf_lines", lambda _, advance: lines)
    (row,) = e.result_rows(b"", "schuylkill", "upset", "2026-09-17")
    assert (row["upset_price"], row["bid"], row["buyer"]) == ("915.00", "1,915.00", "TESTBUYER")
    assert row["result_printed"] == ""


def test_fixture_names_are_invented() -> None:
    root = Path(__file__).parents[1] / "fixtures" / "adapters"
    for config in e.CONFIGS.values():
        for path in (root / str(config["source_id"])).glob("*.json"):
            for row in json.loads(path.read_text(encoding="utf-8"))["rows"]:
                assert row["owner"] == "" or row["owner"].startswith("TEST")
                assert row["buyer"] == "" or row["buyer"].startswith("TEST")
