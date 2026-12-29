"""Lake <-> object storage sync, against an in-memory fake of the storage API. Offline."""

from __future__ import annotations

import hashlib
import http.client
import json
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from equity import lake_sync
from equity.lake_sync import Store, pull_state, push


class FakeBucket:
    """The three Supabase Storage calls the sync uses: list, upload, download."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.calls: list[tuple[str, str, dict[str, str]]] = []
        self.streamed: list[str] = []  # keys whose body came as a file path, not bytes
        self.fail_next = 0

    def __call__(
        self, method: str, url: str, data: lake_sync.Body, headers: dict[str, str]
    ) -> bytes:
        self.calls.append((method, url, headers))
        if self.fail_next:
            self.fail_next -= 1
            raise OSError("connection reset")
        if "/object/list/" in url:
            req = json.loads(data or b"{}")
            prefix, off, lim = req["prefix"], req["offset"], req["limit"]
            names: dict[str, dict[str, object] | None] = {}
            for key, blob in list(self.objects.items()):  # other sources' pushes add to it
                if key.startswith(prefix):
                    rest = key[len(prefix) :]
                    head, sep, _ = rest.partition("/")
                    names[head] = (
                        None
                        if sep
                        else {"size": len(blob), "eTag": f'"{hashlib.md5(blob).hexdigest()}"'}  # noqa: S324
                    )
            rows = [{"name": n, "metadata": m} for n, m in sorted(names.items())]
            return json.dumps(rows[off : off + lim]).encode()
        if method == "DELETE":
            for k in json.loads(data or b"{}")["prefixes"]:
                self.objects.pop(k, None)
            return b"[]"
        key = url.split("/object/lake/", 1)[1]
        if method == "POST":
            assert data is not None
            if isinstance(data, Path):
                self.streamed.append(key)
                data = data.read_bytes()
            self.objects[key] = data
            return b"{}"
        return self.objects[key]


def make_store(bucket: FakeBucket, key: str | None = None) -> Store:
    return Store(base_url="https://s.test/storage/v1", key=key, transport=bucket,
                 sleep=lambda s: None, log=lambda m: None)  # fmt: skip


def lake_with(tmp_path: Path) -> Path:
    lake = tmp_path / "lake"
    done = lake / "aa.parcels"
    (done / "parcel").mkdir(parents=True)
    (done / "_parts").mkdir()
    (done / "parcel" / "00000.parquet").write_bytes(b"P0")
    (done / "_parts" / "00000.json").write_text("{}")
    (done / "_plan.json").write_text("[{}]")
    (done / "_counts.json").write_text('{"parcel": 1}')
    going = lake / "bb.parcels"
    (going / "parcel").mkdir(parents=True)
    (going / "parcel" / "00000.parquet").write_bytes(b"Q0")
    (going / "_plan.json").write_text("[{}, {}]")
    return lake


def test_push_uploads_changed_files_and_skips_unchanged(tmp_path: Path) -> None:
    bucket = FakeBucket()
    lake = lake_with(tmp_path)
    (lake / "bb.parcels" / "parcel" / "x.tmp").write_text("partial")
    first = push(make_store(bucket, key="sk"), lake)
    assert first.uploaded == 8 and first.unchanged == 0
    assert "bb.parcels/parcel/x.tmp" not in bucket.objects
    sent = bucket.calls[0][2]
    assert sent["apikey"] == "sk"  # pragma: allowlist secret
    assert sent["Authorization"] == "Bearer sk"  # pragma: allowlist secret
    again = push(make_store(bucket), lake)
    assert (again.uploaded, again.unchanged) == (0, 8)
    assert "apikey" not in bucket.calls[-1][2]  # no key: left to a proxy
    (lake / "bb.parcels" / "parcel" / "00000.parquet").write_bytes(b"Q0-changed")
    assert push(make_store(bucket), lake).uploaded == 1


def test_push_reports_files_too_big(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lake_sync, "MAX_BYTES", 2)
    bucket = FakeBucket()
    lake = lake_with(tmp_path)
    (lake / "bb.parcels" / "parcel" / "00001.parquet").write_bytes(b"too big")
    r = push(make_store(bucket), lake)
    assert "bb.parcels/parcel/00001.parquet" in r.too_big
    assert "bb.parcels/parcel/00001.parquet" not in bucket.objects


def test_prune_finished_keeps_unfinished_and_unstored_sources(tmp_path: Path) -> None:
    bucket = FakeBucket()
    lake = lake_with(tmp_path)
    r = push(make_store(bucket), lake, prune_finished=True)
    assert r.pruned == ["aa.parcels"]
    assert not list((lake / "aa.parcels").glob("*/*.parquet"))
    assert (lake / "aa.parcels" / "_offloaded").exists()
    assert "aa.parcels/_offloaded" in bucket.objects
    assert (lake / "bb.parcels" / "parcel" / "00000.parquet").exists()  # not finished


def test_prune_needs_every_part_stored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lake_sync, "MAX_BYTES", 1)  # nothing fits: nothing may be pruned
    bucket = FakeBucket()
    lake = lake_with(tmp_path)
    assert push(make_store(bucket), lake, prune_finished=True).pruned == []
    assert (lake / "aa.parcels" / "parcel" / "00000.parquet").exists()


def test_pull_state_fetches_markers_not_parquet_and_never_overwrites(tmp_path: Path) -> None:
    bucket = FakeBucket()
    push(make_store(bucket), lake_with(tmp_path / "a"))
    fresh = tmp_path / "b" / "lake"
    (fresh / "bb.parcels").mkdir(parents=True)
    (fresh / "bb.parcels" / "_plan.json").write_text("local")
    n = pull_state(make_store(bucket), fresh)
    assert n == 3  # aa: plan, counts, one marker; bb: its only state file (plan) is local
    assert (fresh / "aa.parcels" / "_parts" / "00000.json").exists()
    assert (fresh / "bb.parcels" / "_plan.json").read_text() == "local"
    assert not list(fresh.rglob("*.parquet"))


def test_a_download_cut_off_partway_is_retried() -> None:
    """MI-DETROIT's weekly match died on this: IncompleteRead is not an OSError."""
    calls = []

    def cut_off_once(method: str, url: str, data: lake_sync.Body, headers: dict[str, str]) -> bytes:
        calls.append(url)
        if len(calls) == 1:
            raise http.client.IncompleteRead(b"half", 4)
        return b"whole"

    store = Store(transport=cut_off_once, sleep=lambda s: None, log=lambda m: None)
    assert store.download("x/party/00000.parquet") == b"whole"
    assert len(calls) == 2


