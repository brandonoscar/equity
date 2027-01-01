"""Deterministic debtor -> owner matching on a tiny synthetic lake."""

from __future__ import annotations

import json
import runpy
import sys
import threading
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.matching import resolve
from equity.matching.decisions import LOG, MATCH_RULE_VERSION
from equity.matching.resolve import run
from equity.schema.enums import VOCABULARIES


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("CREATE TABLE t AS SELECT * FROM read_json_auto(?)", [_tmp_json(path, rows)])
    con.execute(f"COPY t TO '{path.as_posix()}' (FORMAT PARQUET)")


def _tmp_json(path: Path, rows: list[dict[str, Any]]) -> str:
    p = path.with_suffix(".json")
    p.write_text("\n".join(json.dumps(r) for r in rows))
    return str(p)


def _addr(aid: str, line1: str | None, zip5: str | None) -> dict[str, Any]:
    return {"address_id": aid, "line1": line1, "zip5": zip5}


@pytest.fixture
def lake(tmp_path: Path) -> Path:
    lk = tmp_path / "lake"
    d = lk / "zz.debts"
    o = lk / "zz.parcels"
    _write(d / "address" / "0.parquet", [
        _addr("a1", "12 MAIN ST", "10001"), _addr("a2", "9 ELM AVE", "10002"),
        _addr("a3", "1 FAR RD", "10001"), _addr("a4", "5 OAK LN", "14850"),
    ])  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": "d1", "raw_name": "JOHN A SMITH", "party_kind": "person",
         "org_name_norm": None, "address_id": "a1"},
        {"party_id": "d2", "raw_name": "ACME HOLDINGS LLC", "party_kind": "org",
         "org_name_norm": "ACME HOLDINGS", "address_id": "a3"},
        {"party_id": "d3", "raw_name": "MARY JONES", "party_kind": "person",
         "org_name_norm": None, "address_id": "a3"},
        {"party_id": "d4", "raw_name": "SMITH", "party_kind": "person",
         "org_name_norm": None, "address_id": "a1"},
        {"party_id": "d5", "raw_name": "PAT KIM", "party_kind": "unknown",
         "org_name_norm": None, "address_id": "a4"},
    ])  # fmt: skip
    _write(d / "instrument_party" / "0.parquet", [
        {"instrument_uid": f"i{n}", "party_id": f"d{n}", "role": "debtor"} for n in range(1, 6)
    ] + [{"instrument_uid": "i1", "party_id": "c1", "role": "creditor"}])  # fmt: skip
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{n}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2025-01-01", "principal_amount": 100.0 * n} for n in range(1, 6)
    ])  # fmt: skip
    _write(d / "instrument_ref" / "0.parquet", [
        {"from_uid": "r2", "to_uid": "i2", "ref_type": "releases"}])  # fmt: skip
    _write(o / "address" / "0.parquet", [
        _addr("m1", "12 MAIN ST", "10001"), _addr("s1", "300 PARK AVE", "10001"),
        _addr("m2", "77 BAY ST", "10001"), _addr("m3", "5 OAK LN", "14850"),
    ])  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": "o1", "raw_name": "SMITH JOHN A", "party_kind": "person",
         "org_name_norm": None, "address_id": "m1"},
        {"party_id": "o2", "raw_name": "ACME HOLDINGS L.L.C.", "party_kind": "org",
         "org_name_norm": "ACME HOLDINGS", "address_id": "m2"},
        {"party_id": "o3", "raw_name": "JONES MARY", "party_kind": "person",
         "org_name_norm": None, "address_id": "m2"},
        {"party_id": "o4", "raw_name": "KIM PAT JR", "party_kind": "person",
         "org_name_norm": None, "address_id": "m3"},
    ])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet", [
        {"parcel_uid": "p1", "party_id": "o1"}, {"parcel_uid": "p2", "party_id": "o2"},
        {"parcel_uid": "p3", "party_id": "o3"}, {"parcel_uid": "p4", "party_id": "o4"},
    ])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [
        {"parcel_uid": "p1", "situs_address_id": "s1"},
        {"parcel_uid": "p2", "situs_address_id": None},
        {"parcel_uid": "p3", "situs_address_id": None},
        {"parcel_uid": "p4", "situs_address_id": None},
    ])  # fmt: skip
    _write(o / "parcel_assessment" / "0.parquet", [
        {"parcel_uid": "p1", "tax_year": 2024, "appraised_total": 400000.0, "assessed_value": None},
        {"parcel_uid": "p1", "tax_year": 2025, "appraised_total": 500000.0, "assessed_value": None},
        {"parcel_uid": "p2", "tax_year": 2025, "appraised_total": None, "assessed_value": 90000.0},
    ])  # fmt: skip
    return lk


def test_rules_and_summary(lake: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    result = run(lake, out, ["zz.debts"], ["zz.parcels"])
    con = duckdb.connect()
    m = {r[0]: r[1:] for r in con.execute(
        f"SELECT debtor_party_id, owner_party_id, rule_id, decision "
        f"FROM '{out.as_posix()}/matches.parquet'").fetchall()}  # fmt: skip
    # Word order and suffixes do not matter; the address must agree for an auto person match.
    assert m["d1"] == ("o1", "person_name_address", "auto")
    # Org: same normalized name, different street, same ZIP.
    assert m["d2"] == ("o2", "org_name_zip", "auto")
    # Same name and ZIP but a different street: review, not auto.
    assert m["d3"] == ("o3", "person_name_zip", "review")
    # A last name alone never matches.
    assert "d4" not in m
    # JR is dropped, so KIM PAT JR == PAT KIM at the same address. Names the parser could not
    # classify ("unknown") use the person rules; only orgs use the org rules.
    assert m["d5"] == ("o4", "person_name_address", "auto")
    assert result["matches_by_rule"] == {"org_name_zip": 1, "person_name_address": 2,
                                         "person_name_zip": 1}  # fmt: skip
    s = {r[0]: r[1:] for r in con.execute(
        f"SELECT debtor_party_id, open_amount, parcels, parcel_value, has_auto "
        f"FROM '{out.as_posix()}/debtor_summary.parquet'").fetchall()}  # fmt: skip
    assert s["d1"] == (100.0, 1, 500000.0, True)  # latest assessment year wins
    assert s["d2"] == (None, 1, 90000.0, True)  # released lien: nothing open
    assert s["d3"][3] is False
    assert result["debtors_matched_auto"] == 3 and result["debtors_matched_review_only"] == 1
    assert json.loads((out / "summary.json").read_text())["owner_parties"] == 4


def test_missing_sources_give_empty_results(tmp_path: Path) -> None:
    result = run(tmp_path / "empty", tmp_path / "out", ["none.a"], ["none.b"])
    assert result["matches_by_rule"] == {} and result["debtor_parties"] == 0


def test_cli_runs_a_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                          capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    argv = ["resolve", "--state", "NY", "--lake", str(tmp_path / "lake"),
            "--out", str(tmp_path / "out"), "--without-lookup"]  # fmt: skip
    monkeypatch.setattr(sys, "argv", argv)
    # resolve stays in sys.modules, so runpy warns. Taking it out would make the modules main()
    # imports (derived_facts, lien_status...) load a second copy of resolve. That copy would
    # outlive the test as `equity.matching.resolve`, and later tests would patch it instead of
    # the module `run` reads.
    with (
        pytest.warns(RuntimeWarning, match="found in sys.modules"),
        pytest.raises(SystemExit) as done,
    ):
        runpy.run_module("equity.matching.resolve", run_name="__main__")
    assert done.value.code == 0
    assert json.loads(capsys.readouterr().out)["debtor_parties"] == 0
    assert (tmp_path / "out" / "ny" / "summary.json").exists()


def _recorder(lake: Path) -> None:
    """Mortgages on p1 (owned by the matched debtor d1, value 500,000), and one on p3 (owned
    by d3's review match), whose county ('p3' here) has no recorded release."""
    r = lake / "zz.recorder"
    docs = [  # uid, doc_type, recorded_on, amount, lot
        ("m_payoff", "MORTGAGE", "2010-01-01", 300000.0, "p1"),  # released by s_same (borrower)
        ("m_open", "MORTGAGE", "2018-01-01", 200000.0, "p1"),  # nothing closes it
        ("m_sold", "MORTGAGE", "2005-01-01", 100000.0, "p1"),  # sold to d1 in 2008: open, signal
        ("m_ref", "MORTGAGE", "2019-01-01", 50000.0, "p1"),  # a release cites it
        ("m_self", "MORTGAGE", "2020-01-01", 70000.0, "p1"),  # deed to self, other-name SAT
        ("m_partial", "MORTGAGE", "2021-01-01", None, "p1"),  # partial release only: open
        ("m_far", "MORTGAGE", "2023-06-01", 60000.0, "p3"),  # no release in its county
        ("s_same", "RELEASE", "2015-01-01", None, "p1"),
        ("s_other", "RELEASE", "2022-01-01", None, "p1"),
        ("s_cites", "RELEASE", "2023-01-01", None, "p1"),
        ("p_rel", "PARTIAL_RELEASE", "2022-06-01", None, "p1"),
        ("d_sale", "DEED", "2008-01-01", None, "p1"),
        ("d_self", "DEED", "2021-06-01", None, "p1"),
    ]
    _write(r / "instrument" / "0.parquet", [
        {"instrument_uid": u, "source_id": "zz.recorder", "doc_type": t, "recorded_on": d,
         "principal_amount": a} for u, t, d, a, _ in docs])  # fmt: skip
    _write(r / "instrument_parcel" / "0.parquet",
           [{"instrument_uid": u, "parcel_uid": lot} for u, *_, lot in docs])  # fmt: skip
    names = {"smith": "JOHN A SMITH", "smith2": "SMITH JOHN A", "old": "OLD OWNER CORP",
             "doe": "JANE DOE", "jones": "MARY JONES", "bank": "TESTLENDER SAVINGS BANK",
             "bank2": "OTHERLENDER MORTGAGE CORP", "bank3": "DTLENDER TRUST CO"}  # fmt: skip
    _write(r / "party" / "0.parquet", [
        {"party_id": k, "raw_name": v, "party_kind": "unknown", "org_name_norm": None,
         "address_id": None} for k, v in names.items()])  # fmt: skip
    roles = [("m_payoff", "smith", "borrower"), ("m_open", "smith", "borrower"),
             ("m_sold", "old", "borrower"), ("m_ref", "smith", "borrower"),
             ("m_self", "smith", "borrower"), ("m_partial", "smith", "borrower"),
             ("s_same", "smith2", "borrower"), ("s_other", "doe", "borrower"),
             ("p_rel", "smith", "borrower"), ("d_sale", "smith", "grantee"),
             ("d_self", "smith2", "grantee"), ("m_far", "jones", "borrower"),
             # release_links: the payoff's releasing party is the mortgage's lender
             ("m_payoff", "bank", "lender"), ("s_same", "bank", "lender"),
             ("m_open", "bank2", "lender"), ("m_ref", "bank2", "lender"),
             ("m_self", "bank2", "lender"), ("m_partial", "bank2", "lender")]  # fmt: skip
    _write(
        r / "instrument_party" / "0.parquet",
        [{"instrument_uid": u, "party_id": p, "role": role} for u, p, role in roles],
    )
    _write(r / "instrument_ref" / "0.parquet", [
        {"from_uid": "s_cites", "to_uid": "m_ref", "ref_type": "releases"}])  # fmt: skip


def test_open_mortgages_and_equity(lake: Path, tmp_path: Path) -> None:
    _recorder(lake)
    out = tmp_path / "out"
    result = run(lake, out, ["zz.debts"], ["zz.parcels"], ["zz.recorder"])
    con = duckdb.connect()
    status = dict(con.execute(
        f"SELECT instrument_uid, status FROM '{out.as_posix()}/mortgage_status.parquet'"
    ).fetchall())  # fmt: skip
    assert status == {"m_payoff": "released_parties", "m_open": "open", "m_sold": "open",
                      "m_ref": "released_ref", "m_self": "open", "m_partial": "open",
                      "m_far": "open"}  # fmt: skip
    signal = dict(con.execute(
        f"SELECT instrument_uid, signal FROM '{out.as_posix()}/mortgage_status.parquet' "
        "WHERE signal IS NOT NULL").fetchall())  # fmt: skip
    # A sale is a signal only: m_sold stays open until a release is found.
    assert signal == {"m_sold": "sold_since"}
    row = con.execute(
        "SELECT open_mortgages, open_mortgage_amount, open_mortgages_no_amount, equity_est "
        f"FROM '{out.as_posix()}/debtor_summary.parquet' WHERE debtor_party_id = 'd1'"
    ).fetchone()
    assert row == (4, 370000.0, 1, 130000.0)
    d2 = con.execute(
        "SELECT open_mortgages, mortgages_checked, equity_est "
        f"FROM '{out.as_posix()}/debtor_summary.parquet' WHERE debtor_party_id = 'd2'"
    ).fetchone()
    # p2's county has no recorded lot in the recorder sources: equity is unknown, not 90,000.
    assert d2 == (0, False, None)
    assert result["mortgage_lots_by_status"] == {"open": 5, "released_parties": 1,
                                                 "released_ref": 1}  # fmt: skip
    # d1 only: d2's county has no recorder data, d5's parcel has no assessment.
    assert result["debtors_auto_with_positive_equity"] == 1


def test_deeds_of_trust_count_as_mortgages(lake: Path, tmp_path: Path) -> None:
    """A deed of trust (Utah's security instrument) is netted like a mortgage: open until a
    release is found, closed by a release that cites it."""
    _recorder(lake)
    r = lake / "zz.recorder"
    docs = [("t_open", "DEED_OF_TRUST", "2022-01-01", 25000.0),
            ("t_paid", "DEED_OF_TRUST", "2016-01-01", 40000.0),
            ("t_rec", "RELEASE", "2017-01-01", None)]  # fmt: skip
    _write(r / "instrument" / "1.parquet", [
        {"instrument_uid": u, "source_id": "zz.recorder", "doc_type": t, "recorded_on": d,
         "principal_amount": a} for u, t, d, a in docs])  # fmt: skip
    _write(r / "instrument_parcel" / "1.parquet",
           [{"instrument_uid": u, "parcel_uid": "p1"} for u, *_ in docs])  # fmt: skip
    _write(
        r / "instrument_party" / "1.parquet",
        [{"instrument_uid": u, "party_id": "smith", "role": "borrower"} for u, *_ in docs],
    )
    _write(r / "instrument_ref" / "1.parquet", [
        {"from_uid": "t_rec", "to_uid": "t_paid", "ref_type": "releases"}])  # fmt: skip
    out = tmp_path / "out"
    run(lake, out, ["zz.debts"], ["zz.parcels"], ["zz.recorder"])
    con = duckdb.connect()
    status = dict(con.execute(
        f"SELECT instrument_uid, status FROM '{out.as_posix()}/mortgage_status.parquet'"
    ).fetchall())  # fmt: skip
    assert status["t_open"] == "open" and status["t_paid"] == "released_ref"
    row = con.execute(
        "SELECT open_mortgages, open_mortgage_amount, equity_est "
        f"FROM '{out.as_posix()}/debtor_summary.parquet' WHERE debtor_party_id = 'd1'"
    ).fetchone()
    assert row == (5, 395000.0, 105000.0)  # test_open_mortgages_and_equity's 4 + t_open


def test_debtor_doc_types_limit_parcel_stand_in_debtors(tmp_path: Path) -> None:
    """A recorder index names parcels on deeds and trust deeds too: with parcel_on_lien, only
    the run's debt doc types become a stand-in owner-of debt."""
    lk = tmp_path / "lake"
    d, o = lk / "ut.rec", lk / "ut.parcels"
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": "j1", "source_id": "ut.rec", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2024-01-01", "principal_amount": 500.0},
        {"instrument_uid": "t1", "source_id": "ut.rec", "doc_type": "DEED_OF_TRUST",
         "recorded_on": "2024-02-01", "principal_amount": 200000.0}])  # fmt: skip
    _write(d / "instrument_parcel" / "0.parquet", [
        {"instrument_uid": "j1", "parcel_uid": "pin1"},
        {"instrument_uid": "t1", "parcel_uid": "pin1"}])  # fmt: skip
    _write(d / "instrument_party" / "0.parquet", [
        {"instrument_uid": "t1", "party_id": "b1", "role": "borrower"}])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": "pin1", "situs_address_id": None}])
    out = tmp_path / "out"
    run(lk, out, ["ut.rec"], ["ut.parcels"], parcel_on_lien=True,
        debtor_doc_types={"ut.rec": ["TAX_LIEN_STATE"]})  # fmt: skip
    summary = f"{out.as_posix()}/debtor_summary.parquet"
    con = duckdb.connect()
    s = con.execute(f"SELECT debtor_party_id, liens, open_amount FROM '{summary}'").fetchall()
    assert s == [("owner-of:pin1", 1, 500.0)]


LIEN_COLS = ("lien_uid, parcel_uid, county_fips, status, release_uid, release_problem, "
             "legal_form, creditor, attaches_to, restricted, CAST(amount AS DOUBLE), "
             "amount_basis, statutory_deadline, as_of, CAST(citations AS VARCHAR)")  # fmt: skip


def _lien_status(out: Path) -> dict[str, tuple[Any, ...]]:
    con = duckdb.connect()
    rows = con.execute(
        f"SELECT {LIEN_COLS} FROM '{out.as_posix()}/lien_status.parquet' ORDER BY lien_uid"
    ).fetchall()
    return {r[0]: r[1:] for r in rows}


def test_lien_status_of_recorded_mortgages(lake: Path, tmp_path: Path) -> None:
    _recorder(lake)
    out = tmp_path / "out"
    result = run(lake, out, ["zz.debts"], ["zz.parcels"], ["zz.recorder"])
    on = date(2023, 6, 1)  # as_of: the latest recording in the recorder sources

    def row(lot: str, status: str, release: str | None, amount: float | None,
            cites: list[str]) -> tuple[Any, ...]:  # fmt: skip
        basis = "unknown" if amount is None else "actual"
        cited = json.dumps(cites, separators=(",", ":"))
        return (lot, None, status, release, False, "recorded_mortgage", "any", "property",
                False, amount, basis, None, on, cited)  # fmt: skip

    assert _lien_status(out) == {
        # matched by a release naming the same borrower, and by a release citing it
        "m_payoff": row("p1", "release_matched", "s_same", 300000.0,
                        ["m_payoff", "s_same"]),
        "m_ref": row("p1", "release_matched", "s_cites", 50000.0,
                     ["m_ref", "s_cites"]),
        # no release, and p1's county has releases recorded since 2015: no release found
        "m_open": row("p1", "no_release_found", None, 200000.0, ["m_open"]),
        "m_self": row("p1", "no_release_found", None, 70000.0, ["m_self"]),
        "m_partial": row("p1", "no_release_found", None, None, ["m_partial"]),
        # recorded (2005) before the first release loaded for its county (2015): not loaded
        "m_sold": row("p1", "releases_not_loaded", None, 100000.0, ["m_sold"]),
        # p3's county has no release at all: releases not loaded, never "no release found"
        "m_far": row("p3", "releases_not_loaded", None, 60000.0, ["m_far"]),
    }  # fmt: skip
    assert result["lien_status_by_status"] == {
        "no_release_found": 3,
        "release_matched": 2,
        "releases_not_loaded": 2,
    }
    assert result["lien_status_release_problems"] == 0
    sql = f"SELECT DISTINCT run_id FROM '{out.as_posix()}/lien_status.parquet'"
    run_ids = duckdb.connect().execute(sql).fetchall()
    assert len(run_ids) == 1 and run_ids[0][0].startswith("lien_status.recorded_mortgage@3:")


def test_lien_status_prefers_record_coverage_and_flags_early_releases(
    lake: Path, tmp_path: Path
) -> None:
    _recorder(lake)
    r = lake / "zz.recorder"
    # A release citing a mortgage recorded after it: released, with a release problem.
    _write(r / "instrument" / "1.parquet", [
        {"instrument_uid": u, "source_id": "zz.recorder", "doc_type": t, "recorded_on": d,
         "principal_amount": a}
        for u, t, d, a in (("m_late", "MORTGAGE", "2023-03-01", 10000.0),
                           ("s_early", "RELEASE", "2023-02-01", None))])  # fmt: skip
    _write(r / "instrument_parcel" / "1.parquet", [
        {"instrument_uid": u, "parcel_uid": "p1"} for u in ("m_late", "s_early")])  # fmt: skip
    _write(r / "instrument_ref" / "1.parquet", [
        {"from_uid": "s_early", "to_uid": "m_late", "ref_type": "releases"}])  # fmt: skip
    # Coverage rows win over the interim rule: p3's releases are complete since 2000, p1's
    # only since 2019 (m_open, 2018, is no longer covered).
    _write(r / "record_coverage" / "0.parquet", [
        {"county_fips": c, "record_class": "release", "covered_from": f, "covered_to": None,
         "complete": True, "superseded_at": None}
        for c, f in (("p3", "2000-01-01"), ("p1", "2019-01-01"))])  # fmt: skip
    out = tmp_path / "out"
    result = run(lake, out, ["zz.debts"], ["zz.parcels"], ["zz.recorder"])
    got = {k: v[2:4] for k, v in _lien_status(out).items()}
    assert got == {
        "m_late": ("release_matched", "s_early"),
        "m_payoff": ("release_matched", "s_same"),
        "m_ref": ("release_matched", "s_cites"),
        "m_open": ("releases_not_loaded", None),
        "m_sold": ("releases_not_loaded", None),
        "m_self": ("no_release_found", None),
        "m_partial": ("no_release_found", None),
        "m_far": ("no_release_found", None),
    }  # fmt: skip
    problems = {k for k, v in _lien_status(out).items() if v[4]}
    assert problems == {"m_late"}
    assert result["lien_status_release_problems"] == 1


def test_lien_status_flags_release_signed_by_the_borrower(lake: Path, tmp_path: Path) -> None:
    """A release whose releasing (lender) party is the mortgage's own borrower still matches,
    with release_problem set; a release signed by a lender is not flagged."""
    _recorder(lake)
    r = lake / "zz.recorder"
    _write(r / "party" / "1.parquet", [
        {"party_id": k, "raw_name": v, "party_kind": "unknown", "org_name_norm": None,
         "address_id": None} for k, v in (("bank", "FIRST TEST BANK NA"),)])  # fmt: skip
    _write(r / "instrument_party" / "1.parquet", [
        {"instrument_uid": u, "party_id": p, "role": "lender"}
        for u, p in (("s_same", "smith"), ("s_cites", "bank"))])  # fmt: skip
    out = tmp_path / "out"
    result = run(lake, out, ["zz.debts"], ["zz.parcels"], ["zz.recorder"])
    got = _lien_status(out)
    assert got["m_payoff"][2:5] == ("release_matched", "s_same", True)
    assert got["m_ref"][2:5] == ("release_matched", "s_cites", False)
    assert result["lien_status_release_problems"] == 1


