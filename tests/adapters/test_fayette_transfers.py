"""Fayette County PA weekly property transfers. Offline, invented names."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from equity.adapters import fayette_transfers as f
from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.registry import by_source_id

SID = "pa.fayette.property_transfers"


def _row(path: str, who: str, day: str = "3/4/2024", price: str = "$90,000.00") -> dict[str, Any]:
    return {"y": 2024, "w": "week", "f": path, "p": 1, "g": f"TESTOWNER {who} / TESTOWNER B",
            "r": "TESTBUYER LLC", "d": day, "c": price, "m": "PERRY TWP"}  # fmt: skip


def _report(path: str, label: str, good: int, doubt: int = 0) -> dict[str, Any]:
    return {"relative": path, "year": 2024, "label": label, "verified_rows": good,
            "date_amount_rows": good + doubt, "uncertain": doubt}  # fmt: skip


BATCH = {
    "reports": [
        _report("a.pdf", "March 4-8, 2024", 4),
        _report("held.pdf", "March 11-15, 2024", 1, doubt=1),
        _report("fixed.pdf", "March 18-22, 2024", 1),
        _report("fixed-old.pdf", "March 18 - 22, 2024", 1, doubt=1),
    ],
    "rows": [
        _row("a.pdf", "ANN"),
        _row("a.pdf", "ANN"),
        _row("a.pdf", "CAL", price="$1,250"),
        _row("a.pdf", "OLD", day="3/13/2013"),
        _row("held.pdf", "DEE"),
        _row("fixed.pdf", "WRONG"),
        _row("fixed-old.pdf", "WRONG"),
    ],
}
FIX = {"fixed.pdf": {"year": 2024, "week": "March 18-22, 2024", "rows": [
    [1, "TESTOWNER RIGHT", "TESTBUYER };INC", "3/18/2024", "$5.00", "Perry Twp"]]}}  # fmt: skip


def _client(count: int) -> PoliteClient:
    def get(url: str, headers: object, timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", ""
        if url == f.PAGE:
            text = f"<script>const SOURCE_VERIFIED_OVERRIDES_2026 = {json.dumps(FIX)};x()</script>"
            return 200, text.encode(), "text/html"
        if url.endswith("manifest.json"):
            chunks = [{"file": "batch-0.json", "records": count}]
            return 200, json.dumps({"chunks": chunks, "indexed_rows": count}).encode(), ""
        return 200, json.dumps(BATCH).encode(), ""

    return PoliteClient(transport=get, sleep=lambda s: None)


def test_loads_what_the_page_releases() -> None:
    adapter = by_source_id(SID)(_client(7))
    fetched = adapter.fetch(FetchRequest({"list": "all"}))
    body = json.loads(fetched.content)
    # The withheld week, the first extraction of the corrected week and the 2013 date are out;
    # a transfer printed twice in one report is two.
    assert Counter(r["grantor"].split(" / ")[0] for r in body["rows"]) == {
        "TESTOWNER ANN": 2, "TESTOWNER CAL": 1, "TESTOWNER RIGHT": 1}  # fmt: skip
    assert body["reports_withheld"] == 1
    rows = list(adapter.normalize(fetched))
    deeds = [r.row for r in rows if r.table == "instrument"]
    assert sorted(float(d["consideration"]) for d in deeds) == [5, 1250, 90000, 90000]
    assert {d["doc_type"] for d in deeds} == {"DEED"}
    roles = Counter(r.row["role"] for r in rows if r.table == "instrument_party")
    assert roles == {"grantor": 7, "grantee": 4}


def test_the_same_transfer_in_two_reports_is_one() -> None:
    batch = {"reports": [_report("a.pdf", "x", 1), _report("b.pdf", "y", 1)],
             "rows": [_row("a.pdf", "ANN"), _row("b.pdf", "ANN")]}  # fmt: skip
    assert len(f.released([batch], {})[0]) == 1


def test_a_short_batch_fails() -> None:
    with pytest.raises(f.SiteChanged, match="7 of 8 rows"):
        by_source_id(SID)(_client(8)).fetch(FetchRequest({"list": "all"}))


def test_a_page_without_corrections_has_none() -> None:
    assert f.corrections("<html></html>") == {}


def test_fixture_names_are_invented() -> None:
    for path in (Path(__file__).parents[1] / "fixtures" / "adapters" / SID).glob("*.json"):
        for row in json.loads(path.read_text(encoding="utf-8"))["rows"]:
            assert row["grantor"].startswith("TEST") and row["grantee"].startswith("TEST")
