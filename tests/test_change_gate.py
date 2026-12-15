"""Change gate: edit markers from ArcGIS and Socrata metadata decide build or carry."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from equity import change_gate, refresh
from equity.change_gate import Decision, decide, marker_of, promote, read_markers, write_pending

NOW = datetime(2026, 12, 14, 12, tzinfo=UTC)
LAYER = "https://example.test/arcgis/rest/services/Sales/FeatureServer/0"
VIEW = "https://data.example.test/api/views/abcd-1234.json"


def _fetch(answers: Mapping[str, Any]) -> change_gate.Fetch:
    def fetch(url: str, params: Mapping[str, str]) -> Any:
        answer = answers[url]
        if isinstance(answer, Exception):
            raise answer
        return answer

    return fetch


def _rule(mode: str = "rebuild", table: str | None = None) -> refresh.Rule:
    return refresh.Rule(("*",), (), timedelta(hours=24), mode, table)


def _built(src: Path) -> None:
    (src / "_parts").mkdir(parents=True, exist_ok=True)
    (src / "_parts" / "00000.json").write_text("{}")
    (src / "_counts.json").write_text('{"instrument": 3}')
    (src / "_plan.json").write_text("[{}]")


def test_marker_of_reads_each_apis_edit_time() -> None:
    assert marker_of("arcgis", {"editingInfo": {"dataLastEditDate": 1765700000000,
                                                "lastEditDate": 1}}) == "1765700000000"  # fmt: skip
    assert marker_of("arcgis", {"editingInfo": {"lastEditDate": 42}}) == "42"
    assert marker_of("arcgis", {"name": "a MapServer layer"}) is None
    assert marker_of("arcgis", {"editingInfo": "x"}) is None
    assert marker_of("arcgis", {"error": {"code": 400}}) is None
    assert marker_of("socrata", {"rowsUpdatedAt": 1764547200}) == "1764547200"
    assert marker_of("socrata", {"rowsUpdatedAt": None}) is None
    assert marker_of("socrata", {"rowsUpdatedAt": True}) is None
    assert marker_of("socrata", None) is None
    with pytest.raises(ValueError, match="unknown change target"):
        marker_of("ckan", {})


def test_read_markers_counts_a_failed_request_as_unknown() -> None:
    got = read_markers((("arcgis", LAYER), ("socrata", VIEW)),
                       _fetch({LAYER: OSError("down"), VIEW: {"rowsUpdatedAt": 5}}))  # fmt: skip
    assert got == {LAYER: None, VIEW: "5"}


def test_arcgis_metadata_is_asked_for_as_json() -> None:
    seen: list[Mapping[str, str]] = []

    def fetch(url: str, params: Mapping[str, str]) -> Any:
        seen.append(params)
        return {}

    read_markers((("arcgis", LAYER), ("socrata", VIEW)), fetch)
    assert seen == [{"f": "json"}, {}]


def test_decide(tmp_path: Path) -> None:
    src = tmp_path / "a.b"
    src.mkdir()
    targets = (("socrata", VIEW),)
    one = _fetch({VIEW: {"rowsUpdatedAt": 1}})
    assert decide("a.b", None, src, one) == Decision("a.b", True, "no_targets", {})
    assert decide("a.b", targets, src, _fetch({VIEW: {}})).reason == "unknown_marker"
    first = decide("a.b", targets, src, one)
    assert (first.build, first.reason, first.markers) == (True, "no_baseline", {VIEW: "1"})
    (src / change_gate.MARKER).write_text(json.dumps({"markers": {VIEW: "1"}}))
    assert decide("a.b", targets, src, one).reason == "unchanged"
    # With a clock: markers with no read time, or read max_age ago or more, build again.
    week = timedelta(days=7)
    assert decide("a.b", targets, src, one, NOW, week).reason == "max_age"
    (src / change_gate.MARKER).write_text(json.dumps({"markers": {VIEW: "1"},
                                                      "at": NOW.isoformat()}))  # fmt: skip
    assert decide("a.b", targets, src, one, NOW + week / 2, week).reason == "unchanged"
    assert decide("a.b", targets, src, one, NOW + week, week).reason == "max_age"
    moved = decide("a.b", targets, src, _fetch({VIEW: {"rowsUpdatedAt": 2}}))
    assert (moved.build, moved.reason) == (True, "changed")
    (src / change_gate.MARKER).write_text('{"markers": "not a map"}')
    assert decide("a.b", targets, src, one).reason == "no_baseline"


def test_pending_markers_become_stored_only_after_a_completed_build(tmp_path: Path) -> None:
    src = tmp_path / "a.b"
    write_pending(src, Decision("a.b", True, "changed", {VIEW: "2"}), NOW)
    assert not (src / change_gate.MARKER).exists()
    record = promote(src)
    assert record == {"at": NOW.isoformat(timespec="seconds"), "result": "changed",
                      "markers": {VIEW: "2"}}  # fmt: skip
    assert json.loads((src / change_gate.MARKER).read_text())["markers"] == {VIEW: "2"}
    assert promote(src) is None
    # An unknown marker leaves no pending file and keeps the stored markers.
    write_pending(src, Decision("a.b", True, "changed", {VIEW: "3"}), NOW)
    write_pending(src, Decision("a.b", True, "unknown_marker", {VIEW: None}), NOW)
    assert not (src / change_gate.PENDING).exists()
    assert json.loads((src / change_gate.MARKER).read_text())["markers"] == {VIEW: "2"}


def test_targets_come_from_the_adapter() -> None:
    milwaukee = change_gate.targets_for("wi.milwaukee.foreclosure_sales")
    assert milwaukee == (("arcgis", "https://services2.arcgis.com/s1wgJQKbKJihhhaT/arcgis/rest/"
                                    "services/Foreclosed_Parcels/FeatureServer/25"),)  # fmt: skip
    assert change_gate.targets_for("ny.nyc.tax_lien_sale") == (
        ("socrata", "https://data.cityofnewyork.us/api/views/9rz4-mjek.json"),)  # fmt: skip
    assert change_gate.targets_for("us.hud.fha_reo") == (
        ("arcgis", "https://services.arcgis.com/VTyQ9soqVukalItT/arcgis/rest/services/SF_REO/"
                   "FeatureServer/0"),)  # fmt: skip
    # Rows that depend on the fetch date, on another table, or on a file: always rebuilt.
    assert change_gate.targets_for("nc.buncombe.unpaid_bills") is None  # past_due_days
    assert change_gate.targets_for("co.douglas.property_sales") is None  # enrich
    assert change_gate.targets_for("ga.gwinnett.delinquent_taxes") is None  # xlsx
    assert change_gate.targets_for("us.flmb.rss") is None
    assert change_gate.targets_for("no.such.source") is None


def test_targets_must_name_a_known_api(monkeypatch: pytest.MonkeyPatch) -> None:
    from equity.adapters.federal.hud_reo import HudFhaReo

    monkeypatch.setattr(HudFhaReo, "change_targets", classmethod(lambda cls: (("ckan", "x"),)))
    with pytest.raises(ValueError, match="change target api"):
        change_gate.targets_for("us.hud.fha_reo")


def _gate(lake: Path, sid: str, marker: str, mode: str = "rebuild",
          table: str | None = None) -> tuple[list[str], list[str]]:  # fmt: skip
    logs: list[str] = []
    rule_list = [refresh.Rule(("*",), (), timedelta(hours=24), mode, table)]
    built = refresh.gate([sid], lake, NOW, rule_list,
                         _fetch({VIEW: {"rowsUpdatedAt": marker}}), log=logs.append)  # fmt: skip
    return built, logs


@pytest.fixture
def gated(monkeypatch: pytest.MonkeyPatch) -> None:
    def targets(sid: str) -> tuple[tuple[str, str], ...] | None:
        return (("socrata", VIEW),) if sid.startswith("s.") else None

    monkeypatch.setattr(change_gate, "targets_for", targets)


@pytest.mark.usefixtures("gated")
def test_gate_builds_first_then_carries_an_unchanged_rebuild(tmp_path: Path) -> None:
    lake = tmp_path / "lake"
    src = lake / "s.list"
    _built(src)
    assert _gate(lake, "s.list", "1") == (["s.list"], ["s.list: no_baseline: build"])
    assert (src / change_gate.PENDING).exists()
    refresh.finish("s.list", lake, NOW, _rule())  # the build completed
    record = json.loads((src / refresh.REFRESHED).read_text())
    assert record["change_check"]["markers"] == {VIEW: "1"}
    later = NOW + timedelta(days=7)
    logs: list[str] = []
    built = refresh.gate(["s.list"], lake, later, [_rule()],
                         _fetch({VIEW: {"rowsUpdatedAt": "1"}}), log=logs.append)  # fmt: skip
    assert (built, logs) == ([], ["s.list: unchanged, carried"])
    carried = json.loads((src / refresh.REFRESHED).read_text())
    assert carried["unchanged"] is True
    assert carried["at"] == later.isoformat(timespec="seconds")
    assert carried["counts"] == {"instrument": 3}
    assert carried["previous"]["at"] == NOW.isoformat(timespec="seconds")
    assert (src / "_snapshots" / f"{later.date()}.json").exists()
    assert refresh.due(lake, later, [_rule()], ["s.list"]) == []  # refreshed: not due again
    # Carrying leaves the stored markers as the last build read them.
    assert json.loads((src / change_gate.MARKER).read_text())["at"] == NOW.isoformat(
        timespec="seconds"
    )
    # Unchanged for 28 days since the last full build: built in full again.
    logs.clear()
    stale = NOW + refresh.REBUILD_AT_LEAST
    assert refresh.gate(
        ["s.list"], lake, stale, [_rule()], _fetch({VIEW: {"rowsUpdatedAt": "1"}}), log=logs.append
    ) == ["s.list"]
    assert logs == ["s.list: max_age: build"]
    # The marker moves: built again.
    assert _gate(lake, "s.list", "2")[0] == ["s.list"]


@pytest.mark.usefixtures("gated")
def test_gate_passes_sources_without_markers_or_rules(tmp_path: Path) -> None:
    lake = tmp_path / "lake"
    _built(lake / "x.feed")
    logs: list[str] = []
    built = refresh.gate(["x.feed", "s.none"], lake, NOW, [refresh.Rule(("x.*",), (),
                         timedelta(hours=2), "append")], _fetch({}), log=logs.append)  # fmt: skip
    assert built == ["x.feed"]
    assert logs == ["x.feed: no_targets: build", "s.none: no refresh rule"]
    assert not (lake / "x.feed" / change_gate.PENDING).exists()


@pytest.mark.usefixtures("gated")
def test_an_unbuilt_source_is_built_and_records_its_first_markers(tmp_path: Path) -> None:
    lake = tmp_path / "lake"
    (lake / "s.new").mkdir(parents=True)
    marker = {"markers": {VIEW: "1"}, "at": NOW.isoformat()}
    (lake / "s.new" / change_gate.MARKER).write_text(json.dumps(marker))
    built, logs = _gate(lake, "s.new", "1")
    assert built == ["s.new"]
    assert logs == ["s.new: unchanged but cannot be carried here: build"]


@pytest.mark.usefixtures("gated")
def test_an_unchanged_listing_carries_its_latest_listing_copy(tmp_path: Path) -> None:
    lake = tmp_path / "lake"
    src = lake / "s.sales"
    _built(src)
    (src / change_gate.MARKER).write_text(json.dumps({"markers": {VIEW: "9"},
                                                      "at": NOW.isoformat()}))  # fmt: skip
    # No earlier listing copy here (snapshots not pulled): it must be built.
    assert _gate(lake, "s.sales", "9", "listing", "instrument")[0] == ["s.sales"]
    snaps = src / "_snapshots"
    for day, body in (("2026-12-12", b"old"), ("2026-12-13", b"new")):
        (snaps / day).mkdir(parents=True)
        (snaps / day / "instrument.parquet").write_bytes(body)
        (snaps / day / "instrument_parcel.parquet").write_bytes(body + b"p")
    (snaps / "2026-12-11").mkdir()  # an incomplete copy is never carried forward
    (snaps / "2026-12-11" / "instrument.parquet").write_bytes(b"x")
    built, logs = _gate(lake, "s.sales", "9", "listing", "instrument")
    assert (built, logs) == ([], ["s.sales: unchanged, carried"])
    today = snaps / "2026-12-14"
    assert (today / "instrument.parquet").read_bytes() == b"new"
    assert (today / "instrument_parcel.parquet").read_bytes() == b"newp"
    record = json.loads((snaps / "2026-12-14.json").read_text())
    assert record["listing_copied_from"] == "2026-12-13"
    assert record["change_check"]["result"] == "unchanged"
    # Carried again the same day: today's copy is kept as it is.
    assert _gate(lake, "s.sales", "9", "listing", "instrument")[0] == []
    assert (today / "instrument.parquet").read_bytes() == b"new"


def test_main_gate_prints_the_sources_to_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lake = tmp_path / "lake"
    _built(lake / "us.flmb.rss")
    monkeypatch.setattr(refresh, "metadata_fetch", lambda: _fetch({}))
    assert refresh.main(["--lake", str(lake), "--now", NOW.isoformat(), "gate",
                         "us.flmb.rss"]) == 0  # fmt: skip
    out = capsys.readouterr()
    assert out.out.strip() == "us.flmb.rss"
    assert "us.flmb.rss: no_targets: build" in out.err
    assert refresh.main(["--lake", str(lake), "gate"]) == 0
    assert capsys.readouterr().out.strip() == ""


def test_metadata_fetch_reads_json_through_one_polite_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from equity.adapters import arcgis, http

    clients: list[object] = []

    class Client:
        def __init__(self, **kw: Any) -> None:
            clients.append(self)

    monkeypatch.setattr(http, "PoliteClient", Client)
    monkeypatch.setattr(arcgis, "get_json", lambda client, url, params: {"url": url, **params})
    fetch = refresh.metadata_fetch()
    assert fetch(LAYER, {"f": "json"}) == {"url": LAYER, "f": "json"}
    assert fetch(VIEW, {}) == {"url": VIEW}
    assert len(clients) == 1
