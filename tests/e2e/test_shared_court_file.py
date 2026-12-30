"""One court file, several judgments against different people (a state agency files dozens of
employers' judgments under one number): the packet is one debtor's own judgment, never the
file's total against each name. Synthetic world only."""

from __future__ import annotations

import copy
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from equity import claim_package as cp
from equity.court_judgments import store_court_judgments
from tests.e2e.test_judgments import CIV, COURT, _index
from tests.e2e.world import write_sources

ON = date(2026, 1, 15)
REF = f"{CIV}:c7"
D1, D3, D4, D5 = (f"{CIV}:{d}" for d in ("d1", "d3", "d4", "d5"))


def _world() -> dict[str, Any]:
    w = copy.deepcopy(COURT)
    c = w[CIV]
    c["court_case"].append({"case_uid": "c7", "case_number_raw": "2024-CA-7",
                            "court_id": "fl.test.civil", "nature_of_suit": "CONTRACT"})  # fmt: skip
    c["case_party"] += [{"case_uid": "c7", "party_id": d, "role": "defendant"}
                        for d in ("d1", "d3", "d4", "d5")]  # fmt: skip
    c["case_party"].append({"case_uid": "c7", "party_id": "p2", "role": "plaintiff"})
    c["judgment"] += [
        {"judgment_uid": "k1", "case_uid": "c7", "entered_on": "2024-07-01", "principal": 10000},
        {"judgment_uid": "k3", "case_uid": "c7", "entered_on": "2024-08-01", "principal": 20000},
        {"judgment_uid": "k4", "case_uid": "c7", "entered_on": "2024-09-01", "principal": 40000},
    ]
    c["judgment_obligor"] = [
        {"judgment_uid": "k1", "party_id": "d1", "role": "principal", "liability": "unknown"},
        {"judgment_uid": "k3", "party_id": "d3", "role": "principal", "liability": "unknown"},
        {"judgment_uid": "k3", "party_id": "d5", "role": "guarantor", "liability": "unknown"},
        {"judgment_uid": "k4", "party_id": "d3", "role": "principal", "liability": "unknown"},
        {"judgment_uid": "k4", "party_id": "d5", "role": "principal", "liability": "unknown"},
    ]
    return w


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> tuple[Any, Path]:
    tmp = tmp_path_factory.mktemp("shared")
    write_sources(tmp / "lake", _world())
    con = _index(tmp / "lake", tmp / "i.duckdb")
    con.execute("CREATE OR REPLACE TABLE judgment_events (source_id VARCHAR, judgment_uid VARCHAR,"
                " event VARCHAR, event_date DATE, amount DECIMAL(14,2))")  # fmt: skip
    con.execute(f"INSERT INTO judgment_events VALUES ('{CIV}', 'k1', 'satisfied', "
                "'2025-02-01', NULL), "
                f"('{CIV}', 'k4', 'vacated', '2025-03-01', NULL)")  # fmt: skip
    store_court_judgments(con)
    return con, tmp


def _packet(world: tuple[Any, Path], debtor: str | None, ref: str = REF) -> dict[str, Any] | None:
    con, tmp = world
    return cp.package(con, ref, ON, lake=tmp / "lake", cache=tmp / "none.json", debtor_ref=debtor)


def test_a_debtor_owes_its_own_judgment_not_the_files_total(world: tuple[Any, Path]) -> None:
    p = _packet(world, D1)
    assert p is not None
    own, whom = p["questions"]["1_owned"], p["questions"]["3_against_whom"]
    assert own["amount"] == 10000 and str(own["dated"]) == "2024-07-01"
    assert [o["ref"] for o in whom["obligors"]] == [D1] and whom["debtor_ref"] == D1
    # only this debtor's parcel, and nobody else's name or parcel is cited
    assert {m["parcel_uid"] for m in p["questions"]["7_net"]["money"]} == {"12017-0001"}
    assert not {D3, D4, D5} & set(p["questions"]["5_evidence"])
    for text in (cp.markdown(p), cp.page(p), cp.brief(p)):
        assert (
            "the court file holds 3 judgments against 3 parties; only the one that names " in text
        )
        assert "70,000" not in text and "CHARLIE" not in text


def test_it_ends_when_that_debtors_judgment_ends(world: tuple[Any, Path]) -> None:
    paid = _packet(world, D1)
    assert paid is not None
    beat = paid["questions"]["4_what_defeats"]
    assert str(beat["satisfied_on"]) == "2025-02-01" and beat["partial_satisfied_on"] is None
    assert "Stops it now" in cp.brief(paid) and "satisfied on 2025-02-01" in cp.brief(paid)
    open_ = _packet(world, D3)  # one of its two was vacated: it stands, and that is said
    assert open_ is not None
    beat = open_["questions"]["4_what_defeats"]
    assert beat["satisfied_on"] is None and beat["vacated_on"] is None
    assert str(beat["partial_satisfied_on"]) == "2025-03-01"


