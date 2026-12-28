"""Which properties a mortgage's printed lot could mean (equity.legal_lots). Synthetic only."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from equity.legal_lots import County, Layout, Legal, layouts, parse, parts, store
from equity.search_index import connect

LAY = Layout("12061", "rec", (0, 6), (0, 11), (11, 3), (15, 5))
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
        ("LOT 5", None),
        ("METES/BOUNDS IN/NEAR, 12/33/39", None),
        ("SOMETHING, SEE INSTRUMENT", None),
    ],
)
def test_parse(text: str, want: tuple[str, str, set[int], set[str], str] | None) -> None:
    got = parse(text)
    assert got == (
        want and Legal(want[0], want[1], frozenset(want[2]), frozenset(want[3]), want[4])
    )


def test_a_printed_parcel_number_is_not_a_part() -> None:
    assert parts("12333900001001000001.0; TEST OAKS LOT 1; ") == [" TEST OAKS LOT 1"]
    assert parts(None) == []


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
        ("TEST PINES REPLAT LOT 2", {uid(PINE, 2)}, True),
        ("UNHEARD OF LOT 2", set(), False),
        # a section reaches its parcels, less those known only by a lot
        ("METES/BOUNDS IN/NEAR, 12/33/39", set(ROLL) - {
            uid(OAK, 1, 1), uid(PINE, 1), uid(CONDO, 1), uid(CONDO, 2)}, True),
        # one part that can't be read leaves the mortgage open
        ("TEST PINES LOT 1; UNHEARD OF LOT 2", {uid(PINE, 1)}, False),
        (None, set(), False),
    ],
)  # fmt: skip
def test_places(county: County, legal: str | None, found: set[str], read: bool) -> None:
    got, fully = county.places(legal)
    assert (set(got), fully) == (found, read)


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
        "counties:\n  '12061':\n    source_id: rec\n    section: [0, 6]\n"
        "    subdivision: [0, 11]\n    block: [11, 3]\n    lot: [15, 5]\n")  # fmt: skip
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
    assert {x.fips for x in layouts()} == {"12061"}