def test_a_deed_of_trust_is_a_mortgage(lake: Path, tmp_path: Path) -> None:
    """A deed of trust (Texas, California) gets the mortgage rules: a release naming its
    borrower closes it; one nothing closes stays open."""
    _recorder(lake)
    r = lake / "zz.recorder"
    _write(r / "instrument" / "1.parquet", [
        {"instrument_uid": u, "source_id": "zz.recorder", "doc_type": t, "recorded_on": d,
         "principal_amount": a} for u, t, d, a in (
            ("dt_paid", "DEED_OF_TRUST", "2024-01-01", 10.0),
            ("rel_dt", "RELEASE", "2024-06-01", None),
            ("dt_open", "DEED_OF_TRUST", "2024-08-01", 20.0))])  # fmt: skip
    _write(
        r / "instrument_parcel" / "1.parquet",
        [{"instrument_uid": u, "parcel_uid": "p1"} for u in ("dt_paid", "rel_dt", "dt_open")],
    )
    _write(r / "instrument_party" / "1.parquet", [
        {"instrument_uid": u, "party_id": "smith", "role": "borrower"}
        for u in ("dt_paid", "rel_dt", "dt_open")]
        # release_links: the release is by the deed of trust's lender
        + [{"instrument_uid": u, "party_id": "bank3", "role": "lender"}
           for u in ("dt_paid", "rel_dt")])  # fmt: skip
    out = tmp_path / "out"
    run(lake, out, ["zz.debts"], ["zz.parcels"], ["zz.recorder"])
    got = _lien_status(out)
    assert got["dt_paid"][2:4] == ("release_matched", "rel_dt")
    assert got["dt_open"][2] == "no_release_found"


def test_condo_unit_mortgages_count_only_for_their_borrower(lake: Path, tmp_path: Path) -> None:
    _recorder(lake)
    r = lake / "zz.recorder"
    extra = [("u_mine", "JOHN A SMITH", 40000.0), ("u_other", "JANE DOE", 900000.0)]
    for name in ("instrument", "instrument_parcel", "instrument_party", "party"):
        rows: list[dict[str, Any]]
        if name == "instrument":
            rows = [
                {
                    "instrument_uid": u,
                    "source_id": "zz.recorder",
                    "doc_type": "MORTGAGE",
                    "recorded_on": "2024-01-01",
                    "principal_amount": a,
                }
                for u, _, a in extra
            ]
        elif name == "instrument_parcel":
            rows = [{"instrument_uid": u, "parcel_uid": "unit1"} for u, _, _ in extra]
        elif name == "instrument_party":
            rows = [
                {"instrument_uid": u, "party_id": f"b_{u}", "role": "borrower"} for u, _, _ in extra
            ]
        else:
            rows = [
                {
                    "party_id": f"b_{u}",
                    "raw_name": n,
                    "party_kind": "unknown",
                    "org_name_norm": None,
                    "address_id": None,
                }
                for u, n, _ in extra
            ]
        _write(r / name / "1.parquet", rows)  # fmt: skip
    _write(
        lake / "zz.links" / "parcel_link" / "0.parquet",
        [{"from_parcel_uid": "unit1", "to_parcel_uid": "p1", "link_type": "condo_unit_of"}],
    )
    out = tmp_path / "out"
    run(lake, out, ["zz.debts"], ["zz.parcels"], ["zz.recorder"], ["zz.links"])
    con = duckdb.connect()
    unit = dict(con.execute(
        f"SELECT instrument_uid, lot_uid FROM '{out.as_posix()}/mortgage_status.parquet' "
        "WHERE via_unit").fetchall())  # fmt: skip
    assert unit == {"u_mine": "unit1", "u_other": "unit1"}
    row = con.execute(
        "SELECT open_mortgages, open_mortgage_amount, equity_est "
        f"FROM '{out.as_posix()}/debtor_summary.parquet' WHERE debtor_party_id = 'd1'"
    ).fetchone()
    # The four open whole-lot mortgages (370,000) plus d1's own unit mortgage; the other
    # unit owner's 900,000 mortgage on the same building is not d1's debt.
    assert row == (5, 410000.0, 90000.0)


def test_street_town_rules_only_when_enabled(tmp_path: Path) -> None:
    lk = tmp_path / "lake"
    d, o = lk / "ct.debts", lk / "ct.parcels"
    _write(d / "address" / "0.parquet", [
        {"address_id": "a1", "line1": "5 ELM ST", "city": "Wilton", "zip5": "06897"},
        {"address_id": "a2", "line1": "9 MILL RD", "city": "Kent", "zip5": None}])  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": "d1", "raw_name": "ANN LEE", "party_kind": "unknown", "org_name_norm": None,
         "address_id": "a1"},
        {"party_id": "d2", "raw_name": "MILL CORP", "party_kind": "org",
         "org_name_norm": "MILL", "address_id": "a2"},
        {"party_id": "d3", "raw_name": "BO RAY", "party_kind": "unknown", "org_name_norm": None,
         "address_id": "a2"}])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{n}", "party_id": f"d{n}", "role": "debtor"} for n in (1, 2, 3)],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{n}", "source_id": "ct.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2025-01-01", "principal_amount": 10.0} for n in (1, 2, 3)])  # fmt: skip
    _write(o / "address" / "0.parquet", [
        {"address_id": "m1", "line1": "5 ELM ST", "city": "WILTON ", "zip5": None},
        {"address_id": "m2", "line1": "9 MILL RD", "city": "KENT", "zip5": None},
        {"address_id": "m3", "line1": "9 MILL RD", "city": "SHARON", "zip5": None}])  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": "o1", "raw_name": "LEE ANN", "party_kind": "unknown", "org_name_norm": None,
         "address_id": "m1"},
        {"party_id": "o2", "raw_name": "MILL CORPORATION", "party_kind": "org",
         "org_name_norm": "MILL", "address_id": "m2"},
        {"party_id": "o3", "raw_name": "RAY BO", "party_kind": "unknown", "org_name_norm": None,
         "address_id": "m3"}])  # fmt: skip
    _write(
        o / "owner_snapshot" / "0.parquet",
        [{"parcel_uid": f"p{n}", "party_id": f"o{n}"} for n in (1, 2, 3)],
    )
    _write(
        o / "parcel" / "0.parquet",
        [{"parcel_uid": f"p{n}", "situs_address_id": None} for n in (1, 2, 3)],
    )
    off = run(lk, tmp_path / "off", ["ct.debts"], ["ct.parcels"])
    # No owner ZIPs: the ZIP rules cannot fire, and without street_town the same street and
    # city is only a review lead (never automatic); another town (BO RAY, Sharon) is none.
    assert off["matches_by_rule"] == {"org_name_street_city": 1, "person_name_street_city": 1}
    assert off["debtors_matched_auto"] == 0
    on = run(lk, tmp_path / "on", ["ct.debts"], ["ct.parcels"], street_town=True)
    # Same street in another town (BO RAY, Sharon) does not match.
    assert on["matches_by_rule"] == {"org_name_street_town": 1, "person_name_street_town": 1}
    assert on["debtors_matched_auto"] == 2


def test_a_lien_that_names_its_parcel_matches_it(lake: Path, tmp_path: Path) -> None:
    _write(lake / "zz.debts" / "instrument_parcel" / "0.parquet", [
        {"instrument_uid": "i4", "parcel_uid": "p3"},  # d4 (a last name only) names p3
        {"instrument_uid": "i3", "parcel_uid": "not-in-the-roll"}])  # fmt: skip
    off = run(lake, tmp_path / "off", ["zz.debts"], ["zz.parcels"])
    assert "lien_names_parcel" not in off["matches_by_rule"]
    on = run(lake, tmp_path / "on", ["zz.debts"], ["zz.parcels"], parcel_on_lien=True)
    assert on["matches_by_rule"]["lien_names_parcel"] == 1
    con = duckdb.connect()
    row = con.execute(
        "SELECT owner_party_id, parcel_uid, decision, debtor_on_roll FROM "
        f"'{(tmp_path / 'on').as_posix()}/matches.parquet' WHERE rule_id = 'lien_names_parcel'"
    ).fetchone()
    # The parcel is matched with no name needed. Its owner on the roll now (MARY JONES) does
    # not carry the debtor's surname (SMITH), so the match is review, not auto
    # (test_a_debt_on_a_parcel_whose_owner_now_is_someone_else_is_only_review).
    assert row == (None, "p3", "review", False)


def test_liens_without_a_named_debtor_are_owed_by_the_parcel_owner(tmp_path: Path) -> None:
    lk = tmp_path / "lake"
    d, o = lk / "pa.liens", lk / "pa.parcels"
    _write(
        d / "instrument" / "0.parquet",
        [
            {
                "instrument_uid": "t1",
                "source_id": "pa.liens",
                "doc_type": "TAX_LIEN_STATE",
                "doc_type_raw": "SCHOOL",
                "recorded_on": "2020-01-01",
                "principal_amount": 500.0,
            },
            {
                "instrument_uid": "t2",
                "source_id": "pa.liens",
                "doc_type": "TAX_LIEN_STATE",
                "doc_type_raw": "SCHOOL (satisfied)",
                "recorded_on": "2019-01-01",
                "principal_amount": 300.0,
            },
            {
                "instrument_uid": "t3",
                "source_id": "pa.liens",
                "doc_type": "TAX_LIEN_STATE",
                "doc_type_raw": "SEWAGE",
                "recorded_on": "2021-01-01",
                "principal_amount": 50.0,
            },
            {
                "instrument_uid": "f1",
                "source_id": "pa.liens",
                "doc_type": "LIS_PENDENS",
                "doc_type_raw": "Mortgage foreclosure filing",
                "recorded_on": "2022-03-01",
                "principal_amount": 150000.0,
            },
        ],
    )
    _write(d / "instrument_parcel" / "0.parquet", [
        {"instrument_uid": "t1", "parcel_uid": "pin1"},
        {"instrument_uid": "t2", "parcel_uid": "pin1"},
        {"instrument_uid": "t3", "parcel_uid": "pin-gone"},
        {"instrument_uid": "f1", "parcel_uid": "pin1"}])  # fmt: skip
    _write(d / "instrument_party" / "0.parquet", [
        {"instrument_uid": "t1", "party_id": "c1", "role": "creditor"}])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": "pin1", "situs_address_id": None}])
    _write(o / "parcel_assessment" / "0.parquet", [
        {"parcel_uid": "pin1", "tax_year": 2025, "appraised_total": 80000.0,
         "assessed_value": None}])  # fmt: skip
    out = tmp_path / "out"
    result = run(lk, out, ["pa.liens"], ["pa.parcels"], parcel_on_lien=True)
    assert result["matches_by_rule"] == {"lien_names_parcel": 3}
    con = duckdb.connect()
    s = con.execute(
        "SELECT debtor_party_id, liens, open_amount, parcels, parcel_value, "
        "foreclosure_filings, last_foreclosure_on::VARCHAR "
        f"FROM '{out.as_posix()}/debtor_summary.parquet'").fetchall()  # fmt: skip
    # The satisfied lien is not open; the lien on a parcel missing from the roll is unmatched;
    # the foreclosure is counted, not added to the open lien amount.
    assert s == [("owner-of:pin1", 2, 500.0, 1, 80000.0, 1, "2022-03-01")]


def test_people_merge_a_debtor_across_liens(lake: Path, tmp_path: Path) -> None:
    """Two liens naming JOHN A SMITH at one address are one person, counted once per parcel."""
    d = lake / "zz.debts"
    _write(d / "party" / "1.parquet", [
        {"party_id": "d6", "raw_name": "SMITH JOHN A", "party_kind": "person",
         "org_name_norm": None, "address_id": "a1"}])  # fmt: skip
    _write(d / "instrument_party" / "1.parquet", [
        {"instrument_uid": "i6", "party_id": "d6", "role": "debtor"}])  # fmt: skip
    _write(d / "instrument" / "1.parquet", [
        {"instrument_uid": "i6", "source_id": "zz.other", "doc_type": "JUDGMENT_LIEN",
         "recorded_on": "2025-02-01", "principal_amount": 50.0}])  # fmt: skip
    out = tmp_path / "out"
    result = run(lake, out, ["zz.debts"], ["zz.parcels"])
    con = duckdb.connect()
    rows = con.execute(
        f"SELECT person_id, judgments_and_liens, open_count, open_amount, parcels, parcel_value,"
        f" sources FROM '{out.as_posix()}/people.parquet' WHERE person_id IN ('d1', 'd6')"
    ).fetchall()  # fmt: skip
    assert rows == [("d1", 2, 2, 150.0, 1, 500000.0, ["zz.debts", "zz.other"])]
    assert result["open_judgments_linked"] == 3  # i1, i6 (John Smith) and i5 (Pat Kim)
    assert result["open_amount_linked_once"] == 650.0


def test_claim_totals_leave_out_compiled_lists(
    lake: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A debt from a compiled list (a pointer) counts in open_amount but not in the claim
    totals; it is counted as a signal instead."""
    d = lake / "zz.debts"
    _write(d / "party" / "1.parquet", [
        {"party_id": "d6", "raw_name": "SMITH JOHN A", "party_kind": "person",
         "org_name_norm": None, "address_id": "a1"},
        {"party_id": "c6", "raw_name": "ZZ COUNTY TREASURER", "party_kind": "org",
         "org_name_norm": "ZZ COUNTY TREASURER", "address_id": None}])  # fmt: skip
    _write(d / "instrument_party" / "1.parquet", [
        {"instrument_uid": "i6", "party_id": "d6", "role": "debtor"},
        {"instrument_uid": "i6", "party_id": "c6", "role": "creditor"}])  # fmt: skip
    _write(d / "instrument" / "1.parquet", [
        {"instrument_uid": "i6", "source_id": "zz.list", "doc_type": "OTHER",
         "recorded_on": "2025-02-01", "principal_amount": 50.0}])  # fmt: skip
    monkeypatch.setattr(resolve, "debt_kinds",
                        lambda: {"zz.list": "tax_delinquency", "zz.debts": "tax_lien"})  # fmt: skip
    out = tmp_path / "out"
    run(lake, out, ["zz.debts"], ["zz.parcels"])
    rows = duckdb.connect().execute(
        f"SELECT person_id, open_count, open_amount, open_claim_count, open_claim_amount, "
        f"open_signal_count FROM '{out.as_posix()}/people.parquet' WHERE person_id = 'd1'"
    ).fetchall()  # fmt: skip
    assert rows == [("d1", 2, 150.0, 1, 100.0, 1)]
    claims = duckdb.connect().execute(
        f"SELECT claim_uid, claim_kind, debt_kind, legal_form, is_claim, CAST(amount AS DOUBLE), "
        f"released, debtor_party_ids, person_ids FROM '{out.as_posix()}/claims.parquet' "
        f"WHERE claim_uid IN ('i1', 'i6') ORDER BY 1"
    ).fetchall()  # fmt: skip
    # One row per debt: i1 a tax lien (a claim), i6 a compiled list (a signal), both d1's.
    assert claims == [
        ("i1", "instrument", "tax_lien", "recorded_lien", True, 100.0, False, ["d1"], ["d1"]),
        (
            "i6",
            "instrument",
            "tax_delinquency",
            "compiled_list",
            False,
            50.0,
            False,
            ["d6"],
            ["d1"],
        ),
    ]
    creditors = duckdb.connect().execute(
        f"SELECT claim_uid, creditor_party_ids, creditor_names FROM "
        f"'{out.as_posix()}/claims.parquet' WHERE claim_uid IN ('i1', 'i6') ORDER BY 1"
    ).fetchall()  # fmt: skip
    # Each lien's creditor of record; i1's creditor c1 has no party row, so no name.
    assert creditors == [("i1", ["c1"], None), ("i6", ["c6"], ["ZZ COUNTY TREASURER"])]


def test_restricted_kinds_stay_out_of_people_runs(
    lake: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A child support warrant (a restricted kind) never reaches debtors, matches or people."""
    d = lake / "zz.debts"
    _write(d / "party" / "1.parquet", [
        {"party_id": "d7", "raw_name": "SMITH JOHN A", "party_kind": "person",
         "org_name_norm": None, "address_id": "a1"}])  # fmt: skip
    _write(d / "instrument_party" / "1.parquet", [
        {"instrument_uid": "i7", "party_id": "d7", "role": "debtor"}])  # fmt: skip
    _write(d / "instrument" / "1.parquet", [
        {"instrument_uid": "i7", "source_id": "zz.support", "doc_type": "STATUTORY_LIEN",
         "recorded_on": "2025-02-01", "principal_amount": 900.0}])  # fmt: skip
    monkeypatch.setattr(
        resolve,
        "debt_kinds",
        lambda: {"zz.support": "child_support_warrant", "zz.debts": "tax_lien"},
    )
    assert resolve.restricted_filter() == " AND i.source_id NOT IN ('zz.support')"
    out = tmp_path / "out"
    run(lake, out, ["zz.debts"], ["zz.parcels"])
    con = duckdb.connect()
    for table in ("matches", "people"):
        text = con.execute(f"SELECT * FROM '{out.as_posix()}/{table}.parquet'").fetchall()
        assert "i7" not in repr(text) and "d7" not in repr(text), table
    rows = con.execute(
        f"SELECT open_count, open_amount FROM '{out.as_posix()}/people.parquet' "
        "WHERE person_id = 'd1'"
    ).fetchall()  # fmt: skip
    assert rows == [(1, 100.0)]


def test_court_judgments_match_businesses_by_county_for_review(tmp_path: Path) -> None:
    lk = tmp_path / "lake"
    c, o = lk / "zz.courts", lk / "zz.parcels"
    _write(c / "party" / "0.parquet", [
        {"party_id": "k1", "raw_name": "ACME HOLDINGS LLC", "party_kind": "org",
         "org_name_norm": "ACME HOLDINGS", "address_id": None},
        {"party_id": "k2", "raw_name": "STERLING", "party_kind": "unknown",
         "org_name_norm": None, "address_id": None}])  # fmt: skip
    _write(c / "case_party" / "0.parquet", [
        {"case_uid": "c1", "party_id": "k1", "role": "debtor"},
        {"case_uid": "c1", "party_id": "k2", "role": "debtor"},
        {"case_uid": "c2", "party_id": "k1", "role": "debtor"}])  # fmt: skip
    _write(c / "judgment" / "0.parquet", [
        {"judgment_uid": "j1", "case_uid": "c1", "source_id": "zz.courts",
         "entered_on": "2020-01-01", "principal": 7000.0, "jurisdiction": "36061"},
        {"judgment_uid": "j2", "case_uid": "c2", "source_id": "zz.courts",
         "entered_on": "2020-01-01", "principal": 9.0, "jurisdiction": "06037"}])  # fmt: skip
    _write(c / "judgment_event" / "0.parquet", [{"judgment_uid": "none", "event": "satisfied"}])
    _write(o / "party" / "0.parquet", [
        {"party_id": "o1", "raw_name": "ACME HOLDINGS L.L.C.", "party_kind": "org",
         "org_name_norm": "ACME HOLDINGS", "address_id": None}])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet", [{"parcel_uid": "36061-1", "party_id": "o1"}])
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": "36061-1", "situs_address_id": None}])
    out = tmp_path / "out"
    result = run(lk, out, ["zz.none"], ["zz.parcels"], court_sources=["zz.courts"])
    m = duckdb.connect().execute(
        f"SELECT debtor_party_id, instrument_uid, rule_id, decision"
        f" FROM '{out.as_posix()}/matches.parquet'").fetchall()  # fmt: skip
    # Same business in the parcel's county: review. The LA judgment (other county) and the
    # surname-only person are never matched.
    assert m == [("k1", "j1", "org_name_county", "review")]
    assert result["debtor_parties"] == 2


def test_docket_names_give_an_idb_judgment_its_full_debtor_name(tmp_path: Path) -> None:
    """The IDB cuts names at ~30 characters; CourtListener's docket of the same court and
    docket number has the full name, and its defendant owes the IDB judgment too."""
    lk = tmp_path / "lake"
    f, cl, o = lk / "us.fjc.idb.civil_judgments", lk / "us.courtlistener.dockets", lk / "zz.p"
    _write(f / "party" / "0.parquet", [
        {"party_id": "cut", "raw_name": "STEINER BROTHER PROPERT", "party_kind": "unknown",
         "org_name_norm": None, "address_id": None},
        {"party_id": "cut2", "raw_name": "OTHER DOCKET HOLDINGS CO", "party_kind": "org",
         "org_name_norm": "OTHER DOCKET HOLDINGS", "address_id": None}])  # fmt: skip
    _write(f / "case_party" / "0.parquet", [
        {"case_uid": "fjc1", "party_id": "cut", "role": "debtor"},
        {"case_uid": "fjc2", "party_id": "cut2", "role": "debtor"}])  # fmt: skip
    _write(f / "court_case" / "0.parquet", [
        {"case_uid": "fjc1", "source_id": "us.fjc.idb.civil_judgments", "court_id": "us.nysd",
         "case_number_norm": "1:1801234"},
        {"case_uid": "fjc2", "source_id": "us.fjc.idb.civil_judgments", "court_id": "us.nysd",
         "case_number_norm": "1:1809999"}])  # fmt: skip
    _write(f / "judgment" / "0.parquet", [
        {"judgment_uid": "j1", "case_uid": "fjc1", "source_id": "us.fjc.idb.civil_judgments",
         "entered_on": "2019-01-01", "principal": 5000.0, "jurisdiction": "36061",
         "judgment_type": "money"},
        {"judgment_uid": "j2", "case_uid": "fjc2", "source_id": "us.fjc.idb.civil_judgments",
         "entered_on": "2019-01-01", "principal": 5.0, "jurisdiction": "36061",
         "judgment_type": "money"}])  # fmt: skip
    _write(f / "judgment_event" / "0.parquet", [{"judgment_uid": "none", "event": "satisfied"}])
    _write(cl / "party" / "0.parquet", [
        {"party_id": "full", "raw_name": "Steiner Brother Properties LLC", "party_kind": "org",
         "org_name_norm": "STEINER BROTHER PROPERTIES", "address_id": None},
        {"party_id": "plt", "raw_name": "Trustees of the Fund", "party_kind": "org",
         "org_name_norm": "TRUSTEES OF THE FUND", "address_id": None},
        {"party_id": "else", "raw_name": "Other Docket Holdings Company", "party_kind": "org",
         "org_name_norm": "OTHER DOCKET HOLDINGS", "address_id": None}])  # fmt: skip
    _write(cl / "case_party" / "0.parquet", [
        {"case_uid": "courtlistener:7", "party_id": "full", "role": "defendant"},
        {"case_uid": "courtlistener:7", "party_id": "plt", "role": "plaintiff"},
        {"case_uid": "courtlistener:8", "party_id": "else", "role": "defendant"}])  # fmt: skip
    _write(cl / "court_case" / "0.parquet", [
        {"case_uid": "courtlistener:7", "source_id": "us.courtlistener.dockets",
         "court_id": "us.nysd", "case_number_norm": "1:1801234"},
        {"case_uid": "courtlistener:8", "source_id": "us.courtlistener.dockets",
         "court_id": "us.nyed", "case_number_norm": "1:1809999"}])  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": "o1", "raw_name": "STEINER BROTHER PROPERTIES L.L.C.", "party_kind": "org",
         "org_name_norm": "STEINER BROTHER PROPERTIES", "address_id": None},
        {"party_id": "o2", "raw_name": "TRUSTEES OF THE FUND", "party_kind": "org",
         "org_name_norm": "TRUSTEES OF THE FUND", "address_id": None},
        {"party_id": "o3", "raw_name": "OTHER DOCKET HOLDINGS COMPANY", "party_kind": "org",
         "org_name_norm": "OTHER DOCKET HOLDINGS", "address_id": None}])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet", [
        {"parcel_uid": "36061-1", "party_id": "o1"}, {"parcel_uid": "36061-2", "party_id": "o2"},
        {"parcel_uid": "36061-3", "party_id": "o3"}])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [
        {"parcel_uid": f"36061-{n}", "situs_address_id": None} for n in (1, 2, 3)])  # fmt: skip
    out = tmp_path / "out"
    courts = ["us.fjc.idb.civil_judgments", "us.courtlistener.dockets"]
    run(lk, out, ["zz.none"], ["zz.p"], court_sources=courts)
    m = duckdb.connect().execute(
        f"SELECT debtor_party_id, instrument_uid, owner_party_id, rule_id"
        f" FROM '{out.as_posix()}/matches.parquet' ORDER BY 1").fetchall()  # fmt: skip
    # The cut name matches nobody; the docket's defendant does, as the IDB judgment's debtor.
    # Its plaintiff owes nothing; cut2 matches by its own (uncut) name, and the docket of
    # another court with the same number lends it nothing.
    assert m == [("cut2", "j2", "o3", "org_name_county"),
                 ("full", "j1", "o1", "org_name_county")]  # fmt: skip
    # Without the docket-name source in the run, only the IDB's own names are debtors.
    run(lk, tmp_path / "out2", ["zz.none"], ["zz.p"], court_sources=courts[:1])
    m2 = (
        duckdb.connect()
        .execute(f"SELECT debtor_party_id FROM '{(tmp_path / 'out2').as_posix()}/matches.parquet'")
        .fetchall()
    )
    assert m2 == [("cut2",)]


