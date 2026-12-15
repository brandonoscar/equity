"""EPA ECHO ICIS-FE&C administrative final orders with a penalty or cost recovery. Offline."""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.federal.epa_echo import (
    EPAAdministrativeOrders,
    kept_order,
    load_order_config,
    order_amount,
)
from equity.adapters.registry import by_source_id
from equity.matching.resolve import debt_kinds

from .test_us_epa_echo import FakeClient, sample_zip

AT = datetime(2026, 12, 15, tzinfo=UTC)
URL = "https://echo.epa.gov/files/echodownloads/case_downloads.zip"
FIX = Path(__file__).parents[1] / "fixtures" / "adapters" / "us.epa.echo.administrative_orders"


def order(**kw: str) -> dict[str, str]:
    base = {"ACTIVITY_TYPE_CODE": "AFR", "ENF_CONCLUSION_ID": "21", "ENF_CONCLUSION_NMBR": "1",
            "ENF_CONCLUSION_ACTION_CODE": "APO", "ENF_CONCLUSION_NAME": "TESTOWNER A CAFO",
            "SETTLEMENT_LODGED_DATE": "", "SETTLEMENT_ENTERED_DATE": "06/30/2021",
            "PRIMARY_LAW": "RCRA", "FED_PENALTY_ASSESSED_AMT": "15000",
            "STATE_LOCAL_PENALTY_AMT": "", "COST_RECOVERY_AWARDED_AMT": ""}  # fmt: skip
    base.update(kw)
    return base


def case(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "ACTIVITY_ID": "9", "CASE_NUMBER": "07-2021-0042", "CASE_NAME": "TESTOWNER A LLC",
        "ACTIVITY_TYPE_CODE": "AFR", "ACTIVITY_STATUS_DESC": "Closed",
        "conclusions": [order()],
        "defendants": [{"DEFENDANT_NAME": "TESTOWNER A LLC", "NAMED_IN_COMPLAINT_FLAG": "Y",
                        "NAMED_IN_SETTLEMENT_FLAG": "Y"},
                       {"DEFENDANT_NAME": "TESTOWNER B INC", "NAMED_IN_COMPLAINT_FLAG": "Y",
                        "NAMED_IN_SETTLEMENT_FLAG": "N"}],
        "facilities": [{"REGISTRY_ID": "1", "FACILITY_NAME": "TESTOWNER A LLC",
                        "LOCATION_ADDRESS": "1 TEST ST", "CITY": "AMES", "STATE_CODE": "IA",
                        "ZIP": "50010"}],
        "dockets": [],
    }  # fmt: skip
    base.update(kw)
    return base


def norm(content: bytes, adapter: Any = None) -> list[tuple[str, dict[str, Any]]]:
    f = Fetched(EPAAdministrativeOrders.source_id, URL, AT, 200, content, "")
    return [(r.table, dict(r.row)) for r in (adapter or EPAAdministrativeOrders()).normalize(f)]


def of(rows: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in rows if t == table]


def test_administrative_orders_become_instruments_owed_to_epa() -> None:
    cfg = load_order_config()
    assert kept_order(order(), cfg) == date(2021, 6, 30)
    cost = order(ENF_CONCLUSION_ACTION_CODE="AOC", FED_PENALTY_ASSESSED_AMT="0",
                 COST_RECOVERY_AWARDED_AMT="95000.5")  # fmt: skip
    assert kept_order(cost, cfg) is not None and order_amount(cost) == Decimal("95000.50")
    for bad in ({"ACTIVITY_TYPE_CODE": "JDC"}, {"ENF_CONCLUSION_ACTION_CODE": "PSA"},
                {"SETTLEMENT_ENTERED_DATE": ""}, {"FED_PENALTY_ASSESSED_AMT": "0"}):  # fmt: skip
        assert kept_order(order(**bad), cfg) is None, bad
    late = order(ENF_CONCLUSION_ID="22", SETTLEMENT_ENTERED_DATE="01/05/2027")  # not yet
    both = order(ENF_CONCLUSION_ID="23", FED_PENALTY_ASSESSED_AMT="1000",
                 COST_RECOVERY_AWARDED_AMT="500", PRIMARY_LAW="")  # fmt: skip
    got = norm(json.dumps({"file": URL, "cases": [case(conclusions=[order(), late, both]),
                                                  case(CASE_NUMBER="", ACTIVITY_ID="8")]}
                          ).encode())  # fmt: skip
    inst = sorted(of(got, "instrument"), key=lambda r: r["principal_amount"])
    assert [r["principal_amount"] for r in inst] == [Decimal("1500.00"), Decimal("15000.00")]
    assert {r["doc_type"] for r in inst} == {"COURT_ORDER"}
    assert inst[1]["doc_type_raw"] == "EPA administrative penalty order (RCRA)"
    assert inst[0]["doc_type_raw"] == "EPA administrative penalty order"
    assert inst[1]["recorded_on"] == date(2021, 6, 30)
    assert inst[1]["instrument_number"] == "07-2021-0042"
    assert inst[1]["jurisdiction"] == "19"  # the facility's state
    facts = {(f["value_num"], f["source_field"]) for f in of(got, "instrument_fact")}
    assert facts == {(Decimal("15000.00"), "FED_PENALTY_ASSESSED_AMT"),
                     (Decimal("1000.00"), "FED_PENALTY_ASSESSED_AMT")}  # fmt: skip
    by_id = {p["party_id"]: p for p in of(got, "party")}
    roles = Counter((by_id[ip["party_id"]]["raw_name"], ip["role"])
                    for ip in of(got, "instrument_party"))  # fmt: skip
    assert roles == {("TESTOWNER A LLC", "debtor"): 2, ("TESTOWNER B INC", "other"): 2,
                     ("UNITED STATES ENVIRONMENTAL PROTECTION AGENCY", "creditor"): 2}  # fmt: skip
    debtor = next(p for p in by_id.values() if p["raw_name"] == "TESTOWNER A LLC")
    (addr,) = of(got, "address")  # the facility named for the debtor
    assert debtor["address_id"] == addr["address_id"] and addr["zip5"] == "50010"
    assert debt_kinds()[EPAAdministrativeOrders.source_id] == "administrative_order"
    # fetch keeps only administrative cases (the sample zip's cases are judicial)
    a = EPAAdministrativeOrders(FakeClient(sample_zip()))  # type: ignore[arg-type]
    assert json.loads(a.fetch(FetchRequest({})).content)["cases"] == []
    # the recorded fixture (names and streets pseudonymized) normalizes
    fixture = norm(next(FIX.glob("*.json")).read_bytes(),
                   by_source_id(EPAAdministrativeOrders.source_id)())  # fmt: skip
    t = Counter(table for table, _ in fixture)
    assert t["instrument"] >= t["source_record"] > 0 and t["address"] > 0
    assert {r["role"] for r in of(fixture, "instrument_party")} >= {"creditor", "debtor"}
    assert EPAAdministrativeOrders().source_row()["cost_model"] == "free"
