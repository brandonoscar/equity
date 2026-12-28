"""The second copy of the lake, on a made-up source: nothing here touches real storage."""

from __future__ import annotations

import contextlib
import io
import json
import urllib.error
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from equity import backup, lake_sync
from equity.backup import BackupError, FolderVault, S3Vault
from equity.lake_sync import Store
from tests.test_lake_sync import FakeBucket

SRC = "xx.made_up.liens"
DAY = datetime(2026, 1, 10, 6, tzinfo=UTC)


class Lake(FakeBucket):
    def __init__(self) -> None:
        super().__init__()
        self.sent: list[int] = []

    def __call__(
        self, method: str, url: str, data: lake_sync.Body, headers: dict[str, str]
    ) -> bytes:
        if method == "GET" and url.split("/object/lake/", 1)[1] not in self.objects:
            raise urllib.error.HTTPError(url, 400, "not found", {}, io.BytesIO())  # type: ignore[arg-type]
        got = super().__call__(method, url, data, headers)
        self.sent.append(len(got))
        return got


@pytest.fixture
def lake() -> Lake:
    b = Lake()
    b.objects = {
        f"{SRC}/instrument/00000.parquet": b"PAR1 one", f"{SRC}/party/00000.parquet": b"PAR1 two",
        f"{SRC}/_snapshots/2026/a.json": b"{}", f"{SRC}/_state.json": b'{"a": 1}',
        "_search_index/x.parquet": b"rebuildable",
    }  # fmt: skip
    return b


def store(b: FakeBucket) -> Store:
    return Store(transport=b, sleep=lambda _: None, retries=0, log=lambda _: None)


def files(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes()
            for p in folder.rglob("*") if p.is_file()}  # fmt: skip


def of(b: FakeBucket) -> dict[str, bytes]:
    return {k.removeprefix(SRC + "/"): v for k, v in b.objects.items() if k.startswith(SRC)}


def test_a_deleted_source_comes_back_byte_for_byte(lake: Lake, tmp_path: Path) -> None:
    vault, want = FolderVault(tmp_path / "v"), of(lake)
    r = backup.run(store(lake), vault, DAY)
    assert (r.saved, r.copied, r.failed) == ([SRC], 4, {})  # the search index is left out
    assert all(m in ("GET", "POST") and ("/object/list/" in u or m == "GET")
               for m, u, _ in lake.calls)  # the lake is only read  # fmt: skip
    lake.objects = {"other/x": b"1"}
    r = backup.run(store(lake), vault, DAY + timedelta(days=90))
    assert r.vanished == [SRC]
    assert backup.prunable(vault, SRC, DAY + timedelta(days=900)) == []  # never the last copy
    backup.restore(vault, SRC, tmp_path / "back")
    assert files(tmp_path / "back") == want


def test_each_day_is_restored_as_it_was(lake: Lake, tmp_path: Path) -> None:
    vault, first = FolderVault(tmp_path / "v"), of(lake)
    backup.run(store(lake), vault, DAY)
    lake.objects[f"{SRC}/instrument/00000.parquet"] = b"PAR1 ONE"  # replaced, same size
    del lake.objects[f"{SRC}/party/00000.parquet"]
    second = of(lake)
    r = backup.run(store(lake), vault, DAY + timedelta(days=2))
    assert r.copied == 1 and r.lost_files == {SRC: 1}
    r = backup.run(store(lake), vault, DAY + timedelta(days=3))
    assert (r.unchanged, r.copied, r.saved) == ([SRC], 0, [])
    for on, want in ((10, first), (11, first), (12, second), (20, second)):
        backup.restore(vault, SRC, tmp_path / str(on), date(2026, 1, on))
        assert files(tmp_path / str(on)) == want
    with pytest.raises(BackupError, match="no copy from 2026-01-09"):
        backup.restore(vault, SRC, tmp_path / "early", date(2026, 1, 9))


def test_replaced_versions_are_kept_thirty_days(lake: Lake, tmp_path: Path) -> None:
    vault = FolderVault(tmp_path / "v")
    backup.run(store(lake), vault, DAY)
    lake.objects[f"{SRC}/party/00000.parquet"] = b"PAR1 changed"
    changed = DAY + timedelta(days=5)
    backup.run(store(lake), vault, changed)
    assert backup.prunable(vault, SRC, changed + timedelta(days=30)) == []
    gone = backup.prunable(vault, SRC, changed + timedelta(days=30, seconds=1))
    assert len(gone) == 2 and "/manifests/" in gone[0] and "/objects/" in gone[1]
    vault.delete(gone)
    assert backup.verify(vault, [SRC], read=True) == {}
    backup.restore(vault, SRC, tmp_path / "back")
    assert files(tmp_path / "back") == of(lake)


