"""Lake: export a loaded DB to Parquet, rebuild the catalog of views, gates still pass."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from equity import lake
from equity.adapters.registry import by_source_id
from equity.config import doc_types
from equity.pipeline import run_manifest
from equity.quality.gates import invariant_violations, provenance_violations
from equity.schema.migrate import connect, migrate

from .conftest import SYNTHETIC_MANIFEST


def test_export_catalog_and_gates(tmp_path: Path) -> None:
    work = tmp_path / "work.duckdb"
    run_manifest(str(work), SYNTHETIC_MANIFEST).close()
    counts = lake.export_source(work, tmp_path / "lake" / "fixture.synthetic")
    assert counts["instrument"] == 10
    assert "entity" not in counts  # empty tables are not exported
    made = lake.build_catalog(tmp_path / "lake", tmp_path / "catalog.duckdb")
    assert "parcel" in made
    con = connect(str(tmp_path / "catalog.duckdb"))
    assert con.execute("SELECT count(*) FROM instrument").fetchone() == (10,)
    assert provenance_violations(con) == []
    assert invariant_violations(con, doc_types()) == []
    st = lake.status(tmp_path / "lake")
    assert st["fixture.synthetic"]["parcel"] == 2


def test_build_is_partitioned_and_resumable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from .test_ingest import Planned

    monkeypatch.setattr(lake, "LAKE", tmp_path / "lake")
    monkeypatch.setattr(lake, "WORK", tmp_path / "work")
    monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: Planned)
    first = lake.build("test.tiny", raw_dir=tmp_path / "raw")
    assert first["parcel"] == 3
    out = tmp_path / "lake" / "test.tiny"
    assert sorted(p.name for p in (out / "parcel").glob("*.parquet")) == [
        "00000.parquet",
        "00001.parquet",
    ]
    assert not list((tmp_path / "work").glob("*.duckdb"))  # scratch removed
    (out / "_parts" / "00001.json").unlink()  # simulate an interrupted build
    again = lake.build("test.tiny", raw_dir=tmp_path / "raw")
    assert again == first
    made = lake.build_catalog(tmp_path / "lake", tmp_path / "cat.duckdb")
    con = connect(str(tmp_path / "cat.duckdb"))
    assert "source" in made
    assert con.execute("SELECT count(*) FROM source").fetchone() == (1,)  # deduped across parts
    assert con.execute("SELECT count(*) FROM parcel").fetchone() == (3,)


def test_build_leaves_a_failed_partition_for_the_next_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from .test_ingest import Planned

    class Refused(RuntimeError):
        pass

    down = {"now": True}

    class Flaky(Planned):
        skip_errors = (Refused,)

        def fetch(self, request):  # type: ignore[no-untyped-def]
            if down["now"] and request.params == first_params:
                raise Refused("no answer")
            return super().fetch(request)

    first_params = next(iter(Planned().partitions()))
    monkeypatch.setattr(lake, "LAKE", tmp_path / "lake")
    monkeypatch.setattr(lake, "WORK", tmp_path / "work")
    monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: Flaky)
    out = tmp_path / "lake" / "test.tiny"
    with pytest.raises(lake.PartitionsLeft, match=r"1 parts left \(00000\)"):
        lake.build("test.tiny", raw_dir=tmp_path / "raw")
    assert (out / "_parts" / "00001.json").exists()
    assert not (out / "_counts.json").exists()
    assert not list((tmp_path / "work").glob("*.duckdb*"))
    monkeypatch.setattr(lake, "MAX_SKIPS_IN_A_ROW", 1)
    with pytest.raises(lake.PartitionsLeft):  # nothing after it to try the site with
        lake.build("test.tiny", raw_dir=tmp_path / "raw")
    down["now"] = False
    assert lake.build("test.tiny", raw_dir=tmp_path / "raw")["parcel"] == 3


def test_days_left_by_earlier_builds_do_not_stop_the_next_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    from .test_ingest import Planned

    class Refused(RuntimeError):
        pass

    class Stuck(Planned):
        skip_errors = (Refused,)

        def fetch(self, request):  # type: ignore[no-untyped-def]
            if request.params.get("stuck"):
                raise Refused("no answer")
            return super().fetch(request)

    first, second = Planned().partitions()
    stuck = {**first, "stuck": "1"}
    monkeypatch.setattr(lake, "LAKE", tmp_path / "lake")
    monkeypatch.setattr(lake, "WORK", tmp_path / "work")
    monkeypatch.setattr(lake, "MAX_SKIPS_IN_A_ROW", 2)
    monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: Stuck)
    out = tmp_path / "lake" / "test.tiny"
    (out / "_parts").mkdir(parents=True)

    def finished(part: str) -> Path:
        return out / "_parts" / f"{part}.json"

    # Stuck, finished, stuck, new: the finished one between them keeps the count at one.
    (out / "_plan.json").write_text(json.dumps([stuck, first, stuck, second]))
    finished("00001").write_text('{"counts": {}}')
    with pytest.raises(lake.PartitionsLeft, match=r"2 parts left \(00000, 00002\)"):
        lake.build("test.tiny", raw_dir=tmp_path / "raw")
    assert finished("00003").exists()
    # Two neighbours failing: the last of the plan is tried, and it loads, so the site is up and
    # the days after the bad ones are read.
    finished("00003").unlink()
    (out / "_plan.json").write_text(json.dumps([first, stuck, stuck, second]))
    finished("00000").write_text('{"counts": {}}')
    finished("00001").unlink()
    with pytest.raises(lake.PartitionsLeft, match=r"2 parts left \(00001, 00002\)"):
        lake.build("test.tiny", raw_dir=tmp_path / "raw")
    assert finished("00003").exists()
    # The last one fails too: the site is down, and nothing between is asked for.
    finished("00003").unlink()
    (out / "_plan.json").write_text(json.dumps([first, stuck, stuck, second, stuck]))
    with pytest.raises(Refused):
        lake.build("test.tiny", raw_dir=tmp_path / "raw")
    assert not finished("00003").exists()


class _Bad:
    """A source of `n` partitions; `errors` says which fail, and with what."""

    def __init__(self, n: int, errors: dict[int, Exception], **attrs: object) -> None:
        from .test_ingest import Planned

        first = next(iter(Planned().partitions()))
        asked: list[int] = []
        self.asked = asked

        class Source(Planned):
            def partitions(self):  # type: ignore[no-untyped-def]
                yield from ({**first, "n": str(i)} for i in range(n))

            def fetch(self, request):  # type: ignore[no-untyped-def]
                i = int(request.params["n"])
                asked.append(i)
                if i in errors:
                    raise errors[i]
                return super().fetch(request)

        for name, value in attrs.items():
            setattr(Source, name, value)
        self.source = Source


@pytest.fixture
def bad(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    """bad(n, errors, **attrs): build such a source; (its error, the parts asked, its folder)."""

    def go(n: int, errors: dict[int, Exception], **attrs: object):  # type: ignore[no-untyped-def]
        made = _Bad(n, errors, **attrs)
        monkeypatch.setattr(lake, "LAKE", tmp_path / "lake")
        monkeypatch.setattr(lake, "WORK", tmp_path / "work")
        monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: made.source)
        with pytest.raises(Exception) as caught:  # noqa: PT011 - the test looks at it
            lake.build("test.tiny", raw_dir=tmp_path / "raw")
        return caught.value, made.asked, tmp_path / "lake" / "test.tiny"

    return go


def test_a_bad_part_is_recorded_and_does_not_block_the_rest(bad) -> None:  # type: ignore[no-untyped-def]
    error, asked, out = bad(5, {1: ValueError("TESTOWNER ANN has no date")})
    assert isinstance(error, lake.PartitionsLeft) and asked == [0, 1, 2, 3, 4]
    done = sorted(p.stem for p in (out / "_parts").iterdir())
    assert done == ["00000", "00002", "00003", "00004"]
    assert not (out / "_counts.json").exists()  # never finished with a part missing
    (left,) = json.loads((out / "_quality" / "left.json").read_text())
    assert left["part"] == "00001" and left["error"].startswith("ValueError at ")
    assert "TESTOWNER" not in str(error) + str(left)
    _, asked, _ = bad(5, {1: ValueError("x")})
    assert asked == [1]  # the next build asks only for the bad one


def test_many_bad_neighbours_do_not_hide_the_parts_after_them(bad) -> None:  # type: ignore[no-untyped-def]
    error, asked, out = bad(9, {i: ValueError("x") for i in range(1, 6)})
    assert isinstance(error, lake.PartitionsLeft)
    assert asked == [0, 1, 2, 3, 8, 4, 5, 6, 7]  # the last one answers, so the rest are read
    assert len(list((out / "_parts").iterdir())) == 4


def test_a_site_that_is_down_is_asked_four_times_and_no_more(bad) -> None:  # type: ignore[no-untyped-def]
    error, asked, _ = bad(30, {i: TimeoutError("timed out") for i in range(30)})
    assert isinstance(error, TimeoutError) and asked == [0, 1, 2, 29]


@pytest.mark.parametrize("error", [RuntimeError("HTTP 403 from https://x"), MemoryError()])
def test_a_refusal_or_a_full_machine_stops_at_once(bad, error: Exception) -> None:  # type: ignore[no-untyped-def]
    raised, asked, _ = bad(5, {1: error})
    assert raised is error and asked == [0, 1]


def test_a_polled_feed_is_read_in_order_or_not_at_all(bad) -> None:  # type: ignore[no-untyped-def]
    raised, asked, _ = bad(5, {1: ValueError("x")}, append_polls=True)
    assert isinstance(raised, ValueError) and asked == [0, 1]


def test_a_source_that_fails_all_over_stops(bad, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(lake, "MAX_LEFT", 3)
    odd = {i: ValueError("x") for i in range(1, 20, 2)}
    error, asked, _ = bad(20, odd)
    assert isinstance(error, lake.PartitionsLeft) and asked == [0, 1, 2, 3, 4, 5]
    # Not when the adapter says such failures are expected: the later parts are still read.
    error, asked, _ = bad(20, odd, skip_errors=(ValueError,))
    assert isinstance(error, lake.PartitionsLeft) and asked[-1] == 19


def test_a_failed_build_is_named_with_its_reason_and_no_record(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys,  # type: ignore[no-untyped-def]
) -> None:
    """run_all prints why a build failed and lists it for lake.yml; the log's own text, which can
    quote a record, stays out of both."""
    code = (
        "import sys; from equity import lake\n"
        "def build(sid): raise ValueError('TESTOWNER ANN, 1 TEST ST: HTTP 503')\n"
        "lake.build = build; sys.exit(lake.main(sys.argv[1:]))"
    )
    popen = lake.subprocess.Popen

    def planted(argv: list[str], **kw: object):  # type: ignore[no-untyped-def]
        source = argv[-1]
        end = {"wv.killed.parcels": "print('TESTOWNER BOB'); import os; os._exit(9)",
               "wv.good.parcels": "print('fine')"}.get(source, code)  # fmt: skip
        return popen([argv[0], "-c", end, "build", source], **kw)

    monkeypatch.setattr(lake.subprocess, "Popen", planted)
    monkeypatch.setattr(lake, "DATA", tmp_path)
    monkeypatch.setattr(lake, "LAKE", tmp_path / "lake")
    monkeypatch.setattr(lake, "_host", lambda sid: sid)
    monkeypatch.setattr(lake, "build_catalog", list)
    monkeypatch.setattr(lake.time, "sleep", lambda s: None)
    lake.run_all(3, 0, ["wv.bad.parcels", "wv.good.parcels", "wv.killed.parcels"])
    out = capsys.readouterr().out
    listed = (tmp_path / "logs" / lake.FAILED_BUILDS).read_text()
    assert "done wv.good.parcels rc=0" in out and "wv.good" not in listed
    assert "wv.bad.parcels: ValueError HTTP 503" in listed and listed.count("\n") == 2
    assert "wv.killed.parcels: no reason in its log" in listed
    assert "TESTOWNER" not in out + listed
    assert "TESTOWNER ANN" in (tmp_path / "logs" / "lake_wv.bad.parcels.log").read_text()


def test_lists_saved_by_hand_are_not_hosted() -> None:
    by_hand = lake.manual_sources()
    assert {"ca.sco.unclaimed_property", "tx.comptroller.unclaimed_property"} <= by_hand
    hosted = " ".join(g["sources"] for g in lake.host_groups(Path("no-such-folder"))).split()
    assert hosted and by_hand.isdisjoint(hosted)


def test_a_source_held_for_the_owner_is_not_hosted() -> None:
    held = "wa.courts.superior_judgments"  # enabled: false until ruled on
    with pytest.raises(RuntimeError, match="owner ruling pending"):
        list(by_source_id(held)().partitions())  # type: ignore[abstract]
    assert held not in lake.match_run_sources() and held not in lake.parcel_sources()


def test_a_run_may_name_a_source_before_it_is_registered(
        monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    """Main wired two Ohio lists into a run ahead of their registration (#329)."""
    from equity.matching.resolve import STATES

    monkeypatch.setitem(STATES["OH-COUNTIES"], "writs", ["oh.nowhere.not_registered"])
    assert "oh.nowhere.not_registered" not in lake.match_run_sources()
    assert "oh.nowhere.not_registered" not in lake.parcel_sources()


def test_plan_orders_by_priority() -> None:
    order = lake.plan(["zz.x.parcels", "fl.statewide.parcels", "wv.statewide.parcels",
                       "ga.fulton.parcels"])  # fmt: skip
    assert order == ["wv.statewide.parcels", "fl.statewide.parcels", "ga.fulton.parcels",
                     "zz.x.parcels"]  # fmt: skip


def test_main_status(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(lake, "LAKE", tmp_path)
    monkeypatch.setattr(lake, "status", lambda lake_dir=tmp_path: {"a": {"parcel": 3}})
    assert lake.main(["status"]) == 0
    assert '"total_parcels": 3' in capsys.readouterr().out


def test_write_plan_adds_params_and_refuses_after_build(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys,  # type: ignore[no-untyped-def]
) -> None:
    import json

    from .test_ingest import Planned

    monkeypatch.setattr(lake, "LAKE", tmp_path / "lake")
    monkeypatch.setattr(lake, "WORK", tmp_path / "work")
    monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: Planned)
    assert lake.main(["plan", "test.tiny", "--set", "codes=A|B"]) == 0
    assert "2 partitions planned" in capsys.readouterr().out
    plan = json.loads((tmp_path / "lake" / "test.tiny" / "_plan.json").read_text())
    assert all(p["codes"] == "A|B" for p in plan) and len(plan) == 2
    (tmp_path / "lake" / "test.tiny" / "_parts").mkdir()
    (tmp_path / "lake" / "test.tiny" / "_parts" / "00000.json").write_text("{}")
    with pytest.raises(RuntimeError, match="already built"):
        lake.write_plan("test.tiny", {}, tmp_path / "lake")


def test_host_comes_from_the_url_attribute_or_the_source_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class WithUrl:
        layer_url = "https://gis.example.gov/arcgis/rest/services/X/MapServer/0"

    class WithRow:
        def source_row(self) -> dict[str, str]:
            return {"base_url": "https://data.example.gov/resource/abcd-1234.json"}

    class Neither:
        def source_row(self) -> dict[str, str]:
            return {}

    classes = {"a": WithUrl, "b": WithRow, "c": Neither}
    monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: classes[sid])
    assert lake._host("a") == "gis.example.gov"
    assert lake._host("b") == "data.example.gov"  # one host = one build at a time
    assert lake._host("c") == "c"