def test_transient_errors_are_retried(tmp_path: Path) -> None:
    bucket = FakeBucket()
    bucket.fail_next = 2
    assert push(make_store(bucket), lake_with(tmp_path)).uploaded == 8
    bucket.fail_next = 99
    with pytest.raises(OSError, match="connection reset"):
        make_store(bucket).download("aa.parcels/_plan.json")


def test_list_pages_past_a_thousand(tmp_path: Path) -> None:
    bucket = FakeBucket()
    for i in range(1500):
        bucket.objects[f"src/parcel/{i:05d}.parquet"] = b"x"
    files, dirs = make_store(bucket).list_dir("src/parcel/")
    assert len(files) == 1500 and dirs == []


def test_main_push_and_pull(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:  # type: ignore[no-untyped-def]
    bucket = FakeBucket()
    monkeypatch.setattr(lake_sync, "urllib_transport", bucket)
    monkeypatch.setattr(lake_sync.Store, "__init__.__defaults__", None, raising=False)
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "sk")
    real_init = Store.__init__

    def init(self, *a, **kw) -> None:  # type: ignore[no-untyped-def]
        kw.setdefault("transport", bucket)
        real_init(self, *a, **kw)

    monkeypatch.setattr(Store, "__init__", init)
    lake = lake_with(tmp_path)
    assert lake_sync.main(["--lake", str(lake), "push"]) == 0
    assert "uploaded 8" in capsys.readouterr().out
    assert lake_sync.main(["--lake", str(tmp_path / "fresh"), "pull-state"]) == 0
    assert "pulled 4 state files" in capsys.readouterr().out


