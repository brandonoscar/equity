"""The stored judgments table (search_index.store_judgments) and its search: one row per open
judgment of a graded lead, A where it is recorded against the debtor's own parcel, with the
creditor, senior debt itemized (an earlier mortgage counts, a later one does not), value
basis and year, equity behind the lien and the recoverable amount; released judgments are
left out, and a judgment on no parcel keeps the lead's grade with equity unknown."""

from __future__ import annotations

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
    assert search.judgments(con, "TX") == []
    assert mcp_server.TOOLS and any(t["name"] == "judgments" for t in mcp_server.TOOLS)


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

    whole = con.execute("SELECT * FROM leads ORDER BY lead_id").fetchall()
    monkeypatch.setattr(si, "LEADS_BUCKET", 1)  # every candidate its own bucket
    si.store_leads(con)
    assert con.execute("SELECT * FROM leads ORDER BY lead_id").fetchall() == whole
    # a failed run leaves _leads_new and _leads_done: the rerun skips the finished chunks
    calls: list[str] = []
    si.store_leads(con, log=calls.append, resume=True)
    assert con.execute("SELECT * FROM leads ORDER BY lead_id").fetchall() == whole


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
