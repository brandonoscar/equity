"""Opportunity categories (config/opportunity_categories.yaml, equity.opportunities): the config
is sound, each selector kind tags exactly the synthetic records its written rule describes,
unset owner parameters are reported instead of filled, restricted kinds never come back, and
docs/categories.md is current. Names are pseudonymized (TESTOWNER ...)."""

from __future__ import annotations

import dataclasses
import json
from datetime import date
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

from equity import mcp_server, opportunities, search
from equity.opportunities import (
    Config,
    Registry,
    Selector,
    category_rows,
    coverage,
    entity_categories,
    load,
    parcel_categories,
    render,
    validate,
)
from equity.search_index import connect

IDS = ["money_judgments", "dormant_mortgages", "deficiency_judgments", "tax_liens", "tax_deeds",
       "surplus_funds", "unclaimed_property", "overpaid_property_taxes", "mechanics_liens",
       "bankruptcy_claims", "fraudulent_transfers", "abandoned_property", "inherited_property",
       "mineral_rights", "revivable_liens", "charged_off_business_loans",
       "government_receivables", "patents_trademarks"]  # fmt: skip

REC = "oh.testcounty.recorder"
PAR = "oh.testcounty.parcels"
EXCESS = "oh.testcounty.excess_funds"
UNCLAIMED = "oh.testcounty.unclaimed_property"
COURT = "fl.testcounty.civil"
SUPPORT = "oh.testcounty.childsupport"
FED = "us.testagency.chargeoffs"


def _insert(con: duckdb.DuckDBPyConnection, table: str, rows: list[dict[str, Any]]) -> None:
    for r in rows:
        cols = ", ".join(r)
        con.execute(f"INSERT INTO {table} ({cols}) VALUES ({', '.join('?' * len(r))})",
                    list(r.values()))  # fmt: skip


def _name(sid: str, pid: str, raw: str, addr: str | None = None, kind: str = "person"
          ) -> dict[str, Any]:  # fmt: skip
    return {"source_id": sid, "party_id": pid, "raw_name": raw, "party_kind": kind,
            "address_id": addr}  # fmt: skip


@pytest.fixture
def kinds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    p = tmp_path / "debt_kinds.yaml"
    p.write_text(yaml.safe_dump({
        "restricted_kinds": ["child_support"],
        "sources": {REC: "recorded_judgment_or_lien", COURT: "court_judgment",
                    SUPPORT: "child_support", FED: "charged_off_loan"},
    }))  # fmt: skip
    monkeypatch.setenv("EQUITY_DEBT_KINDS", str(p))
    return p


