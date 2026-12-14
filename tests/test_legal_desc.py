"""Legal-description parser (equity.legal_desc): synthetic texts in the shapes recorder and
tax indexes write. No real names: subdivisions are made up (TESTWOOD, MAPLE GLEN, ...)."""

from __future__ import annotations

import re
from typing import Any

import duckdb
import pytest

from equity.legal_desc import (
    INDEX_COLUMNS,
    KINDS,
    LegalDesc,
    coverage,
    format_coverage,
    index_rows,
    kind_counts,
    norm,
    parse,
    parse_piece,
    shares,
    split_pieces,
    subdivision_key,
)


def one(text: str) -> LegalDesc:
    got = parse(text)
    assert len(got) == 1, got
    return got[0]


def fields(d: LegalDesc) -> dict[str, Any]:
    """The filled fields, for compact expectations."""
    return {k: v for k, v in d.as_dict().items() if v not in (None, [], ()) and k != "text"}


# --- platted ----------------------------------------------------------------------------
PLATTED: list[tuple[str, dict[str, Any]]] = [
    ("LOT 12 BLK 3 SUNNY ACRES SUB PB 14 PG 22",
     {"lots": ["12"], "block": "3", "subdivision": "SUNNY ACRES",
      "subdivision_type": "SUBDIVISION", "subdivision_key": "SUNNY ACRES", "plat_book": "14",
      "plat_page": "22"}),
    ("L 5 B 2 OAK HILLS UNIT 3",
     {"lots": ["5"], "block": "2", "subdivision": "OAK HILLS UNIT 3",
      "subdivision_key": "OAK HILLS UNIT 3", "unit": "3"}),
    ("Lot 7 Block C Testwood Heights", {"lots": ["7"], "block": "C",
     "subdivision": "TESTWOOD HEIGHTS", "subdivision_key": "TESTWOOD HEIGHTS"}),
    ("LT 4 BLK 16-2 MAPLE GLEN", {"lots": ["4"], "block": "16-2", "subdivision": "MAPLE GLEN",
                                  "subdivision_key": "MAPLE GLEN"}),
    ("L10 B 3 CEDAR RUN PH II", {"lots": ["10"], "block": "3", "subdivision": "CEDAR RUN PH II",
                                 "subdivision_key": "CEDAR RUN PHASE 2", "phase": "II"}),
    ("LOT 9 BL 44 PINE KNOLL 2ND ADD", {"lots": ["9"], "block": "44", "subdivision":
     "PINE KNOLL 2ND", "subdivision_type": "ADDITION", "subdivision_key": "PINE KNOLL 2ND"}),
    ("LTS 1&4 BLK 14 TOWN OF TESTVILLE", {"lots": ["1", "4"], "block": "14",
     "subdivision": "TOWN OF TESTVILLE", "subdivision_key": "TOWN OF TESTVILLE"}),
    ("LOTS 24 25 BLK 4 BIRCH PARK", {"lots": ["24", "25"], "block": "4",
     "subdivision": "BIRCH PARK", "subdivision_key": "BIRCH PARK"}),
    ("L 15,16 B 124 TESTPORT CITY MAP", {"lots": ["15", "16"], "block": "124",
     "subdivision": "TESTPORT CITY MAP", "subdivision_key": "TESTPORT CITY MAP"}),
    ("LOTS 30+31 BLK M ELM ROW", {"lots": ["30", "31"], "block": "M", "subdivision": "ELM ROW",
                                  "subdivision_key": "ELM ROW"}),
    ("LOTS C-102 & C-101 LAKE TESTWATER", {"lots": ["C-102", "C-101"],
     "subdivision": "LAKE TESTWATER", "subdivision_key": "LAKE TESTWATER"}),
    ("LOT 2-A BLK 1 WILLOW BEND", {"lots": ["2-A"], "block": "1", "subdivision": "WILLOW BEND",
                                   "subdivision_key": "WILLOW BEND"}),
    ("LT 35 BLK 30 UN 16 TESTLAKE ESTS", {"lots": ["35"], "block": "30",
     "subdivision": "UN 16 TESTLAKE ESTS", "subdivision_key": "TESTLAKE ESTATES UNIT 16",
     "unit": "16"}),
    ("L 29 ASPEN HEIGHTS NO 2 SUBD", {"lots": ["29"], "subdivision": "ASPEN HEIGHTS NO 2",
     "subdivision_type": "SUBDIVISION", "subdivision_key": "ASPEN HEIGHTS 2"}),
    ("L 31 ETAL FAIRWAY TESTPOINTE", {"lots": ["31"], "subdivision": "FAIRWAY TESTPOINTE",
                                      "subdivision_key": "FAIRWAY TESTPOINTE"}),
    ("LOT 15 BLK 11 TESTON LESS & EXC RW", {"lots": ["15"], "block": "11",
     "subdivision": "TESTON", "subdivision_key": "TESTON", "flags": ["part_of_lot"]}),
    ("LOT 1 BLK 1 ZED CREST SECT 03 TWSP 17S RANGE 2W", {"lots": ["1"], "block": "1",
     "subdivision": "ZED CREST", "subdivision_key": "ZED CREST", "section": "03",
     "township": "17S", "range": "2W"}),
    ("LOT 96 ADD 3 LAKESIDE TEST PB 1/78 S24 T7N R17W", {"lots": ["96"],
     "subdivision": "ADD 3 LAKESIDE TEST", "subdivision_key": "ADDITION 3 LAKESIDE TEST",
     "plat_book": "1", "plat_page": "78", "section": "24", "township": "7N", "range": "17W"}),
    ("MAPLE HEIGHTS PLAT BK 5 PAGE 20 LOTS 24 25 BLK 4 MAPLEHEIGHTS", {"lots": ["24", "25"],
     "block": "4", "subdivision": "MAPLEHEIGHTS", "subdivision_key": "MAPLEHEIGHTS",
     "plat_book": "5", "plat_page": "20"}),
    ("LOT 4 BLK 15 TESTMAY SURVEY P.B. 82, PG. 100", {"lots": ["4"], "block": "15",
     "subdivision": "TESTMAY SURVEY", "subdivision_key": "TESTMAY SURVEY", "plat_book": "82",
     "plat_page": "100"}),
    ("LOT 15 BLK 6 OAKVALE 2ND ADD MBK 2 P 53", {"lots": ["15"], "block": "6",
     "subdivision": "OAKVALE 2ND", "subdivision_type": "ADDITION",
     "subdivision_key": "OAKVALE 2ND", "plat_book": "2", "plat_page": "53"}),
    ("LOTS 1&2 OF TESTFIELD HEIRS REC DB 358 PG 456", {"lots": ["1", "2"],
     "subdivision": "TESTFIELD HEIRS", "subdivision_key": "TESTFIELD HEIRS"}),
    ("LOT 13 AND THE WEST 17 FEET OF LOT 14, BLOCK 5, CORRECTED MAP OF TESTLAND",
     {"lots": ["13", "14"], "block": "5", "subdivision": "CORRECTED MAP OF TESTLAND",
      "subdivision_key": "CORRECTED MAP OF TESTLAND", "flags": ["part_of_lot"]}),
    ("N 15 FT LOT 8 & S 24.7 FT OF LOT 9 OF BLK 3 TESTER ADD", {"lots": ["8", "9"],
     "block": "3", "subdivision": "TESTER", "subdivision_type": "ADDITION",
     "subdivision_key": "TESTER", "flags": ["part_of_lot"]}),
    ("BL 3 L 4 FAIRTEST", {"lots": ["4"], "block": "3", "subdivision": "FAIRTEST",
                           "subdivision_key": "FAIRTEST"}),
    ("BLK E LTS 7, 8 COLLEGE TESTHILL", {"lots": ["7", "8"], "block": "E",
     "subdivision": "COLLEGE TESTHILL", "subdivision_key": "COLLEGE TESTHILL"}),
    ("L 2 B M BAYTEST KEY PH 4A-2", {"lots": ["2"], "block": "M",
     "subdivision": "BAYTEST KEY PH 4A-2", "subdivision_key": "BAYTEST KEY PHASE 4A-2",
     "phase": "4A-2"}),
    ("L 18 TESTHORN #1", {"lots": ["18"], "subdivision": "TESTHORN #1",
                          "subdivision_key": "TESTHORN 1"}),
    ("LOT 1 BLK 2 RIVER TEST SECTION NO ONE", {"lots": ["1"], "block": "2",
     "subdivision": "RIVER TEST SECTION NO ONE", "subdivision_key": "RIVER TEST SECTION 1"}),
    ("LOT 5 BLUE TEST HERON ESTATES", {"lots": ["5"], "subdivision": "BLUE TEST HERON ESTATES",
                                       "subdivision_key": "BLUE TEST HERON ESTATES"}),
    ("LOT 30 BLK 2", {"lots": ["30"], "block": "2"}),  # lot and block: platted, no name
    ("BLK 7 TESTGROVE SUB", {"block": "7", "subdivision": "TESTGROVE",
                             "subdivision_type": "SUBDIVISION", "subdivision_key": "TESTGROVE"}),
]  # fmt: skip


