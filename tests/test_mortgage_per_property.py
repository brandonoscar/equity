"""One property at a time (equity.mortgage_search): which mortgages that name no parcel could be on
it, and what the index says of it. Synthetic records only."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import duckdb
import pytest

from equity.claim_package import _checked_line, _possible_mortgages, asset_rollup
from equity.mortgage_search import EQUITY_LABEL
from equity.search_index import connect

SRC = "rec"
FIPS = "42101"


@pytest.fixture
def con(tmp_path: Path) -> duckdb.DuckDBPyConnection:
    return connect(tmp_path / "i.duckdb")


def _parcel(con: duckdb.DuckDBPyConnection, lot: str, line: str | None, owner: str | None) -> str:
    uid = f"{FIPS}-{lot}"
    con.execute("INSERT INTO parcels (source_id, parcel_uid, situs_address_id) VALUES "
                "('roll', ?, ?)", [uid, f"a{lot}" if line else None])  # fmt: skip
    con.execute("INSERT INTO parcel_values (source_id, parcel_uid, tax_year, appraised_total) "
                "VALUES ('roll', ?, 2026, 100000)", [uid])  # fmt: skip
    if line:
        con.execute("INSERT INTO addresses (address_id, line1) VALUES (?, ?)", [f"a{lot}", line])
    if owner:
        con.execute("INSERT INTO owners (source_id, party_id, parcel_uid) VALUES ('roll', ?, ?)",
                    [f"o{lot}", uid])  # fmt: skip
        con.execute("INSERT INTO names (source_id, party_id, name_key) VALUES ('roll', ?, "
                    "name_key(?))", [f"o{lot}", owner])  # fmt: skip
    return uid


def _doc(con: duckdb.DuckDBPyConnection, no: str, kind: str = "MORTGAGE", lot: str | None = None,
         line: str | None = None, unit: str | None = None, **roles: str) -> str:  # fmt: skip
    uid = f"{SRC}:{no}"
    con.execute("INSERT INTO instruments (source_id, instrument_uid, doc_type, recorded_on) "
                "VALUES (?, ?, ?, DATE '2020-01-01')", [SRC, uid, kind])  # fmt: skip
    if lot:
        con.execute("INSERT INTO instrument_parcels (source_id, instrument_uid, parcel_uid) "
                    "VALUES (?, ?, ?)", [SRC, uid, f"{FIPS}-{lot}"])  # fmt: skip
    else:
        rows = [{"street_address": line, "unit_num": unit}]
        con.execute("INSERT INTO untied_documents VALUES (?, ?)",
                    [SRC, json.dumps({"document_id": no, "rows": rows})])  # fmt: skip
    for role, name in roles.items():
        con.execute("INSERT INTO names (source_id, party_id, name_key) VALUES (?, ?, "
                    "name_key(?))", [SRC, f"{no}{role}", name])  # fmt: skip
        con.execute("INSERT INTO instrument_parties VALUES (?, ?, ?, ?)",
                    [SRC, uid, f"{no}{role}", role])  # fmt: skip
    return uid


def _check(con: duckdb.DuckDBPyConnection) -> dict[str, str]:
    return dict(con.execute(
        "SELECT right(parcel_uid, 1), mortgage_check FROM v_parcel_equity").fetchall())  # fmt: skip


@pytest.mark.parametrize(
    ("line", "parts"),
    [
        ("1625-35 WALNUT ST", (1625, 1635, "", "WALNUT", "")),
        ("100-02 W GIRARD AVENUE", (100, 102, "W", "GIRARD", "")),
        ("1625 Walnut Street Unit 5-G9", (1625, 1625, "", "WALNUT", "5G9")),
        ("123 N 05TH ST APT 3", (123, 123, "N", "5", "3")),
        ("99 SOUTH BROAD ST #12", (99, 99, "S", "BROAD", "12")),
        ("1234R FRONT ST", (1234, 1234, "", "FRNT", "")),
        ("0012 N FRONT", (12, 12, "N", "FRNT", "")),
        ("45 1/2 ELM ST", (45, 45, "", "ELM", "")),
        ("1234 S ST", (1234, 1234, "", "S", "")),
        ("7 E ST NW", (7, 7, "NW", "E", "")),
        ("410 21ST ST SW", (410, 410, "SW", "21", "")),
        ("9999 to 10003 Elm", (9999, 10003, "", "ELM", "")),
        ("", (None, None, "", "", "")),
    ],
)
def test_address_parts(
    con: duckdb.DuckDBPyConnection, line: str, parts: tuple[int | None, int | None, str, str, str]
) -> None:
    got = con.execute("SELECT p.lo, p.hi, p.dir, p.street, p.unit "
                      "FROM (SELECT adr_parts(?) AS p)", [line]).fetchone()  # fmt: skip
    assert got == parts


@pytest.mark.parametrize(
    ("printed", "unit", "situs", "same"),
    [
        ("1631 WALNUT ST", None, "1625-35 WALNUT ST", True),  # inside the range
        ("1637 WALNUT ST", None, "1625-35 WALNUT ST", False),
        ("1625 WALNUT ST", None, "1625 WALNUT AVE", True),  # the type is not compared
        ("12 N BROAD ST", None, "12 S BROAD ST", False),
        ("12 BROAD ST", None, "12 S BROAD ST", True),  # one prints no direction
        ("12 BROAD ST", "4", "12 BROAD ST APT 4", True),
        ("12 BROAD ST", "4", "12 BROAD ST APT 5", False),
        ("12 BROAD ST APT 4", None, "12 BROAD ST", True),  # one prints no unit
        ("12 PINE ST", None, "12 BROAD ST", False),
    ],
)
def test_same_place(
    con: duckdb.DuckDBPyConnection, printed: str, unit: str | None, situs: str, same: bool
) -> None:
    _parcel(con, "1", situs, "TESTOWNER ONE")
    _parcel(con, "9", "900 FAR RD", "TESTOWNER NINE")
    _doc(con, "tied", lot="9")
    uid = _doc(con, "m", line=printed, unit=unit, borrower="SOMEONE ELSE")
    rows = con.execute("SELECT parcel_uid, instrument_uid, reason "
                       "FROM v_possible_mortgages").fetchall()  # fmt: skip
    assert rows == ([(f"{FIPS}-1", uid, "address")] if same else [])


def test_each_answer(con: duckdb.DuckDBPyConnection) -> None:
    _parcel(con, "1", "1 OAK ST", "TESTOWNER ONE")  # nothing left that could be on it
    _parcel(con, "2", "2 OAK ST", "TESTOWNER TWO")  # an untied mortgage prints its address
    _parcel(con, "3", "3 OAK ST", "TESTOWNER THREE")  # its owner borrowed, address misprinted
    _parcel(con, "4", None, "TESTOWNER FOUR")  # no address loaded: cannot be told
    _parcel(con, "5", "5 OAK ST", "TESTOWNER")  # a surname alone is no name to compare
    _doc(con, "tied", lot="1", borrower="TESTOWNER ONE")
    _doc(con, "a", line="2 OAK ST", borrower="SOMEONE ELSE")
    _doc(con, "b", line="33 OAK ST", borrower="THREE TESTOWNER")
    assert _check(con) == {
        "1": "searched", "2": "possible_mortgage", "3": "possible_mortgage",
        "4": "unknown", "5": "unknown"}  # fmt: skip
    assert con.execute(
        "SELECT possible_by_address, possible_by_owner, equity_est, equity_partial_est "
        "FROM v_parcel_equity WHERE parcel_uid = '42101-3'"
    ).fetchone() == (0, 1, None, 100000.0)  # the county's line is not changed


def test_past_owners_are_compared(con: duckdb.DuckDBPyConnection) -> None:
    _parcel(con, "1", "1 OAK ST", "TESTOWNER NOW")
    _doc(con, "tied", lot="1", borrower="TESTOWNER NOW")
    _doc(con, "deed", "DEED", lot="1", grantor="TESTOWNER SELLER", grantee="TESTOWNER NOW")
    _doc(con, "m", line="77 ELM ST", borrower="TESTOWNER SELLER")
    assert _check(con) == {"1": "possible_mortgage"}


def test_a_released_mortgage_is_not_possible(con: duckdb.DuckDBPyConnection) -> None:
    _parcel(con, "1", "1 OAK ST", "TESTOWNER ONE")
    _doc(con, "tied", lot="1")
    uid = _doc(con, "m", line="1 OAK ST")
    assert _check(con) == {"1": "possible_mortgage"}
    con.execute("INSERT INTO instrument_refs VALUES (?, 'rel', ?, 'releases')", [SRC, uid])
    assert _check(con) == {"1": "searched"}


def test_a_mortgage_that_prints_nothing_is_counted(con: duckdb.DuckDBPyConnection) -> None:
    _parcel(con, "1", "1 OAK ST", "TESTOWNER ONE")
    for i in range(30):
        _doc(con, f"t{i}", lot="1")
    _doc(con, "m", line=None)
    assert con.execute("SELECT mortgage_check, mortgages_anywhere FROM v_parcel_equity"
                       ).fetchone() == ("searched", 1)  # fmt: skip


def test_names_alone_are_not_enough(con: duckdb.DuckDBPyConnection) -> None:
    """Under 95% of the mortgages are tied or print an address: a name alone misses too many."""
    _parcel(con, "1", "1 OAK ST", "TESTOWNER ONE")
    _doc(con, "tied", lot="1")
    _doc(con, "m", line=None, borrower="SOMEONE ELSE")
    assert _check(con) == {"1": "unknown"}
    assert con.execute("SELECT addressed, named_only, anywhere, placeable "
                       "FROM v_mortgage_places").fetchone() == (0, 1, 0, False)  # fmt: skip


def test_claim_package_lists_possible_mortgages(con: duckdb.DuckDBPyConnection) -> None:
    uid = _parcel(con, "1", "1 OAK ST", "TESTOWNER ONE")
    _doc(con, "tied", lot="1")
    _doc(con, "m", line="1 OAK ST", borrower="TESTOWNER ONE")
    assert _possible_mortgages(con, {uid}) == {uid: [
        {"ref": f"{SRC}:{SRC}:m", "recorded_on": date(2020, 1, 1),
         "reasons": ["address", "owner_name"]}]}  # fmt: skip
    con.execute("DROP VIEW v_possible_mortgages CASCADE")
    assert _possible_mortgages(con, {uid}) == {}  # an index built before the view


def test_a_clear_property_shows_a_labelled_estimate(con: duckdb.DuckDBPyConnection) -> None:
    """Only a searched property with no mortgage on record, and never without its label."""
    for i, line in enumerate(("1 OAK ST", "2 OAK ST", "3 OAK ST", None), start=1):
        _parcel(con, str(i), line, f"TESTOWNER NUMBER{i}")
    _doc(con, "tied", lot="1")  # a mortgage on record: no estimate
    _doc(con, "m", line="2 OAK ST")  # one could be on it
    rows = con.execute("SELECT right(parcel_uid, 1), mortgage_check, equity_est, "
                       "equity_checked_est, equity_label FROM v_parcel_equity ORDER BY 1"
                       ).fetchall()  # fmt: skip
    assert rows == [
        ("1", "searched", None, None, None),
        ("2", "possible_mortgage", None, None, None),
        ("3", "searched", None, 100000.0, EQUITY_LABEL),
        ("4", "unknown", None, None, None),
    ]


def test_a_searched_county_needs_no_estimate(con: duckdb.DuckDBPyConnection) -> None:
    _parcel(con, "1", "1 OAK ST", "TESTOWNER ONE")
    _parcel(con, "2", "2 OAK ST", "TESTOWNER TWO")
    _doc(con, "tied", lot="1")
    assert con.execute(
        "SELECT equity_est, equity_checked_est, equity_label FROM v_parcel_equity "
        "WHERE parcel_uid = '42101-2'"
    ).fetchone() == (100000.0, None, None)


def test_claim_package_keeps_the_estimate_apart(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("INSERT INTO sources VALUES ('roll', 'PA', '1', now(), '{}')")
    _parcel(con, "1", "1 OAK ST", "TESTOWNER ONE")
    _parcel(con, "2", "2 OAK ST", "TESTOWNER TWO")
    _doc(con, "tied", lot="2")
    _doc(con, "m", line="2 OAK ST")
    roll = asset_rollup(con, [{"ref": "r:d", "name": "TESTOWNER ONE"}], "PA", None)
    assert roll["owned_equity_known"] == 0  # never added into the known total
    assert (roll["owned_equity_checked_est"], roll["owned_equity_checked_parcels"]) == (100000, 1)
    assert roll["owned"][0]["equity_label"] == roll["equity_label"] == EQUITY_LABEL
    line = _checked_line(roll, "TEST:d1")[0]
    assert EQUITY_LABEL in line and line.endswith("`TEST:d1`")
    assert _checked_line({}, "TEST:d1") == []


def test_every_view_still_reads_after_the_index_is_reopened(tmp_path: Path) -> None:
    """A view is saved as text: what DuckDB writes back must be SQL it can read again."""
    db = tmp_path / "saved.duckdb"
    connect(db).close()
    for read_only in (True, False):
        con = duckdb.connect(str(db)) if not read_only else connect(db, read_only=True)
        views = con.execute("SELECT view_name FROM duckdb_views() WHERE NOT internal").fetchall()
        assert ("v_untied_mortgages",) in views
        for (view,) in views:
            con.execute(f'SELECT * FROM "{view}" LIMIT 1').fetchall()
        con.close()
