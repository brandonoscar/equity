"""Debt lists from map catalogs: ended cases told apart by a note, days kept as spreadsheet
numbers, and parcel numbers typed in more than one form."""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime
from typing import Any

import pytest

from equity.adapters.base import Fetched
from equity.adapters.registry import REGISTRY, by_source_id

COVINGTON = "ky.covington.foreclosure_cases"
LOT = "040-31-05-009.00"


def _config(source_id: str) -> Any:
    return by_source_id(source_id).config  # type: ignore[attr-defined]


def _case(day: str = "2024-07-03", note: str | None = None, lot: str = LOT) -> dict[str, Any]:
    row = {"FID": 1, "PIDN": lot, "CaseNo_": "24-CI-00001", "Status": "Active", "DtCmplF": day,
           "Plantff": "TESTBANK LLC", "Defndnt": "TESTOWNER A", "Address": "1 TEST ST",
           "Type": "Taxes", "Attyfee": None, "SpclNts": note, "Year": "2024"}  # fmt: skip
    body = json.dumps({"rows": [row]}).encode()
    got = Fetched(COVINGTON, "x", datetime(2026, 12, 28, tzinfo=UTC), 200, body, "application/json")
    out: dict[str, Any] = {"lots": []}
    for r in by_source_id(COVINGTON)().normalize(got):
        if r.table == "instrument":
            out |= dict(r.row)
        elif r.table == "instrument_parcel":
            out["lots"].append(r.row["parcel_uid"])
    return out


@pytest.mark.parametrize(("printed", "day"), [
    ("2024-07-03", date(2024, 7, 3)),
    ("45476", date(2024, 7, 3)),  # a spreadsheet's day number
    ("2/23/023", date(2024, 1, 1)),  # typed wrong: only the filing year is known
])  # fmt: skip
def test_a_filing_day_is_read_in_either_form(printed: str, day: date) -> None:
    assert _case(printed)["recorded_on"] == day


@pytest.mark.parametrize(("note", "mark"), [
    ("ACC filed 8.22.24; dismissed 10.11.24", " (dismissed)"),
    ("P dismissed", " (dismissed)"),
    ("P dismissed 1.20.22, other claims pending", ""),
    ("dismissed 5.27.22; order dismissing set aside 6.20.22", ""),
    ("sold for $50,000, taxes 1.10.24", " (released)"),
    ("taxes/liens paid in full 9.18.23", " (satisfied)"),
    ("taxes paid by the bank 11.7.22", ""),  # whether the case ended is not said
    (None, ""),
])  # fmt: skip
def test_only_a_note_that_says_so_ends_a_case(note: str | None, mark: str) -> None:
    assert _case(note=note)["doc_type_raw"] == "Taxes" + mark


@pytest.mark.parametrize(("printed", "lots"), [
    (LOT, [LOT]),
    ("040-31-05-009.00, 040-31-05-010.00", [LOT, "040-31-05-010.00"]),
    ("040-31-05-009.00`", [LOT]),
    ("040-3105-009.00", [LOT]),
    ("040-31-05009.00", [LOT]),
    ("MULTIPLE - SEE BELOW", []),
])  # fmt: skip
def test_a_lot_typed_without_a_hyphen_is_the_same_lot(printed: str, lots: list[str]) -> None:
    assert _case(lot=printed)["lots"] == [f"21117-{x}" for x in lots]


def test_a_newspapers_page_header_is_no_part_of_a_record() -> None:
    drop = re.compile(_config("ms.pearl_river.tax_sale_2026")["pdf_blocks"]["drop"])
    for line in ("B10• Wednesday, August 19, 2026www.picayuneitem.com",
                 "Wednesday, August 19, 2026 • B3", "www.picayuneitem.com"):  # fmt: skip
        assert drop.search(line)
    assert not drop.search("TESTOWNER A EST")


def test_a_bid_that_runs_into_the_next_column_is_still_the_bid() -> None:
    fields = _config("ga.camden.excess_funds")["pdf_blocks"]["fields"]

    def read(name: str, text: str) -> str:
        m = re.search(fields[name]["pattern"], text)
        return m.group(1) if m else ""

    for text, taxes, bid in (("001 011D $6,666.66 $155,000.00 $148,333.34", "6,666.66",
                              "155,000.00"),
                             ("001-013A $1,035.10 $1,900.00", "1,035.10", "1,900.00"),
                             ("001-013A 3683.17 8000.00", "3683.17", "8000.00"),
                             ("001-013A $1,900.00", "", "1,900.00")):  # fmt: skip
        assert (read("taxes_due", text), read("bid", text)) == (taxes, bid)


def test_a_parcel_sold_under_its_minimum_has_no_excess() -> None:
    pattern = _config("tn.knox.excess_proceeds")["pdf_blocks"]["fields"]["excess"]["pattern"]
    assert re.search(pattern, "$1,250.00") and not re.search(pattern, "-$0.01")
    assert not re.search(pattern, "($0.01)")


def test_a_debtor_is_not_given_another_persons_address() -> None:
    """The 2025 Muncie list's mailing address belongs to the assessor's owner, not the debtor."""
    debtor = next(
        p for p in _config("in.delaware.tax_sale_results_2025")["parties"] if p["role"] == "debtor"
    )
    assert "address" not in debtor


def test_an_outdated_list_is_not_registered() -> None:
    assert "mi.kalamazoo.forfeited_march_2026" not in {c.source_id for c in REGISTRY}
