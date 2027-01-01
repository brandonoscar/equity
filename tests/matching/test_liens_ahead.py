"""equity.matching.liens_ahead: liens ahead of a claim and its two equity estimates
(pseudonymous)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.matching import liens_ahead
from tests.test_resolve import _write

D = dt.date.fromisoformat


def _claim(uid: str, on: str | None, amount: float | None, kind: str = "court_judgment",
           *, released: bool = False, people: tuple[str, ...] = ("pp9",),
           creditors: tuple[str, ...] = ("TESTCREDITOR CO",)) -> dict[str, Any]:  # fmt: skip
    return {"claim_uid": uid, "is_claim": True, "released": released, "debt_kind": kind,
            "claim_on": D(on) if on else None, "amount": amount, "person_ids": list(people),
            "creditor_names": list(creditors)}  # fmt: skip


def _table(con: duckdb.DuckDBPyConnection, name: str, cols: str, rows: list[tuple[Any, ...]]
           ) -> None:  # fmt: skip
    con.execute(f"CREATE TEMP TABLE {name} ({cols})")
    if rows:
        marks = ", ".join("?" for _ in rows[0])
        con.executemany(f"INSERT INTO {name} VALUES ({marks})", [list(r) for r in rows])


def _run(con: duckdb.DuckDBPyConnection, *, checked: bool = True) -> None:
    """Claim x (2021-06-01, 100000) on parcels 36001-1, 36002-2 and 36003-3 (no value), and
    every kind of lien that is, or is not, ahead of it."""
    claims = [
        _claim("x", "2021-06-01", 100000.0, people=("pp1",), creditors=("TESTACME LLC",)),
        _claim("y1", "2019-01-01", 20000.0, "recorded_judgment_or_lien"),
        _claim("y2", "2020-01-01", 30000.0),  # not recorded in 36001's county, recorded in 36002's
        _claim("y3", "2021-06-01", None, "tax_lien"),  # the same day: ahead, no amount
        _claim("y4", "2022-01-01", 9000.0),  # after
        _claim("y5", "2018-01-01", 9000.0, released=True),
        _claim("y6", "2018-01-01", 5000.0, "child_support_warrant"),  # restricted
        _claim(
            "y7",
            "2021-05-01",
            100000.0,
            "recorded_judgment_or_lien",
            people=("pp1",),
            creditors=("TESTACME LLC", "TESTCLERK"),
        ),  # x's own abstract: the same debt
        _claim("y8", "2017-01-01", 7000.0),  # creditor dissolved
        _claim("y9", "2016-01-01", 4000.0),  # creditor dissolved, but assigned
        _claim("y10", None, 3000.0),  # no date: never placed
        # Another debtor on the second parcel, whose own mortgages were not checked: ahead of x.
        _claim("z", "2021-01-01", 50000.0),
    ]
    cols = list(claims[0])
    con.execute("CREATE TEMP TABLE claims (claim_uid VARCHAR, is_claim BOOLEAN, "
                "released BOOLEAN, debt_kind VARCHAR, claim_on DATE, amount DECIMAL(14, 2), "
                "person_ids VARCHAR[], creditor_names VARCHAR[])")  # fmt: skip
    con.executemany("INSERT INTO claims VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    [[c[k] for k in cols] for c in claims])  # fmt: skip
    p1, p2, p3 = "36001-1", "36002-2", "36003-3"
    lots = {"x": [p1, p2, p3], "y1": [p1], "y2": [p1, p2], "y3": [p1], "y4": [p1],
            "y5": [p1], "y6": [p1], "y7": [p1], "y8": [p2], "y9": [p2], "y10": [p1],
            "z": [p2]}  # fmt: skip
    _table(con, "matches", "instrument_uid VARCHAR, parcel_uid VARCHAR, decision VARCHAR, "
           "debtor_party_id VARCHAR",
           [(u, p, "auto", "d2" if u == "z" else "d1") for u, ps in lots.items() for p in ps]
           + [("x", "36004-4", "review", "d1")])  # fmt: skip
    _table(
        con,
        "mortgage_status",
        "instrument_uid VARCHAR, parcel_uid VARCHAR, "
        "via_unit BOOLEAN, recorded_on DATE, principal_amount DOUBLE, status VARCHAR",
        [
            ("m1", p1, False, D("2015-01-01"), 50000.0, "open"),  # lender inactive
            ("m2", p1, False, D("2014-01-01"), 80000.0, "released_ref"),
            ("m3", p2, False, D("2022-01-01"), 10000.0, "open"),  # after
            ("m4", p2, True, D("2015-01-01"), 10000.0, "open"),
        ],
    )  # a unit's mortgage
    _table(con, "value_estimates", "parcel_uid VARCHAR, source_id VARCHAR, tax_year INTEGER, "
           "basis VARCHAR, value DOUBLE", [
               (p1, "xx.roll", 2023, "appraised", 200000.0),
               (p1, "xx.roll", 2023, "assessed", 80000.0),
               (p1, "xx.old", 2022, "appraised", 300000.0),
               (p1, "xx.deeds", 2024, "sale", 999999.0),
               (p2, "xx.roll", 2024, "assessed", 60000.0)])  # fmt: skip
    _table(con, "derived_fact", "subject_id VARCHAR, related_id VARCHAR, fact VARCHAR, "
           "value_bool BOOLEAN, value_text VARCHAR", [
               ("y2", p1, "judgment_recorded_in_parcel_county", False, None),
               ("y2", p2, "judgment_recorded_in_parcel_county", True, None),
               ("m1", "ED:1", "lender_registry_status", None, "inactive"),
               ("y8", "SOS:8", "holder_registry_status", None, "dissolved"),
               ("y9", "SOS:9", "holder_registry_status", None, "dissolved"),
               ("y1", "SOS:1", "holder_registry_status", None, "active")])  # fmt: skip
    _table(
        con,
        "debtor_summary",
        "debtor_party_id VARCHAR, mortgages_checked BOOLEAN",
        [("d1", checked), ("d2", False)],
    )
    liens_ahead.build(con, assigned={"y9"})


def test_liens_ahead_in_recorded_order_and_both_estimates() -> None:
    con = duckdb.connect()
    _run(con)
    e = liens_ahead.by_claim(con)["x"]
    assert [lien["lien_uid"] for lien in e["liens"]] == [
        "m1", "y9", "y8", "y1", "y2", "z", "y3"]  # fmt: skip
    got = {lien["lien_uid"]: lien for lien in e["liens"]}
    assert got["y2"]["parcels"] == ["36001-1", "36002-2"]
    assert (got["y2"]["unperfected"], got["y2"]["unperfected_everywhere"]) == (
        ["not_recorded_in_county"], False)  # fmt: skip
    assert got["m1"]["unperfected"] == ["lender_not_active"]
    assert got["y8"]["unperfected"] == ["holder_not_active"]
    assert got["y9"]["unperfected"] == []  # an assignment is loaded: its holder is someone else
    # Values: the latest appraisal (2023) for the first parcel, the assessment for the second;
    # the third has none. Sale prices are not values.
    assert [(v["parcel_uid"], v["value"], v["basis"]) for v in e["values"]] == [
        ("36001-1", 200000.0, "appraised"), ("36002-2", 60000.0, "assessed")]  # fmt: skip
    assert (e["value_total"], e["liens_ahead"], e["amount_ahead"], e["liens_no_amount"]) == (
        260000.0, 7, 161000.0, 1)  # fmt: skip
    assert (e["liens_unperfected"], e["amount_unperfected"]) == (2, 57000.0)
    assert (e["equity_recorded"], e["equity_unperfected_removed"]) == (99000.0, 156000.0)
    assert liens_ahead.describe(got["y2"]) == (
        "2020-01-01 court_judgment TESTCREDITOR CO 30000.00 on 36001-1, 36002-2 "
        "(looks unperfected: not_recorded_in_county) [y2]")  # fmt: skip
    assert liens_ahead.describe(got["m1"]) == (
        "2015-01-01 mortgage lender not named 50000.00 on 36001-1 "
        "(looks unperfected: lender_not_active) [m1]")  # fmt: skip
    text = liens_ahead.basis(e)
    assert text.startswith(
        "value 36001-1 200000.00 appraised 2023 xx.roll; "
        "36002-2 60000.00 assessed 2024 xx.roll; less 7 liens ahead")  # fmt: skip
    assert "1 with no stated amount not subtracted" in text
    assert "with the 2 that look unperfected removed: 156000.00" in text


def test_no_estimate_without_mortgages_checked_or_a_value() -> None:
    con = duckdb.connect()
    _run(con, checked=False)
    out = liens_ahead.by_claim(con)
    for uid in ("x", "z"):
        assert (out[uid]["equity_recorded"], out[uid]["equity_unperfected_removed"]) == (None, None)
        assert liens_ahead.basis(out[uid]).endswith(
            "(no recorder index loaded, not all its mortgages are tied to parcels, or a company's "
            "loan on many lots may not be the owner's): no estimate"
        )
    # y10 has no date: nothing is placed ahead of it, and it is ahead of nothing.
    assert out["y10"]["liens"] == []
    assert all(x["lien_uid"] != "y10" for e in out.values() for x in e["liens"])
    lone = {"claim_uid": "q", "liens": [], "values": []}
    assert liens_ahead.basis(lone) == "no parcel value loaded: no estimate"


def test_lender_names_come_from_the_recorder_sources(tmp_path: Path) -> None:
    lake = tmp_path / "lake"
    _write(
        lake / "xx.rec" / "party" / "0.parquet",
        [{"party_id": "b1", "raw_name": "TESTBANK NA"}, {"party_id": "b2", "raw_name": "X"}],
    )
    _write(lake / "xx.rec" / "instrument_party" / "0.parquet", [
        {"instrument_uid": "m1", "party_id": "b1", "role": "lender"},
        {"instrument_uid": "m1", "party_id": "b2", "role": "borrower"}])  # fmt: skip
    con = duckdb.connect()
    _run(con)
    liens_ahead.lenders(con, lake, [])  # no recorder source: nothing read
    liens_ahead.lenders(con, lake, ["xx.rec"])
    m1 = next(x for x in liens_ahead.by_claim(con)["x"]["liens"] if x["lien_uid"] == "m1")
    assert m1["holders"] == ["TESTBANK NA"]


@pytest.mark.parametrize("missing", ["mortgage_status", "value_estimates"])
def test_a_run_without_recorder_tables(missing: str) -> None:
    con = duckdb.connect()
    con.execute("CREATE TEMP TABLE claims AS SELECT 'x' AS claim_uid, true AS is_claim, "
                "false AS released, 'court_judgment' AS debt_kind, DATE '2020-01-01' AS claim_on, "
                "1.0 AS amount, ['p'] AS person_ids, ['C'] AS creditor_names")  # fmt: skip
    con.execute("CREATE TEMP TABLE matches AS SELECT 'x' AS instrument_uid, '1-1' AS parcel_uid, "
                "'auto' AS decision, 'd' AS debtor_party_id")  # fmt: skip
    con.execute("CREATE TEMP TABLE derived_fact AS SELECT NULL::VARCHAR AS subject_id, "
                "NULL::VARCHAR AS related_id, NULL::VARCHAR AS fact, NULL::BOOLEAN AS value_bool, "
                "NULL::VARCHAR AS value_text WHERE false")  # fmt: skip
    con.execute("CREATE TEMP TABLE debtor_summary AS SELECT 'd' AS debtor_party_id")
    other = {"mortgage_status": "value_estimates", "value_estimates": "mortgage_status"}[missing]
    con.execute(f"CREATE TEMP VIEW {other} AS {liens_ahead.EMPTY[other]}")
    liens_ahead.build(con)
    assert liens_ahead.by_claim(con) == {}


def test_a_statistics_source_states_no_amount() -> None:
    """An FJC IDB claim ahead is listed with no amount and not subtracted (its figure is a
    code in thousands, not the award); the figure still makes the file's row of the claim's
    own award the same debt."""
    fjc = "us.fjc.idb.civil_judgments"
    con = duckdb.connect()
    _table(
        con,
        "claims",
        "claim_uid VARCHAR, source_id VARCHAR, is_claim BOOLEAN, "
        "released BOOLEAN, debt_kind VARCHAR, claim_on DATE, amount DECIMAL(14, 2), "
        "person_ids VARCHAR[], creditor_names VARCHAR[]",
        [
            (
                "x",
                "xx.rec",
                True,
                False,
                "recorded_judgment_or_lien",
                D("2021-06-01"),
                50000.0,
                ["pp1"],
                ["TESTACME LLC"],
            ),
            (
                "f1",
                fjc,
                True,
                False,
                "court_judgment",
                D("2020-01-01"),
                9999000.0,
                ["pp2"],
                ["TESTCREDITOR CO"],
            ),  # ahead: no stated amount
            (
                "f2",
                fjc,
                True,
                False,
                "court_judgment",
                D("2021-01-01"),
                50000.0,
                ["pp1"],
                ["TESTACME LLC"],
            ),
        ],
    )  # x's own award in the file: the same debt
    _table(
        con,
        "matches",
        "instrument_uid VARCHAR, parcel_uid VARCHAR, decision VARCHAR, debtor_party_id VARCHAR",
        [(u, "36001-1", "auto", "d1") for u in ("x", "f1", "f2")],
    )
    _table(
        con,
        "value_estimates",
        "parcel_uid VARCHAR, source_id VARCHAR, tax_year INTEGER, basis VARCHAR, value DOUBLE",
        [("36001-1", "xx.roll", 2024, "assessed", 100000.0)],
    )
    _table(
        con,
        "derived_fact",
        "subject_id VARCHAR, related_id VARCHAR, fact VARCHAR, "
        "value_bool BOOLEAN, value_text VARCHAR",
        [],
    )
    _table(
        con, "debtor_summary", "debtor_party_id VARCHAR, mortgages_checked BOOLEAN", [("d1", True)]
    )
    liens_ahead.build(con, unstated=frozenset({fjc}))
    e = liens_ahead.by_claim(con)["x"]
    assert [(x["lien_uid"], x["amount"]) for x in e["liens"]] == [("f1", None)]
    assert (e["liens_ahead"], e["amount_ahead"], e["liens_no_amount"], e["equity_recorded"]) == (
        1, 0, 1, 100000.0)  # fmt: skip
    assert liens_ahead.describe(e["liens"][0]) == (
        "2020-01-01 court_judgment TESTCREDITOR CO amount not stated on 36001-1 [f1]"
    )
    assert "1 with no stated amount not subtracted" in liens_ahead.basis(e)
    # Without the list, the code would be subtracted as if it were the award.
    liens_ahead.build(con)
    assert liens_ahead.by_claim(con)["x"]["amount_ahead"] == 9999000.0
