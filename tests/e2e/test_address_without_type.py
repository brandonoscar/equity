"""An address typed without its street type ("12 Clinton") finds the streets of that name in the
town or ZIP given, and says so (equity.search.address_search)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from equity import address_lines as al
from equity.search import address_search
from equity.search_index import connect

ROWS = [
    ("a1", "12 CLINTON ST", "TESTVILLE", "10801"),
    ("a2", "12 CLINTON AVE", "TESTVILLE", "10801"),
    ("a3", "12 CLINTON ST", "OTHERTOWN", "10999"),
    ("a4", "12 STONE HILL RD", "TESTVILLE", "10801"),
    ("a5", "14 CLINTON ST", "TESTVILLE", "10801"),
    ("a6", "9 BROADWAY", "TESTVILLE", "10801"),
    ("a7", "9 BROADWAY AVE", "TESTVILLE", "10801"),
    ("a8", "20 ELM ST APT 3", "TESTVILLE", "10801"),
    ("a9", "20 ELM AVE", "TESTVILLE", "10801"),
    ("b1", "123 5TH AVE", "TESTVILLE", "10801"),
    ("b2", "12 DEER RUN RD", "TESTVILLE", "10801"),
    ("b3", "12 LAKE ST", "TESTVILLE", "10801"),
    ("b4", "12 LAKE SHORE DR", "TESTVILLE", "10801"),
]


@pytest.fixture
def con(tmp_path: Path) -> Any:
    con = connect(tmp_path / "x.duckdb")
    for aid, line, city, zip5 in ROWS:
        con.execute("INSERT INTO addresses (address_id, line1, city, state, zip5, street_key) "
                    "VALUES ($1, $2, $3, 'NY', $4, street_norm($2))",
                    [aid, line, city, zip5])  # fmt: skip
        con.execute("INSERT INTO parcels (source_id, parcel_uid, situs_address_id) "
                    "VALUES ('ny.testcounty.parcels', ?, ?)", [f"36119-{aid}", aid])  # fmt: skip
    return con


def _at(con: Any, *args: Any, **kw: Any) -> tuple[list[str], bool]:
    got = address_search(con, *args, **kw)
    noted = any("street_type" in n for n in got.get("notes", []))
    return [str(p["parcel_uid"])[-2:] for p in got["parcels"]], noted


@pytest.mark.parametrize(("typed", "place", "found"), [
    ("12 Clinton", {"zip5": "10801"}, ["a1", "a2"]),
    ("12 clinton", {"city": "Testville"}, ["a1", "a2"]),
    ("12 Clinton, Othertown, NY", {}, ["a3"]),
    ("12 Clinton 10999", {}, ["a3"]),
    ("12 Stone Hill", {"zip5": "10801"}, ["a4"]),
    ("12 Stone Hill Apt 3", {"zip5": "10801"}, ["a4"]),
    ("20 Elm Apt 3", {"zip5": "10801"}, ["a8"]),
    ("20 Elm Apt 4", {"zip5": "10801"}, ["a9"]),
    ("123 5th", {"zip5": "10801"}, ["b1"]),
    ("12 Deer Run", {"zip5": "10801"}, ["b2"]),
    ("12 Lake Shore 10801", {}, ["b4"]),
])  # fmt: skip
def test_every_street_of_that_name_there(con: Any, typed: str, place: Any,
                                         found: list[str]) -> None:  # fmt: skip
    assert _at(con, typed, **place) == (found, True)


@pytest.mark.parametrize(("typed", "place", "found"), [
    ("9 Broadway", {"zip5": "10801"}, ["a6"]),  # recorded with no type: that one only
    ("12 Clinton St", {"zip5": "10801"}, ["a1"]),
    ("12 Clinton Rd", {"zip5": "10801"}, []),  # another type was typed: nothing is guessed
    ("12 Clinton", {}, []),  # no town or ZIP: it could be anywhere
    ("Clinton", {"zip5": "10801"}, []),  # no house number
])  # fmt: skip
def test_nothing_is_added_otherwise(con: Any, typed: str, place: Any, found: list[str]) -> None:
    assert _at(con, typed, **place) == (found, False)


def test_which_lines_are_tried_with_a_type() -> None:
    assert al.with_types("12 Clinton")[:2] == ["12 CLINTON ST", "12 CLINTON DR"]
    assert "999 PARK AVE" in al.with_types("999 Park")  # a street's name, not its type
    for line in ("12 Clinton Street", "PO Box 12", "12 PO Box 9", "12", "Clinton", "12 34", ""):
        assert al.with_types(line) == [], line