def test_damage_is_found_and_never_restored(lake: Lake, tmp_path: Path) -> None:
    vault = FolderVault(tmp_path / "v")
    backup.run(store(lake), vault, DAY)
    obj = next(p for p in (tmp_path / "v").rglob("objects/*") if p.read_bytes() == b"PAR1 two")
    obj.write_bytes(b"PAR1 tWo")
    assert backup.verify(vault, [SRC]) == {SRC: ["party/00000.parquet: missing or damaged"]}
    with pytest.raises(BackupError, match="damaged"):
        backup.restore(vault, SRC, tmp_path / "back")
    assert not (tmp_path / "back").exists()
    # The next run copies it again, though the lake did not change.
    backup.run(store(lake), vault, DAY + timedelta(days=1))
    assert backup.verify(vault, [SRC], read=True) == {}
    stamp = backup.stamps(vault, SRC)[0]
    path = tmp_path / "v" / SRC / "manifests" / f"{stamp}.json"
    path.write_text(path.read_text().replace("party", "partx"))
    assert "digest differs" in backup.verify(vault, [SRC])[SRC][0]
    with pytest.raises(BackupError, match="digest differs"):
        backup.prunable(vault, SRC, DAY + timedelta(days=90))


def test_a_source_that_changes_while_read_is_saved_whole_or_not_at_all(
    lake: Lake, tmp_path: Path
) -> None:
    vault, changes = FolderVault(tmp_path / "v"), [b"PAR1 three", b"PAR1 four"]
    plain = lake.__call__

    def busy(method: str, url: str, data: lake_sync.Body, headers: dict[str, str]) -> bytes:
        got = plain(method, url, data, headers)
        if method == "GET" and url.endswith("party/00000.parquet") and changes:
            lake.objects[f"{SRC}/party/00000.parquet"] = changes.pop(0)
        return got

    s = Store(transport=busy, sleep=lambda _: None, retries=0, log=lambda _: None)
    assert backup.run(s, vault, DAY).saved == [SRC]
    backup.restore(vault, SRC, tmp_path / "back")
    assert files(tmp_path / "back") == of(lake)
    changes += [b"a", b"bb", b"ccc", b"dddd"]
    lake.objects[f"{SRC}/party/00000.parquet"] = b"new"
    r = backup.run(s, vault, DAY + timedelta(days=1), log=lambda _: None)
    assert "kept changing" in r.failed[SRC] and len(backup.stamps(vault, SRC)) == 1


def test_a_file_deleted_while_read_is_listed_again(lake: Lake, tmp_path: Path) -> None:
    vault = FolderVault(tmp_path / "v")
    plain = lake.__call__

    def busy(method: str, url: str, data: lake_sync.Body, headers: dict[str, str]) -> bytes:
        if method == "GET" and url.endswith("party/00000.parquet"):
            lake.objects.pop(f"{SRC}/party/00000.parquet", None)
        return plain(method, url, data, headers)

    s = Store(transport=busy, sleep=lambda _: None, retries=0, log=lambda _: None)
    assert backup.run(s, vault, DAY).saved == [SRC]
    backup.restore(vault, SRC, tmp_path / "back")
    assert files(tmp_path / "back") == of(lake)


def test_one_failure_does_not_stop_the_others(lake: Lake, tmp_path: Path) -> None:
    vault = FolderVault(tmp_path / "v")
    lake.objects["aa.made_up.liens/party/0.parquet"] = b"x"
    plain = lake.__call__

    def broken(method: str, url: str, data: lake_sync.Body, headers: dict[str, str]) -> bytes:
        if method == "GET" and "/aa." in url:
            raise OSError("reset")
        return plain(method, url, data, headers)

    s = Store(transport=broken, sleep=lambda _: None, retries=0, log=lambda _: None)
    r = backup.run(s, vault, DAY, log=lambda _: None)
    assert list(r.failed) == ["aa.made_up.liens"] and r.saved == [SRC]
    with pytest.raises(BackupError, match="not in the lake: nope"):
        backup.run(s, vault, DAY, only=["nope"])
    with pytest.raises(BackupError, match="lists no sources"):
        backup.run(store(Lake()), vault, DAY)