def test_single_store_sources_load_every_partition_into_one_part(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from .test_ingest import Planned

    class Series(Planned):
        single_store = True

    monkeypatch.setattr(lake, "LAKE", tmp_path / "lake")
    monkeypatch.setattr(lake, "WORK", tmp_path / "work")
    monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: Series)
    out = tmp_path / "lake" / "test.tiny"
    (out / "parcel").mkdir(parents=True)
    (out / "parcel" / "00007.parquet").write_bytes(b"stale")
    counts = lake.build("test.tiny", raw_dir=tmp_path / "raw")
    assert counts["parcel"] == 3
    assert sorted(p.name for p in (out / "parcel").glob("*.parquet")) == ["00000.parquet"]
    assert not list((tmp_path / "work").glob("*.duckdb"))


def test_replan_keeps_finished_parts_and_splits_the_rest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lake, "WORK", tmp_path / "work")
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "s-00001.duckdb").write_text("stale")

    class Splitter:
        def split_partition(self, params: dict[str, str]) -> list[dict[str, str]]:
            if params["county_fips"] == "003":
                return []  # empty county
            return [{**params, "oid_min": str(i), "oid_max": str(i + 1)} for i in (1, 2)]

    monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: Splitter)
    out = tmp_path / "lake" / "s"
    (out / "_parts").mkdir(parents=True)
    (out / "parcel").mkdir()
    plan = [{"county_fips": c} for c in ("001", "002", "003", "004")]
    (out / "_plan.json").write_text(json.dumps(plan))
    for i in (1, 3):  # counties 002 and 004 are finished
        (out / "_parts" / f"{i:05d}.json").write_text(json.dumps({"params": plan[i]}))
        (out / "parcel" / f"{i:05d}.parquet").write_text(f"part{i}")
    kept, pending = lake.replan("s", tmp_path / "lake")
    assert (kept, pending) == (2, 2)
    new = json.loads((out / "_plan.json").read_text())
    assert new[:2] == [{"county_fips": "002"}, {"county_fips": "004"}]
    assert new[2:] == [{"county_fips": "001", "oid_min": "1", "oid_max": "2"},
                       {"county_fips": "001", "oid_min": "2", "oid_max": "3"}]  # fmt: skip
    assert (out / "parcel" / "00000.parquet").read_text() == "part1"
    assert (out / "parcel" / "00001.parquet").read_text() == "part3"
    assert sorted(p.name for p in (out / "_parts").iterdir()) == ["00000.json", "00001.json"]
    assert not (tmp_path / "work" / "s-00001.duckdb").exists()
    # Replanning again folds the old windows back into their county and re-cuts it.
    assert lake.replan("s", tmp_path / "lake") == (2, 2)
    assert json.loads((out / "_plan.json").read_text()) == new


