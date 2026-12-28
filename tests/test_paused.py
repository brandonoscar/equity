"""config/paused_sources.yaml: a source barred by its site's terms is read by nothing. Offline."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from equity import ingest, lake, refresh
from equity.adapters import health
from equity.adapters.registry import REGISTRY
from equity.config import CONFIG_DIR
from equity.paused import SourcePaused, paused

STORED_ONLY = {"co.denver.delinquent_real_property", "fl.sumter.excess_funds",
               "ky.bowling_green.code_fines", "wa.king.rp_sales"}  # fmt: skip


def test_every_pause_says_why_where_and_when_and_names_a_known_source() -> None:
    entries = yaml.safe_load((CONFIG_DIR / "paused_sources.yaml").read_text())["pauses"]
    for e in entries:
        assert set(e) == {"sources", "says", "published", "sure", "checked_on"}
        assert e["says"] and e["published"] and e["sure"] in ("high", "medium"), e["sources"]
    assert len(paused()) == sum(len(e["sources"]) for e in entries)
    # An id that is misspelled would pause nothing. These have no adapter on main.
    assert set(paused()) - {c.source_id for c in REGISTRY} <= STORED_ONLY


def test_a_source_listed_twice_is_an_error(tmp_path: Path) -> None:
    twice = {"pauses": [{"sources": ["a.b.c", "a.b.c"], "says": "no"}]}
    (tmp_path / "paused_sources.yaml").write_text(yaml.safe_dump(twice))
    with pytest.raises(ValueError, match="listed twice"):
        paused(tmp_path)


def test_no_way_to_load_a_paused_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    sid = "ca.san_luis_obispo.defaulted_tax"
    for load in (lambda: lake.build(sid), lambda: lake.write_plan(sid, {}, tmp_path),
                 lambda: ingest.main([sid, "--all"])):  # fmt: skip
        with pytest.raises(SourcePaused, match="noncommercial"):
            load()
    assert not any(tmp_path.iterdir())  # refused before a folder or a plan was made


def test_the_hosted_loader_leaves_paused_sources_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lake, "parcel_sources", lambda: ["tx.smith.parcels", "tx.free.parcels"])
    monkeypatch.setattr(lake, "_host", lambda sid: sid)
    hosted = " ".join(g["sources"] for g in lake.host_groups(tmp_path)).split()
    assert "tx.free.parcels" in hosted and "tx.smith.parcels" not in hosted


def test_lake_run_starts_no_build_of_a_paused_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_build(*_a: object, **_k: object) -> None:
        raise AssertionError("a build was started")

    monkeypatch.setattr(lake, "DATA", tmp_path)
    monkeypatch.setattr(lake, "LAKE", tmp_path / "lake")
    monkeypatch.setattr(lake, "build_catalog", list)
    monkeypatch.setattr(lake.subprocess, "Popen", no_build)
    lake.run_all(1, 0, ["tx.smith.parcels"])
    assert "paused, not built: tx.smith.parcels" in capsys.readouterr().out


def test_the_refresh_neither_lists_nor_clears_a_paused_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sid = "in.county_sites.tax_sales"
    marker = tmp_path / sid / "_parts" / "00000.json"
    marker.parent.mkdir(parents=True)
    marker.write_text("{}")
    (tmp_path / sid / "_counts.json").write_text(json.dumps({"instrument": 9}))
    monkeypatch.setattr(refresh, "due", lambda *_a: [sid, "in.free.tax_sales"])
    now = ["--lake", str(tmp_path), "--now", datetime(2026, 12, 28, tzinfo=UTC).isoformat()]
    assert refresh.main([*now, "due"]) == 0
    assert capsys.readouterr().out.split() == ["in.free.tax_sales"]
    assert refresh.main([*now, "start", sid]) == 0
    assert "paused" in capsys.readouterr().out
    assert marker.exists() and (tmp_path / sid / "_counts.json").exists()


def test_the_nightly_check_does_not_read_a_paused_site(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    asked: list[str] = []
    monkeypatch.setattr(
        health, "check_all", lambda classes, *_a: asked.extend(c.source_id for c in classes) or []
    )
    health.main(["--only", "tx.smith.parcels", "tx.harris.cad_roll"])
    assert asked == ["tx.harris.cad_roll"]