def test_garnishment_writs_make_their_defendants_judgment_debtors(
    lake: Path, tmp_path: Path
) -> None:
    w = lake / "zz.writs"
    _write(w / "address" / "0.parquet", [_addr("wa1", "12 MAIN ST", "10001")])
    _write(w / "party" / "0.parquet", [
        {"party_id": "w1", "raw_name": "SMITH, JOHN A", "party_kind": "person",
         "org_name_norm": None, "address_id": "wa1"},
        {"party_id": "w2", "raw_name": "BANK NA", "party_kind": "org",
         "org_name_norm": "BANK", "address_id": None}])  # fmt: skip
    _write(w / "case_party" / "0.parquet", [
        {"case_uid": "k1", "party_id": "w1", "role": "defendant"},
        {"case_uid": "k1", "party_id": "w2", "role": "plaintiff"}])  # fmt: skip
    _write(w / "docket_entry" / "0.parquet", [
        {"case_uid": "k1", "entry_date": "2026-03-02", "source_id": "zz.writs",
         "jurisdiction": "99001"},
        {"case_uid": "k1", "entry_date": "2026-02-01", "source_id": "zz.writs",
         "jurisdiction": "99001"}])  # fmt: skip
    out = tmp_path / "out"
    run(lake, out, ["zz.none"], ["zz.parcels"], writ_sources=["zz.writs"])
    m = duckdb.connect().execute(
        f"SELECT debtor_party_id, instrument_uid, owner_party_id, rule_id"
        f" FROM '{out.as_posix()}/matches.parquet'").fetchall()  # fmt: skip
    assert m == [("w1", "writ:k1", "o1", "person_name_address")]  # the plaintiff is no debtor


def test_a_lien_citing_a_property_address_is_owed_by_that_parcels_owner(
    lake: Path, tmp_path: Path
) -> None:
    c = lake / "zz.charges"
    _write(c / "address" / "0.parquet", [
        _addr("ca1", "300 PARK AVE", "10001"), _addr("ca2", "77 BAY ST", "10001")])  # fmt: skip
    _write(c / "party" / "0.parquet", [
        {"party_id": "pp1", "raw_name": "CITED PROPERTY", "party_kind": "unknown",
         "org_name_norm": None, "address_id": "ca1"},
        {"party_id": "pp2", "raw_name": "CITED PROPERTY", "party_kind": "unknown",
         "org_name_norm": None, "address_id": "ca2"}])  # fmt: skip
    _write(c / "instrument_party" / "0.parquet", [
        {"instrument_uid": "ch1", "party_id": "pp1", "role": "other"},
        {"instrument_uid": "ch2", "party_id": "pp2", "role": "other"}])  # fmt: skip
    _write(
        c / "instrument" / "0.parquet",
        [
            {
                "instrument_uid": u,
                "source_id": "zz.charges",
                "doc_type": "STATUTORY_LIEN",
                "recorded_on": "2026-01-01",
                "principal_amount": 40.0,
            }
            for u in ("ch1", "ch2")
        ],
    )
    out = tmp_path / "out"
    run(lake, out, ["zz.charges"], ["zz.parcels"], parcel_on_lien=True)
    m = duckdb.connect().execute(
        f"SELECT debtor_party_id, instrument_uid, parcel_uid, rule_id"
        f" FROM '{out.as_posix()}/matches.parquet'").fetchall()  # fmt: skip
    # 300 PARK AVE is p1's situs address; 77 BAY ST is only a mailing address, so ch2 names no lot.
    assert m == [("owner-of:p1", "ch1", "p1", "lien_names_parcel")]


def test_defendants_owe_default_judgments_when_no_debtor_is_recorded(
    lake: Path, tmp_path: Path
) -> None:
    c = lake / "zz.county_court"
    _write(c / "address" / "0.parquet", [_addr("ka", "12 MAIN ST", "10001")])
    _write(c / "party" / "0.parquet", [
        {"party_id": "df", "raw_name": "SMITH JOHN A", "party_kind": "person",
         "org_name_norm": None, "address_id": "ka"},
        {"party_id": "pl", "raw_name": "CARD BANK", "party_kind": "org",
         "org_name_norm": "CARD BANK", "address_id": None}])  # fmt: skip
    _write(c / "case_party" / "0.parquet", [
        {"case_uid": "k1", "party_id": "df", "role": "defendant"},
        {"case_uid": "k1", "party_id": "pl", "role": "plaintiff"},
        {"case_uid": "k2", "party_id": "df", "role": "defendant"}])  # fmt: skip
    _write(c / "judgment" / "0.parquet", [
        {"judgment_uid": "jd", "case_uid": "k1", "source_id": "zz.county_court",
         "entered_on": "2026-01-01", "principal": 900.0, "jurisdiction": "99001",
         "judgment_type": "default"},
        {"judgment_uid": "jo", "case_uid": "k2", "source_id": "zz.county_court",
         "entered_on": "2026-01-01", "principal": None, "jurisdiction": "99001",
         "judgment_type": "other"}])  # fmt: skip
    _write(c / "judgment_event" / "0.parquet", [{"judgment_uid": "none", "event": "satisfied"}])
    _write(
        lake / "zz.parcels" / "parcel" / "1.parquet",
        [{"parcel_uid": "99001-9", "situs_address_id": None}],
    )  # puts county 99001 in the owners
    out = tmp_path / "out"
    run(lake, out, ["zz.none"], ["zz.parcels"], court_sources=["zz.county_court"])
    m = duckdb.connect().execute(
        f"SELECT debtor_party_id, instrument_uid, owner_party_id, rule_id"
        f" FROM '{out.as_posix()}/matches.parquet'").fetchall()  # fmt: skip
    # The default judgment's defendant owes it; the plaintiff and the 'other' judgment do not.
    assert m == [("df", "jd", "o1", "person_name_address")]
    # The plaintiff is the default judgment's creditor of record; the 'other' one names none.
    cr = duckdb.connect().execute(
        f"SELECT claim_uid, creditor_party_ids, creditor_names"
        f" FROM '{out.as_posix()}/claims.parquet' ORDER BY 1").fetchall()  # fmt: skip
    assert cr == [("jd", ["pl"], ["CARD BANK"])]


def test_review_queue_labels_name_zip_matches(tmp_path: Path) -> None:
    lk = tmp_path / "lake"
    d, o = lk / "q.debts", lk / "q.parcels"
    cases = [  # debtor address, owner mailing address
        ("12 Main Street", "12 MAIN ST"),  # same address, spelled differently: auto
        ("40 North Oak Avenue Apt 3", "40 N OAK AVE APT 3"),  # same: auto
        ("12 OAK AVE", "12 ELM AVE"),  # same_number
        ("P.O. BOX 55", "9 PINE RD"),  # po_box
        ("1 FAR RD", "77 BAY ST"),  # different
    ]
    names = ["ANN LEE", "BO RAY", "CY DOE", "DI FOX", "ED KAY"]
    _write(
        d / "address" / "0.parquet", [_addr(f"a{i}", c[0], "10001") for i, c in enumerate(cases)]
    )
    _write(
        o / "address" / "0.parquet", [_addr(f"m{i}", c[1], "10001") for i, c in enumerate(cases)]
    )
    _write(d / "party" / "0.parquet", [
        {"party_id": f"d{i}", "raw_name": n, "party_kind": "unknown", "org_name_norm": None,
         "address_id": f"a{i}"} for i, n in enumerate(names)])  # fmt: skip
    owners = [{"party_id": f"o{i}", "raw_name": " ".join(reversed(n.split())),
               "party_kind": "unknown", "org_name_norm": None, "address_id": f"m{i}"}
              for i, n in enumerate(names)]  # fmt: skip
    owners.append(
        {
            "party_id": "o9",
            "raw_name": "KAY ED",
            "party_kind": "unknown",
            "org_name_norm": None,
            "address_id": "m3",
        }
    )  # a second ED KAY in the ZIP
    _write(o / "party" / "0.parquet", owners)
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{i}", "party_id": f"d{i}", "role": "debtor"} for i in range(5)],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{i}", "source_id": "q.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2025-01-01", "principal_amount": 10.0} for i in range(5)])  # fmt: skip
    _write(
        o / "owner_snapshot" / "0.parquet",
        [{"parcel_uid": f"p{p['party_id'][1:]}", "party_id": p["party_id"]} for p in owners],
    )
    _write(
        o / "parcel" / "0.parquet",
        [{"parcel_uid": f"p{p['party_id'][1:]}", "situs_address_id": None} for p in owners],
    )
    out = tmp_path / "out"
    result = run(lk, out, ["q.debts"], ["q.parcels"])
    con = duckdb.connect()
    got = dict(con.execute(
        f"SELECT debtor_party_id, category FROM '{out.as_posix()}/review_queue.parquet' "
        "WHERE owner_party_id <> 'o9'").fetchall())  # fmt: skip
    assert got == {"d2": "same_number", "d3": "po_box", "d4": "different"}
    assert result["review"] == {
        "debtors": 3,
        "debtors_by_category": {"different": 1, "po_box": 1, "same_number": 1},
        "debtors_name_unique_in_zip": 2,  # two owners named ED KAY in 10001
    }  # fmt: skip
    # Street spelling is evened out in the address key, so d0 and d1 are address matches;
    # the review queue itself never accepts anything.
    assert result["matches_by_rule"]["person_name_address"] == 2
    assert result["debtors_matched_auto"] == 2


def test_middle_names_and_suffixes_must_agree(tmp_path: Path) -> None:
    lk = tmp_path / "lake"
    d, o = lk / "s.debts", lk / "s.parcels"
    pairs = [  # debtor name, owner name: each pair at its own address
        ("JOHN A SMITH", "SMITH JOHN A"),  # same person: match
        ("JOHN A SMITH JR", "SMITH JOHN A SR"),  # father and son: no match
        ("ANN B LEE JR", "LEE ANN B"),  # suffix on one side only: match
        ("CY D ROE", "ROE CY E"),  # different middle initial: no match
        ("ED KAY", "KAY ED F"),  # middle initial on one side only: review, never auto
        ("FAY GEE", "GEE FAY HOPE"),  # a full extra middle name: no match
    ]
    _write(
        d / "address" / "0.parquet",
        [_addr(f"a{i}", f"{i + 1} ELM ST", "10001") for i in range(len(pairs))],
    )
    _write(
        o / "address" / "0.parquet",
        [_addr(f"m{i}", f"{i + 1} ELM ST", "10001") for i in range(len(pairs))],
    )
    _write(d / "party" / "0.parquet", [
        {"party_id": f"d{i}", "raw_name": dn, "party_kind": "unknown", "org_name_norm": None,
         "address_id": f"a{i}"} for i, (dn, _) in enumerate(pairs)])  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": f"o{i}", "raw_name": on, "party_kind": "unknown", "org_name_norm": None,
         "address_id": f"m{i}"} for i, (_, on) in enumerate(pairs)])  # fmt: skip
    _write(d / "instrument_party" / "0.parquet", [
        {"instrument_uid": f"i{i}", "party_id": f"d{i}", "role": "debtor"}
        for i in range(len(pairs))])  # fmt: skip
    _write(
        d / "instrument" / "0.parquet",
        [
            {
                "instrument_uid": f"i{i}",
                "source_id": "s.debts",
                "doc_type": "TAX_LIEN_STATE",
                "recorded_on": "2025-01-01",
                "principal_amount": 1.0,
            }
            for i in range(len(pairs))
        ],
    )
    _write(
        o / "owner_snapshot" / "0.parquet",
        [{"parcel_uid": f"p{i}", "party_id": f"o{i}"} for i in range(len(pairs))],
    )
    _write(
        o / "parcel" / "0.parquet",
        [{"parcel_uid": f"p{i}", "situs_address_id": None} for i in range(len(pairs))],
    )
    out = tmp_path / "out"
    run(lk, out, ["s.debts"], ["s.parcels"])
    con = duckdb.connect()
    got = sorted(con.execute(
        f"SELECT debtor_party_id, owner_party_id FROM '{out.as_posix()}/matches.parquet' "
        "WHERE rule_id = 'person_name_address'").fetchall())  # fmt: skip
    assert got == [("d0", "o0"), ("d2", "o2")]
    initial = con.execute(
        f"SELECT debtor_party_id, owner_party_id, decision FROM '{out.as_posix()}/matches.parquet' "
        "WHERE rule_id = 'person_name_initial_address'").fetchall()  # fmt: skip
    assert initial == [("d4", "o4", "review")]
    queued = con.execute(
        f"SELECT debtor_party_id, category, rule_id FROM '{out.as_posix()}/review_queue.parquet'"
    ).fetchall()
    assert ("d4", "middle_initial", "person_name_initial_address") in queued


def test_debtor_doc_types_limit_which_instruments_are_debts(lake: Path, tmp_path: Path) -> None:
    kept = run(lake, tmp_path / "a", ["zz.debts"], ["zz.parcels"],
               debtor_doc_types=["TAX_LIEN_STATE"])  # fmt: skip
    dropped = run(lake, tmp_path / "b", ["zz.debts"], ["zz.parcels"],
                  debtor_doc_types=["FIXTURE_FILING"])  # fmt: skip
    assert kept["debtor_parties"] == 5
    assert dropped["debtor_parties"] == 0 and dropped["matches_by_rule"] == {}


