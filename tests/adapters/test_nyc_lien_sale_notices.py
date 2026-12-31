"""New York City's tax lien sale notices (ny.nyc.tax_lien_sale): the 90, 60, 30 and 10-day notices
and the final sale list of one lot in one sale year are one unpaid tax, so one debt that keeps
every notice date. Offline, invented lots."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

from equity.adapters.base import Fetched
from equity.adapters.liens import LIENS_DIR, LienConfigError, lien_adapter_for, load_lien_config
from equity.ingest import load_fetched
from equity.schema.migrate import migrate

from .test_liens import AT, _cfg

SOURCE = "ny.nyc.tax_lien_sale"
# The five lists the city published for its 2025 sale.
SALE_2025 = [
    ("90 Day Notice", "2025-02-01"),
    ("60 Day Notice", "2025-03-01"),
    ("30 Day Notice", "2025-04-01"),
    ("10 Day Notice", "2025-05-01"),
    ("Final Sale", "2025-06-01"),
]


def _notice(cycle: str, day: str, lot: str = "12", **over: str) -> dict[str, str]:
    return {"month": f"{day}T00:00:00.000", "cycle": cycle, "borough": "1", "block": "9011",
            "lot": lot, "tax_class_code": "4", "water_debt_only": "NO", **over}  # fmt: skip


def _fetched(rows: list[dict[str, str]], at: datetime = AT) -> Fetched:
    return Fetched(SOURCE, "x", at, 200, json.dumps({"rows": rows}).encode(), "")


def _load(rows: list[dict[str, str]]) -> dict[str, list[dict[str, Any]]]:
    cls = lien_adapter_for(load_lien_config(LIENS_DIR / f"{SOURCE}.yaml"))
    out: dict[str, list[dict[str, Any]]] = {}
    for r in cls().normalize(_fetched(rows)):
        out.setdefault(r.table, []).append(dict(r.row))
    return out


def test_every_notice_of_one_sale_is_one_debt_that_keeps_each_date() -> None:
    rows = [_notice(cycle, day) for cycle, day in SALE_2025]
    out = _load(rows)
    (debt,) = out["instrument"]
    assert debt["doc_type"] == "TAX_LIEN_STATE"
    assert debt["recorded_on"] == date(2025, 2, 1)  # noticed since
    assert debt["doc_type_raw"] == "Final Sale"  # how far the sale got
    assert len(out["instrument_parcel"]) == 1 and len(out["source_record"]) == 1
    assert {(e["status_raw"], str(e["event_date"])) for e in out["tax_sale_event"]} == {
        (f"offered: {cycle}", day) for cycle, day in SALE_2025
    }
    assert _load(rows[::-1]) == out  # the city's row order does not matter


def test_two_sale_years_and_two_lots_stay_separate_debts() -> None:
    out = _load([
        _notice("90 Day Notice", "2021-09-13"), _notice("Final Sale", "2021-12-17"),
        _notice("90 Day Notice", "2025-02-01"), _notice("60 Day Notice", "2025-03-01"),
        _notice("90 Day Notice", "2025-02-01", lot="13"),
        _notice("90 Day Notice", "2025-02-01", borough="2"),
    ])  # fmt: skip
    assert sorted((r["instrument_number"], str(r["recorded_on"])) for r in out["instrument"]) == [
        ("2021-1-9011-12", "2021-09-13"),
        ("2025-1-9011-12", "2025-02-01"),
        ("2025-1-9011-13", "2025-02-01"),
        ("2025-2-9011-12", "2025-02-01"),
    ]
    assert len({r["instrument_uid"] for r in out["instrument"]}) == 4


def test_a_lot_with_one_notice_is_one_debt() -> None:
    out = _load([_notice("90 Days Notice", "2020-02-12")])
    (debt,) = out["instrument"]
    assert (debt["doc_type_raw"], debt["recorded_on"]) == ("90 Days Notice", date(2020, 2, 12))
    assert len(out["tax_sale_event"]) == 1


def test_a_notice_in_a_later_load_joins_the_same_debt(tmp_path: Path) -> None:
    cls = lien_adapter_for(load_lien_config(LIENS_DIR / f"{SOURCE}.yaml"))
    con = duckdb.connect()
    migrate(con, lambda: AT)
    rows = [_notice(cycle, day) for cycle, day in SALE_2025]
    now = "superseded_at IS NULL"
    uids = set()
    for n, month in ((1, 2), (3, 4), (5, 6), (5, 7)):  # the last load brings nothing new
        at = datetime(2025, month, 15, tzinfo=UTC)
        load_fetched(con, cls(), _fetched(rows[:n], at), tmp_path / "raw", lambda at=at: at)
        ((uid, first, raw),) = con.execute(
            f"SELECT instrument_uid, recorded_on, doc_type_raw FROM instrument WHERE {now}"
        ).fetchall()
        uids.add(uid)
        assert (first, raw) == (date(2025, 2, 1), rows[n - 1]["cycle"])
        days = con.execute(
            f"SELECT event_date FROM tax_sale_event WHERE {now} ORDER BY 1"
        ).fetchall()
        assert [str(d) for (d,) in days] == [day for _cycle, day in SALE_2025[:n]]
    assert len(uids) == 1


def test_date_years_adds_the_year_of_a_date(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, date_years={"sale_year": "docketed"}, uid=["sale_year", "lot"])
    cls = lien_adapter_for(load_lien_config(cfg))
    rows = [
        {"docketed": "2024-12-31T00:00:00", "boro": "1", "block": "9011", "lot": "1"},
        {"docketed": "2025-01-01T00:00:00", "boro": "1", "block": "9011", "lot": "1"},
        {"docketed": None, "boro": "1", "block": "9011", "lot": "1"},
    ]
    out = cls().normalize(Fetched(cls.source_id, "x", AT, 200, json.dumps({"rows": rows}).encode(),
                                  ""))  # fmt: skip
    assert [r.row["instrument_number"] for r in out if r.table == "instrument"] == [
        "2024-1", "2025-1"]  # fmt: skip
    for bad in (["docketed"], {"sale_year": ""}, {"docketed": "docketed"}):
        with pytest.raises(LienConfigError, match="date_years"):
            load_lien_config(_cfg(tmp_path, date_years=bad))


def test_the_config_names_the_sale_year_not_the_notice() -> None:
    uid = yaml.safe_load((LIENS_DIR / f"{SOURCE}.yaml").read_text(encoding="utf-8"))["uid"]
    assert not {"month", "cycle"} & set(uid)