def test_source_lists_are_complete_in_a_fresh_interpreter() -> None:
    """Regression: an import change once left the runner and the health check with an empty
    adapter list. Inside pytest other tests have already registered every adapter, so each
    entry point is checked in its own clean process, importing only what its CLI imports."""
    import subprocess
    import sys

    def fresh(code: str) -> list[str]:
        run = subprocess.run([sys.executable, "-c", code], check=True,  # noqa: S603
                             capture_output=True, text=True)  # fmt: skip
        return run.stdout.split()

    n, has_tx, has_fl, has_acris = fresh(
        "from equity import lake\n"
        "s = lake.parcel_sources()\n"
        "print(len(s), 'tx.statewide.parcels' in s, 'fl.statewide.parcels' in s,\n"
        "      'ny.nyc.acris.real' in s)\n"
    )
    assert int(n) > 50 and has_tx == "True" and has_fl == "True" and has_acris == "True"
    (adapters,) = fresh("from equity.adapters import health\nprint(len(health.REGISTRY))\n")
    assert int(adapters) > int(n)


def test_host_groups_list_unfinished_sources_by_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hosts = {"fl.a.parcels": "h1", "fl.b.parcels": "h1", "ny.c.parcels": "h2", "zz.d.zoning": "h3"}
    monkeypatch.setattr(lake, "parcel_sources", lambda: list(hosts))
    monkeypatch.setattr(lake, "_host", hosts.__getitem__)
    (tmp_path / "zz.d.zoning").mkdir()
    (tmp_path / "zz.d.zoning" / "_counts.json").write_text("{}")  # finished: left out
    monkeypatch.setattr(
        lake, "hosted_recorders", lambda: lake.HostedRecorders(frozenset(), 4, 9, 9)
    )
    one = {"parallel": "1", "push_every": "600"}
    assert lake.host_groups(tmp_path) == [
        {"host": "h1", "sources": "fl.a.parcels fl.b.parcels", **one},
        {"host": "h2", "sources": "ny.c.parcels", **one},
    ]