@pytest.mark.parametrize(("text", "want"), PLATTED)
def test_platted(text: str, want: dict[str, Any]) -> None:
    d = one(text)
    assert d.kind == "platted"
    assert fields(d) == {"kind": "platted", **want}


@pytest.mark.parametrize(("text", "lots", "flag"), [
    ("LOTS 7-9 BLOCK C", ["7", "8", "9"], "lot_range_expanded"),
    ("LOTS 4 THRU 6 BLK 12 TESTLEY", ["4", "5", "6"], "lot_range_expanded"),
    ("L1 TO 3 BL A TESTSTONE", ["1", "2", "3"], "lot_range_expanded"),
    ("LOTS 1-40 BLK 2 TESTFARM", ["1-40"], "lot_range_not_expanded"),  # more than 20 lots
    ("LOTS 15-16-17 BLK 1 TESTKEY", ["15-16-17"], "lot_range_not_expanded"),  # a chain
])  # fmt: skip
def test_lot_ranges(text: str, lots: list[str], flag: str) -> None:
    d = one(text)
    assert d.kind == "platted" and list(d.lots) == lots and flag in d.flags


def test_a_reversed_hyphen_is_one_lot_name() -> None:
    d = one("LOT 16-2 BLK 4 TESTGATE")
    assert d.lots == ("16-2",) and "lot_range_expanded" not in d.flags