def test_list_sources_names_every_source_a_state_reads(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from equity.matching.resolve import (
        FEDERAL_COURTS,
        FEDERAL_DEBTS,
        STATES,
        TABLES_READ,
        main,
        optional_registries,
        state_sources,
    )

    assert state_sources("NY") == sorted({*STATES["NY"]["debtors"], *STATES["NY"]["owners"],
                                          *STATES["NY"]["record_owners"],
                                          "ny.sos.business", "ny.sos.name_history",
                                          "ny.nyc.acris.real", "ny.sullivan.conveyances",
                                          "ny.nyc.dof.condo_units", "ny.niagara.last_sale",
                                          "us.nynb.rss", "us.nysb.rss", "us.nywb.rss",  # NY bankr.
                                          "us.courtlistener.bankruptcy_dockets",
                                          *STATES["NY"]["courts"], *FEDERAL_DEBTS})  # fmt: skip
    assert set(FEDERAL_COURTS) <= set(STATES["NY"]["courts"])
    assert main(["--state", "TX-TRAVIS", "--list-sources"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got == {"sources": sorted(["tx.statewide.parcels", "tx.travis.cad_roll",
                                      "tx.travis.tax_delinquent",
                                      "us.courtlistener.bankruptcy_dockets",
                                      *STATES["TX-TRAVIS"]["courts"], *FEDERAL_DEBTS,
                                      "us.txeb.rss", "us.txnb.rss", "us.txwb.rss"]),
                   "tables": list(TABLES_READ),
                   "optional_sources": optional_registries("TX-TRAVIS")}  # fmt: skip
    # Optional registries: the national lists plus Texas's own license boards, no others.
    opt = got["optional_sources"]
    assert "us.fmcsa.carrier_census" in opt and "tx.tdlr.licenses" in opt
    assert not any(s.startswith(("ny.", "fl.")) for s in opt)


def test_bankruptcy_screen_flags_debtors_named_in_state_bankruptcy_cases(
    lake: Path, tmp_path: Path
) -> None:
    from equity.matching.bankruptcy import sources_for

    bk = lake / "us.zzb.rss"
    _write(bk / "court_case" / "0.parquet", [
        {"case_uid": "zzb:1", "court_id": "zzb", "case_type": "bk",
         "nature_of_suit": "chapter 7"},
        {"case_uid": "zzb:2", "court_id": "zzb", "case_type": "bk",
         "nature_of_suit": "chapter 13"},
        {"case_uid": "zzb:3", "court_id": "zzb", "case_type": "bk", "nature_of_suit": None},
        {"case_uid": "zzd:9", "court_id": "zzd", "case_type": "cv",
         "nature_of_suit": None}])  # fmt: skip
    _write(bk / "party" / "0.parquet", [
        {"party_id": "b1", "raw_name": "Smith John A", "party_kind": "person",
         "org_name_norm": None},
        {"party_id": "b2", "raw_name": "Acme Holdings, LLC", "party_kind": "org",
         "org_name_norm": "ACME HOLDINGS"},
        {"party_id": "b3", "raw_name": "Mary Jones", "party_kind": "person", "org_name_norm": None},
        {"party_id": "b4", "raw_name": "Pat Kim", "party_kind": "person",
         "org_name_norm": None}])  # fmt: skip
    _write(
        bk / "case_party" / "0.parquet",
        [
            {"case_uid": "zzb:1", "party_id": "b1", "role": "debtor"},
            {"case_uid": "zzb:2", "party_id": "b2", "role": "debtor"},
            {"case_uid": "zzb:3", "party_id": "b3", "role": "debtor"},
            {"case_uid": "zzd:9", "party_id": "b4", "role": "debtor"},
        ],
    )  # civil case: not a bk debtor
    _write(bk / "docket_entry" / "0.parquet", [
        {"case_uid": "zzb:1", "entry_date": "2026-11-01",
         "text": "[Voluntary Petition (Chapter 7)]"},
        {"case_uid": "zzb:1", "entry_date": "2026-11-20",
         "text": "[BNC Certificate of Mailing - Order of Discharge]"},
        {"case_uid": "zzb:2", "entry_date": "2026-11-05",
         "text": "[BNC Certificate of Mailing - Order Dismissing Case]"},
        {"case_uid": "zzb:3", "entry_date": "2026-11-06",
         "text": "[Notice of Order on Trustee's Motion to Dismiss Case]"}])  # fmt: skip
    out = tmp_path / "out"
    result = run(lake, out, ["zz.debts"], ["zz.parcels"], bankruptcy_sources=["us.zzb.rss"])
    flags = {r[0]: r[1:] for r in duckdb.connect().execute(
        f"SELECT debtor_party_id, case_uid, chapter, status, rule_id, decision "
        f"FROM '{out.as_posix()}/bankruptcy_flags.parquet'").fetchall()}  # fmt: skip
    assert flags["d1"] == ("zzb:1", "7", "discharged", "person_name", "review")
    assert flags["d2"] == ("zzb:2", "13", "dismissed", "org_name", "review")
    assert flags["d3"] == (
        "zzb:3",
        None,
        "open",
        "person_name",
        "review",
    )  # a motion is not an order
    assert "d4" not in flags and "d5" not in flags  # SMITH alone; PAT KIM only in a civil case
    assert result["bankruptcy"]["bankruptcy_cases_seen"] == 3
    assert result["bankruptcy"]["people_flagged_by_status"] == {
        "discharged": 1, "dismissed": 1, "open": 1}  # fmt: skip
    assert result["bankruptcy"]["people_with_parcels_flagged"] == 2  # d1, d2 matched owners
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "courts.yaml").write_text(
        "enabled: [ohnb, ohsb, ohnd]\ncourts:\n  OH: [ohnd, ohsd, ohnb, ohsb]\n"
    )
    # The state's enabled feeds, then the national docket history (every state with a court).
    assert sources_for("oh", cfg) == ["us.ohnb.rss", "us.ohsb.rss",
                                      "us.courtlistener.bankruptcy_dockets"]  # fmt: skip
    assert sources_for("ZZ", cfg) == []


def test_bankruptcy_of_a_debtors_company_is_listed_apart_from_the_flags(
    lake: Path, tmp_path: Path
) -> None:
    """JOHN A SMITH (d1) is an officer of SMITH WIDGETS at his own address; the company, not
    he, is in bankruptcy: an affiliate row, no flag on him (the gate reads only flags)."""
    r = lake / "zz.sos"
    _write(r / "business" / "0.parquet", [
        {"sos_id": "W1", "name": "Smith Widgets, Inc.", "status": "Active",
         "jurisdiction": None}])  # fmt: skip
    _write(r / "address" / "0.parquet", [_addr("ra1", "12 MAIN ST", "10001")])
    _write(r / "party" / "0.parquet", [
        {"party_id": "r1", "raw_name": "JOHN A SMITH", "party_kind": "person",
         "org_name_norm": None, "address_id": "ra1"}])  # fmt: skip
    _write(
        r / "business_role" / "0.parquet",
        [{"sos_id": "W1", "party_id": "r1", "role": "officer", "title": "PRESIDENT"}],
    )
    bk = lake / "us.zzb.rss"
    _write(bk / "court_case" / "0.parquet", [
        {"case_uid": "zzb:7", "court_id": "zzb", "case_type": "bk",
         "nature_of_suit": "chapter 11", "filed_on": "2026-10-01"}])  # fmt: skip
    _write(bk / "party" / "0.parquet", [
        {"party_id": "b7", "raw_name": "Smith Widgets Inc", "party_kind": "org",
         "org_name_norm": "SMITH WIDGETS"}])  # fmt: skip
    _write(bk / "case_party" / "0.parquet", [
        {"case_uid": "zzb:7", "party_id": "b7", "role": "debtor"}])  # fmt: skip
    _write(bk / "docket_entry" / "0.parquet", [
        {"case_uid": "zzb:7", "entry_date": "2026-10-01",
         "text": "[Voluntary Petition (Chapter 11)]"}])  # fmt: skip
    out = tmp_path / "out"
    run(lake, out, ["zz.debts"], ["zz.parcels"], registry_sources=["zz.sos"],
        bankruptcy_sources=["us.zzb.rss"])  # fmt: skip
    con = duckdb.connect()
    aff = con.execute(
        f"SELECT debtor_party_id, sos_id, case_uid, chapter, status, rule_id, decision "
        f"FROM '{out.as_posix()}/bankruptcy_affiliates.parquet'").fetchall()  # fmt: skip
    assert aff == [("d1", "W1", "zzb:7", "11", "open", "company_of_debtor", "review")]
    assert con.execute(
        f"SELECT count(*) FROM '{out.as_posix()}/bankruptcy_flags.parquet'"
    ).fetchone() == (0,)


def test_bankruptcy_screen_reads_the_national_docket_history_for_the_state(
    lake: Path, tmp_path: Path
) -> None:
    """CourtListener's dockets count for the run state's bankruptcy courts only. A docket's
    termination date makes a case 'closed', never 'discharged' or 'dismissed'; an RSS docket
    entry on the same case still decides."""
    from equity.matching.bankruptcy import NATIONAL, sources_for, state_courts, state_of_fips
    from equity.matching.resolve import bankruptcy_sources

    nat, rss = lake / NATIONAL[0], lake / "us.mdb.rss"
    _write(nat / "court_case" / "0.parquet", [
        {"case_uid": "mdb:0:25-bk-00001", "court_id": "mdb", "case_type": "bk",
         "nature_of_suit": None, "filed_on": "2025-01-02", "closed_on": None},
        {"case_uid": "mdb:0:20-bk-00002", "court_id": "mdb", "case_type": "bk",
         "nature_of_suit": None, "filed_on": "2020-01-02", "closed_on": "2021-03-01"},
        {"case_uid": "azb:2:25-bk-00003", "court_id": "azb", "case_type": "bk",
         "nature_of_suit": None, "filed_on": "2025-02-03", "closed_on": None},
        {"case_uid": "mdb:0:24-bk-00004", "court_id": "mdb", "case_type": "bk",
         "nature_of_suit": None, "filed_on": "2024-05-06", "closed_on": "2025-02-01"}])  # fmt: skip
    _write(nat / "party" / "0.parquet", [
        {"party_id": "n1", "raw_name": "John A Smith", "party_kind": "person",
         "org_name_norm": None},
        {"party_id": "n2", "raw_name": "Mary Jones aka Mary Kim", "party_kind": "person",
         "org_name_norm": None},
        {"party_id": "n3", "raw_name": "Pat Kim", "party_kind": "person", "org_name_norm": None},
        {"party_id": "n4", "raw_name": "Acme Holdings, LLC", "party_kind": "org",
         "org_name_norm": "ACME HOLDINGS"}])  # fmt: skip
    _write(nat / "case_party" / "0.parquet", [
        {"case_uid": "mdb:0:25-bk-00001", "party_id": "n1", "role": "debtor"},
        {"case_uid": "mdb:0:20-bk-00002", "party_id": "n2", "role": "debtor"},
        {"case_uid": "mdb:0:20-bk-00002", "party_id": "n3", "role": "debtor"},
        {"case_uid": "azb:2:25-bk-00003", "party_id": "n4", "role": "debtor"},
        {"case_uid": "mdb:0:24-bk-00004", "party_id": "n4", "role": "debtor"}])  # fmt: skip
    # The RSS feed saw case 4 too (same case_uid): its chapter and its discharge order.
    _write(rss / "court_case" / "0.parquet", [
        {"case_uid": "mdb:0:24-bk-00004", "court_id": "mdb", "case_type": "bk",
         "nature_of_suit": "chapter 13"}])  # fmt: skip
    _write(rss / "party" / "0.parquet", [
        {"party_id": "r1", "raw_name": "ACME HOLDINGS LLC", "party_kind": "org",
         "org_name_norm": "ACME HOLDINGS"}])  # fmt: skip
    _write(rss / "case_party" / "0.parquet",
           [{"case_uid": "mdb:0:24-bk-00004", "party_id": "r1", "role": "debtor"}])  # fmt: skip
    _write(rss / "docket_entry" / "0.parquet", [
        {"case_uid": "mdb:0:24-bk-00004", "entry_date": "2025-01-20",
         "text": "[Order of Discharge]"}])  # fmt: skip
    sources = ["us.mdb.rss", NATIONAL[0]]
    q = "SELECT debtor_party_id, case_uid, court_id, chapter, status, CAST(filed_on AS VARCHAR), "
    q += "CAST(closed_on AS VARCHAR), rule_id, decision FROM '{}/bankruptcy_flags.parquet'"

    out = tmp_path / "md"
    result = run(lake, out, ["zz.debts"], ["zz.parcels"], bankruptcy_sources=sources,
                 state_fips="24")  # fmt: skip
    flags = sorted(duckdb.connect().execute(q.format(out.as_posix())).fetchall())
    assert flags == [
        ("d1", "mdb:0:25-bk-00001", "mdb", None, "open", "2025-01-02", None, "person_name",
         "review"),
        ("d2", "mdb:0:24-bk-00004", "mdb", "13", "discharged", "2024-05-06", "2025-02-01",
         "org_name", "review"),
        ("d3", "mdb:0:20-bk-00002", "mdb", None, "closed", "2020-01-02", "2021-03-01",
         "person_name", "review"),  # MARY JONES, through the alias split
        ("d5", "mdb:0:20-bk-00002", "mdb", None, "closed", "2020-01-02", "2021-03-01",
         "person_name", "review"),
    ]  # fmt: skip
    assert result["bankruptcy"]["bankruptcy_cases_seen"] == 3  # Arizona's case is not MD's
    assert result["bankruptcy"]["people_flagged_by_status"] == {
        "closed": 2, "discharged": 1, "open": 1}  # fmt: skip

    # Without a run state the national source is read whole.
    out = tmp_path / "all"
    run(lake, out, ["zz.debts"], ["zz.parcels"], bankruptcy_sources=[NATIONAL[0]])
    flags = sorted(duckdb.connect().execute(q.format(out.as_posix())).fetchall())
    assert [(f[0], f[1], f[4]) for f in flags] == [
        ("d1", "mdb:0:25-bk-00001", "open"), ("d2", "azb:2:25-bk-00003", "open"),
        ("d2", "mdb:0:24-bk-00004", "closed"), ("d3", "mdb:0:20-bk-00002", "closed"),
        ("d5", "mdb:0:20-bk-00002", "closed")]  # fmt: skip
    # A state with no bankruptcy court in courts.yaml reads none of the national rows.
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "courts.yaml").write_text("courts:\n  ZZ: [zzd]\n")
    import equity.matching.bankruptcy as bk

    con = duckdb.connect()
    bk.compute_views(con, lake, [NATIONAL[0]], [])
    assert con.execute("SELECT count(*) FROM bk_court_case").fetchone() == (0,)
    # Every mapped state gets the national source, the four without a feed included.
    for st in ("AR", "MD", "NM", "UT"):
        assert bankruptcy_sources(st) == [NATIONAL[0]], st
        assert state_courts(st)
    assert sources_for("ZZ", cfg) == [] and state_courts("ZZ", cfg) == []
    assert state_of_fips("24") == "MD"
    with pytest.raises(KeyError):
        state_of_fips("99")


def test_federal_debt_lists_count_whatever_the_state_doc_type_filter(
    lake: Path, tmp_path: Path
) -> None:
    from equity.matching.resolve import FEDERAL_DEBTS

    sba = lake / FEDERAL_DEBTS[0]
    _write(sba / "address" / "0.parquet", [_addr("sa1", "12 MAIN ST", "10001")])
    _write(sba / "party" / "0.parquet", [
        {"party_id": "s1", "raw_name": "JOHN A SMITH", "party_kind": "person",
         "org_name_norm": None, "address_id": "sa1"}])  # fmt: skip
    _write(sba / "instrument_party" / "0.parquet", [
        {"instrument_uid": "sba1", "party_id": "s1", "role": "debtor"}])  # fmt: skip
    _write(sba / "instrument" / "0.parquet", [
        {"instrument_uid": "sba1", "source_id": FEDERAL_DEBTS[0], "doc_type": "OTHER",
         "recorded_on": "2024-05-01", "principal_amount": 50000.0}])  # fmt: skip
    out = tmp_path / "out"
    run(
        lake, out, ["zz.debts", *FEDERAL_DEBTS], ["zz.parcels"], debtor_doc_types=["JUDGMENT_LIEN"]
    )  # zz.debts are TAX_LIEN_STATE: filtered out
    matches = f"'{out.as_posix()}/matches.parquet'"
    m = duckdb.connect().execute(f"SELECT debtor_party_id, rule_id FROM {matches}").fetchall()
    assert m == [("s1", "person_name_address")]


def test_an_epa_order_match_is_only_ever_for_review(lake: Path, tmp_path: Path) -> None:
    """EPA's list does not say which penalties were paid: the same name at the same address is
    confirmed on any other list, a review match on this one, and nothing of it is totalled."""
    epa = lake / "us.epa.echo.administrative_orders"
    _write(epa / "address" / "0.parquet", [_addr("ea1", "12 MAIN ST", "10001")])
    _write(epa / "party" / "0.parquet", [
        {"party_id": "e1", "raw_name": "JOHN A SMITH", "party_kind": "person",
         "org_name_norm": None, "address_id": "ea1"}])  # fmt: skip
    _write(epa / "instrument_party" / "0.parquet", [
        {"instrument_uid": "epa1", "party_id": "e1", "role": "debtor"}])  # fmt: skip
    _write(epa / "instrument" / "0.parquet", [
        {"instrument_uid": "epa1", "source_id": epa.name, "doc_type": "COURT_ORDER",
         "recorded_on": "2006-05-01", "principal_amount": 50000.0}])  # fmt: skip
    out = tmp_path / "out"
    result = run(lake, out, ["zz.debts", epa.name], ["zz.parcels"])
    found = duckdb.connect().execute(
        "SELECT debtor_party_id, rule_id, decision FROM "
        f"'{out.as_posix()}/matches.parquet' WHERE debtor_party_id IN ('d1', 'e1') ORDER BY 1"
    ).fetchall()  # fmt: skip
    assert found == [("d1", "person_name_address", "auto"),
                     ("e1", "person_name_address", "review")]  # fmt: skip
    kinds = result["open_linked_by_kind"]
    assert isinstance(kinds, dict) and "administrative_order" not in kinds


def test_a_per_source_doc_type_filter_leaves_other_sources_alone(
    lake: Path, tmp_path: Path
) -> None:
    from equity.matching.resolve import doc_type_filter

    out = tmp_path / "out"
    # zz.debts holds only TAX_LIEN_STATE: a filter naming another source keeps all of them.
    result = run(lake, out, ["zz.debts"], ["zz.parcels"],
                 debtor_doc_types={"zz.ucc": ["TAX_LIEN_FEDERAL"]})  # fmt: skip
    assert result["debtors_matched_auto"] == 3  # as with no filter
    run(lake, out, ["zz.debts"], ["zz.parcels"], debtor_doc_types={"zz.debts": ["JUDGMENT_LIEN"]})
    assert duckdb.connect().execute(
        f"SELECT count(*) FROM '{out.as_posix()}/matches.parquet'").fetchone() == (0,)  # fmt: skip
    sql = doc_type_filter({"b.src": ["X"], "a.src": ["Y", "Z"]})
    assert sql == ("AND (i.source_id NOT IN ('a.src', 'b.src') OR (i.source_id = 'a.src' AND "
                   "i.doc_type IN ('Y', 'Z')) OR (i.source_id = 'b.src' AND "
                   "i.doc_type IN ('X')))")  # fmt: skip
    assert doc_type_filter(None) == "" and doc_type_filter([]) == ""


def test_every_mortgage_source_yields_mortgages_on_parcels() -> None:
    """A run's mortgage source must give MORTGAGE (or DEED_OF_TRUST, which equity.matching.equity
    counts as a mortgage) instruments linked to parcels, or equity netting silently does
    nothing for that run (the reason the Florida official-records indexes, which carry no
    parcel ids, are not mortgage sources)."""
    from datetime import UTC, datetime
    from pathlib import Path

    from equity.adapters.base import Fetched
    from equity.adapters.registry import by_source_id
    from equity.matching.resolve import STATES

    fixtures = Path(__file__).parent / "fixtures" / "adapters"
    sources = sorted({s for spec in STATES.values() for s in spec.get("mortgages") or []})
    assert "pa.philadelphia.rtt" in sources
    for sid in sources:
        cls = by_source_id(sid)
        path = sorted((fixtures / sid).glob("*"))[0].resolve()
        rows = list(cls().normalize(Fetched(sid, path.as_uri(), datetime(2026, 12, 31, tzinfo=UTC),
                                            200, path.read_bytes(), "")))  # fmt: skip
        mortgages = {r.row["instrument_uid"] for r in rows
                     if r.table == "instrument"
                     and r.row["doc_type"] in ("MORTGAGE", "DEED_OF_TRUST")}  # fmt: skip
        linked = {r.row["instrument_uid"] for r in rows if r.table == "instrument_parcel"}
        assert mortgages & linked, f"{sid}: no MORTGAGE linked to a parcel in its fixture"


def test_records_that_name_an_owner_fill_parcels_without_roll_owners(tmp_path: Path) -> None:
    """A permit's owner or a deed's grantee names the owner of a lot whose roll has no owner
    names: the latest such record per parcel joins the owners. A roll owner is never displaced,
    and an old non-deed record only reaches review (the lot may have been sold since)."""
    lk = tmp_path / "lake"
    d, o, r, s = lk / "zz.debts", lk / "zz.parcels", lk / "zz.permits", lk / "zz.sales"
    _write(d / "address" / "0.parquet", [
        _addr("da1", "1 A ST", "10001"), _addr("da2", "2 B ST", "10001"),
        _addr("da3", "3 C ST", "10001"), _addr("da4", "4 D ST", "10001")])  # fmt: skip
    names = {"d1": ("ANN LEE", "da1"), "d2": ("BO RAY", "da2"), "d3": ("CY DOE", "da3"),
             "d4": ("EVE FOX", "da4"), "d5": ("OLD OWNER", "da1")}  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "person", "org_name_norm": None,
         "address_id": a} for k, (n, a) in names.items()])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{k}", "party_id": k, "role": "debtor"} for k in names],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{k}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for k in names])  # fmt: skip
    _write(o / "address" / "0.parquet", [
        _addr("s1", "1 A ST", "10001"), _addr("s2", "2 B ST", "10001"),
        _addr("s3", "3 C ST", "10001"), _addr("s4", "4 D ST", "10001"),
        _addr("m4", "40 MAIL RD", "10009")])  # fmt: skip
    _write(
        o / "parcel" / "0.parquet",
        [{"parcel_uid": f"99001-{n:03d}", "situs_address_id": f"s{n}"} for n in range(1, 5)],
    )
    # p4 is the only lot with a roll owner.
    _write(o / "party" / "0.parquet", [
        {"party_id": "o4", "raw_name": "ROLL OWNER", "party_kind": "person",
         "org_name_norm": None, "address_id": "m4"}])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet", [{"parcel_uid": "99001-004", "party_id": "o4"}])
    recs = [  # (instrument, party, name, role, parcel, date, source)
        ("r1", "q1", "LEE ANN", "owner", "99001-001", "2026-03-01", "zz.permits"),
        ("r0", "q0", "OLD OWNER", "owner", "99001-001", "2012-05-01", "zz.permits"),
        ("r2", "q2", "RAY BO", "owner", "99001-002", "2012-05-01", "zz.permits"),
        ("r4", "q4", "FOX EVE", "owner", "99001-004", "2026-03-01", "zz.permits"),
        ("s3", "g3", "DOE CY", "grantee", "99001-0.03", "2009-07-01", "zz.sales"),
        ("s3", "g9", "SELLER NINE", "grantor", "99001-0.03", "2009-07-01", "zz.sales"),
    ]  # fmt: skip
    for src, folder in (("zz.permits", r), ("zz.sales", s)):
        rows = [x for x in recs if x[6] == src]
        _write(folder / "party" / "0.parquet", [
            {"party_id": q, "raw_name": n, "party_kind": "person", "org_name_norm": None,
             "address_id": None} for _, q, n, *_ in rows])  # fmt: skip
        _write(
            folder / "instrument_party" / "0.parquet",
            [{"instrument_uid": i, "party_id": q, "role": role} for i, q, _, role, *_ in rows],
        )
        insts = sorted({(x[0], x[4], x[5]) for x in rows})  # (instrument, parcel, date)
        _write(folder / "instrument" / "0.parquet", [
            {"instrument_uid": i, "source_id": src, "recorded_on": day,
             "doc_type": "DEED" if src == "zz.sales" else "OTHER"}
            for i, _p, day in insts])  # fmt: skip
        _write(
            folder / "instrument_parcel" / "0.parquet",
            [{"instrument_uid": i, "parcel_uid": p} for i, p, _d in insts],
        )
    out = tmp_path / "out"
    run(lk, out, ["zz.debts"], ["zz.parcels"], record_owner_sources=["zz.permits", "zz.sales"])
    m = {row[0]: row[1:] for row in duckdb.connect().execute(
        f"SELECT debtor_party_id, parcel_uid, rule_id, decision, owner_basis "
        f"FROM '{out.as_posix()}/matches.parquet'").fetchall()}  # fmt: skip
    # The latest record on p1 (2026) names the owner; the 2012 one is not an owner any more.
    assert m["d1"] == ("99001-001", "person_name_address", "auto", "record:zz.permits")
    assert "d5" not in m
    # An old permit owner: the lot may have been sold since, so review only.
    assert m["d2"] == ("99001-002", "person_name_address", "review", "record:zz.permits")
    # The latest deed's grantee is the owner of record however old the deed (the sale prints
    # the lot as 99001-0.03: punctuation does not matter); its grantor is not.
    assert m["d3"] == ("99001-003", "person_name_address", "auto", "deed:zz.sales")
    # p4 has a roll owner: a permit naming someone else does not add an owner.
    assert "d4" not in m


def test_a_debtor_living_at_a_nameless_lot_is_a_review_lead(tmp_path: Path) -> None:
    """California rolls publish no owner names: a debtor whose address is a nameless lot's
    property address is a lead (owner or tenant), ranked higher when the roll's homeowner
    exemption says an owner lives there. Lots that share an address, lots with a known owner
    and businesses give no lead."""
    lk = tmp_path / "lake"
    d, o = lk / "zz.debts", lk / "zz.parcels"
    _write(d / "address" / "0.parquet", [
        _addr("a1", "1 HOME ST", "90001"), _addr("a2", "2 RENT ST", "90001"),
        _addr("a3", "3 CONDO WAY", "90001"), _addr("a4", "4 KNOWN ST", "90001")])  # fmt: skip
    people = {"d1": ("ANN LEE", "a1", "person"), "d2": ("BO RAY", "a2", "person"),
              "d3": ("CY DOE", "a3", "person"), "d4": ("EVE FOX", "a4", "person"),
              "d5": ("HOME CORP", "a1", "org")}  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": kind,
         "org_name_norm": "HOME" if kind == "org" else None, "address_id": a}
        for k, (n, a, kind) in people.items()])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{k}", "party_id": k, "role": "debtor"} for k in people],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{k}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for k in people])  # fmt: skip
    _write(o / "address" / "0.parquet", [
        _addr("s1", "1 Home Street", "90001"), _addr("s2", "2 RENT ST", "90001"),
        _addr("s3", "3 CONDO WAY", "90001"), _addr("s4", "4 KNOWN ST", "90001"),
        _addr("m4", "9 MAIL RD", "90002")])  # fmt: skip
    lots = [("06037-1", "s1"), ("06037-2", "s2"), ("06037-3a", "s3"), ("06037-3b", "s3"),
            ("06037-4", "s4")]  # fmt: skip
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": u, "situs_address_id": a} for u, a in lots])
    _write(o / "parcel_assessment" / "0.parquet", [
        {"parcel_uid": "06037-1", "tax_year": 2025, "appraised_total": 1.0, "homestead": False},
        {"parcel_uid": "06037-1", "tax_year": 2026, "appraised_total": 1.0, "homestead": True},
        {"parcel_uid": "06037-2", "tax_year": 2026, "appraised_total": 1.0, "homestead": False},
    ])  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": "o4", "raw_name": "SOMEONE ELSE", "party_kind": "person",
         "org_name_norm": None, "address_id": "m4"}])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet", [{"parcel_uid": "06037-4", "party_id": "o4"}])
    out = tmp_path / "out"
    run(lk, out, ["zz.debts"], ["zz.parcels"])
    con = duckdb.connect()
    m = {row[0]: row[1:] for row in con.execute(
        f"SELECT debtor_party_id, parcel_uid, rule_id, decision "
        f"FROM '{out.as_posix()}/matches.parquet'").fetchall()}  # fmt: skip
    assert m["d1"] == ("06037-1", "person_at_owner_occupied_property", "review")
    assert m["d2"] == ("06037-2", "person_at_property", "review")
    assert "d3" not in m  # two lots at one address: which one is unknown
    assert "d4" not in m  # the lot has a roll owner, someone else
    assert "d5" not in m  # a business at a home address says nothing about the home
    q = dict(con.execute(
        f"SELECT debtor_party_id, category FROM '{out.as_posix()}/review_queue.parquet'"
    ).fetchall())  # fmt: skip
    assert q == {"d1": "at_owner_occupied_property", "d2": "at_property"}