def test_recorders_share_jobs_but_a_site_never_spans_two(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hosts = {"fl.a.parcels": "h1", "fl.a.recorder_index": "h1", "ne.a.recorder_index": "ne",
             "ne.b.recorder_index": "ne", "oh.a.recorder_index": "oh", "wv.a.recorder_index": "wv",
             "wv.b.recorder_index": "down"}  # fmt: skip
    recs = frozenset(s for s in hosts if s.endswith("recorder_index"))
    monkeypatch.setattr(lake, "parcel_sources", lambda: ["fl.a.parcels"])
    monkeypatch.setattr(lake, "_host", hosts.__getitem__)
    monkeypatch.setattr(lake, "hosted_recorders", lambda: lake.HostedRecorders(recs, 2, 25, 1800))
    (tmp_path / "wv.b.recorder_index").mkdir()
    (tmp_path / "wv.b.recorder_index" / "_stopped.json").write_text("{}")  # refused: left out
    groups = {g["host"]: g for g in lake.host_groups(tmp_path)}
    # A recorder on a parcel source's host joins that host's own one-at-a-time job.
    assert groups["h1"]["sources"].split() == ["fl.a.parcels", "fl.a.recorder_index"]
    assert groups["h1"]["parallel"] == "1"
    packed = [groups[f"recorders {n}"] for n in (1, 2)]
    assert sorted(" ".join(g["sources"] for g in packed).split()) == [
        "ne.a.recorder_index", "ne.b.recorder_index", "oh.a.recorder_index", "wv.a.recorder_index",
    ]  # fmt: skip
    assert sum("ne." in g["sources"] for g in packed) == 1
    assert all(g["parallel"] == "25" and g["push_every"] == "1800" for g in packed)


def test_the_hosted_recorder_list_names_known_sources_and_no_tyler_county() -> None:
    from equity.adapters.registry import by_source_id
    from equity.adapters.tyler_selfservice import TylerIndexBase

    for sid in lake.hosted_recorders().sources:
        assert not issubclass(by_source_id(sid), TylerIndexBase), sid


def test_only_a_refusal_stops_a_hosted_recorder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from equity.adapters.acclaim import CaptchaRequired
    from equity.adapters.http import AccessDenied

    recs = lake.HostedRecorders(frozenset({"wv.a.recorder_index"}), 2, 25, 1800)
    monkeypatch.setattr(lake, "hosted_recorders", lambda: recs)
    for sid in ("wv.a.recorder_index", "wv.other.recorder_index", "wv.other.parcels"):
        (tmp_path / sid).mkdir()
    mark = tmp_path / "wv.a.recorder_index" / "_stopped.json"
    for passing in (RuntimeError("HTTP 503 from https://x"), TimeoutError("timed out"),
                    AccessDenied("robots.txt disallows https://x")):  # fmt: skip
        lake.note_refusal("wv.a.recorder_index", passing, tmp_path)
        assert not mark.exists(), passing
    for sid, stops in (("wv.other.recorder_index", True), ("wv.other.parcels", False)):
        lake.note_refusal(sid, RuntimeError("HTTP 403 from https://x"), tmp_path)
        assert (tmp_path / sid / "_stopped.json").exists() is stops  # neither is listed
    for refused in (CaptchaRequired("asks"), RuntimeError("HTTP 403 from https://x")):
        mark.unlink(missing_ok=True)
        lake.note_refusal("wv.a.recorder_index", refused, tmp_path)
        assert mark.exists(), refused


def test_export_splits_tables_too_big_for_storage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import duckdb

    work = tmp_path / "work.duckdb"
    run_manifest(str(work), SYNTHETIC_MANIFEST).close()
    out = tmp_path / "lake" / "fixture.synthetic"
    whole = lake.export_part(work, out, "00007")
    (out / "instrument" / "00007_9.parquet").write_bytes(b"stale chunk from an older export")
    size = (out / "instrument" / "00007.parquet").stat().st_size
    monkeypatch.setattr(lake, "SPLIT_BYTES", size - 1)  # instrument is just "too big"
    monkeypatch.setattr(lake, "CHUNK_BYTES", size // 2 + 1)
    assert lake.export_part(work, out, "00007") == whole
    files = sorted(p.name for p in (out / "instrument").iterdir())
    assert files == ["00007.parquet", "00007_1.parquet"]  # two chunks, stale one removed
    con = duckdb.connect()
    src = duckdb.connect(str(work), read_only=True)
    got = con.execute(
        f"SELECT count(*), bit_xor(hash(instrument_uid)) "
        f"FROM '{(out / 'instrument').as_posix()}/*.parquet'"
    ).fetchone()
    assert got == src.execute(
        "SELECT count(*), bit_xor(hash(instrument_uid)) FROM instrument").fetchone()  # fmt: skip


def test_replan_renames_split_parts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lake, "WORK", tmp_path / "work")
    monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: object)
    out = tmp_path / "lake" / "s"
    (out / "_parts").mkdir(parents=True)
    (out / "party").mkdir()
    (out / "_plan.json").write_text(json.dumps([{"a": "0"}, {"a": "1"}]))
    (out / "_parts" / "00001.json").write_text("{}")
    (out / "party" / "00001.parquet").write_text("first")
    (out / "party" / "00001_1.parquet").write_text("second")
    assert lake.replan("s", tmp_path / "lake") == (1, 1)
    assert sorted(p.name for p in (out / "party").iterdir()) == ["00000.parquet",
                                                                 "00000_1.parquet"]  # fmt: skip
    assert (out / "party" / "00000_1.parquet").read_text() == "second"


