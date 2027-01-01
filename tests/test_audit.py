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


def test_lien_sale_notices_are_repeats_only_within_one_sale_year() -> None:
    from equity.audit_software import LIEN_SALE_NOTICES, compare_lien_order

    def notice(n: int, day: str) -> dict[str, Any]:
        return {"uid": f"x:N{n}", "doc_type": "TAX_LIEN_STATE", "released": False,
                "source_id": LIEN_SALE_NOTICES, "recorded_on": day}  # fmt: skip

    exp: dict[str, Any] = {"order": []}
    sw = {"parcel_found": True, "encumbrances": [notice(1, "2025-02-01"), notice(2, "2025-03-01")]}
    repeated = compare_lien_order(exp, sw, "NYC")
    assert repeated["outcome"] == "miss" and "once per tax lien sale notice" in repeated["cause"]
    # the taxes of two sale years are two debts, which the recorded documents cannot settle
    sw["encumbrances"] = [notice(1, "2021-09-13"), notice(2, "2025-02-01")]
    assert compare_lien_order(exp, sw, "NYC")["outcome"] == "unverifiable"


def test_the_final_sale_list_is_found_by_any_notice_date_of_the_debt() -> None:
    from equity.audit_software import LIEN_SALE_NOTICES, NOTICE_DAYS, compare_tax_sale

    case = {"expected": {}, "stratum": "final_sale_list_2025",
            "subject": {"bbl": "1-9011-12", "lien_sale": {"month": "2025-06-01"}}}  # fmt: skip
    debt = {"instrument_uid": "d1", "recorded_on": "2025-02-01"}  # dated by its first notice

    def result(*days: str) -> dict[str, Any]:
        docs = {LIEN_SALE_NOTICES: [debt], NOTICE_DAYS: [{"event_date": d} for d in days]}
        return compare_tax_sale(case, {"parcel_found": True}, docs)

    assert result("2025-02-01", "2025-06-01")["checks"]["final_sale_listing_found"]
    assert result("2025-02-01")["cause"] == "NYC lien sale listing not on parcel"


def test_notice_days_reads_a_lots_notices_and_an_index_without_them() -> None:
    import duckdb

    from equity.audit_software import LIEN_SALE_NOTICES, notice_days

    con = duckdb.connect()
    assert notice_days(con, "p1", LIEN_SALE_NOTICES) == []  # built before the table
    con.execute("CREATE TABLE tax_sale_events (source_id VARCHAR, parcel_uid VARCHAR, "
                "record_key VARCHAR, event_date DATE, status_raw VARCHAR)")  # fmt: skip
    con.execute("INSERT INTO tax_sale_events VALUES "
                f"('{LIEN_SALE_NOTICES}', 'p1', '2025-1', '2025-06-01', 'offered: Final Sale'), "
                f"('{LIEN_SALE_NOTICES}', 'p1', '2025-1', '2025-02-01', 'offered: 90 Day Notice'), "
                f"('{LIEN_SALE_NOTICES}', 'p2', '2025-2', '2025-03-01', 'offered: 60 Day Notice'), "
                "('zz.other', 'p1', '2025-1', '2025-04-01', 'offered')")  # fmt: skip
    days = notice_days(con, "p1", LIEN_SALE_NOTICES)
    assert [str(d["event_date"]) for d in days] == ["2025-02-01", "2025-06-01"]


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


def test_philadelphia_one_satisfaction_closes_one_mortgage() -> None:
    def row(n: int, kind: str, day: str, grantors: str, grantees: str) -> dict[str, Any]:
        return {"document_id": n, "record_id": str(n), "document_type": kind,
                "recording_date": day, "grantors": grantors, "grantees": grantees}  # fmt: skip

    # two loans from one lender, then one payoff: it cannot say which it paid
    sat = "SATISFACTION OF MORTGAGE"
    rtt = [row(1, "MORTGAGE", "2010-01-01", "TESTOWNER ALPHA", "TESTBANK NA"),
           row(2, "MORTGAGE", "2011-01-01", "TESTOWNER ALPHA", "TESTBANK NA"),
           row(3, sat, "2015-01-01", "TESTBANK NA", "TESTOWNER ALPHA")]  # fmt: skip
    e = audit.phl_expected("123456789", _carto_getter(rtt, [{}]))
    assert {m["document_id"]: m["status"] for m in e["mortgages"]} == {1: "unclear",
                                                                       2: "unclear"}  # fmt: skip
    # a payoff between them closes the first only; the second has no payoff after it: open
    rtt = [rtt[0], {**rtt[2], "recording_date": "2010-06-01"}, rtt[1]]
    e = audit.phl_expected("123456789", _carto_getter(rtt, [{}]))
    got = {m["document_id"]: (m["status"], m["satisfied_by"]) for m in e["mortgages"]}
    assert got == {1: ("satisfied_by_name", 3), 2: ("open", None)}


