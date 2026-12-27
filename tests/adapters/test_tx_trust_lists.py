"""Orange County, TX struck-off property list (made-up properties and suits)."""

from __future__ import annotations

from datetime import UTC, datetime

import duckdb
import pytest

from equity import refresh
from equity.adapters import tx_trust_lists
from equity.adapters.base import Fetched
from equity.adapters.pdf_table import Text
from equity.adapters.registry import by_source_id
from equity.adapters.tx_trust_lists import orange_trust, trinity_resale

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract

SID = "tx.orange.trust_property"
X = (55.0, 165.0, 390.0, 440.0, 510.0)


def _lines(*rows: tuple[str, ...]) -> list[tuple[int, list[Text]]]:
    return [(0, [Text(X[i], 0.0, t, 0) for i, t in enumerate(r) if t]) for r in rows]


LIST = [
    ("ORANGE COUNTY TRUST PROPERTY",),
    ("Date as of:  October 7, 2026",),
    ("LOCATION", "Account Number", "Number", "Bid Amount", "NOTES"),
    ("1 TEST ST.", "LOT 1 TEST ACRES", "", "", "0.292 acre"),
    ("1",),
    ("ORANGE", "Account Number:  000000-000001", "A180001-T", "$1,500.00", "Land w/imp."),
    ("2 TEST ST.", "LOT 2 TEST ACRES", "", "", "2.00 acres"),
    ("2",),
    ("VIDOR", "Account Number: ", "220002-T", "$20.50", "Vacant land"),
    ("", "000000-00002"),
    ("", "1"),  # the page number
    ("DISCLAIMER",),
    ("3 TEST ST.", "LOT", "", "", "1 acre"),
]


def test_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tx_trust_lists, "pdf_lines", lambda _pdf: _lines(*LIST))
    a, b = orange_trust(b"")
    assert a == {
        "number": "1", "address": "1 TEST ST.", "city": "ORANGE", "legal": "LOT 1 TEST ACRES",
        "account": "000000-000001", "cause": "A180001-T", "min_bid": "1,500.00",
        "acres": "0.292 acre", "kind": "Land w/imp.", "list_date": "2026-10-07",
        "entry": "A180001-T-000000-000001",
    }  # fmt: skip
    assert (b["account"], b["cause"], b["min_bid"]) == ("000000-00002", "220002-T", "20.50")


def test_a_missing_property_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tx_trust_lists, "pdf_lines", lambda _p: _lines(*LIST[:3], *LIST[6:]))
    with pytest.raises(ValueError, match="orange_trust"):
        orange_trust(b"")
    monkeypatch.setattr(tx_trust_lists, "pdf_lines", lambda _p: _lines(("other",)))
    assert orange_trust(b"") == []


def test_recorded_fixture_and_wiring(empty_db: duckdb.DuckDBPyConnection) -> None:
    files = sorted((ADAPTER_FIXTURES / SID).glob("*.json"))
    check_contract(by_source_id(SID), files, empty_db)
    f = Fetched(SID, "file:x", datetime(2026, 12, 23, tzinfo=UTC), 200, files[0].read_bytes(),
                "application/json")  # fmt: skip
    rows = [(r.table, r.row) for r in by_source_id(SID)().normalize(f)]
    assert {r["doc_type"] for t, r in rows if t == "instrument"} == {"OTHER"}
    assert not [r for t, r in rows if t == "instrument_parcel"]  # the account is no parcel id
    rule = refresh.rule_for(SID, refresh.rules())
    assert rule is not None and rule.mode == "listing"


def _resale(*rows: str) -> list[tuple[int, list[Text]]]:
    return [(0, [Text(17.0, 0.0, r, 0)]) for r in rows]


def test_trinity_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    ok = ("12/4/2026", "TRINITY CAD RESALE LIST", "10001 TEST ISD TRUSTEE TEST ACRES, LOT 1 A2   ",
          "10002TEST COUNTY TRUSTEE TEST ACRES, LOT 2 C", "1")  # fmt: skip
    monkeypatch.setattr(tx_trust_lists, "pdf_lines", lambda _p: _resale(*ok))
    a, b = trinity_resale(b"")
    assert a == {"account": "10001", "holder": "TEST ISD TRUSTEE", "legal": "TEST ACRES, LOT 1",
                 "state_code": "A2", "list_date": "2026-12-04"}  # fmt: skip
    assert (b["account"], b["holder"], b["state_code"]) == ("10002", "TEST COUNTY TRUSTEE", "C")
    for bad in ("10003 NO HOLDER C", "10001 TEST ISD TRUSTEE LOT 1 C"):
        monkeypatch.setattr(tx_trust_lists, "pdf_lines", lambda _p, x=bad: _resale(*ok, x))
        with pytest.raises(ValueError, match="trinity_resale"):
            trinity_resale(b"")


def test_trinity_fixture_links_parcels(empty_db: duckdb.DuckDBPyConnection) -> None:
    sid = "tx.trinity.trust_property"
    files = sorted((ADAPTER_FIXTURES / sid).glob("*.json"))
    check_contract(by_source_id(sid), files, empty_db)
    f = Fetched(sid, "file:x", datetime(2026, 12, 23, tzinfo=UTC), 200, files[0].read_bytes(),
                "application/json")  # fmt: skip
    rows = [(r.table, r.row) for r in by_source_id(sid)().normalize(f)]
    assert {r["status_raw"] for t, r in rows if t == "tax_sale_event"} == {"struck_off"}
    assert all(r["parcel_uid"].startswith("48455-") for t, r in rows if t == "instrument_parcel")
