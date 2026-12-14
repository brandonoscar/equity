"""Eviction sources (docs/sources/evictions.md): the premises address, reason flags, a 0.00
'no judgment yet', and the tenant-privacy rules every eviction config must keep."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from equity.adapters.base import Fetched
from equity.adapters.liens import LIENS_DIR, lien_adapter_for, load_lien_config, split_address
from equity.matching.resolve import STATES, debt_kinds

AT = datetime(2026, 12, 11, tzinfo=UTC)
# Fields some eviction layers publish about the tenant: never fetched.
TENANT_FIELDS = {"Defendant1_Name", "Def_2_Name", "Def1_Email", "Deft1_Ph", "USER_Occupants",
                 "Caption", "Side_2_party"}  # fmt: skip


def _cfg(tmp_path: Path, **over: Any) -> Path:
    base: dict[str, Any] = {
        "source_id": "zz.test.evictions", "state": "AZ", "county_fips": "04013",
        "portal": "https://p.test", "dataset": "abcd-1234", "date_field": "filed",
        "uid": "case", "doc_type": "OTHER", "doc_type_raw": {"field": "kind"},
        "parties": [{"role": "creditor", "name": "plaintiff"}],
        "terms": {"summary": "s", "checked_on": "2026-12-11", "cost_model": "free"},
    }  # fmt: skip
    base.update(over)
    path = tmp_path / "z.yaml"
    path.write_text(yaml.safe_dump(base))
    return path


def _normalize(cfg: Path, rows: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    cls = lien_adapter_for(load_lien_config(cfg))
    body = json.dumps({"rows": rows}).encode()
    return [(r.table, dict(r.row))
            for r in cls().normalize(Fetched(cls.source_id, "x", AT, 200, body, ""))]  # fmt: skip


def test_street_city_state_reads_geocoder_addresses() -> None:
    form = "street_city_state"
    assert split_address("1 Main St, Baltimore, MD, 21239, USA", form) == {
        "line1": "1 Main St", "city": "Baltimore", "state": "MD", "zip": "21239"}  # fmt: skip
    assert split_address("1 MAIN ST, LAVEEN  AZ", form) == {
        "line1": "1 MAIN ST", "city": "LAVEEN", "state": "AZ", "zip": None}  # fmt: skip
    assert split_address("1 Main St, Apt 2, Tucson, AZ 85701", form) == {
        "line1": "1 Main St, Apt 2", "city": "Tucson", "state": "AZ", "zip": "85701"}  # fmt: skip
    # no state at the end: the whole text stays line1 rather than a guess
    assert split_address("1100 SHADY LANE APT. 413, BELTON", form)["line1"] == (
        "1100 SHADY LANE APT. 413, BELTON"
    )
    assert split_address("1 MAIN ST", form)["line1"] == "1 MAIN ST"


def test_the_premises_go_in_legal_desc_and_an_address_row(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, amount="judgment", zero_amount_is_blank=True,
               facts={"hearing_status": "status", "hearing_result": "for"},
               address_split={"field": "premises", "prefix": "p_", "form": "street_city_state"},
               property_address={"line1": "p_line1", "city": "p_city", "state": "p_state",
                                 "zip": "zip"})  # fmt: skip
    rows = [
        {"case": "C1", "filed": "2026-01-02", "kind": "Rent - Resident", "judgment": 4012.57,
         "status": "Adjudicated", "for": "Plaintiff", "plaintiff": "TESTOWNER A LLC",
         "premises": "100 TEST ST, LAVEEN  AZ", "zip": 85339.0},
        {"case": "C2", "filed": "2026-01-03", "kind": "Rent - Resident", "judgment": 0.0,
         "status": "New", "plaintiff": "TESTOWNER B LLC", "premises": "", "zip": 85015.0},
    ]  # fmt: skip
    out = _normalize(cfg, rows)
    inst = {r["instrument_number"]: r for t, r in out if t == "instrument"}
    assert inst["C1"]["legal_desc_raw"] == "100 TEST ST, LAVEEN, AZ 85339"
    assert str(inst["C1"]["principal_amount"]) == "4012.57"
    assert inst["C2"]["principal_amount"] is None  # 0.00 before judgment: no amount
    assert inst["C2"]["legal_desc_raw"] is None  # no street: nothing names the property
    addrs = [r for t, r in out if t == "address"]
    assert [(a["line1"], a["city"], a["state"], a["zip5"]) for a in addrs] == [
        ("100 TEST ST", "LAVEEN", "AZ", "85339")]  # fmt: skip
    roles = {r["role"] for t, r in out if t == "instrument_party"}
    assert roles == {"creditor"}  # the plaintiff only: no tenant party
    facts = {(r["record_key"], r["fact"]): r["value_text"] for t, r in out
             if t == "instrument_fact"}  # fmt: skip
    assert facts == {("C1", "hearing_status"): "Adjudicated", ("C1", "hearing_result"): "Plaintiff",
                     ("C2", "hearing_status"): "New"}  # fmt: skip


def test_reason_flags_label_the_notice_and_a_block_gets_no_address_row(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, parties=[],
               doc_type_raw={"label": "Rent Board notice", "flags": ["nuisance", "owner_move_in"]},
               property_address={"line1": "address", "city": "city", "state": "state",
                                 "zip": "zip", "address_row": False})  # fmt: skip
    rows = [
        {"case": "M1", "filed": "2025-01-02", "nuisance": True, "owner_move_in": True,
         "address": "700 Block Of Test Street", "city": "San Francisco", "state": "CA",
         "zip": "94109"},
        {"case": "M2", "filed": "2025-01-03", "nuisance": False, "owner_move_in": False},
    ]  # fmt: skip
    out = _normalize(cfg, rows)
    inst = {r["instrument_number"]: r for t, r in out if t == "instrument"}
    assert inst["M1"]["doc_type_raw"] == "Rent Board notice: nuisance, owner_move_in"
    assert inst["M2"]["doc_type_raw"] == "Rent Board notice"
    assert inst["M1"]["legal_desc_raw"] == "700 Block Of Test Street, San Francisco, CA 94109"
    assert not [r for t, r in out if t == "address"]


def _eviction_configs() -> list[dict[str, Any]]:
    kinds = debt_kinds()
    out = []
    for path in sorted(LIENS_DIR.glob("*.yaml")):
        data = yaml.safe_load(path.read_text())
        if kinds.get(data["source_id"]) == "eviction":
            out.append(data)
    return out


def test_eviction_configs_never_store_tenants() -> None:
    """Tenants named in eviction cases are private individuals: no eviction source reads a
    tenant field, names a debtor party, or feeds a match run, and each premises address is
    pseudonymized in fixtures."""
    configs = _eviction_configs()
    assert len(configs) >= 8
    in_runs = {s for spec in STATES.values() for key in ("debtors", "courts", "writs")
               for s in spec.get(key) or []}  # fmt: skip
    for data in configs:
        sid = data["source_id"]
        assert not TENANT_FIELDS & set(data.get("select") or ()), sid
        assert all(p["role"] != "debtor" for p in data["parties"]), sid
        if sid != "ny.nyc.evictions":  # the one run reader: marshal evictions, no parties
            assert sid not in in_runs, sid
        cfg = load_lien_config(LIENS_DIR / f"{sid}.yaml")
        split = (data.get("address_split") or {}).get("field")
        if split:
            assert split in cfg.pii_fields, sid