def test_a_part_whose_facts_lack_provenance_is_not_exported(tmp_path: Path) -> None:
    from equity.lake import QualityError, export_part
    from equity.schema.migrate import connect
    from tests.conftest import T0, fixed_clock

    db = tmp_path / "w.duckdb"
    con = connect(str(db))
    migrate(con, fixed_clock(T0))
    # A party row whose source_record_id points at nothing: provenance broken.
    con.execute(
        "INSERT INTO party (row_id, party_id, raw_name, party_kind, source_record_id, source_id,"
        " jurisdiction, record_key, source_uri, retrieved_at, content_sha256, ingested_at,"
        " fact_hash) VALUES ('r1', 'p1', 'X', 'unknown', 'missing', 'zz.src', '99001', 'k',"
        " 'file://x', TIMESTAMPTZ '2026-01-01 00:00:00+00', repeat('a', 64),"
        " TIMESTAMPTZ '2026-01-01 00:00:00+00', repeat('b', 64))"
    )
    con.close()
    out = tmp_path / "zz.src"
    with pytest.raises(QualityError, match="provenance"):
        export_part(db, out, "00001")
    assert not (out / "party").exists()  # nothing exported for the failed part
    assert "provenance" in (out / "_quality" / "00001.json").read_text()


def test_a_clean_part_exports_without_a_quality_report(tmp_path: Path) -> None:
    from equity.lake import export_part
    from equity.schema.migrate import connect
    from tests.conftest import T0, fixed_clock

    db = tmp_path / "w.duckdb"
    con = connect(str(db))
    migrate(con, fixed_clock(T0))
    con.close()
    out = tmp_path / "zz.src"
    counts = export_part(db, out, "00001")
    assert "party" not in counts  # empty tables are not exported
    assert not (out / "_quality").exists()


