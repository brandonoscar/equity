"""docs/coverage_by_county.md generator: groups, places, refresh text and lake dates."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import duckdb
import pytest

from equity import county_coverage as cc
from equity import refresh

DOC = Path(__file__).parents[1] / "docs" / "coverage_by_county.md"


def _row(sid: str, jurisdiction: str, kind: str = "recorder") -> dict[str, str]:
    return {"source_id": sid, "jurisdiction": jurisdiction, "kind": kind,
            "access_method": "html", "cost_model": "free"}  # fmt: skip


def test_groups_first_rule_wins() -> None:
    rec = {"tx.taylor.recorder_index", "il.ptax.transfers"}
    assert cc.group_of("ny.sos.business", "sos", None, rec) == "business"
    assert cc.group_of("il.ptax.transfers", "recorder", None, rec) == "sales"  # sales first
    assert cc.group_of("mn.minneapolis.property_sales_2017", "recorder", None, rec) == "sales"
    assert cc.group_of("tx.taylor.recorder_index", "recorder", "recorded_judgment_or_lien",
                       rec) == "recorder"  # fmt: skip
    assert cc.group_of("oh.lake.parcels", "parcel_statewide", None, rec) == "parcels"
    assert cc.group_of("ny.orpts.equalization_rates", "assessor", None, rec) == "other"
    assert cc.group_of("us.flmb.rss", "bankruptcy", None, rec) == "court"
    assert cc.group_of("oh.allen.sheriff_sales", "recorder", "foreclosure", rec) == "court"
    assert cc.group_of("pa.x.delinquent_taxes", "recorder", None, rec) == "tax"
    assert cc.group_of("fl.lee.nuisance_liens", "recorder", "code_enforcement_lien",
                       rec) == "liens"  # fmt: skip
    assert cc.group_of("oh.columbus.building_permits", "recorder", None, rec) == "other"
    assert cc.group_of("pa.x.sheriff_sales", "recorder", None, rec) == "other"  # not "sales"


def test_places_from_jurisdiction_and_id() -> None:
    rows = [_row("tx.taylor.recorder_index", "48441"), _row("ak.anchorage.parcels", "02"),
            _row("ny.nyc.parcels", "36"), _row("il.ptax.transfers", "IL"),
            _row("nm.dona_ana.parcels", "35"), _row("va.james_city.parcels", "51"),
            _row("md.baltimore_city.parcels", "24"), _row("us.flmb.rss", "flmb")]  # fmt: skip
    infos = {i.source_id: i for i in cc.build(rows, {}, set(), [], {})}
    place = {sid: (i.scope, i.state, i.fips) for sid, i in infos.items()}
    assert place == {
        "tx.taylor.recorder_index": ("county", "TX", "48441"),
        "ak.anchorage.parcels": ("county", "AK", "02020"),
        "ny.nyc.parcels": ("state", "NY", "36"),
        "il.ptax.transfers": ("state", "IL", "17"),
        "nm.dona_ana.parcels": ("county", "NM", "35013"),
        "va.james_city.parcels": ("county", "VA", "51095"),
        "md.baltimore_city.parcels": ("county", "MD", "24510"),
        "us.flmb.rss": ("federal", "US", ""),
    }


def test_refresh_and_publisher_text() -> None:
    rules = [refresh.Rule(("*.rss",), (), timedelta(hours=2), "append")]
    rows = [_row("us.flmb.rss", "flmb"), _row("fl.hernando.or", "12053"),
            _row("fl.putnam.or", "12107"),
            _row("il.cook.recorder_mortgages_2011", "17031")]  # fmt: skip
    pub = {"fl.hernando.or": 168.0, "fl.putnam.or": None,
           "il.cook.recorder_mortgages_2011": refresh.FIXED}  # fmt: skip
    infos = {i.source_id: i for i in cc.build(rows, {}, set(), rules, pub)}
    assert infos["us.flmb.rss"].refresh == "every 2 h, append"
    assert (infos["us.flmb.rss"].publisher, infos["fl.hernando.or"].refresh) == ("", "by hand")
    assert infos["fl.hernando.or"].publisher == "every 168 h"
    assert infos["fl.putnam.or"].publisher == "not stated"
    assert infos["il.cook.recorder_mortgages_2011"].publisher == "fixed extract"


def test_lake_dates_per_source_and_county(tmp_path: Path) -> None:
    src = tmp_path / "tx.taylor.recorder_index"
    (src / "instrument").mkdir(parents=True)
    duckdb.sql(f"""COPY (SELECT * FROM (VALUES
        ('48441', DATE '2026-11-02', TIMESTAMPTZ '2026-12-10 10:00:00+00', NULL::TIMESTAMPTZ),
        ('48441', DATE '2026-12-01', TIMESTAMPTZ '2026-12-11 10:00:00+00', NULL),
        ('48441', DATE '1999-01-01', TIMESTAMPTZ '2026-12-11 10:00:00+00',
         TIMESTAMPTZ '2026-12-12 00:00:00+00'),
        ('48059', DATE '2026-11-20', TIMESTAMPTZ '2026-12-10 10:00:00+00', NULL))
        AS t(jurisdiction, recorded_on, retrieved_at, superseded_at))
        TO '{(src / "instrument" / "00000.parquet").as_posix()}' (FORMAT parquet)""")
    (src / "_refreshed.json").write_text(json.dumps({"at": "2026-12-11T12:00:00+00:00"}))
    (tmp_path / "ak.anchorage.parcels").mkdir()  # no dated table: no dates
    lake = cc.read_lake(tmp_path, ["tx.taylor.recorder_index", "ak.anchorage.parcels", "x.y"])
    assert lake.of("tx.taylor.recorder_index") == (
        date(2026, 11, 2),
        date(2026, 12, 1),
        date(2026, 12, 11),
        date(2026, 12, 11),
    )
    assert lake.of("ak.anchorage.parcels") == (None, None, None, None)
    infos = cc.build([_row("tx.taylor.recorder_index", "48441")], {}, set(), [], {})
    text = cc.render(infos, lake)
    assert (
        "| Taylor County | 48441 | Other | `tx.taylor.recorder_index` | html | free | by hand"
        " |  | 2026-11-02 | 2026-12-01 | 2026-12-11 | 2026-12-11 |"
    ) in text
    assert (
        "| 48059 | Callahan County | `tx.taylor.recorder_index` | instrument | 1 | 2026-11-20 "
        "| 2026-11-20 | 2026-12-10 |"
    ) in text
    assert "## Record dates by county (lake)" in text
    assert "## Record dates by county" not in cc.render(infos)


def test_no_complete_flag_and_every_registered_source_listed(
    capsys: pytest.CaptureFixture[str],
) -> None:
    cc.main([])
    text = capsys.readouterr().out
    rows = cc.registry_rows()
    assert all(f"`{r['source_id']}`" in text for r in rows)
    assert "complete |" not in text.lower()  # G7: no completeness column


def test_docs_coverage_by_county_is_up_to_date(capsys: pytest.CaptureFixture[str]) -> None:
    cc.main([])
    assert capsys.readouterr().out == DOC.read_text(), (
        "run: uv run python -m equity.county_coverage > docs/coverage_by_county.md"
    )