def test_restore_refuses_a_full_folder_and_a_path_outside_it(tmp_path: Path) -> None:
    vault = FolderVault(tmp_path / "v")
    (tmp_path / "full").mkdir()
    (tmp_path / "full" / "x").write_text("mine")
    with pytest.raises(BackupError, match="not empty"):
        backup.restore(vault, SRC, tmp_path / "full")
    with pytest.raises(BackupError, match="bad source name"):
        backup.restore(vault, "../up", tmp_path / "n")
    sha, stamp = backup._sha256(b"x"), "2026-01-10T060000Z"
    vault.put(f"{SRC}/objects/{sha}", b"x")
    bad = backup.Manifest(SRC, stamp, (backup.Entry("../../evil", 1, backup._md5(b"x"), sha, ""),))
    vault.put(f"{SRC}/manifests/{stamp}.json", bad.dump())
    with pytest.raises(BackupError, match="outside"):
        backup.restore(vault, SRC, tmp_path / "n")
    assert not (tmp_path / "evil").exists()


def test_the_signature_is_the_one_amazon_publishes() -> None:
    # "GET Object" in Amazon's Signature Version 4 examples, with its made-up key.
    got = backup.sign("GET", "https://examplebucket.s3.amazonaws.com/test.txt",
                      {"Range": "bytes=0-9"}, backup._sha256(b""),
                      datetime(2013, 5, 24, tzinfo=UTC),
                      "AKIAIOSFODNN7" + "EXAMPLE", "wJalrXUtnFEMI/K7MDENG" + "/bPxRfiCYEXAMPLEKEY",
                      "us-east-1")  # fmt: skip
    assert got["authorization"].endswith(
        "Signature=f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41"
    )