@pytest.fixture
def idx(tmp_path: Path, kinds: Path) -> duckdb.DuckDBPyConnection:
    con = connect(tmp_path / "index.duckdb")
    _insert(con, "sources", [
        {"source_id": s, "state": st, "version": "1", "indexed_at": "2026-12-01"}
        for s, st in ((REC, "OH"), (PAR, "OH"), (EXCESS, "OH"), (UNCLAIMED, "OH"),
                      (COURT, "FL"), (SUPPORT, "OH"), (FED, "US"))])  # fmt: skip
    _insert(con, "addresses", [
        {"address_id": "a1", "line1": "1 ELM TEST ST", "city": "TESTVILLE", "state": "OH",
         "zip5": "43001"},
        {"address_id": "a2", "line1": "9 OAK TEST RD", "city": "TESTBURG", "state": "PA",
         "zip5": "15001"}])  # fmt: skip
    _insert(con, "names", [
        _name(REC, "d1", "TESTOWNER ALPHA SMITH", "a1"),
        _name(REC, "c1", "TESTOWNER BANK LLC", kind="org"),
        _name(REC, "d2", "TESTOWNER GAMMA RUIZ"),
        _name(PAR, "o1", "TESTOWNER ALPHA SMITH", "a1"),
        _name(PAR, "o2", "ESTATE OF TESTOWNER BETA JONES"),
        _name(PAR, "o3", "TESTOWNER DELTA KIM"),
        _name(EXCESS, "t1", "TESTCOUNTY TREASURER", kind="org"),
        _name(UNCLAIMED, "u1", "TESTOWNER ALPHA SMITH", "a1"),
        _name(COURT, "k1", "TESTOWNER EPSILON LEE"),
        _name(COURT, "p1", "TESTOWNER LENDING INC", kind="org"),
        _name(SUPPORT, "s1", "TESTOWNER ALPHA SMITH", "a1"),
        _name(FED, "f1", "TESTOWNER ZETA CAFE LLC", "a2", "org"),
    ])  # fmt: skip
    con.execute("UPDATE names SET name_key = name_key(raw_name), name_flag = name_flag(raw_name)")
    _insert(con, "owners", [
        {"source_id": PAR, "party_id": "o1", "parcel_uid": "39001-P1", "observed_on": "2026-11-01"},
        {"source_id": PAR, "party_id": "o2", "parcel_uid": "39001-P2", "observed_on": "2026-11-01"},
        {"source_id": PAR, "party_id": "o3", "parcel_uid": "39001-P3", "observed_on": "2026-11-01"},
    ])  # fmt: skip
    _insert(con, "parcels", [
        {"source_id": PAR, "parcel_uid": "39001-P1", "land_use_desc": "SINGLE FAMILY"},
        {"source_id": PAR, "parcel_uid": "39001-P2", "land_use_desc": "SINGLE FAMILY"},
        {"source_id": PAR, "parcel_uid": "39001-P3", "land_use_desc": "MINERAL RIGHTS"},
    ])  # fmt: skip
    _insert(
        con,
        "parcel_values",
        [{"source_id": PAR, "parcel_uid": "39001-P1", "tax_year": 2025, "appraised_total": 200000}],
    )
    _insert(con, "instruments", [
        {"source_id": REC, "instrument_uid": "j1", "doc_type": "JUDGMENT_LIEN",
         "recorded_on": "2024-03-01", "amount": 25000},
        {"source_id": REC, "instrument_uid": "j2", "doc_type": "JUDGMENT_LIEN",
         "recorded_on": "2023-01-01", "amount": 9000},
        {"source_id": REC, "instrument_uid": "r2", "doc_type": "RELEASE",
         "recorded_on": "2023-06-01"},
        {"source_id": REC, "instrument_uid": "m1", "doc_type": "MECHANICS_LIEN",
         "recorded_on": "2025-02-01", "amount": 4000},
        {"source_id": REC, "instrument_uid": "mt1", "doc_type": "MORTGAGE",
         "recorded_on": "2001-05-01", "amount": 50000},
        {"source_id": REC, "instrument_uid": "mt2", "doc_type": "MORTGAGE",
         "recorded_on": "2024-05-01", "amount": 80000},
        {"source_id": EXCESS, "instrument_uid": "x1", "doc_type": "OTHER",
         "doc_type_raw": "tax sale excess funds", "recorded_on": "2026-10-01", "amount": 5000},
        {"source_id": SUPPORT, "instrument_uid": "cs1", "doc_type": "JUDGMENT_LIEN",
         "recorded_on": "2025-01-15", "amount": 7000},
        {"source_id": FED, "instrument_uid": "f1i", "doc_type": "OTHER",
         "recorded_on": "2021-01-01", "amount": 150000},
    ])  # fmt: skip
    _insert(con, "instrument_parties", [
        {"source_id": REC, "instrument_uid": "j1", "party_id": "d1", "role": "debtor"},
        {"source_id": REC, "instrument_uid": "j1", "party_id": "c1", "role": "creditor"},
        {"source_id": REC, "instrument_uid": "j2", "party_id": "d2", "role": "debtor"},
        {"source_id": REC, "instrument_uid": "m1", "party_id": "d2", "role": "debtor"},
        {"source_id": REC, "instrument_uid": "mt1", "party_id": "d1", "role": "borrower"},
        {"source_id": EXCESS, "instrument_uid": "x1", "party_id": "t1", "role": "other"},
        {"source_id": SUPPORT, "instrument_uid": "cs1", "party_id": "s1", "role": "debtor"},
        {"source_id": FED, "instrument_uid": "f1i", "party_id": "f1", "role": "borrower"},
    ])  # fmt: skip
    _insert(con, "instrument_parcels", [
        {"source_id": REC, "instrument_uid": "j1", "parcel_uid": "39001-P1"},
        {"source_id": REC, "instrument_uid": "mt1", "parcel_uid": "39001-P1"},
        {"source_id": REC, "instrument_uid": "mt2", "parcel_uid": "39001-P2"},
        {"source_id": EXCESS, "instrument_uid": "x1", "parcel_uid": "39001-P2"},
        {"source_id": SUPPORT, "instrument_uid": "cs1", "parcel_uid": "39001-P1"},
    ])  # fmt: skip
    _insert(
        con,
        "instrument_refs",
        [{"source_id": REC, "from_uid": "r2", "to_uid": "j2", "ref_type": "releases"}],
    )
    _insert(con, "cases", [
        {"source_id": COURT, "case_uid": "k1", "case_number": "2024-CA-1",
         "filed_on": "2024-01-02"},
        {"source_id": COURT, "case_uid": "k2", "case_number": "2025-BK-7",
         "filed_on": "2025-03-03"},
    ])  # fmt: skip
    _insert(con, "case_parties", [
        {"source_id": COURT, "case_uid": "k1", "party_id": "k1", "role": "defendant"},
        {"source_id": COURT, "case_uid": "k1", "party_id": "p1", "role": "plaintiff"},
        {"source_id": COURT, "case_uid": "k2", "party_id": "k1", "role": "debtor"},
    ])  # fmt: skip
    _insert(con, "judgments", [
        {"source_id": COURT, "case_uid": "k1", "entered_on": "2024-09-09", "principal": 61000,
         "judgment_type": "deficiency"}])  # fmt: skip
    _insert(con, "bankruptcies", [
        {"source_id": COURT, "case_uid": "k2", "chapter": "7", "petition_on": "2025-03-03",
         "asset_case": True}])  # fmt: skip
    _insert(con, "docket_entries", [
        {"source_id": COURT, "case_uid": "k1", "entry_no": 1, "entry_date": "2024-09-09",
         "text": "Final Deficiency Judgment entered"}])  # fmt: skip
    _insert(con, "m_action_gate", [
        {"state": "CA", "debtor_party_id": "d1", "instrument_uid": "j1", "parcel_uid": "39001-P1",
         "blocks": ["expired", "homestead_unknown"], "eligible": False, "as_of": "2026-12-01"},
        {"state": "AL", "debtor_party_id": "d2", "instrument_uid": "j2", "parcel_uid": None,
         "blocks": ["expired"], "eligible": False, "as_of": "2026-12-01"},
        {"state": "AL", "debtor_party_id": "d2", "instrument_uid": "m1", "parcel_uid": None,
         "blocks": ["renewal_seen"], "eligible": False, "as_of": "2026-12-01"},
    ])  # fmt: skip
    _insert(con, "m_death_flags", [
        {"state": "OH", "debtor_party_id": "d2", "death_date": "2025-06-01",
         "source_id": "il.cook.me_burials", "debt_after_death": False}])  # fmt: skip
    _insert(
        con,
        "owner_types",
        [{"source_id": PAR, "party_id": "o2", "parcel_uid": "39001-P2", "owner_type": "ESTATE"}],
    )
    _insert(con, "tax_delinquencies", [
        {"source_id": PAR, "parcel_uid": "39001-P3", "status_raw": "DELQ", "times_listed": 2,
         "observed_on": "2026-06-30"}])  # fmt: skip
    con.execute("""CREATE TABLE leads AS SELECT 1 AS lead_id, 'OH' AS state,
        'TESTOWNER ALPHA SMITH' AS debtor_name, 'ALPHA SMITH TESTOWNER' AS name_key,
        ['oh.testcounty.recorder:d1'] AS debtor_refs, 2 AS deeds_after_debt,
        DATE '2024-03-01' AS first_debt_on, 25000.0 AS debt_amount, 'B' AS grade
        UNION ALL SELECT 2, 'OH', 'TESTOWNER BETA SMITH JR', 'BETA SMITH TESTOWNER',
        ['oh.testcounty.recorder:d2'], 1, DATE '2024-03-01', 9000.0, 'reject'  -- the wrong SMITH
        """)
    con.execute("""CREATE OR REPLACE TABLE m_transfer_flags AS SELECT 'OH' AS state,
        'd1' AS debtor_party_id, 'j1' AS debt_uid, DATE '2024-03-01' AS debt_on,
        'dd1' AS deed_uid, DATE '2025-01-01' AS deed_on, 10.0 AS consideration,
        '39001-P1' AS parcel_uid""")
    return con


