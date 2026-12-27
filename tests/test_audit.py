"""The accuracy audit's own rules (equity.audit), on synthetic rows: no network, pseudonymized
names (TESTOWNER ...)."""

from __future__ import annotations

import json
import urllib.parse
from pathlib import Path
from typing import Any

from equity import audit


def _master(doc: str, code: str, day: str, crfn: str = "", amt: str = "0") -> dict[str, Any]:
    return {
        "document_id": doc,
        "doc_type": code,
        "recorded_datetime": day + "T00:00:00",
        "crfn": crfn,
        "reel_yr": "0",
        "reel_nbr": "0",
        "reel_pg": "0",
        "document_amt": amt,
    }


def _party(doc: str, kind: str, name: str) -> dict[str, Any]:
    return {"document_id": doc, "party_type": kind, "name": name}


def _docs() -> dict[str, Any]:
    m = [
        _master("D1", "DEED", "2010-01-05", "C-D1"),
        _master("D2", "DEED", "2019-03-01", "C-D2"),
        _master("M1", "MTGE", "2011-02-01", "C-M1", "300000"),  # satisfied by CRFN
        _master("M2", "MTGE", "2015-06-01", "C-M2", "100000"),  # consolidated, then satisfied
        _master("M3", "MTGE", "2015-06-01", "C-M3", "50000"),
        _master("A1", "AGMT", "2015-06-01", "C-A1"),
        _master("M4", "MTGE", "2019-03-01", "C-M4", "400000"),  # open, assigned
        _master("S1", "SAT", "2015-07-01", "C-S1"),
        _master("S2", "SAT", "2019-04-01", "C-S2"),
        _master("X1", "ASST", "2020-01-01", "C-X1"),
        _master("M0", "MTGE", "1998-01-01", "", "1"),  # before 2003, nothing cites it
        _master("T1", "TLS", "2021-05-01", "C-T1"),
        _master("T2", "TLS", "2022-05-01", "C-T2"),
        _master("R1", "DTL", "2022-01-01", "C-R1"),
    ]
    parties = {
        "D2": [_party("D2", "1", "TESTOWNER, ALPHA"), _party("D2", "2", "TESTOWNER, BRAVO")],
        "D1": [_party("D1", "2", "TESTOWNER, ALPHA")],
        "M4": [_party("M4", "1", "TESTOWNER, BRAVO"), _party("M4", "2", "TESTLENDER ONE")],
        "X1": [_party("X1", "1", "TESTLENDER ONE"), _party("X1", "2", "TESTLENDER TWO")],
        "T1": [_party("T1", "2", "TESTTRUST 2021")],
    }
    refs = {
        "S1": [{"reference_by_crfn_": "C-M1"}],
        "A1": [{"reference_by_crfn_": "C-M2"}, {"reference_by_crfn_": "C-M3"}],
        "S2": [{"reference_by_doc_id": "A1"}],
        "X1": [{"reference_by_crfn_": "C-M4"}],
        "R1": [{"reference_by_doc_id": "T1"}],
    }
    return {
        "ids": [x["document_id"] for x in m],
        "master": {x["document_id"]: x for x in m},
        "parties": parties,
        "refs": refs,
    }


def test_nyc_rules_read_owners_satisfactions_consolidations_assignments_and_tax_liens() -> None:
    e = audit.nyc_expected(_docs())
    assert e["owners"] == ["TESTOWNER, BRAVO"]
    st = {m["document_id"]: m for m in e["mortgages"]}
    assert st["M1"]["status"] == "satisfied"  # cited by CRFN
    assert st["M2"]["status"] == st["M3"]["status"] == "satisfied"  # via the consolidation
    assert st["M2"]["consolidated_into"] == ["A1"]
    assert st["M4"]["status"] == "open" and st["M4"]["holder"] == ["TESTLENDER TWO"]
    assert st["M0"]["status"] == "not_shown"  # before 2003: the open data cannot say
    tls = {t["document_id"]: t["status"] for t in e["tax_lien_certificates"]}
    assert tls == {"T1": "discharged_cited", "T2": "open"}


def test_warrant_status_follows_the_source_dates_and_its_closed_code() -> None:
    today = "2026-12-25"
    assert audit.warrant_status({"warrant_satisfaction_date": "2020-01-01"}, today) == "satisfied"
    assert audit.warrant_status({"warrant_vacate_date": "2020-01-01"}, today) == "vacated"
    assert audit.warrant_status({"warrant_expiration_date": "2020-01-01"}, today) == "expired"
    assert audit.warrant_status({"status_code": "Added"}, today) == "open"
    assert audit.warrant_status({"status_code": "Closed"}, today) == "closed_unstated"


