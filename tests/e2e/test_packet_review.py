"""Ways a packet read as safer or bigger than its records (found by a reviewer trying to break
it): a mortgage missed on a shared court file or with no parcel printed, endings misread, a past
date that leaked later facts. Synthetic worlds only."""

from __future__ import annotations

import copy
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import claim_package as cp
from equity import collect, forensic, search, search_index, title_report
from equity import intake_court as ic
from equity.court_judgments import store_court_judgments
from tests.e2e.test_judgments import CIV, LIENS, WORLD, _index
from tests.e2e.test_shared_court_file import D1, D3, D5, ON, REF, _world
from tests.e2e.world import write_sources

EVENTS = ("CREATE OR REPLACE TABLE judgment_events (source_id VARCHAR, judgment_uid VARCHAR, "
          "event VARCHAR, event_date DATE, amount DECIMAL(14,2))")  # fmt: skip


@pytest.mark.parametrize(
    ("events", "cut", "want"),
    [
        ([("a", "satisfied", "2020-01-01")], None, {"partial_satisfied_on": date(2020, 1, 1)}),
        ([("a", "satisfied", "2020-01-01"), ("b", "vacated", "2021-01-01")], None,
         {"satisfied_on": date(2021, 1, 1)}),
        ([("a", "vacated", "2020-01-01"), ("b", "vacated", "2021-01-01")], None,
         {"vacated_on": date(2021, 1, 1)}),
        ([("a", "vacated", "2020-01-01"), ("b", "vacated", None)], None,
         {"ended_undated": "vacated"}),
        # paid, revived, paid again is paid; paid then revived is for a person to read
        ([("a", "satisfied", "2015-01-01"), ("a", "revived", "2016-01-01"),
          ("a", "satisfied", "2020-01-01"), ("b", "satisfied", "2019-01-01")], None,
         {"satisfied_on": date(2020, 1, 1)}),
        ([("a", "satisfied", "2015-01-01"), ("a", "revived", "2016-01-01")], None,
         {"ending_note": "the court shows it satisfied 2015-01-01 and revived 2016-01-01: read "
                         "the docket"}),
        # as of a date, later events are not known yet and an undated one may be later
        ([("a", "satisfied", "2020-01-01"), ("b", "satisfied", "2022-01-01")], date(2021, 1, 1),
         {"partial_satisfied_on": date(2020, 1, 1)}),
        ([("a", "satisfied", "2022-01-01")], date(2021, 1, 1), {}),
        ([("a", "satisfied", None)], date(2021, 1, 1),
         {"ending_note": "the court shows it satisfied with no date: read the docket"}),
    ],
)  # fmt: skip
def test_endings(events: list[tuple[str, str, str | None]], cut: date | None,
                 want: dict[str, Any]) -> None:  # fmt: skip
    con = duckdb.connect()
    con.execute(EVENTS)
    con.executemany("INSERT INTO judgment_events VALUES ('s', ?, ?, ?, NULL)", events)
    got = collect.endings(con, "s", ["a", "b"], cut)
    assert {k: v for k, v in got.items() if v is not None} == want


def test_one_debt_listed_twice_is_not_doubled() -> None:
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE judgment_ids AS SELECT * FROM (VALUES "
        "('s', 'c', 'a', DATE '2020-01-01', 500.0), ('s', 'c', 'b', DATE '2020-01-01', "
        "500.0), ('s', 'c', 'x', DATE '2020-01-01', 70.0), ('s', 'c', 'z', DATE "
        "'2020-01-01', 9.0)) t(source_id, case_uid, judgment_uid, entered_on, principal)"
    )
    con.execute(
        "CREATE TABLE judgment_obligors AS SELECT 's' AS source_id, * FROM (VALUES "
        "('a', 'd'), ('b', 'd'), ('x', 'd'), ('z', 'e')) t(judgment_uid, party_id)"
    )
    own = collect.own_judgments(con, "s", "c", "s:d")
    assert own is not None and own["amount"] == 570 and own["repeats"] == 1
    p = {"questions": {"1_owned": {"file": own}}}
    assert "($500.00, $70.00: added up, but one may replace another)" in str(cp._file_line(p))
    assert "1 of those 3 repeat an amount already counted" in str(cp._file_line(p))
    other = collect.own_judgments(con, "s", "c", "s:e")
    assert other is not None and other["repeats"] == 0