def _rules(out: dict[str, Any]) -> set[tuple[str, str | None]]:
    return {(r["rule"], r["ref"]) for r in out["rows"]}


def test_config_has_the_eighteen_categories_and_is_sound() -> None:
    cfg = load()
    assert cfg.ids() == IDS
    assert validate(cfg) == []
    assert cfg.status == "draft"
    # the owner's values (2026-12-15); a parameter left null stays null, never filled by code
    dormant = cfg.category("dormant_mortgages").selectors[0]
    assert dormant.params == {"min_years": 12} and dormant.unset() == []
    ratio = next(x for x in cfg.category("overpaid_property_taxes").selectors
                 if x.rule == "assessed_above_town_ratio")  # fmt: skip
    assert ratio.params == {"min_gap_points": 10} and ratio.unset() == []
    assert _unset_dormancy(cfg).category("dormant_mortgages").selectors[0].unset() == ["min_years"]


def test_validate_reports_every_kind_of_mistake() -> None:
    bad = Config("draft", (), (opportunities.Category("x", "X", "d", (
        Selector("a", "nope", {}),
        Selector("b", "doc_type", {"doc_types": ["NOT_A_TYPE"], "extra": 1}),
        Selector("c", "gate_block", {"blocks": ["not_a_block"]}),
        Selector("d", "open_mortgage_age", {}),
        Selector("e", "lead_column", {"column": "x; DROP", "op": "!=", "value": "1"}),
        Selector("e", "source_records", {"debt_kinds": ["no_such_kind"]}),
        Selector("f", "land_use", {"pattern": "("}),
        Selector("g", "death_flag", {"feeds": ["@nowhere"]}),
    )),))  # fmt: skip
    errs = "\n".join(validate(bad, {"s": "court_judgment"}))
    for want in ("unknown kind nope", "unknown doc type NOT_A_TYPE", "unknown keys ['extra']",
                 "unknown gate block not_a_block", "params.min_years missing",
                 "column must be", "op must be", "value must be", "duplicate rule",
                 "debt kind no_such_kind", "bad pattern", "unknown feed @nowhere"):  # fmt: skip
        assert want in errs, want


@pytest.mark.parametrize(("category", "want"), [
    ("money_judgments", {("judgment_source", f"{COURT}:k1"),
                         ("judgment_lien_open", f"{REC}:d1"), ("judgment_entered", f"{COURT}:k1")}),
    ("deficiency_judgments", {("deficiency_judgment_type", f"{COURT}:k1"),
                              ("deficiency_docket_entry", f"{COURT}:k1")}),
    ("surplus_funds", {("excess_proceeds_list", None)}),
    ("unclaimed_property", {("unclaimed_property_list", f"{UNCLAIMED}:u1")}),
    ("mechanics_liens", {("mechanics_lien_open", f"{REC}:d2")}),
    ("bankruptcy_claims", {("bankruptcy_asset_case", f"{COURT}:k1"),
                           ("bankruptcy_case", f"{COURT}:k1")}),
    ("fraudulent_transfers", {("matcher_transfer_after_debt", f"{REC}:d1"),
                              ("lead_deeds_after_debt", f"{REC}:d1")}),
    ("inherited_property", {("debtor_on_death_list", f"{REC}:d2"),
                            ("owner_of_record_is_estate", f"{PAR}:o2"),
                            ("owner_type_estate", f"{PAR}:o2")}),
    ("mineral_rights", {("mineral_land_use", f"{PAR}:o3")}),
    ("revivable_liens", {("expired_in_renewable_state", f"{REC}:d1"),
                         ("renewal_seen", f"{REC}:d2")}),
    ("charged_off_business_loans", {("charged_off_loan_source", f"{FED}:f1")}),
])  # fmt: skip
def test_each_selector_tags_what_its_rule_says(
    idx: duckdb.DuckDBPyConnection, category: str, want: set[tuple[str, str | None]]
) -> None:
    assert _rules(category_rows(idx, category)) == want