def test_replay_renormalizes_from_raw_responses_without_fetching(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from collections.abc import Iterator

    from equity.adapters.base import Fetched, FetchRequest, NormalizedRow

    from .test_ingest import Planned

    monkeypatch.setattr(lake, "LAKE", tmp_path / "lake")
    monkeypatch.setattr(lake, "WORK", tmp_path / "work")
    monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: Planned)
    raw = tmp_path / "raw"
    lake.build("test.tiny", raw_dir=raw)
    out = tmp_path / "lake" / "test.tiny"

    class Fixed(Planned):  # a normalization change: parcel ids now prefixed
        def fetch(self, request: FetchRequest) -> Fetched:
            raise AssertionError("replay must not fetch")

        def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
            for row in super().normalize(fetched):
                if row.table == "parcel":
                    row = NormalizedRow(
                        "parcel", {**row.row, "parid_raw": "X" + row.row["parid_raw"]}
                    )
                yield row

    monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: Fixed)
    counts = lake.replay("test.tiny", raw_dir=raw)
    assert counts["parcel"] == 3
    import duckdb as _d

    got = sorted(r[0] for r in _d.sql(f"SELECT parid_raw FROM '{out}/parcel/*.parquet'").fetchall())
    assert got == ["X1", "X2", "X3"]
    for f in raw.rglob("*.gz"):
        f.unlink()
    with pytest.raises(RuntimeError, match="raw responses missing"):
        lake.replay("test.tiny", raw_dir=raw)