def test_two_judgments_naming_the_same_people_are_both_counted(world: tuple[Any, Path]) -> None:
    p = _packet(world, D3)
    assert p is not None
    assert p["questions"]["1_owned"]["amount"] == 60000
    assert {o["ref"] for o in p["questions"]["3_against_whom"]["obligors"]} == {D3, D5}
    assert "the 2 that name this debtor are counted" in cp.markdown(p)
    # each parcel carries the match of its own owner, not of the first debtor
    by = p["questions"]["3_against_whom"]["parcel_debtors"]
    assert by["12017-0003"]["debtor_ref"] == D3 and by["12017-0004"]["debtor_ref"] == D5


def test_a_name_no_judgment_carries_owes_nothing_on_the_record(world: tuple[Any, Path]) -> None:
    p = _packet(world, D4)
    assert p is not None
    assert p["questions"]["1_owned"]["amount"] is None
    assert p["questions"]["7_net"]["payoff"]["amount"] is None
    assert "no judgment in the court file names this debtor" in cp.markdown(p)
    assert "none does" in cp.brief(p)


def test_an_unknown_debtor_and_a_file_with_one_debt(
    world: tuple[Any, Path], tmp_path: Path
) -> None:
    assert _packet(world, f"{CIV}:nobody") is None
    one = _packet(world, None, f"{CIV}:c1")
    assert one is not None and "file" not in one["questions"]["1_owned"]
    a, b = _packet(world, D1), _packet(world, D3)
    assert a is not None and b is not None
    assert cp.write(a, tmp_path) != cp.write(b, tmp_path)  # one packet per debtor, none lost


def test_land_records_under_the_same_name_are_leads(world: tuple[Any, Path]) -> None:
    """A land index with names but no parcels: mortgages, tax liens and later deeds under the
    exact name are listed as leads. They never touch the money, and a deed before the judgment,
    another county's record or another name is left out."""
    con, _tmp = world
    src = "fl.testcounty.names_index"
    con.execute(f"DELETE FROM instruments WHERE source_id = '{src}'")
    con.execute("INSERT INTO names (source_id, party_id, raw_name, name_key, jurisdiction) "
                f"SELECT '{src}', 'n1', raw_name, name_key, '12017' FROM names "
                f"WHERE source_id = '{CIV}' AND party_id = 'd1' "
                f"UNION ALL SELECT '{src}', 'n2', raw_name, name_key, '12099' FROM names "
                f"WHERE source_id = '{CIV}' AND party_id = 'd1' "
                f"UNION ALL SELECT '{src}', 'n3', raw_name, name_key, '12017' FROM names "
                f"WHERE source_id = '{CIV}' AND party_id = 'd3'")  # fmt: skip
    docs = [("m1", "MORTGAGE", "2020-05-01", "n1", "borrower"),
            ("m2", "MORTGAGE", "2021-05-01", "n2", "borrower"),  # another county
            ("m3", "MORTGAGE", "2021-06-01", "n3", "borrower"),  # another name
            ("m4", "MORTGAGE", "2021-07-01", "n1", "lender"),  # the name lent the money
            ("x1", "TAX_LIEN_FEDERAL", "2023-01-01", "n1", "debtor"),
            ("d0", "DEED", "2019-01-01", "n1", "grantor"),  # before the judgment
            ("d9", "DEED", "2025-06-01", "n1", "grantor")]  # fmt: skip
    for uid, kind, on, who, role in docs:
        con.execute("INSERT INTO instruments (source_id, instrument_uid, doc_type, recorded_on) "
                    "VALUES (?, ?, ?, ?)", [src, uid, kind, on])  # fmt: skip
        con.execute("INSERT INTO instrument_parties VALUES (?, ?, ?, ?)", [src, uid, who, role])
    p = _packet(world, D1)
    assert p is not None
    net = p["questions"]["7_net"]
    assert [(d["ref"], d["what"]) for d in net["same_name_records"]] == [
        (f"{src}:d9", "deed out after the judgment"), (f"{src}:x1", "federal tax lien"),
        (f"{src}:m1", "mortgage given")]  # fmt: skip
    assert all(m["equity_behind_lien"] is None for m in net["money"])  # never netted
    assert f"{src}:m1" in p["questions"]["5_evidence"] and f"{src}:m1" in p["data_dates"]
    page, md = cp.brief(p), cp.markdown(p)
    assert "a lead to check, not proof" in page and "a lead to check, not proof" in md
    assert "federal tax lien, 2023-01-01, amount not stated" in page
    # as of a date, what was recorded later is not listed
    con2, tmp = world
    cut = cp.package(con2, REF, date(2024, 12, 31), lake=tmp / "lake", cache=tmp / "none.json",
                     debtor_ref=D1)  # fmt: skip
    assert cut is not None
    assert [d["what"] for d in cut["questions"]["7_net"]["same_name_records"]] == [
        "federal tax lien", "mortgage given"]  # fmt: skip