def test_only_limits_push_and_pull_to_the_named_sources(tmp_path: Path) -> None:
    """Parallel loaders each push and pull only their own sources, so one loader's stale copy
    of another source's state can never overwrite the other loader's progress."""
    bucket = FakeBucket()
    lake = lake_with(tmp_path / "a")
    r = push(make_store(bucket), lake, only=frozenset({"bb.parcels"}))
    assert r.uploaded == 3  # bb: parquet, plan, state bundle
    assert all(k.startswith("bb.parcels/") for k in bucket.objects)
    push(make_store(bucket), lake)
    fresh = tmp_path / "b" / "lake"
    assert pull_state(make_store(bucket), fresh, only=frozenset({"aa.parcels"})) == 3
    assert not (fresh / "bb.parcels").exists()


def test_sources_pushed_together_share_no_listing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sources are pushed side by side. Each reads through its own listing of storage: reading
    one that another source is adding to stops the push ("dictionary changed size")."""
    both_listed = threading.Barrier(2, timeout=30)
    seen: dict[str, set[str]] = {}

    def run(self: lake_sync._SourcePush) -> None:
        self.remote[self.src / "parcel"] = {}
        both_listed.wait()
        seen[self.src.name] = {folder.parent.name for folder in self.remote}

    monkeypatch.setattr(lake_sync._SourcePush, "run", run)
    push(make_store(FakeBucket()), lake_with(tmp_path))
    assert seen == {"aa.parcels": {"aa.parcels"}, "bb.parcels": {"bb.parcels"}}


def test_pull_parts_downloads_missing_parquet_only(tmp_path: Path) -> None:
    from equity.lake_sync import pull_parts

    bucket = FakeBucket()
    push(make_store(bucket), lake_with(tmp_path / "a"))
    fresh = tmp_path / "b" / "lake"
    assert pull_parts(make_store(bucket), fresh, ["bb.parcels"]) == 1
    assert (fresh / "bb.parcels" / "parcel" / "00000.parquet").read_bytes() == b"Q0"
    assert pull_parts(make_store(bucket), fresh, ["bb.parcels"]) == 0  # already there
    assert pull_parts(make_store(bucket), fresh, ["aa.parcels"], tables=["address"]) == 0
    # A finished source brings its _counts.json, so a match run sees it as complete; an
    # unfinished one (bb) does not.
    assert (fresh / "aa.parcels" / "_counts.json").read_text() == '{"parcel": 1}'
    assert not (fresh / "bb.parcels" / "_counts.json").exists()


def test_a_part_too_big_to_store_is_not_synced_as_finished(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lake_sync, "MAX_BYTES", 4)
    bucket = FakeBucket()
    lake = lake_with(tmp_path)
    src = lake / "aa.parcels"
    (src / "_parts" / "00001.json").write_text("{}")
    (src / "parcel" / "00001_2.parquet").write_bytes(b"far too big")
    push(make_store(bucket), lake)
    bundle = json.loads((src / "_state.json").read_text())  # (itself too big to upload here)
    assert "_parts/00000.json" in bundle and "_parts/00001.json" not in bundle


def test_push_dir_uploads_a_folder_under_a_checked_prefix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from equity.lake_sync import push_dir

    out = tmp_path / "derived" / "tx-travis"
    (out / "sub").mkdir(parents=True)
    (out / "summary.json").write_text("{}")
    (out / "sub" / "matches.parquet").write_bytes(b"M")
    bucket = FakeBucket()
    assert push_dir(make_store(bucket), out, "derived/tx-travis") == 2
    assert bucket.objects == {"derived/tx-travis/summary.json": b"{}",
                              "derived/tx-travis/sub/matches.parquet": b"M"}  # fmt: skip
    for bad in ("../x", "derived/../aa", "Derived/x", "/derived", ""):
        with pytest.raises(ValueError, match="prefix"):
            push_dir(make_store(bucket), out, bad)
    # A file over the storage limit is reported, not sent (storage answers 400 to it).
    monkeypatch.setattr("equity.lake_sync.MAX_BYTES", 5)
    (out / "sub" / "snapshot.parquet").write_bytes(b"far too big")
    big: list[str] = []
    assert push_dir(make_store(FakeBucket()), out, "derived/tx-travis", big) == 2
    assert big == ["derived/tx-travis/sub/snapshot.parquet"]
    real_init = Store.__init__

    def init(self, *a, **kw) -> None:  # type: ignore[no-untyped-def]
        kw.setdefault("transport", bucket)
        real_init(self, *a, **kw)

    monkeypatch.setattr(Store, "__init__", init)
    assert lake_sync.main(["push-dir", str(out), "derived/again"]) == 0
    assert "uploaded 2 files" in capsys.readouterr().out


def test_mirror_deletes_stored_parts_a_rebuild_did_not_make(tmp_path: Path) -> None:
    bucket = FakeBucket()
    lake = lake_with(tmp_path)
    done = lake / "aa.parcels"
    (done / "parcel" / "00001.parquet").write_bytes(b"P1")
    push(make_store(bucket), lake)
    (done / "parcel" / "00001.parquet").unlink()  # the rebuild made one part, not two
    with pytest.raises(ValueError, match="needs `only`"):
        push(make_store(bucket), lake, mirror=True)
    only = frozenset({"aa.parcels", "bb.parcels"})
    report = push(make_store(bucket), lake, only=only, mirror=True)
    assert report.deleted == ["aa.parcels/parcel/00001.parquet"]
    assert "aa.parcels/parcel/00000.parquet" in bucket.objects
    assert "bb.parcels/parcel/00000.parquet" in bucket.objects  # unfinished: never mirrored
    (done / "parcel" / "00000.parquet").unlink()
    (done / "_offloaded").write_text("x")  # offloaded: the local copy is not the full build
    assert push(make_store(bucket), lake, only=only, mirror=True).deleted == []
    assert "aa.parcels/parcel/00000.parquet" in bucket.objects


def test_state_bundle_carries_the_last_refresh(tmp_path: Path) -> None:
    bucket = FakeBucket()
    lake = lake_with(tmp_path / "a")
    (lake / "aa.parcels" / "_refreshed.json").write_text('{"at": "2026-11-23T00:00:00+00:00"}')
    push(make_store(bucket), lake)
    fresh = tmp_path / "b" / "lake"
    pull_state(make_store(bucket), fresh)
    assert (fresh / "aa.parcels" / "_refreshed.json").exists()


def test_state_bundle_carries_the_change_markers(tmp_path: Path) -> None:
    """equity.change_gate compares a due source with its last build's edit markers, so the
    markers travel with the state to the next machine."""
    bucket = FakeBucket()
    lake = lake_with(tmp_path / "a")
    (lake / "aa.parcels" / "_change_marker.json").write_text('{"markers": {"u": "1"}}')
    push(make_store(bucket), lake)
    fresh = tmp_path / "b" / "lake"
    pull_state(make_store(bucket), fresh)
    assert (fresh / "aa.parcels" / "_change_marker.json").read_text() == '{"markers": {"u": "1"}}'


def test_pull_snapshots_downloads_daily_counts_and_listing_copies(tmp_path: Path) -> None:
    from equity.lake_sync import pull_snapshots

    bucket = FakeBucket()
    lake = lake_with(tmp_path / "a")
    snaps = lake / "aa.parcels" / "_snapshots"
    (snaps / "2026-11-22").mkdir(parents=True)
    (snaps / "2026-11-22.json").write_text("{}")
    (snaps / "2026-11-22" / "instrument.parquet").write_bytes(b"I")
    push(make_store(bucket), lake)
    fresh = tmp_path / "b" / "lake"
    assert pull_snapshots(make_store(bucket), fresh, ["aa.parcels", "bb.parcels"]) == 2
    got = fresh / "aa.parcels" / "_snapshots" / "2026-11-22" / "instrument.parquet"
    assert got.read_bytes() == b"I"
    assert pull_snapshots(make_store(bucket), fresh, ["aa.parcels"]) == 0


def test_storage_limit_is_the_5_gb_standard_upload_cap() -> None:
    """The bucket inherits the project's 5 GB (5,368,709,120 byte) global limit, the most a
    standard upload takes; push keeps a margin below it."""
    assert lake_sync.MAX_BYTES == 4_900_000_000 < 5_368_709_120


def test_push_streams_files_from_disk_instead_of_reading_them_whole(tmp_path: Path) -> None:
    bucket = FakeBucket()
    lake = lake_with(tmp_path)
    push(make_store(bucket), lake)
    assert "aa.parcels/parcel/00000.parquet" in bucket.streamed
    assert set(bucket.streamed) == set(bucket.objects) - {"aa.parcels/_offloaded"}


def test_streamed_upload_is_resent_whole_after_a_failure(tmp_path: Path) -> None:
    bucket = FakeBucket()
    bucket.fail_next = 1
    big = tmp_path / "big.parquet"
    big.write_bytes(b"x" * 10_000)
    make_store(bucket).upload("src/t/big.parquet", big)
    assert bucket.objects["src/t/big.parquet"] == b"x" * 10_000


def test_urllib_transport_streams_a_path_with_its_length(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {}

    class Resp:
        def __enter__(self) -> Resp:
            return self

        def __exit__(self, *a: object) -> None:
            return None

        def read(self) -> bytes:
            return b"{}"

    def urlopen(req, timeout: int, context: object) -> Resp:  # type: ignore[no-untyped-def]
        if req.data is not None:
            seen["length"] = req.get_header("Content-length")
            seen["body"] = req.data.read()  # a file object, read here as http.client would
        return Resp()

    monkeypatch.setattr(lake_sync.urllib.request, "urlopen", urlopen)
    f = tmp_path / "part.parquet"
    f.write_bytes(b"PARQUET-BYTES")
    assert lake_sync.urllib_transport("POST", "https://s.test/o", f, {"x-upsert": "true"}) == b"{}"
    assert seen == {"length": "13", "body": b"PARQUET-BYTES"}
    assert lake_sync.urllib_transport("GET", "https://s.test/o", None, {}) == b"{}"


def test_push_replaces_a_file_whose_content_changed_at_the_same_size(tmp_path: Path) -> None:
    """A new refresh date is as long as the old one: size alone left the old state stored."""
    bucket = FakeBucket()
    lake = lake_with(tmp_path)
    state = lake / "aa.parcels" / "_refreshed.json"
    state.write_text('{"at": "2026-12-13T00:00:00+00:00"}')
    push(make_store(bucket), lake)
    state.write_text('{"at": "2026-12-15T00:00:00+00:00"}')
    assert push(make_store(bucket), lake).uploaded == 2  # the file and the state bundle
    assert b"12-15" in bucket.objects["aa.parcels/_refreshed.json"]
    assert b"12-15" in bucket.objects["aa.parcels/_state.json"]


def test_an_etag_that_is_not_an_md5_falls_back_to_size(tmp_path: Path) -> None:
    f = tmp_path / "x"
    f.write_bytes(b"abc")
    assert lake_sync._same(f, 3, (3, None)) and not lake_sync._same(f, 3, (4, None))
    assert not lake_sync._same(f, 3, None) and not lake_sync._same(f, 3, (3, "0" * 32))


def test_an_interrupted_push_never_calls_a_part_finished_before_its_data(tmp_path: Path) -> None:
    lake = lake_with(tmp_path)
    known = lake / "aa.parcels" / "_known"
    known.mkdir()
    (known / "_meta.json").write_text("{}")
    (known / "parcel.parquet").write_bytes(b"K")
    bucket = FakeBucket()
    push(make_store(bucket), lake, only=frozenset({"aa.parcels"}))
    order = list(bucket.objects)
    data, state = order.index("aa.parcels/parcel/00000.parquet"), order.index(
        "aa.parcels/_state.json")  # fmt: skip
    keys = order.index("aa.parcels/_known/parcel.parquet")
    assert data < state < keys < order.index("aa.parcels/_known/_meta.json")


def test_mirror_never_touches_a_source_whose_parts_were_pulled(tmp_path: Path) -> None:
    """A pull stopped half way leaves some parts missing locally; storage must keep them."""
    bucket = FakeBucket()
    done = lake_with(tmp_path / "a")
    (done / "aa.parcels" / "parcel" / "00001.parquet").write_bytes(b"P1")
    push(make_store(bucket), done)
    before = dict(bucket.objects)
    fresh = tmp_path / "b"
    pull_state(make_store(bucket), fresh)
    lake_sync.pull_parts(make_store(bucket), fresh, ["aa.parcels"])
    (fresh / "aa.parcels" / "parcel" / "00001.parquet").unlink()
    r = push(make_store(bucket), fresh, only=frozenset({"aa.parcels"}), mirror=True)
    assert r.deleted == [] and bucket.objects == before  # and the local marker is not stored


def fuller_stored_build(bucket: FakeBucket, tmp_path: Path) -> Path:
    """Storage holds days 0-2 of cc.recorder from another machine; this copy has only day 0,
    fetched again: the six sources overwritten on 2026-12-25."""
    for i in range(3):
        bucket.objects[f"cc.recorder/instrument/{i:05d}.parquet"] = b"FULL" + bytes([i])
        bucket.objects[f"cc.recorder/_parts/{i:05d}.json"] = b'{"counts": {"instrument": 1}}'
    bucket.objects["cc.recorder/_plan.json"] = b"[{}, {}, {}]"
    src = tmp_path / "lake" / "cc.recorder"
    (src / "instrument").mkdir(parents=True)
    (src / "_parts").mkdir()
    (src / "instrument" / "00000.parquet").write_bytes(b"REFETCHED")
    (src / "_parts" / "00000.json").write_text('{"counts": {"instrument": 1}}')
    (src / "_plan.json").write_text("[{}, {}, {}]")
    return tmp_path / "lake"


def test_a_partial_copy_is_never_pushed_over_a_fuller_stored_build(tmp_path: Path) -> None:
    bucket = FakeBucket()
    lake = fuller_stored_build(bucket, tmp_path)
    before = dict(bucket.objects)
    r = push(make_store(bucket), lake)
    assert r.behind == {"cc.recorder": ["00001.json", "00002.json"]}
    assert r.uploaded == 0
    assert bucket.objects == before  # not the data, not the markers, not the state bundle


def test_after_pull_state_the_copy_is_no_longer_behind(tmp_path: Path) -> None:
    bucket = FakeBucket()
    lake = fuller_stored_build(bucket, tmp_path)
    store = make_store(bucket)
    assert lake_sync.stored_ahead(store, lake / "cc.recorder") == ["00001.json", "00002.json"]
    push(store, lake)  # behind: stores nothing, not even a bundle to pull
    bucket.objects["cc.recorder/_state.json"] = json.dumps({
        f"_parts/{i:05d}.json": '{"counts": {"instrument": 1}}' for i in range(3)
    }).encode()  # fmt: skip
    pull_state(store, lake, frozenset({"cc.recorder"}))
    assert lake_sync.stored_ahead(store, lake / "cc.recorder") == []
    r = push(store, lake)
    assert r.behind == {}
    assert bucket.objects["cc.recorder/instrument/00001.parquet"] == b"FULL\x01"  # untouched


def test_a_mirror_push_of_a_whole_rebuild_is_not_held_back(tmp_path: Path) -> None:
    bucket = FakeBucket()
    lake = fuller_stored_build(bucket, tmp_path)
    (lake / "cc.recorder" / "_plan.json").write_text("[{}]")  # the new plan: one day
    (lake / "cc.recorder" / "_counts.json").write_text('{"instrument": 1}')
    r = push(make_store(bucket), lake, only=frozenset({"cc.recorder"}), mirror=True)
    assert r.behind == {}
    assert bucket.objects["cc.recorder/instrument/00000.parquet"] == b"REFETCHED"


def test_main_push_exits_3_and_says_how_to_catch_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    bucket = FakeBucket()
    lake = fuller_stored_build(bucket, tmp_path)
    real = lake_sync.Store
    monkeypatch.setattr(lake_sync, "Store", lambda **kw: real(**{**kw, "transport": bucket,
                        "sleep": lambda s: None, "log": lambda m: None}))  # fmt: skip
    assert lake_sync.main(["--lake", str(lake), "push"]) == 3
    out = capsys.readouterr().out
    assert "not pushed: storage holds 2 finished parts of cc.recorder" in out
    assert "pull-state --only cc.recorder" in out


def test_the_matcher_loads_where_there_is_no_fcntl() -> None:
    """Windows has no fcntl, and the matcher imports lake_sync."""
    code = "import sys; sys.modules['fcntl'] = None; import equity.matching.decisions"
    subprocess.run([sys.executable, "-c", code], check=True)  # noqa: S603 - our own code