def test_joint_owners_and_trust_settlors_are_matched_by_their_own_names(tmp_path: Path) -> None:
    """Rolls print couples and trusts in one string: each person in it is an owner name. A
    joint owner matches like any owner (auto with the address); a trust's settlor only
    reaches review (the trust, not the person, holds title)."""
    lk = tmp_path / "lake"
    d, o = lk / "zz.debts", lk / "zz.parcels"
    _write(d / "address" / "0.parquet", [_addr("a1", "1 ELM ST", "10001"),
                                         _addr("a2", "2 OAK ST", "10001")])  # fmt: skip
    people = {"d1": ("JANE B SMITH", "a1"), "d2": ("JOHN Q DOE", "a2"),
              "d3": ("JANE SMITH", "a1")}  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "person", "org_name_norm": None,
         "address_id": a} for k, (n, a) in people.items()])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{k}", "party_id": k, "role": "debtor"} for k in people],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{k}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for k in people])  # fmt: skip
    _write(o / "address" / "0.parquet", [_addr("m1", "1 Elm Street", "10001"),
                                         _addr("m2", "2 OAK ST", "10001")])  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": "o1", "raw_name": "SMITH JOHN A & JANE B", "party_kind": "person",
         "org_name_norm": None, "address_id": "m1"},
        {"party_id": "o2", "raw_name": "JOHN Q DOE REVOCABLE TRUST", "party_kind": "org",
         "org_name_norm": "JOHN Q DOE REVOCABLE", "address_id": "m2"}])  # fmt: skip
    _write(
        o / "owner_snapshot" / "0.parquet",
        [{"parcel_uid": "99001-1", "party_id": "o1"}, {"parcel_uid": "99001-2", "party_id": "o2"}],
    )
    _write(
        o / "parcel" / "0.parquet",
        [
            {"parcel_uid": "99001-1", "situs_address_id": None},
            {"parcel_uid": "99001-2", "situs_address_id": None},
        ],
    )
    out = tmp_path / "out"
    run(lk, out, ["zz.debts"], ["zz.parcels"])
    m = {row[0]: row[1:] for row in duckdb.connect().execute(
        f"SELECT debtor_party_id, owner_party_id, rule_id, decision, owner_name_variant "
        f"FROM '{out.as_posix()}/matches.parquet'").fetchall()}  # fmt: skip
    assert m["d1"] == ("o1", "person_name_address", "auto", "joint")
    assert m["d2"] == ("o2", "person_name_address", "review", "trust")
    # JANE SMITH at the same address lacks JANE B SMITH's middle initial: the existing
    # middle-initial rule, review only.
    assert m["d3"] == ("o1", "person_name_initial_address", "review", None)


def test_street_norm_drops_ordinal_suffixes_on_numbered_streets() -> None:
    """88TH ST = 88 ST (approved 2026-11-27); spelled-out numbers (FIRST, from the numbered-
    street words) land on the same key; words that only look like ordinals stay."""
    from equity.matching.review import street_macro

    con = duckdb.connect()
    street_macro(con)

    def norm(s: str) -> str:
        return str(con.execute("SELECT street_norm(?)", [s]).fetchall()[0][0])

    assert norm("12 West 88th Street") == norm("12 W 88 ST") == "12 W 88 ST"
    assert norm("100 1ST AVE") == "100 1 AVE" and norm("7 22ND PL") == "7 22 PL"
    assert norm("5 STH AVE") == "5 STH AVE"
    assert norm("9 FIRST ST") == norm("9 1ST ST") == norm("9 1 ST") == "9 1 ST"
    assert norm("12 Fifth Avenue") == norm("12 5TH AVE") == "12 5 AVE"


def test_a_company_whose_tax_bill_goes_to_a_debtors_home_is_a_review_lead(
    tmp_path: Path,
) -> None:
    """An LLC need name no members, but the roll says where its tax bill goes: a person debtor
    at that address likely runs it, so the company's lots are review leads. Not when the
    address is the company's own lot (a tenant), an office that takes bills for many owners,
    or when the debtor is itself a business."""
    lk = tmp_path / "lake"
    d, o = lk / "zz.debts", lk / "zz.parcels"
    _write(d / "address" / "0.parquet", [
        _addr("a1", "1 HOME ST", "10001"), _addr("a2", "7 FLAT ST", "10001"),
        _addr("a3", "100 MGR PLZ", "10001")])  # fmt: skip
    people = {"d1": ("ANN LEE", "a1", "person"), "d2": ("BO RAY", "a2", "person"),
              "d3": ("CY DOE", "a3", "person"), "d4": ("HOME CORP", "a1", "org")}  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": kind,
         "org_name_norm": "HOME" if kind == "org" else None, "address_id": a}
        for k, (n, a, kind) in people.items()])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{k}", "party_id": k, "role": "debtor"} for k in people],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{k}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for k in people])  # fmt: skip
    _write(o / "address" / "0.parquet", [
        _addr("m1", "1 Home Street", "10001"), _addr("s1", "5 RENTAL AVE", "10001"),
        _addr("s2", "7 FLAT ST", "10001"), _addr("m3", "100 MGR PLZ", "10001"),
        *[_addr(f"s3{i}", f"{i} LOT RD", "10001") for i in range(11)]])  # fmt: skip
    lots = [("p1", "s1"), ("p2", "s2"), *[(f"p3{i}", f"s3{i}") for i in range(11)]]
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": u, "situs_address_id": a} for u, a in lots])
    owners = [("o1", "LEE HOLDINGS LLC", "LEE HOLDINGS", "m1", "p1"),
              ("o2", "FLAT CO LLC", "FLAT CO", "s2", "p2"),
              *[(f"o3{i}", f"CLIENT {i} LLC", f"CLIENT {i}", "m3", f"p3{i}")
                for i in range(11)]]  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "org", "org_name_norm": norm,
         "address_id": a} for k, n, norm, a, _ in owners])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": u, "party_id": k} for k, _, _, _, u in owners])  # fmt: skip
    out = tmp_path / "out"
    run(lk, out, ["zz.debts"], ["zz.parcels"])
    con = duckdb.connect()
    m = con.execute(
        f"SELECT debtor_party_id, owner_party_id, parcel_uid, rule_id, decision "
        f"FROM '{out.as_posix()}/matches.parquet' ORDER BY ALL").fetchall()  # fmt: skip
    assert m == [("d1", "o1", "p1", "person_at_org_owner_mailing", "review")]
    q = dict(con.execute(
        f"SELECT debtor_party_id, category FROM '{out.as_posix()}/review_queue.parquet'"
    ).fetchall())  # fmt: skip
    assert q == {"d1": "at_company_mailing"}


def _mail_run(
    tmp_path: Path, debtors: dict[str, tuple[str, str]], owners: dict[str, tuple[str, str]]
) -> dict[str, str]:
    """Rule by "debtor>owner" for person debtors {id: (name, street)} and company owners
    {id: (name, street the tax bill goes to)}, each owning one lot elsewhere."""
    lk = tmp_path / "lake"
    d, o = lk / "zz.debts", lk / "zz.parcels"
    _write(d / "address" / "0.parquet",
           [_addr(f"a{k}", a, "10001") for k, (_, a) in debtors.items()])  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "unknown", "org_name_norm": None,
         "address_id": f"a{k}"} for k, (n, _) in debtors.items()])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{k}", "party_id": k, "role": "debtor"} for k in debtors],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{k}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for k in debtors])  # fmt: skip
    _write(
        o / "address" / "0.parquet",
        [
            *[_addr(f"m{k}", a, "10001") for k, (_, a) in owners.items()],
            *[_addr(f"s{k}", f"{i + 900} LOT RD", "10001") for i, k in enumerate(owners)],
        ],
    )
    _write(o / "parcel" / "0.parquet",
           [{"parcel_uid": f"p{k}", "situs_address_id": f"s{k}"} for k in owners])  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "org", "org_name_norm": n,
         "address_id": f"m{k}"} for k, (n, _) in owners.items()])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": f"p{k}", "party_id": k} for k in owners])  # fmt: skip
    run(lk, tmp_path / "out", ["zz.debts"], ["zz.parcels"])
    return {f"{a}>{b}": rule for a, b, rule in duckdb.connect().execute(
        f"SELECT debtor_party_id, owner_party_id, rule_id "
        f"FROM '{(tmp_path / 'out').as_posix()}/matches.parquet'").fetchall()}  # fmt: skip


def test_a_mail_drop_links_no_debtor_to_the_companies_there(tmp_path: Path) -> None:
    """Six debtors give one registered agent's building, each a different suite: sharing it
    with a company says nothing. Two people at one home still lead to its company."""
    names = ["ANN LEE", "BO RAY", "CY DOE", "DEE FOX", "ED KAY", "FAY ROE"]
    m = _mail_run(
        tmp_path,
        {**{f"d{i}": (n, f"30 AGENT ST STE {i + 1}") for i, n in enumerate(names)},
         "h1": ("GUS HALE", "1 HOME ST"), "h2": ("IDA HALE", "1 HOME ST")},
        {"o1": ("BLUE SKY LLC", "30 AGENT ST STE 2"), "o2": ("RED BARN LLC", "1 HOME ST")},
    )  # fmt: skip
    assert m == {"h1>o2": "person_at_org_owner_mailing", "h2>o2": "person_at_org_owner_mailing"}


def test_a_building_shared_without_the_unit_needs_a_shared_name(tmp_path: Path) -> None:
    """The debtor prints no unit and the company's bill goes to unit 12: another tenant,
    unless the company's name holds one of the debtor's. The same unit is one address."""
    m = _mail_run(
        tmp_path,
        {"d1": ("ANN LEE", "5 TOWER RD"), "d2": ("BO RAYBURN", "6 TOWER RD"),
         "d3": ("CY DOE", "7 TOWER RD APT 3")},
        {"o1": ("BLUE SKY LLC", "5 TOWER RD APT 12"),
         "o2": ("RAYBURN RENTALS LLC", "6 TOWER RD APT 12"),
         "o3": ("RED BARN LLC", "7 TOWER RD APT 3")},
    )  # fmt: skip
    assert set(m) == {"d2>o2", "d3>o3"}


def test_a_company_mailing_lead_needs_a_person_and_a_company(tmp_path: Path) -> None:
    """A shop or an unnamed tenant is no person; a city or another family's trust is not the
    debtor's company. A trust with the debtor's surname, or a shop's own company, stays."""
    m = _mail_run(
        tmp_path,
        {"d1": ("LUNA NAIL SALON", "1 ELM ST"), "d2": ("UNKNOWN TENANT", "2 ELM ST"),
         "d3": ("CY DOE", "3 ELM ST"), "d4": ("DEE FOX", "4 ELM ST"),
         "d5": ("ED KAYE", "5 ELM ST"), "d6": ("ZORBO CAFE", "6 ELM ST")},
        {"o1": ("BLUE SKY LLC", "1 ELM ST"), "o2": ("RED BARN LLC", "2 ELM ST"),
         "o3": ("CITY OF ELMTOWN", "3 ELM ST"), "o4": ("HART FAMILY TRUST", "4 ELM ST"),
         "o5": ("KAYE FAMILY TRUST", "5 ELM ST"), "o6": ("ZORBO CAFE LLC", "6 ELM ST")},
    )  # fmt: skip
    assert set(m) == {"d5>o5", "d6>o6"}


def test_a_pair_that_matches_under_two_names_keeps_the_same_one_every_run(
    tmp_path: Path,
) -> None:
    """A couple's lien and the couple's lot meet under either name: the first in name order is
    kept, so the review or automatic decision that hangs on it never changes between runs."""
    lk = tmp_path / "lake"
    d, o = lk / "zz.debts", lk / "zz.parcels"
    couple = "ZED ROE & ANN ROE"
    party = {"raw_name": couple, "party_kind": "unknown", "org_name_norm": None}
    _write(d / "address" / "0.parquet", [_addr("a1", "1 ELM ST", "10001")])
    _write(d / "party" / "0.parquet", [{"party_id": "d1", "address_id": "a1", **party}])
    _write(d / "instrument_party" / "0.parquet",
           [{"instrument_uid": "i1", "party_id": "d1", "role": "debtor"}])  # fmt: skip
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": "i1", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0}])  # fmt: skip
    _write(o / "address" / "0.parquet", [_addr("m1", "1 ELM ST", "10001")])
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": "p1", "situs_address_id": "m1"}])
    _write(o / "party" / "0.parquet", [{"party_id": "o1", "address_id": "m1", **party}])
    _write(o / "owner_snapshot" / "0.parquet", [{"parcel_uid": "p1", "party_id": "o1"}])
    run(lk, tmp_path / "out", ["zz.debts"], ["zz.parcels"])
    got = duckdb.connect().execute(
        f"SELECT rule_id, key FROM '{(tmp_path / 'out').as_posix()}/matches.parquet'"
    ).fetchall()  # fmt: skip
    assert got == [("person_name_address", "ANN ROE")]


def test_debtor_aliases_and_joint_debtors_match_by_each_name(tmp_path: Path) -> None:
    """Liens print a sole proprietor with a trade name, a renamed company, or several
    debtors in one string: each name is the debtor's own. An alias is the same debtor (auto
    with the address, one person); one of several joint debtors is liable too, but stays a
    separate person; a trust's settlor only reaches review."""
    lk = tmp_path / "lake"
    d, o = lk / "zz.debts", lk / "zz.parcels"
    _write(d / "address" / "0.parquet", [
        _addr("a1", "1 ELM ST", "10001"), _addr("a2", "2 OAK ST", "10001"),
        _addr("a3", "3 PINE ST", "10001"), _addr("a5", "5 FIR ST", "10001")])  # fmt: skip
    people = {
        "d1": ("SMITH JOHN DBA SMITH PLUMBING", "a1", "unknown", None),
        "d2": ("ACME LLC FKA ACME INC", "a2", "org", "ACME LLC FKA ACME"),
        "d3": ("JOHN & MARY DOE", "a3", "unknown", None),
        "d4": ("JOHN DOE", "a3", "unknown", None),
        "d5": ("JANE ROE REVOCABLE TRUST", "a5", "org", "JANE ROE REVOCABLE TRUST"),
    }
    _write(d / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": kind, "org_name_norm": norm,
         "address_id": a} for k, (n, a, kind, norm) in people.items()])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{k}", "party_id": k, "role": "debtor"} for k in people],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{k}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for k in people])  # fmt: skip
    _write(o / "address" / "0.parquet", [
        _addr("m1", "1 Elm Street", "10001"), _addr("m2", "2 OAK ST", "10001"),
        _addr("m3", "3 PINE ST", "10001"), _addr("m5", "5 FIR ST", "10001")])  # fmt: skip
    owners = [("o1", "JOHN SMITH", "unknown", None, "m1", "p1"),
              ("o2", "ACME INC", "org", "ACME", "m2", "p2"),
              ("o3", "MARY DOE", "unknown", None, "m3", "p3"),
              ("o5", "JANE ROE", "unknown", None, "m5", "p5")]  # fmt: skip
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": u} for *_, u in owners])
    _write(o / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": kind, "org_name_norm": norm,
         "address_id": a} for k, n, kind, norm, a, _ in owners])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": u, "party_id": k} for k, *_, u in owners])  # fmt: skip
    out = tmp_path / "out"
    run(lk, out, ["zz.debts"], ["zz.parcels"])
    con = duckdb.connect()
    m = {(r[0], r[1]): r[2:] for r in con.execute(
        f"SELECT debtor_party_id, owner_party_id, rule_id, decision, debtor_name_variant "
        f"FROM '{out.as_posix()}/matches.parquet'").fetchall()}  # fmt: skip
    assert m[("d1", "o1")] == ("person_name_address", "auto", "alias")
    assert m[("d2", "o2")] == ("org_name_address", "auto", "alias")
    assert m[("d3", "o3")] == ("person_name_address", "auto", "joint")
    assert m[("d5", "o5")] == ("person_name_address", "review", "trust")
    assert ("d4", "o3") not in m  # JOHN DOE is not MARY DOE
    # "JOHN & MARY DOE" is two people rows, each with the lien; John's row is also the
    # JOHN DOE debtor at the same address (d4), so it holds both liens.
    rows = {r[0]: r[1:] for r in con.execute(
        f"SELECT name, judgments_and_liens, parcels "
        f"FROM '{out.as_posix()}/people.parquet'").fetchall()}  # fmt: skip
    assert rows["MARY DOE"] == (1, 1)  # her own lot, through her own name
    assert rows["JOHN DOE"] == (2, 0)  # the joint lien and his own; Mary's lot is not his
    assert "JOHN & MARY DOE" not in rows
    of = con.execute(
        f"SELECT party_id, count(*) FROM '{out.as_posix()}/person_of.parquet' GROUP BY 1"
    ).fetchall()
    assert dict(of)["d3"] == 2


def test_an_address_matches_its_building_without_the_unit(tmp_path: Path) -> None:
    """A lien at "12 MAIN ST APT 3" and a roll at "12 MAIN ST" (or the reverse) are one
    building: with the same name it is the owner (auto). Two different units of a building are
    not one address; they meet only through the name and ZIP (review)."""
    lk = tmp_path / "lake"
    d, o = lk / "zz.debts", lk / "zz.parcels"
    _write(d / "address" / "0.parquet", [
        _addr("a1", "12 MAIN ST APT 3", "10001"), _addr("a2", "20 OAK AVE", "10001"),
        _addr("a3", "30 PINE ST APT 1", "10001"), _addr("a4", "40 ELM ST STE 100", "10001"),
    ])  # fmt: skip
    people = {"d1": ("ANN LEE", "a1", "unknown", None), "d2": ("BO RAY", "a2", "unknown", None),
              "d3": ("CY DOE", "a3", "unknown", None),
              "d4": ("ACME LLC", "a4", "org", "ACME")}  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": kind, "org_name_norm": norm,
         "address_id": a} for k, (n, a, kind, norm) in people.items()])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{k}", "party_id": k, "role": "debtor"} for k in people],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{k}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for k in people])  # fmt: skip
    _write(o / "address" / "0.parquet", [
        _addr("m1", "12 Main Street", "10001"), _addr("m2", "9 MAIL RD", "10002"),
        _addr("s2", "20 OAK AVE #5", "10001"), _addr("m3", "30 PINE ST APT 2", "10001"),
        _addr("m4", "40 ELM ST", "10001")])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [
        {"parcel_uid": "p1"}, {"parcel_uid": "p2", "situs_address_id": "s2"},
        {"parcel_uid": "p3"}, {"parcel_uid": "p4"}])  # fmt: skip
    owners = [("o1", "LEE ANN", "unknown", None, "m1", "p1"),
              ("o2", "BO RAY", "unknown", None, "m2", "p2"),
              ("o3", "CY DOE", "unknown", None, "m3", "p3"),
              ("o4", "ACME LLC", "org", "ACME", "m4", "p4")]  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": kind, "org_name_norm": norm,
         "address_id": a} for k, n, kind, norm, a, _ in owners])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": u, "party_id": k} for k, *_, u in owners])  # fmt: skip
    out = tmp_path / "out"
    run(lk, out, ["zz.debts"], ["zz.parcels"])
    con = duckdb.connect()
    m = {r[0]: r[1:] for r in con.execute(
        f"SELECT debtor_party_id, owner_party_id, rule_id, decision "
        f"FROM '{out.as_posix()}/matches.parquet'").fetchall()}  # fmt: skip
    assert m["d1"] == ("o1", "person_name_address_unit", "auto")
    assert m["d2"] == ("o2", "person_name_address_unit", "auto")
    assert m["d3"] == ("o3", "person_name_zip", "review")
    assert m["d4"] == ("o4", "org_name_address_unit", "auto")


def test_a_nickname_at_the_same_address_is_a_review_lead(tmp_path: Path) -> None:
    """ "BOB SMITH" on a lien and "SMITH ROBERT" on the roll at one address: one person to
    review. Another address, a different formal name, or a different surname gives nothing."""
    lk = tmp_path / "lake"
    d, o = lk / "zz.debts", lk / "zz.parcels"
    _write(d / "address" / "0.parquet", [
        _addr("a1", "1 ELM ST", "10001"), _addr("a2", "2 OAK ST", "10001"),
        _addr("a3", "3 PINE ST", "10001")])  # fmt: skip
    people = {"d1": ("BOB SMITH", "a1"), "d2": ("BILL JONES", "a2"),
              "d3": ("MIKE ROE", "a3")}  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "unknown", "org_name_norm": None,
         "address_id": a} for k, (n, a) in people.items()])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{k}", "party_id": k, "role": "debtor"} for k in people],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{k}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for k in people])  # fmt: skip
    _write(o / "address" / "0.parquet", [
        _addr("m1", "1 Elm Street", "10001"), _addr("m2", "2 OAK ST", "10001"),
        _addr("m3", "3 PINE ST", "10001")])  # fmt: skip
    owners = [("o1", "SMITH ROBERT", "m1", "p1"), ("o2", "JONES ROBERT", "m2", "p2"),
              ("o3", "DOE MICHAEL", "m3", "p3")]  # fmt: skip
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": u} for *_, u in owners])
    _write(o / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "unknown", "org_name_norm": None,
         "address_id": a} for k, n, a, _ in owners])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": u, "party_id": k} for k, *_, u in owners])  # fmt: skip
    out = tmp_path / "out"
    run(lk, out, ["zz.debts"], ["zz.parcels"])
    con = duckdb.connect()
    m = con.execute(
        f"SELECT debtor_party_id, owner_party_id, rule_id, decision "
        f"FROM '{out.as_posix()}/matches.parquet' ORDER BY ALL").fetchall()  # fmt: skip
    # BILL is WILLIAM, not ROBERT; MIKE ROE is not MICHAEL DOE.
    assert m == [("d1", "o1", "person_nickname_address", "review")]
    q = dict(con.execute(
        f"SELECT debtor_party_id, category FROM '{out.as_posix()}/review_queue.parquet'"
    ).fetchall())  # fmt: skip
    assert q == {"d1": "nickname"}


def test_a_one_letter_typo_at_the_same_address_is_a_review_lead(tmp_path: Path) -> None:
    """ "JOHN SMIHT" on a lien and "JOHN SMITH" on the roll at one address: one person to
    review. JOHN and JOAN are two real first names (husband and wife), not a typo; two
    letters off, or another address, gives nothing."""
    lk = tmp_path / "lake"
    d, o = lk / "zz.debts", lk / "zz.parcels"
    _write(d / "address" / "0.parquet", [
        _addr("a1", "1 ELM ST", "10001"), _addr("a2", "2 OAK ST", "10001"),
        _addr("a3", "3 PINE ST", "10001")])  # fmt: skip
    people = {"d1": ("JOHN SMIHT", "a1"), "d2": ("JOAN BAKER", "a2"),
              "d3": ("ANN GARCIA", "a3")}  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "unknown", "org_name_norm": None,
         "address_id": a} for k, (n, a) in people.items()])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{k}", "party_id": k, "role": "debtor"} for k in people],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{k}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for k in people])  # fmt: skip
    _write(o / "address" / "0.parquet", [
        _addr("m1", "1 Elm Street", "10001"), _addr("m2", "2 OAK ST", "10001"),
        _addr("m3", "3 PINE ST", "10001")])  # fmt: skip
    owners = [("o1", "SMITH JOHN", "m1", "p1"), ("o2", "BAKER JOHN", "m2", "p2"),
              ("o3", "GRACIAS ANN", "m3", "p3")]  # fmt: skip
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": u} for *_, u in owners])
    _write(o / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "unknown", "org_name_norm": None,
         "address_id": a} for k, n, a, _ in owners])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": u, "party_id": k} for k, *_, u in owners])  # fmt: skip
    out = tmp_path / "out"
    run(lk, out, ["zz.debts"], ["zz.parcels"])
    con = duckdb.connect()
    m = con.execute(
        f"SELECT debtor_party_id, owner_party_id, rule_id, decision "
        f"FROM '{out.as_posix()}/matches.parquet' ORDER BY ALL").fetchall()  # fmt: skip
    # GARCIA / GRACIAS is two letters off: never a typo, but a surname that differs at one
    # address with the same first name is a name-change lead (person_name_change_address).
    assert m == [("d1", "o1", "person_name_typo_address", "review"),
                 ("d3", "o3", "person_name_change_address", "review")]  # fmt: skip
    q = dict(con.execute(
        f"SELECT debtor_party_id, category FROM '{out.as_posix()}/review_queue.parquet'"
    ).fetchall())  # fmt: skip
    assert q == {"d1": "one_letter", "d3": "name_change"}


