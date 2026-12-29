"""Which properties a mortgage's printed lot could mean (equity.legal_lots). Synthetic only."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from equity.legal_lots import County, Layout, Legal, layouts, parse, parts, section, store
from equity.search_index import connect

LAY = Layout("12061", "rec", ((0, 2), (2, 2), (4, 2)), (0, 11), ((11, 3),), ((15, 5),))
OAK, PINE, CONDO = "12333900001", "12333900002", "12333900003"


def uid(sub: str, lot: int, block: int = 0) -> str:
    return f"12061-{sub}{block:03d}0{lot:05d}.0"


ROLL = [uid(OAK, n, b) for b in (1, 2) for n in (1, 2, 3)] + [
    uid(PINE, 1), uid(PINE, 2), uid(CONDO, 1), uid(CONDO, 2), uid("12333900000", 7)]  # fmt: skip
TIED = [
    ("TEST OAKS UNIT 2 LOT 1 BLK 1", [uid(OAK, 1, 1)]),
    ("TEST PINES LOT 1", [uid(PINE, 1)]),
    ("TEST TOWERS UNIT 101 BLDG A", [uid(CONDO, 1)]),
    ("TEST TOWERS UNIT 102 BLDG A", [uid(CONDO, 2)]),
]


@pytest.fixture
def county() -> County:
    return County.learn(LAY, ROLL, TIED)


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("Test Oaks Unit 2 Lot 5 Blk 10", ("TEST OAKS UNIT 2", "10", {5}, set(), "")),
        ("TEST OAKS LOTS 5-7 9 BLK C", ("TEST OAKS", "C", {5, 6, 7, 9}, set(), "")),
        ("TEST OAKS LOT 4 PT LOT 5", ("TEST OAKS", "", {4, 5}, set(), "")),
        ("TEST TOWERS UNIT 03-B BLDG 2", ("TEST TOWERS", "", set(), {"3B"}, "2")),
        ("TEST ACRES", ("TEST ACRES", "", set(), set(), "")),
        # the same lot, as other counties order it
        ("L5 BLK 10 TEST OAKS UNIT 2", ("TEST OAKS UNIT 2", "10", {5}, set(), "")),
        ("L: 5 BLK: 10 SUB: TEST OAKS U: 2", ("TEST OAKS UNIT 2", "10", {5}, set(), "")),
        ("L5 BLK10 UN2 TEST OAKS S T R", ("UNIT 2 TEST OAKS", "10", {5}, set(), "")),
        ("LT 5 BLK 10 PB 12 PG 34 TEST OAKS SUBD", ("TEST OAKS", "10", {5}, set(), "")),
        ("PT L5 & 6 TEST ESTATES PHASE 1", ("TEST EST PH 1", "", {5, 6}, set(), "")),
        ("UNIT 101 TEST TOWERS CONDO", ("TEST TOWERS", "", set(), {"101"}, "")),
        ("TRACT 7 TEST RANCHES", ("TEST RANCHES", "", set(), {"T7"}, "")),
        ("LOT 5", None),
        ("SE4 OF NW4 SEC 12-33S-39E", None),
        ("METES/BOUNDS IN/NEAR, 12/33/39", None),
        ("SOMETHING, SEE INSTRUMENT", None),
    ],
)
def test_parse(text: str, want: tuple[str, str, set[int], set[str], str] | None) -> None:
    got = parse(text)
    assert got == (
        want and Legal(want[0], want[1], frozenset(want[2]), frozenset(want[3]), want[4])
    )


def test_parts() -> None:
    # a printed parcel number is not a part
    assert parts("12333900001001000001.0; TEST OAKS LOT 1; ") == [" TEST OAKS LOT 1"]
    assert parts(None) == []
    # a lot with no name of its own goes with its neighbour
    assert parts("L: 4 SUB: TEST OAKS; PT L5; L: 1 SUB: TEST PINES") == [
        "L: 4 SUB: TEST OAKS  PT L5", " L: 1 SUB: TEST PINES"]  # fmt: skip
    assert parts("PT L4; SUB: TEST OAKS") == ["PT L4  SUB: TEST OAKS"]


@pytest.mark.parametrize(
    "text",
    ["METES/BOUNDS IN/NEAR, 12/33/39", "SE4 OF NW4 SEC 12-33S-39E", "PT OF SEC 12 33 39",
     "S: 12 T: 33S R: 39E", "PTN LAND S12 T33 R39"],
)  # fmt: skip
def test_section(text: str) -> None:
    assert section(text) == (12, 33, 39)


def test_a_date_or_a_lot_range_is_not_a_section() -> None:
    assert section("TEST OAKS LOT 5-7 BLK 2") == ()
    assert section("L99/100 BLK 2 TEST OAKS") == ()


def test_numbers_read_each_way() -> None:
    """0120 is lot 12 or 120, 1204 is lot 1204 or 120: a doubt adds properties."""
    lay = Layout("1", "r", (), (0, 1), ((1, 2),), ((3, 4), (3, 3)))
    assert lay.numbers("1-A021204", lay.lot) == {1204, 120}
    assert lay.numbers("1-A0B1204", lay.block) == set()


@pytest.mark.parametrize(
    ("legal", "found", "read"),
    [
        # the lot, and the block when it is a number
        ("TEST OAKS UNIT 2 LOT 3 BLK 2", {uid(OAK, 3, 2)}, True),
        ("TEST OAKS UNIT 2 LOT 3", {uid(OAK, 3, 1), uid(OAK, 3, 2)}, True),
        # a unit is told apart by the units a property's own records print
        ("TEST TOWERS UNIT 102", {uid(CONDO, 2)}, True),
        ("TEST TOWERS UNIT 101 BLDG B", set(), False),
        # no lot: the whole subdivision
        ("TEST PINES", {uid(PINE, 1), uid(PINE, 2)}, True),
        # a name nothing tied prints: the names that start the same, held to the lot
        ("TEST PINES NORTH LOT 2", {uid(PINE, 2)}, False),
        ("UNHEARD OF LOT 2", set(), False),
        # a section reaches its parcels, less those known only by a lot
        ("METES/BOUNDS IN/NEAR, 12/33/39", set(ROLL) - {
            uid(OAK, 1, 1), uid(PINE, 1), uid(CONDO, 1), uid(CONDO, 2)}, True),
        # ETC: the document covers more than is printed
        ("TEST PINES LOT 1; ETC", {uid(PINE, 1)}, False),
        # one part that can't be read leaves the mortgage open
        ("TEST PINES LOT 1; UNHEARD OF LOT 2", {uid(PINE, 1)}, False),
        (None, set(), False),
    ],
)  # fmt: skip
def test_places(county: County, legal: str | None, found: set[str], read: bool) -> None:
    got, fully = county.places(legal)
    assert (set(got), fully) == (found, read)


def test_a_legal_that_fits_too_many_is_not_read(
    county: County, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("equity.legal_lots.MAX_PLACES", 1)
    assert county.places("TEST PINES") == ({}, False)
    assert county.places("TEST PINES LOT 1") == ({uid(PINE, 1): "lot"}, True)


def test_the_same_words_on_a_tied_record_always_count() -> None:
    """A parcel number that does not follow the plat's lot is still found."""
    odd = uid(OAK, 99, 9)
    c = County.learn(LAY, [*ROLL, odd], [*TIED, ("TEST OAKS UNIT 2 LOT 2 BLK 1", [odd])])
    assert odd in c.places("TEST OAKS UNIT 2 LOT 2 BLK 1")[0]