def test_rows_carry_refs_and_what_the_record_says(idx: duckdb.DuckDBPyConnection) -> None:
    surplus = category_rows(idx, "surplus_funds")["rows"]
    # the county on the list is the holder (a government name), never tagged as the party
    assert [(r["parcel_uid"], r["instrument_uid"], r["amount"], r["state"]) for r in surplus] == [
        ("39001-P2", "x1", 5000.0, "OH")]  # fmt: skip
    j = [r for r in category_rows(idx, "money_judgments")["rows"]
         if r["rule"] == "judgment_lien_open"]  # fmt: skip
    # the released lien (j2) and the creditor (c1) are left out
    assert [(r["ref"], r["instrument_uid"], r["parcel_uid"]) for r in j] == [
        (f"{REC}:d1", "j1", "39001-P1")]  # fmt: skip
    gate = category_rows(idx, "revivable_liens")["rows"]
    # AL's expired row is not selected: sol.yaml says nothing confirmed about renewal there
    assert {(r["rule"], r["instrument_uid"], r["state"]) for r in gate} == {
        ("expired_in_renewable_state", "j1", "CA"), ("renewal_seen", "m1", "AL")}  # fmt: skip
    assert next(r for r in gate if r["instrument_uid"] == "j1")["detail"] == "gate: expired"


def test_a_national_source_takes_the_party_address_state(idx: duckdb.DuckDBPyConnection) -> None:
    assert category_rows(idx, "charged_off_business_loans", state="PA")["rows"]
    assert not category_rows(idx, "charged_off_business_loans", state="OH")["rows"]


def test_state_name_and_limit_filters(idx: duckdb.DuckDBPyConnection) -> None:
    assert _rules(category_rows(idx, "money_judgments", state="FL")) == {
        ("judgment_source", f"{COURT}:k1"), ("judgment_entered", f"{COURT}:k1")}  # fmt: skip
    out = category_rows(idx, "money_judgments", name="Smith, Testowner Alpha")
    assert _rules(out) == {("judgment_lien_open", f"{REC}:d1")}
    assert len(category_rows(idx, "inherited_property", limit=1)["rows"]) == 3  # 1 per rule
    with pytest.raises(LookupError):
        category_rows(idx, "no_such_category")


def _unset_dormancy(cfg: Config) -> Config:
    """The config with dormant_mortgages' min_years back at null (every owner parameter in
    the real config is set)."""
    cat = cfg.category("dormant_mortgages")
    sel = dataclasses.replace(cat.selectors[0], spec={**cat.selectors[0].spec,
                                                      "params": {"min_years": None}})  # fmt: skip
    return dataclasses.replace(cfg, categories=tuple(
        dataclasses.replace(cat, selectors=(sel,)) if c.id == cat.id else c
        for c in cfg.categories))  # fmt: skip


def test_an_unset_parameter_is_reported_not_filled(idx: duckdb.DuckDBPyConnection) -> None:
    out = category_rows(idx, "dormant_mortgages", cfg=_unset_dormancy(load()))
    assert out["rows"] == []
    reason = "parameter not set: min_years (TODO(Brandon) in config/opportunity_categories.yaml)"
    assert out["skipped"] == [{"rule": "open_mortgage_older_than", "reason": reason}]


def test_the_owners_dormancy_age_selects(idx: duckdb.DuckDBPyConnection) -> None:
    """min_years 12 (the owner's): mt1 (2001, on P1) is dormant on 2026-12-01; mt2 (2024) is
    too recent."""
    out = category_rows(idx, "dormant_mortgages", as_of=date(2026, 12, 1))
    assert out["skipped"] == []
    assert [(r["parcel_uid"], r["ref"], r["date"]) for r in out["rows"]] == [
        ("39001-P1", f"{PAR}:o1", date(2001, 5, 1))]  # fmt: skip


def test_a_set_parameter_selects_by_it(idx: duckdb.DuckDBPyConnection) -> None:
    """Once the owner sets min_years, the rule lists parcels whose oldest open mortgage is at
    least that old (mt1, 2001, on P1); mt2 (2024) is too recent."""
    cfg = load()
    cat = cfg.category("dormant_mortgages")
    sel = dataclasses.replace(cat.selectors[0], spec={**cat.selectors[0].spec,
                                                      "params": {"min_years": 20}})  # fmt: skip
    cfg = dataclasses.replace(cfg, categories=(dataclasses.replace(cat, selectors=(sel,)),))
    rows = category_rows(idx, "dormant_mortgages", cfg=cfg, as_of=date(2026, 12, 1))["rows"]
    assert [(r["parcel_uid"], r["ref"], r["date"]) for r in rows] == [
        ("39001-P1", f"{PAR}:o1", date(2001, 5, 1))]  # fmt: skip