def test_every_address_rule_sees_through_units(tmp_path: Path) -> None:
    """A unit counts as its building in every address rule: middle initial, nickname, a
    nameless lot (but not a building of several nameless units, and a unit says nothing
    about the building's homeowner exemption), a company's mailing address, and one person
    across their liens at the unit and at the building."""
    lk = tmp_path / "lake"
    d, o = lk / "zz.debts", lk / "zz.parcels"
    _write(d / "address" / "0.parquet", [
        _addr("a1", "1 ELM ST APT 2", "10001"), _addr("a2", "2 OAK ST #4", "10001"),
        _addr("a3", "3 PINE ST APT 1", "10001"), _addr("a4", "4 FIR ST", "10001"),
        _addr("a5", "5 ASH ST STE 3", "10001"), _addr("a6", "6 BAY ST APT 9", "10001"),
        _addr("a7", "6 BAY ST", "10001")])  # fmt: skip
    people = {"d1": "JOHN A SMITH", "d2": "BOB JONES", "d3": "ANN LEE", "d4": "CY DOE",
              "d5": "EVE FOX", "d6": "GUS HALE", "d7": "GUS HALE"}  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "unknown", "org_name_norm": None,
         "address_id": "a" + k[1]} for k, n in people.items()])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{k}", "party_id": k, "role": "debtor"} for k in people],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{k}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for k in people])  # fmt: skip
    _write(o / "address" / "0.parquet", [
        _addr("m1", "1 ELM ST", "10001"), _addr("m2", "2 OAK ST", "10001"),
        _addr("s3", "3 PINE ST", "10001"), _addr("s4a", "4 FIR ST UNIT 1", "10001"),
        _addr("s4b", "4 FIR ST UNIT 2", "10001"), _addr("m5", "5 ASH ST", "10001"),
        _addr("s5", "50 LOT RD", "10001")])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [
        {"parcel_uid": "p1"}, {"parcel_uid": "p2"}, {"parcel_uid": "p3", "situs_address_id": "s3"},
        {"parcel_uid": "p4a", "situs_address_id": "s4a"},
        {"parcel_uid": "p4b", "situs_address_id": "s4b"},
        {"parcel_uid": "p5", "situs_address_id": "s5"}])  # fmt: skip
    _write(
        o / "parcel_assessment" / "0.parquet",
        [{"parcel_uid": "p3", "tax_year": 2026, "appraised_total": 1.0, "homestead": True}],
    )
    owners = [("o1", "JOHN SMITH", "unknown", None, "m1", "p1"),
              ("o2", "ROBERT JONES", "unknown", None, "m2", "p2"),
              ("o5", "FOX HOLDINGS LLC", "org", "FOX HOLDINGS", "m5", "p5")]  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": kind, "org_name_norm": norm,
         "address_id": a} for k, n, kind, norm, a, _ in owners])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": u, "party_id": k} for k, *_, u in owners])  # fmt: skip
    out = tmp_path / "out"
    run(lk, out, ["zz.debts"], ["zz.parcels"])
    con = duckdb.connect()
    m = {r[0]: r[1:] for r in con.execute(
        f"SELECT debtor_party_id, parcel_uid, rule_id FROM '{out.as_posix()}/matches.parquet'"
    ).fetchall()}  # fmt: skip
    assert m["d1"] == ("p1", "person_name_initial_address")
    assert m["d2"] == ("p2", "person_nickname_address")
    assert m["d3"] == ("p3", "person_at_property")  # the exemption is the building's
    assert "d4" not in m  # two nameless units at that building: which one is unknown
    assert m["d5"] == ("p5", "person_at_org_owner_mailing")
    person = dict(
        con.execute(
            f"SELECT party_id, person_id FROM '{out.as_posix()}/person_of.parquet'"
        ).fetchall()
    )
    assert person["d6"] == person["d7"]  # GUS HALE at the unit and at the building


def test_names_are_split_on_every_side(tmp_path: Path) -> None:
    """Owner strings with a DBA, joint bankruptcy captions and joint deed grantors are split
    like debtor strings: JOHN SMITH meets "SMITH JOHN DBA SMITH RENTALS" on the roll, "JOHN
    SMITH AND JANE SMITH" in a bankruptcy caption and "JOHN SMITH & JANE SMITH" on a deed."""
    lk = tmp_path / "lake"
    d, o, bk, dd = lk / "zz.debts", lk / "zz.parcels", lk / "us.zzb.rss", lk / "zz.deeds"
    _write(d / "address" / "0.parquet", [_addr("a1", "1 ELM ST", "10001")])
    _write(d / "party" / "0.parquet", [
        {"party_id": "d1", "raw_name": "JOHN SMITH", "party_kind": "unknown",
         "org_name_norm": None, "address_id": "a1"}])  # fmt: skip
    _write(d / "instrument_party" / "0.parquet",
           [{"instrument_uid": "i1", "party_id": "d1", "role": "debtor"}])  # fmt: skip
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": "i1", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2025-01-01", "principal_amount": 10.0}])  # fmt: skip
    _write(o / "address" / "0.parquet", [_addr("m1", "1 Elm Street", "10001")])
    _write(o / "party" / "0.parquet", [
        {"party_id": "o1", "raw_name": "SMITH JOHN DBA SMITH RENTALS", "party_kind": "unknown",
         "org_name_norm": None, "address_id": "m1"}])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet", [{"parcel_uid": "p1", "party_id": "o1"}])
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": "p1"}])
    _write(bk / "court_case" / "0.parquet", [
        {"case_uid": "zzb:1", "court_id": "zzb", "case_type": "bk",
         "nature_of_suit": "chapter 7"}])  # fmt: skip
    _write(bk / "party" / "0.parquet", [
        {"party_id": "b1", "raw_name": "John Smith and Jane Smith", "party_kind": "unknown",
         "org_name_norm": None}])  # fmt: skip
    _write(bk / "case_party" / "0.parquet",
           [{"case_uid": "zzb:1", "party_id": "b1", "role": "debtor"}])  # fmt: skip
    _write(
        bk / "docket_entry" / "0.parquet",
        [{"case_uid": "zzb:1", "entry_date": "2026-11-01", "text": "[Voluntary Petition]"}],
    )
    _write(dd / "instrument" / "0.parquet", [
        {"instrument_uid": "k1", "source_id": "zz.deeds", "doc_type": "DEED",
         "recorded_on": "2025-06-01", "consideration": 300000.0}])  # fmt: skip
    _write(dd / "instrument_parcel" / "0.parquet", [{"instrument_uid": "k1", "parcel_uid": "p1"}])
    _write(dd / "party" / "0.parquet", [
        {"party_id": "g1", "raw_name": "JOHN SMITH & JANE SMITH", "party_kind": "unknown",
         "org_name_norm": None, "address_id": None},
        {"party_id": "g2", "raw_name": "ROE RICHARD", "party_kind": "unknown",
         "org_name_norm": None, "address_id": None}])  # fmt: skip
    _write(dd / "instrument_party" / "0.parquet", [
        {"instrument_uid": "k1", "party_id": "g1", "role": "grantor"},
        {"instrument_uid": "k1", "party_id": "g2", "role": "grantee"}])  # fmt: skip
    out = tmp_path / "out"
    run(lk, out, ["zz.debts"], ["zz.parcels"], bankruptcy_sources=["us.zzb.rss"],
        deed_sources=["zz.deeds"])  # fmt: skip
    con = duckdb.connect()
    q = lambda sql: con.execute(sql.replace("OUT", out.as_posix())).fetchall()  # noqa: E731
    assert q(
        "SELECT owner_party_id, rule_id, decision, owner_name_variant FROM 'OUT/matches.parquet'"
    ) == [("o1", "person_name_address", "auto", "alias")]
    assert q("SELECT debtor_party_id, case_uid FROM 'OUT/bankruptcy_flags.parquet'") == [
        ("d1", "zzb:1")]  # fmt: skip
    assert q("SELECT debtor_party_id, deed_uid, rule_id FROM 'OUT/transfer_flags.parquet'") == [
        ("d1", "k1", "on_matched_parcel")]  # fmt: skip


def test_spellings_middle_names_and_spacing_are_review_leads(tmp_path: Path) -> None:
    """At one address: JON / JOHN and ERIK / ERIC (one name spelled two ways), a middle
    name or second surname on one side only, an initial against its middle name, and
    O'BRIEN / OBRIEN or DE LA CRUZ / DELACRUZ are review leads. An initial against a middle
    name with another first letter is not."""
    lk = tmp_path / "lake"
    d, o = lk / "zz.debts", lk / "zz.parcels"
    pairs = {  # debtor, owner, expected rule
        "1": ("JON SMITH", "JOHN SMITH", "person_name_typo_address"),
        "2": ("ERIK HALL", "HALL ERIC", "person_nickname_address"),
        "3": ("PAUL KING", "KING PAUL ANDREW", "person_middle_name_address"),
        "4": ("MARK A WEST", "WEST MARK ALAN", "person_middle_name_address"),
        "5": ("SEAN OBRIEN", "O'BRIEN SEAN", "person_name_spacing_address"),
        "6": ("ROSA DELACRUZ", "DE LA CRUZ ROSA", "person_name_spacing_address"),
        "7": ("LUIS GARCIA", "GARCIA LOPEZ LUIS", "person_middle_name_address"),
        "8": ("AMY J COLE", "COLE AMY KAY", None),
    }
    _write(d / "address" / "0.parquet",
           [_addr(f"a{n}", f"{n} ELM ST", "10001") for n in pairs])  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": f"d{n}", "raw_name": dn, "party_kind": "unknown", "org_name_norm": None,
         "address_id": f"a{n}"} for n, (dn, _, _) in pairs.items()])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{n}", "party_id": f"d{n}", "role": "debtor"} for n in pairs],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{n}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for n in pairs])  # fmt: skip
    _write(o / "address" / "0.parquet",
           [_addr(f"m{n}", f"{n} Elm Street", "10001") for n in pairs])  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": f"o{n}", "raw_name": on, "party_kind": "unknown", "org_name_norm": None,
         "address_id": f"m{n}"} for n, (_, on, _) in pairs.items()])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": f"p{n}", "party_id": f"o{n}"} for n in pairs])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": f"p{n}"} for n in pairs])
    out = tmp_path / "out"
    run(lk, out, ["zz.debts"], ["zz.parcels"])
    m = dict(duckdb.connect().execute(
        f"SELECT debtor_party_id, rule_id FROM '{out.as_posix()}/matches.parquet' "
        f"WHERE decision = 'review'").fetchall())  # fmt: skip
    for n, (_, _, rule) in pairs.items():
        assert m.get(f"d{n}") == rule, n


def test_po_boxes_numbered_streets_company_and_and_no_zip_addresses(tmp_path: Path) -> None:
    """P.O. BOX 12 / POB 12 and 12 FIFTH AVENUE / 12 5TH AVE are one address; SMITH AND SONS
    and SMITH & SONS at one address are one company; an address without a ZIP meets the same
    street and city (review)."""
    lk = tmp_path / "lake"
    d, o = lk / "zz.debts", lk / "zz.parcels"
    _write(d / "address" / "0.parquet", [
        _addr("a1", "P.O. Box 12", "10001"), _addr("a2", "12 Fifth Avenue", "10001"),
        _addr("a3", "40 ELM ST", "10001"),
        {"address_id": "a4", "line1": "3 PINE ST", "city": "Kent", "zip5": None}])  # fmt: skip
    people = {"d1": ("ANN LEE", "unknown", None), "d2": ("BO RAY", "unknown", None),
              "d3": ("SMITH AND SONS INC", "org", "SMITH AND SONS"),
              "d4": ("CY DOE", "unknown", None)}  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": kind, "org_name_norm": norm,
         "address_id": "a" + k[1]} for k, (n, kind, norm) in people.items()])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{k}", "party_id": k, "role": "debtor"} for k in people],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{k}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for k in people])  # fmt: skip
    _write(
        o / "address" / "0.parquet",
        [
            _addr("m1", "POB 12", "10001"),
            _addr("m2", "12 5TH AVE", "10001"),
            _addr("m3", "40 Elm Street", "10001"),
            {"address_id": "m4", "line1": "3 Pine Street", "city": "KENT", "zip5": "06757"},
        ],
    )
    owners = [("o1", "LEE ANN", "unknown", None), ("o2", "RAY BO", "unknown", None),
              ("o3", "SMITH & SONS INC", "org", "SMITH & SONS"),
              ("o4", "DOE CY", "unknown", None)]  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": kind, "org_name_norm": norm,
         "address_id": "m" + k[1]} for k, n, kind, norm in owners])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": "p" + k[1], "party_id": k} for k, *_ in owners])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": "p" + k[1]} for k, *_ in owners])
    out = tmp_path / "out"
    run(lk, out, ["zz.debts"], ["zz.parcels"])
    m = {r[0]: r[1:] for r in duckdb.connect().execute(
        f"SELECT debtor_party_id, rule_id, decision FROM '{out.as_posix()}/matches.parquet'"
    ).fetchall()}  # fmt: skip
    assert m["d1"] == ("person_name_address", "auto")
    assert m["d2"] == ("person_name_address", "auto")
    assert m["d3"] == ("org_name_loose_address", "auto")
    assert m["d4"] == ("person_name_street_city", "review")


def test_list_states_prints_the_given_keys_or_all_for_the_weekly_match(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from equity.matching.resolve import STATES, main

    assert main(["--list-states", "TX-DALLAS", "NV-COUNTIES", "TX-DALLAS"]) == 0
    assert json.loads(capsys.readouterr().out) == ["NV-COUNTIES", "TX-DALLAS"]
    assert main(["--list-states"]) == 0
    assert json.loads(capsys.readouterr().out) == sorted(STATES)
    with pytest.raises(SystemExit):
        main(["--list-states", "NOT-A-STATE"])


def test_name_variants_survive_quotes_inside_a_name() -> None:
    # A nickname in quotes ('FORTUNATO "CHRIS" JR') once broke the variant table read (the
    # CA run, 2026-11-30): the reader guessed no escape for csv.writer's doubled quotes.
    from equity.matching.resolve import name_variant_table

    con = duckdb.connect()
    # The reader guesses from the first rows, so the quoted name comes after 30,000 plain ones.
    con.execute("CREATE TABLE n AS SELECT 'AAA' || lpad(i::VARCHAR, 6, '0') || ' JOHN & JANE' "
                "AS raw FROM range(30000) t(i) UNION ALL SELECT 'SMITH JOHN & JANE' "
                "UNION ALL SELECT 'DE ASIS CECILIA F AND FORTUNATO \"CHRIS\" JR'")  # fmt: skip
    name_variant_table(con, "v", "SELECT raw FROM n")
    got = con.execute("SELECT raw_name, variant FROM v ORDER BY 1, 2").fetchall()
    assert ('DE ASIS CECILIA F AND FORTUNATO "CHRIS" JR', "DE ASIS CECILIA F") in got
    assert ("SMITH JOHN & JANE", "SMITH JANE") in got


def test_tenancy_sql_agrees_with_python() -> None:
    from equity.matching.names import tenancy_tag
    from equity.matching.resolve import tenancy_sql

    raws = ["SMITH JOHN & MARY TEN ENT", "SMITH JOHN & JANE JTWROS", "DOE JANE TEN COM",
            "SMITH MARY L/E", "SMITH JOHN ET UX", "SMITH JOHN & MARY H/W TEN ENT",
            "TICONDEROGA LLC", "JOHN SMITH COMMUNITY PROPERTY", "PLAIN OWNER"]  # fmt: skip
    con = duckdb.connect()
    con.execute("CREATE TABLE t (raw_name VARCHAR)")
    con.executemany("INSERT INTO t VALUES (?)", [[r] for r in raws])
    got = dict(con.execute(f"SELECT raw_name, {tenancy_sql('raw_name')} FROM t").fetchall())
    assert got == {r: tenancy_tag(r) for r in raws}


def test_a_mortgage_borrower_names_a_parcel_the_roll_does_not(tmp_path: Path) -> None:
    """A roll without owner names (06037-1, 06037-2): each mortgage's borrower owned the lot
    when it was recorded. A recent one matches like a roll owner; one older than
    RECORD_OWNER_AUTO_DAYS only reaches review (the lot may have been sold since)."""
    import datetime as dt

    lk = tmp_path / "lake"
    d, o, m = lk / "zz.debts", lk / "zz.parcels", lk / "zz.mortgages"
    _write(d / "address" / "0.parquet", [_addr("a1", "1 ELM ST", "90001"),
                                         _addr("a2", "2 OAK ST", "90001")])  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": f"d{n}", "raw_name": nm, "party_kind": "unknown", "org_name_norm": None,
         "address_id": f"a{n}"} for n, nm in ((1, "ANN LEE"), (2, "BO RAY"))])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{n}", "party_id": f"d{n}", "role": "debtor"} for n in (1, 2)],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{n}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for n in (1, 2)])  # fmt: skip
    _write(o / "address" / "0.parquet", [_addr("s1", "1 Elm Street", "90001"),
                                         _addr("s2", "2 OAK ST", "90001")])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [
        {"parcel_uid": "06037-1", "situs_address_id": "s1"},
        {"parcel_uid": "06037-2", "situs_address_id": "s2"}])  # fmt: skip
    recent = (dt.datetime.now(dt.UTC).date() - dt.timedelta(days=30)).isoformat()
    _write(m / "instrument" / "0.parquet", [
        {"instrument_uid": "k1", "source_id": "zz.mortgages", "doc_type": "MORTGAGE",
         "recorded_on": recent, "principal_amount": 100.0},
        {"instrument_uid": "k2", "source_id": "zz.mortgages", "doc_type": "MORTGAGE",
         "recorded_on": "2015-01-01", "principal_amount": 100.0}])  # fmt: skip
    _write(m / "instrument_parcel" / "0.parquet", [
        {"instrument_uid": "k1", "parcel_uid": "06037-1"},
        {"instrument_uid": "k2", "parcel_uid": "06037-2"}])  # fmt: skip
    _write(m / "party" / "0.parquet", [
        {"party_id": "b1", "raw_name": "LEE ANN", "party_kind": "unknown",
         "org_name_norm": None, "address_id": None},
        {"party_id": "b2", "raw_name": "RAY BO", "party_kind": "unknown",
         "org_name_norm": None, "address_id": None},
        {"party_id": "l1", "raw_name": "TEST BANK NA", "party_kind": "org",
         "org_name_norm": "TEST BANK", "address_id": None}])  # fmt: skip
    _write(m / "instrument_party" / "0.parquet", [
        {"instrument_uid": "k1", "party_id": "b1", "role": "borrower"},
        {"instrument_uid": "k1", "party_id": "l1", "role": "lender"},
        {"instrument_uid": "k2", "party_id": "b2", "role": "borrower"}])  # fmt: skip
    out = tmp_path / "out"
    run(lk, out, ["zz.debts"], ["zz.parcels"], record_owner_sources=["zz.mortgages"])
    m_ = {r[0]: r[1:] for r in duckdb.connect().execute(
        f"SELECT debtor_party_id, parcel_uid, rule_id, decision, owner_basis "
        f"FROM '{out.as_posix()}/matches.parquet'").fetchall()}  # fmt: skip
    assert m_["d1"] == ("06037-1", "person_name_address", "auto", "mortgage:zz.mortgages")
    assert m_["d2"] == ("06037-2", "person_name_address", "review", "mortgage:zz.mortgages")


def test_a_debtor_who_moved_reaches_the_new_home(tmp_path: Path) -> None:
    """JOHN KING's lien is at 1 OLD RD, which he sold (the deed's seller, mailing 5 NEW ST):
    KING JOHN who owns 5 NEW ST is a review lead. ANN LEE's lien is at 9 A ST; her rental's
    roll mailed to 9 A ST one year and 8 B ST the next, so her home at 8 B ST is a lead too.
    A same-named owner at an address no record ties to the lien's address is none."""
    lk = tmp_path / "lake"
    d, o, dd = lk / "zz.debts", lk / "zz.parcels", lk / "zz.deeds"
    _write(d / "address" / "0.parquet", [_addr("a1", "1 OLD RD", "10001"),
                                         _addr("a2", "9 A ST", "10001")])  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": f"d{n}", "raw_name": nm, "party_kind": "unknown", "org_name_norm": None,
         "address_id": f"a{n}"} for n, nm in ((1, "JOHN KING"), (2, "ANN LEE"))])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{n}", "party_id": f"d{n}", "role": "debtor"} for n in (1, 2)],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{n}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for n in (1, 2)])  # fmt: skip
    _write(o / "address" / "0.parquet", [
        _addr("old", "1 OLD RD", "10001"), _addr("new", "5 NEW ST", "20002"),
        _addr("buyer", "70 FAR AVE", "10009"), _addr("ra", "9 A ST", "10001"),
        _addr("rb", "8 B ST", "20002"), _addr("rent", "3 RENT RD", "10001"),
        _addr("other", "44 ELSE ST", "10001")])  # fmt: skip
    rows = [
        ("b1", "TESTOWNER BUYER", "buyer", "36001-1"),
        ("k1", "KING JOHN", "new", "36001-2"),
        ("l1", "LEE ANN", "ra", "36001-3"),
        ("l2", "LEE ANN", "rb", "36001-3"),
        ("l3", "LEE ANN", "rb", "36001-4"),
        ("k2", "KING JOHN", "other", "36001-5"),
    ]
    _write(o / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "unknown", "org_name_norm": None,
         "address_id": a} for k, n, a, _ in rows])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": u, "party_id": k} for k, _, _, u in rows])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [
        {"parcel_uid": "36001-1", "situs_address_id": "old"},
        {"parcel_uid": "36001-2", "situs_address_id": "new"},
        {"parcel_uid": "36001-3", "situs_address_id": "rent"},
        {"parcel_uid": "36001-4", "situs_address_id": "rb"},
        {"parcel_uid": "36001-5", "situs_address_id": "other"}])  # fmt: skip
    _write(dd / "address" / "0.parquet", [_addr("g", "5 New Street", "20002")])
    _write(dd / "instrument" / "0.parquet", [
        {"instrument_uid": "k9", "source_id": "zz.deeds", "doc_type": "DEED",
         "recorded_on": "2025-06-01", "consideration": 300000.0}])  # fmt: skip
    _write(dd / "instrument_parcel" / "0.parquet",
           [{"instrument_uid": "k9", "parcel_uid": "36001-1"}])  # fmt: skip
    _write(dd / "party" / "0.parquet", [
        {"party_id": "g1", "raw_name": "KING JOHN", "party_kind": "unknown",
         "org_name_norm": None, "address_id": "g"}])  # fmt: skip
    _write(dd / "instrument_party" / "0.parquet",
           [{"instrument_uid": "k9", "party_id": "g1", "role": "grantor"}])  # fmt: skip
    out = tmp_path / "out"
    run(lk, out, ["zz.debts"], ["zz.parcels"], record_owner_sources=["zz.deeds"])
    m = {(r[0], r[1]): r[2:] for r in duckdb.connect().execute(
        f"SELECT debtor_party_id, owner_party_id, rule_id, decision "
        f"FROM '{out.as_posix()}/matches.parquet'").fetchall()}  # fmt: skip
    assert m[("d1", "k1")] == ("person_name_former_address", "review")  # 5 NEW ST
    assert m[("d2", "l1")] == ("person_name_address", "auto")  # the rental's old-year record
    assert m[("d2", "l3")] == ("person_name_former_address", "review")  # her home, 8 B ST
    assert m[("d1", "k2")][0] != "person_name_former_address"  # no record ties 44 ELSE ST