def test_score_leaves_out_what_cannot_be_known_and_counts_every_miss() -> None:
    cases = [
        {"kind": "mortgage", "result": {"outcome": "match"}},
        {"kind": "mortgage", "result": {"outcome": "unknown"}},
        {"kind": "mortgage", "result": {"outcome": "unknown_had_data"}},
        {"kind": "mortgage", "result": {"outcome": "unverifiable"}},
        {"kind": "mortgage", "result": {"outcome": "miss", "tag": "wrong_rule", "cause": "a",
                                        "misses": [{"tag": "wrong_rule", "cause": "a"},
                                                   {"tag": "missing_data", "cause": "b"}]}},
        {"kind": "mortgage", "result": {"outcome": "miss", "tag": "wrong_rule", "cause": "a",
                                        "other_misses": ["c"]}},
    ]  # fmt: skip
    s = audit.score({"cases": cases})
    k = s["kinds"]["mortgage"]
    assert (k["match"], k["unknown"], k["unknown_had_data"], k["unverifiable"]) == (1, 1, 1, 1)
    acc, cannot = audit.accuracy(k)
    assert acc == 1 / 5 and cannot == 1 / 6  # unknowns count against; cannot-be-known aside
    leaks = {(x["tag"], x["cause"]): x["misses"] for x in s["leaks"]}
    assert leaks == {("wrong_rule", "a"): 2, ("missing_data", "b"): 1, ("wrong_rule", "c"): 1}


def test_mortgage_lists_every_miss_and_tells_unknown_from_wrong() -> None:
    from equity.audit_software import compare_mortgage

    enc = {"uid": "x:M1", "doc_type": "MORTGAGE", "released": False, "holder": "TESTBANK NA",
           "release_status": "no_release_linked"}  # fmt: skip
    sw = {"parcel_found": True, "encumbrances": [enc], "doc_ids": ["M1", "S1"]}
    exp = {"document_id": "M1", "status": "satisfied", "holder": ["TESTASSIGNEE LLC"],
           "holder_from": "A1", "holder_from_cites": ["crfn"]}  # fmt: skip
    r = compare_mortgage(exp, sw, "NYC")
    assert r["outcome"] == "miss" and [m["cause"] for m in r["misses"]] == [
        "NYC: satisfied mortgage shown open: satisfaction cites it by CRFN / reel-page "
        "(not linked)",
        "NYC: holder after assignment differs: latest assignment cites it by CRFN / reel-page "
        "(not linked)",
    ]
    # the software says its source links no release: an unknown, told apart by whether the
    # satisfaction is among the parcel's documents
    enc["release_status"] = "source_links_no_releases"
    exp = {"document_id": "M1", "status": "satisfied_by_name", "satisfied_by": "S1"}
    assert compare_mortgage(exp, sw, "PHL")["outcome"] == "unknown_had_data"
    assert compare_mortgage({**exp, "satisfied_by": "S9"}, sw, "PHL")["outcome"] == "unknown"


def test_a_dismissal_passes_when_the_software_states_it() -> None:
    from equity.audit_software import compare_bankruptcy

    exp = {"filed": "2020-01-02", "terminated": "2020-06-01", "chapter": "7",
           "date_debtor_dismissed": "2020-05-01"}  # fmt: skip
    sw = {"found": True, "filed_on": "2020-01-02", "closed_on": "2020-06-01", "status": None,
          "dismissed_on": None, "discharge_on": None}  # fmt: skip
    assert compare_bankruptcy(exp, sw)["outcome"] == "unknown"
    assert compare_bankruptcy(exp, {**sw, "dismissed_on": "2020-05-01"})["outcome"] == "match"
    wrong = compare_bankruptcy(exp, {**sw, "discharge_on": "2020-05-20"})
    assert wrong["outcome"] == "miss" and wrong["cause"] == "dismissed case shown as discharged"
    closed = {k: v for k, v in exp.items() if k != "date_debtor_dismissed"}
    assert compare_bankruptcy(closed, sw)["outcome"] == "unverifiable"


