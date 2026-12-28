"""Tax-sale stage events (config key tax_sale_events): one tax_sale_event per stage a tax-sale
list prints, dated as printed or as of the list, on the lien's parcels."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity.adapters.base import Fetched
from equity.adapters.liens import LIENS_DIR, LienConfigError, lien_adapter_for, load_lien_config
from equity.adapters.tax_sale_events import STAGES
from equity.schema.enums import TAX_SALE_EVENTS

from .test_liens import AT, _cfg

FIX = Path(__file__).parents[1] / "fixtures" / "adapters"

# Read after the last day any fixture prints: an event dated after the read is not written.
AFTER_EVERY_LIST = datetime(2027, 12, 31, tzinfo=UTC)
# Lists of suits whose fixture has no sale day set on any row -> the field that prints it.
NO_SALE_DAY_YET = {
    "nc.cabarrus.tax_foreclosures": "SD",
    "nc.davidson.tax_foreclosures": "sale_date",
}


def _events(cls: Any, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    body = json.dumps({"dataset": "abcd-1234", "where": "1=1", "rows": rows}).encode()
    out = cls().normalize(Fetched(cls.source_id, "x", AT, 200, body, ""))
    return [dict(r.row) for r in out if r.table == "tax_sale_event"]


def _fixture_events(source_id: str, at: datetime = AT) -> list[dict[str, Any]]:
    cls = lien_adapter_for(load_lien_config(LIENS_DIR / f"{source_id}.yaml"))
    out = []
    held = FIX.parent / "held" / source_id  # a source that is held, so not registered
    for path in sorted((held if held.exists() else FIX / source_id).glob("*.json")):
        fetched = Fetched(source_id, path.as_uri(), at, 200, path.read_bytes(), "")
        out += [dict(r.row) for r in cls().normalize(fetched) if r.table == "tax_sale_event"]
    return out


def _events_once_a_sale_is_set(source_id: str, date_field: str) -> list[dict[str, Any]]:
    path = min((FIX / source_id).glob("*.json"))
    rows = json.loads(path.read_text())["rows"]
    return _events(lien_adapter_for(load_lien_config(LIENS_DIR / f"{source_id}.yaml")),
                   [{**rows[0], date_field: "11/05/2026"}])  # fmt: skip


def test_every_stage_maps_to_an_event_the_schema_allows() -> None:
    assert set(STAGES.values()) <= set(TAX_SALE_EVENTS)


@pytest.mark.parametrize(
    ("spec", "message"),
    [
        ([], "non-empty list"),
        ([{"stage": "auctioned", "date": "sold_on"}], "stage must be one of"),
        ([{"stage": "redeemed"}], "date needs a field"),
        ([{"stage": "redeemed", "date": "sold_on", "price": "due"}], "unknown keys"),
        ([{"stage": "redeemed", "date": "sold_on", "amount": ["a", "b"]}], "one field name"),
        ([{"stage": "certificate_sale", "date": "levy_year"}], "a year, not a date"),
        ([{"stage": "offered", "date": "read_on"}], "write date: listed"),
    ],
)
def test_config_validation(tmp_path: Path, spec: Any, message: str) -> None:
    path = _cfg(tmp_path, tax_sale_events=spec, year_dates=["levy_year"], listed_on="read_on")
    with pytest.raises(LienConfigError, match=message):
        load_lien_config(path)


def test_stages_are_dated_as_printed_and_never_invented(tmp_path: Path) -> None:
    spec = [
        {"stage": "certificate_sale", "date": "sold_on", "amount": "due", "certificate": "cert",
         "status": "status", "tax_year": "levy"},
        {"stage": "redeemed", "date": "satisfied", "when": {"status": "REDEEMED"}},
        {"stage": "offered", "date": "listed"},
    ]  # fmt: skip
    cls = lien_adapter_for(load_lien_config(_cfg(tmp_path, tax_sale_events=spec)))
    base = {"boro": "BRONX", "block": "2345", "lot": "17", "docketed": "2025-01-05"}
    rows = [
        {**base, "ticket": "T1", "sold_on": "2025-06-20", "due": "1,250.50", "cert": "C1",
         "status": "REDEEMED", "levy": "2024", "satisfied": "2025-08-01"},
        {**base, "ticket": "T2", "sold_on": "2025", "status": "OPEN"},  # a year: no sale day
        {**base, "ticket": "T3", "sold_on": "2027-01-01", "status": "OPEN",
         "satisfied": "2025-09-01"},  # sold after the list was read; not REDEEMED
        {"ticket": "T4", "docketed": "2025-01-05", "sold_on": "2025-06-20"},  # no parcel
    ]  # fmt: skip
    got = sorted((e["record_key"], e["event"], str(e["event_date"]), e["amount"], e["tax_year"],
                  e["certificate_no"], e["status_raw"]) for e in _events(cls, rows))  # fmt: skip
    assert got == [
        ("T1", "redeemed", "2025-08-01", None, None, None, "redeemed"),
        ("T1", "sold", "2025-06-20", Decimal("1250.50"), 2024, "C1", "certificate_sale: REDEEMED"),
        ("T1", "status_reported", "2026-11-21", None, None, None, "offered"),
        ("T2", "status_reported", "2026-11-21", None, None, None, "offered"),
        ("T3", "status_reported", "2026-11-21", None, None, None, "offered"),
    ]  # fmt: skip
    assert {e["parcel_uid"] for e in _events(cls, rows)} == {"36005-6001002023450017"}


def test_a_listed_stage_reports_status_and_rows_of_one_lien_give_one_event(
    tmp_path: Path,
) -> None:
    spec = [{"stage": "certificate_sale", "date": "listed", "amount": "due"},
            {"stage": "delinquent", "date": "listed", "amount": "due"}]  # fmt: skip
    cls = lien_adapter_for(load_lien_config(_cfg(
        tmp_path, tax_sale_events=spec, list_date="2026-10-01")))  # fmt: skip
    lot = {"boro": "BRONX", "block": "2345", "docketed": "2025-01-05", "ticket": "T1"}
    rows = [{**lot, "lot": "17", "due": "10"}, {**lot, "lot": "18", "due": "20"}]
    got = sorted((e["parcel_uid"], e["event"], str(e["event_date"]), e["amount"], e["status_raw"])
                 for e in _events(cls, rows))  # fmt: skip
    # one lien on two lots: each stage once per lot, with the amount of the first row
    assert [g[1:] for g in got] == [
        ("listed_delinquent", "2026-10-01", Decimal("10"), "delinquent"),
        ("status_reported", "2026-10-01", Decimal("10"), "certificate_sale"),
    ] * 2


def test_los_angeles_defaulted_roll_gives_open_periods_and_redemptions() -> None:
    ev = _fixture_events("ca.los_angeles.defaulted_tax")
    open_ = [e for e in ev if e["event"] == "listed_delinquent"]
    redeemed = [e for e in ev if e["event"] == "redeemed"]
    assert len(open_) == 13 and len(redeemed) == 12
    first = next(e for e in open_ if e["parcel_uid"] == "06037-0503316040")
    assert (first["tax_year"], first["amount"], first["event_date"]) == (
        2003, Decimal("425.85"), AT.date())  # the amount to redeem, as of the roll  # fmt: skip
    assert {str(e["event_date"]) for e in redeemed} >= {"2026-09-15"}
    assert all(e["amount"] is None for e in redeemed)


def test_linn_certificates_are_sold_and_redeemed_on_printed_dates() -> None:
    ev = _fixture_events("ia.linn.tax_sale_certificates")
    by = {(e["certificate_no"], e["event"]): e for e in ev}
    sold, red = by[("23C0004", "sold")], by[("23C0004", "redeemed")]
    assert (sold["event_date"], sold["amount"], sold["status_raw"]) == (
        date(2023, 6, 20), Decimal("157"), "certificate_sale: REDEEMED")  # fmt: skip
    assert (red["event_date"], red["amount"]) == (date(2024, 10, 31), Decimal("210"))


@pytest.mark.parametrize(
    ("source_id", "stage", "day"),
    [
        ("fl.palm_beach.county_held_certificates", "struck_off", "2020-05-31"),
        ("mi.wayne.forfeited_property", "forfeited", "2025-12-09"),
        ("mi.kalamazoo.forfeited_2018", "forfeited", "2018-03-01"),
        ("la.ebr.adjudicated_parcels", "adjudicated: AJ", "2026-11-21"),
        ("ny.nyc.tax_lien_sale", "offered: 90 Day Notice", "2025-02-01"),
        ("dc.otr.tax_lien_sale", "offered", "2026-08-18"),
    ],
)
def test_fixture_stages(source_id: str, stage: str, day: str) -> None:
    ev = _fixture_events(source_id)
    assert ev and {(e["event"], e["status_raw"], str(e["event_date"])) for e in ev} == {
        ("status_reported", stage, day)}  # fmt: skip


def test_every_tax_sale_list_config_writes_events_from_its_fixtures() -> None:
    configs = sorted(p.stem for p in LIENS_DIR.glob("*.yaml")
                     if "tax_sale_events" in (yaml.safe_load(p.read_text()) or {}))  # fmt: skip
    assert len(configs) >= 30
    for source_id in configs:
        ev = _fixture_events(source_id, AFTER_EVERY_LIST)
        if source_id in NO_SALE_DAY_YET:  # none until a sale is set, then one
            assert not ev, source_id
            ev = _events_once_a_sale_is_set(source_id, NO_SALE_DAY_YET[source_id])
        assert ev, source_id
        assert all(e["event"] in TAX_SALE_EVENTS and e["status_raw"].split(":")[0] in STAGES
                   for e in ev), source_id  # fmt: skip