def test_a_rolling_plan_appends_newly_listed_partitions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from .test_ingest import Planned

    listed = [{"ids": "1"}]

    class Rolling(Planned):
        rolling_plan = True

        def partitions(self):  # type: ignore[no-untyped-def]
            yield from listed

    monkeypatch.setattr(lake, "LAKE", tmp_path / "lake")
    monkeypatch.setattr(lake, "WORK", tmp_path / "work")
    monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda sid: Rolling)
    assert lake.build("test.tiny", raw_dir=tmp_path / "raw")["parcel"] == 1
    listed[:] = [{"ids": "2,3"}]  # the old partition is no longer listed, a new one is
    assert lake.build("test.tiny", raw_dir=tmp_path / "raw")["parcel"] == 3
    out = tmp_path / "lake" / "test.tiny"
    assert json.loads((out / "_plan.json").read_text()) == [{"ids": "1"}, {"ids": "2,3"}]
    assert sorted(p.name for p in (out / "_parts").glob("*.json")) == ["00000.json", "00001.json"]


def test_build_refuses_when_storage_holds_days_this_copy_lacks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from equity import lake_sync

    from .test_lake_sync import FakeBucket, fuller_stored_build

    bucket = FakeBucket()
    lake_dir = fuller_stored_build(bucket, tmp_path)
    monkeypatch.setattr(lake, "LAKE", lake_dir)
    real = lake_sync.Store
    monkeypatch.setattr(lake_sync, "Store", lambda **kw: real(**{**kw, "transport": bucket,
                        "sleep": lambda s: None, "log": lambda m: None}))  # fmt: skip
    built: list[str] = []
    monkeypatch.setattr(lake, "build", lambda sid: built.append(sid) or {})
    assert lake.main(["build", "cc.recorder"]) == 3
    assert "storage holds 2 finished parts this copy lacks" in capsys.readouterr().err
    assert built == []  # nothing fetched
    # A refresh rebuilding the source whole is meant to be behind storage.
    (lake_dir / "cc.recorder" / lake_sync.UNACCEPTED).write_text("rebuild")
    assert lake.main(["build", "cc.recorder"]) == 0 and built == ["cc.recorder"]
    (lake_dir / "cc.recorder" / lake_sync.UNACCEPTED).unlink()
    assert lake.main(["build", "cc.recorder", "--no-storage-check"]) == 0
    assert built == ["cc.recorder", "cc.recorder"]


def test_build_goes_on_when_storage_cannot_be_reached(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from equity import lake_sync

    monkeypatch.setattr(lake, "LAKE", tmp_path)

    def down(*a: object, **kw: object) -> bytes:
        raise OSError("no network")

    real = lake_sync.Store
    monkeypatch.setattr(lake_sync, "Store", lambda **kw: real(**{**kw, "transport": down,
                        "sleep": lambda s: None, "log": lambda m: None}))  # fmt: skip
    assert lake.storage_ahead("cc.recorder") == []
    assert "could not ask storage" in capsys.readouterr().err
