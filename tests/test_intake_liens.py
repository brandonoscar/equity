from __future__ import annotations

from typing import Any

from equity import intake_liens


def _stack(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "parcel_uid": "39005-P1", "value": 300000, "value_tax_year": 2025,
        "encumbrances": [
            {"instrument_uid": "m1", "doc_type": "MORTGAGE", "recorded_on": "2010-01-05",
             "amount": 120000, "released": False},
            {"instrument_uid": "m0", "doc_type": "MORTGAGE", "recorded_on": "2005-01-05",
             "amount": 90000, "released": True},
            {"instrument_uid": "j9", "doc_type": "JUDGMENT", "recorded_on": "2016-01-05",
             "amount": 5000, "released": False},
            {"instrument_uid": "t1", "doc_type": "TAX_LIEN_STATE", "recorded_on": "2020-01-05",
             "amount": 7000, "released": False},
        ],
        "tax_delinquencies": [],
    }  # fmt: skip
    return base | kw


def test_open_liens_recorded_before_the_claim_and_tax_liens_are_ahead() -> None:
    a = intake_liens.ahead(_stack(), "2015-07-20")
    # m1 (open, earlier) and the state tax lien (senior whatever its date); not the released
    # m0 nor the later judgment j9.
    assert (a["count"], a["known"], a["unknown"], a["net"]) == (2, 127000.0, [], 173000.0)
    liens, equity = intake_liens.describe([a])
    assert liens == "39005-P1: 2 ahead, $127,000 stated"
    assert equity == "39005-P1: $300,000 (tax year 2025) less $127,000 = $173,000"


def test_an_unstated_amount_blocks_the_net() -> None:
    tax = [{"source_id": "oh.franklin.delinquent", "certificate_no": None}]
    a = intake_liens.ahead(_stack(tax_delinquencies=tax), "2015-07-20")
    assert a["unknown"] == ["oh.franklin.delinquent:delinquent"] and a["net"] is None
    assert intake_liens.describe([a]) == (
        "39005-P1: 3 ahead, $127,000 stated, amount not stated for "
        "oh.franklin.delinquent:delinquent", "")  # fmt: skip


def test_fill_only_touches_rows_with_linked_parcels() -> None:
    rows = [{"parcels": "39005-P1", "entry_date": "2015-07-20"}, {"parcels": None}]
    assert intake_liens.fill(rows, lambda p: _stack(parcel_uid=p)) == 1
    assert rows[0]["liens_ahead"] == "search index: 39005-P1: 2 ahead, $127,000 stated"
    assert rows[0]["net_equity"].endswith("= $173,000")
    assert "liens_ahead" not in rows[1]