def test_lien_order_leaves_what_the_record_cannot_settle_unknown() -> None:
    from equity.audit_software import compare_lien_order

    def enc(d: str) -> dict[str, Any]:
        return {"uid": f"x:{d}", "doc_type": "MORTGAGE", "released": False}

    exp = {"order": [{"document_id": "M2", "kind": "MTGE"}], "cannot_know": ["M0"]}
    sw = {"parcel_found": True, "encumbrances": [enc("M0"), enc("M2")]}
    assert compare_lien_order(exp, sw, "NYC")["outcome"] == "unverifiable"
    sw["encumbrances"].append(enc("M1"))  # a known extra is still a miss
    assert compare_lien_order(exp, sw, "NYC")["outcome"] == "miss"
    assert compare_lien_order({**exp, "cannot_know": []}, sw, "NYC")["checks"]["extra_open"] == 2


def test_county_roll_reads_joint_owners_and_the_delinquent_lien() -> None:
    from equity.audit_software import compare_county_roll

    exp = {"roll_owner": "TESTOWNER A ONE J/S TESTOWNER B TWO", "market_value": 1000.0,
           "homestead": "Y", "delinquent": 12.5,
           "last_transfer": {"date": "2024-01-02",
                             "to": "TESTOWNER A ONE J/S TESTOWNER B TWO"}}  # fmt: skip
    lien = {"doc_type": "TAX_LIEN_STATE", "released": False}
    sw = {"parcel_found": True, "roll_owners": ["TESTOWNER B TWO", "TESTOWNER A ONE"],
          "chain_owners": ["TESTOWNER A ONE", "TESTOWNER B TWO"],
          "deeds": [{"recorded_on": "2024-01-02"}], "tax_delinquency": 0,
          "values": [{"appraised_total": 1000.0, "homestead": True}],
          "encumbrances": [lien]}  # fmt: skip
    assert compare_county_roll(exp, sw)["outcome"] == "match"
    r = compare_county_roll({**exp, "delinquent": 0}, sw)
    assert r["cause"] == "OH: delinquent taxes shown, roll has none" and r["question"]
    r = compare_county_roll(exp, {**sw, "encumbrances": [], "deeds": []})
    assert [m["cause"] for m in r["misses"]] == ["OH: latest transfer not in the chain",
                                                 "OH: delinquent taxes not shown"]  # fmt: skip


def test_chain_gaps_and_currency() -> None:
    from equity.audit_software import compare_chain_gaps, compare_currency

    sw = {"parcel_found": True, "deeds": [{}, {}], "chain_gap_refs": ["d2"],
          "chain_gap_dates": ["2020-01-02"]}  # fmt: skip
    assert compare_chain_gaps({"gap_dates": ["2020-01-02"], "transfers": 2}, sw)["outcome"] == (
        "match"
    )
    assert compare_chain_gaps({"gap_dates": [], "transfers": 2}, sw)["cause"] == (
        "OH: chain gap shown where the transfers connect"
    )
    none = {**sw, "chain_gap_refs": [], "chain_gap_dates": []}
    assert compare_chain_gaps({"gap_dates": ["2020-01-02"], "transfers": 3}, none)["misses"] == [
        {"tag": "missing_data", "cause": "OH: chain gap not shown"}
    ]
    assert compare_currency({"rows_updated": "2026-12-20"},
                            {"newest_record": "2026-12-01"})["outcome"] == "match"  # fmt: skip
    late = compare_currency({"rows_updated": "2026-12-20"}, {"newest_record": "2026-01-01"})
    assert late["outcome"] == "miss" and late["checks"]["days_behind"] == 353
    assert compare_currency({"rows_updated": None}, {})["outcome"] == "unverifiable"
