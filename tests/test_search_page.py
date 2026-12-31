"""The private search page (equity.search_page, equity.search_page_web) on a made-up West
Virginia: one county whose recorder is held, one whose is not."""

from __future__ import annotations

import io
import json
from collections.abc import Iterator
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
T = "TESTOWNER"
ROLL, BOOK, TAX = "wv.statewide.parcels", "wv.testwood.recorder_index", "wv.testwood.delinquent"


def _at(aid: str, line: str) -> dict[str, Any]:
    return {"address_id": aid, "line1": line, "city": "TESTVILLE", "state": "WV", "zip5": "26199"}


def _who(pid: str, name: str, fips: str = "54107", aid: str | None = None) -> dict[str, Any]:
    kind = "org" if name.endswith("BANK") else "person"
    return {"party_id": pid, "raw_name": f"{T} {name}", "jurisdiction": fips, "address_id": aid,
            "party_kind": kind}  # fmt: skip


def _doc(n: int, kind: str, on: str, **more: Any) -> dict[str, Any]:
    return {"instrument_uid": f"{BOOK}:{n}", "doc_type": kind, "recorded_on": on, **more}


SOURCES: dict[str, dict[str, list[dict[str, Any]]]] = {
    ROLL: {
        "address": [_at("a1", "12 ALPHA TEST ST"), _at("a2", "14 ALPHA TEST ST"),
                    _at("m1", "PO BOX 77"),
                    _at("g1", "9 E BIRCH TEST ST  TESTVILLE WV 26199 1234")],
        "parcel": [
            {"parcel_uid": LOT, "jurisdiction": "54107", "situs_address_id": "a1",
             "land_use_desc": "Residential <b>1</b> family", "parid_raw": LOT[6:]},
            {"parcel_uid": LOT2, "jurisdiction": "54107", "situs_address_id": "a2",
             "parid_raw": LOT2[6:]},
            {"parcel_uid": FAR, "jurisdiction": "54105"},
        ],
        "parcel_assessment": [
            {"parcel_uid": LOT, "tax_year": 2025, "appraised_total": 90000},
            {"parcel_uid": LOT, "tax_year": 2026, "appraised_total": 101000},
            {"parcel_uid": LOT2, "tax_year": 2026, "assessed_value": 5000},
        ],
        "party": [_who("o1", "ALDER JOAN", aid="m1"), _who("o2", "ALDER PETE", aid="m1"),
                  _who("o3", "ALDER JOAN", "54105"), _who("o4", "<script>alert(1)</script>"),
                  _who("o5", "CEDAR AL", "54105", "g1")],
        "owner_snapshot": [{"party_id": "o1", "parcel_uid": LOT},
                           {"party_id": "o2", "parcel_uid": LOT},
                           {"party_id": "o1", "parcel_uid": LOT2},
                           {"party_id": "o3", "parcel_uid": FAR},
                           {"party_id": "o5", "parcel_uid": FAR},
                           {"party_id": "o4", "parcel_uid": LOT2}],
    },
    BOOK: {
        "party": [_who("d1", "ALDER JOAN"), _who("c1", "BIG BANK"), _who("w1", "BIRCH WILMA"),
                  _who("d9", "ALDER JOANNE"), _who("l1", "84 LUMBER")],
        "instrument": [
            _doc(1, "DEED_OF_TRUST", "2021-03-02", principal_amount=50000),
            _doc(2, "JUDGMENT_LIEN", "2023-05-06"), _doc(3, "RELEASE", "2024-07-08"),
            _doc(4, "JUDGMENT_LIEN", "2020-01-01"),
            _doc(5, "DEED", "2019-02-03", consideration=7000),
            _doc(6, "RELEASE", "2024-07-09"),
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
            {"instrument_uid": f"{BOOK}:4", "party_id": "d9", "role": "debtor"},
            {"instrument_uid": f"{BOOK}:5", "party_id": "d1", "role": "grantor"},
            {"instrument_uid": f"{BOOK}:5", "party_id": "w1", "role": "grantee"},
        ],
    },
    TAX: {
        "party": [_who("t1", "ALDER JOAN", aid="m1")],
        "instrument": [{"instrument_uid": "tax1", "doc_type": "TAX_LIEN_STATE",
                        "recorded_on": "2026-01-01", "principal_amount": 412}],
        "instrument_party": [{"instrument_uid": "tax1", "party_id": "t1", "role": "debtor"}],
        "instrument_parcel": [{"instrument_uid": "tax1", "parcel_uid": LOT}],
        "tax_delinquency_snapshot": [{"parcel_uid": LOT, "certificate_no": "C1",
                                      "status_raw": "Redeemed", "times_listed": 2,
                                      "observed_on": "2026-12-01"}],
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
    ("12 E Alpha St", "address"), ("0101NOMP000000000001", "parcel"),
    ("PO Box 77", "address"), ("P.O. Box 77", "address"), ("TESTOWNER ALDER JOAN", "name"),
    ("3M", "name"), ("1st National Test Bank", "name"), ("12", "name"), ("", "name"),
])  # fmt: skip
def test_kind_of(q: str, kind: str) -> None:
    assert sp.kind_of(q) == kind


@pytest.mark.parametrize("q", [LOT, LOT[6:], "01-0200-0300-0400-000001", f"  {LOT.lower()} "])
def test_a_parcel_is_found_however_its_number_is_written(
    con: duckdb.DuckDBPyConnection, q: str
) -> None:
    assert [p["parcel_uid"] for p in sp.find(con, q)["parcels"]] == [LOT]


