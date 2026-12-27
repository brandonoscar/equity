"""Centre County PA upset tax sale results. Offline, invented names."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from equity.adapters import centre_upset_sale as c
from equity.adapters.berks_deeds import SiteChanged
from equity.adapters.pdf_table import Text


def _line(*runs: tuple[float, str]) -> tuple[int, list[Text]]:
    return 0, [Text(x, 0.0, t, 0, end=x + 5.0 * len(t)) for x, t in runs]


def _row(no: str, bid: str, buyer: str = "") -> tuple[int, list[Text]]:
    runs = [(15.0, no), (70.0, "02-002A,031A,0000-"), (160.0, "TESTOWNER, ANN"),
            (297.0, "1 TEST RD"), (427.0, "TOWNSHIP"), (515.0, "$7,444.23"),
            (577.0, bid)]  # fmt: skip
    return _line(*runs, *([(646.0, buyer)] if buyer else []))


def test_results(monkeypatch: pytest.MonkeyPatch) -> None:
    lines = [
        _line((427, "TEST ")),
        _row("U26-09", "NO BID"),
        _row("U26-11", "$151,000.00", "TESTBUYER"),
    ]
    monkeypatch.setattr(c, "pdf_lines", lambda _: lines)
    unsold, sold = c.result_rows(b"", "x", "2026-09-15")
    assert (unsold["bid"], unsold["buyer"]) == ("", "") and unsold["result"].endswith("no bid")
    assert (sold["bid"], sold["buyer"]) == ("$151,000.00", "TESTBUYER")
    assert sold["parcel_id"] == "02-002A,031A,0000-" and sold["sale_date"] == "2026-09-15"
    lines.append(_row("U26-12", "WITHDRAWN"))
    with pytest.raises(SiteChanged, match="U26-12 not read"):
        c.result_rows(b"", "x", "2026-09-15")


def test_sale_day() -> None:
    page = "<p>The 2026 Tax Upset Sale will be held on <b>Tuesday, September 15, 2026</b></p>"
    assert c.sale_day(page, "2026") == "2026-09-15"
    with pytest.raises(SiteChanged, match="no single 2027"):
        c.sale_day(page, "2027")


def test_fixture_names_are_invented() -> None:
    root = Path(__file__).parents[1] / "fixtures" / "adapters" / "pa.centre.upset_sale_results"
    for path in root.glob("*.json"):
        for row in json.loads(path.read_text(encoding="utf-8"))["rows"]:
            assert row["owner"].startswith("TEST")
            assert row["buyer"] == "" or row["buyer"].startswith("TEST")
