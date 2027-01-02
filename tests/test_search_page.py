"""The private search page (equity.search_page, equity.search_page_web) on a made-up West
Virginia: one county whose recorder is held, one whose is not."""

from __future__ import annotations

import io
import json
import shutil
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import search_page as sp
from equity import search_page_web as web
from equity.search_index import connect
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources

LOT, LOT2, FAR = "54107-01020003000400000001", "54107-01020003000400000002", "54105-0505"
KIT, ONE = "54105-0606", "54105-0707"
SAME = f"54105-{LOT2[6:]}"  # another county's lot under the same number
OFF = "54107-09990003000400000009"  # a tax list prints it, the roll does not
T = "TESTOWNER"
ROLL, BOOK, TAX = "wv.statewide.parcels", "wv.testwood.recorder_index", "wv.testwood.delinquent"
COURT = "wv.testwood.judgment_dockets"


def _at(aid: str, line: str) -> dict[str, Any]:
    return {"address_id": aid, "line1": line, "city": "TESTVILLE", "state": "WV", "zip5": "26199"}


def _who(pid: str, name: str, fips: str = "54107", aid: str | None = None) -> dict[str, Any]:
    kind = "org" if name.endswith("BANK") else "person"
    return {"party_id": pid, "raw_name": f"{T} {name}", "jurisdiction": fips, "address_id": aid,
            "party_kind": kind}  # fmt: skip


def _doc(n: int, kind: str, on: str, **more: Any) -> dict[str, Any]:
    return {"instrument_uid": f"{BOOK}:{n}", "doc_type": kind, "recorded_on": on, **more}


def _case(n: int, nature: str = "civil collection", **more: Any) -> dict[str, Any]:
    return {"case_uid": f"c{n}", "court_id": "wv.testwood", "case_number_raw": f"54-CC-{n}",
            "case_type": "CC", "nature_of_suit": nature, "filed_on": "2024-01-02",
            **more}  # fmt: skip


def _party(n: int, pid: str, role: str = "debtor") -> dict[str, Any]:
    return {"case_uid": f"c{n}", "party_id": pid, "role": role}


def _won(n: int, uid: str, on: str, principal: float | None = None, **more: Any) -> dict[str, Any]:
    return {"case_uid": f"c{n}", "judgment_uid": uid, "entered_on": on, "principal": principal,
            "judgment_type": "money", **more}  # fmt: skip


SOURCES: dict[str, dict[str, list[dict[str, Any]]]] = {
    ROLL: {
        "address": [_at("a1", "12 ALPHA TEST ST"), _at("a2", "14 ALPHA TEST ST"),
                    _at("m1", "PO BOX 77"),
                    _at("g1", "9 E BIRCH TEST ST  TESTVILLE WV 26199 1234"),
                    _at("g2", "C O A HELPER 31 CEDAR TEST ST TESTVILLE WV 26199"),
                    _at("g3", "RR 2 BOX 40"), _at("t1", "TESTVILLE WV 26199"),
                    _at("k1", "7 MAPLE TEST ST") | {"state": "AB", "zip5": None},
                    _at("u1", "455 S 1200 E")],
        "parcel": [
            {"parcel_uid": LOT, "jurisdiction": "54107", "situs_address_id": "a1",
             "land_use_desc": "Residential <b>1</b> family", "parid_raw": LOT[6:]},
            {"parcel_uid": LOT2, "jurisdiction": "54107", "situs_address_id": "a2",
             "parid_raw": LOT2[6:]},
            {"parcel_uid": FAR, "jurisdiction": "54105"},
            {"parcel_uid": SAME, "jurisdiction": "54105", "parid_raw": SAME[6:]},
            {"parcel_uid": KIT, "jurisdiction": "54105", "situs_address_id": "u1"},
            {"parcel_uid": ONE, "jurisdiction": "54105"},
        ],
        "parcel_assessment": [
            {"parcel_uid": LOT, "tax_year": 2025, "appraised_total": 90000},
            {"parcel_uid": LOT, "tax_year": 2026, "appraised_total": 101000},
            {"parcel_uid": LOT2, "tax_year": 2026, "assessed_value": 5000},
        ],
        "party": [_who("o1", "ALDER JOAN", aid="m1"), _who("o2", "ALDER PETE", aid="m1"),
                  _who("o3", "ALDER JOAN", "54105"),
                  _who("o4", "<script>alert(1)</script>", aid="k1"),
                  _who("o5", "CEDAR AL", "54105", "g1"), _who("o6", "DOGWOOD VI", aid="g2"),
                  _who("o7", "ELM RAY", aid="g3"), _who("o8", "FIR LEE JR", aid="t1"),
                  _who("o9", "FIR LEE SR", aid="t1"), _who("o11", "JAY KIT SR"),
                  {**_who("o12", "x"), "raw_name": "ALONE"}, _who("o13", "NUT ANN & OAK BO"),
                  _who("o10", "GUM IDA", aid="t1")],
        "owner_snapshot": [{"party_id": "o1", "parcel_uid": LOT},
                           {"party_id": "o2", "parcel_uid": LOT},
                           {"party_id": "o1", "parcel_uid": LOT2},
                           {"party_id": "o3", "parcel_uid": FAR},
                           {"party_id": "o5", "parcel_uid": FAR},
                           {"party_id": "o6", "parcel_uid": SAME},
                           {"party_id": "o7", "parcel_uid": SAME},
                           {"party_id": "o8", "parcel_uid": SAME},
                           {"party_id": "o9", "parcel_uid": SAME},
                           {"party_id": "o11", "parcel_uid": KIT},
                           {"party_id": "o12", "parcel_uid": ONE},
                           {"party_id": "o13", "parcel_uid": ONE},
                           {"party_id": "o4", "parcel_uid": LOT2}],
    },
    BOOK: {
        "party": [_who("d1", "ALDER JOAN"), _who("c1", "BIG BANK"), _who("w1", "BIRCH WILMA"),
                  _who("d9", "ALDER JOANNE"), _who("l1", "84 LUMBER"),
                  _who("f1", "FIR LEE JR"), _who("f2", "GUM IDA"),
                  _who("s1", "IVY ONLY", aid="g3"),
                  _who("j0", "JAY KIT III"), _who("j1", "JAY KIT SR")],
        "address": [_at("g3", "RR 2 BOX 40")],
        "instrument_parcel": [{"instrument_uid": f"{BOOK}:11", "parcel_uid": FAR}],
        "instrument": [
            _doc(1, "DEED_OF_TRUST", "2021-03-02", principal_amount=50000),
            _doc(2, "JUDGMENT_LIEN", "2023-05-06"), _doc(3, "RELEASE", "2024-07-08"),
            _doc(4, "JUDGMENT_LIEN", "2020-01-01"),
            _doc(5, "DEED", "2019-02-03", consideration=7000),
            _doc(6, "RELEASE", "2024-07-09"),
            _doc(7, "JUDGMENT_LIEN", "2022-02-02", principal_amount="1234.56"),
            _doc(8, "OTHER", "2022-02-03", doc_type_raw="BOND LIEN"), _doc(9, "PLAT", "2022-02-04"),
            _doc(10, "JUDGMENT_LIEN", "2022-02-05"),
            _doc(11, "OTHER", "2023-03-03", doc_type_raw="CHILD SUPPORT LIEN"),
            _doc(12, "OTHER", "2023-03-04", doc_type_raw="RELEASE OF JUD CHILD ADV"),
            _doc(13, "JUDGMENT_LIEN", "2024-04-04"), _doc(13, "JUDGMENT_LIEN", "2024-04-04"),
        ],
        "instrument_ref": [{"from_uid": f"{BOOK}:3", "to_uid": f"{BOOK}:1",
                            "ref_type": "releases"}],
        "instrument_party": [
            {"instrument_uid": f"{BOOK}:1", "party_id": "d1", "role": "borrower"},
            {"instrument_uid": f"{BOOK}:1", "party_id": "c1", "role": "lender"},
            {"instrument_uid": f"{BOOK}:2", "party_id": "d1", "role": "debtor"},
            {"instrument_uid": f"{BOOK}:2", "party_id": "c1", "role": "creditor"},
            {"instrument_uid": f"{BOOK}:3", "party_id": "d1", "role": "grantee"},
            {"instrument_uid": f"{BOOK}:4", "party_id": "d1", "role": "creditor"},
            {"instrument_uid": f"{BOOK}:6", "party_id": "d1", "role": "creditor"},
            {"instrument_uid": f"{BOOK}:7", "party_id": "f1", "role": "debtor"},
            {"instrument_uid": f"{BOOK}:8", "party_id": "f2", "role": "other"},
            {"instrument_uid": f"{BOOK}:11", "party_id": "s1", "role": "debtor"},
            {"instrument_uid": f"{BOOK}:12", "party_id": "f2", "role": "debtor"},
            {"instrument_uid": f"{BOOK}:13", "party_id": "j0", "role": "other"},
            {"instrument_uid": f"{BOOK}:13", "party_id": "j1", "role": "debtor"},
            {"instrument_uid": f"{BOOK}:10", "party_id": "f2", "role": "other"},
            {"instrument_uid": f"{BOOK}:4", "party_id": "d9", "role": "debtor"},
            {"instrument_uid": f"{BOOK}:5", "party_id": "d1", "role": "grantor"},
            {"instrument_uid": f"{BOOK}:5", "party_id": "w1", "role": "grantee"},
        ],
    },
    TAX: {
        "party": [_who("t1", "ALDER JOAN", aid="m1"), _who("t2", "HOLLY MAE")],
        "instrument": [{"instrument_uid": u, "doc_type": "TAX_LIEN_STATE",
                        "recorded_on": "2026-01-01", "principal_amount": 412}
                       for u in ("tax1", "tax2")],
        "instrument_party": [{"instrument_uid": "tax1", "party_id": "t1", "role": "debtor"},
                             {"instrument_uid": "tax2", "party_id": "t2", "role": "debtor"}],
        "instrument_parcel": [{"instrument_uid": "tax1", "parcel_uid": LOT},
                              {"instrument_uid": "tax2", "parcel_uid": OFF}],
        "tax_delinquency_snapshot": [{"parcel_uid": LOT, "certificate_no": "C1",
                                      "status_raw": "Redeemed", "times_listed": 2,
                                      "observed_on": "2026-12-01"}],
    },
    COURT: {
        # c1: two judgments, one satisfied. c2: two debtors, and the court says which one owes.
        # c3: no judgment. c4: a child-support case. c5: a vacated judgment. c6: a judgment won.
        "party": [_who("k1", "LARCH MO", "54105", "k1"), _who("k2", "MAPLE SUE"),
                  _who("k3", "BIG BANK"), _who("k4", "PINE ROB"), _who("k5", "CEDAR AL")],
        "address": [_at("k1", "5 ELDER TEST ST")],
        "court_case": [_case(1, status="Decided"), _case(2), _case(3, "small claims"),
                       _case(4, "child support"), _case(5), _case(6)],
        "case_party": [_party(1, "k1"), _party(1, "k3", "creditor"), _party(2, "k1"),
                       _party(2, "k2"), _party(3, "k1", "defendant"), _party(4, "k4"),
                       _party(5, "k5"), _party(6, "k1", "plaintiff"), _party(6, "k5")],
        "judgment": [_won(1, "j1", "2024-02-03", 1500.25, costs=90), _won(1, "j2", "2025-02-03"),
                     _won(2, "j3", "2024-03-04", 700), _won(4, "j4", "2024-04-05", 999),
                     _won(5, "j5", "2024-05-06", 800), _won(6, "j6", "2023-06-07", 60)],
        "judgment_event": [
            {"judgment_uid": "j1", "event": "docketed", "event_date": "2024-02-04"},
            {"judgment_uid": "j1", "event": "satisfied", "event_date": "2025-09-09"},
            {"judgment_uid": "j5", "event": "vacated", "event_date": "2024-08-08"}],
        "judgment_obligor": [{"judgment_uid": "j3", "party_id": "k2", "role": "debtor"}],
    },
}  # fmt: skip


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("page")
    write_sources(root / "lake", SOURCES)
    log = root / "lake" / ROLL / "fetch_log"
    log.mkdir()
    duckdb.sql("SELECT * FROM (VALUES (TIMESTAMPTZ '2026-11-25 12:00:00+00'), "
               "(TIMESTAMPTZ '2026-11-27 12:00:00+00')) t(retrieved_at)"
               ).write_parquet(str(log / "0.parquet"))  # fmt: skip
    _index(root / "lake", root / "wv.duckdb").close()
    return root / "wv.duckdb"


