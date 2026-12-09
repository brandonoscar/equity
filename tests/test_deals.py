"""Deal pipeline (equity.deals): checks pass, fail or block, a deal advances only when every
check of its stage passes, owner settings and decisions are never defaulted, and every open
deal is watched. Synthetic deals only (TESTOWNER names)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

from equity import deals, watch

TODAY = date(2026, 12, 9)
GATE = {"min_identifiers": 2, "licensing": {"OH": "licensed", "NY": None}}


def _wf(**settings: Any) -> dict[str, Any]:
    wf = deals.workflow()
    wf["settings"] = {**wf["settings"], **settings}
    return wf


def _deal(**kw: Any) -> dict[str, Any]:
    row = {
        "state": "OH",
        "debtor_name": "TESTOWNER ALPHA LLC",
        "debtor_ref": "oh.t:d1",
        "parcel_uid": "39049-0001",
        "amount": 250000.0,
        "parcel_value": 400000.0,
        "collect_grade": "D",
        "grade": "C",
        "grade_rule": "same_name_same_state",
        "recorded_on": date(2024, 1, 2),
        "enforce_until": date(2045, 1, 2),
    }
    d = deals.new_deal("testowner-alpha", "us.t:case1", {**row, **kw}, deals.workflow())
    return d


def test_stage_config_is_well_formed() -> None:
    wf = deals.workflow()
    ids = deals.stage_ids(wf)
    assert ids[0] == "lead" and ids[-1] == "closed" and len(ids) == len(set(ids))
    for s in wf["stages"]:
        assert s["title"] and s["owner"] in {"tools", "claude", "brandon", "attorney"}
        for c in s.get("checks") or []:  # every check is a known form with an operator
            deals.run_check(_deal(), c, wf, GATE, TODAY)


def test_new_deal_prefills_from_the_index_row_with_sources() -> None:
    d = _deal()
    assert d["stage"] == "lead" and d["state"] == "OH"
    assert d["facts"]["fjc_amount"]["value"] == 250000.0
    assert d["facts"]["judgment_date"]["value"] == "2024-01-02"
    assert all(f["source"] == "index:us.t:case1" for f in d["facts"].values())
    assert d["deadlines"]["enforce_until"]["date"] == "2045-01-02"
    assert "amount_confirmed" not in d["facts"]  # the index amount is never "confirmed"


def test_a_fact_needs_a_source_and_a_decision_needs_its_maker() -> None:
    d = _deal()
    with pytest.raises(ValueError, match="source"):
        deals.set_fact(d, "amount_confirmed", 1, "")
    with pytest.raises(ValueError, match="--by"):
        deals.decide(d, "go", True, " ")


def test_advance_only_when_every_check_passes() -> None:
    wf, d = _wf(), _deal()
    moved, _ = deals.advance(d, wf, GATE, TODAY)
    assert moved and d["stage"] == "confirm_judgment"
    moved, res = deals.advance(d, wf, GATE, TODAY)  # nothing confirmed yet: blocked
    assert not moved and d["stage"] == "confirm_judgment"
    assert {r["status"] for r in res} == {"blocked"}
    for k, v in (
        ("amount_confirmed", 218435.0),
        ("amount_source_kind", "court_document"),
        ("debtor_liable", True),
        ("satisfied", False),
        ("on_appeal", True),
    ):
        deals.set_fact(d, k, v, "https://example.test/judgment.pdf")
    moved, res = deals.advance(d, wf, GATE, TODAY)
    assert not moved and [r["check"] for r in res if r["status"] == "fail"] == ["fact:on_appeal"]
    deals.set_fact(d, "on_appeal", False, "docket")
    assert deals.advance(d, wf, GATE, TODAY)[0] and d["stage"] == "confirm_debtor"
    assert any("advanced confirm_judgment -> confirm_debtor" in e["event"] for e in d["log"])


def test_amount_below_the_setting_fails_and_a_null_setting_blocks() -> None:
    d = _deal()
    d["stage"] = "confirm_judgment"
    deals.set_fact(d, "amount_confirmed", 99999, "doc")
    res = {r["check"]: r for r in deals.checks(d, _wf(), GATE, TODAY)}
    assert res["fact:amount_confirmed"]["status"] == "fail"
    d["stage"] = "confirm_property"
    deals.set_fact(d, "net_equity", 1_000_000, "county records")
    res = {r["check"]: r for r in deals.checks(d, _wf(min_net_equity=None), GATE, TODAY)}
    assert res["fact:net_equity"]["status"] == "blocked"
    assert "min_net_equity" in res["fact:net_equity"]["why"]
    res = {r["check"]: r for r in deals.checks(d, _wf(min_net_equity=50000), GATE, TODAY)}
    assert res["fact:net_equity"]["status"] == "pass"


def test_identifiers_licensing_and_days_left() -> None:
    d = _deal()
    wf = _wf()
    d["stage"] = "confirm_debtor"
    deals.set_fact(d, "identifiers", 1, "registry + deed")
    res = {r["check"]: r["status"] for r in deals.checks(d, wf, GATE, TODAY)}
    assert res["identifiers"] == "fail"
    assert {r["check"]: r["status"] for r in deals.checks(d, wf, {}, TODAY)}[
        "identifiers"
    ] == "blocked"
    d["stage"] = "licensing"
    assert deals.checks(d, wf, GATE, TODAY)[0]["status"] == "pass"  # OH licensed
    d["state"] = "NY"
    assert deals.checks(d, wf, GATE, TODAY)[0]["status"] == "blocked"  # NY not decided
    d["state"] = "TX"
    assert (
        deals.checks(d, wf, {"licensing": {"TX": "required_unlicensed"}}, TODAY)[0]["status"]
        == "fail"
    )
    d["stage"] = "clock"
    deals.set_deadline(d, "enforce_until", date(2027, 6, 8), "MS 7-year rule")
    res = {r["check"]: r for r in deals.checks(d, wf, GATE, TODAY)}
    assert res["days_left:enforce_until"]["status"] == "fail"  # 181 days < 365


def test_decide_stage_needs_owner_decisions() -> None:
    d = _deal()
    d["stage"] = "decide"
    assert {r["status"] for r in deals.checks(d, _wf(), GATE, TODAY)} == {"blocked"}
    deals.decide(d, "go", True, "Brandon")
    deals.decide(d, "offer_price", 20000, "Brandon")
    assert {r["status"] for r in deals.checks(d, _wf(), GATE, TODAY)} == {"pass"}


def test_save_load_board_due_and_watch(tmp_path: Path) -> None:
    root = tmp_path / "deals"
    d = _deal()
    deals.set_deadline(d, "renewal", date(2027, 1, 8), "state rule")
    deals.save(d, root)
    other = _deal(debtor_name="TESTOWNER BETA INC", parcel_uid="39049-0002")
    other["id"], other["stage"] = "testowner-beta", "closed"
    deals.save(other, root)
    assert deals.load("testowner-alpha", root)["facts"]["fjc_amount"]["value"] == 250000.0
    board = deals.render_board(deals.all_deals(root), deals.workflow())
    assert "DRAFT" in board and "testowner-alpha" in board and "$250,000 unconfirmed" in board
    got = deals.due(deals.all_deals(root), 60, TODAY)
    assert [(x["deal"], x["deadline"], x["days_left"]) for x in got] == [
        ("testowner-alpha", "renewal", 30)
    ]
    assert deals.watch_entries(root) == [
        {"ref": "oh.t:d1", "deal": "testowner-alpha"},
        {"parcel": "39049-0001", "deal": "testowner-alpha"},
    ]
    assert "## Facts" in deals.render_show(d) and "fjc_amount" in deals.render_show(d)
    assert "owner claude" in deals.render_checks(
        d | {"stage": "confirm_judgment"}, [], deals.workflow()
    )
    with pytest.raises(ValueError, match="deal id"):
        deals.path_of("../x", root)
    with pytest.raises(FileNotFoundError):
        deals.load("nope", root)


def test_watch_run_includes_open_deals(tmp_path: Path) -> None:
    root = tmp_path / "deals"
    deals.save(_deal(), root)
    db = tmp_path / "w.duckdb"
    duckdb.connect(str(db)).close()
    seen: list[list[dict[str, Any]]] = []

    def fake_check(con: Any, entries: list[dict[str, Any]], state: Path) -> list[dict[str, Any]]:
        seen.append(entries)
        return []

    orig = watch.check
    watch.check = fake_check  # type: ignore[assignment]
    try:
        assert watch.run(db, tmp_path / "none.yaml", tmp_path / "out") is None
        res = watch.run(db, tmp_path / "none.yaml", tmp_path / "out", deals_dir=root)
    finally:
        watch.check = orig  # type: ignore[assignment]
    assert res == [] and [watch.entry_key(e) for e in seen[0]] == [
        "ref:oh.t:d1",
        "parcel:39049-0001",
    ]


def test_index_row_reads_court_judgments(tmp_path: Path) -> None:
    from equity.search_index import connect

    con = connect(tmp_path / "i.duckdb")
    con.execute("""CREATE TABLE court_judgments AS SELECT 'us.t:case1' AS judgment_ref,
        'OH' AS state, 'TESTOWNER ALPHA LLC' AS debtor_name, 'C' AS grade,
        'same_name_same_state' AS grade_rule, 'court_judgment' AS debt_kind,
        'COURT_JUDGMENT' AS doc_type, DATE '2024-01-02' AS recorded_on, 250000.0 AS amount,
        p AS parcel_uid, v AS parcel_value, 'us.fjc.idb.direct.civil_judgments' AS source_id
        FROM (VALUES ('39049-0001', NULL), ('39049-0002', 90000.0),
                     ('39049-0003', 5000.0)) t(p, v)""")
    row = deals.index_row(con, "us.t:case1")
    assert row and row["debtor_name"] == "TESTOWNER ALPHA LLC" and row["collect_grade"]
    assert row["parcel_uid"] == "39049-0002"  # one row per parcel: the most valuable one
    assert deals.index_row(con, "us.t:case1", "39049-0003")["parcel_value"] == 5000.0  # type: ignore[index]
    assert deals.index_row(con, "us.t:none") is None
    d = deals.new_deal(deals.slug(row["debtor_name"]), "us.t:case1", row, deals.workflow())
    assert d["id"] == "testowner-alpha" and yaml.safe_dump(d)  # plain YAML types only


def test_parse_value_and_slug() -> None:
    assert deals.parse_value("true") is True and deals.parse_value("12.5") == 12.5
    assert deals.parse_value("2026-01-02") == "2026-01-02" and deals.parse_value("null") is None
    assert deals.slug("Son of Polisi, Inc., et al") == "son-of-polisi"


def test_pacer_list_orders_by_deadline_and_skips_dead_deals() -> None:
    wf = _wf()
    soon = _deal()
    soon["judgment_ref"] = (
        "us.fjc.idb.direct.civil_judgments:us.azd:2:1603660:2016-10-21#2017-05-25"
    )
    deals.set_deadline(soon, "enforce_until", date(2027, 5, 25), "rule")
    deals.set_fact(soon, "fjc_note", 1, "https://www.govinfo.gov/content/pkg/X/pdf/X-0.pdf")
    deals.set_fact(soon, "news", 1, "https://news.example.test/story")
    later = _deal()
    later["id"] = "testowner-beta"
    for k, v in (("amount_confirmed", 200000), ("amount_source_kind", "court_document"),
                 ("debtor_liable", True)):  # fmt: skip
        deals.set_fact(later, k, v, "https://ecf.ohsd.uscourts.gov/doc1")
    deals.set_deadline(later, "enforce_until", date(2040, 1, 1), "rule")
    dead = _deal()
    dead["id"] = "testowner-gamma"
    deals.set_fact(dead, "satisfied", True, "docket")
    plan = deals.pacer_list([later, dead, soon], wf, GATE, TODAY)
    assert [p["deal"] for p in plan["pulls"]] == ["testowner-alpha", "testowner-beta"]
    first, second = plan["pulls"]
    assert first["case"] == "2:16-cv-03660" and first["ecf"] == "https://ecf.azd.uscourts.gov"
    assert first["docs"] == ["docket report", "judgment"] and first["max_fee"] == 6.0
    assert first["free_copies"] == ["https://www.govinfo.gov/content/pkg/X/pdf/X-0.pdf"]
    assert second["docs"] == ["docket report"] and second["ecf"] is None
    assert plan["skipped"] == [
        {"deal": "testowner-gamma", "why": "fact satisfied = True (needs False)"}
    ]
    assert plan["max_total"] == 9.0 and plan["max_dockets"] == 6.0
    text = deals.render_pacer(plan, TODAY)
    assert "never by party name" in text and "at most $6.00" in text and "testowner-gamma" in text


def test_drop_takes_a_deal_off_the_board_and_reopen_puts_it_back(tmp_path: Path) -> None:
    root, wf = tmp_path / "deals", _wf()
    d = _deal()
    deals.set_deadline(d, "enforce_until", date(2027, 1, 1), "rule")
    with pytest.raises(ValueError, match="--reason"):
        deals.drop(d, " ", "Brandon")
    with pytest.raises(ValueError, match="--by"):
        deals.drop(d, "paid", "")
    deals.drop(d, "reported paid (DE 96)", "Brandon")
    with pytest.raises(ValueError, match="already dropped"):
        deals.drop(d, "again", "Brandon")
    assert not deals.is_open(d) and d["dropped"]["stage"] == "lead"
    assert d["facts"]["fjc_amount"]["value"] == 250000.0  # evidence kept
    deals.save(d, root)
    assert deals.watch_entries(root) == []
    assert deals.due(deals.all_deals(root), 400, TODAY) == []
    assert deals.pacer_list(deals.all_deals(root), wf, GATE, TODAY)["pulls"] == []
    board = deals.render_board(deals.all_deals(root), wf)
    assert "Deals (DRAFT workflow): 0 (+1 dropped)" in board and "reported paid (DE 96)" in board
    assert "DROPPED" in deals.render_show(d)
    moved, res = deals.advance(d, wf, GATE, TODAY)
    assert not moved and res[-1]["check"] == "dropped" and d["stage"] == "lead"
    with pytest.raises(ValueError, match="--by"):
        deals.reopen(d, "")
    deals.reopen(d, "Brandon")
    assert deals.is_open(d) and "dropped" not in d
    assert "reopened at stage lead by Brandon" in d["log"][-1]["event"]
    with pytest.raises(ValueError, match="not dropped"):
        deals.reopen(d, "Brandon")
    assert deals.advance(d, wf, GATE, TODAY)[0]