@pytest.mark.parametrize("text", [
    "PT L 15,16 B 124 TESTPORT", "E 50 FT OF LOT 1 BLK 2 TESTCITY",
    "NW 1/2 OF LOT 1 BLK 8 SOUTH TESTDALE", "E 54' LT 1 BLK 21 TESTPARK ADD",
    "L3 PT L4 TESTLOR 3RD ADN", "LOTS 94-95 & W 1/2 LOT 108 TESTER ST",
])  # fmt: skip
def test_part_of_a_lot_is_flagged(text: str) -> None:
    d = one(text)
    assert d.kind == "platted" and "part_of_lot" in d.flags


def test_lot_regions_merge_but_a_second_description_is_unparsed() -> None:
    merged = one("LOT 22 & NE 1/2 OF LOTS 23 & 24 BL 462 TESTMER")
    assert merged.lots == ("22", "23", "24") and merged.block == "462"
    two = one("LOT 18 BLK 9 WEST TEST HILLS LOT 19 BLK 9 WEST TEST HILLS")
    assert two.kind == "unparsed" and two.flags == ("multiple_lot_clauses",)
    assert two.lots == () and two.block is None and two.subdivision is None
    resub = one("LOT 42 A B TESTER SUB OF LOT 6 BLK 5 C D TESTSMITH EST")
    assert resub.kind == "unparsed" and "multiple_lot_clauses" in resub.flags


def test_name_before_the_lot_clause() -> None:
    d = one("TESTSPY'S ADD LOTS 23 & 24")
    assert (d.subdivision, d.subdivision_type, d.lots) == ("TESTSPY'S", "ADDITION", ("23", "24"))
    assert "name_before_lot" in d.flags
    d = one("EAST TESTINGTON LOT 30 BLOCK # BOOK 1 PAGE 87")
    assert (d.subdivision, d.block, d.plat_book) == ("EAST TESTINGTON", None, None)
    # a SUB label names the plat even when other words follow the lot clause
    d = one("N 53.6 FT SUB HIGHTEST GARDENS L7 B21 MB6 MP5 DIM 0X0 S32 T17N R18E")
    assert (d.subdivision, d.lots, d.block, d.plat_book, d.plat_page) == (
        "HIGHTEST GARDENS", ("7",), "21", "6", "5")  # fmt: skip
    assert (d.section, d.township, d.range) == ("32", "17N", "18E")
    assert one("SUB TESTGATE SUB 1 L12 MB12 MP129 S26 T16N R17E").subdivision == "TESTGATE SUB 1"
    # qualifier words before the lot say which part, not whose plat
    assert one("PT LTS 1-2 41X100 TEST AVE").kind == "unparsed"