class FakeS3:
    """ListObjectsV2 (two keys a page), GET, PUT and DELETE."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.fail: list[Exception] = []

    def __call__(
        self, method: str, url: str, data: lake_sync.Body, headers: dict[str, str]
    ) -> bytes:
        if self.fail:
            raise self.fail.pop(0)
        assert headers["authorization"].startswith("AWS4-HMAC-SHA256") and "host" not in headers
        u = urllib.parse.urlsplit(url)
        key = urllib.parse.unquote(u.path).removeprefix("/copy").removeprefix("/")
        if key:
            if method == "PUT":
                assert isinstance(data, bytes)
                assert headers["x-amz-content-sha256"] == backup._sha256(data)
                self.objects[key] = data
                return b""
            return self.objects.pop(key) if method == "DELETE" else self.objects[key]
        q = dict(urllib.parse.parse_qsl(u.query))
        at = int(q.get("continuation-token", 0))
        keys = sorted(k for k in self.objects if k.startswith(q.get("prefix", "")))
        if "delimiter" in q:
            tops = sorted({k.split("/")[0] for k in keys})
            rows = [f"<CommonPrefixes><Prefix>{t}/</Prefix></CommonPrefixes>" for t in tops]
        else:
            rows = [f"<Contents><Key>{k}</Key><Size>{len(self.objects[k])}</Size>"
                    f"<ETag>&quot;{backup._md5(self.objects[k])}&quot;</ETag></Contents>"
                    for k in keys]  # fmt: skip
        more = at + 2 < len(rows)
        tail = f"<NextContinuationToken>{at + 2}</NextContinuationToken>" if more else ""
        return (f'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
                f"<IsTruncated>{str(more).lower()}</IsTruncated>{''.join(rows[at : at + 2])}{tail}"
                f"</ListBucketResult>").encode()  # fmt: skip


def test_an_s3_vault_holds_the_same_copy(lake: Lake, tmp_path: Path) -> None:
    s3 = FakeS3()
    vault = S3Vault("https://made-up.example", "copy", "id", "secret", transport=s3,
                    sleep=lambda _: None, log=lambda _: None)  # fmt: skip
    s3.fail = [OSError("reset"), urllib.error.HTTPError("u", 503, "slow", {}, io.BytesIO())]  # type: ignore[arg-type]
    assert backup.run(store(lake), vault, DAY).saved == [SRC]
    assert backup.vault_sources(vault) == [SRC] and backup.verify(vault, [SRC], read=True) == {}
    backup.restore(vault, SRC, tmp_path / "back")
    assert files(tmp_path / "back") == of(lake)
    lake.objects[f"{SRC}/_state.json"] = b"{}  "
    backup.run(store(lake), vault, DAY + timedelta(days=1))
    vault.delete(backup.prunable(vault, SRC, DAY + timedelta(days=60)))
    assert len(vault.files(f"{SRC}/")) == 5  # four objects and one manifest
    s3.fail = [urllib.error.HTTPError("u", 403, "no", {}, io.BytesIO())]  # type: ignore[arg-type]
    with pytest.raises(urllib.error.HTTPError):
        vault.folders()


def test_the_command_line(
    lake: Lake, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(backup, "Store", lambda **_: store(lake))
    v = str(tmp_path / "v")
    assert backup.main(["plan"]) == 0
    assert json.loads(capsys.readouterr().out)["to_copy"] == 4
    assert backup.main(["run", "--vault", v]) == 0
    assert backup.main(["plan", "--vault", v]) == 0
    assert '"to_copy": 0' in capsys.readouterr().out
    assert backup.main(["verify", "--vault", v, "--read"]) == 0
    to = str(tmp_path / "back")
    assert backup.main(["restore", "--vault", v, "--source", SRC, "--to", to]) == 0
    assert files(Path(to)) == of(lake)
    assert backup.main(["prune", "--vault", v]) == 0
    assert "would delete 0" in capsys.readouterr().out
    assert backup.main(["verify", "--vault", v, "--only", "none.such"]) == 1
    monkeypatch.delenv("BACKUP_S3_SECRET", raising=False)
    assert backup.main(["verify", "--vault", "s3://copy"]) == 1
    assert "BACKUP_S3_SECRET" in capsys.readouterr().err


def test_a_file_sent_in_pieces_is_not_read_again(lake: Lake, tmp_path: Path) -> None:
    """Its eTag is no md5 ('...-3'), but it changes with the content."""
    plain = lake.__call__
    tag = ["0123-3"]

    def pieces(method: str, url: str, data: lake_sync.Body, headers: dict[str, str]) -> bytes:
        got = plain(method, url, data, headers)
        md5 = backup._md5(lake.objects[f"{SRC}/party/00000.parquet"])
        return got.replace(md5.encode(), tag[0].encode()) if "/object/list/" in url else got

    s = Store(transport=pieces, sleep=lambda _: None, retries=0, log=lambda _: None)
    vault = FolderVault(tmp_path / "v")
    assert backup.run(s, vault, DAY).saved == [SRC]
    lake.calls.clear()
    assert backup.run(s, vault, DAY + timedelta(days=1)).unchanged == [SRC]
    assert not [u for m, u, _ in lake.calls if m == "GET"]
    lake.objects[f"{SRC}/party/00000.parquet"], tag[0] = b"PAR1 TWO", "4567-3"
    assert backup.run(s, vault, DAY + timedelta(days=2)).copied == 1
    tag[0] = ""  # no eTag at all: read each time, and found the same
    assert backup.run(s, vault, DAY + timedelta(days=3)).unchanged == [SRC]
    assert [u for m, u, _ in lake.calls if m == "GET"]


def billed(lake: Lake) -> int:
    """What the bucket sent, by its own count: every file and listing it answered with."""
    return sum(lake.sent)


@pytest.fixture
def small(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, n in {"BLOCK": 50, "OVERHEAD": 0, "LISTING": 600, "UNKNOWN": 600}.items():
        monkeypatch.setattr(backup, name, n)


@pytest.mark.usefixtures("small")
def test_all_runs_together_stay_under_one_limit(lake: Lake, tmp_path: Path) -> None:
    vault, limit = FolderVault(tmp_path / "v"), 4_000
    lake.objects = {f"xx.county{n}.liens/a.bin": bytes([n]) * 300 for n in range(12)}
    for day in range(12):  # started again and again, each on a new machine
        with contextlib.suppress(BackupError):
            backup.run(store(lake), vault, DAY + timedelta(days=day), limit=limit)
        assert billed(lake) <= limit
    assert billed(lake) > limit / 2  # it did copy until then
    lake.sent.clear()
    with pytest.raises(BackupError, match="all runs together"):
        backup.run(store(lake), vault, DAY + timedelta(days=99), limit=limit)
    assert billed(lake) == 0  # nothing is read once the limit is reached
    assert backup.vault_sources(vault) == [s for s in vault.folders() if s != "_reads"]


@pytest.mark.usefixtures("small")
def test_four_runs_at_once_stay_under_one_limit(lake: Lake, tmp_path: Path) -> None:
    vault, limit = FolderVault(tmp_path / "v"), 9_000
    lake.objects = {f"xx.county{n}.liens/{k}.bin": bytes([n, k]) * 100
                    for n in range(12) for k in range(4)}  # fmt: skip

    def shard(k: int) -> None:
        with contextlib.suppress(BackupError):
            backup.run(store(lake), vault, DAY, shard=(k, 4), limit=limit, log=lambda _: None)

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(shard, (1, 2, 3, 4)))
    assert 0 < billed(lake) <= limit


@pytest.mark.usefixtures("small")
def test_failed_tries_and_dead_runs_count(lake: Lake, tmp_path: Path) -> None:
    vault = FolderVault(tmp_path / "v")
    meter = backup.Meter(lake, vault, limit=1_000)
    meter.sizes = {f"lake/{SRC}/_state.json": 8}
    url = f"https://s.test/object/lake/{SRC}/_state.json"
    lake.fail_next = 1
    with pytest.raises(OSError, match="reset"):
        meter("GET", url, None, {})
    assert meter.used == 8  # it may have been sent before the connection broke
    assert len(meter("GET", url, None, {})) == 8 and meter.used == 16
    with pytest.raises(urllib.error.HTTPError):
        meter("GET", url + "x", None, {})
    assert meter.used == 16  # an answer without a file
    # The machine dies here: no close(). What it set aside stays counted.
    assert backup.Meter(lake, vault).total() == meter.held >= 16


@pytest.mark.usefixtures("small")
def test_a_count_that_cannot_be_read_stops_the_run(lake: Lake, tmp_path: Path) -> None:
    vault = FolderVault(tmp_path / "v")
    for text in (b"", b"[]", b'{"bytes": -5}', b'{"bytes": "9"}'):
        vault.put("_reads/x.json", text)
        with pytest.raises(BackupError, match="count of bytes read"):
            backup.run(store(lake), vault, DAY)
    assert billed(lake) == 0


@pytest.mark.usefixtures("small")
def test_a_run_stops_at_its_own_limit_and_goes_on_without_reading_twice(
    lake: Lake, tmp_path: Path
) -> None:
    vault = FolderVault(tmp_path / "v")
    lake.objects = {f"{SRC}/{n}.bin": bytes([n]) * 300 for n in range(9)}
    lake.objects[f"{SRC}/twin.bin"] = bytes([3]) * 300  # the same bytes as another file
    r = backup.run(store(lake), vault, DAY, max_bytes=2_600, log=lambda _: None)
    assert r.left == [SRC] and r.saved == [] and billed(lake) <= 2_600
    first = [u for m, u, _ in lake.calls if m == "GET"]
    lake.calls.clear()
    r = backup.run(store(lake), vault, DAY)
    assert r.saved == [SRC] and r.left == [] and r.all_read_bytes > r.read_bytes
    both = first + [u for m, u, _ in lake.calls if m == "GET"]
    assert first and len(both) == len(set(both)) == 9
    backup.restore(vault, SRC, tmp_path / "back")
    assert files(tmp_path / "back") == of(lake)


def test_shards_share_every_source_once(lake: Lake, tmp_path: Path) -> None:
    vault = FolderVault(tmp_path / "v")
    names = {f"xx.county{n}.liens" for n in range(20)} | {SRC}
    lake.objects |= {f"{n}/a.parquet": n.encode() for n in names}
    saved = [backup.run(store(lake), vault, DAY, shard=(k, 4)).saved for k in (1, 2, 3, 4)]
    assert all(saved) and sorted(s for part in saved for s in part) == sorted(names)
    with pytest.raises(ValueError, match="5/4"):
        backup._shard("5/4")


def test_the_region_is_read_from_the_endpoint() -> None:
    assert backup.region_of("https://s3.us-west-004.backblazeb2.com") == "us-west-004"
    assert backup.region_of("https://abc.r2.cloudflarestorage.com") == "auto"