def test_words_and_street_forms() -> None:
    assert audit.words("Testowner, Alpha B.") == audit.words("ALPHA B TESTOWNER")
    assert audit.street("12 West 34th Street") == audit.street("12 W 34 ST")


def _carto_getter(rtt: list[dict[str, Any]], opa: list[dict[str, Any]]) -> audit.Getter:
    def get(url: str) -> Any:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["q"][0]
        return {"rows": rtt if "rtt_summary" in q else opa}

    return get


def test_philadelphia_satisfaction_by_lender_name_and_land_bank_deed_owner() -> None:
    rtt = [
        {"document_id": 1, "record_id": "1", "document_type": "DEED", "recording_date":
         "2012-01-01", "grantors": "TESTSELLER", "grantees": "TESTOWNER ALPHA"},
        {"document_id": 2, "record_id": "2", "document_type": "MORTGAGE", "recording_date":
         "2012-01-01", "grantors": "TESTOWNER ALPHA", "grantees": "TESTBANK NA"},
        {"document_id": 3, "record_id": "3", "document_type": "SATISFACTION OF MORTGAGE",
         "recording_date": "2016-01-01", "grantors": "TESTBANK NA", "grantees": "TESTOWNER ALPHA"},
        {"document_id": 4, "record_id": "4", "document_type": "MORTGAGE", "recording_date":
         "2016-01-02", "grantors": "TESTOWNER ALPHA", "grantees": "OTHERLENDER"},
        {"document_id": 5, "record_id": "5", "document_type": "DEED LAND BANK", "recording_date":
         "2020-01-01", "grantors": "TESTOWNER ALPHA",
         "grantees": "TESTOWNER BRAVO; TESTOWNER CHARLIE"},
    ]  # fmt: skip
    e = audit.phl_expected("123456789", _carto_getter(rtt, [{"owner_1": "TESTOWNER BRAVO"}]))
    st = {m["document_id"]: m["status"] for m in e["mortgages"]}
    assert st == {2: "satisfied_by_name", 4: "open"}
    assert e["last_deed_type"] == "DEED LAND BANK"
    assert e["owners"] == ["TESTOWNER BRAVO", "TESTOWNER CHARLIE"]


def test_score_counts_outcomes_and_ranks_leaks() -> None:
    cases = [
        {"kind": "title", "result": {"outcome": "match"}},
        {"kind": "title", "result": {"outcome": "miss", "tag": "wrong_rule", "cause": "x"}},
        {"kind": "title", "result": {"outcome": "miss", "tag": "wrong_rule", "cause": "x"}},
        {
            "kind": "clean",
            "result": {"outcome": "miss", "tag": "wrong_match", "cause": "y", "question": "q?"},
        },
        {"kind": "clean", "result": {"outcome": "unverifiable"}},
    ]
    s = audit.score({"cases": cases})
    assert s["kinds"]["title"]["match"] == 1 and s["kinds"]["title"]["wrong_rule"] == 2
    assert s["kinds"]["clean"]["unverifiable"] == 1
    assert s["leaks"][0] == {"kind": "title", "tag": "wrong_rule", "cause": "x", "misses": 2}
    assert s["questions"] == [{"case": None, "kind": "clean", "question": "q?"}]


def test_cached_getter_reads_each_url_once(tmp_path: Path) -> None:
    calls: list[str] = []

    def get(url: str) -> Any:
        calls.append(url)
        return [{"n": len(calls)}]

    g = audit.cached(get, tmp_path)
    assert g("https://example.test/a") == g("https://example.test/a") == [{"n": 1}]
    assert calls == ["https://example.test/a"]
    assert json.loads(next(tmp_path.iterdir()).read_text()) == [{"n": 1}]


def test_same_name_grade_misses_name_their_cause() -> None:
    from equity.audit_software import compare_same_name

    c = {"grade": "C", "rule": "name_only", "evidence": []}
    lot_zip = compare_same_name({"verdict": "zip_only", "basis": "lot"}, c)
    assert lot_zip["tag"] == "wrong_rule" and "mailing ZIP only" in lot_zip["cause"]
    deed = compare_same_name({"verdict": "same_address", "basis": "deed_address"}, c)
    assert "question" in deed
    assert compare_same_name({"verdict": "no_link", "basis": None}, c)["outcome"] == "match"
    b = {"grade": "B", "rule": "name_zip", "evidence": []}
    assert compare_same_name({"verdict": "no_link"}, b)["tag"] == "wrong_match"