def test_restricted_kinds_never_come_back(idx: duckdb.DuckDBPyConnection) -> None:
    refs = {r["ref"] for r in category_rows(idx, "money_judgments")["rows"]}
    assert f"{SUPPORT}:s1" not in refs
    tags = parcel_categories(idx, ["39001-P1"])
    recs = [x for c in tags for rule in c["rules"] for x in rule["records"]]
    assert all(x["source_id"] != SUPPORT for x in recs)


def test_show_and_parcel_carry_categories(idx: duckdb.DuckDBPyConnection) -> None:
    tags = {c["category"]: {r["rule"] for r in c["rules"]}
            for c in entity_categories(idx, f"{PAR}:o1")}  # fmt: skip
    # o1's own parcel P1: the judgment lien, the transfer and the gate rows recorded on it
    assert tags["money_judgments"] == {"judgment_lien_open"}
    assert "fraudulent_transfers" in tags and "revivable_liens" in tags
    e = search.show(idx, f"{REC}:d1")
    assert e is not None
    cats = {c["category"] for c in e.categories}
    assert {"money_judgments", "fraudulent_transfers", "revivable_liens"} <= cats
    parcel = search.show_parcel(idx, "39001-P2")
    assert {c["category"] for c in parcel[0]["categories"]} == {
        "surplus_funds", "inherited_property", "abandoned_property"}  # fmt: skip
    assert entity_categories(idx, f"{PAR}:nobody") == []


