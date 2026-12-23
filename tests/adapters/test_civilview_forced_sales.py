"""CivilView sheriff's sale pages (salesweb.civilview.com) write one forced_sale per sale through
the shared `forced_sale: {preset: civilview}` of equity.adapters.liens: the printed sale date,
the printed status mapped by CIVILVIEW_STATUS (scheduled where the page shows none), the
parcel where the config reads one, no bid or buyer. Recorded, pseudonymized fixtures."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched
from equity.adapters.liens import (
    CIVILVIEW_STATUS,
    LIENS_DIR,
    LienConfigError,
    lien_adapter_for,
    load_lien_config,
)

from .test_liens import AT, _cfg

FIX = Path(__file__).parents[1] / "fixtures" / "adapters"


def _civilview_configs() -> list[Path]:
    return sorted(p for p in LIENS_DIR.glob("*.yaml")
                  if "salesweb.civilview.com" in p.read_text())  # fmt: skip


def _rows(source_id: str) -> list[tuple[str, dict[str, Any]]]:
    cls = lien_adapter_for(load_lien_config(LIENS_DIR / f"{source_id}.yaml"))
    out = []
    for path in sorted((FIX / source_id).glob("*.json")):
        fetched = Fetched(source_id, path.as_uri(), AT, 200, path.read_bytes(), "application/json")
        out += [(r.table, dict(r.row)) for r in cls().normalize(fetched)]
    return out


def test_every_civilview_page_with_a_sale_date_writes_forced_sales() -> None:
    """All CivilView configs but Philadelphia (whose page prints no sale date) use the preset;
    each is adapter_version 2 and dates the sale by its own date_field."""
    paths = _civilview_configs()
    assert len(paths) == 39
    without = []
    for path in paths:
        cfg = load_lien_config(path)
        spec = cfg.get("forced_sale")
        if spec is None:
            without.append(cfg["source_id"])
            continue
        assert lien_adapter_for(cfg).adapter_version == "2", path.name
        assert spec["sale_type"] == "other" and spec["date"] == cfg["date_field"], path.name
        assert spec["status"]["map"] == CIVILVIEW_STATUS
        assert (spec["status"]["default"], spec["status"]["unmatched"]) == ("scheduled", "unknown")
    assert without == ["pa.philadelphia.sheriff_sales"]


def test_every_civilview_fixture_has_one_sale_per_instrument() -> None:
    for path in _civilview_configs():
        sid = load_lien_config(path)["source_id"]
        if sid == "pa.philadelphia.sheriff_sales" or not (FIX / sid).is_dir():
            continue
        out = _rows(sid)
        inst = {r["instrument_uid"]: r for t, r in out if t == "instrument"}
        sales = [r for t, r in out if t == "forced_sale"]
        assert len(sales) == len(inst) > 0, sid
        for s in sales:
            lien = inst[s["sale_uid"]]
            assert s["foreclosed_uid"] == s["sale_uid"] and lien["doc_type"] == "EXECUTION"
            assert s["scheduled_on"] == lien["recorded_on"], sid  # the printed sale date
            assert s["sale_type"] == "other"
            assert s["held_on"] is s["opening_bid"] is s["winning_bid"] is None
            assert s["buyer_party_id"] is s["case_uid"] is s["surplus_amount"] is None


@pytest.mark.parametrize(
    ("sid", "statuses"),
    [
        # No Status column on the page: every listed sale is scheduled.
        ("co.larimer.sheriff_sales", {"scheduled": 6}),
        ("nj.morris.sheriff_sales", {"scheduled": 25}),  # dated by its 'Status Date' column
        # Purchased - 3rd Party 17, Redeemed 2, Scheduled - Foreclosure 2, Adjourned - Court 1,
        # Bankruptcy 2 and Bankruptcy Dismissed 1.
        ("nj.middlesex.sheriff_sales",
         {"held": 17, "redeemed": 2, "scheduled": 2, "postponed": 1, "unknown": 3}),
        # Defendant / Plaintiff / Court Adjourned to 22, Bankruptcy Hold 3.
        ("nj.gloucester.sheriff_sales", {"postponed": 22, "unknown": 3}),
        # Scheduled 8, (Court Ordered) Adjournment 16, Bankrupt 1.
        ("nj.monmouth.sheriff_sales", {"scheduled": 8, "postponed": 16, "unknown": 1}),
        # Property Status: Scheduled 9, Stopped 5.
        ("la.orleans.sheriff_sales", {"scheduled": 9, "unknown": 5}),
        ("la.ascension.sheriff_sales", {"scheduled": 13, "unknown": 2}),  # Scheduled - RE
    ],
)  # fmt: skip
def test_printed_statuses_map_to_the_vocabulary(sid: str, statuses: dict[str, int]) -> None:
    sales = [r for t, r in _rows(sid) if t == "forced_sale"]
    assert dict(Counter(r["status"] for r in sales)) == statuses


def test_a_parcel_printed_on_the_page_is_the_sale_parcel() -> None:
    """New Castle DE prints the parcel (the config's pin): the sale names it; its sale date
    keeps the printed time of day out of the date."""
    out = _rows("de.new_castle.sheriff_sales")
    lots = {r["instrument_uid"]: r["parcel_uid"] for t, r in out if t == "instrument_parcel"}
    sales = [r for t, r in out if t == "forced_sale"]
    assert sales and all(s["parcel_uid"] == lots[s["sale_uid"]] for s in sales)
    assert all(s["parcel_uid"].startswith("10003-") for s in sales)
    assert {str(s["scheduled_on"]) for s in sales} >= {"2026-12-08"}
    rows = json.loads(next((FIX / "de.new_castle.sheriff_sales").glob("*.json")).read_text())
    assert {r["status"] for r in rows["rows"]} == {"Scheduled"}
    assert {s["status"] for s in sales} == {"scheduled"}


def test_the_preset_status_rules(tmp_path: Path) -> None:
    """The CivilView words, first match wins; a word with no status is unknown; a blank or
    missing status is scheduled; a config's own keys win over the preset's."""
    cfg = _cfg(tmp_path, api="csv", url="https://d.test/s.csv", portal=None, dataset=None,
               parcel=None, county_fips="34023", state="NJ", released_on=None,
               date_field="sales_date", uid="sheriff", amount=None,
               forced_sale={"preset": "civilview"},
               parties=[{"role": "debtor", "name": "defendant"}])  # fmt: skip
    cls = lien_adapter_for(load_lien_config(cfg))
    words = {
        "Scheduled": "scheduled", "Scheduled - Foreclosure": "scheduled",
        "Purchased - Plaintiff": "held", "Sold": "held", "Redeemed": "redeemed",
        "Cancelled": "cancelled", "Adjourned - Court": "postponed",
        "Court Ordered Defendant Adjournment": "postponed", "Postponed": "postponed",
        "Bankruptcy Dismissed": "unknown", "Bankruptcy Hold": "unknown", "Stopped": "unknown",
        "On Hold": "unknown", "Something New": "unknown", "": "scheduled",
    }  # fmt: skip
    rows = [{"sheriff": f"F-{i}", "defendant": "TESTOWNER A", "sales_date": "2027-01-07",
             "status": word} for i, word in enumerate(words)]  # fmt: skip
    rows.append({"sheriff": "F-none", "defendant": "TESTOWNER B", "sales_date": "2027-01-07"})
    fetched = Fetched(cls.source_id, "https://d.test/s.csv", AT, 200,
                      json.dumps({"rows": rows}).encode(), "application/json")  # fmt: skip
    out = [dict(r.row) for r in cls().normalize(fetched) if r.table == "forced_sale"]
    inst = {r.row["instrument_uid"]: r.row["instrument_number"]
            for r in cls().normalize(fetched) if r.table == "instrument"}  # fmt: skip
    got = {inst[s["sale_uid"]]: s["status"] for s in out}
    assert got == {**{f"F-{i}": s for i, s in enumerate(words.values())}, "F-none": "scheduled"}
    assert {s["sale_type"] for s in out} == {"other"}
    assert {str(s["scheduled_on"]) for s in out} == {"2027-01-07"}

    own = _cfg(tmp_path, api="csv", url="https://d.test/s.csv", portal=None, dataset=None,
               parcel=None, county_fips="22071", state="LA", released_on=None,
               date_field="sales_date", uid="case", amount=None,
               forced_sale={"preset": "civilview", "sale_type": "mortgage_judicial",
                            "status": {"field": "property_status"}},
               parties=[{"role": "debtor", "name": "defendant"}])  # fmt: skip
    spec = load_lien_config(own)["forced_sale"]
    assert spec["sale_type"] == "mortgage_judicial"
    assert spec["status"]["field"] == "property_status"
    assert spec["status"]["map"] == CIVILVIEW_STATUS


def test_an_unknown_preset_or_status_is_refused(tmp_path: Path) -> None:
    base = {"api": "csv", "url": "https://d.test/s.csv", "portal": None, "dataset": None,
            "parcel": None, "county_fips": "34023", "state": "NJ", "released_on": None,
            "date_field": "sales_date", "uid": "sheriff", "amount": None,
            "parties": [{"role": "debtor", "name": "defendant"}]}  # fmt: skip
    with pytest.raises(LienConfigError, match="preset"):
        load_lien_config(_cfg(tmp_path, **base, forced_sale={"preset": "nope"}))
    bad = {"preset": "civilview", "status": {"unmatched": "lost"}}
    with pytest.raises(LienConfigError, match="forced_sale needs"):
        load_lien_config(_cfg(tmp_path, **base, forced_sale=bad))
    no_field = {"sale_type": "other", "date": "sales_date",
                "status": {"map": {"X": "held"}, "default": "scheduled"}}  # fmt: skip
    with pytest.raises(LienConfigError, match="forced_sale needs"):
        load_lien_config(_cfg(tmp_path, **base, forced_sale=no_field))
    # A list with no status column at all: every sale is the default.
    plain = {"sale_type": "other", "date": "sales_date", "status": {"default": "scheduled"}}
    assert load_lien_config(_cfg(tmp_path, **base, forced_sale=plain))["forced_sale"] == plain