def test_nickname_initials_and_spacing_together_are_a_review_lead(tmp_path: Path) -> None:
    """No single rule meets "BOB A SMITH" and "SMITH ROBERT" (a nickname and an initial) or
    "BILL O BRIEN" and "OBRIEN WILLIAM" (a nickname and spacing); read all at once they agree.
    JOHN A KING and JOHN B KING (two middle initials) never do."""
    lk = tmp_path / "lake"
    d, o = lk / "zz.debts", lk / "zz.parcels"
    pairs = {"1": ("BOB A SMITH", "SMITH ROBERT", "person_loose_name_address"),
             "2": ("BILL O BRIEN", "OBRIEN WILLIAM", "person_loose_name_address"),
             "3": ("JOHN A KING", "KING JOHN B", None)}  # fmt: skip
    _write(d / "address" / "0.parquet",
           [_addr(f"a{n}", f"{n} ELM ST", "10001") for n in pairs])  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": f"d{n}", "raw_name": dn, "party_kind": "unknown", "org_name_norm": None,
         "address_id": f"a{n}"} for n, (dn, _, _) in pairs.items()])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{n}", "party_id": f"d{n}", "role": "debtor"} for n in pairs],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{n}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for n in pairs])  # fmt: skip
    _write(o / "address" / "0.parquet",
           [_addr(f"m{n}", f"{n} Elm Street", "10001") for n in pairs])  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": f"o{n}", "raw_name": on, "party_kind": "unknown", "org_name_norm": None,
         "address_id": f"m{n}"} for n, (_, on, _) in pairs.items()])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": f"p{n}", "party_id": f"o{n}"} for n in pairs])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": f"p{n}"} for n in pairs])
    out = tmp_path / "out"
    run(lk, out, ["zz.debts"], ["zz.parcels"])
    m = dict(duckdb.connect().execute(
        f"SELECT debtor_party_id, rule_id FROM '{out.as_posix()}/matches.parquet' "
        f"WHERE rule_id <> 'person_name_zip'").fetchall())  # fmt: skip
    for n, (_, _, rule) in pairs.items():
        assert m.get(f"d{n}") == rule, n


def test_a_new_surname_at_the_same_address_is_a_review_lead(tmp_path: Path) -> None:
    """JANE SMITH's lien and JANE DOE on the roll at one address: a name change (review).
    MARY SMITH at JOHN SMITH's address is a household, not a name change."""
    lk = tmp_path / "lake"
    d, o = lk / "zz.debts", lk / "zz.parcels"
    pairs = {"1": ("JANE SMITH", "DOE JANE", "person_name_change_address"),
             "2": ("JOHN SMITH", "SMITH MARY", None),
             # JACKSON is a first name too, but more often a surname: relatives.
             "3": ("ZORVAN JACKSON", "JACKSON ERIC", None)}  # fmt: skip
    _write(d / "address" / "0.parquet",
           [_addr(f"a{n}", f"{n} ELM ST", "10001") for n in pairs])  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": f"d{n}", "raw_name": dn, "party_kind": "unknown", "org_name_norm": None,
         "address_id": f"a{n}"} for n, (dn, _, _) in pairs.items()])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{n}", "party_id": f"d{n}", "role": "debtor"} for n in pairs],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{n}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for n in pairs])  # fmt: skip
    _write(o / "address" / "0.parquet",
           [_addr(f"m{n}", f"{n} Elm Street", "10001") for n in pairs])  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": f"o{n}", "raw_name": on, "party_kind": "unknown", "org_name_norm": None,
         "address_id": f"m{n}"} for n, (_, on, _) in pairs.items()])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": f"p{n}", "party_id": f"o{n}"} for n in pairs])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": f"p{n}"} for n in pairs])
    out = tmp_path / "out"
    run(lk, out, ["zz.debts"], ["zz.parcels"])
    m = dict(
        duckdb.connect()
        .execute(f"SELECT debtor_party_id, rule_id FROM '{out.as_posix()}/matches.parquet'")
        .fetchall()
    )
    assert m.get("d1") == "person_name_change_address"
    assert m.get("d2") is None
    assert m.get("d3") is None


def test_two_independent_kinds_of_review_evidence_make_one_strong_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """JOHN KING's lien is at 1 OLD RD (he sold it: the deed's seller mails at 5 NEW ST), and
    KING JOHN owns 5 NEW ST in the same ZIP. Name + ZIP (place) and a former address are two
    independent kinds of evidence: one automatic link. ANN LEE has only name + ZIP: review."""
    lk = tmp_path / "lake"
    d, o, dd = lk / "zz.debts", lk / "zz.parcels", lk / "zz.deeds"
    _write(d / "address" / "0.parquet", [_addr("a1", "1 OLD RD", "10001"),
                                         _addr("a2", "2 ANY RD", "10001")])  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": f"d{n}", "raw_name": nm, "party_kind": "unknown", "org_name_norm": None,
         "address_id": f"a{n}"} for n, nm in ((1, "JOHN KING"), (2, "ANN LEE"))])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{n}", "party_id": f"d{n}", "role": "debtor"} for n in (1, 2)],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{n}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for n in (1, 2)])  # fmt: skip
    _write(o / "address" / "0.parquet", [
        _addr("old", "1 OLD RD", "10001"), _addr("new", "5 NEW ST", "10001"),
        _addr("buyer", "70 FAR AVE", "10009"), _addr("ann", "9 ELSE ST", "10001")])  # fmt: skip
    rows = [("b1", "TESTOWNER BUYER", "buyer", "36001-1"), ("k1", "KING JOHN", "new", "36001-2"),
            ("l1", "LEE ANN", "ann", "36001-3")]  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "unknown", "org_name_norm": None,
         "address_id": a} for k, n, a, _ in rows])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": u, "party_id": k} for k, _, _, u in rows])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [
        {"parcel_uid": "36001-1", "situs_address_id": "old"},
        {"parcel_uid": "36001-2", "situs_address_id": "new"},
        {"parcel_uid": "36001-3", "situs_address_id": "ann"}])  # fmt: skip
    _write(dd / "address" / "0.parquet", [_addr("g", "5 New Street", "10001")])
    _write(dd / "instrument" / "0.parquet", [
        {"instrument_uid": "k9", "source_id": "zz.deeds", "doc_type": "DEED",
         "recorded_on": "2025-06-01", "consideration": 300000.0}])  # fmt: skip
    _write(dd / "instrument_parcel" / "0.parquet",
           [{"instrument_uid": "k9", "parcel_uid": "36001-1"}])  # fmt: skip
    _write(dd / "party" / "0.parquet", [
        {"party_id": "g1", "raw_name": "KING JOHN", "party_kind": "unknown",
         "org_name_norm": None, "address_id": "g"}])  # fmt: skip
    _write(dd / "instrument_party" / "0.parquet",
           [{"instrument_uid": "k9", "party_id": "g1", "role": "grantor"}])  # fmt: skip
    out = tmp_path / "out"
    run(lk, out, ["zz.debts"], ["zz.parcels"], record_owner_sources=["zz.deeds"])
    m = {r[0]: r[1:] for r in duckdb.connect().execute(
        f"SELECT debtor_party_id, rule_id, decision, corroborated_by "
        f"FROM '{out.as_posix()}/matches.parquet'").fetchall()}  # fmt: skip
    assert m["d1"] == ("person_name_zip", "auto", ["former_address", "place"])
    assert m["d2"] == ("person_name_zip", "review", None)
    # On a list that never says which debts were paid, no evidence lifts the link.
    monkeypatch.setattr("equity.matching.resolve.REVIEW_ONLY_DEBTS", ["zz.debts"])
    run(lk, out, ["zz.debts"], ["zz.parcels"], record_owner_sources=["zz.deeds"])
    assert duckdb.connect().execute(
        f"SELECT DISTINCT decision, corroborated_by FROM '{out.as_posix()}/matches.parquet'"
    ).fetchall() == [("review", None)]  # fmt: skip


def test_an_estate_reaches_the_deceased_debtor_for_review(tmp_path: Path) -> None:
    """The roll prints the parcel's owner as "ESTATE OF JOHN SMITH": a lien against JOHN SMITH
    at its address is a review lead (the estate, not the person, holds title now)."""
    lk = tmp_path / "lake"
    d, o = lk / "zz.debts", lk / "zz.parcels"
    _write(d / "address" / "0.parquet", [_addr("a1", "1 ELM ST", "10001")])
    _write(d / "party" / "0.parquet", [
        {"party_id": "d1", "raw_name": "JOHN SMITH", "party_kind": "unknown",
         "org_name_norm": None, "address_id": "a1"}])  # fmt: skip
    _write(d / "instrument_party" / "0.parquet",
           [{"instrument_uid": "i1", "party_id": "d1", "role": "debtor"}])  # fmt: skip
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": "i1", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0}])  # fmt: skip
    _write(o / "address" / "0.parquet", [_addr("m1", "1 Elm Street", "10001")])
    _write(o / "party" / "0.parquet", [
        {"party_id": "o1", "raw_name": "ESTATE OF JOHN SMITH", "party_kind": "unknown",
         "org_name_norm": None, "address_id": "m1"}])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet", [{"parcel_uid": "p1", "party_id": "o1"}])
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": "p1"}])
    out = tmp_path / "out"
    run(lk, out, ["zz.debts"], ["zz.parcels"])
    assert duckdb.connect().execute(
        f"SELECT rule_id, decision, owner_name_variant "
        f"FROM '{out.as_posix()}/matches.parquet'").fetchall() == [
        ("person_name_address", "review", "estate")]  # fmt: skip


def test_the_owner_on_the_lien_date_is_reached_after_a_sale(tmp_path: Path) -> None:
    """JOHN KING bought 1 OLD RD (deed 2020) and sold it (deed 2025) to a buyer; his lien was
    recorded in 2023, at 1 OLD RD: on that date he owned it (review: sold since). ANN LEE's
    lien (2019) predates her deed (2020): she did not own it then."""
    lk = tmp_path / "lake"
    d, o, dd = lk / "zz.debts", lk / "zz.parcels", lk / "zz.deeds"
    _write(d / "address" / "0.parquet", [_addr("a1", "1 OLD RD", "10001"),
                                         _addr("a2", "2 NEW RD", "10001")])  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": f"d{n}", "raw_name": nm, "party_kind": "unknown", "org_name_norm": None,
         "address_id": f"a{n}"} for n, nm in ((1, "JOHN KING"), (2, "ANN LEE"))])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{n}", "party_id": f"d{n}", "role": "debtor"} for n in (1, 2)],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": "i1", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2023-05-01", "principal_amount": 10.0},
        {"instrument_uid": "i2", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2019-05-01", "principal_amount": 10.0}])  # fmt: skip
    _write(o / "address" / "0.parquet", [_addr("s1", "1 OLD RD", "10001"),
                                         _addr("s2", "2 NEW RD", "10001"),
                                         _addr("bm", "70 FAR AVE", "10009")])  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": "b1", "raw_name": "TESTOWNER BUYER", "party_kind": "unknown",
         "org_name_norm": None, "address_id": "bm"},
        {"party_id": "b2", "raw_name": "TESTOWNER OTHER", "party_kind": "unknown",
         "org_name_norm": None, "address_id": "bm"}])  # fmt: skip
    _write(
        o / "owner_snapshot" / "0.parquet",
        [{"parcel_uid": "36001-1", "party_id": "b1"}, {"parcel_uid": "36001-2", "party_id": "b2"}],
    )
    _write(
        o / "parcel" / "0.parquet",
        [
            {"parcel_uid": "36001-1", "situs_address_id": "s1"},
            {"parcel_uid": "36001-2", "situs_address_id": "s2"},
        ],
    )
    deeds = [("k1", "2020-01-01", "36001-1", "g1"), ("k2", "2025-01-01", "36001-1", "g2"),
             ("k3", "2020-01-01", "36001-2", "g3")]  # fmt: skip
    _write(dd / "instrument" / "0.parquet", [
        {"instrument_uid": k, "source_id": "zz.deeds", "doc_type": "DEED", "recorded_on": on,
         "consideration": 1.0} for k, on, _, _ in deeds])  # fmt: skip
    _write(dd / "instrument_parcel" / "0.parquet",
           [{"instrument_uid": k, "parcel_uid": u} for k, _, u, _ in deeds])  # fmt: skip
    _write(dd / "party" / "0.parquet", [
        {"party_id": "g1", "raw_name": "KING JOHN", "party_kind": "unknown",
         "org_name_norm": None, "address_id": None},
        {"party_id": "g2", "raw_name": "TESTOWNER BUYER", "party_kind": "unknown",
         "org_name_norm": None, "address_id": None},
        {"party_id": "g3", "raw_name": "LEE ANN", "party_kind": "unknown",
         "org_name_norm": None, "address_id": None}])  # fmt: skip
    _write(
        dd / "instrument_party" / "0.parquet",
        [{"instrument_uid": k, "party_id": g, "role": "grantee"} for k, _, _, g in deeds],
    )
    out = tmp_path / "out"
    run(lk, out, ["zz.debts"], ["zz.parcels"], record_owner_sources=["zz.deeds"])
    m = {(r[0], r[1]): r[2:] for r in duckdb.connect().execute(
        f"SELECT debtor_party_id, parcel_uid, rule_id, decision "
        f"FROM '{out.as_posix()}/matches.parquet'").fetchall()}  # fmt: skip
    assert m[("d1", "36001-1")] == ("person_owned_at_lien_address", "review")
    assert ("d2", "36001-2") not in m


def test_a_lien_naming_an_old_parcel_id_reaches_todays_parcels(tmp_path: Path) -> None:
    """A lien names 36001-OLD, renumbered to 36001-MID and then to 36001-NEW; another names
    36001-BIG, split into 36001-A and 36001-B. With the parcel id history (parcel_link), the
    first lien is the owner's of 36001-NEW and the second reaches both halves."""
    lk = tmp_path / "lake"
    d, o, li = lk / "zz.debts", lk / "zz.parcels", lk / "zz.links"
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{n}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for n in (1, 2)])  # fmt: skip
    _write(d / "instrument_parcel" / "0.parquet", [
        {"instrument_uid": "i1", "parcel_uid": "36001-OLD"},
        {"instrument_uid": "i2", "parcel_uid": "36001-BIG"}])  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": "x", "raw_name": "NOBODY", "party_kind": "unknown", "org_name_norm": None,
         "address_id": None}])  # fmt: skip
    _write(d / "instrument_party" / "0.parquet", [
        {"instrument_uid": "i0", "party_id": "x", "role": "debtor"}])  # fmt: skip
    rows = [("o1", "TESTOWNER ONE", "36001-NEW"), ("o2", "TESTOWNER TWO", "36001-A"),
            ("o3", "TESTOWNER THREE", "36001-B")]  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "unknown", "org_name_norm": None,
         "address_id": None} for k, n, _ in rows])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": u, "party_id": k} for k, _, u in rows])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": u} for *_, u in rows])
    _write(li / "parcel_link" / "0.parquet", [
        {"from_parcel_uid": "36001-OLD", "to_parcel_uid": "36001-MID",
         "link_type": "renumbered_to"},
        {"from_parcel_uid": "36001-MID", "to_parcel_uid": "36001-NEW",
         "link_type": "renumbered_to"},
        {"from_parcel_uid": "36001-BIG", "to_parcel_uid": "36001-A", "link_type": "split_into"},
        {"from_parcel_uid": "36001-BIG", "to_parcel_uid": "36001-B", "link_type": "split_into"},
        {"from_parcel_uid": "36001-C9", "to_parcel_uid": "36001-NEW",
         "link_type": "condo_unit_of"}])  # fmt: skip
    out = tmp_path / "out"
    run(lk, out, ["zz.debts"], ["zz.parcels"], link_sources=["zz.links"], parcel_on_lien=True)
    m = sorted(duckdb.connect().execute(
        f"SELECT instrument_uid, parcel_uid, rule_id FROM '{out.as_posix()}/matches.parquet'"
    ).fetchall())  # fmt: skip
    assert m == [("i1", "36001-NEW", "lien_names_parcel"), ("i2", "36001-A", "lien_names_parcel"),
                 ("i2", "36001-B", "lien_names_parcel")]  # fmt: skip


def _decisions(path: Path) -> dict[str, tuple[object, ...]]:
    con = duckdb.connect()
    return {r[0]: r[1:] for r in con.execute(
        f"SELECT left_id, right_kind, right_id, level, decided_by, evidence->>'rule_id', "
        f"superseded_at IS NULL, decision_id FROM '{path.as_posix()}'").fetchall()}  # fmt: skip