def _load(con: duckdb.DuckDBPyConnection, no: str, legal: str, parcel: str | None = None) -> None:
    src = LAY.source_id
    con.execute("INSERT INTO instruments (source_id, instrument_uid, doc_type, recorded_on) "
                "VALUES (?, ?, 'MORTGAGE', DATE '2020-01-01')", [src, no])  # fmt: skip
    con.execute("INSERT INTO legal_texts VALUES (?, ?, ?)", [src, no, legal])
    if parcel:
        con.execute("INSERT INTO instrument_parcels (source_id, instrument_uid, parcel_uid) "
                    "VALUES (?, ?, ?)", [src, no, parcel])  # fmt: skip


def test_stored_and_read_by_the_views(tmp_path: Path) -> None:
    (tmp_path / "parcel_lots.yaml").write_text(
        "counties:\n  '12061':\n    source_id: rec\n    section: [[0, 2], [2, 2], [4, 2]]\n"
        "    subdivision: [0, 11]\n    block: [[11, 3]]\n    lot: [[15, 5]]\n")  # fmt: skip
    con = connect(tmp_path / "i.duckdb")
    for p in ROLL:
        con.execute("INSERT INTO parcels (source_id, parcel_uid) VALUES ('roll', ?)", [p])
        con.execute("INSERT INTO parcel_values (source_id, parcel_uid, tax_year, appraised_total) "
                    "VALUES ('roll', ?, 2026, 100000)", [p])  # fmt: skip
    for i, (legal, (p,)) in enumerate(TIED):
        _load(con, f"t{i}", legal, p)
    _load(con, "m", "TEST PINES LOT 2")
    _load(con, "x", "UNHEARD OF LOT 2")
    assert store(con, config_dir=tmp_path) == 1
    assert store(con, config_dir=tmp_path) == 1  # a rebuild replaces the rows
    assert con.execute("SELECT parcel_uid, instrument_uid, reason FROM v_possible_mortgages"
                       ).fetchall() == [(uid(PINE, 2), "m", "lot")]  # fmt: skip
    assert con.execute("SELECT parcel_uid, mortgage_check, possible_by_lot, equity_est "
                       "FROM v_parcel_equity WHERE mortgage_check <> 'unknown'"
                       ).fetchall() == [(uid(PINE, 2), "possible_mortgage", 1, None)]  # fmt: skip
    # shown, but not part of the owner's 95% line
    assert con.execute("SELECT by_lot, placeable FROM v_mortgage_places").fetchone() == (1, False)
    con.execute("INSERT INTO instrument_refs VALUES ('rec', 'rel', 'm', 'releases')")
    assert con.execute("SELECT count(*) FROM v_possible_mortgages").fetchone() == (0,)


def test_the_shipped_layout_loads() -> None:
    assert {x.fips for x in layouts()} == {"12061", "12093", "12055", "12131", "12017", "12053"}