# --- templates and pieces ---------------------------------------------------------------
@pytest.mark.parametrize(("text", "want"), [
    ("L8 Blk1169 Un17 SubTESTHILL S T R",
     {"kind": "platted", "lots": ["8"], "block": "1169", "subdivision": "TESTHILL",
      "subdivision_key": "TESTHILL UNIT 17", "unit": "17", "flags": ["template"]}),
    ("L51 Blk Un SubTESTHORN PH 3 VILLAS AT TEST POND S T R",
     {"kind": "platted", "lots": ["51"], "subdivision": "TESTHORN PH 3 VILLAS AT TEST POND",
      "subdivision_key": "TESTHORN VILLAS AT TEST POND PHASE 3", "phase": "3",
      "flags": ["template"]}),
    ("L2,3 Blk4 Un SubTESTON PARK S T R",
     {"kind": "platted", "lots": ["2", "3"], "block": "4", "subdivision": "TESTON PARK",
      "subdivision_key": "TESTON PARK", "flags": ["template"]}),
    ("L3 BlkE Un SubTEST MANOR WEST ADD S T R",
     {"kind": "platted", "lots": ["3"], "block": "E", "subdivision": "TEST MANOR WEST",
      "subdivision_type": "ADDITION", "subdivision_key": "TEST MANOR WEST",
      "flags": ["template"]}),
    ("L5 Blk1654 Un Sub S T R",
     {"kind": "platted", "lots": ["5"], "block": "1654", "flags": ["template"]}),
    ("L Blk Un Sub S15 T22S R20E",
     {"kind": "str", "section": "15", "township": "22S", "range": "20E",
      "flags": ["template"]}),
    ("L Blk1X,2X Un SubTESTWATER S24 T21S R20E",
     {"kind": "str", "section": "24", "township": "21S", "range": "20E",
      "flags": ["multiple_blocks", "template"]}),
    ("L Blk Un Sub S T R", {"kind": "unparsed", "flags": ["template"]}),
    ("L10/591E Blk Un SubTEST FARMS S T R",
     {"kind": "unparsed", "flags": ["template", "template_lot_unread"]}),
])  # fmt: skip
def test_labelled_field_template(text: str, want: dict[str, Any]) -> None:
    assert fields(one(text)) == want


def test_pieces_are_split_and_parsed_in_order() -> None:
    text = "L15 Blk20 Un18 SubTESTHILL S T R | OR 1100 PG 6 | LT 4 BLK 4 TEST ORCHARD TRACT"
    assert split_pieces(text) == ["L15 BLK20 UN18 SUBTESTHILL S T R", "OR 1100 PG 6",
                                  "LT 4 BLK 4 TEST ORCHARD TRACT"]  # fmt: skip
    assert [d.kind for d in parse(text)] == ["platted", "unparsed", "platted"]
    rows = index_rows("fl.test.or", "i1", None, "12053", text)
    assert [r["seq"] for r in rows] == [1, 2, 3]
    assert {c for c, _t in INDEX_COLUMNS} == set(rows[0])
    assert parse("  ") == () and parse("|") == ()


# --- condominiums -----------------------------------------------------------------------
@pytest.mark.parametrize(("text", "want"), [
    ("UNIT 204 BLDG B SEAVIEW TEST CONDOMINIUM",
     {"unit": "204", "building": "B", "subdivision": "SEAVIEW TEST",
      "subdivision_type": "CONDOMINIUM", "subdivision_key": "SEAVIEW TEST"}),
    ("#55 BLDG C WHISPERING TEST CONDO",
     {"unit": "55", "building": "C", "subdivision": "WHISPERING TEST",
      "subdivision_type": "CONDOMINIUM", "subdivision_key": "WHISPERING TEST"}),
    ("UNIT #7106 VILLAGES OF TESTDALE CONDO NO 3",
     {"unit": "7106", "subdivision": "VILLAGES OF TESTDALE CONDO NO 3",
      "subdivision_key": "VILLAGES OF TESTDALE CONDO 3"}),
    ("TESTVIEW CONDOMINIUM UNIT 12",
     {"unit": "12", "subdivision": "TESTVIEW", "subdivision_type": "CONDOMINIUM",
      "subdivision_key": "TESTVIEW"}),
])  # fmt: skip
def test_condominium(text: str, want: dict[str, Any]) -> None:
    assert fields(one(text)) == {"kind": "condo", **want}


def test_condo_words_without_a_unit_are_not_a_condo() -> None:
    assert one("COMMON ELEMENTS TESTVIEW CONDOMINIUM").kind == "unparsed"