def test_the_sheet_reads_the_last_satisfaction() -> None:
    def read(events: list[tuple[str, date | None]]) -> tuple[dict[str, Any], list[str]]:
        out: dict[str, Any] = {}
        notes: list[str] = []
        ic._events(out, notes, [{"event": e, "event_date": d, "amount": None} for e, d in events])
        return out, notes

    paid, notes = read([("satisfied", date(2015, 1, 1)), ("revived", date(2016, 1, 1)),
                        ("satisfied", date(2020, 1, 1))])  # fmt: skip
    assert paid["satisfied"] and paid["satisfied_on"] == date(2020, 1, 1) and notes == []
    _, notes = read([("satisfied", None), ("renewed", date(2010, 1, 1))])
    assert "then" not in notes[0] and "and also renewed 2010-01-01" in notes[0]


def _court(tmp: Path, w: dict[str, Any], events: list[tuple[str, str, str]] | None) -> Any:
    write_sources(tmp / "lake", w)
    con = _index(tmp / "lake", tmp / "i.duckdb")
    if events is None:
        con.execute("DROP TABLE IF EXISTS judgment_events")
    else:
        con.execute(EVENTS)
        for uid, event, on in events:
            con.execute(f"INSERT INTO judgment_events VALUES ('{CIV}', ?, ?, ?, NULL)",
                        [uid, event, on])  # fmt: skip
    store_court_judgments(con)

    def packet(debtor: str | None, on: date = ON, ref: str = REF) -> dict[str, Any]:
        p = cp.package(con, ref, on, lake=tmp / "lake", cache=tmp / "none.json", debtor_ref=debtor)
        assert p is not None
        return p

    return packet


@pytest.fixture(scope="module")
def shared(tmp_path_factory: pytest.TempPathFactory) -> Any:
    w = _world()
    c = w[CIV]
    c["judgment_obligor"].append(  # d5 is on the larger of d1's two judgments only
        {"judgment_uid": "k5", "party_id": "d1", "role": "principal", "liability": "unknown"}
    )
    c["judgment_obligor"].append(
        {"judgment_uid": "k5", "party_id": "d5", "role": "guarantor", "liability": "unknown"}
    )
    c["judgment"].append({"judgment_uid": "k5", "case_uid": "c7", "entered_on": "2024-07-02",
                          "principal": 5000})  # fmt: skip
    c["judgment"].append({"judgment_uid": "k6", "case_uid": "c7", "entered_on": "2024-09-02",
                          "principal": 7000})  # fmt: skip
    return _court(tmp_path_factory.mktemp("s"), w, [("k1", "satisfied", "2025-02-01")])


def test_a_later_judgment_does_not_use_the_files_earlier_list_of_debts(shared: Any) -> None:
    p = shared(D3)  # entered a month after the file's first judgment
    money = p["questions"]["7_net"]["money"]
    assert money and all(m["equity_behind_lien"] is None and m["recoverable"] is None
                         and m["ahead_unknown"] for m in money)  # fmt: skip
    assert "nothing found ahead" not in cp.brief(p) and "behind the debts" not in cp.brief(p)


def test_a_co_debtor_on_part_says_how_much(shared: Any) -> None:
    p = shared(D1)
    f = p["questions"]["1_owned"]["file"]
    assert p["questions"]["1_owned"]["amount"] == 15000 and f["on_part"] == {D5: 5000}
    page = cp.brief(p)
    assert "(guarantor), on some of these judgments only: $5,000.00" in page
    assert "1 more in the file name nobody and could be this debtor" in page  # k6 prints no debtor


def test_a_past_date_holds_nothing_later(shared: Any) -> None:
    p = shared(D1, date(2024, 12, 31))
    beat = p["questions"]["4_what_defeats"]
    assert beat["satisfied_on"] is None and beat["partial_satisfied_on"] is None
    assert "Stops it now" not in cp.brief(p)
    assert str(shared(D1)["questions"]["4_what_defeats"]["partial_satisfied_on"]) == "2025-02-01"
    early = shared(D3, date(2024, 1, 1))
    assert "it was not in force yet" in early["freshness_warnings"][0]
    assert "it was not in force yet" in cp.brief(early)
    others = early["questions"]["8_alternatives"]["other_judgments_same_debtor_record"]
    assert all(o["recorded_on"] <= date(2024, 1, 1) for o in others)


