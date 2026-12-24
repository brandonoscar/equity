"""A refresh whose source stopped sending a field never replaces the stored build. Offline.

Both named cases run the source's own adapter, from its recorded sample, through a real build.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import health_history, lake, refresh
from equity.adapters.base import Adapter, Fetched, FetchRequest
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json
from equity.lake_sync import pull_state, push
from equity.quality import fill, footers

from .test_lake_sync import FakeBucket, make_store

FIXTURES = Path(__file__).parent / "fixtures" / "adapters"
HARRIS = "tx.harris.jp.civil_judgments"
CINCINNATI = "oh.cincinnati.permit_owner_contacts"
T0 = datetime(2026, 12, 10, tzinfo=UTC)
WEEK = timedelta(days=7)
WEEKLY = refresh.Rule(("*",), (), WEEK, "rebuild")

Row = dict[str, Any]


def sample(sid: str, copies: int = 4) -> list[Row]:
    """The recorded rows, repeated under other record numbers to make a list of some size."""
    (path,) = (FIXTURES / sid).glob("*.json")
    key = "Case Number" if sid == HARRIS else "number_key"
    rows = json.loads(path.read_text())["rows"]
    return [{**r, key: f"{r[key]}{i}"} for i in range(copies) for r in rows]


class Site:
    """A source answering with `rows`, its bucket, and the machines that refresh it."""

    def __init__(self, sid: str, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.sid, self.root, self.patch = sid, root, monkeypatch
        self.rows = sample(sid)
        self.now = T0
        self.bucket = FakeBucket()
        site, real = self, by_source_id(sid)

        class Offline(real):  # type: ignore[misc, valid-type]
            def partitions(self) -> Iterator[dict[str, str]]:
                yield {}

            def fetch(self, request: FetchRequest) -> Fetched:
                body = canonical_json({"rows": site.rows})
                return Fetched(sid, "https://x.test/x", T0, 200, body, "application/json")

        adapter: type[Adapter] = Offline
        monkeypatch.setattr("equity.adapters.registry.by_source_id", lambda s: adapter)
        self._machine("first")
        lake.build(sid, raw_dir=root / "raw")
        self.push()
        self.first = self.stored()

    def _machine(self, name: str) -> Path:
        here = self.root / name / "lake"
        here.mkdir(parents=True)
        self.patch.setattr(lake, "LAKE", here)
        self.patch.setattr(lake, "WORK", self.root / name / "work")
        self.here = here
        return here

    def push(self) -> None:
        push(make_store(self.bucket), self.here, only=frozenset({self.sid}), mirror=True)

    def tail(self, key: str, n: int) -> bytes:
        if key not in self.bucket.objects:
            raise FileNotFoundError(key)
        return self.bucket.objects[key][-n:]

    def stored(self) -> dict[str, bytes]:
        return {k: v for k, v in self.bucket.objects.items() if k.endswith(".parquet")}

    def refresh(self) -> dict[str, Any] | None:
        """The refresh workflow on a fresh machine, a week later."""
        self.now += WEEK
        here = self._machine(f"at{self.now:%m%d}")
        pull_state(make_store(self.bucket), here)
        refresh.start(self.sid, here, self.now, WEEKLY, self.tail)
        lake.build(self.sid, raw_dir=self.root / "raw")
        done = refresh.finish(self.sid, here, self.now, WEEKLY)
        self.push()
        return done

    def why(self) -> str:
        rec = json.loads((self.here / self.sid / "_refresh_failed.json").read_text())
        return f"{rec['reason']}: {rec['detail']}"


@pytest.fixture
def site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[str], Site]:
    return lambda sid: Site(sid, tmp_path, monkeypatch)


def without(rows: list[Row], *fields: str) -> list[Row]:
    return [{k: v for k, v in r.items() if k not in fields} for r in rows]


CASES = [
    (HARRIS, ("Post-Judg Int Rate",), "judgment.rate"),
    (CINCINNATI, ("address_1", "address_2", "zip"), "address"),
]


@pytest.mark.parametrize(("sid", "fields", "names"), CASES, ids=["harris", "cincinnati"])
@pytest.mark.parametrize("recorded", [False, True], ids=["first refresh", "later refresh"])
def test_a_dropped_field_keeps_the_last_good_build(
    site: Callable[[str], Site], sid: str, fields: tuple[str, ...], names: str, recorded: bool
) -> None:
    """Judged by the record the last refresh left, or on the first by the files in storage."""
    s = site(sid)
    if recorded:
        done = s.refresh()
        assert done is not None and done["filled"]
    good, whole = s.stored(), s.rows
    s.rows = without(whole, *fields)
    assert s.refresh() is None
    assert s.why().startswith("blank: ") and names in s.why()
    assert s.stored() == good

    fresh = s._machine("nightly")
    pull_state(make_store(s.bucket), fresh)
    (alert,) = health_history.refresh_alerts(fresh, s.now)
    assert alert["alert"] == "refresh_refused" and "blank" in alert["detail"]

    s.rows = whole  # the field is back
    assert s.refresh() is not None
    assert not (s.here / sid / "_refresh_failed.json").exists()


@pytest.mark.parametrize(("sid", "fields", "names"), CASES, ids=["harris", "cincinnati"])
def test_a_field_missing_from_some_records_only_is_no_loss(
    site: Callable[[str], Site], sid: str, fields: tuple[str, ...], names: str
) -> None:
    """What really happened in December 2026: the first record had no value, so the health check
    listed the field as gone, while the rest of the list still had it."""
    s = site(sid)
    s.rows = without(s.rows[:1], *fields) + s.rows[1:]
    assert s.refresh() is not None


def test_mostly_blank_is_refused_and_the_owner_can_accept_it(
    site: Callable[[str], Site], monkeypatch: pytest.MonkeyPatch
) -> None:
    s = site(HARRIS)
    cut = len(s.rows) * 4 // 5
    s.rows = without(s.rows[:cut], "Post-Judg Int Rate") + s.rows[cut:]
    assert s.refresh() is None and "judgment.rate" in s.why()
    real = refresh._load
    accepted = {"may_blank": [f"{HARRIS}:judgment.rate"]}
    monkeypatch.setattr(refresh, "_load", lambda name, where: {**real(name, where), **accepted})
    assert s.refresh() is not None


def test_a_build_missing_a_file_is_refused(site: Callable[[str], Site]) -> None:
    s = site(HARRIS)
    real = lake.build
    for damage in (Path.unlink, lambda p: p.write_bytes(p.read_bytes()[:-5])):

        def build(sid: str, raw_dir: Path, damage: Any = damage) -> dict[str, int]:
            out = real(sid, raw_dir)
            damage(s.here / sid / "judgment" / "00000.parquet")
            return out

        s.patch.setattr(lake, "build", build)
        assert s.refresh() is None and s.why().startswith("damaged: ")
        assert s.stored() == s.first


def test_a_refresh_does_not_start_when_the_old_build_cannot_be_read(
    site: Callable[[str], Site],
) -> None:
    s = site(HARRIS)
    here = s._machine("offline")
    pull_state(make_store(s.bucket), here)

    def down(key: str, n: int) -> bytes:
        raise OSError("storage is down")

    with pytest.raises(OSError, match="storage is down"):
        refresh.start(HARRIS, here, T0, WEEKLY, down)
    assert (here / HARRIS / "_counts.json").exists()
    assert not (here / HARRIS / refresh.BEFORE).exists()


def test_a_carried_refresh_keeps_the_record_of_how_full_it_is(site: Callable[[str], Site]) -> None:
    s = site(HARRIS)
    done = s.refresh()
    assert done is not None
    carried = refresh.carry(HARRIS, s.here, s.now + WEEK, WEEKLY, {})
    assert carried is not None and carried["filled"] == done["filled"]


def _p(rows: int, table: str = "t", **filled: int) -> fill.Profile:
    return {table: {"rows": rows, "filled": filled}}


@pytest.mark.parametrize(
    ("before", "after", "lost"),
    [
        (_p(1000, a=900), _p(1000, a=0), ["a"]),
        (_p(1000, a=900), _p(1000, a=449), ["a"]),
        (_p(1000, a=900), _p(1000, a=450), []),  # half is kept
        (_p(1000, a=900), _p(3000, a=950), []),  # many new rows without one; none lost
        (_p(1000, a=900), _p(3000, a=700), ["a"]),
        (_p(1000, a=0), _p(1000, a=0), []),
        (_p(1000, a=40), _p(1000, a=0), ["a"]),
        (_p(1000, a=40), _p(1000, a=5), []),  # too few to say
        (_p(1000, a=9), _p(1000, a=0), []),
        (_p(1000, a=900), _p(1000), ["a"]),  # the column itself is gone
        (_p(1000, a=900), {}, []),  # an emptied fact table is refusal()'s
        (_p(1000, "address", zip5=900), {}, ["zip5"]),
    ],
)
def test_what_counts_as_lost(before: fill.Profile, after: fill.Profile, lost: list[str]) -> None:
    assert [x.column for x in fill.lost(before, after, {"t": 1000, "address": 1000})] == lost


def test_a_sample_of_the_old_build_stands_for_the_whole() -> None:
    whole = {"t": 100_000}
    assert fill.lost(_p(1000, a=900), _p(100_000, a=80_000), whole) == []
    assert fill.lost(_p(1000, a=900), _p(100_000, a=20_000), whole)


def test_footers_read_what_the_files_hold(tmp_path: Path) -> None:
    f = tmp_path / "it's.parquet"
    duckdb.sql(
        "COPY (SELECT i, CASE WHEN i % 4 = 0 THEN 'x' END AS some, '' AS empty, "
        f"DATE '2026-01-01' + i::INT AS d FROM range(300000) t(i)) TO '{tmp_path}/it''s.parquet'"
    )
    foot = footers.local([f])[f]
    assert foot.rows == 300_000 and foot.columns["some"].filled == 75_000
    assert foot.columns["empty"].filled == 0 and foot.columns["i"].low is None
    last = date(2026, 1, 1) + timedelta(days=299_999)
    assert (foot.columns["d"].low, foot.columns["d"].high) == ("2026-01-01", last.isoformat())

    def tail(key: str, n: int) -> bytes:
        if key == "gone":
            raise FileNotFoundError(key)
        return f.read_bytes()[-n:] if key == "good" else b"<html>not a file</html>"

    good, bad = footers.stored(["good", "gone", "page"], tail)
    assert good == {"good": foot} and sorted(bad) == ["gone", "page"]