def test_rule_decisions_are_logged_at_a_level(lake: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    result = run(lake, out, ["zz.debts"], ["zz.parcels"])
    d = _decisions(out / "match_decision.parquet")
    v = MATCH_RULE_VERSION
    # auto -> confirmed (totalled), review -> likely (shown, never totalled)
    assert d["d1"][:4] == ("party", "o1", "confirmed", f"rule:person_name_address@{v}")
    assert d["d3"][:4] == ("party", "o3", "likely", f"rule:person_name_zip@{v}")
    assert "d4" not in d  # no match, no decision
    levels = {r[2] for r in d.values()}
    assert levels <= set(VOCABULARIES[("match_decision", "level")]) - {"possible", "rejected"}
    assert result["decisions"] == {
        "this_run": 4,
        "log_rows": 4,
        "log_superseded": 0,
        "under_person_decision": 0,
    }
    log = _decisions(out / LOG)
    assert set(log) == set(d) and all(r[5] for r in log.values())

    # The same run again adds nothing and supersedes nothing (same ids, same log).
    again = run(lake, out, ["zz.debts"], ["zz.parcels"])
    assert again["decisions"] == result["decisions"]
    assert _decisions(out / LOG) == log


def test_a_dropped_rule_decision_is_superseded_not_deleted(lake: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    run(lake, out, ["zz.debts"], ["zz.parcels"])
    con = duckdb.connect()
    log = (out / LOG).as_posix()
    # A person's decision on d3's pair, and a stale rule decision no run makes any more.
    con.execute(f"CREATE TABLE l AS SELECT * FROM '{log}'")
    con.execute("""
        INSERT INTO l SELECT 'person-1', left_kind, left_id, right_kind, right_id, 'rejected',
               evidence, 'reviewer', decided_at, 'different people', NULL
        FROM l WHERE left_id = 'd3';
        INSERT INTO l SELECT 'stale-1', left_kind, 'gone', right_kind, right_id, level,
               evidence, decided_by, decided_at, NULL, NULL
        FROM l WHERE left_id = 'd1';
    """)
    con.execute(f"COPY l TO '{log}' (FORMAT PARQUET)")
    result = run(lake, out, ["zz.debts"], ["zz.parcels"])
    assert result["decisions"] == {
        "this_run": 4,
        "log_rows": 6,
        "log_superseded": 1,
        "under_person_decision": 1,
    }
    rows = {r[0]: r[1:] for r in con.execute(
        f"SELECT decision_id, level, superseded_at IS NULL FROM '{log}'").fetchall()}  # fmt: skip
    assert rows["stale-1"][1] is False  # kept, marked superseded
    assert rows["person-1"] == ("rejected", True)  # a person's decision stands
    assert len(rows) == 6


def test_evidence_names_the_instrument_and_parcel(lake: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    run(lake, out, ["zz.debts"], ["zz.parcels"])
    con = duckdb.connect()
    ev = con.execute(f"SELECT evidence FROM '{(out / 'match_decision.parquet').as_posix()}' "
                     "WHERE left_id = 'd1'").fetchone()  # fmt: skip
    assert ev is not None
    e = json.loads(ev[0])
    assert e["rule_id"] == "person_name_address" and e["parcel_uid"] and e["instrument_uid"]


def test_the_review_queue_ranks_by_parcel_value(lake: Path, tmp_path: Path) -> None:
    from equity.rules import searches

    derived = tmp_path / "derived"
    run(lake, derived / "zz", ["zz.debts"], ["zz.parcels"])
    spec = searches.load(Path(__file__).parents[1] / "config/searches/review_by_value.yaml")
    assert searches.run_search(spec, "zz", derived)["rows"] == 1
    got = duckdb.connect().execute(
        "SELECT value_rank, debtor_party_id, owner_party_id, category FROM "
        f"'{(derived / 'zz/searches/review_by_value.parquet').as_posix()}'").fetchall()  # fmt: skip
    assert got == [(1, "d3", "o3", "different")]  # d3: same name and ZIP, another street


def test_claims_are_summed_per_creditor_of_record(lake: Path, tmp_path: Path) -> None:
    from equity.rules import searches

    d = lake / "zz.debts"
    _write(d / "party" / "1.parquet", [
        {"party_id": "c1", "raw_name": "First  Bank", "party_kind": "org",
         "org_name_norm": "FIRST BANK", "address_id": None}])  # fmt: skip
    derived = tmp_path / "derived"
    run(lake, derived / "zz", ["zz.debts"], ["zz.parcels"])
    spec = searches.load(Path(__file__).parents[1] / "config/searches/claims_by_creditor.yaml")
    assert searches.run_search(spec, "zz", derived)["rows"] == 1
    found = (derived / "zz/searches/claims_by_creditor.parquet").as_posix()
    got = duckdb.connect().execute(
        "SELECT creditor, claims, total_amount, claims_without_amount, sources FROM "
        f"'{found}'").fetchall()  # fmt: skip
    assert got == [("FIRST BANK", 1, 100.0, 0, ["zz.debts"])]  # i1, as written, spaces collapsed


def test_value_estimates_list_every_value_with_its_basis(lake: Path, tmp_path: Path) -> None:
    o = lake / "zz.parcels"
    _write(o / "parcel_assessment" / "0.parquet", [
        {"parcel_uid": "p1", "tax_year": 2024, "appraised_total": 400000.0, "assessed_value": None,
         "source_id": "zz.parcels"},
        {"parcel_uid": "p1", "tax_year": 2025, "appraised_total": 500000.0,
         "assessed_value": 200000.0, "source_id": "zz.parcels"},
        {"parcel_uid": "p1", "tax_year": 2023, "appraised_total": 460000.0, "assessed_value": None,
         "source_id": "zz.roll2"},
        {"parcel_uid": "p2", "tax_year": 2025, "appraised_total": None, "assessed_value": 90000.0,
         "source_id": "zz.parcels"},
    ])  # fmt: skip
    out = tmp_path / "out"
    run(lake, out, ["zz.debts"], ["zz.parcels"])
    found = (out / "value_estimates.parquet").as_posix()
    rows = duckdb.connect().execute(
        "SELECT parcel_uid, source_id, tax_year, basis, value, latest, appraised_sources, "
        f"appraised_min, appraised_max, appraised_avg FROM '{found}' ORDER BY 1, 2, 4, 3"
    ).fetchall()  # fmt: skip
    # p1: two sources' latest appraisals (500,000 for 2025 and 460,000 for 2023) give the
    # spread; the 2024 appraisal and the assessed value are listed, not averaged.
    p1 = (2, 460000.0, 500000.0, 480000.0)
    assert rows == [
        ("p1", "zz.parcels", 2024, "appraised", 400000.0, False, *p1),
        ("p1", "zz.parcels", 2025, "appraised", 500000.0, True, *p1),
        ("p1", "zz.parcels", 2025, "assessed", 200000.0, True, *p1),
        ("p1", "zz.roll2", 2023, "appraised", 460000.0, True, *p1),
        ("p2", "zz.parcels", 2025, "assessed", 90000.0, True, 0, None, None, None),
    ]


def test_coverage_states_what_each_source_holds(lake: Path, tmp_path: Path) -> None:
    _write(lake / "zz.debts" / "instrument" / "1.parquet", [
        {"instrument_uid": "i9", "source_id": "zz.debts", "doc_type": "RELEASE",
         "recorded_on": "2025-03-01", "jurisdiction": "36061"},
        {"instrument_uid": "i8", "source_id": "zz.debts", "doc_type": "RELEASE",
         "recorded_on": "2024-02-01", "jurisdiction": "36061"}])  # fmt: skip
    out = tmp_path / "out"
    run(lake, out, ["zz.debts"], ["zz.parcels"])
    rows = duckdb.connect().execute(
        "SELECT source_id, county_fips, record_type, first_on, last_on, records "
        f"FROM '{(out / 'coverage.parquet').as_posix()}'").fetchall()  # fmt: skip
    assert rows == [
        ("zz.debts", "36061", "RELEASE", date(2024, 2, 1), date(2025, 3, 1), 2),
        ("zz.debts", None, "TAX_LIEN_STATE", date(2025, 1, 1), date(2025, 1, 1), 5),
    ]


def _vesting(lake: Path, rows: list[tuple[str, str, float, str]]) -> None:
    _write(lake / "zz.parcels" / "title_vesting" / "0.parquet", [
        {"parcel_uid": p, "party_id": o, "share_pct": pct, "share_stated": True,
         "valid_from": on, "tenancy_form": "unknown"} for p, o, pct, on in rows])  # fmt: skip


def test_equity_of_the_debtors_stated_share(lake: Path, tmp_path: Path) -> None:
    _recorder(lake)
    # d1's owner o1 holds half of p1 on the latest roll (a third on an older one).
    _vesting(lake, [("p1", "o1", 50.0, "2026-01-01"), ("p1", "o1", 33.3333, "2024-01-01"),
                    ("p2", "o9", 25.0, "2026-01-01")])  # fmt: skip
    out = tmp_path / "out"
    run(lake, out, ["zz.debts"], ["zz.parcels"], ["zz.recorder"])
    rows = {r[0]: r[1:] for r in duckdb.connect().execute(
        "SELECT debtor_party_id, equity_est, stated_share_pct, equity_share_est "
        f"FROM '{out.as_posix()}/debtor_summary.parquet'").fetchall()}  # fmt: skip
    assert rows["d1"] == (130000.0, 50.0, 65000.0)
    # p2's share is another owner's: d2's own share is not stated.
    assert rows["d2"][1:] == (None, None)


def test_a_stated_share_without_recorder_sources(lake: Path, tmp_path: Path) -> None:
    _vesting(lake, [("p1", "o1", 50.0, "2026-01-01")])
    out = tmp_path / "out"
    run(lake, out, ["zz.debts"], ["zz.parcels"])
    cols = {
        r[0]
        for r in duckdb.connect()
        .execute(f"DESCRIBE SELECT * FROM '{out.as_posix()}/debtor_summary.parquet'")
        .fetchall()
    }
    assert "stated_share_pct" in cols and "equity_share_est" not in cols


def test_names_are_compared_only_at_a_shared_address(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """20,000 debtors and 20,000 owners, all at addresses of their own but three: the work is
    three pairs, not 400 million. The weekly run lost most states to a plan that joined every
    debtor to every owner with as many words in their name before looking at the address."""
    n = 20_000
    lk = tmp_path / "lake"
    con = duckdb.connect()
    # A number as five letters, so every name is a person's and no two are a typo apart.
    con.execute("CREATE MACRO word(i) AS translate(lpad((i * 7919 % 99991)::VARCHAR, 5, '0'),"
                " '0123456789', 'BCDFGHJKLM')")  # fmt: skip

    def table(src: str, name: str, sql: str) -> None:
        path = lk / src / name / "0.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        con.execute(f"COPY ({sql}) TO '{path.as_posix()}' (FORMAT PARQUET)")

    for src, side, first, planted in (
        ("zz.debts", "d", 1, "('BOB SMITHSON'), ('MARY A JONES'), ('CARL ANDERSEN')"),
        ("zz.parcels", "o", n + 1, "('SMITHSON ROBERT'), ('JONES MARY ANN'), ('ANDERSON CARL')"),
    ):
        table(src, "party", f"SELECT '{side}' || i AS party_id, word(i) || ' ' || word(i + 50000) "
              f"AS raw_name, 'person' AS party_kind, NULL::VARCHAR AS org_name_norm, 'a' || i AS "
              f"address_id FROM range({first}, {first + n}) t(i) UNION ALL "
              f"SELECT '{side}x' || row_number() OVER (), v, 'person', NULL, "
              f"'x' || row_number() OVER () FROM (VALUES {planted}) p(v)")  # fmt: skip
        table(src, "address", f"SELECT 'a' || i AS address_id, i || ' MAIN ST' AS line1, "
              f"'10001' AS zip5 FROM range({first}, {first + n}) t(i) UNION ALL "
              "SELECT 'x' || i, i || ' ELM AVE', '10002' FROM range(1, 4) t(i)")  # fmt: skip
    parties = f"'{(lk / 'zz.debts/party/0.parquet').as_posix()}'"
    table(
        "zz.debts",
        "instrument_party",
        f"SELECT 'i' || party_id AS instrument_uid, party_id, 'debtor' AS role FROM {parties}",
    )
    table(
        "zz.debts",
        "instrument",
        "SELECT 'i' || party_id AS instrument_uid, 'zz.debts' AS source_id, 'TAX_LIEN_STATE' AS "
        f"doc_type, DATE '2025-01-01' AS recorded_on, 100.0 AS principal_amount FROM {parties}",
    )
    parties = f"'{(lk / 'zz.parcels/party/0.parquet').as_posix()}'"
    table(
        "zz.parcels",
        "owner_snapshot",
        f"SELECT 'p' || party_id AS parcel_uid, party_id FROM {parties}",
    )

    # Stop a run that compares everyone with everyone instead of leaving it for hours.
    real, timers = resolve.connect, []

    def connect(*args: Any, **kwargs: Any) -> duckdb.DuckDBPyConnection:
        db = real(*args, **kwargs)
        timers.append(threading.Timer(90, db.interrupt))
        timers[0].start()
        return db

    monkeypatch.setattr(resolve, "connect", connect)
    try:
        run(lk, tmp_path / "out", ["zz.debts"], ["zz.parcels"])
    finally:
        for t in timers:
            t.cancel()
    matches = f"'{(tmp_path / 'out/matches.parquet').as_posix()}'"
    found = con.execute(
        f"SELECT debtor_party_id, owner_party_id, rule_id FROM {matches} ORDER BY 1"
    ).fetchall()
    assert found == [("dx1", "ox1", "person_nickname_address"),
                     ("dx2", "ox2", "person_middle_name_address"),
                     ("dx3", "ox3", "person_name_typo_address")]  # fmt: skip


def test_compact_gives_temp_space_back_and_keeps_the_tables(tmp_path: Path) -> None:
    """A small table written after a big one holds the temp file open once the big one is
    dropped; compact() frees the file and leaves the small table as it was."""
    con = duckdb.connect()
    con.execute("SET memory_limit = '200MB'; SET threads = 2")
    con.execute(f"SET temp_directory = '{(tmp_path / 'tmp').as_posix()}'")
    rows = "SELECT md5(CAST(i * {k} AS VARCHAR)) AS a, i::HUGEINT AS n FROM range({n}) t(i)"
    con.execute("CREATE TEMP TABLE big AS " + rows.format(k=1, n=5_000_000))
    con.execute("CREATE TEMP TABLE small AS " + rows.format(k=3, n=1_500_000))
    digest = "SELECT sum(hash(a, n, rowid)), count(*), any_value(typeof(n)) FROM small"
    want = con.execute(digest).fetchall()
    con.execute("CREATE TEMP TABLE big2 AS " + rows.format(k=5, n=3_000_000))
    con.execute("DROP TABLE big; DROP TABLE big2")
    size = "SELECT coalesce(sum(size), 0) FROM duckdb_temporary_files()"
    before = con.execute(size).fetchall()[0][0]
    assert before > 0
    resolve.compact(con, tmp_path)
    assert con.execute(size).fetchall()[0][0] < before / 2
    assert con.execute(digest).fetchall() == want
    assert not list(tmp_path.glob("compact*"))


def test_a_judgment_paid_by_a_satisfaction_that_cites_nothing(lake: Path, tmp_path: Path) -> None:
    """equity.matching.judgment_releases in the match: the debtor's judgment is paid by matching
    parties; the debtor stays (nothing is dropped) and open_amount still counts it."""
    _recorder(lake)
    d = lake / "zz.debts"
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{n}", "source_id": "zz.debts",
         "doc_type": "ABSTRACT_OF_JUDGMENT" if n == 1 else "TAX_LIEN_STATE",
         "recorded_on": "2025-01-01", "principal_amount": 100.0 * n} for n in range(1, 6)
    ] + [{"instrument_uid": "sat1", "source_id": "zz.debts", "doc_type": "RELEASE",
          "recorded_on": "2025-06-01", "principal_amount": None}])  # fmt: skip
    parties = duckdb.connect().execute(
        f"SELECT * FROM '{(d / 'party' / '0.parquet').as_posix()}'").fetchall()  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": p[0], "raw_name": p[1], "party_kind": p[2], "org_name_norm": p[3],
         "address_id": p[4]} for p in parties
    ] + [{"party_id": "c1", "raw_name": "TESTCREDITOR FUNDING LLC", "party_kind": "org",
          "org_name_norm": None, "address_id": None}])  # fmt: skip
    _write(d / "instrument_party" / "0.parquet", [
        {"instrument_uid": f"i{n}", "party_id": f"d{n}", "role": "debtor"} for n in range(1, 6)
    ] + [{"instrument_uid": "i1", "party_id": "c1", "role": "creditor"},
         {"instrument_uid": "sat1", "party_id": "d1", "role": "borrower"},
         {"instrument_uid": "sat1", "party_id": "c1", "role": "lender"}])  # fmt: skip
    out = tmp_path / "out"
    run(lake, out, ["zz.debts"], ["zz.parcels"], ["zz.recorder"])
    row = duckdb.connect().execute(
        "SELECT open_amount, judgments_paid_parties, judgments_paid_unclear, "
        "judgment_release_links "
        f"FROM '{out.as_posix()}/debtor_summary.parquet' WHERE debtor_party_id = 'd1'"
    ).fetchone()  # fmt: skip
    assert row is not None
    assert row[1:3] == (1, 0)
    assert row[3] == [{"instrument_uid": "i1", "status": "paid_parties", "release_uid": "sat1",
                       "basis": "creditor", "candidates": 1}]  # fmt: skip
    assert row[0] >= 100.0  # still counted: the label says paid, nothing is dropped


def test_two_records_with_no_known_address_share_no_address(tmp_path: Path) -> None:
    """A debtor at "UNKNOWN" and an owner of the same name whose bill goes to "UNKNOWN" in one
    ZIP are a same-name-and-ZIP review lead, not one address; a real shared street is auto."""
    lk = tmp_path / "lake"
    d, o = lk / "zz.debts", lk / "zz.parcels"
    lines = {"1": "UNKNOWN", "2": "12 ELM ST"}
    names = {"1": "TESTOWNER ANN", "2": "TESTOWNER BEA"}
    _write(d / "address" / "0.parquet", [_addr(f"a{n}", s, "10001") for n, s in lines.items()])
    _write(o / "address" / "0.parquet", [
        *[_addr(f"m{n}", s, "10001") for n, s in lines.items()],
        *[_addr(f"s{n}", f"90{n} LOT RD", "10002") for n in lines]])  # fmt: skip
    for folder, p, a in ((d, "d", "a"), (o, "o", "m")):
        _write(folder / "party" / "0.parquet", [
            {"party_id": f"{p}{n}", "raw_name": names[n], "party_kind": "person",
             "org_name_norm": None, "address_id": f"{a}{n}"} for n in lines])  # fmt: skip
    _write(d / "instrument_party" / "0.parquet",
           [{"instrument_uid": f"i{n}", "party_id": f"d{n}", "role": "debtor"}
            for n in lines])  # fmt: skip
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{n}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for n in lines])  # fmt: skip
    _write(o / "parcel" / "0.parquet",
           [{"parcel_uid": f"p{n}", "situs_address_id": f"s{n}"} for n in lines])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": f"p{n}", "party_id": f"o{n}"} for n in lines])  # fmt: skip
    run(lk, tmp_path / "out", ["zz.debts"], ["zz.parcels"])
    got = {p: (rule, how) for p, rule, how in duckdb.connect().execute(
        f"SELECT debtor_party_id, rule_id, decision "
        f"FROM '{(tmp_path / 'out').as_posix()}/matches.parquet'").fetchall()}  # fmt: skip
    assert got == {"d1": ("person_name_zip", "review"), "d2": ("person_name_address", "auto")}


def test_a_debt_on_a_parcel_whose_owner_now_is_someone_else_is_only_review(
    tmp_path: Path,
) -> None:
    """A debt that names its parcel is matched with no name check. When no owner on the roll
    now shares the debtor's name (two of its words, or its one word), the property has likely
    changed hands since the list: review, with debtor_on_roll false. Word order, initials and a
    second owner do not matter; a debt naming no debtor (owner-of:) is as before."""
    lk = tmp_path / "lake"
    d, o = lk / "zz.liens", lk / "zz.parcels"
    debts = {  # instrument: (debtor party, printed name, parcel)
        "t1": ("d1", "TESTOWNER ALPHA J", "p1"),  # owner ALPHA TESTOWNER: on the roll
        "t2": ("d2", "TESTOWNER BRAVO", "p2"),  # owner TESTBUYER CHARLIE: not on the roll
        "t3": ("d3", "TESTCO DELTA LLC", "p3"),  # one of two owners: on the roll
        "t4": ("d4", "TESTOWNER ECHO", "p4"),  # shares only the surname: not on the roll
        "t5": (None, None, "p5"),  # names no debtor: the owner-of: stand-in, as before
        "t6": ("d6", "TESTOWNER A M & TESTOWNER M", "p6"),  # the same couple, by initials
        "t7": ("d7", "TESTOWNER K", "p7"),  # another initial: not on the roll
        "t8": ("d8", "TESTOWNER INDIA", "p8"),  # surname one letter off: told apart, review
        "t9": ("d9", "TESTOWNER JULIET", "p9"),  # a company of initials owns it now: not
    }
    orgs = {"TESTCO DELTA LLC": "TESTCO DELTA", "TESTCO DELTA, LLC": "TESTCO DELTA",
            "T & K INVESTMENT LLC": "T & K INVESTMENT"}  # fmt: skip
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": i, "source_id": "zz.liens", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2022-01-01", "principal_amount": 100.0} for i in debts])  # fmt: skip
    _write(
        d / "instrument_parcel" / "0.parquet",
        [{"instrument_uid": i, "parcel_uid": p} for i, (_, _, p) in debts.items()],
    )
    _write(d / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "org" if (n or "") in orgs else "person",
         "org_name_norm": orgs.get(n or ""), "address_id": None}
        for k, n, _ in debts.values() if k])  # fmt: skip
    _write(d / "instrument_party" / "0.parquet", [
        {"instrument_uid": i, "party_id": k, "role": "debtor"}
        for i, (k, _, _) in debts.items() if k])  # fmt: skip
    owners = [("o1", "ALPHA TESTOWNER", "p1"), ("o2", "TESTBUYER CHARLIE", "p2"),
              ("o3a", "TESTOWNER FOXTROT", "p3"), ("o3b", "TESTCO DELTA, LLC", "p3"),
              ("o4", "TESTOWNER GOLF", "p4"), ("o5", "TESTOWNER HOTEL", "p5"),
              ("o6", "TESTOWNER A M & TESTOWNER M", "p6"), ("o7", "TESTOWNER J", "p7"),
              ("o8", "TESTOWNNER INDIA", "p8"), ("o9", "T & K INVESTMENT LLC", "p9")]  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "org" if (n or "") in orgs else "person",
         "org_name_norm": orgs.get(n or ""), "address_id": None}
        for k, n, _ in owners])  # fmt: skip
    _write(
        o / "owner_snapshot" / "0.parquet", [{"parcel_uid": p, "party_id": k} for k, _, p in owners]
    )
    _write(
        o / "parcel" / "0.parquet",
        [{"parcel_uid": f"p{n}", "situs_address_id": None} for n in range(1, 10)],
    )
    out = tmp_path / "out"
    run(lk, out, ["zz.liens"], ["zz.parcels"], parcel_on_lien=True)
    m = {r[0]: r[1:] for r in duckdb.connect().execute(
        f"SELECT instrument_uid, rule_id, decision, debtor_on_roll "
        f"FROM '{out.as_posix()}/matches.parquet'").fetchall()}  # fmt: skip
    assert m == {
        "t1": ("lien_names_parcel", "auto", True),
        "t2": ("lien_names_parcel", "review", False),
        "t3": ("lien_names_parcel", "auto", True),
        "t4": ("lien_names_parcel", "review", False),
        "t5": ("lien_names_parcel", "auto", None),
        "t6": ("lien_names_parcel", "auto", True),
        "t7": ("lien_names_parcel", "review", False),
        "t8": ("lien_names_parcel", "review", False),
        "t9": ("lien_names_parcel", "review", False),
    }


def test_company_names_of_two_legal_forms_are_two_companies(tmp_path: Path) -> None:
    """TESTCO ALPHA INC and TESTCO ALPHA LLC are two registrations: at one address the pair is
    only review, by county alone it is no match. One form spelled two ways (LLC, L.L.C.), INC
    against CORP, and CO (no kind of its own) still match as before."""
    lk = tmp_path / "lake"
    d, c, o = lk / "zz.debts", lk / "zz.courts", lk / "zz.parcels"
    liens = {
        "d1": ("TESTCO ALPHA INC", "a1"),  # LLC owner at the same address: review
        "d4": ("TESTCO DELTA INC", "a4"),  # CORP owner at the same address: auto
        "d5": ("TESTCO ECHO CO", "a5"),
    }  # LLC owner at the same address: auto
    _write(d / "address" / "0.parquet", [
        _addr("a1", "1 TEST ST", "10001"), _addr("a4", "4 TEST ST", "10001"),
        _addr("a5", "5 TEST ST", "10001")])  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "org",
         "org_name_norm": n.rsplit(" ", 1)[0], "address_id": a}
        for k, (n, a) in liens.items()])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{k}", "party_id": k, "role": "debtor"} for k in liens],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{k}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for k in liens])  # fmt: skip
    # Judgments in the parcels' county, with no debtor address: org_name_county only.
    judged = {
        "k2": "TESTCO BRAVO, INC",  # LLC owner: no match
        "k3": "TESTCO CHARLIE LLC",  # L.L.C. owner: review, as before
        "k6": "TESTCO FOXTROT INC",
    }  # LP owner: no match
    _write(c / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "org",
         "org_name_norm": n.replace(",", "").rsplit(" ", 1)[0], "address_id": None}
        for k, n in judged.items()])  # fmt: skip
    _write(
        c / "case_party" / "0.parquet",
        [{"case_uid": f"c{k}", "party_id": k, "role": "debtor"} for k in judged],
    )
    _write(c / "judgment" / "0.parquet", [
        {"judgment_uid": f"j{k}", "case_uid": f"c{k}", "source_id": "zz.courts",
         "entered_on": "2020-01-01", "principal": 7000.0, "jurisdiction": "36061"}
        for k in judged])  # fmt: skip
    _write(c / "judgment_event" / "0.parquet", [{"judgment_uid": "none", "event": "satisfied"}])
    owners = [("o1", "TESTCO ALPHA LLC", "m1"), ("o2", "TESTCO BRAVO LLC", None),
              ("o3", "TESTCO CHARLIE L.L.C.", None), ("o4", "TESTCO DELTA CORP", "m4"),
              ("o5", "TESTCO ECHO LLC", "m5"), ("o6", "TESTCO FOXTROT LP", None)]  # fmt: skip
    _write(o / "address" / "0.parquet", [
        _addr("m1", "1 TEST ST", "10001"), _addr("m4", "4 TEST ST", "10001"),
        _addr("m5", "5 TEST ST", "10001")])  # fmt: skip
    _write(
        o / "party" / "0.parquet",
        [
            {
                "party_id": k,
                "raw_name": n,
                "party_kind": "org",
                "org_name_norm": n.rsplit(" ", 1)[0],
                "address_id": a,
            }
            for k, n, a in owners
        ],
    )
    _write(
        o / "parcel" / "0.parquet",
        [{"parcel_uid": f"36061-{k}", "situs_address_id": None} for k, *_ in owners],
    )
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": f"36061-{k}", "party_id": k} for k, *_ in owners])  # fmt: skip
    out = tmp_path / "out"
    run(lk, out, ["zz.debts"], ["zz.parcels"], court_sources=["zz.courts"])
    m = {r[0]: r[1:] for r in duckdb.connect().execute(
        f"SELECT debtor_party_id, owner_party_id, rule_id, decision "
        f"FROM '{out.as_posix()}/matches.parquet'").fetchall()}  # fmt: skip
    assert m == {
        "d1": ("o1", "org_name_address", "review"),
        "k3": ("o3", "org_name_county", "review"),
        "d4": ("o4", "org_name_address", "auto"),
        "d5": ("o5", "org_name_address", "auto"),
    }


def test_pima_matches_on_street_and_town_because_its_roll_has_no_zip() -> None:
    """The Pima roll's property addresses carry no ZIP: the owner's own street and town is an
    automatic match there, as in CT (approved 2027-01-01). Cochise, the other Arizona run, is
    left as it was."""
    assert resolve.STATES["AZ-PIMA"]["street_town"] is True
    assert not resolve.STATES["AZ-COCHISE"].get("street_town")