def test_mcp_category_tool_returns_the_cli_json(
    idx: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    idx.close()
    db = tmp_path / "index.duckdb"
    listed = mcp_server.call("category", {}, db)
    assert [c["id"] for c in listed] == IDS
    out = mcp_server.call("category", {"category": "unclaimed_property", "state": "oh"}, db)
    assert [r["ref"] for r in out["rows"]] == [f"{UNCLAIMED}:u1"]
    assert "category" in {t["name"] for t in mcp_server.TOOLS}
    reply = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": "category", "arguments": {"category": "surplus_funds"}}}, db)  # fmt: skip
    assert reply is not None
    assert json.loads(reply["result"]["content"][0]["text"])["rows"][0]["instrument_uid"] == "x1"


def test_coverage_counts_sources_states_and_gaps() -> None:
    cfg = load()
    reg = Registry(
        ids=["oh.lucas.forfeited_land_sale", "ga.dekalb.excess_funds", "oh.x.parcels",
             "us.ohnb.rss", "us.sba.chargeoffs", "fl.hillsborough.or"],
        kinds={"us.sba.chargeoffs": "charged_off_loan"},
        runs=["OH", "NY-NYC-LIENSALE", "CA"],
        renewable=frozenset({"CA"}),
        doc_types={"JUDGMENT_LIEN": {"fl.hillsborough.or"}},
    )  # fmt: skip
    rows = {r.id: r for r in coverage(cfg, reg)}
    assert rows["tax_deeds"].sources == ("oh.lucas.forfeited_land_sale",)
    assert rows["surplus_funds"].states == ("GA",)
    assert rows["bankruptcy_claims"].states == ("OH",)
    assert rows["charged_off_business_loans"].states == ("US",)
    assert rows["money_judgments"].sources == ("fl.hillsborough.or",)
    assert {x.status for x in rows["mechanics_liens"].selectors} == {"no source yet"}
    assert rows["dormant_mortgages"].selectors[0].status == "no source yet"  # no MORTGAGE here
    unset = {r.id: r for r in coverage(_unset_dormancy(cfg), reg)}
    assert unset["dormant_mortgages"].selectors[0].status == "parameter not set: min_years"
    renew = {x.rule: x.states for x in rows["revivable_liens"].selectors}
    assert renew == {"expired_in_renewable_state": ("CA",), "renewal_seen": ("CA", "NY", "OH")}
    estate = next(x for x in rows["inherited_property"].selectors
                  if x.rule == "owner_of_record_is_estate")  # fmt: skip
    assert estate.every_roll and estate.status == "ok" and estate.sources == ()
    text = render(list(rows.values()))
    assert text.startswith("# Opportunity categories: coverage")
    assert "| 9 | `mechanics_liens` Mechanic's liens | no source yet | 0 | 0 | 1 | — |" in text
    assert "every parcel and owner roll" in text


def test_scoped_tables_give_the_same_tags(
    idx: duckdb.DuckDBPyConnection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A party's or parcel's tags read only the rows they can need (_scope): the same tags as
    the rules over the whole tables, with and without row locators; a party on too many records
    reads the whole tables."""
    from equity.search_index import build_locators, drop_locators

    refs = [f"{s}:{p}" for s, p in idx.execute(
        "SELECT source_id, party_id FROM names UNION "
        "SELECT source_id, 'business:' || sos_id FROM businesses ORDER BY ALL"
    ).fetchall()]  # fmt: skip
    uids = [str(r[0]) for r in idx.execute(
        "SELECT parcel_uid FROM parcels UNION SELECT parcel_uid FROM owners ORDER BY 1"
    ).fetchall()]  # fmt: skip

    def tags() -> list[Any]:
        got: list[Any] = [entity_categories(idx, r) for r in refs]
        return got + [parcel_categories(idx, [u]) for u in uids] + [parcel_categories(idx, uids)]

    drop_locators(idx)
    scoped = tags()
    assert sum(bool(t) for t in scoped) > 5
    build_locators(idx)
    assert tags() == scoped
    with monkeypatch.context() as m:
        m.setattr(opportunities, "SCOPE_MAX", 0)
        assert opportunities._scope(idx, None, ["39001-P1"]) == ""
    monkeypatch.setattr(opportunities, "_scope", lambda *_a: "")
    assert tags() == scoped


def test_every_surplus_list_is_in_the_surplus_funds_category() -> None:
    """A config with a `surplus:` block is money held for former owners: a list named another way
    (tax_sale_surplus, resale_excess) was left out of the category without an error."""
    config = Path(__file__).parents[1] / "config"
    cats = yaml.safe_load((config / "opportunity_categories.yaml").read_text())["categories"]
    rule = next(c for c in cats if c["id"] == "surplus_funds")["selectors"][0]
    lists = [p.stem for p in sorted((config / "liens").glob("*.yaml"))
             if (yaml.safe_load(p.read_text()) or {}).get("surplus")]  # fmt: skip
    assert len(lists) > 50
    assert [s for s in lists if not any(fnmatchcase(s, g) for g in rule["sources"])] == []


def _whole(
    con: duckdb.DuckDBPyConnection, category: str, state: str | None, name: str | None, limit: int
) -> list[tuple[str, dict[str, Any]]]:
    """category_rows the plain way: each rule's whole SELECT, then the first rows."""
    ctx = opportunities._prepare(con, load(), date(2026, 12, 1))
    where, params = "", []
    if state:
        where, params = where + " AND state = ?", [*params, state]
    if name:
        where, params = where + " AND name_key = name_key(?)", [*params, name]
    out = []
    for sel in load().category(category).selectors:
        sql = opportunities.build_sql(sel, ctx)
        if sql is not None:
            out += [(sel.rule, r) for r in opportunities._run(con, sql, where, params, limit)]
    return out


@pytest.mark.parametrize(("pages", "few"), [((1, 2), 0), ((2, 40), 1_000), ((3, 9), 0),
                                            ((500, 5000), 0)])  # fmt: skip
def test_reading_the_newest_records_first_gives_the_whole_tables_answer(
    idx: duckdb.DuckDBPyConnection,
    monkeypatch: pytest.MonkeyPatch,
    pages: tuple[int, int],
    few: int,
) -> None:
    """Liens and cases by the hundred: shared dates, a list of one day, undated ones, some naming
    nobody, two parcels and two debtors on one, a national source whose state is the debtor's
    address. Every page size, state, name and limit gives what reading everything gives."""
    monkeypatch.setattr(opportunities, "PAGES", pages)
    monkeypatch.setattr(opportunities, "FEW", few)
    if pages == (3, 9):  # more national addresses than are looked up one by one
        monkeypatch.setattr(opportunities, "LITERALS", 0)
    for src, kind in ((REC, "MECHANICS_LIEN"), (FED, "JUDGMENT_LIEN")):
        idx.execute(f"""
            INSERT INTO instruments (source_id, instrument_uid, doc_type, recorded_on, amount)
            SELECT '{src}', 'z' || i, '{kind}', CASE WHEN i % 11 = 0 THEN NULL
                   WHEN i BETWEEN 90 AND 170 THEN DATE '2020-03-01'
                   ELSE DATE '2020-01-01' + (i // 4)::INTEGER END, i FROM range(200) t(i)""")
        idx.execute(f"""
            INSERT INTO names SELECT '{src}', 'z' || i, 'TESTOWNER Z' || (i % 9), 'person', NULL,
                   name_key('TESTOWNER Z' || (i % 9)), NULL, CASE WHEN i % 3 = 0 THEN 'a2'
                   ELSE 'a1' END, CASE WHEN i % 5 = 0 THEN 'government' END
            FROM range(200) t(i)""")
        idx.execute(f"""
            INSERT INTO instrument_parties SELECT '{src}', 'z' || i, 'z' || (i * 7 + k) % 200,
                   CASE WHEN i % 13 < 2 THEN 'creditor' ELSE 'debtor' END
            FROM range(200) t(i), range(2) u(k) WHERE i % 7 <> 0""")
        idx.execute(f"""
            INSERT INTO instrument_parcels (source_id, instrument_uid, parcel_uid) SELECT
                   '{src}', 'z' || i, '39001-P' || (i % 3 + k)
            FROM range(200) t(i), range(2) u(k) WHERE i % 5 <> 0""")
    idx.execute("INSERT INTO cases (source_id, case_uid, case_number, filed_on) SELECT "
                f"'{COURT}', 'c' || i, 'C' || i, DATE '2021-01-01' + (i // 3)::INTEGER "
                "FROM range(90) t(i)")  # fmt: skip
    idx.execute("INSERT INTO judgments (source_id, case_uid, entered_on, principal, judgment_type) "
                f"SELECT '{COURT}', 'c' || i, DATE '2025-01-01' - (i // 2)::INTEGER, i, 'default' "
                "FROM range(0, 90, 2) t(i)")  # fmt: skip
    # estates among the owners of four sources, each read on two days or none
    monkeypatch.setattr(opportunities, "FIRST_OWNERS", few // 8 + 1)
    for j, src in enumerate((PAR, COURT, REC, FED)):
        idx.execute(f"""
            INSERT INTO names SELECT '{src}', 'e' || i, CASE WHEN i % 4 = 0 THEN 'TESTOWNER Z4'
                   ELSE 'ESTATE OF TESTOWNER ' || (i % 6) END, 'person', NULL,
                   name_key('TESTOWNER Z4'), NULL, 'a1', NULL FROM range(60) t(i)""")
        idx.execute(f"""
            INSERT INTO owners (source_id, party_id, parcel_uid, observed_on) SELECT
                   '{src}', 'e' || (i * 11) % 60, '39001-E' || (i % 40 + k),
                   CASE i % 3 WHEN 0 THEN NULL
                        ELSE DATE '2026-01-01' + ({j} % 3 + i % 3)::INTEGER END
            FROM range(60) t(i), range(2) u(k)""")
        idx.execute(f"""
            INSERT INTO owner_types (source_id, party_id, parcel_uid, owner_type) SELECT
                   '{src}', 'e' || (i * 7) % 60, '39001-E' || (i % 40),
                   CASE WHEN i % 5 = 0 THEN 'Individual' ELSE 'Estate' END FROM range(60) t(i)""")
    idx.execute(f"""
        INSERT INTO tax_delinquencies (source_id, parcel_uid, observed_on) SELECT '{PAR}',
               '39001-E' || i, CASE WHEN i < 30 THEN DATE '2026-02-01' END FROM range(60) t(i)""")
    # New York parcels assessed over their town's ratio, some owned in Ohio's records too
    ny = "ny.testtown.parcels"
    idx.execute("INSERT INTO sources (source_id, state, version, indexed_at) "
                f"VALUES ('{ny}', 'NY', 'v', now())")  # fmt: skip
    idx.execute("INSERT INTO addresses (address_id, city, state) VALUES ('ny', 'Testtown', 'NY')")
    idx.execute("INSERT INTO parcels (source_id, parcel_uid, situs_address_id) "
                f"SELECT '{ny}', '39001-E' || i, 'ny' FROM range(41) t(i)")  # fmt: skip
    idx.execute(f"""
        INSERT INTO parcel_values (source_id, parcel_uid, tax_year, assessed_value,
            appraised_total) SELECT '{ny}', '39001-E' || i, 2025, i, 40 FROM range(41) t(i)""")
    idx.execute("INSERT INTO assessment_ratios (source_id, geo_name, year, ratio_kind, "
                "property_class, ratio_pct) VALUES ('ny.testratios', 'TESTTOWN', 2025, "
                "'equalized_ratio', 'all', 30)")  # fmt: skip
    assert category_rows(idx, "overpaid_property_taxes", "OH")["rows"]
    for cat in ("money_judgments", "mechanics_liens", "tax_liens", "charged_off_business_loans",
                "dormant_mortgages", "bankruptcy_claims", "inherited_property",
                "abandoned_property", "overpaid_property_taxes"):  # fmt: skip
        for state, name in ((None, None), ("OH", None), ("PA", None), ("FL", None),
                            (None, "Testowner Z4"), ("OH", "Testowner Z4")):  # fmt: skip
            for limit in (1, 7, 60):
                out = category_rows(idx, cat, state, name, limit, as_of=date(2026, 12, 1))
                all_ = [{"rule": k, **r} for k, r in _whole(idx, cat, state, name, limit + 1)]
                want, more = [], []
                for rule in dict.fromkeys(r["rule"] for r in all_):
                    mine = [r for r in all_ if r["rule"] == rule]
                    want += mine[:limit]
                    more += [rule] if len(mine) > limit else []
                assert out["rows"] == want, (cat, state, name, limit)
                assert out["cut"] == more, (cat, state, name, limit)


def test_a_list_that_is_cut_says_so(
    idx: duckdb.DuckDBPyConnection, capsys: pytest.CaptureFixture[str]
) -> None:
    out = category_rows(idx, "money_judgments", limit=1)
    assert out["cut"] and out["limit"] == 1
    opportunities.print_rows(out)
    said = capsys.readouterr().out
    assert f"[{out['cut'][0]}] cut: the first 1 are shown, newest first; there are more" in said
    assert category_rows(idx, "money_judgments", limit=500)["cut"] == []


def test_mortgages_of_one_day_on_parcels_with_and_without_an_owner(tmp_path: Path) -> None:
    """More records of one day than a page holds, half on parcels no owner is held for: those
    have no source or party and come last, with the default limit and the shipped config."""
    con = connect(tmp_path / "x.duckdb")
    con.execute("INSERT INTO sources (source_id, state, version, indexed_at) VALUES "
                "('oh.testcounty.recorder', 'OH', '1', now()), "
                "('oh.testcounty.parcels', 'OH', '1', now())")  # fmt: skip
    con.execute("CREATE OR REPLACE TABLE parcel_equity AS SELECT '39001-' || lpad(i::VARCHAR, 3, "
                "'0') AS parcel_uid, 1 AS open_mortgages, 1000.0 AS open_principal, "
                "DATE '2010-05-03' AS oldest_open_on FROM range(80) t(i)")  # fmt: skip
    con.execute("INSERT INTO owners (source_id, party_id, parcel_uid) SELECT "
                "'oh.testcounty.parcels', 'p' || i, '39001-' || lpad(i::VARCHAR, 3, '0') "
                "FROM range(40) t(i)")  # fmt: skip
    con.execute("INSERT INTO names (source_id, party_id, raw_name, name_key) SELECT "
                "'oh.testcounty.parcels', 'p' || i, 'TESTOWNER ' || i, 'TESTOWNER' "
                "FROM range(40) t(i)")  # fmt: skip
    rows = category_rows(con, "dormant_mortgages", as_of=date(2026, 12, 1))["rows"]
    assert len(rows) == 25 and all(r["name"] for r in rows)
    everything = category_rows(con, "dormant_mortgages", as_of=date(2026, 12, 1), limit=80)["rows"]
    assert len(everything) == 80 and everything[:25] == rows
    assert not any(r["name"] for r in everything[40:])


def _judgment_list(con: duckdb.DuckDBPyConnection, **facts: Any) -> None:
    """The judgment list's rows for the case's debtor, one per parcel they own."""
    v = {"amount": 1000.0, "debt_status": "open", "satisfied_on": None, "vacated_on": None,
         "partial_satisfied_on": None, "amount_basis": "judgment"} | facts  # fmt: skip
    con.execute(f"""CREATE OR REPLACE TABLE court_judgments AS
        SELECT '{COURT}:k1' AS judgment_ref, '{COURT}:k1' AS debtor_ref, p AS parcel_uid,
               ?::DOUBLE AS amount, ?::VARCHAR AS debt_status, ?::DATE AS satisfied_on,
               ?::DATE AS vacated_on, ?::DATE AS partial_satisfied_on, ?::VARCHAR AS amount_basis
        FROM unnest(['39001-P1', '39001-P2']) t(p)""", list(v.values()))  # fmt: skip


@pytest.mark.parametrize(("facts", "says"), [
    ({}, ""), ({"debt_status": "paid", "satisfied_on": "2025-02-03"}, "; paid 2025-02-03"),
    ({"debt_status": "vacated", "vacated_on": "2025-02-04"}, "; vacated 2025-02-04"),
    ({"debt_status": "paid"}, "; paid"), ({"amount": None, "debt_status": "paid"}, "; paid"),
    ({"partial_satisfied_on": "2025-02-05"},
     "; partly paid, or paid for one debtor, 2025-02-05"),
    ({"amount_basis": "docket_text"}, "; amount from docket text"),
    ({"debt_status": None}, ""),
])  # fmt: skip
def test_a_court_judgment_shows_its_own_amount_and_whether_it_is_paid(
    idx: duckdb.DuckDBPyConnection, facts: dict[str, Any], says: str
) -> None:
    _judgment_list(idx, **facts)
    want = (facts.get("amount", 1000.0), facts.get("debt_status", "open"))
    rows = [r for r in category_rows(idx, "money_judgments", state="FL")["rows"]
            if r["case_uid"] == "k1"]  # fmt: skip
    assert {(r["rule"], r["amount"], r["debt_status"]) for r in rows} == {
        (rule, *want) for rule in ("judgment_source", "judgment_entered")}  # fmt: skip
    assert all(r["detail"].endswith("judgment deficiency" + says) for r in rows)
    entity = search.show(idx, f"{COURT}:k1")
    assert entity is not None
    shown = [r for c in entity.categories for rule in c["rules"]
             if rule["rule"] == "judgment_entered" for r in rule["records"]]  # fmt: skip
    assert [(r["amount"], r["debt_status"]) for r in shown] == [want]


def test_an_older_judgment_list_is_not_read(idx: duckdb.DuckDBPyConnection) -> None:
    _judgment_list(idx)
    idx.execute("ALTER TABLE court_judgments DROP COLUMN vacated_on")
    rows = category_rows(idx, "money_judgments", state="FL")["rows"]
    assert {r["amount"] for r in rows if r["case_uid"] == "k1"} == {61000.0}


def test_a_party_the_judgment_list_leaves_out_shows_the_whole_case(
    idx: duckdb.DuckDBPyConnection,
) -> None:
    rows = [r for r in category_rows(idx, "money_judgments", state="FL")["rows"]
            if r["case_uid"] == "k1"]  # fmt: skip
    assert {(r["amount"], r["debt_status"]) for r in rows} == {(61000.0, None)}
    assert all("the amount is the whole case's, and paid or not is not known" in r["detail"]
               for r in rows)  # fmt: skip


def test_a_defendant_beside_a_named_debtor_is_not_listed(idx: duckdb.DuckDBPyConnection) -> None:
    """Some courts print each person as defendant and as debtor, on two records."""
    _insert(idx, "case_parties", [
        {"source_id": COURT, "case_uid": "k1", "party_id": "d9", "role": "debtor"}])  # fmt: skip
    idx.execute("INSERT INTO names SELECT * REPLACE ('d9' AS party_id) FROM names "
                "WHERE source_id = ? AND party_id = 'k1'", [COURT])  # fmt: skip
    rows = category_rows(idx, "money_judgments", state="FL")["rows"]
    assert {r["ref"] for r in rows if r["case_uid"] == "k1"} == {f"{COURT}:d9"}
    tagged = {(c["category"], r["case_uid"]) for c in entity_categories(idx, f"{COURT}:k1")
              for rule in c["rules"] for r in rule["records"]}  # fmt: skip
    assert ("money_judgments", "k1") not in tagged