def test_a_part_of_a_parcel_number_is_not_completed(con: duckdb.DuckDBPyConnection) -> None:
    assert sp.find(con, LOT[:-1])["parcels"] == []


def test_an_address_gives_the_property_with_its_newest_value(
    con: duckdb.DuckDBPyConnection,
) -> None:
    (p,) = sp.find(con, "12 alpha test street, testville, WV 26199")["parcels"]
    assert (p["parcel_uid"], p["tax_year"], p["appraised_total"]) == (LOT, 2026, 101000)
    assert p["owners"] == [f"{T} ALDER JOAN", f"{T} ALDER PETE"]
    assert sp.find(con, "12 alpha test st", county="54105")["parcels"] == []
    at = sp.find(con, "PO Box 77")
    assert [p["parcel_uid"] for p in at["mailed"]] == [LOT, LOT2]  # mail goes there: not its place
    assert at["parcels"] == []
    assert sp.find(con, "PO Box 77", county="54105")["mailed"] == []
    assert {r["raw_name"] for r in at["parties"]} == {f"{T} ALDER JOAN", f"{T} ALDER PETE"}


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
    assert [p["raw_name"] for p in got["parties"]] == ([f"{T} CEDAR AL"] if found else [])
    assert [p["parcel_uid"] for p in got["mailed"]] == ([FAR] if found else [])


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
    assert top["counties"] == ["54105", "54107"]
    here = sp.find(con, "Joan Alder Testowner", county="54105")["names"][0]
    assert (here["properties"], here["debts"], here["counties"]) == (1, 0, ["54105"])


def test_an_address_that_is_really_a_name_is_tried_as_one(con: duckdb.DuckDBPyConnection) -> None:
    got = sp.find(con, "84 Testowner Lumber")
    assert [n["raw_name"] for n in got["names"]] == [f"{T} 84 LUMBER"]
    assert (got["kind"], got["notes"]) == ("name", ["No address matches. These are names like it."])
    assert sp.find(con, "99 ALDER JOAN", how="address")["names"] == []


def test_more_names_than_shown_are_counted(con: duckdb.DuckDBPyConnection) -> None:
    got = sp.people(con, "Testowner Alder", limit=1)
    assert len(got["names"]) == 1
    assert got["more"] >= 2


def test_a_name_page_sorts_papers_by_the_side_the_name_is_on(
    con: duckdb.DuckDBPyConnection,
) -> None:
    p = sp.person(con, "ALDER JOAN TESTOWNER")
    assert p is not None
    side = {d["instrument_uid"]: d["group"] for d in p["papers"]}
    assert side == {f"{BOOK}:1": "loan", f"{BOOK}:2": "owes", f"{BOOK}:3": "payoff",
                    f"{BOOK}:6": "payoff",
                    f"{BOOK}:4": "is_owed", f"{BOOK}:5": "deed", "tax1": "owes"}  # fmt: skip
    assert p["papers_total"] == 7
    assert [d["instrument_uid"] for d in p["papers"] if d["released"]] == [f"{BOOK}:1"]
    assert [d["parcels"] for d in p["papers"] if d["instrument_uid"] == "tax1"] == [[LOT]]
    link = {k: [r["raw_name"] for r in v] for k, v in p["linked"].items()}
    assert f"{T} ALDER PETE" in link["owner"]
    assert link["address"] == [f"{T} ALDER PETE"]
    assert f"{T} BIRCH WILMA" in link["paper"]
    assert f"{T} BIG BANK" not in link["paper"]  # a lender is on everybody's papers
    assert sp.person(con, "NOBODY TESTOWNER") is None


def test_a_debt_side_the_county_does_not_print_is_never_called_owed() -> None:
    assert sp.group_of("JUDGMENT_LIEN", ["other"]) == "debt_unknown_side"
    assert sp.group_of("PLAT", ["other"]) == "other"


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
    con: duckdb.DuckDBPyConnection, monkeypatch: pytest.MonkeyPatch
) -> None:
    keys = frozenset({"ALDER JOAN TESTOWNER"})
    monkeypatch.setattr("equity.search.suppression_keys", lambda folder=None: keys)
    got = sp.find(con, "Testowner Alder Joan")
    assert f"{T} ALDER JOAN" not in [n["raw_name"] for n in got["names"]]
    assert got["kept_back"] == 1
    assert sp.person(con, "ALDER JOAN TESTOWNER") is None


def test_coverage_says_what_is_held_and_what_is_not(con: duckdb.DuckDBPyConnection) -> None:
    c = sp.coverage(con, {ROLL: {"first": "2026-11-25", "last": "2026-11-27"}})
    by = {x["fips"]: x for x in c["counties"]}
    assert len(by) == 55
    wood, other, bare = by["54107"], by["54105"], by["54001"]
    assert (wood["properties"], wood["papers"], wood["on_parcel"], wood["lists"]) == (2, 6, 0, 1)
    assert (wood["addressed"], other["addressed"]) == (2, 0)
    assert (str(wood["first"]), str(wood["last"])) == ("2019-02-03", "2024-07-09")
    assert (wood["oldest_read"], wood["sources"]) == ("2026-11-27", sorted([ROLL, BOOK, TAX]))
    assert (other["properties"], other["papers"]) == (1, 0)
    assert (bare["properties"], bare["papers"], bare["oldest_read"]) == (0, 0, None)
    assert c["missing"] == ["court cases", "business registrations", "bankruptcies"]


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
    assert "between 2026-11-27 and 2026-11-27" in home
    assert "never proves there is nothing" in home
    assert "1 of 3 properties are held without their street address" in home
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