def test_lien_order_names_tls_and_unlinked_satisfactions() -> None:
    from equity.audit_software import compare_lien_order

    def enc(doc: str, kind: str = "MORTGAGE", released: bool = False) -> dict[str, Any]:
        return {"uid": f"ny.nyc.acris:{doc}", "doc_type": kind, "released": released}

    exp = {"order": [{"document_id": "M1", "kind": "MTGE"}, {"document_id": "T1", "kind": "TLS"}]}
    tls = compare_lien_order(exp, {"parcel_found": True, "encumbrances": [enc("M1")]}, "NYC")
    assert tls["tag"] == "wrong_rule" and "TLS" in tls["cause"] and "question" in tls
    extra = compare_lien_order(
        {"order": [{"document_id": "M1", "kind": "MTGE"}]},
        {"parcel_found": True, "encumbrances": [enc("M0"), enc("M1")]},
        "NYC",
    )
    assert extra["tag"] == "wrong_rule" and "not linked" in extra["cause"]
    ok = compare_lien_order(
        exp, {"parcel_found": True, "encumbrances": [enc("M1"), enc("T1", "TAX_LIEN_STATE")]}, "NYC"
    )
    assert ok["outcome"] == "match"


def test_bankruptcy_case_uid_with_and_without_an_office() -> None:
    from equity.audit_software import bk_case_uid

    assert bk_case_uid("nyeb", "8-22-70598") == "nyeb:8:22-bk-70598"
    assert bk_case_uid("paeb", "22-10835") == "paeb:0:22-bk-10835"


def test_llc_ties_compare_letters_and_digits() -> None:
    from equity.audit_software import compare_llc

    exp = {"found_active": True, "dos_ids": ["1"], "names": ["J&T TESTCO, LLC"],
           "process_names": []}  # fmt: skip
    same = {"firms": [{"source_id": "ny.sos.business", "sos_id": "1", "name": "J&T TESTCO, LLC",
                       "roles": []}]}  # fmt: skip
    assert compare_llc(exp, same, "J & T TESTCO LLC")["outcome"] == "match"
    other = {"firms": [{"source_id": "ny.sos.business", "sos_id": "9", "name": "TESTCO II INC",
                        "roles": []}]}  # fmt: skip
    none = {"found_active": False, "dos_ids": [], "names": [], "process_names": []}
    assert compare_llc(none, other, "TESTCO LLC")["tag"] == "wrong_match"
    untied = compare_llc({**exp, "names": ["J & T TESTCO, LLC"]}, {"firms": []}, "J&T TESTCO LLC")
    assert untied["tag"] == "wrong_rule"


def test_extra_refs_are_read_as_loaded_without_changing_the_index(tmp_path: Path) -> None:
    import duckdb

    from equity.audit_software import overlay_refs

    db = tmp_path / "index.duckdb"
    con = duckdb.connect(str(db))
    con.execute("CREATE TABLE instrument_refs (source_id VARCHAR, from_uid VARCHAR, "
                "to_uid VARCHAR, ref_type VARCHAR, method VARCHAR)")  # fmt: skip
    con.execute("INSERT INTO instrument_refs VALUES ('s', 'a', 'b', 'releases', 'index_xref')")
    extra = tmp_path / "ref_links.parquet"
    con.execute(f"""COPY (SELECT 's' AS source_id, 'c' AS from_uid, 'd' AS to_uid,
        'assigns' AS ref_type, NULL::TIMESTAMPTZ AS superseded_at UNION ALL
        SELECT 's', 'e', 'f', 'releases', now()) TO '{extra.as_posix()}' (FORMAT parquet)""")
    con.close()
    ro = duckdb.connect(str(db), read_only=True)
    overlay_refs(ro, [])  # nothing to add: the table as it is
    assert ro.execute("SELECT count(*) FROM instrument_refs").fetchone() == (1,)
    overlay_refs(ro, [extra])  # the superseded row is left out
    got = ro.execute("SELECT from_uid, to_uid FROM instrument_refs ORDER BY 1").fetchall()
    assert got == [("a", "b"), ("c", "d")]
    ro.close()
    assert duckdb.connect(str(db)).execute("SELECT count(*) FROM instrument_refs").fetchone() == (
        1,
    )
