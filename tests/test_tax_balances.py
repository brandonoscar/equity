"""Tax balance history: each delinquent-tax listing's printed amount per dated snapshot."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import duckdb

from equity import refresh, tax_balances

NOW = datetime(2026, 11, 23, 12, tzinfo=UTC)
TAX = "ca.sonoma.defaulted_tax"  # debt kind tax_delinquency (config/debt_kinds.yaml)


def _lake_day(src: Path, rows: list[tuple[str, float | None, str]]) -> None:
    """The source's lake tables as one build left them: (uid, amount, doc_type) rows."""
    for t in ("instrument", "instrument_parcel"):
        (src / t).mkdir(parents=True, exist_ok=True)
    values = ", ".join(f"('{u}', {'NULL' if a is None else a}, '{d}')" for u, a, d in rows)
    duckdb.sql(
        f"COPY (SELECT '{src.name}' AS source_id, u AS instrument_uid, "
        "CAST(a AS DECIMAL(14,2)) AS principal_amount, d AS doc_type, "
        f"NULL::TIMESTAMPTZ AS superseded_at FROM (VALUES {values}) v(u, a, d)) "
        f"TO '{src}/instrument/00000.parquet' (FORMAT PARQUET)"
    )
    duckdb.sql(
        f"COPY (SELECT u AS instrument_uid, 'P-' || u AS parcel_uid FROM (VALUES {values}) "
        f"v(u, a, d)) TO '{src}/instrument_parcel/00000.parquet' (FORMAT PARQUET)"
    )


def test_tax_sources_are_the_tax_debt_kinds() -> None:
    ids = tax_balances.tax_sources()
    assert TAX in ids and "ia.linn.tax_sale_certificates" in ids
    assert "ny.dtf.tax_warrants" not in ids  # a tax warrant is a judgment-like debt, not a list


def test_refresh_snapshots_amounts_and_history_follows_them(tmp_path: Path) -> None:
    rule = refresh.Rule((TAX,), (), timedelta(hours=168), "rebuild")
    src = tmp_path / TAX
    (src / "_parts").mkdir(parents=True)
    (src / "_counts.json").write_text('{"instrument": 2}')
    days = [(NOW - timedelta(days=14), [("a", 100.0, "TAX_LIEN_STATE"), ("b", 50.0,
                                         "TAX_LIEN_STATE")]),
            (NOW - timedelta(days=7), [("a", 112.5, "TAX_LIEN_STATE"), ("b", 50.0,
                                        "TAX_LIEN_STATE"), ("b-sat", None, "RELEASE")]),
            (NOW, [("a", None, "TAX_LIEN_STATE"), ("c", 9.0, "TAX_LIEN_STATE")])]  # fmt: skip
    for at, rows in days:
        _lake_day(src, rows)
        refresh.finish(TAX, tmp_path, at, rule)
    assert (src / "_snapshots" / "2026-11-23" / "tax_balance.parquet").exists()
    out = tmp_path / "derived"
    summary = tax_balances.build(tmp_path, out)
    assert summary["sources"][TAX] == {"snapshots": 3, "first": "2026-11-09",
                                       "last": "2026-11-23", "listings": 3,
                                       "amounts_changed": 1, "dropped": 1}  # fmt: skip
    got = duckdb.sql(
        "SELECT listing_key, snapshot_date::VARCHAR, on_list, amount, previous_amount, "
        f"amount_change FROM '{out}/tax_balance_history.parquet' "
        "ORDER BY listing_key, snapshot_date"
    ).fetchall()
    d = Decimal
    assert got == [
        ("a", "2026-11-09", True, d("100.00"), None, None),
        ("a", "2026-11-16", True, d("112.50"), d("100.00"), d("12.50")),
        ("a", "2026-11-23", True, None, d("112.50"), None),  # on the list, no amount printed
        ("b", "2026-11-09", True, d("50.00"), None, None),
        ("b", "2026-11-16", True, d("50.00"), d("50.00"), d("0.00")),
        ("b", "2026-11-23", False, None, d("50.00"), None),  # dropped; the release is no row
        ("c", "2026-11-23", True, d("9.00"), None, None),
    ]  # fmt: skip
    series = tax_balances.show("P-a", out)
    assert [str(r["snapshot_date"]) for r in series] == ["2026-11-09", "2026-11-16", "2026-11-23"]


def test_listing_mode_snapshots_are_read_as_they_are(tmp_path: Path) -> None:
    rule = refresh.Rule((TAX,), (), timedelta(hours=24), "listing", "instrument")
    src = tmp_path / TAX
    (src / "_parts").mkdir(parents=True)
    (src / "_counts.json").write_text('{"instrument": 1}')
    _lake_day(src, [("a", 7.0, "TAX_LIEN_STATE")])
    refresh.finish(TAX, tmp_path, NOW, rule)
    assert not (src / "_snapshots" / "2026-11-23" / "tax_balance.parquet").exists()
    assert tax_balances.build(tmp_path, tmp_path / "d")["sources"][TAX]["listings"] == 1


def test_non_tax_sources_and_an_empty_lake(tmp_path: Path) -> None:
    rule = refresh.Rule(("zz.other",), (), timedelta(hours=24), "rebuild")
    src = tmp_path / "zz.other"
    (src / "_parts").mkdir(parents=True)
    (src / "_counts.json").write_text('{"instrument": 1}')
    _lake_day(src, [("a", 7.0, "JUDGMENT_LIEN")])
    refresh.finish("zz.other", tmp_path, NOW, rule)
    assert not (src / "_snapshots" / "2026-11-23").exists()
    assert tax_balances.build(tmp_path, tmp_path / "d") == {"snapshots": 0, "sources": {}}
    assert tax_balances.build(tmp_path / "none", tmp_path / "d")["snapshots"] == 0
    assert tax_balances.show("P-a", tmp_path / "d") == []
    assert tax_balances.main(["--lake", str(tmp_path), "--out", str(tmp_path / "d"), "build"]) == 0