@pytest.fixture(scope="module")
def con(db: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    c = connect(db, read_only=True)
    yield c
    c.close()


@pytest.fixture(scope="module")
def site(con: duckdb.DuckDBPyConnection) -> web.Site:
    read = {ROLL: {"first": "2026-11-25", "last": "2026-11-27"}}
    return web.Site(con, web.Page(sp.coverage(con, read)))


@pytest.fixture(autouse=True)
def no_list(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """No private do-not-show list, whatever this machine has."""
    monkeypatch.setattr("equity.search.suppression_keys", lambda folder=None: None)


@pytest.mark.parametrize(("q", "kind"), [
    ("54107-01020003000400000001", "parcel"), ("01 0200 0300 0400", "parcel"),
    ("05-12-0034.0000", "parcel"), ("12 Alpha Test St", "address"), ("12B Oak", "address"),
    ("RR 2 Box 40, Testville", "address"), ("Rt. 3 Box 12", "address"), ("HC 61 Box 5", "address"),
    ("Rtown Test", "name"), ("12 E Alpha St", "address"), ("0101NOMP000000000001", "parcel"),
    ("PO Box 77", "address"), ("P.O. Box 77", "address"), ("TESTOWNER ALDER JOAN", "name"),
    ("455 S 1200 E", "address"), ("455 s. 1200 e., 84000", "address"), ("9 N 90W", "address"),
    ("12345 S 1200", "parcel"), ("12-S-34567-E", "parcel"),
    ("3M", "name"), ("1st National Test Bank", "name"), ("12", "name"), ("", "name"),
])  # fmt: skip
def test_kind_of(q: str, kind: str) -> None:
    assert sp.kind_of(q) == kind


def test_a_grid_address_is_read_as_an_address(con: duckdb.DuckDBPyConnection) -> None:
    got = sp.find(con, "455 S 1200 E")
    assert (got["kind"], _lots(got["parcels"]), got["notes"]) == ("address", [KIT], [])


@pytest.mark.parametrize(
    "q", [LOT, LOT[6:], "01-0200-0300-0400-000001", f"  {LOT.lower()} ", "54" + LOT[6:]]
)
def test_a_parcel_is_found_however_its_number_is_written(
    con: duckdb.DuckDBPyConnection, q: str
) -> None:
    assert _lots(sp.find(con, q)["parcels"]) == [LOT]


@pytest.mark.parametrize("q", [
    "49-07-15-1a8-002.000-101", "4907151A8002000101", "49 07 15 1A8 002.000 101",
    "18097-49-07-15-1a8-002.000-101", "180974907151A8002000101",
])  # fmt: skip
def test_a_state_that_prints_dashes_in_every_number(q: str) -> None:
    con = duckdb.connect()
    con.execute("""CREATE TABLE parcels AS FROM (VALUES
        ('18097-49-07-15-1a8-002.000-101', '49-07-15-1a8-002.000-101'),
        ('18097-49-07-15-1a8-002.000-102', NULL),
        ('18097-49-07-15-1a8-002.000-10.1', '7')) t(parcel_uid, parid_raw)""")
    con.execute("CREATE TABLE instrument_parcels AS SELECT parcel_uid FROM parcels WHERE false")
    con.execute("CREATE TABLE tax_delinquencies AS SELECT parcel_uid FROM parcels WHERE false")
    con.execute("CREATE TABLE _valued AS SELECT parcel_uid FROM parcels WHERE false")
    assert sp.parcels_like(con, q) == [
        "18097-49-07-15-1a8-002.000-10.1", "18097-49-07-15-1a8-002.000-101"]  # fmt: skip
    assert sp.parcels_like(con, q[:-1]) == []


def test_a_number_used_in_many_counties_gives_them_all_or_the_one_asked(
    con: duckdb.DuckDBPyConnection,
) -> None:
    assert _lots(sp.find(con, LOT2[6:])["parcels"]) == [SAME, LOT2]
    assert _lots(sp.find(con, LOT2[6:], county="54107")["parcels"]) == [LOT2]
    assert _lots(sp.find(con, "54" + LOT2[6:])["parcels"]) == [LOT2]  # 54 is Wood's own number
    assert sp.parcel(con, LOT2[6:]) is None  # a page is one county's lot, never several


def test_a_number_only_a_tax_list_prints_has_a_page(
    con: duckdb.DuckDBPyConnection, site: web.Site
) -> None:
    (p,) = sp.find(con, OFF[6:])["parcels"]["rows"]
    assert (p["parcel_uid"], p["on_roll"]) == (OFF, False)
    assert "not on the property roll held here" in _ok(site, f"/search?q={OFF}")
    body = _ok(site, f"/parcel?id={OFF}")
    assert "owner and value are not known" in body
    assert "$412" in body


def test_long_lists_are_counted_before_they_are_cut(
    con: duckdb.DuckDBPyConnection, site: web.Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    for k in ("MAX_LOTS", "MAX_PARTIES", "MAX_LINKED"):
        monkeypatch.setattr(sp, k, 1)
    at = sp.find(con, "PO Box 77")
    assert (len(at["mailed"]["rows"]), at["mailed"]["total"]) == (1, 2)
    assert (len(at["parties"]["rows"]), at["parties"]["total"]) == (1, 2)
    assert "(2, the first 1 shown)" in _ok(site, "/search?q=PO+Box+77")
    who = sp.person(con, "ALDER JOAN TESTOWNER")
    assert who is not None
    assert who["linked"]["owner"]["total"] == 3
    assert len(who["linked"]["owner"]["rows"]) == 1


def _lots(got: dict[str, Any]) -> list[str]:
    assert got["total"] == len(got["rows"])
    return [p["parcel_uid"] for p in got["rows"]]


def test_a_part_of_a_parcel_number_is_not_completed(con: duckdb.DuckDBPyConnection) -> None:
    assert sp.find(con, LOT[:-1])["parcels"]["total"] == 0


def test_an_address_gives_the_property_with_its_newest_value(
    con: duckdb.DuckDBPyConnection,
) -> None:
    (p,) = sp.find(con, "12 alpha test street, testville, WV 26199")["parcels"]["rows"]
    assert (p["parcel_uid"], p["tax_year"], p["appraised_total"]) == (LOT, 2026, 101000)
    assert p["owners"] == [f"{T} ALDER JOAN", f"{T} ALDER PETE"]
    assert sp.find(con, "12 alpha test st", county="54105")["parcels"]["total"] == 0
    at = sp.find(con, "PO Box 77")
    assert _lots(at["mailed"]) == [LOT, LOT2]  # mail goes there: not its place
    assert at["parcels"]["total"] == 0
    elsewhere = sp.find(con, "PO Box 77", county="54105")
    assert elsewhere["mailed"]["total"] == elsewhere["parties"]["total"] == 0
    assert {r["raw_name"] for r in at["parties"]["rows"]} == {f"{T} ALDER JOAN", f"{T} ALDER PETE"}


@pytest.mark.parametrize(("q", "found"), [
    ("9 E Birch Test St", True), ("9 east birch test street, Testville, WV 26199", True),
    ("9 E Birch Test St Testville WV 26199", True), ("9 E Birch Test St, Othertown, WV", False),
    ("9 E Birch Test St, Testville, WV 26198", False), ("9 E Birch Test", False),
    ("9 E Birch Test St Testville", False), ("99 E Birch Test St", False),
])  # fmt: skip
def test_a_street_line_that_repeats_its_city_is_still_found(
    con: duckdb.DuckDBPyConnection, q: str, found: bool
) -> None:
    got = sp.find(con, q, how="address")
    assert [p["raw_name"] for p in got["parties"]["rows"]] == ([f"{T} CEDAR AL"] if found else [])
    assert _lots(got["mailed"]) == ([FAR] if found else [])


@pytest.mark.parametrize(("q", "name"), [
    ("31 Cedar Test St, Testville, WV", "DOGWOOD VI"), ("31 Cedar Test St", "DOGWOOD VI"),
    ("RR 2 Box 40, Testville, WV 26199", "ELM RAY"), ("RR 2 Box 4", None),
    ("1 Cedar Test St", None),
])  # fmt: skip
def test_rural_routes_and_care_of_lines_are_found(
    con: duckdb.DuckDBPyConnection, q: str, name: str | None
) -> None:
    got = [p["raw_name"] for p in sp.find(con, q)["parties"]["rows"]]
    assert got == ([f"{T} {name}"] if name else [])


@pytest.mark.parametrize(("q", "found"), [
    ("7 Maple Test St, Testville, AB", True), ("7 maple test street, testville ab T0T 0T0", True),
    ("7 Maple Test St, Testville, Ab T0T0T0, Canada", True),
    ("7 Maple Test St, Testville, BC", False), ("7 Maple Test St, Othertown, AB", False),
    ("70 Maple Test St, Testville, AB", False),
])  # fmt: skip
def test_an_owner_with_mail_in_canada_is_found(
    con: duckdb.DuckDBPyConnection, q: str, found: bool
) -> None:
    got = sp.find(con, q, how="address")
    assert _lots(got["mailed"]) == ([LOT2] if found else [])


def test_the_repeated_city_is_shown_once() -> None:
    at = {"line1": "9 E BIRCH ST  TESTVILLE WV 26199 1234", "city": "TESTVILLE", "zip5": "26199"}
    assert sp.street_of(at) == "9 E BIRCH ST"
    assert web.place(at) == "9 E BIRCH ST, TESTVILLE 26199"
    assert sp.street_of({**at, "city": "OTHER"}) == at["line1"]
    assert sp.street_of({"line1": None}) == ""


def test_a_name_is_one_line_with_what_is_recorded_under_it(con: duckdb.DuckDBPyConnection) -> None:
    got = sp.find(con, "Joan Alder Testowner")
    top = got["names"][0]
    assert (top["raw_name"], top["rule"], top["records"]) == (f"{T} ALDER JOAN", "exact", 4)
    assert (top["properties"], top["debts"], top["loans"], top["papers"]) == (3, 2, 1, 7)
    assert (top["paid"], top["unsided"], top["endings"]) == (0, 0, [])
    assert top["counties"] == ["54105", "54107"]
    here = sp.find(con, "Joan Alder Testowner", county="54105")["names"][0]
    assert (here["properties"], here["debts"], here["counties"]) == (1, 0, ["54105"])


def test_a_county_is_asked_before_the_best_names_are_kept(
    con: duckdb.DuckDBPyConnection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """search.matches keeps the best 500 of the whole index: a county's own may not be there."""
    monkeypatch.setattr("equity.search.matches", lambda *_a: {})
    got = sp.people(con, "Testowner Alder", "54107")
    assert [n["raw_name"] for n in got["names"]] == [
        f"{T} ALDER JOAN", f"{T} ALDER JOANNE", f"{T} ALDER PETE"]  # fmt: skip
    assert got["more"] == 0
    assert sp.people(con, "Testowner Alder", "54105")["names"][0]["raw_name"] == f"{T} ALDER JOAN"


def test_a_debt_whose_side_is_not_printed_is_said_so(
    con: duckdb.DuckDBPyConnection, site: web.Site
) -> None:
    (n,) = sp.find(con, "Testowner Gum Ida")["names"]
    assert (n["debts"], n["unsided"]) == (0, 1)
    assert "1 more, side not printed" in _ok(site, "/search?q=Testowner+Gum+Ida")
    p = sp.person(con, "GUM IDA TESTOWNER")
    assert p is not None
    assert {d["instrument_uid"]: d["group"] for d in p["papers"]} == {
        f"{BOOK}:8": "says_lien", f"{BOOK}:10": "unsided"}  # fmt: skip
    s = sp.same_name_debts(con, [{"ref": f"{ROLL}:o10", "name_key": p["key"], "name_flag": None,
                                  "raw_name": p["name"]}], set())  # fmt: skip
    assert [(d["instrument_uid"], d["sided"]) for d in s["rows"]] == [(f"{BOOK}:10", False)]


def test_a_father_and_a_son_on_one_line(con: duckdb.DuckDBPyConnection, site: web.Site) -> None:
    (n,) = sp.find(con, "Testowner Fir Lee")["names"]
    assert n["endings"] == ["JR", "SR"]
    assert "some records end JR, SR" in _ok(site, "/search?q=Testowner+Fir+Lee")
    assert "They can be different people" in _ok(
        site, f"/name?key={n['name_key'].replace(' ', '+')}"
    )
    lot = sp.parcel(con, SAME)
    assert lot is not None
    (d,) = lot["same_name"]["rows"]
    # both own it; the debt is JR's, so it is graded against him, not called a stranger's
    assert (d["owner"], d["grade"]) == (f"{T} FIR LEE JR", "C")
    body = _ok(site, f"/parcel?id={SAME}")
    assert "$1,234.56" in body
    assert "Not the same person" not in body


def test_child_support_liens_find_nobody(con: duckdb.DuckDBPyConnection, site: web.Site) -> None:
    """Owner, 2026-12-31: hidden from searches, kept stored. A property still lists the paper."""
    for q in ("Testowner Ivy Only", "RR 2 Box 40"):
        got = sp.find(con, q)
        found = [r["raw_name"] for r in (*got["names"], *got["parties"]["rows"])]
        assert f"{T} IVY ONLY" not in found
    assert sp.person(con, "IVY ONLY TESTOWNER") is None
    gum = sp.person(con, "GUM IDA TESTOWNER")  # named on other papers too: found by those only
    assert gum is not None
    assert {d["instrument_uid"] for d in gum["papers"]} == {f"{BOOK}:8", f"{BOOK}:10"}
    lot = sp.parcel(con, FAR)
    assert lot is not None
    (d,) = lot["papers"]
    assert (d["restricted"], d["parties"], d["doc_type_raw"]) == (True, [], "CHILD SUPPORT LIEN")
    assert "IVY" not in _ok(site, f"/parcel?id={FAR}")


def test_a_paper_stored_twice_with_two_of_the_name_on_it(con: duckdb.DuckDBPyConnection) -> None:
    (n,) = sp.find(con, "Testowner Jay Kit")["names"]
    assert (n["debts"], n["papers"]) == (1, 1)
    p = sp.person(con, n["name_key"])
    assert p is not None
    assert (len(p["papers"]), p["counts"]) == (1, {"owes": 1})
    lot = sp.parcel(con, KIT)
    assert lot is not None
    # III is printed on no side and is not the owner; SR owes and is
    (d,) = lot["same_name"]["rows"]
    assert (d["grade"], d["sided"]) == ("C", True)


def test_an_owner_whose_name_is_not_looked_up_is_said_so(site: web.Site) -> None:
    body = _ok(site, f"/parcel?id={ONE}")
    assert "Not looked up, because the name is one word" in body
    assert "No recorded paper held here prints this parcel number." in body


def test_each_kind_of_paper_is_counted_before_it_is_cut(
    site: web.Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sp, "MAX_PAPERS", 1)
    body = _ok(site, "/name?key=ALDER+JOAN+TESTOWNER")
    assert "Debts and court orders recorded against this name (2, the newest 1 shown)" in body
    assert "Read from the papers and cases shown above only." in body
    here = _ok(site, "/name?key=ALDER+JOAN+TESTOWNER&county=54107")
    assert "Only Wood County, WV is shown here" in here


def test_a_listed_person_is_withheld_from_joint_records_and_care_of_lines(
    con: duckdb.DuckDBPyConnection, site: web.Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    keys = frozenset({"ANN NUT TESTOWNER", "A HELPER"})
    monkeypatch.setattr("equity.search.suppression_keys", lambda folder=None: keys)
    assert "NUT ANN" not in _ok(site, f"/parcel?id={ONE}")
    assert "NUT ANN" not in _ok(site, "/search?q=Testowner+Nut+Ann").split("<h2>", 1)[-1]
    body = _ok(site, f"/parcel?id={SAME}")
    assert "HELPER" not in body
    assert "31 CEDAR TEST ST" in body


def test_a_restricted_source_shows_no_owner(
    con: duckdb.DuckDBPyConnection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sp, "restricted_sources", lambda: frozenset({ROLL}))
    lot = sp.parcel(con, LOT)
    assert lot is not None
    assert {o["raw_name"] for o in lot["owners"]} == {sp.CLOSED}
    assert lot["same_name"]["total"] == 0


def test_a_town_is_not_a_shared_address(con: duckdb.DuckDBPyConnection) -> None:
    p = sp.person(con, "GUM IDA TESTOWNER")
    assert p is not None
    assert p["linked"]["address"]["total"] == 0
    assert p["addresses"] == ["TESTVILLE, WV 26199"]


def test_an_address_that_is_really_a_name_is_tried_as_one(con: duckdb.DuckDBPyConnection) -> None:
    got = sp.find(con, "84 Testowner Lumber")
    assert [n["raw_name"] for n in got["names"]] == [f"{T} 84 LUMBER"]
    assert (got["kind"], got["notes"]) == (
        "name",
        ["No address matches. This is what fits it as a name."],
    )
    assert sp.find(con, "99 ALDER JOAN", how="address")["names"] == []


def test_more_names_than_shown_are_counted(con: duckdb.DuckDBPyConnection) -> None:
    got = sp.people(con, "Testowner Alder", limit=1)
    assert len(got["names"]) == 1
    assert got["more"] == 2


def test_a_name_page_sorts_papers_by_the_side_the_name_is_on(
    con: duckdb.DuckDBPyConnection,
) -> None:
    p = sp.person(con, "ALDER JOAN TESTOWNER")
    assert p is not None
    side = {d["instrument_uid"]: d["group"] for d in p["papers"]}
    assert side == {f"{BOOK}:1": "loan", f"{BOOK}:2": "owes", f"{BOOK}:3": "payoff",
                    f"{BOOK}:6": "payoff",
                    f"{BOOK}:4": "is_owed", f"{BOOK}:5": "deed", "tax1": "owes"}  # fmt: skip
    assert sum(p["counts"].values()) == 7
    assert [d["instrument_uid"] for d in p["papers"] if d["released"]] == [f"{BOOK}:1"]
    assert [d["parcels"] for d in p["papers"] if d["instrument_uid"] == "tax1"] == [[LOT]]
    link = {k: [r["raw_name"] for r in v["rows"]] for k, v in p["linked"].items()}
    assert f"{T} ALDER PETE" in link["owner"]
    assert link["address"] == [f"{T} ALDER PETE"]
    assert f"{T} BIRCH WILMA" in link["paper"]
    assert f"{T} BIG BANK" not in link["paper"]  # a lender is on everybody's papers
    assert sp.person(con, "NOBODY TESTOWNER") is None


def test_a_debt_side_the_county_does_not_print_is_never_called_owed() -> None:
    assert sp.group_of("JUDGMENT_LIEN", ["other"]) == "unsided"
    assert sp.group_of("PLAT", ["other"]) == "other"
    assert sp.group_of("DEED_OF_TRUST", ["lender"]) == "lent"
    assert sp.group_of("DEED_OF_TRUST", ["borrower", "lender"]) == "loan"


def test_a_parcel_keeps_what_prints_it_apart_from_what_shares_a_name(
    con: duckdb.DuckDBPyConnection,
) -> None:
    p = sp.parcel(con, LOT)
    assert p is not None
    assert [d["instrument_uid"] for d in p["papers"]] == ["tax1"]
    assert [t["status_raw"] for t in p["tax_lists"]] == ["Redeemed"]
    s = p["same_name"]
    # newest first; the tax already on the parcel, the debt owed TO her and the releases are out
    assert [(d["instrument_uid"], d["grade"], d["released"]) for d in s["rows"]] == [
        (f"{BOOK}:2", "C", False), (f"{BOOK}:1", "C", True)]  # fmt: skip
    assert (s["total"], s["payoffs"]) == (2, 1)
    assert sp.parcel(con, "54107-none") is None


def test_a_suppressed_name_is_not_shown(
    con: duckdb.DuckDBPyConnection, site: web.Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    keys = frozenset({"ALDER JOAN TESTOWNER"})
    monkeypatch.setattr("equity.search.suppression_keys", lambda folder=None: keys)
    got = sp.find(con, "Testowner Alder Joan")
    assert f"{T} ALDER JOAN" not in [n["raw_name"] for n in got["names"]]
    assert got["kept_back"] == 1
    assert sp.person(con, "ALDER JOAN TESTOWNER") == {"withheld": True}
    assert "Name withheld" in _ok(site, "/name?key=ALDER+JOAN+TESTOWNER")
    assert "Nothing found" not in _ok(site, "/search?q=Testowner+Alder+Joan&county=54105")
    lot = sp.parcel(con, LOT)
    assert lot is not None
    assert ([o["raw_name"] for o in lot["owners"]], lot["kept_back"]) == ([f"{T} ALDER PETE"], 1)
    for target in (f"/parcel?id={LOT}", f"/search?q={LOT}", "/search?q=PO+Box+77",
                   "/search?q=12+alpha+test+st", "/name?key=BIRCH+TESTOWNER+WILMA"):  # fmt: skip
        body = _ok(site, target)
        assert "ALDER JOAN" not in body.replace("ALDER JOANNE", "")
        assert "do-not-show" in body


def test_coverage_says_what_is_held_and_what_is_not(con: duckdb.DuckDBPyConnection) -> None:
    c = sp.coverage(con, {ROLL: {"first": "2026-11-25", "last": "2026-11-27"}})
    by = {x["fips"]: x for x in c["counties"]}
    assert len(by) == 55
    wood, other, bare = by["54107"], by["54105"], by["54001"]
    assert (wood["properties"], wood["papers"], wood["on_parcel"], wood["lists"]) == (2, 13, 1, 3)
    assert wood["lost"] == 1  # the plat prints no name and no parcel
    assert (wood["addressed"], other["addressed"]) == (2, 1)
    assert (str(wood["first"]), str(wood["last"])) == ("2019-02-03", "2024-07-09")
    assert (wood["oldest_read"], wood["newest_read"]) == ("2026-11-25", "2026-11-27")
    assert wood["sources"] == sorted([ROLL, BOOK, TAX, COURT])
    assert (other["properties"], other["papers"]) == (4, 0)
    assert (bare["properties"], bare["papers"], bare["oldest_read"]) == (0, 0, None)
    assert c["missing"] == ["business registrations", "bankruptcies"]


def test_a_paper_is_called_what_its_county_calls_it() -> None:
    d = {"doc_type_raw": "JUDGMENT <LIEN>", "doc_type": "COURT_ORDER", "released": True}
    said = web.paper_name(d)
    assert said.startswith("JUDGMENT &lt;LIEN&gt;<br><span class=tag>paid off</span>")
    assert "filed here as court order" in said
    assert web.paper_name({**d, "doc_type_raw": "Court order", "released": False}) == "Court order"


def test_january_first_is_shown_as_its_year() -> None:
    from datetime import date

    assert sp.printed_date(date(2026, 1, 1)) == "2026"
    assert sp.printed_date(date(2026, 1, 2)) == "2026-01-02"
    assert sp.printed_date(None) == "no date"


# -- the pages ---------------------------------------------------------------------------------


def _ok(site: web.Site, target: str) -> str:
    status, body = site.answer(target)
    assert status == 200, target
    return body


def test_pages_say_what_the_data_can_bear(site: web.Site) -> None:
    home = _ok(site, "/")
    assert "2 of 55" in home
    assert "between 2026-11-25 and 2026-11-27" in home
    assert "never proves there is nothing" in home
    assert "3 of 6 properties are held without their street address" in home
    assert "1 papers are held with no name and no parcel number" in home
    assert "none held" in _ok(site, "/coverage")
    lot = _ok(site, f"/parcel?id={LOT}")
    assert "$101,000 appraised, 2026" in lot
    assert "a lead, not proof" in lot
    assert "PO BOX 77, TESTVILLE, WV 26199" in lot
    assert "No recorded papers are held for Wetzel" not in lot
    far = _ok(site, f"/parcel?id={FAR}")
    assert "its own mortgages and liens cannot show here" in far
    assert "$5,000 assessed, 2026" in _ok(site, f"/parcel?id={LOT2}")
    who = _ok(site, "/name?key=ALDER+JOAN+TESTOWNER")
    assert who.count("paid off") == 1
    assert "not proof of one person" in who
    assert "$50,000" in who
    assert "$7,000 price" in who
    assert "Nothing found" in _ok(site, "/search?q=ZZQXV")
    assert "Names recorded at this address" in _ok(site, "/search?q=PO+Box+77")
    assert site.answer("/nope")[0] == site.answer("/name?key=NOBODY")[0] == 404
    assert site.answer("/parcel?id=54107-none")[0] == 404


def test_a_court_judgment_is_under_the_name_that_owes_it(
    con: duckdb.DuckDBPyConnection, site: web.Site
) -> None:
    p = sp.person(con, f"LARCH MO {T}")
    assert p is not None
    got = {(d["group"], d["judgment_uid"], d["ended"]) for d in p["court"]}
    assert got == {("against", "j1", "satisfied"), ("against", "j2", None), ("other", "j3", None),
                   ("case", None, None), ("won", "j6", None)}  # fmt: skip
    assert p["court_counts"] == {"against": 2, "other": 1, "case": 1, "won": 1}
    # the court prints who owes j3, and it is the other debtor of the case
    sue = sp.person(con, f"MAPLE SUE {T}")
    assert sue is not None and [d["group"] for d in sue["court"]] == ["against"]
    # both debtors of a case are linked; the bank that sued is not
    assert {x["raw_name"] for x in p["linked"]["paper"]["rows"]} == {
        f"{T} MAPLE SUE", f"{T} CEDAR AL"}  # fmt: skip
    t = sp.tally(con, [f"LARCH MO {T}", f"MAPLE SUE {T}"])
    assert [(x["judged"], x["ended"]) for x in t.values()] == [(2, 1), (1, 0)]
    html = _ok(site, f"/name?key=LARCH+MO+{T}")
    for said in ("Court judgments against this name (2)", "satisfied, 2025-09-09", "$1,500.25",
                 "plus $90 costs", "54-CC-1", "Decided", "none printed", "another party owes (1)",
                 "no judgment held",
                 "Court judgments this name won (1)", "One with no mark may be paid"):  # fmt: skip
        assert said in html
    found = _ok(site, "/search?q=larch+mo")
    assert "Court judgments against" in found and "1 satisfied or vacated" in found


def test_a_judgment_under_an_owners_name_shows_on_the_property(
    con: duckdb.DuckDBPyConnection, site: web.Site
) -> None:
    lot = sp.parcel(con, FAR)
    assert lot is not None
    got = {d["instrument_uid"]: d for d in lot["same_name"]["rows"] if d["source_id"] == COURT}
    assert set(got) == {"j5", "j6"} and all(d["sided"] and d["grade"] == "C" for d in got.values())
    html = _ok(site, f"/parcel?id={FAR}")
    assert "Court judgment" in html and "<span class=tag>vacated</span>" in html


def test_a_support_case_finds_nobody(con: duckdb.DuckDBPyConnection, site: web.Site) -> None:
    assert sp.person(con, f"PINE ROB {T}") is None
    assert "Nothing found" in _ok(site, "/search?q=pine+rob")


SILENT = "wv.statewide.silent_judgments"


@pytest.fixture(scope="module")
def silent(tmp_path_factory: pytest.TempPathFactory) -> Iterator[duckdb.DuckDBPyConnection]:
    """A court that gives a state and no county, and in most cases not who owes."""
    root = tmp_path_factory.mktemp("silent")
    write_sources(root / "lake", {SILENT: {
        # c1: an eviction. c2: a garnishee, no list. c3: satisfied, then revived. c4: stored twice
        # with two amounts. c5: child support, the debtor named only as owing it. c6: medical.
        # c7: the court's list has the name under another record. j8: its case is not stored.
        "party": [_who(f"s{n}", name, "54") for n, name in enumerate(
            ("ASH IVY", "BIG LANDLORD", "BEN OAK", "FIR GUS", "DOT ELM", "PAT YEW", "BOX KAY",
             "IVY JO", "IVY JO", "LEE TEAK"))],
        "court_case": [_case(1, "eviction"), _case(2), _case(3), _case(4), _case(4, status="Open"),
                       _case(5, "domestic relations support"), _case(6, "medical debt"), _case(7)],
        "case_party": [_party(1, "s0", "defendant"), _party(1, "s1", "plaintiff"),
                       _party(2, "s2", "garnishee"), _party(3, "s3"), _party(4, "s4"),
                       _party(4, "s1", "creditor"), _party(6, "s6"), _party(7, "s7", "defendant")],
        "judgment": [_won(1, "j1", "2024-01-02", judgment_type="other"),
                     _won(2, "j2", "2024-01-02"),
                     _won(3, "j3", "2024-01-02", 300), _won(4, "j4", "2024-01-02", 400, costs=4),
                     _won(4, "j4", "2024-01-02", 450), _won(5, "j5", "2024-01-02", 500),
                     _won(6, "j6", "2024-01-02", 600), _won(7, "j7", "2024-01-02", 700),
                     _won(8, "j8", "2024-01-02", 800)],
        "judgment_event": [{"judgment_uid": "j3", "event": "satisfied", "event_date": "2024-02-02"},
                           {"judgment_uid": "j3", "event": "revived", "event_date": "2025-02-02"}],
        "judgment_obligor": [{"judgment_uid": "j5", "party_id": "s5", "role": "debtor"},
                             {"judgment_uid": "j7", "party_id": "s8", "role": "debtor"},
                             {"judgment_uid": "j8", "party_id": "s9", "role": "debtor"}],
    }})  # fmt: skip
    con = _index(root / "lake", root / "s.duckdb")
    sp.ready(con)
    yield con
    con.close()


@pytest.mark.parametrize(("name", "group", "owes", "unsaid"), [
    ("ASH IVY", "unsaid", 0, 1),  # a defendant, and the court does not say who owes
    ("BIG LANDLORD", "unsaid", 0, 1), ("BEN OAK", "unsaid", 0, 1), ("FIR GUS", "against", 1, 0),
    ("DOT ELM", "against", 1, 0), ("IVY JO", "against", 1, 0), ("LEE TEAK", "against", 1, 0),
])  # fmt: skip
def test_every_page_agrees_on_who_owes(
    silent: duckdb.DuckDBPyConnection, name: str, group: str, owes: int, unsaid: int
) -> None:
    key = f"{name} {T}"
    p = sp.person(silent, key)
    assert p is not None and group in {d["group"] for d in p["court"]}
    t = sp.tally(silent, [key])[key]
    assert (p["court_counts"].get("against", 0), p["court_counts"].get("unsaid", 0)) == (
        owes,
        unsaid,
    )
    assert (t["judged"], t["unsaid"], t["ended"]) == (owes, unsaid, 0)
    assert len({d["instrument_uid"] for d in sp._judged_names(silent, [key])}) == owes


def test_a_judgment_stored_twice_is_one_with_both_amounts(
    silent: duckdb.DuckDBPyConnection,
) -> None:
    p = sp.person(silent, f"DOT ELM {T}")
    assert p is not None
    (d,) = p["court"]
    said = web.sum_of(d)
    assert (
        "$400" in said and "$450" in said and "plus $4 costs" in said and "more than once" in said
    )
    (h,) = sp._judged_names(silent, [f"DOT ELM {T}"])
    assert web.amount_of(h) == "$400 or $450"


def test_a_case_with_two_numbers_shows_both(silent: duckdb.DuckDBPyConnection) -> None:
    """A sheriff's writ can list two court numbers."""
    p = sp.person(silent, f"DOT ELM {T}")
    assert p is not None
    (d,) = p["court"]
    silent.execute("""INSERT INTO cases SELECT * REPLACE ('SECOND-77' AS case_number) FROM cases
        WHERE source_id = ? AND case_uid = ?""", [d["source_id"], d["case_uid"]])  # fmt: skip
    again = sp.person(silent, f"DOT ELM {T}")
    assert again is not None and len(again["court"]) == 1
    said = web.case_name(again["court"][0])
    assert d["case_number"] and d["case_number"] in said and "SECOND-77" in said


@pytest.mark.parametrize("name", ["PAT YEW", "BOX KAY"])
def test_a_private_case_finds_nobody_even_by_its_list_of_debtors(
    silent: duckdb.DuckDBPyConnection, name: str
) -> None:
    assert sp.person(silent, f"{name} {T}") is None
    assert sp.find(silent, name)["parties"]["total"] == 0


@pytest.mark.parametrize(("kind", "nature", "private"), [
    ("Medical", None, True), ("COMPLAINT CONTRACT OTHER NURSING HOME PAYMENT", None, True),
    ("Domestic Relations Support", None, True), ("Juvenile Probation Judgment", None, True),
    ("civil", "FAM-CUSTODY", True), ("civil", "FAM-DIV/PFA", True), (None, "Medical", True),
    ("Domestic Violence: Short-Term", None, True), ("Stalking Protective Order", None, True),
    ("Termination of Parental Rights", None, True), ("Dependency", None, True),
    ("Medical debt (not malpractice)", None, True),
    ("Civil: Professional Liability", "Medical", False), ("civil", "MLP/M MEDICAL", False),
    ("PROFESSIONAL LIABILITY - MEDICAL", None, False), ("Medical Malpractice", None, False),
    ("Medical Device Product Liability", None, False), ("Technical Support Contract", None, False),
    ("Praecipe for Satisfaction and/or Termination", None, False), (None, None, False),
    ("Domesticated Judgment", None, False), ("Domestic Judgment", None, False),
    ("Municipal Lien", None, False), ("Consumer Protection", None, False),
    ("Debt Collection: Credit Card", "Contract: Employment Dispute", False),
])  # fmt: skip
def test_which_kinds_of_case_are_private(
    kind: str | None, nature: str | None, private: bool
) -> None:
    assert sp.private_suit(kind, nature) is private


def test_courts_that_name_no_county_are_still_counted(silent: duckdb.DuckDBPyConnection) -> None:
    cover = sp.coverage(silent, {})
    assert cover["unplaced"] == 8 and not any(c["judgments"] for c in cover["counties"])
    page = web.Site(silent, web.Page(cover))
    assert "8 court judgments are held whose court does not give a county" in _ok(page, "/")
    found = _ok(page, "/search?q=ash+ivy")
    assert "Court judgments against" in found and "court does not say who owes" in found
    assert "do not say who owes (1)" in _ok(page, f"/name?key=ASH+IVY+{T}")


def test_a_zero_says_which_courts_were_looked_in(
    con: duckdb.DuckDBPyConnection, site: web.Site
) -> None:
    assert "held for 2 of 55 counties only" in _ok(site, f"/parcel?id={LOT}")
    cover = sp.coverage(con, {})
    some = [c | {"judgments": c["judgments"] * (c["fips"] != "54107")} for c in cover["counties"]]
    lot = _ok(web.Site(con, web.Page(cover | {"counties": some})), f"/parcel?id={LOT}")
    assert "No court judgments are held for Wood County" in lot
    bare = cover | {"counties": [c | {"judgments": 0} for c in cover["counties"]]}
    lot = _ok(web.Site(con, web.Page(bare)), f"/parcel?id={LOT}")
    assert "Debts and mortgages under an owner's name" in lot
    assert "No court judgments are in this file" in lot
    assert "with no judgments" in web.Page(bare).home()


def test_a_file_of_two_states_names_each_countys_state(con: duckdb.DuckDBPyConnection) -> None:
    cover = sp.coverage(con, {})
    first = cover["counties"][0]
    two = cover | {
        "states": ["OH", "WV"],
        "counties": [first | {"fips": "39001", "state": "OH"}, *cover["counties"]],
    }
    page = web.Page(two)
    assert page.county(two["counties"][0]).endswith(", OH")
    assert page.listed(two["counties"]) == "OH 1 of 1, WV 55 of 55"
    assert page.listed(two["counties"][:2]).count("; ") == 1
    assert "Search OH, WV property" in page.home()


def test_a_long_list_is_cut_and_says_so(site: web.Site, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sp, "MAX_ON_LOT", 0)
    assert "Recorded on this property (1, the newest 0 shown)" in _ok(site, f"/parcel?id={LOT}")
    who = f"/name?key=ALDER+JOAN+{T}"
    assert "properties only" not in _ok(site, who)
    monkeypatch.setattr(sp, "MAX_TIED", 1)
    assert "Read from the first 1 properties only." in _ok(site, who)


def test_a_cut_that_found_nobody_is_said(site: web.Site, monkeypatch: pytest.MonkeyPatch) -> None:
    who = f"/name?key=ALDER+JOAN+{T}"
    monkeypatch.setattr(sp, "MAX_TIED", 0)
    assert "Read from the first 0 properties only. None found there." in _ok(site, who)


@pytest.fixture
def odd(db: Path, tmp_path: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    """The same file where the book's names carry only the state, and a second county list prints
    two values, one for a property that no roll lists."""
    path = Path(shutil.copy(db, tmp_path / "odd.duckdb"))
    c = connect(path)
    c.execute("UPDATE names SET jurisdiction = '54' WHERE source_id = ?", [BOOK])
    c.execute("""INSERT INTO parcel_values (source_id, parcel_uid, tax_year, appraised_total)
                 VALUES ('wv.wood.values', '54107-77', 2026, 900),
                        ('wv.wood.values', ?, 2030, 950)""", [LOT])  # fmt: skip
    yield c
    c.close()


def test_papers_that_give_no_county_are_counted_and_said(odd: duckdb.DuckDBPyConnection) -> None:
    c = sp.coverage(odd, {})
    tied = next(x for x in c["counties"] if x["fips"] == "54105")
    # the one that prints a parcel is in its county; the plat with neither is still told of
    assert (tied["papers"], tied["on_parcel"], tied["lost"]) == (1, 1, 0)
    assert (c["nowhere"]["papers"], c["nowhere"]["lost"]) == (12, 1)
    home = web.Page(c).home()
    assert "12 papers and listed sales give no county" in home
    assert "1 papers are held with no name and no parcel number" in home


def test_a_paper_the_index_itself_hides_finds_nobody(odd: duckdb.DuckDBPyConnection) -> None:
    """equity.restricted_docs also hides what no printed type tells: a release of such a lien."""
    plat = odd.execute(
        """SELECT source_id, instrument_uid FROM instruments WHERE source_id = ?
        AND instrument_uid NOT IN (SELECT instrument_uid FROM instrument_parties)
        AND instrument_uid NOT IN (SELECT instrument_uid FROM instrument_parcels)""",
        [BOOK],
    )
    odd.execute("INSERT INTO restricted_documents VALUES (?, ?)", plat.fetchone())
    odd.execute("""INSERT INTO restricted_documents SELECT source_id, instrument_uid
        FROM instrument_parties JOIN names USING (source_id, party_id)
        WHERE source_id = ? AND name_key = ?""", [BOOK, f"BIRCH {T} WILMA"])  # fmt: skip
    site = web.Site(odd, web.Page(sp.coverage(odd, {})))
    assert site.page.cover["nowhere"]["lost"] == 0  # not one that no search finds: one kept back
    who = sp.person(odd, f"BIRCH {T} WILMA")
    assert who is None or not [d for d in who["papers"] if d["source_id"] == BOOK]


def test_papers_numbered_another_way_than_the_roll_are_told(
    odd: duckdb.DuckDBPyConnection,
) -> None:
    """Dauphin County, Pennsylvania prints a longer number on its papers than on its roll."""
    said = "recorded papers are not on its property roll"
    site = web.Site(odd, web.Page(sp.coverage(odd, {})))
    assert said not in _ok(site, f"/parcel?id={FAR}")  # its one paper's number is on the roll
    odd.execute("INSERT INTO instrument_parcels (source_id, instrument_uid, parcel_uid) "
                "VALUES (?, ?, ?)", [BOOK, f"{BOOK}:2", f"{FAR}-000-0000"])  # fmt: skip
    site = web.Site(odd, web.Page(sp.coverage(odd, {})))
    page = _ok(site, f"/parcel?id={FAR}")
    assert "1 of the 2 parcel numbers" in page and said in page
    assert "1 of the 2 numbers they print are not on the roll" in _ok(site, "/coverage")
    odd.execute("DELETE FROM instrument_parcels WHERE parcel_uid = ?", [FAR])
    site = web.Site(odd, web.Page(sp.coverage(odd, {})))
    assert "All of the 1 parcel numbers" in _ok(site, f"/parcel?id={FAR}")
    assert said not in _ok(site, f"/parcel?id={LOT}")  # another county


def test_a_value_no_roll_lists_is_found_and_its_source_named(
    odd: duckdb.DuckDBPyConnection,
) -> None:
    site = web.Site(odd, web.Page(sp.coverage(odd, {})))
    for target in ("/parcel?id=54107-77", "/search?q=54107-77"):
        assert "$900 appraised, 2026" in _ok(site, target)
    page = _ok(site, "/parcel?id=54107-77")
    assert "not on the property roll held here, so its owner is not known" in page
    assert "Value from wv.wood.values." in page
    assert "Value from wv.wood.values." in _ok(site, f"/parcel?id={LOT}")
    wood = next(x for x in site.page.cover["counties"] if x["fips"] == "54107")
    assert "wv.wood.values" in wood["sources"]


def test_the_kinds_never_shown_by_name_are_told_to_everyone(site: web.Site) -> None:
    for target in ("/", "/search?q=zzz+nobody", f"/name?key=ALDER+JOAN+{T}"):
        assert "held and never shown under a name" in _ok(site, target)


def test_a_date_after_today_is_said_to_be_one() -> None:
    assert "a slip in the source" in sp.printed_date(date(5022, 5, 9))
    assert sp.printed_date(date(2026, 5, 9)) == "2026-05-09"


def test_linked_names_say_when_the_cases_were_cut(
    site: web.Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sp, "MAX_PAPERS", 1)
    assert "cases shown above only" in _ok(site, f"/name?key=LARCH+MO+{T}")


def test_two_rolls_of_one_parcel_are_not_pieced_together() -> None:
    con = duckdb.connect()
    con.execute("""CREATE TABLE parcels AS FROM (VALUES ('in.state.parcels', '18057-1', 'a1'),
        ('in.county.parcels', '18057-1', 'a2'), ('in.county.parcels', '18057-2', NULL),
        ('in.state.parcels', '18057-3', 'a3'), ('in.county.parcels', '18057-3', 'a4'),
        ('in.state.parcels', '18057-3', 'a5'))
        t(source_id, parcel_uid, situs_address_id)""")
    con.execute("""CREATE TABLE addresses AS FROM (VALUES ('a1', '5 ALPHA TEST ST', NULL, NULL),
        ('a2', '7 BETA TEST ST', 'TESTVILLE', '46000'), ('a3', '0 CEDAR TEST ST', 'TESTVILLE',
        '46000'), ('a4', '8 CEDAR TEST ST', NULL, NULL), ('a5', '0 DOGWOOD TEST ST', 'TESTVILLE',
        '46000')) t(address_id, line1, city, zip5)""")
    con.execute("""CREATE TABLE parcel_values AS FROM (VALUES
        ('in.state.parcels', '18057-1', 2025, 100.0, 100.0),
        ('in.county.parcels', '18057-1', 2026, NULL, NULL),
        ('in.county.assessments', '18057-3', 2026, 70.0, 60.0),
        ('in.another.assessments', '18057-3', 2026, 71.0, 60.0),
        ('in.another.assessments', '18057-3', 2025, 50.0, 50.0),
        ('in.county.parcels', '18057-2', 2025, 90.0, 80.0),
        ('in.county.parcels', '18057-2', 2026, NULL, 85.0))
        t(source_id, parcel_uid, tax_year, appraised_total, assessed_value)""")
    con.execute("CREATE TABLE owners (source_id TEXT, party_id TEXT, parcel_uid TEXT, "
                "observed_on DATE)")  # fmt: skip
    con.execute("CREATE TABLE names (source_id TEXT, party_id TEXT, raw_name TEXT, "
                "name_key TEXT, name_flag TEXT, address_id TEXT)")  # fmt: skip
    one, two, six = sp.brief(con, ["18057-1", "18057-2", "18057-3"], sp.Hidden())
    assert six["line1"] == "8 CEDAR TEST ST"  # 0 is no house number
    # from the county's own list of values; two lists that disagree on a year are both shown
    assert web.value_of(six) == "$70 appraised, 2026 (another list says $71)"
    assert (one["line1"], one["city"], one["zip5"]) == ("7 BETA TEST ST", "TESTVILLE", "46000")
    assert web.value_of(one) == "$100 appraised, 2025"  # the 2026 roll prints no value
    assert web.value_of(two) == "$85 assessed, 2026" and two["line1"] is None


def test_courts_held_are_counted_by_county(con: duckdb.DuckDBPyConnection, site: web.Site) -> None:
    held = {c["fips"]: c["judgments"] for c in sp.coverage(con, {})["counties"] if c["judgments"]}
    assert sum(held.values()) == 6 and set(held) == {"54105", "54107"}
    assert "Court judgments are held for 2 of 55 counties: " in _ok(site, "/")


def test_a_record_is_text_never_markup(site: web.Site) -> None:
    for target in (f"/parcel?id={LOT}", f"/parcel?id={LOT2}", "/search?q=%3Cscript%3Ealert",
                   "/search?q=%22%3E%3Cimg+src%3Dx%3E", "/search?q=14+alpha+test+st"):  # fmt: skip
        body = _ok(site, target)
        assert "<script" not in body
        assert "<img" not in body
        assert "<b>1</b>" not in body


class Wire:
    """A connection without a socket (tests may open none): the request in, the answer out."""

    def __init__(self, request: str) -> None:
        self.request, self.sent = request.encode(), b""

    def makefile(self, _mode: str, _size: int = -1) -> io.BytesIO:
        return io.BytesIO(self.request)

    def sendall(self, data: bytes) -> None:
        self.sent += bytes(data)

    def getsockname(self) -> tuple[str, int]:
        return web.HOST, 8765


def _get(site: web.Site, path: str, host: str = "127.0.0.1:8765") -> tuple[int, str, str]:
    wire = Wire(f"GET {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n")
    web.handler(site)(wire, (web.HOST, 5), None)  # type: ignore[arg-type]
    head, _, body = wire.sent.decode().partition("\r\n\r\n")
    return int(head.split()[1]), body, head


def test_only_this_machine_is_answered(site: web.Site, capsys: pytest.CaptureFixture[str]) -> None:
    assert web.HOST == "127.0.0.1"
    status, body, heads = _get(site, "/search?q=alder+joan+testowner")
    assert status == 200
    assert f"{T} ALDER JOAN" in body
    assert "Cache-Control: no-store" in heads
    assert "default-src 'none'" in heads
    status, body, _ = _get(site, "/search?q=alder", host="evil.example:8765")
    assert status == 403
    assert "ALDER" not in body
    assert _get(site, "/", host="localhost:8765")[0] == 200
    assert "alder" not in "".join(capsys.readouterr()).lower()  # no log of what was asked


def test_a_browser_that_leaves_and_a_broken_address(site: web.Site) -> None:
    class Gone(Wire):
        def sendall(self, data: bytes) -> None:
            raise BrokenPipeError

    web.handler(site)(Gone("GET / HTTP/1.1\r\nHost: 127.0.0.1:8765\r\n\r\n"), (web.HOST, 5), None)  # type: ignore[arg-type]
    assert site.answer("http://[bad")[0] == 404
    assert site.answer("/name?key=")[0] == site.answer("/parcel?id=")[0] == 404
    assert "Nothing found" in _ok(site, "/search?q=%00%0a%27%25--")


def test_a_fault_is_called_a_fault(site: web.Site, monkeypatch: pytest.MonkeyPatch,
                                   capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    def boom(*_a: Any) -> None:
        raise RuntimeError("TESTOWNER SECRET")

    monkeypatch.setattr(sp, "find", boom)
    status, body, _ = _get(site, "/search?q=x")
    assert status == 500
    assert "not an answer" in body
    said = capsys.readouterr()
    assert "SECRET" not in body + said.out + said.err


def test_main_reads_the_dates_once_and_then_serves(
    db: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert web.main(["--db", str(db.with_name("none.duckdb"))]) == 2
    assert web.main(["--db", str(db), "--read-dates", "--lake", str(db.parent / "lake")]) == 0
    assert json.loads(web.dates_file(db).read_text()) == {
        ROLL: {"first": "2026-11-25", "last": "2026-11-27"}}  # fmt: skip

    asked: list[tuple[str, int]] = []

    class Server:
        server_address = (web.HOST, 8765)

        def __init__(self, at: tuple[str, int], _handler: Any) -> None:
            asked.append(at)

        def __enter__(self) -> Server:
            return self

        def __exit__(self, *_a: object) -> None: ...

        def serve_forever(self) -> None:
            raise KeyboardInterrupt

    monkeypatch.setattr(web, "ThreadingHTTPServer", Server)
    assert web.main(["--db", str(db), "--port", "9"]) == 0
    assert asked == [("127.0.0.1", 9)]
    assert "this machine only" in capsys.readouterr().out


SALES = "wv.testwood.sheriff_sales"


@pytest.fixture(scope="module")
def cited(tmp_path_factory: pytest.TempPathFactory) -> Iterator[duckdb.DuckDBPyConnection]:
    """A sheriff's list that prints an address and nobody's name. 12 Alpha stands in two towns of
    the county, and two properties share 14 Alpha."""
    root = tmp_path_factory.mktemp("cited")
    spot = {"raw_name": sp.CITED, "party_kind": "unknown", "jurisdiction": "54107"}
    places = [_at("s1", "12 ALPHA TEST ST") | {"zip5": None},  # same town, no ZIP
              _at("s2", "12 ALPHA TEST ST") | {"zip5": None, "city": "OTHERVILLE"},
              _at("s3", "14 ALPHA TEST ST") | {"city": "OTHERVILLE"},  # same ZIP, other town name
              _at("s4", "ALPHA TEST ST"), _at("s5", "12 ALPHA TEST ST")]  # fmt: skip
    write_sources(root / "lake", {
        ROLL: {
            "address": [_at("a1", "12 ALPHA TEST ST"), _at("a2", "14 ALPHA TEST ST"),
                        _at("a3", "ALPHA TEST ST")],
            "parcel": [{"parcel_uid": u, "jurisdiction": u[:5], "situs_address_id": a}
                       for u, a in ((LOT, "a1"), (LOT2, "a2"), (OFF, "a2"), (FAR, "a1"),
                                    (KIT, "a3"))],
        },
        SALES: {
            "address": places,
            "party": [{**spot, "party_id": f"p{n}", "address_id": f"s{n}"} for n in range(1, 6)],
            "instrument": [{"instrument_uid": f"{SALES}:{n}", "doc_type": "OTHER",
                            "recorded_on": f"2026-03-0{n}", "doc_type_raw": "SHERIFF SALE"}
                           for n in range(1, 6)],
            "instrument_party": [{"instrument_uid": f"{SALES}:{n}", "party_id": f"p{n}",
                                  "role": "other"} for n in range(1, 6)],
            # the fifth prints a parcel number too: it is on that property already
            "instrument_parcel": [{"instrument_uid": f"{SALES}:5", "parcel_uid": LOT2}],
        },
    })  # fmt: skip
    _index(root / "lake", root / "wv.duckdb").close()
    c = connect(root / "wv.duckdb", read_only=True)
    yield c
    c.close()


@pytest.mark.parametrize(("uid", "papers", "sharing"), [
    (LOT, [1], 1), (LOT2, [3], 2),
    (FAR, [], 1),  # the same address in another county
    (KIT, [], 0),  # no house number
])  # fmt: skip
def test_a_list_that_prints_only_the_address_is_on_the_property(
    cited: duckdb.DuckDBPyConnection, uid: str, papers: list[int], sharing: int
) -> None:
    got = sp.parcel(cited, uid)
    assert got is not None
    assert [d["instrument_uid"] for d in got["cited"]["rows"]] == [f"{SALES}:{n}" for n in papers]
    assert (got["cited"]["total"], got["cited"]["sharing"]) == (len(papers), sharing)


def test_an_address_only_list_is_told_as_a_lead(cited: duckdb.DuckDBPyConnection) -> None:
    site = web.Site(cited, web.Page(sp.coverage(cited, {})))
    one, two = _ok(site, f"/parcel?id={LOT}"), _ok(site, f"/parcel?id={LOT2}")
    assert "Printed with this street address (1)" in one
    assert "That is a lead, not proof." in one
    assert "2 properties held here have this address, so which one is meant is not known." in two
    found = _ok(site, "/search?q=12+Alpha+Test+St,+Testville")
    assert "Lists that print this address (2)" in found
    assert "SHERIFF SALE" in found
    assert sp.CITED not in found
    assert "Names recorded at this address" not in found
    here = sp.find(cited, "12 Alpha Test St", "address", "54107")
    assert (here["cited"]["total"], sp.find(cited, "12 Alpha Test St", "address", "54105")[
        "cited"]["total"]) == (3, 0)  # fmt: skip