# --- section-township-range -------------------------------------------------------------
@pytest.mark.parametrize(("text", "want"), [
    ("SEC 12 TWP 3N RGE 4W", ("12", "3N", "4W")),
    ("S22 T22 R18", ("22", "22", "18")),
    ("SECTION 30 TOWNSHIP 2 NORTH RANGE 4 WEST", ("30", "2N", "4W")),
    ("T. 3 N., R. 4 W., SEC. 12", ("12", "3N", "4W")),
    ("NW 1/4 OF SE 1/4 SEC 9, T 21 S, R 18 E", ("9", "21S", "18E")),
    ("PT OF SEC 35-8-27", ("35", "8", "27")),
])  # fmt: skip
def test_section_township_range(text: str, want: tuple[str, str, str]) -> None:
    d = one(text)
    assert d.kind == "str" and (d.section, d.township, d.range) == want
    assert d.lots == () and d.subdivision is None


def test_str_needs_all_three_and_a_real_section() -> None:
    assert one("SEC 38-2-27").kind == "unparsed"  # PLSS sections are 1-36
    assert one("SEC 12 TWP 3N").kind == "unparsed"
    two = one("SEC 1 T2N R3W AND SEC 7 T2N R3W")
    assert two.kind == "unparsed" and two.flags == ("multiple_str",) and two.section is None


# --- metes and bounds -------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    "BEG 100 FT N OF SW COR TH E 50 FT TH N 50 FT TO POB",
    "POB 28 FT S OF THE S INTER OF TEST ST & CT F TH S 48 FT",
    "COM NW COR SW 1/4 OF NW 1/4 TH S 333 FT E 675 FT TO BEG",
    "COMMENCING AT AN IRON PIN THENCE N 45 DEG E 100 FEET",
])  # fmt: skip
def test_metes_and_bounds_is_only_a_flag(text: str) -> None:
    assert fields(one(text)) == {"kind": "metes_bounds"}


def test_metes_and_bounds_keeps_a_plainly_stated_section() -> None:
    d = one("COMMENCING AT THE SW CORNER OF SECTION 30 TOWNSHIP 2 NORTH RANGE 4 WEST TH N 50 FT")
    assert fields(d) == {"kind": "metes_bounds", "section": "30", "township": "2N",
                         "range": "4W"}  # fmt: skip


def test_metes_inside_a_lot_stays_platted_with_a_flag() -> None:
    d = one("BEG SW COR LOT 14 TESTMAN 2ND ADDN DBK 128 PG 5 RUN ELY 75 FT")
    assert d.kind == "platted" and d.subdivision == "TESTMAN 2ND" and "metes_and_bounds" in d.flags


# --- not legal descriptions, or too unclear ---------------------------------------------
@pytest.mark.parametrize("text", [
    "OR 1085 PG 1641", "BK 21597/PG 1257", "CLK # 2024000001", "INST# 2026000002",
    "26CC000001", "54-2012-CA-000690", "$1,234.56 ET AL", "123 TEST ST, TESTVILLE, FL, 33600",
    "FAILURE TO REMOVE ALL NUISANCES FROM A LOT", "Agreed Judgment",
    "Notice of Intent To Begin Scoping, Test County, NV", "TESTCO LTD", "1.64 A TEST CRK",
    "1 LOT 40 FT S TEST ST", "LOT 40X125 TEST ST", "LT 35 PT LT 36", "LOT 5",
    "PK4 B4 TESTLEY'S SUBDIVISION", "KENTEST SUBDIVISION", "",
])  # fmt: skip
def test_unparsed(text: str) -> None:
    got = parse(text)
    for d in got:
        assert d.kind == "unparsed"
        assert (d.lots, d.block, d.subdivision, d.plat_book, d.section) == (
            (),
            None,
            None,
            None,
            None,
        )


def test_labels_never_glue_to_letters() -> None:
    assert one("LOT 5 BLUE TESTERON").block is None
    assert one("LT 3 BY THE TESTLAKE").block is None  # BY is not block Y
    assert one("LT 9 BC TESTSTONE").block is None  # glued letters: not taken


def test_official_records_book_is_not_a_plat() -> None:
    d = one("LOT 3 BLK 2 TESTWOOD OR BK 1234 PG 56")
    assert (d.subdivision, d.plat_book, d.plat_page) == ("TESTWOOD", None, None)