def test_a_docket_satisfaction_of_a_shared_file_is_said_not_applied(tmp_path: Path) -> None:
    w = _world()
    w[CIV]["docket_entry"] = [*w[CIV].get("docket_entry", []),
        {"entry_no": 1, "case_uid": "c7", "entry_date": "2025-05-05",
         "text": "SATISFACTION OF JUDGMENT FILED"}]  # fmt: skip
    w[CIV]["judgment"][-3].pop("entered_on")  # k1: its own date is not given
    packet = _court(tmp_path, w, None)
    p = packet(D1)
    q = p["questions"]
    assert q["1_owned"]["dated"] is None  # never another debtor's date
    assert q["4_what_defeats"]["satisfied_on"] is None
    assert "it is not known whose judgment it is for" in q["7_net"]["payoff"]["reason"]
    assert "not known whose judgment" in cp.brief(p)
    assert cp.EVENTS_NOT_LOADED in cp.answers(p)["4_what_defeats"]["missing"]


@pytest.fixture(scope="module")
def liens(tmp_path_factory: pytest.TempPathFactory) -> tuple[Any, Path]:
    tmp = tmp_path_factory.mktemp("l")
    w = copy.deepcopy(WORLD)
    recorder = w[LIENS]
    recorder["instrument"] += [
        {
            "instrument_uid": "m9",
            "doc_type": "MORTGAGE",
            "recorded_on": "2020-05-01",
            "principal_amount": 40000,
        },
        {"instrument_uid": "r9", "doc_type": "RELEASE", "recorded_on": "2025-10-01"},
    ]
    recorder["instrument_parcel"].append({"instrument_uid": "m9", "parcel_uid": "39001-0001"})
    recorder["instrument_ref"].append({"from_uid": "r9", "to_uid": "m9", "ref_type": "releases"})
    write_sources(tmp / "lake", w)
    return _index(tmp / "lake", tmp / "i.duckdb"), tmp


