"""The stored judgments table (search_index.store_judgments) and its search: one row per open
judgment of a graded lead, A where it is recorded against the debtor's own parcel, with the
creditor, senior debt itemized (an earlier mortgage counts, a later one does not), value
basis and year, equity behind the lien and the recoverable amount; released judgments are
left out, and a judgment on no parcel is graded on its own debtor record (never on another
record of the same name) with equity unknown."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from equity import mcp_server, search
from equity.search_index import _sol_years
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources

LIENS = "oh.testcounty.liens"
ADDR = {"city": "TESTVILLE", "state": "OH", "zip5": "43001"}
WORLD: dict[str, dict[str, list[dict[str, Any]]]] = {
    "oh.testcounty.parcels": {
        "party": [{"party_id": "o1", "raw_name": "TESTOWNER ALPHA SMITH", "address_id": "a1"}],
        "owner_snapshot": [{"party_id": "o1", "parcel_uid": "39001-0001"},
                           {"party_id": "o1", "parcel_uid": "39003-0001"}],
        "parcel": [{"parcel_uid": "39001-0001", "jurisdiction": "39001",
                    "situs_address_id": "a1"}],
        "parcel_assessment": [{"parcel_uid": "39001-0001", "tax_year": 2025,
                               "appraised_total": 200000},
                              {"parcel_uid": "39003-0001", "tax_year": 2025,
                               "appraised_total": 100000}],
        "address": [{"address_id": "a1", "line1": "1 ELM TEST ST", **ADDR}],
    },
    LIENS: {
        "party": [{"party_id": "d1", "raw_name": "TESTOWNER ALPHA SMITH", "address_id": "a1"},
                  {"party_id": "c1", "raw_name": "TESTOWNER CREDIT LLC", "address_id": "a2"}],
        "instrument": [
            {"instrument_uid": "m1", "doc_type": "MORTGAGE", "recorded_on": "2018-05-01",
             "principal_amount": 50000},
            {"instrument_uid": "i1", "doc_type": "JUDGMENT_LIEN", "recorded_on": "2024-01-15",
             "principal_amount": 25000},
            {"instrument_uid": "m2", "doc_type": "MORTGAGE", "recorded_on": "2025-06-01",
             "principal_amount": 10000},
            {"instrument_uid": "i2", "doc_type": "JUDGMENT_LIEN", "recorded_on": "2023-01-15",
             "principal_amount": 9000},
            {"instrument_uid": "r2", "doc_type": "RELEASE", "recorded_on": "2023-06-01"},
            {"instrument_uid": "i3", "doc_type": "ABSTRACT_OF_JUDGMENT",
             "recorded_on": "2024-03-01", "principal_amount": 7000},
            {"instrument_uid": "i4", "doc_type": "JUDGMENT_LIEN", "recorded_on": "2024-02-01"},
            {"instrument_uid": "i5", "doc_type": "JUDGMENT_LIEN", "recorded_on": "2024-02-02",
             "doc_type_raw": "TEST BLIGHT JUDGMENT (satisfied)", "principal_amount": 500},
            {"instrument_uid": "i6", "doc_type": "JUDGMENT_LIEN", "recorded_on": "2024-02-03",
             "principal_amount": 5000}],
        "instrument_party": [
            {"instrument_uid": "i1", "party_id": "d1", "role": "debtor"},
            {"instrument_uid": "i1", "party_id": "c1", "role": "creditor"},
            {"instrument_uid": "i2", "party_id": "d1", "role": "debtor"},
            {"instrument_uid": "i3", "party_id": "d1", "role": "debtor"},
            {"instrument_uid": "i4", "party_id": "d1", "role": "debtor"},
            {"instrument_uid": "i5", "party_id": "d1", "role": "debtor"},
            {"instrument_uid": "i6", "party_id": "d1", "role": "debtor"}],
        "instrument_parcel": [{"instrument_uid": u, "parcel_uid": "39001-0001"}
                              for u in ("m1", "i1", "m2", "i2", "i4", "i5")]
                             + [{"instrument_uid": "i6", "parcel_uid": "39003-0001"}],
        "instrument_ref": [{"from_uid": "r2", "to_uid": "i2", "ref_type": "releases"}],
        "address": [{"address_id": "a1", "line1": "1 ELM TEST ST", **ADDR},
                    {"address_id": "a2", "line1": "9 ELM TEST ST", **ADDR}],
    },
}  # fmt: skip


@pytest.fixture
def con(tmp_path: Path) -> Any:
    write_sources(tmp_path / "lake", WORLD)
    return _index(tmp_path / "lake", tmp_path / "i.duckdb")


def test_judgment_rows(con: Any) -> None:
    rows = {r["judgment_ref"]: r for r in search.judgments(con, "OH", grades=("A", "B"))}
    # i2 is released by a recorded release, i5 is marked paid in its own record
    assert set(rows) == {f"{LIENS}:i1", f"{LIENS}:i3", f"{LIENS}:i4", f"{LIENS}:i6"}
    # county 39003 has no mortgage records in the index: equity behind the lien is unknown
    far = rows[f"{LIENS}:i6"]
    assert far["parcel_value"] == 100000 and far["mortgages_recorded"] is False
    assert far["equity_behind_lien"] is None and far["recoverable"] is None
    assert rows[f"{LIENS}:i1"]["mortgages_recorded"] is True
    docs = {d["instrument_uid"]: d for d in search.show_parcel(con, "39001-0001")[0]["documents"]}
    assert docs["i5"]["released"] and docs["i2"]["released"] and not docs["i1"]["released"]
    # no amount recorded: equity behind it known, recoverable unknown (never the equity)
    nil = rows[f"{LIENS}:i4"]
    assert nil["equity_behind_lien"] is not None and nil["recoverable"] is None
    j = rows[f"{LIENS}:i1"]
    assert (j["grade"], j["grade_rule"], j["parcel_uid"]) == ("A", "lien_names_parcel",
                                                               "39001-0001")  # fmt: skip
    assert j["creditors"] == ["TESTOWNER CREDIT LLC"]
    assert [s["ref"] for s in j["senior_items"]] == [f"{LIENS}:m1"]  # m2 is junior
    assert j["senior_known"] == 50000 and j["senior_unknown"] == 0
    assert (j["parcel_value"], j["value_basis"], j["value_tax_year"]) == (200000, "appraised",
                                                                          2025)  # fmt: skip
    assert j["equity_behind_lien"] == 150000 and j["recoverable"] == 25000
    assert j["name_records_in_state"] == 2  # the owner and the debtor records
    years = _sol_years().get("OH")
    assert j["enforceable_years"] == years
    assert (j["years_left"] is None) == (years is None)
    off = rows[f"{LIENS}:i3"]  # on no parcel, but the same debtor record's lien is: A
    assert off["parcel_uid"] is None and off["recoverable"] is None
    assert (off["grade"], off["grade_rule"]) == ("A", "same_record_lien_on_parcel")
    # best recoverable first; filters; the MCP tool gives the same rows
    assert search.judgments(con, "OH")[0]["judgment_ref"] == f"{LIENS}:i1"
    assert [r["judgment_ref"] for r in search.judgments(con, "OH", min_amount=10000)] == [
        f"{LIENS}:i1"
    ]
    assert search.judgments(con, "OH", on_parcel_only=True)[0]["recoverable"] == 25000
    # a minimum parcel value leaves out rows with no parcel value, and rows below it
    valued = {r["judgment_ref"] for r in search.judgments(con, "OH", min_value=1)}
    assert f"{LIENS}:i1" in valued and f"{LIENS}:i3" not in valued
    assert search.judgments(con, "OH", min_value=10**9) == []
    assert search.judgments(con, "TX") == []
    assert mcp_server.TOOLS and any(t["name"] == "judgments" for t in mcp_server.TOOLS)


OTHER = "oh.othercounty.liens"
NAME = "TESTOWNER ALPHA SMITH"


def test_unlinked_liens_are_graded_on_their_own_record(tmp_path: Path) -> None:
    """A lead pools every record of a name in the state, so its A (here from d1's lien on the
    owner's parcel) says nothing about a lien filed against another record of that name: each
    judgment is graded on its own record's address, ZIP or matcher pair, else C."""
    far = {"city": "OTHERVILLE", "state": "OH", "zip5": "44999"}
    world = dict(WORLD)
    world[OTHER] = {
        "party": [{"party_id": "d2", "raw_name": NAME, "address_id": "b1"},
                  {"party_id": "d3", "raw_name": NAME, "address_id": "a1"},
                  {"party_id": "d4", "raw_name": NAME, "address_id": "b3"}],
        "instrument": [{"instrument_uid": f"j{n}", "doc_type": "JUDGMENT_LIEN",
                        "recorded_on": "2024-04-01", "principal_amount": 3000}
                       for n in (2, 3, 4)],
        "instrument_party": [{"instrument_uid": f"j{n}", "party_id": f"d{n}", "role": "debtor"}
                             for n in (2, 3, 4)],
        "address": [{"address_id": "b1", "line1": "5 FAR TEST ST", **far},
                    {"address_id": "b3", "line1": "7 OAK TEST ST", **ADDR}],
    }  # fmt: skip
    write_sources(tmp_path / "lake", world)
    con = _index(tmp_path / "lake", tmp_path / "i.duckdb")
    rows = {r["judgment_ref"]: r for r in search.judgments(con, "OH", grades=("A", "B", "C"))}
    got = {n: (rows[f"{OTHER}:j{n}"]["grade"], rows[f"{OTHER}:j{n}"]["grade_rule"])
           for n in (2, 3, 4)}  # fmt: skip
    assert got[2] == ("C", "name_only_lead_lien_names_parcel")  # nothing ties it to the owner
    assert got[3][0] == "A"  # the owner's own address (as a matcher pair or by address)
    assert got[3][1] in ("same_record_matcher_auto", "same_record_name_address")
    assert got[4] == ("B", "same_record_name_zip")  # another street, the owner's ZIP
    # the owner's own record keeps its parcel grades
    assert rows[f"{LIENS}:i1"]["grade"] == "A" and rows[f"{LIENS}:i3"]["grade"] == "A"


TAXES = "wv.testdelinquent.taxes"
LISTING = {"certificate_no": "C-1", "status_raw": "certified", "times_listed": 2,
           "observed_on": "2026-06-01"}  # fmt: skip


def test_delinquent_tax_is_its_own_senior_line(tmp_path: Path) -> None:
    """A tax delinquency listing on the judgment's parcel is a senior line of its own (kind
    delinquent_property_tax), at the unknown amount the listing prints (none), so equity
    behind the lien is unknown; net equity (value minus open mortgages) is not netted by it,
    and the leads and parcel equity rows show it as a count."""
    world = dict(WORLD)
    world[TAXES] = {"tax_delinquency_snapshot": [{"parcel_uid": "39001-0001", **LISTING}]}
    write_sources(tmp_path / "lake", world)
    con = _index(tmp_path / "lake", tmp_path / "i.duckdb")
    j = {r["judgment_ref"]: r for r in search.judgments(con, "OH", grades=("A", "B"))}[
        f"{LIENS}:i1"]  # fmt: skip
    assert [(s["ref"], s["kind"]) for s in j["senior_items"]] == [
        (f"{LIENS}:m1", "mortgage"), (f"{TAXES}:C-1", "delinquent_property_tax")]  # fmt: skip
    tax = j["senior_items"][1]
    assert (tax["amount"], tax["status_raw"], tax["observed_on"], tax["recorded_on"]) == (
        None, "certified", date(2026, 6, 1), None)  # fmt: skip
    assert (j["senior_known"], j["senior_unknown"]) == (50000, 1)
    assert j["equity_behind_lien"] is None and j["recoverable"] is None
    checks = {c["check"]: c for c in j["collect_checks"]}
    assert checks["senior_debt"]["status"] == "unknown"
    assert "delinquent_property_tax" in checks["senior_debt"]["fact"]
    lead = con.execute("SELECT net_equity_known, equity_behind_lien, tax_delinquent_parcels "
                       "FROM leads WHERE debtor_name = ?", [NAME]).fetchone()  # fmt: skip
    assert lead == (140000, None, 1)  # 200,000 - the 50,000 and 10,000 mortgages, not netted
    pe = con.execute("SELECT equity_est, tax_delinquency_listings FROM parcel_equity "
                     "WHERE parcel_uid = '39001-0001'").fetchone()  # fmt: skip
    assert pe == (140000, 1)


def test_no_table_says_so(tmp_path: Path) -> None:
    from equity.search_index import connect

    with pytest.raises(LookupError, match="judgments_ranked"):
        search.judgments(connect(tmp_path / "e.duckdb"), "OH")


def test_lookup_tables(con: Any) -> None:
    """compact builds doc_parties (every instrument_parties row, sorted by document) and
    party_names (the names rows of the leads' and judgments' parties, sorted by party)."""
    n = con.execute("SELECT count(*) FROM instrument_parties").fetchone()[0]
    assert con.execute("SELECT count(*) FROM doc_parties").fetchone()[0] == n
    uids = [r[0] for r in con.execute("SELECT instrument_uid FROM doc_parties").fetchall()]
    assert uids == sorted(uids)
    got = {(s, p) for s, p in con.execute("SELECT source_id, party_id FROM party_names").fetchall()}
    assert {(LIENS, "d1"), ("oh.testcounty.parcels", "o1"), (LIENS, "c1")} <= got
    assert search.names_by_party(con, [(LIENS, "c1")]) == {(LIENS, "c1"): "TESTOWNER CREDIT LLC"}


def test_candidates_macro_matches_the_view(con: Any) -> None:
    """The per-state macro (built a state at a time) gives the view's rows for that state."""
    sql = "SELECT * EXCLUDE (matcher_rules) FROM {} ORDER BY ALL"
    view = con.execute(sql.format("v_debtor_owner_candidates WHERE state = 'OH'")).fetchall()
    macro = con.execute(sql.format("debtor_owner_candidates_for('OH')")).fetchall()
    assert view == macro and view
    assert con.execute(sql.format("debtor_owner_candidates_for('TX')")).fetchall() == []


def test_leads_in_buckets_match_whole_states(con: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """A big state split into name buckets gives the same leads (ids included) as one chunk,
    and a rerun resumes from the chunks already done."""
    import equity.search_index as si

    # the debt ages count days to today: a build either side of midnight differs by one
    sql = ("SELECT * EXCLUDE (first_debt_age_days, last_debt_age_days) FROM leads "
           "ORDER BY lead_id")  # fmt: skip
    whole = con.execute(sql).fetchall()
    monkeypatch.setattr(si, "LEADS_BUCKET", 1)  # every candidate its own bucket
    si.store_leads(con)
    assert con.execute(sql).fetchall() == whole
    # a failed run leaves _leads_new and _leads_done: the rerun skips the finished chunks
    calls: list[str] = []
    si.store_leads(con, log=calls.append, resume=True)
    assert con.execute(sql).fetchall() == whole


def test_judgments_in_buckets_match(con: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Judgments built one lead per bucket equal the whole-state build."""
    import equity.search_index as si

    sql = "SELECT * EXCLUDE (age_days, years_left) FROM judgments_ranked ORDER BY judgment_ref"
    whole = con.execute(sql).fetchall()
    monkeypatch.setattr(si, "JUDGMENTS_BUCKET", 1)
    si.store_judgments(con)
    assert con.execute(sql).fetchall() == whole


def _rules(tmp: Path, sol: dict[str, Any]) -> Path:
    import yaml

    d = tmp / "cfg"
    d.mkdir(exist_ok=True)
    (d / "sol.yaml").write_text(yaml.safe_dump({"states": {"OH": sol}}))
    (d / "state_rules_proposed.yaml").write_text(yaml.safe_dump({"status": "draft_for_approval",
        "states": {"OH": {"rules": {"judgment_lien_years": {"value": 5, "cite": "TEST 1",
                                                             "confidence": "high",
                                                             "approved_by": None}}}}}))  # fmt: skip
    (d / "exemptions_proposed.yaml").write_text(yaml.safe_dump({"states": {"OH": {
        "homestead_vs_judgment_creditor": "$1 test", "kind": "capped", "cap_usd": 1,
        "statute": "TEST 2", "verified": False}}}))  # fmt: skip
    return d


def test_collectability_sheet(con: Any, tmp_path: Path) -> None:
    """One judgment's sheet: the confirmed rule applied to its date, draft law with cites,
    the parcel's county and owners by name, and the unknowns named."""
    from datetime import date

    from equity import collect

    collect._config.cache_clear()
    cfg = _rules(tmp_path, {"judgment_enforceable_years": 5, "lien_years": 5, "renewable": True,
                            "statute": "TEST 1", "confirmed_by": "test"})  # fmt: skip
    s = collect.judgment_sheet(con, f"{LIENS}:i1", date(2026, 1, 15), cfg)
    assert s is not None
    c = s["clock"]
    assert c["confirmed"] and c["enforce_until"] == date(2029, 1, 15)
    assert c["lien_until"] == date(2029, 1, 15) and c["lien_days_left"] == 1096
    assert s["state_law"]["rules"]["judgment_lien_years"]["value"] == 5
    assert s["state_law"]["homestead"]["statute"] == "TEST 2"
    (p,) = s["property"]
    assert p["parcel_uid"] == "39001-0001" and p["county"] == "Adams County"
    assert [o["same_name_key_as_debtor"] for o in p["owners"]] == [True]
    released = {d["instrument_uid"]: d["released"] for d in p["documents"]}
    assert released["i2"] and not released["i1"]
    assert s["money"][0]["recoverable"] == 25000
    assert "homestead exemption is proposed research, not verified" in s["unknown"]
    # no confirmed rule: no dates, and the gap is named
    collect._config.cache_clear()
    (tmp_path / "x").mkdir()
    cfg2 = _rules(
        tmp_path / "x", {"judgment_enforceable_years": 5, "statute": None, "confirmed_by": None}
    )
    s2 = collect.judgment_sheet(con, f"{LIENS}:i6", date(2026, 1, 15), cfg2)
    assert s2 is not None and s2["clock"]["enforce_until"] is None
    assert any(u.startswith("no confirmed enforcement rule") for u in s2["unknown"])
    assert any("mortgages are not loaded" in u for u in s2["unknown"])
    assert collect.judgment_sheet(con, f"{LIENS}:nope") is None
    assert any(t["name"] == "judgment" for t in mcp_server.TOOLS)
    collect._config.cache_clear()


# -- court money judgments (equity.court_judgments) ---------------------------------------------

CIV = "fl.citrus.civil"  # a court_judgment source in config/debt_kinds.yaml; its county is Citrus
ZIP = {"city": "TESTVILLE", "state": "FL"}
STATUS = {1: "CLOSED - DISPOSED BY DEFAULT", 3: "CLOSED - DISMISSED AFTER HEARING"}
COURT: dict[str, dict[str, list[dict[str, Any]]]] = {
    "fl.testcounty.parcels": {
        "party": [{"party_id": "o1", "raw_name": "TESTOWNER ALPHA SMITH", "address_id": "a1"},
                  {"party_id": "o2", "raw_name": "TESTOWNER BRAVO LLC", "address_id": "a3",
                   "party_kind": "org"},
                  {"party_id": "o3", "raw_name": "TESTOWNER CHARLIE JONES", "address_id": "a4"},
                  {"party_id": "o4", "raw_name": "TESTOWNER FOXTROT LEE", "address_id": "a5"},
                  {"party_id": "o5", "raw_name": "TESTOWNER GOLF HALL SR", "address_id": "a6"}],
        "owner_snapshot": [{"party_id": "o1", "parcel_uid": "12017-0001"},
                           {"party_id": "o2", "parcel_uid": "12017-0002"},
                           {"party_id": "o3", "parcel_uid": "12017-0003"},
                           {"party_id": "o4", "parcel_uid": "12017-0004"},
                           {"party_id": "o5", "parcel_uid": "12017-0005"}],
        "parcel": [{"parcel_uid": f"12017-000{i}", "jurisdiction": "12017",
                    "situs_address_id": f"s{i}"} for i in range(1, 6)],
        "parcel_assessment": [{"parcel_uid": f"12017-000{i}", "tax_year": 2025,
                               "appraised_total": 100000 * i} for i in range(1, 6)],
        "address": [{"address_id": "a1", "line1": "1 ELM TEST ST", "zip5": "34450", **ZIP},
                    {"address_id": "a3", "line1": "3 ELM TEST ST", "zip5": "34451", **ZIP},
                    {"address_id": "a4", "line1": "4 ELM TEST ST", "zip5": "34452", **ZIP},
                    {"address_id": "a5", "line1": "5 ELM TEST ST", "zip5": "34453", **ZIP},
                    {"address_id": "a6", "line1": "6 ELM TEST ST", "zip5": "34454", **ZIP}]
                   + [{"address_id": f"s{i}", "line1": f"{i}0 OAK TEST RD", "zip5": "34460",
                       **ZIP} for i in range(1, 6)],
    },
    CIV: {
        "party": [{"party_id": "d1", "raw_name": "TESTOWNER ALPHA SMITH", "address_id": "a1"},
                  {"party_id": "d2", "raw_name": "TESTOWNER BRAVO LLC", "party_kind": "org"},
                  {"party_id": "d3", "raw_name": "TESTOWNER CHARLIE JONES",
                   "address_id": "x3"},
                  {"party_id": "d4", "raw_name": "TESTOWNER DELTA KING"},
                  {"party_id": "d5", "raw_name": "TESTOWNER FOXTROT LEE"},
                  {"party_id": "p1", "raw_name": "TESTOWNER CREDIT LLC"},
                  {"party_id": "p2", "raw_name": "CITY OF TESTVILLE"},
                  {"party_id": "d6", "raw_name": "TESTOWNER GOLF HALL JR", "address_id": "a6"}],
        "court_case": [{"case_uid": f"c{i}", "case_number_raw": f"2024-CA-{i}",
                        "court_id": "fl.test.civil", "nature_of_suit": "CONTRACT",
                        "filed_on": "2024-01-10", "status": STATUS.get(i)}
                       for i in range(1, 7)],
        "case_party": [{"case_uid": "c1", "party_id": "d1", "role": "defendant"},
                       {"case_uid": "c1", "party_id": "p1", "role": "plaintiff"},
                       {"case_uid": "c2", "party_id": "d2", "role": "defendant"},
                       {"case_uid": "c2", "party_id": "p1", "role": "plaintiff"},
                       {"case_uid": "c3", "party_id": "d3", "role": "defendant"},
                       {"case_uid": "c3", "party_id": "p2", "role": "plaintiff"},
                       {"case_uid": "c4", "party_id": "d4", "role": "defendant"},
                       {"case_uid": "c4", "party_id": "p1", "role": "plaintiff"},
                       {"case_uid": "c5", "party_id": "d5", "role": "defendant"},
                       {"case_uid": "c5", "party_id": "p1", "role": "plaintiff"},
                       {"case_uid": "c6", "party_id": "d6", "role": "defendant"},
                       {"case_uid": "c6", "party_id": "p1", "role": "plaintiff"}],
        "judgment": [{"judgment_uid": "j1", "case_uid": "c1", "entered_on": "2024-06-01",
                      "principal": 30000, "judgment_type": "default"},
                     {"judgment_uid": "j2", "case_uid": "c2", "entered_on": "2024-06-02",
                      "judgment_type": "default"},
                     {"judgment_uid": "j3", "case_uid": "c3", "entered_on": "2024-06-03",
                      "principal": 5000},
                     {"judgment_uid": "j4", "case_uid": "c4", "entered_on": "2024-06-04",
                      "principal": 7000},
                     {"judgment_uid": "j5", "case_uid": "c5", "entered_on": "2024-06-05",
                      "principal": 9000},
                     {"judgment_uid": "j6", "case_uid": "c6", "entered_on": "2024-06-06",
                      "principal": 4000}],
        "docket_entry": [
            {"case_uid": "c2", "entry_no": 5, "entry_date": "2024-06-02",
             "text": "FINAL JUDGMENT FOR PLAINTIFF IN THE AMOUNT OF $41,250.00"},
            {"case_uid": "c5", "entry_no": 9, "entry_date": "2025-01-10",
             "text": "SATISFACTION OF JUDGMENT FILED"}],
        "address": [{"address_id": "a1", "line1": "1 ELM TEST ST", "zip5": "34450", **ZIP},
                    {"address_id": "a6", "line1": "6 ELM TEST ST", "zip5": "34454", **ZIP},
                    {"address_id": "x3", "line1": "99 PINE TEST AVE", "zip5": "34452", **ZIP}],
    },
}  # fmt: skip


@pytest.fixture
def court(tmp_path: Path) -> Any:
    from equity.court_judgments import store_court_judgments

    write_sources(tmp_path / "lake", COURT)
    con = _index(tmp_path / "lake", tmp_path / "c.duckdb")
    store_court_judgments(con)
    return con


def test_court_judgments(court: Any) -> None:
    """Court cases' money judgments matched to owners by name: A on the same address, B on the
    same ZIP or a business in the court's county, nothing for a name no owner holds; the
    amount from the judgment or the docket text; a satisfied one hidden unless asked for."""
    rows = {r["judgment_ref"]: r for r in search.judgments(con=court, state="FL",
                                                           grades=("A", "B", "C"))}  # fmt: skip
    assert f"{CIV}:c3" not in rows  # dismissed: collect grade F, left out by default
    rows |= {r["judgment_ref"]: r for r in search.judgments(
        court, "FL", grades=("A", "B", "C"), collect_grades="F")}  # fmt: skip
    a, b_org, b_zip = rows[f"{CIV}:c1"], rows[f"{CIV}:c2"], rows[f"{CIV}:c3"]
    assert (a["grade"], a["grade_rule"], a["parcel_uid"]) == ("A", "same_name_same_address",
                                                               "12017-0001")  # fmt: skip
    assert (a["amount"], a["amount_basis"], a["creditor_type"]) == (30000, "judgment", "private")
    assert a["creditors"] == ["TESTOWNER CREDIT LLC"] and a["case_number"] == "2024-CA-1"
    assert (b_org["grade"], b_org["grade_rule"]) == ("B", "same_business_same_county")
    assert (b_org["amount"], b_org["amount_basis"]) == (41250, "docket_text")
    assert (b_zip["grade"], b_zip["grade_rule"]) == ("B", "same_name_same_zip")
    assert b_zip["creditor_type"] == "government"
    assert f"{CIV}:c5" not in rows  # its docket records a satisfaction
    every = {r["judgment_ref"]: r for r in search.judgments(
        court, "FL", grades=("A", "B", "C"), include_satisfied=True,
        collect_grades="ABCDF")}  # fmt: skip
    assert str(every[f"{CIV}:c5"]["satisfied_on"]) == "2025-01-10"
    nobody = court.execute("SELECT grade, grade_rule, parcel_uid FROM court_judgments "
                           "WHERE judgment_ref = ?", [f"{CIV}:c4"]).fetchall()  # fmt: skip
    assert nobody == [(None, "no_owner_match", None)]
    # the statute dates ride on every row; the court-only filter; the sheet reads it too
    assert "enforce_until" in a and "lien_until" in a
    # past the last day to enforce (FL: 20 years) a judgment is still a lead: shown, flagged
    # (answers Q4, Q10, Q14: flag, never drop); hide_expired leaves it out on request
    late = date(2100, 1, 1)
    late_rows = search.judgments(court, "FL", grades=("A",), as_of=late)
    assert [r["collect_grade"] for r in late_rows] == ["F"]  # past the window: a failed check
    assert late_rows[0]["enforce_days_left"] < 0
    assert {c["check"]: c["status"] for c in late_rows[0]["collect_checks"]}[
        "enforce_window"
    ] == "fail"
    assert not search.judgments(court, "FL", grades=("A",), as_of=late, hide_expired=True)
    assert not search.judgments(court, "FL", grades=("A",), as_of=late, collect_grades="ABCD")
    only = search.judgments(court, "FL", grades=("A",), kinds=("court_judgment",))
    assert [r["judgment_ref"] for r in only] == [f"{CIV}:c1"]
    from equity import collect

    sheet = collect.judgment_sheet(court, f"{CIV}:c1")
    assert sheet is not None and sheet["record"]["case_number"] == "2024-CA-1"
    assert sheet["property"][0]["owners"][0]["same_name_key_as_debtor"] is True
    # the collect grade: every check named, with the fact it read; what is missing lowers it
    status = {c["check"]: c["status"] for c in a["collect_checks"]}
    assert (status["identity"], status["amount"], status["standing"]) == ("pass",) * 3
    assert (status["title"], status["enforce_window"]) == ("pass", "pass")
    assert {"lien_recorded", "holder", "senior_debt", "transfers"} <= set(a["collect_missing"])
    assert a["collect_grade"] == "D" and a["collect_rubric"] == "draft"
    fails = [c for c in b_zip["collect_checks"] if c["status"] == "fail"]
    assert b_zip["collect_grade"] == "F" and [c["check"] for c in fails] == ["standing"]
    assert sheet["collect"]["grade"] == "D"
    # a JR debtor is not matched to an SR owner at the same address
    jr = court.execute("SELECT grade, grade_rule FROM court_judgments WHERE judgment_ref = ?",
                       [f"{CIV}:c6"]).fetchall()  # fmt: skip
    assert jr == [(None, "no_owner_match")]


def test_court_judgments_read_the_sources_own_endings(tmp_path: Path) -> None:
    """A judgment the source marks satisfied, and one it marks vacated (judgment_event, no
    docket text), are not listed as open; a partial payment leaves its judgment standing with
    the amount paid. The index loads judgment_event as judgment_events (the lines for
    search_index in the PR); here the table is made as that load would make it."""
    import copy

    from equity.court_judgments import store_court_judgments

    world = copy.deepcopy(COURT)
    world[CIV]["judgment_event"] = [
        {"judgment_uid": "j1", "event": "satisfied", "event_date": "2025-03-01"},
        {"judgment_uid": "j6", "event": "vacated", "event_date": "2025-04-01"},
        {"judgment_uid": "j3", "event": "partial_satisfaction", "event_date": "2025-05-01",
         "amount": 1000}]  # fmt: skip
    write_sources(tmp_path / "lake", world)
    con = _index(tmp_path / "lake", tmp_path / "c.duckdb")
    lake = (tmp_path / "lake" / CIV / "judgment_event").as_posix()
    con.execute(f"""CREATE OR REPLACE TABLE judgment_events AS
        SELECT source_id, judgment_uid, event, CAST(event_date AS DATE) AS event_date,
               CAST(amount AS DECIMAL(14, 2)) AS amount
        FROM read_parquet('{lake}/*.parquet', union_by_name = true)""")
    store_court_judgments(con)
    got = {r[0]: r[1:] for r in con.execute("""
        SELECT DISTINCT judgment_ref, CAST(satisfied_on AS VARCHAR), satisfaction_text,
               CAST(vacated_on AS VARCHAR), CAST(partial_satisfied_on AS VARCHAR),
               partial_satisfaction_text
        FROM court_judgments""").fetchall()}  # fmt: skip
    assert got[f"{CIV}:c1"][:3] == ("2025-03-01", "judgment_event: satisfied", None)
    assert got[f"{CIV}:c6"][:3] == (None, None, "2025-04-01")
    assert got[f"{CIV}:c3"] == (
        None,
        None,
        None,
        "2025-05-01",
        "judgment_event: partial_satisfaction, 1000.00 paid",
    )
    assert got[f"{CIV}:c5"][0] == "2025-01-10"  # the docket text still counts
    open_refs = {r["judgment_ref"] for r in search.judgments(
        con, "FL", grades=("A", "B", "C"), collect_grades="ABCDF")}  # fmt: skip
    assert f"{CIV}:c1" not in open_refs and f"{CIV}:c3" in open_refs


def test_the_build_loads_judgment_events_from_the_lake(tmp_path: Path) -> None:
    """The real index build (not a hand-made table) loads the lake's judgment_event into
    judgment_events, so court_judgments reads the source's own endings. Without the loader the
    table stays empty and a satisfied judgment is listed as open."""
    import copy

    world = copy.deepcopy(COURT)
    world[CIV]["judgment_event"] = [
        {"judgment_uid": "j1", "event": "satisfied", "event_date": "2025-03-01"},
        {"judgment_uid": "j6", "event": "vacated", "event_date": "2025-04-01"},
        {"judgment_uid": "j3", "event": "partial_satisfaction", "event_date": "2025-05-01",
         "amount": 1000}]  # fmt: skip
    write_sources(tmp_path / "lake", world)
    con = _index(tmp_path / "lake", tmp_path / "c.duckdb")
    # the build loaded the events; no CREATE/store by hand
    loaded = con.execute("SELECT count(*) FROM judgment_events").fetchone()
    assert loaded and loaded[0] == 3
    got = {r[0]: r[1:] for r in con.execute("""
        SELECT DISTINCT judgment_ref, CAST(satisfied_on AS VARCHAR), satisfaction_text,
               CAST(vacated_on AS VARCHAR), CAST(partial_satisfied_on AS VARCHAR)
        FROM court_judgments""").fetchall()}  # fmt: skip
    assert got[f"{CIV}:c1"][:3] == ("2025-03-01", "judgment_event: satisfied", None)
    assert got[f"{CIV}:c6"][:3] == (None, None, "2025-04-01")
    assert got[f"{CIV}:c3"][3] == "2025-05-01"
    open_refs = {r["judgment_ref"] for r in search.judgments(
        con, "FL", grades=("A", "B", "C"), collect_grades="ABCDF")}  # fmt: skip
    assert f"{CIV}:c1" not in open_refs  # satisfied, no longer an open lead
    assert f"{CIV}:c3" in open_refs  # only partly satisfied, still open


ENDED = "2015-01-10"  # the day every judgment below was entered
# case: (judgments, events (judgment, event, date[, amount]), docket lines, what is expected:
# (satisfied_on, vacated_on, partial_satisfied_on, words of partial_satisfaction_text))
ENDINGS: dict[str, tuple[int, list[tuple[Any, ...]], list[tuple[str, str]], tuple[Any, ...]]] = {
    "plain": (1, [(0, "satisfied", "2016-01-01")], [], ("2016-01-01", None, None, None)),
    "both ended": (2, [(0, "satisfied", "2016-01-01"), (1, "vacated", "2020-01-01")], [],
                   ("2016-01-01", None, None, None)),
    "one of two paid": (2, [(0, "satisfied", "2016-01-01")], [],
                        (None, None, "2016-01-01", "1 of 2 judgments satisfied")),
    # the docket's line of that same satisfaction must not end the whole case
    "one of two, docket": (2, [(0, "satisfied", "2016-01-01")],
                           [("2016-01-01", "SATISFACTION OF JUDGMENT")],
                           (None, None, "2016-01-01", "1 of 2 judgments satisfied")),
    "one of two vacated": (2, [(0, "vacated", "2016-01-01")], [],
                           (None, None, None, "1 of 2 judgments vacated")),
    "revived": (1, [(0, "satisfied", "2016-01-01"), (0, "revived", "2018-01-01")], [],
                (None, None, None, "then renewed or revived 2018-01-01")),
    "renewed": (1, [(0, "vacated", "2016-01-01"), (0, "renewed", "2024-01-01")], [],
                (None, None, None, "then renewed or revived 2024-01-01")),
    "before entry": (1, [(0, "satisfied", "2010-01-01")], [],
                     (None, None, None, "before the judgment was entered")),
    "year 3021": (1, [(0, "satisfied", "3021-03-01")], [],
                  (None, None, None, "a date still to come")),
    "printed twice": (1, [(0, "partial_satisfaction", "2016-01-01", 400)] * 2, [],
                      (None, None, "2016-01-01", "partial_satisfaction, 400.00 paid")),
    # an adapter that writes the line as "satisfied" does not free the other defendant
    "as to one": (1, [(0, "satisfied", "2016-01-01")],
                  [("2016-01-01", "SATISFACTION OF JUDGMENT AS TO TESTOWNER GONE QUILL ONLY")],
                  (None, None, "2016-01-01", "AS TO TESTOWNER GONE QUILL")),
    "set aside": (1, [(0, "satisfied", "2016-01-01")],
                  [("2016-01-01", "SATISFACTION OF JUDGMENT"),
                   ("2016-06-01", "ORDER VACATING SATISFACTION OF JUDGMENT")],
                  (None, None, None, None)),
}  # fmt: skip


def test_only_an_ending_that_holds_ends_a_case(tmp_path: Path) -> None:
    """A judgment another debtor still owes, one revived after its satisfaction, one whose
    satisfaction the court set aside, and one whose ending has a date that cannot be right, all
    stay open, and the row says why. A payment stored twice counts once."""
    civ: dict[str, list[dict[str, Any]]] = {k: [] for k in (
        "party", "court_case", "case_party", "judgment", "judgment_event",
        "docket_entry")}  # fmt: skip
    refs = {name: f"c{i}" for i, name in enumerate(ENDINGS)}
    for name, (judgments, events, docket, _want) in ENDINGS.items():
        c = refs[name]
        civ["court_case"].append({"case_uid": c, "court_id": CIV})
        civ["party"].append({"party_id": f"{c}d", "raw_name": f"TESTOWNER {c} QUILL"})
        civ["case_party"].append({"case_uid": c, "party_id": f"{c}d", "role": "defendant"})
        for i in range(judgments):
            civ["judgment"].append({"judgment_uid": f"{c}j{i}", "case_uid": c, "principal": 1000,
                                    "entered_on": ENDED, "judgment_type": "money"})  # fmt: skip
        for k, (i, event, on, *amount) in enumerate(events):
            civ["judgment_event"].append({"row_id": f"{c}e{k}", "judgment_uid": f"{c}j{i}",
                                          "event": event, "event_date": on,
                                          "amount": amount[0] if amount else None})  # fmt: skip
        for k, (on, text) in enumerate(docket):
            civ["docket_entry"].append({"case_uid": c, "entry_no": k, "entry_date": on,
                                        "text": text})  # fmt: skip
    write_sources(tmp_path / "lake", {CIV: civ})
    con = _index(tmp_path / "lake", tmp_path / "c.duckdb")
    got = {str(r[0]).split(":")[1]: r[1:] for r in con.execute("""
        SELECT DISTINCT judgment_ref, CAST(satisfied_on AS VARCHAR), CAST(vacated_on AS VARCHAR),
               CAST(partial_satisfied_on AS VARCHAR), partial_satisfaction_text
        FROM court_judgments""").fetchall()}  # fmt: skip
    for name, (*_, want) in ENDINGS.items():
        row = got[refs[name]]
        assert row[:3] == want[:3], name
        assert (row[3] is None) if want[3] is None else want[3] in row[3], name


def test_a_debtor_in_a_group_filing_owes_their_own_judgment(tmp_path: Path) -> None:
    """A creditor files three debtors' judgments under one number. Each debtor shows their own
    amount, date, ending and co-debtors, not the largest amount of the group. Where the source
    does not say whose each judgment is, the case stands as one."""
    people = {"a": "TESTOWNER ALPHA QUILL", "b": "TESTOWNER BRAVO QUILL",
              "c": "TESTOWNER CEDAR QUILL", "d": "TESTOWNER DELTA QUILL"}  # fmt: skip
    judgments = [("j1", 500, "2025-01-10"), ("j2", 90000, "2025-02-10"),
                 ("j3", 700, "2025-03-10")]  # fmt: skip
    owes = [("j1", "a"), ("j2", "b"), ("j3", "c"), ("j3", "d")]
    civ: dict[str, list[dict[str, Any]]] = {
        "party": [{"party_id": k + n, "raw_name": people[k]} for n in "12" for k in people],
        "court_case": [{"case_uid": f"g{n}", "court_id": CIV} for n in "12"],
        "case_party": [{"case_uid": f"g{n}", "party_id": k + n, "role": "debtor"}
                       for n in "12" for k in people],
        "judgment": [{"judgment_uid": j + n, "case_uid": f"g{n}", "entered_on": on,
                      "judgment_type": "money", "principal": amount}
                     for n in "12" for j, amount, on in judgments],
        # of the second group, nobody is named for j2
        "judgment_obligor": [{"judgment_uid": j + n, "party_id": k + n, "role": "debtor",
                              "liability": "unknown"}
                             for n in "12" for j, k in owes if (n, j) != ("2", "j2")],
        "judgment_event": [{"judgment_uid": "j1" + n, "event": "satisfied",
                            "event_date": "2026-01-05"} for n in "12"],
    }  # fmt: skip
    write_sources(tmp_path / "lake", {CIV: civ})
    con = _index(tmp_path / "lake", tmp_path / "c.duckdb")
    got = {
        str(r[0]).split(":")[1]: r[1:]
        for r in con.execute("""
        SELECT debtor_ref, amount, CAST(recorded_on AS VARCHAR), debt_status, obligor_count,
               judgment_uids, partial_satisfaction_text FROM court_judgments""").fetchall()
    }
    assert got["a1"] == (500, "2025-01-10", "paid", 1, ["j11"], None)
    assert got["b1"] == (90000, "2025-02-10", "open", 1, ["j21"], None)
    assert got["c1"] == got["d1"] == (700, "2025-03-10", "open", 2, ["j31"], None)
    # (dated by the judgments that still stand: j12 was paid)
    whole = (90000, "2025-02-10", "open", 3, ["j12", "j22", "j32"],
             "judgment_event: 1 of 3 judgments satisfied")  # fmt: skip
    assert [got[k + "2"] for k in people] == [whole] * 4
    # the totals count what is owed: three judgments in the first group, one case in the second
    rows = [{"judgment_ref": ref, "judgment_uids": uids, "amount": amount, "source_id": CIV,
             "debt_kind": "court_judgment", "amount_basis": "judgment"} for ref, uids, amount
            in con.execute("SELECT judgment_ref, judgment_uids, amount FROM court_judgments")
            .fetchall()]  # fmt: skip
    totals = search.judgment_totals(con, rows)
    assert (totals["claims"], totals["amount_total"]) == (4, 500 + 90000 + 700 + 90000)


A, B, C, D = (f"TESTOWNER {w} QUILL" for w in ("ALPHA", "BRAVO", "CEDAR", "DELTA"))
TWO = {"1": (500, "2020-01-10"), "2": (900, "2020-02-10")}
# a group filing: judgments (amount, entered on), who owes each, the court's events, its docket;
# what each debtor should then show (amount, entered on, status), and the total owed
GROUPS: dict[str, tuple[Any, ...]] = {
    "one paid, one vacated": (TWO, ["1a", "2b"], [("1", "satisfied", "2021-01-01"),
        ("2", "vacated", "2021-05-05")], [],
        {"a": (500, "2020-01-10", "paid"), "b": (900, "2020-02-10", "vacated")}, 1400),
    "satisfied as to one of two who owe it": (TWO, ["1a", "1b", "2c"],
        [("1", "satisfied", "2021-01-01")],
        [("2021-01-01", f"SATISFACTION OF JUDGMENT AS TO {A} ONLY")],
        {"a": (500, "2020-01-10", "paid"), "b": (500, "2020-01-10", "open"),
         "c": (900, "2020-02-10", "open")}, 1400),
    "one debtor owes both": (TWO, ["1a", "2b", "1c", "2c"], [], [],
        {"a": (500, "2020-01-10", "open"), "b": (900, "2020-02-10", "open"),
         "c": (900, "2020-01-10", "open")}, 1400),
    "a debtor no judgment names": (TWO, ["1a", "2b"], [], [],
        {"a": (500, "2020-01-10", "open"), "b": (900, "2020-02-10", "open"),
         "c": (900, "2020-01-10", "open")}, 1400),
    "the large one was paid": ({"1": (90000, "2010-01-10"), "2": (700, "2020-02-10"),
        "3": (50, "2021-01-01")}, ["1a", "2a", "3b"], [("1", "satisfied", "2012-01-01")], [],
        {"a": (700, "2020-02-10", "open"), "b": (50, "2021-01-01", "open")}, 750),
    "the docket satisfies the whole case": (TWO, ["1a", "2b"],
        [("1", "satisfied", "2021-01-01")], [("2021-01-04", "SATISFACTION OF JUDGMENT")],
        {"a": (500, "2020-01-10", "paid"), "b": (900, "2020-02-10", "paid")}, 1400),
    "paid, then revived": (TWO, ["1a", "2b"], [("1", "satisfied", "2021-01-01"),
        ("1", "revived", "2022-01-01"), ("2", "satisfied", "2021-02-01")], [],
        {"a": (500, "2020-01-10", "open"), "b": (900, "2020-02-10", "paid")}, 1400),
    "no amount, no date": ({"1": (None, "2020-01-10"), "2": (900, None)}, ["1a", "2b"], [], [],
        {"a": (None, "2020-01-10", "open"), "b": (900, None, "open")}, 900),
}  # fmt: skip


def test_each_debtor_of_a_group_filing_shows_what_they_owe(tmp_path: Path) -> None:
    names = {"a": A, "b": B, "c": C, "d": D}
    civ: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for n, (judgments, owes, events, docket, want, _total) in enumerate(GROUPS.values()):
        civ["court_case"].append({"case_uid": f"g{n}", "court_id": CIV})
        for k in want:
            civ["party"].append({"party_id": f"{k}{n}", "raw_name": names[k]})
            civ["case_party"].append({"case_uid": f"g{n}", "party_id": f"{k}{n}",
                                      "role": "debtor"})  # fmt: skip
        for j, (amount, on) in judgments.items():
            civ["judgment"].append({"judgment_uid": f"g{n}j{j}", "case_uid": f"g{n}",
                                    "entered_on": on, "judgment_type": "money",
                                    "principal": amount})  # fmt: skip
        for j, k in owes:
            civ["judgment_obligor"].append({"judgment_uid": f"g{n}j{j}", "party_id": f"{k}{n}",
                                            "role": "debtor", "liability": "unknown"})  # fmt: skip
        for i, (j, event, on) in enumerate(events):
            civ["judgment_event"].append({"row_id": f"{n}-{i}", "judgment_uid": f"g{n}j{j}",
                                          "event": event, "event_date": on})  # fmt: skip
        for i, (on, text) in enumerate(docket):
            civ["docket_entry"].append({"case_uid": f"g{n}", "entry_no": i, "entry_date": on,
                                        "text": text})  # fmt: skip
    write_sources(tmp_path / "lake", {CIV: civ})
    con = _index(tmp_path / "lake", tmp_path / "c.duckdb")
    rows = search._rows(con, "SELECT * FROM court_judgments", [])
    for n, (case, (*_, want, total)) in enumerate(GROUPS.items()):
        mine = [r for r in rows if r["judgment_ref"] == f"{CIV}:g{n}"]
        got = {r["debtor_ref"].split(":")[1][0]: (
            r["amount"], str(r["recorded_on"]) if r["recorded_on"] else None, r["debt_status"])
            for r in mine}  # fmt: skip
        assert got == want, case
        assert search.judgment_totals(con, mine)["amount_total"] == total, case
    # the recorded abstract of one of them is that claim, not one more
    first = [r for r in rows if r["judgment_ref"] == f"{CIV}:g0"]
    lien = {"judgment_ref": f"{LIENS}:i1", "source_id": LIENS, "debt_kind": "judgment_lien",
            "amount": 900.0, "recorded_on": date(2025, 3, 1),
            "linked_cases": [{"case_ref": f"{CIV}:g0", "link": "instrument_case"}]}  # fmt: skip
    totals = search.judgment_totals(con, [*first, lien])
    assert (totals["claims"], totals["amount_total"]) == (2, 1400)
    # and a debt whose date the source does not give is listed with the date unknown
    search.add_clock([dict(r) for r in rows])


def test_court_judgment_lists_delinquent_tax_ahead(tmp_path: Path) -> None:
    """A court judgment's senior items carry the same delinquent-tax line as judgments_ranked."""
    from equity.court_judgments import store_court_judgments

    world = dict(COURT)
    world[TAXES] = {"tax_delinquency_snapshot": [{"parcel_uid": "12017-0001", **LISTING}]}
    write_sources(tmp_path / "lake", world)
    con = _index(tmp_path / "lake", tmp_path / "c.duckdb")
    store_court_judgments(con)
    row = con.execute("SELECT senior_items, senior_unknown, equity_behind_lien FROM "
                      "court_judgments WHERE judgment_ref = ?",
                      [f"{CIV}:c1"]).fetchone()  # fmt: skip
    assert row is not None
    assert [(s["ref"], s["kind"], s["amount"]) for s in row[0]] == [
        (f"{TAXES}:C-1", "delinquent_property_tax", None)]  # fmt: skip
    assert (row[1], row[2]) == (1, None)


def test_collect_grade_fails_non_money_cases() -> None:
    """A foreclosure or eminent-domain case is not a money judgment against the debtor: F."""
    from equity.collect_grade import checks, grade, rubric

    cfg = rubric()
    base = {"doc_type": "COURT_JUDGMENT", "debt_kind": "court_judgment", "grade": "A",
            "state": "FL", "homestead": False, "case_status": "CLOSED - DISPOSED BY JUDGE",
            "parcel_uid": "12017-0001"}  # fmt: skip
    for suit, want in (("HOMESTEAD FC>50 <249", "fail"), ("EMINENT DOMAIN MAIN", "fail"),
                       ("REAL PROPERTY <50000", "fail"),
                       ("COUNTY CIVIL $8,001 TO $15,000", "pass")):  # fmt: skip
        cl = checks({**base, "nature_of_suit": suit}, 1, cfg)
        money = next(c for c in cl if c["check"] == "money_judgment")
        assert money["status"] == want, suit
        assert (grade(cl, "A", cfg) == "F") is (want == "fail")


def test_collect_grade_money_judgments_only() -> None:
    """Only court money judgments pass: tax suits, administrative fines, liens and code charges
    fail (F); a recorder index row passes only when its document is a recorded judgment."""
    from equity.collect_grade import checks, rubric

    cfg = rubric()

    def money(**row: object) -> str:
        cl = checks({"grade": "A", "parcel_uid": "12017-0001", **row}, 1, cfg)
        return next(c["status"] for c in cl if c["check"] == "money_judgment")

    assert money(debt_kind="court_judgment", source_id="tx.harris.tax_judgments",
                 doc_type="JUDGMENT_LIEN") == "fail"  # fmt: skip
    assert money(debt_kind="administrative_judgment", doc_type="JUDGMENT_LIEN") == "fail"
    assert money(debt_kind="tax_lien", doc_type="TAX_LIEN") == "fail"
    assert money(debt_kind="code_enforcement_charge", doc_type="LIEN") == "fail"
    assert money(debt_kind="recorded_judgment_or_lien", doc_type="ABSTRACT_OF_JUDGMENT") == "pass"
    assert money(debt_kind="recorded_judgment_or_lien", doc_type="FEDERAL_TAX_LIEN") == "fail"
    assert money(debt_kind="court_judgment", doc_type="JUDGMENT_LIEN") == "pass"
    assert money(debt_kind=None, source_id="xx.unlabelled", doc_type="JUDGMENT_LIEN") == "unknown"
    fjc = {"debt_kind": "court_judgment", "doc_type": "COURT_JUDGMENT",
           "source_id": "us.fjc.idb.direct.civil_judgments"}  # fmt: skip
    assert money(**fjc, nature_of_suit="220") == "fail"  # foreclosure
    assert money(**fjc, nature_of_suit="210") == "fail"  # land condemnation
    assert money(**fjc, nature_of_suit="190") == "pass"  # other contract


def _assignments(run: Path, rows: list[tuple[Any, ...]]) -> None:
    """A matcher run's claim_assignment.parquet (equity.matching.holders.compute)."""
    import duckdb

    run.mkdir(parents=True)
    c = duckdb.connect()
    c.execute(
        "CREATE TABLE a (uid VARCHAR, assigned_on DATE, basis VARCHAR, origin VARCHAR, "
        "from_uid VARCHAR, assignors VARCHAR[], assignees VARCHAR[], case_uid VARCHAR)"
    )
    c.executemany("INSERT INTO a VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
    c.execute(f"COPY a TO '{(run / 'claim_assignment.parquet').as_posix()}' (FORMAT PARQUET)")


def _holder(row: dict[str, Any]) -> dict[str, str]:
    return next(c for c in row["collect_checks"] if c["check"] == "holder")


def test_holder_of_record_from_the_run(tmp_path: Path) -> None:
    """A run's assignments of record load as m_claim_assignment: the latest assignment naming
    its assignee passes the holder check; one naming nobody, or none loaded, is unknown."""
    write_sources(tmp_path / "lake", WORLD)
    _assignments(tmp_path / "derived" / "oh", [
        ("i1", date(2024, 9, 1), "recorded", "instrument_ref", "x1",
         ["TESTOWNER CREDIT LLC"], ["TESTFUND ONE LLC"], None),
        ("i1", date(2025, 2, 1), "recorded", "instrument_ref", "x2",
         ["TESTFUND ONE LLC"], ["TESTFUND TWO LLC"], None),
        ("i3", date(2025, 3, 1), "docket", "judgment_event", None, None, None, None),
        ("i4", date(2025, 3, 1), "recorded", "instrument_ref", "x3", None,
         ["TESTFUND ONE LLC"], None)])  # fmt: skip
    con = _index(tmp_path / "lake", tmp_path / "i.duckdb")
    rows = {r["judgment_ref"]: r for r in search.judgments(con, "OH", grades=("A", "B"))}
    assert _holder(rows[f"{LIENS}:i1"]) == {
        "check": "holder", "status": "pass",
        "fact": "holder of record TESTFUND TWO LLC: 2025-02-01 TESTFUND ONE LLC to "
                "TESTFUND TWO LLC (recorded, x2)"}  # fmt: skip
    assert "holder" not in rows[f"{LIENS}:i1"]["collect_missing"]
    assert _holder(rows[f"{LIENS}:i3"])["fact"] == (
        "assigned, assignee not named: 2025-03-01 assignor not named to assignee not named "
        "(docket, judgment_event)"
    )
    assert _holder(rows[f"{LIENS}:i4"])["status"] == "pass"
    assert _holder(rows[f"{LIENS}:i6"]) == {
        "check": "holder", "status": "unknown",
        "fact": "no assignment of record loaded (the creditor of record may have sold it in "
                "a record not loaded)"}  # fmt: skip


def test_holder_of_record_of_a_court_case(tmp_path: Path) -> None:
    """A court case's row (judgment_ref <source>:<case_uid>) finds its judgments'
    assignments by case; another state's run does not count."""
    from equity.court_judgments import store_court_judgments

    write_sources(tmp_path / "lake", COURT)
    row = ("j1", date(2025, 1, 5), "docket", "judgment_event", None, None,
           ["TESTHOLDER TRUST"], "c1")  # fmt: skip
    _assignments(tmp_path / "derived" / "fl", [row])
    _assignments(tmp_path / "derived" / "ga", [("j2", *row[1:7], "c2")])
    con = _index(tmp_path / "lake", tmp_path / "c.duckdb")
    store_court_judgments(con)
    rows = {r["judgment_ref"]: r for r in search.judgments(
        con, "FL", grades=("A", "B", "C"), collect_grades="ABCDF")}  # fmt: skip
    assert _holder(rows[f"{CIV}:c1"])["fact"] == (
        "holder of record TESTHOLDER TRUST: 2025-01-05 assignor not named to TESTHOLDER TRUST "
        "(docket, judgment_event)"
    )
    assert _holder(rows[f"{CIV}:c2"])["status"] == "unknown"  # its run is another state's


def test_holder_check_before_assignments_were_loaded() -> None:
    """An index with no m_claim_assignment table says assignments were not collected."""
    import duckdb

    from equity.collect_grade import add_collect_grade

    con = duckdb.connect()
    [r] = add_collect_grade(con, [{"judgment_ref": f"{LIENS}:i1", "state": "OH",
                                   "grade": "A", "doc_type": "JUDGMENT_LIEN"}])  # fmt: skip
    assert _holder(r)["fact"] == "assignments of judgment not collected"


def test_claim_package(tmp_path: Path) -> None:
    """One judgment's claim package: the eight questions, the recorded assignment naming the
    holder the record shows, the other judgments against the same debtor record, every ref
    cited, the gaps named; a court judgment carries its case, parties and docket."""
    import copy

    from equity import claim_package as cp

    world = copy.deepcopy(WORLD)
    liens = world[LIENS]
    liens["party"].append({"party_id": "c2", "raw_name": "TESTOWNER BUYER LLC",
                           "address_id": "a2"})  # fmt: skip
    liens["instrument"].append({"instrument_uid": "a9", "doc_type": "ASSIGNMENT",
                                "recorded_on": "2025-02-01"})  # fmt: skip
    liens["instrument_party"] += [
        {"instrument_uid": "a9", "party_id": "c1", "role": "assignor"},
        {"instrument_uid": "a9", "party_id": "c2", "role": "assignee"},
    ]
    liens["instrument_ref"].append({"from_uid": "a9", "to_uid": "i1", "ref_type": "assigns"})
    # the debtor deeds 39001-0001 away after the judgment (2025-03-01): m1 ($50,000) is open
    # then, m2 is recorded later, the 2025 appraisal is $200,000
    liens["instrument"].append({"instrument_uid": "k9", "doc_type": "DEED",
                                "recorded_on": "2025-03-01", "consideration": 10})  # fmt: skip
    liens["instrument_party"].append({"instrument_uid": "k9", "party_id": "d1", "role": "grantor"})
    liens["instrument_parcel"].append({"instrument_uid": "k9", "parcel_uid": "39001-0001"})
    write_sources(tmp_path / "lake", world)
    con = _index(tmp_path / "lake", tmp_path / "i.duckdb")
    p = cp.package(con, f"{LIENS}:i1", date(2026, 1, 15))
    assert p is not None
    q = p["questions"]
    assert list(q) == ["1_owned", "2_who_enforces", "3_against_whom", "4_what_defeats",
                       "5_evidence", "6_first_step", "7_net", "8_alternatives"]  # fmt: skip
    assert (q["1_owned"]["amount"], str(q["1_owned"]["dated"])) == (25000, "2024-01-15")
    who = q["2_who_enforces"]
    assert who["creditors_of_record"] == ["TESTOWNER CREDIT LLC"]
    assert who["assignments"] == [{"ref": f"{LIENS}:a9", "recorded_on": date(2025, 2, 1),
                                   "assignors": ["TESTOWNER CREDIT LLC"],
                                   "assignees": ["TESTOWNER BUYER LLC"]}]  # fmt: skip
    assert q["3_against_whom"]["obligors"] == [
        {"ref": f"{LIENS}:d1", "role": "debtor", "name": "TESTOWNER ALPHA SMITH"}
    ]
    assert q["4_what_defeats"]["releases_or_satisfactions"] == []
    assert q["7_net"]["money"][0]["recoverable"] == 25000
    assert q["7_net"]["collect_grade"]["label"].startswith("DRAFT")
    others = {o["judgment_ref"] for o in q["8_alternatives"]["other_judgments_same_debtor_record"]}
    assert {f"{LIENS}:i3", f"{LIENS}:i4", f"{LIENS}:i6"} <= others
    assert f"{LIENS}:i1" not in others
    ev = set(q["5_evidence"])
    assert {f"{LIENS}:i1", f"{LIENS}:a9", f"{LIENS}:d1", f"{LIENS}:m1", "39001-0001"} <= ev
    assert any(s.startswith("the documents themselves") for s in q["6_first_step"])
    assert not any(s.startswith("no recorded assignment") for s in q["6_first_step"])
    roll = q["8_alternatives"]["asset_rollup"]
    assert [x["parcel_uid"] for x in roll["owned"]] == ["39001-0001", "39003-0001"]
    assert roll["owned"][0]["obligors"] == [f"{LIENS}:d1"]
    assert roll["owned_value_known"] == 300000
    (t,) = roll["transferred_after_judgment"]
    assert (t["deed"], t["parcel_uid"], t["days_after_judgment"]) == (
        f"{LIENS}:k9",
        "39001-0001",
        411,
    )
    assert t["value_at_transfer"]["value"] == 200000
    assert [m["ref"] for m in t["open_mortgages_at_transfer"]["mortgages"]] == [f"{LIENS}:m1"]
    assert t["equity_at_transfer"] == 150000
    md = cp.write(p, tmp_path / "out")
    text = md.read_text()
    assert "## 8. Alternatives" in text and "TESTOWNER BUYER LLC" in text
    assert "equity at transfer $150,000" in text
    assert (tmp_path / "out" / f"{LIENS}_i1_2026-01-15.json").exists()
    assert cp.package(con, f"{LIENS}:nope") is None


def test_claim_package_of_a_court_judgment(court: Any) -> None:
    from equity import claim_package as cp

    p = cp.package(court, f"{CIV}:c2")
    assert p is not None
    q = p["questions"]
    case = q["1_owned"]["case"]
    assert case is not None and case["ref"] == f"{CIV}:c2"
    assert any(p["role"] != "plaintiff" for p in q["3_against_whom"]["obligors"])
    assert any(s.startswith("no recorded assignment") for s in q["6_first_step"])
    c5 = cp.package(court, f"{CIV}:c5")
    assert c5 is not None and str(c5["questions"]["4_what_defeats"]["satisfied_on"]) == "2025-01-10"


def test_a_creditor_with_the_debtors_name_is_flagged(tmp_path: Path) -> None:
    """i6 names as its creditor a party with the debtor's own name: the row is flagged (the
    sides cannot be told apart), not dropped; i1's creditor is someone else."""
    world = {k: {t: list(v) for t, v in s.items()} for k, s in WORLD.items()}
    world[LIENS]["party"].append(
        {"party_id": "c2", "raw_name": "SMITH TESTOWNER ALPHA", "address_id": "a2"}
    )
    world[LIENS]["instrument_party"].append(
        {"instrument_uid": "i6", "party_id": "c2", "role": "creditor"}
    )
    write_sources(tmp_path / "lake", world)
    con = _index(tmp_path / "lake", tmp_path / "i.duckdb")
    rows = {r["judgment_ref"]: r for r in search.judgments(con, "OH", grades=("A", "B"))}
    assert rows[f"{LIENS}:i6"]["creditor_is_debtor"] is True
    assert rows[f"{LIENS}:i1"]["creditor_is_debtor"] is False
    assert rows[f"{LIENS}:i4"]["creditor_is_debtor"] is False  # no creditor named


def test_amount_labels_and_totals_count_each_claim_once(tmp_path: Path) -> None:
    """Each row says whether its amount is stated or unknown (never estimated), and the
    headline total counts a corrected or re-recorded judgment once, at its latest amount."""
    world = {k: {t: list(v) for t, v in s.items()} for k, s in WORLD.items()}
    liens = world[LIENS]
    liens["instrument"].append(
        {
            "instrument_uid": "i7",
            "doc_type": "JUDGMENT_LIEN",
            "recorded_on": "2024-05-01",
            "principal_amount": 26000,
        }
    )
    liens["instrument_party"].append({"instrument_uid": "i7", "party_id": "d1", "role": "debtor"})
    liens["instrument_parcel"].append({"instrument_uid": "i7", "parcel_uid": "39001-0001"})
    liens["instrument_ref"].append({"from_uid": "i7", "to_uid": "i1", "ref_type": "corrects"})
    write_sources(tmp_path / "lake", world)
    con = _index(tmp_path / "lake", tmp_path / "i.duckdb")
    rows = search.judgments(con, "OH", grades=("A", "B"))
    by = {r["judgment_ref"]: r for r in rows}
    assert (by[f"{LIENS}:i4"]["amount_label"], by[f"{LIENS}:i4"]["amount_basis"]) == (
        "unknown", None)  # fmt: skip
    assert (by[f"{LIENS}:i1"]["amount_label"], by[f"{LIENS}:i1"]["amount_basis"]) == (
        "actual", "recorded_index")  # fmt: skip
    assert {r["amount_label"] for r in rows} <= {"actual", "unknown"}
    t = search.judgment_totals(con, rows)
    assert t["rows"] == len(rows) == 5 and t["claims"] == 4
    assert t["merged"] == [f"{LIENS}:i7"]
    # i1 and its correction i7 count once at i7's amount; i3 and i6 as stated; i4 unknown
    assert t["amount_total"] == 26000 + 7000 + 5000
    assert (t["claims_with_amount"], t["claims_amount_unknown"]) == (3, 1)
    assert t["amount_basis"] == {"recorded_index": 3}
    con.close()
    out = mcp_server.call(
        "judgments",
        {"state": "OH", "grades": ["A", "B"], "with_totals": True},
        tmp_path / "i.duckdb",
    )
    assert out["totals"]["claims"] == 4 and len(out["rows"]) == 5


def test_court_judgments_carry_one_status_and_its_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A dated ending gives the status; else the case's printed status word, as
    config/debt_status.yaml maps it; a word it does not list stops the build."""
    import yaml

    from equity import debt_status
    from equity.court_judgments import store_court_judgments

    data = yaml.safe_load(debt_status.CONFIG.read_text())
    data["sources"][CIV] = {
        "fields": [
            {
                "field": "status",
                "table": "court_case",
                "blank": "open",
                "words": {STATUS[1]: "open", STATUS[3]: "dismissed"},
            }
        ]
    }
    config = tmp_path / "debt_status.yaml"
    config.write_text(yaml.safe_dump(data))
    monkeypatch.setattr(debt_status, "CONFIG", config)
    write_sources(tmp_path / "lake", COURT)
    con = _index(tmp_path / "lake", tmp_path / "c.duckdb")
    store_court_judgments(con)
    got = dict((r[0], (r[1], r[2])) for r in con.execute(
        "SELECT DISTINCT judgment_ref, debt_status, debt_status_reason FROM court_judgments"
    ).fetchall())  # fmt: skip
    assert got[f"{CIV}:c1"] == ("open", f"status={STATUS[1]}")
    assert got[f"{CIV}:c3"] == ("dismissed", f"status={STATUS[3]}")
    assert got[f"{CIV}:c5"][0] == "paid"  # its docket text: satisfied
    del data["sources"][CIV]["fields"][0]["words"][STATUS[3]]
    config.write_text(yaml.safe_dump(data))
    with pytest.raises(debt_status.UnknownStatusWord, match="DISMISSED AFTER HEARING"):
        store_court_judgments(con)


def test_the_grade_tool_agrees_with_the_judgment_list(court: Any) -> None:
    """--grade gives a listed pair the grade the list gives it: the same ZIP counts at the
    property as well as at the owner's mailing address, and a business is matched to its
    namesake in the court's own county."""
    rules = {"same_name_same_address": "name_address", "same_name_same_zip": "name_zip",
             "same_business_same_county": "business_county",
             "same_name_same_state": "name_only"}  # fmt: skip
    seen = set()
    for r in court.execute("SELECT debtor_ref, owner_refs, grade, grade_rule FROM court_judgments "
                           "WHERE parcel_uid IS NOT NULL").fetchall():  # fmt: skip
        got = [search.grade_pair(court, r[0], ref) for ref in r[1]]
        assert (r[2], rules[r[3]]) in [(g["grade"], g["rule"]) for g in got], r
        seen.add(r[3])
    assert {"same_business_same_county", "same_name_same_zip"} <= seen


def test_a_business_match_needs_the_courts_county_and_a_business(court: Any) -> None:
    def grade() -> str:
        return str(search.grade_pair(court, *pair)["rule"])

    debtor, owners = court.execute(
        "SELECT debtor_ref, owner_refs FROM court_judgments "
        "WHERE grade_rule = 'same_business_same_county'").fetchone()  # fmt: skip
    pair = (debtor, owners[0])
    src, pid = debtor.split(":", 1)
    assert grade() == "business_county"
    court.execute("UPDATE names SET party_kind = 'person', org_form = NULL "
                  "WHERE source_id = ? AND party_id = ?", [src, pid])  # fmt: skip
    assert grade() == "name_only"  # a person's namesake in the county is a lead only
    court.execute("UPDATE names SET party_kind = 'org' WHERE source_id = ? AND party_id = ?",
                  [src, pid])  # fmt: skip
    court.execute("UPDATE owners SET parcel_uid = '12086' || substr(parcel_uid, 6)")
    assert grade() == "name_only"  # a parcel in another county


def test_the_propertys_own_zip_counts(court: Any) -> None:
    debtor, owners = court.execute(
        "SELECT debtor_ref, owner_refs FROM court_judgments "
        "WHERE grade_rule = 'same_name_same_zip'").fetchone()  # fmt: skip
    osrc, opid = owners[0].split(":", 1)
    dsrc, dpid = debtor.split(":", 1)
    court.execute("UPDATE names SET address_id = NULL WHERE source_id = ? AND party_id = ?",
                  [osrc, opid])  # fmt: skip
    court.execute("INSERT INTO addresses (address_id, zip5) SELECT 'situs-z', a.zip5 FROM names n "
                  "JOIN addresses a USING (address_id) WHERE n.source_id = ? AND n.party_id = ?",
                  [dsrc, dpid])  # fmt: skip
    court.execute("UPDATE parcels SET situs_address_id = 'situs-z' WHERE parcel_uid IN "
                  "(SELECT parcel_uid FROM owners WHERE source_id = ? AND party_id = ?)",
                  [osrc, opid])  # fmt: skip
    got = search.grade_pair(court, debtor, owners[0])
    assert (got["grade"], got["rule"]) == ("B", "name_zip") and "property" in got["evidence"][0]


@pytest.mark.parametrize("street", ["a-first", "z-last"])
def test_every_address_a_record_carries_is_compared(court: Any, street: str) -> None:
    """One debtor printed twice in a case, once with an address elsewhere: the ZIP that matches
    counts whichever row is read first."""
    debtor, owners = court.execute(
        "SELECT debtor_ref, owner_refs FROM court_judgments "
        "WHERE grade_rule = 'same_name_same_zip'").fetchone()  # fmt: skip
    src, pid = debtor.split(":", 1)
    court.execute("INSERT INTO addresses (address_id, zip5) VALUES (?, '99999')", [street])
    court.execute("CREATE TEMP TABLE one AS SELECT * REPLACE (? AS address_id) FROM names "
                  "WHERE source_id = ? AND party_id = ?", [street, src, pid])  # fmt: skip
    court.execute("INSERT INTO names SELECT * FROM one")
    got = search.grade_pair(court, debtor, owners[0])
    assert (got["grade"], got["rule"]) == ("B", "name_zip")


def test_a_business_that_only_sued_is_not_matched_on_the_county(court: Any) -> None:
    debtor, owners = court.execute(
        "SELECT debtor_ref, owner_refs FROM court_judgments "
        "WHERE grade_rule = 'same_business_same_county'").fetchone()  # fmt: skip
    pid = debtor.split(":", 1)[1]
    court.execute("UPDATE case_parties SET role = 'plaintiff' WHERE party_id = ?", [pid])
    assert search.grade_pair(court, debtor, owners[0])["rule"] == "name_only"
    court.execute("UPDATE case_parties SET role = 'debtor' WHERE party_id = ?", [pid])
    assert search.grade_pair(court, debtor, owners[0])["rule"] == "business_county"
    court.execute("UPDATE judgments SET entered_on = NULL")  # not entered: nothing is owed yet
    assert search.grade_pair(court, debtor, owners[0])["rule"] == "name_only"


def test_a_junior_printed_once_without_jr_is_still_not_his_father(court: Any) -> None:
    from equity.court_judgments import store_court_judgments

    debtor, owners = court.execute(
        "SELECT debtor_ref, owner_refs FROM court_judgments "
        "WHERE grade_rule = 'same_name_same_address'").fetchone()  # fmt: skip
    (ds, dp), (os_, op) = debtor.split(":", 1), owners[0].split(":", 1)
    court.execute("CREATE TEMP TABLE one AS SELECT * REPLACE (raw_name || ' JR' AS raw_name) "
                  "FROM names WHERE source_id = ? AND party_id = ?", [ds, dp])  # fmt: skip
    court.execute("INSERT INTO names SELECT * FROM one")  # the record says both
    assert search.grade_pair(court, debtor, owners[0])["grade"] == "A"
    court.execute("UPDATE names SET raw_name = raw_name || ' SR' WHERE source_id = ? AND "
                  "party_id = ?", [os_, op])  # fmt: skip
    assert search.grade_pair(court, debtor, owners[0])["rule"] == "suffix_conflict"
    store_court_judgments(court)
    assert not court.execute(
        "SELECT 1 FROM court_judgments WHERE debtor_ref = ? AND list_contains(owner_refs, ?)",
        [debtor, owners[0]],
    ).fetchall()


def test_a_companys_second_fund_is_another_company(court: Any) -> None:
    """name_key drops II, as it drops JR: TEST FUND LLC and TEST FUND II LLC share a key and
    often an address, but not their debts."""
    from equity.court_judgments import store_court_judgments

    debtor, owners = court.execute(
        "SELECT debtor_ref, owner_refs FROM court_judgments "
        "WHERE grade_rule = 'same_business_same_county'").fetchone()  # fmt: skip
    src, pid = owners[0].split(":", 1)
    court.execute("UPDATE names SET raw_name = raw_name || ' II' WHERE source_id = ? AND "
                  "party_id = ?", [src, pid])  # fmt: skip
    assert search.grade_pair(court, debtor, owners[0])["rule"] == "suffix_conflict"
    store_court_judgments(court)
    assert not court.execute(
        "SELECT 1 FROM court_judgments WHERE debtor_ref = ? AND list_contains(owner_refs, ?)",
        [debtor, owners[0]],
    ).fetchall()


def test_a_matcher_link_does_not_outweigh_junior_and_senior(court: Any) -> None:
    debtor, owners = court.execute(
        "SELECT debtor_ref, owner_refs FROM court_judgments "
        "WHERE grade_rule = 'same_name_same_address'").fetchone()  # fmt: skip
    (ds, dp), (os_, op) = debtor.split(":", 1), owners[0].split(":", 1)
    court.execute("INSERT INTO m_matches (debtor_party_id, owner_party_id, rule_id, decision) "
                  "VALUES (?, ?, 'person_name_zip', 'review')", [dp, op])  # fmt: skip
    court.execute("CREATE TEMP TABLE one AS SELECT * REPLACE ('TESTOWNER ALIAS' AS raw_name, "
                  "name_key('TESTOWNER ALIAS') AS name_key) FROM names WHERE source_id = ? AND "
                  "party_id = ?", [ds, dp])  # fmt: skip
    court.execute("INSERT INTO names SELECT * FROM one")
    for ref, sfx in (((ds, dp), " JR"), ((os_, op), " SR")):
        court.execute("UPDATE names SET raw_name = raw_name || ? WHERE source_id = ? AND "
                      "party_id = ? AND raw_name <> 'TESTOWNER ALIAS'", [sfx, *ref])  # fmt: skip
    assert search.grade_pair(court, debtor, owners[0])["grade"] == "reject"