# --- subdivision key --------------------------------------------------------------------
@pytest.mark.parametrize(("a", "b"), [
    ("TESTWOOD HTS UNIT NO 3", "UNIT 3 TESTWOOD HEIGHTS"),
    ("CEDAR RUN PH II", "CEDAR RUN PHASE 2"),
    ("RIVER TEST SECTION ONE", "SEC 1 RIVER TEST"),
    ("TESTSPY'S FIRST ADDN", "TESTSPYS 1ST ADD"),
    ("OAK TEST UNIT 03", "OAK TEST UN 3"),
])  # fmt: skip
def test_subdivision_keys_agree(a: str, b: str) -> None:
    assert subdivision_key(a) == subdivision_key(b) is not None


def test_subdivision_key_rules() -> None:
    assert subdivision_key("TESTHILL", unit="17") == "TESTHILL UNIT 17"
    assert subdivision_key("TESTHILL UNIT 4", unit="17") == "TESTHILL UNIT 4"  # name wins
    assert subdivision_key("UNIT 3") is None  # nothing but a qualifier
    assert subdivision_key(None) is None
    assert subdivision_key("RIVERTEST UN RIVERCREST") == "RIVERTEST UNIT RIVERCREST"


# --- invariants -------------------------------------------------------------------------
ALL_TEXTS = [t for t, _ in PLATTED] + [
    "UNIT 204 BLDG B SEAVIEW TEST CONDOMINIUM",
    "SECTION 30 TOWNSHIP 2 NORTH RANGE 4 WEST",
    "L8 Blk1169 Un17 SubTESTHILL S T R",
    "N 53.6 FT SUB HIGHTEST GARDENS L7 B21 MB6 MP5",
    "BEG 100 FT N OF SW COR TH E 50 FT",
    "OR 1085 PG 1641",
    "LOTS 7-9 BLOCK C",
]


@pytest.mark.parametrize("text", ALL_TEXTS)
def test_every_value_is_literally_in_the_text(text: str) -> None:
    for d in parse(text):
        lit = norm(text)
        assert d.text in lit and d.kind in KINDS and "not_literal" not in d.flags
        for v in (d.block, d.subdivision, d.unit, d.building, d.phase, d.plat_book,
                  d.plat_page, d.section):  # fmt: skip
            assert v is None or v in lit, v
        for v in (d.township, d.range):  # the number as written; N/S/E/W from its word
            assert v is None or re.match(r"\d+", v).group(0) in lit  # type: ignore[union-attr]
        if "lot_range_expanded" not in d.flags:
            assert all(x in lit for x in d.lots)


def test_parse_is_deterministic_and_cached_results_are_equal() -> None:
    a = [parse_piece(t) for t in ALL_TEXTS]
    b = [parse_piece(t) for t in ALL_TEXTS]
    assert a == b and all(isinstance(d, LegalDesc) for d in a)


# --- coverage ---------------------------------------------------------------------------
def test_kind_counts_and_shares() -> None:
    c = kind_counts(["LOT 1 BLK 2 TESTWOOD", "SEC 1 T2N R3W | OR 1 PG 2", "BEG AT POB"])
    assert c == {"platted": 1, "str": 1, "unparsed": 1, "metes_bounds": 1}
    assert shares(c) == {"platted": 25.0, "str": 25.0, "condo": 0.0, "metes_bounds": 25.0,
                         "unparsed": 25.0}  # fmt: skip
    assert shares(kind_counts([]))["platted"] == 0.0


def test_coverage_reads_the_index_table() -> None:
    con = duckdb.connect()
    con.execute("CREATE TABLE legal_descriptions ("
                + ", ".join(f"{c} {t}" for c, t in INDEX_COLUMNS) + ")")  # fmt: skip
    for sid, text in [("a.x", "LOT 1 BLK 2 TESTWOOD"), ("a.x", "OR 1 PG 2"),
                      ("b.y", "SEC 1 T2N R3W")]:  # fmt: skip
        for r in index_rows(sid, "i", None, None, text):
            con.execute(f"INSERT INTO legal_descriptions VALUES ({', '.join('?' * len(r))})",
                        list(r.values()))  # fmt: skip
    rows = coverage(con)
    assert [(s, n, p["platted"], p["unparsed"], p["str"]) for s, n, p in rows] == [
        ("a.x", 2, 50.0, 50.0, 0.0), ("b.y", 1, 0.0, 0.0, 100.0)]  # fmt: skip
    assert coverage(con, "b.y")[0][0] == "b.y"
    assert "a.x" in format_coverage(rows)