def test_a_mortgage_that_names_no_parcel_stops_nothing_found_ahead(
    liens: tuple[Any, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    con, tmp = liens
    p = cp.package(con, f"{LIENS}:i1", ON, lake=tmp / "lake", cache=tmp / "none.json")
    assert p is not None and "possible_mortgages" not in p["questions"]["7_net"]
    uid = next(m["parcel_uid"] for m in p["questions"]["7_net"]["money"] if m["parcel_uid"])
    docs = [{"ref": f"{LIENS}:pm{i}", "recorded_on": d, "reasons": ["owner_name"]}
            for i, d in enumerate((date(2019, 1, 1), None, date(2025, 1, 1)))]  # fmt: skip
    monkeypatch.setattr(cp, "_possible_mortgages", lambda _c, uids: {uid: docs} if uids else {})
    p = cp.package(con, f"{LIENS}:i1", ON, lake=tmp / "lake", cache=tmp / "none.json")
    assert p is not None  # the one recorded after the judgment is behind it: left out
    assert p["questions"]["7_net"]["possible_mortgages"] == {uid: docs[:2]}
    page = cp.brief(p)
    assert "2 mortgages under the owner" in page and "nothing found ahead" not in page
    assert "behind the debts found ahead" not in page
    assert "2 mortgages that name no parcel could also be ahead" in cp.page(p)
    assert f"`{LIENS}:pm0`" in cp.markdown(p) and f"{LIENS}:pm0" in p["questions"]["5_evidence"]
    assert any("which name no parcel" in x for x in cp.answers(p)["7_net"]["missing"])


def test_a_past_date_lists_the_debts_open_then(liens: tuple[Any, Path]) -> None:
    con, tmp = liens
    on = {"lake": tmp / "lake", "cache": tmp / "none.json"}
    p = cp.package(con, f"{LIENS}:i1", date(2025, 9, 1), **on)
    after = cp.package(con, f"{LIENS}:i1", date(2025, 11, 1), **on)
    assert p is not None and after is not None
    page = cp.brief(p)  # m9 was open then and is released today: listed, and no figure is given
    assert f"{LIENS}:m9" in page and "$40,000" in page and f"{LIENS}:m1" in page
    assert f"{LIENS}:m2" not in page  # recorded after the judgment
    assert "behind the debts found ahead" not in page
    (m,) = (m for m in p["questions"]["7_net"]["money"] if m["parcel_uid"])
    assert m["equity_behind_lien"] is None and m["parcel_value"] == 200000
    assert "$150,000 behind the debts found ahead" in cp.brief(after)
    assert f"{LIENS}:m9" not in cp.brief(after)
    early = cp.package(con, f"{LIENS}:i1", date(2024, 6, 1), **on)  # the value is of 2025
    assert early is not None and "its value is not known" in cp.brief(early).replace("&#x27;", "'")


def test_what_is_left_names_what_is_missing() -> None:
    m = {"parcel_value": None, "equity_behind_lien": None}
    assert cp._left(m, []) == "can't tell: its value is not known"
    m = {"parcel_value": 100, "equity_behind_lien": -5000}
    assert cp._left(m, []) == "nothing: the debts found ahead pass its value by $5,000"


def test_a_restricted_source_is_not_listed_by_name(
    liens: tuple[Any, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    con, _ = liens
    con.execute("INSERT INTO names (source_id, party_id, raw_name, name_key, jurisdiction) "
                f"VALUES ('{LIENS}', 'zz', 'TESTOWNER ZULU', 'TESTOWNER ZULU', '39001')"
                )  # fmt: skip
    con.execute("INSERT INTO instruments (source_id, instrument_uid, doc_type, recorded_on) "
                f"VALUES ('{LIENS}', 'zt', 'TAX_LIEN_STATE', '2023-01-01')")  # fmt: skip
    con.execute(f"INSERT INTO instrument_parties VALUES ('{LIENS}', 'zt', 'zz', 'debtor')")
    got = cp.same_name_records(con, "TESTOWNER ZULU", {"39001"}, None)
    assert [d["what"] for d in got] == ["state tax lien"]
    monkeypatch.setattr(cp, "not_restricted", lambda col: f" AND {col} <> '{LIENS}'")
    assert cp.same_name_records(con, "TESTOWNER ZULU", {"39001"}, None) == []


def test_land_records_numbered_another_way_say_cant_tell(tmp_path: Path) -> None:
    """The recorder adds an ending to every parcel number: its mortgages reach no parcel of the
    roll, so finding none on the parcel is not "nothing found ahead"."""
    w = copy.deepcopy(WORLD)
    recorder = "oh.testcounty.names_then_numbers"
    w[recorder] = {
        "instrument": [{"instrument_uid": f"q{i}", "doc_type": "MORTGAGE",
                        "recorded_on": "2018-05-01", "principal_amount": 50000}
                       for i in range(3)],
        "instrument_parcel": [{"instrument_uid": f"q{i}", "parcel_uid": f"39001-000{i}-0000"}
                              for i in range(3)]}  # fmt: skip
    w[LIENS]["instrument"] = [d for d in w[LIENS]["instrument"] if d["doc_type"] != "MORTGAGE"]
    w[LIENS]["instrument_parcel"] = [x for x in w[LIENS]["instrument_parcel"]
                                     if x["instrument_uid"] not in ("m1", "m2")]  # fmt: skip
    write_sources(tmp_path / "lake", w)
    con = _index(tmp_path / "lake", tmp_path / "i.duckdb")
    assert collect.land_reach(con, "39001")["why"] == collect.NUMBERS_DIFFER
    assert collect.land_reach(con, "39999") == {"why": None, "start": None, "missed": None}
    on = {"lake": tmp_path / "lake", "cache": tmp_path / "none.json"}
    p = cp.package(con, f"{LIENS}:i1", ON, **on)
    assert p is not None
    page = cp.brief(p)
    assert "nothing found ahead" not in page and "behind the debts found ahead" not in page
    assert "number parcels differently" in page
    assert any("number parcels differently" in x for x in cp.answers(p)["7_net"]["missing"])
    assert any(
        "number parcels differently" in x for x in cp.answers(p)["4_what_defeats"]["missing"]
    )
    assert all(m["equity_behind_lien"] is None for m in p["questions"]["7_net"]["money"])
    md, pg = cp.markdown(p), cp.page(p)
    assert "number parcels differently" in md and "number parcels differently" in pg
    assert "senior $0" not in pg and "deeds after the debt 0" not in pg
    assert "$200,000 equity known" not in md and "mortgages are not loaded" not in md
    was = cp.package(con, f"{LIENS}:i1", date(2025, 9, 1), **on)
    assert was is not None and "equity behind the lien $200,000" not in cp.markdown(was)
    assert "can't tell what is ahead: the county's land records" in cp.markdown(was)
    # every other answer about the county says the same
    parcel = "39001-0001"
    assert con.execute("SELECT fips, lots, on_roll FROM unjoined_recorders").fetchall() == [
        ("39001", 3, 0)]  # fmt: skip
    # no row: as in any county whose mortgages are not searched
    assert con.execute("SELECT * FROM parcel_equity WHERE parcel_uid LIKE '39001-%'").fetchall(
        ) == []  # fmt: skip
    assert con.execute("SELECT count(net_equity_known) FROM leads").fetchall() == [(0,)]
    for table in ("leads", "judgments_ranked"):
        assert con.execute(f"SELECT count(equity_behind_lien) FROM {table}").fetchall() == [(0,)]
    ranked = [r for r in search.judgments(con, state="OH", grades=("A", "B", "C"))
              if str(r["parcel_uid"]).startswith("39001-")]  # fmt: skip
    assert {(r.get("land_why"), r["senior_known"], r["deeds_after_debt"]) for r in ranked} == {
        (collect.NUMBERS_DIFFER, None, None)}  # fmt: skip
    con.execute("DELETE FROM unjoined_recorders")  # an index built before the rule
    search_index.compact(con, only=["parcel_equity"])
    assert con.execute("SELECT count(*) FROM unjoined_recorders").fetchall() == [(1,)]
    assert con.execute("SELECT count(equity_est) FROM parcel_equity").fetchall() == [(0,)]
    # beside a recorder that does join, no property reads as searched
    con.execute("INSERT INTO instruments (source_id, instrument_uid, doc_type) "
                "VALUES ('oh.testcounty.other', 'z1', 'MORTGAGE')")  # fmt: skip
    con.execute("INSERT INTO instrument_parcels (source_id, instrument_uid, parcel_uid) "
                "VALUES ('oh.testcounty.other', 'z1', '39001-0001')")  # fmt: skip
    search_index.store_unjoined(con)
    assert con.execute("SELECT DISTINCT mortgage_search, mortgage_check = 'searched', "
                       "equity_checked_est FROM v_parcel_equity WHERE parcel_uid LIKE '39001-%'"
                       ).fetchall() == [("partly_searched", False, None)]  # fmt: skip
    con.execute("DELETE FROM instrument_parcels WHERE source_id = 'oh.testcounty.other'")
    con.execute("DELETE FROM instruments WHERE source_id = 'oh.testcounty.other'")
    s = forensic.priority_stack(con, parcel, "i1")
    assert s["position"]["equity_behind_lien"] is None
    assert all(v["value_less_open_mortgages"] is None for v in s["equity_by_value"])
    report = title_report.report(con, parcel)
    assert report is not None and any("0 of 3 parcel numbers" in g for g in report["gaps"])
    # the same three numbered as the roll numbers them do reach a parcel
    con.execute("UPDATE instrument_parcels SET parcel_uid = '39001-0001' WHERE parcel_uid LIKE "
                "'39001-000_-0000'")  # fmt: skip
    assert collect.land_reach(con, "39001")["why"] is None
    assert search_index.store_unjoined(con) == 0
    con.execute("DELETE FROM parcels")
    assert collect.land_reach(con, "39001")["why"] == collect.ROLL_NOT_LOADED


def test_a_roll_with_no_total_shows_its_parts() -> None:
    rec = {
        "appraised_total": None,
        "assessed_value": None,
        "tax_year": 2026,
        "value_parts": [{"tax_year": 2026, "appraised_land": 8600, "appraised_bldg": None}],
    }
    parts = collect._land_building(rec)
    assert parts == {"appraised_land": 8600, "appraised_bldg": None}
    assert collect._land_building({**rec, "assessed_value": 1}) == {}
    said = cp._parts({"values": [{"tax_year": 2026, **parts}]})
    assert "gives no total value; land $8,600, building unknown, tax year 2026" in said
    assert cp._parts({"values": [{"tax_year": 2026}]}) == "can't tell its value"


def test_nothing_ahead_says_when_the_land_records_start(
    liens: tuple[Any, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    con, tmp = liens
    monkeypatch.setattr(collect, "MANY", 1)
    monkeypatch.setattr(collect, "EARLIEST_SKIPPED", 0)
    assert collect.land_reach(con, "39001")["start"] == date(2018, 5, 1)
    p = cp.package(con, f"{LIENS}:i1", ON, lake=tmp / "lake", cache=tmp / "none.json")
    assert p is not None
    assert any("a mortgage recorded before 2018-05-01" in x
               for x in cp.answers(p)["7_net"]["missing"])  # fmt: skip
    m = {"parcel_uid": "39001-0001", "mortgages_recorded": True, "senior_items": []}
    assert "which start 2018-05-01: an older mortgage would not show" in cp._ahead(
        m, [], "2018-05-01")[0][0]  # fmt: skip
    assert "when they start is not known" in cp._ahead(m, [])[0][0]


def _mortgages(source: str, n: int, numbers: str, on: str) -> dict[str, Any]:
    return {"instrument": [{"instrument_uid": f"{source[-3:]}{i}", "doc_type": "MORTGAGE",
                            "recorded_on": "1901-01-01" if i == 0 else on,
                            "principal_amount": 50000} for i in range(n)],
            "instrument_parcel": [{"instrument_uid": f"{source[-3:]}{i}",
                                   "parcel_uid": numbers.format(i)} for i in range(n)]}  # fmt: skip


def test_two_recorders_and_a_late_start(tmp_path: Path) -> None:
    """One recorder's numbers join and another's don't: can't tell. Records that start after the
    judgment could not show a debt ahead of it, and one misdated record does not hide that."""
    w = copy.deepcopy(WORLD)
    w[LIENS]["instrument"] = [d for d in w[LIENS]["instrument"] if d["doc_type"] != "MORTGAGE"]
    w[LIENS]["instrument_parcel"] = [x for x in w[LIENS]["instrument_parcel"]
                                     if x["instrument_uid"] not in ("m1", "m2")]  # fmt: skip
    w["oh.testcounty.parcels"]["parcel"] += [
        {"parcel_uid": f"39001-1{i:03}", "jurisdiction": "39001"} for i in range(150)]  # fmt: skip
    w["oh.testcounty.old"] = _mortgages("oh.testcounty.old", 120, "39001-1{:03}", "2025-02-01")
    late = tmp_path / "late"
    write_sources(late / "lake", w)
    con = _index(late / "lake", late / "i.duckdb")
    p = cp.package(con, f"{LIENS}:i1", ON, lake=late / "lake", cache=late / "none.json")
    assert p is not None
    for text in (cp.brief(p), cp.page(p), cp.markdown(p)):
        assert "land records start 2025-02-01, after the judgment" in text
        assert "senior $0" not in text and "behind the debts found ahead" not in text
    w["oh.testcounty.new"] = _mortgages("oh.testcounty.new", 80, "39001-1{:03}-0000", "2016-01-01")
    write_sources(tmp_path / "two" / "lake", w)
    con = _index(tmp_path / "two" / "lake", tmp_path / "two" / "i.duckdb")
    got = collect.land_reach(con, "39001")
    assert got["why"] == collect.NUMBERS_DIFFER and round(got["missed"], 2) == 0.4


def test_an_amount_that_is_not_stated_is_not_a_sum() -> None:
    f = {"amount": None, "amounts": [500.0, 70.0], "repeats": 0}
    assert "not added up" in cp._amounts(f) and cp._summed(f) == "not stated"
    assert cp._summed({"amount": 570.0, "repeats": 1}) == "the sum of the different amounts"
    late = {
        "appraised_total": None,
        "assessed_value": None,
        "tax_year": 2026,
        "value_parts": [{"tax_year": 2026, "appraised_land": 1, "appraised_bldg": 2}],
    }
    assert collect._land_building(late, 2025) == {} and collect._land_building(late, 2026)


def test_no_senior_amount_where_no_mortgage_was_looked_at() -> None:
    assert cp._senior({"senior_known": 0.0, "mortgages_recorded": None}) == "unknown"
    assert cp._senior({"senior_known": 0.0, "mortgages_recorded": True}) == "$0"
    assert cp._senior({"senior_known": 5.0, "mortgages_recorded": False}) == "$5"
