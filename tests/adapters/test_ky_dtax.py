"""Kentucky county clerks' delinquent tax lists (equity.adapters.ky_dtax), on made-up lines."""

from __future__ import annotations

import pytest

from equity.adapters import ky_dtax as mod
from equity.adapters.ky_dtax import KyDtaxError, ky_dtax
from equity.adapters.pdf_table import Text

BEFORE = [("Bill#", 58, 80), ("YearType", 94, 139), ("Owner Name", 153, 214),
          ("Property Address", 375, 459), ("Map ID", 563, 596),
          ("Amount Due", 679, 730), ("8/27/2026", 735, 789)]  # fmt: skip
AFTER = [("Viewed", 36, 70), ("Bill#", 122, 143), ("YearType", 158, 203), ("Owner Name", 217, 278),
         ("Property Address", 452, 535), ("Map ID", 640, 673), ("Purchaser", 751, 800),
         ("Assessment", 978, 1037), ("Owed at Sale", 1052, 1114),
         ("Amount Due", 1131, 1190)]  # fmt: skip
REPORT = [("Report Generated: 08/27/2026", 36, 199)]


def _rows(
    monkeypatch: pytest.MonkeyPatch, *lines: list[tuple[str, int, int]]
) -> list[dict[str, str]]:
    texts = [Text(x, 1000.0 - 19 * n, text, 0, end)
             for n, line in enumerate(lines) for text, x, end in line]  # fmt: skip
    monkeypatch.setattr(mod, "page_texts", lambda pdf, gap: texts)
    return ky_dtax(b"%PDF")


def _bill(*more: tuple[str, int, int], amount: str = "151.48") -> list[tuple[str, int, int]]:
    return [("118", 64, 80), ("2025R", 94, 123), ("TESTOWNER ONE", 154, 239),
            ("526 TEST ST", 376, 525), ("P4-15-10_11", 564, 620),
            (amount, 709, 739), *more]  # fmt: skip


def test_a_list_before_the_sale(monkeypatch: pytest.MonkeyPatch) -> None:
    (row,) = _rows(monkeypatch, REPORT, BEFORE, _bill())
    assert row["bill_key"] == "2025R-118"
    assert (row["owner"], row["property_address"]) == ("TESTOWNER ONE", "526 TEST ST")
    assert (row["parcel"], row["amount_due"]) == ("P4-15-10_11", "151.48")
    assert (row["listed"], row["status"], row["purchaser"]) == ("2026-08-27", "", "")


def test_a_mark_beside_the_amount_is_the_status(monkeypatch: pytest.MonkeyPatch) -> None:
    (row,) = _rows(monkeypatch, REPORT, BEFORE, _bill(amount="1,317.51*Partial*"))
    assert (row["amount_due"], row["status"]) == ("1317.51", "Partial")


def _sold(purchaser: str, amount: str) -> list[tuple[str, int, int]]:
    return [("374", 127, 144), ("2025R", 158, 187), ("TESTOWNER TWO", 217, 297),
            ("68 TEST DR", 452, 501), ("061.10-22-037.00", 641, 718), (purchaser, 751, 837),
            ("134000.00", 992, 1038), ("1531.82", 1080, 1115), (amount, 1138, 1191)]  # fmt: skip


def test_after_the_sale_the_buyer_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    sold, kept = _rows(monkeypatch, REPORT, AFTER, _sold("TESTBUYER GROUP", "* Assigned *"),
                       _sold("BOONE COUNTY", "1600.08"))  # fmt: skip
    assert (sold["purchaser"], sold["amount_due"]) == ("TESTBUYER GROUP", "1531.82")
    assert sold["status"] == "Assigned"
    assert (kept["purchaser"], kept["amount_due"]) == ("", "1600.08")
    assert kept["assessment"] == "134000.00"


@pytest.mark.parametrize("mark", ["* Paid *", "* Exonerated *", "-3,981.57"])
def test_a_settled_bill_is_left_out(monkeypatch: pytest.MonkeyPatch, mark: str) -> None:
    assert _rows(monkeypatch, REPORT, AFTER, _sold("BOONE COUNTY", mark)) == []


def test_a_personal_property_bill_names_no_parcel(monkeypatch: pytest.MonkeyPatch) -> None:
    line = _bill()
    line[1], line[4] = ("2025P", 94, 123), ("T2500172042", 564, 620)
    (row,) = _rows(monkeypatch, REPORT, BEFORE, line)
    assert (row["bill_type"], row["map_id"], row["parcel"]) == ("P", "T2500172042", "")


def test_a_list_without_years_takes_the_year_before_the_sale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    head = [("Bill#Type", 52, 97), *BEFORE[2:]]
    line = [("150R", 58, 81), *_bill()[2:]]
    (row,) = _rows(monkeypatch, REPORT, head, line)
    assert (row["bill_key"], row["tax_year"], row["bill_type"]) == ("2025R-150", "2025", "R")


def test_an_empty_file_has_no_bills() -> None:
    assert ky_dtax(b"") == []


@pytest.mark.parametrize(
    "lines",
    [
        [REPORT, _bill()],  # no header
        [REPORT, [*BEFORE, ("Interest", 800, 850)], _bill()],  # a new column
        [REPORT, BEFORE[:4], _bill()],  # a column gone
        [REPORT, BEFORE, _bill(amount="* Stayed *")],  # a new mark
        [REPORT, BEFORE, _bill(amount="call")],
    ],
)
def test_a_changed_list_is_an_error(
    monkeypatch: pytest.MonkeyPatch, lines: list[list[tuple[str, int, int]]]
) -> None:
    with pytest.raises(KyDtaxError):
        _rows(monkeypatch, *lines)
