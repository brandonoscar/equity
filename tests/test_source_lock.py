"""Two loaders of one source: the second is refused and told who holds it. Offline."""

from __future__ import annotations

import io
import threading
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

from equity import lake_sync, source_lock
from equity.lake_sync import Store
from equity.source_lock import LockedError
from tests.test_lake_sync import FakeBucket

SRC = "xx.made_up.liens"
T0 = datetime(2026, 1, 10, tzinfo=UTC)


class Bucket(FakeBucket):
    """Storage as it documents itself: x-upsert false refuses a file that exists."""

    def __init__(self) -> None:
        super().__init__()
        self.one = threading.Lock()

    def __call__(
        self, method: str, url: str, data: lake_sync.Body, headers: dict[str, str]
    ) -> bytes:
        with self.one:
            key = url.rpartition("/object/lake/")[2]
            if headers.get("x-upsert") == "false" and key in self.objects:
                body = io.BytesIO(b'{"statusCode":"409","error":"Duplicate"}')
                raise urllib.error.HTTPError(url, 400, "Bad Request", {}, body)  # type: ignore[arg-type]
            return super().__call__(method, url, data, headers)


@pytest.fixture
def store() -> Store:
    return Store(transport=Bucket(), sleep=lambda _: None, log=lambda _: None)


def at(hours: float) -> datetime:
    return T0 + timedelta(hours=hours)


def test_a_second_loader_is_refused_and_told_who(store: Store) -> None:
    lock = source_lock.take(store, SRC, "refresh 812", now=lambda: at(0))
    with pytest.raises(LockedError, match="being loaded by refresh 812"):
        source_lock.take(store, SRC, "hand load", now=lambda: at(1))
    source_lock.take(store, "xx.other.liens", "hand load", now=lambda: at(1))
    source_lock.release(store, lock)
    assert source_lock.take(store, SRC, "hand load", now=lambda: at(1)).number == 2


@pytest.mark.parametrize("lapsed_first", [False, True])
def test_of_many_at_once_exactly_one_gets_it(store: Store, lapsed_first: bool) -> None:
    if lapsed_first:
        source_lock.take(store, SRC, "died", now=lambda: at(-9))
    gate = threading.Barrier(8)

    def load(n: int) -> bool:
        gate.wait()
        try:
            source_lock.take(store, SRC, f"loader {n}", now=lambda: at(0))
        except LockedError:
            return False
        return True

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(load, range(8))) == 1


def test_a_lapsed_lock_is_lost_and_its_holder_finds_out(store: Store) -> None:
    old = source_lock.take(store, SRC, "slept", hours=1, now=lambda: at(0))
    old = source_lock.renew(store, old, hours=1, now=lambda: at(0.9))
    source_lock.check(store, old, now=lambda: at(1.5))
    with pytest.raises(LockedError, match="no longer holds"):
        source_lock.renew(store, old, now=lambda: at(2))
    new = source_lock.take(store, SRC, "next", now=lambda: at(2))
    with pytest.raises(LockedError, match="next has it"):
        source_lock.check(store, old, now=lambda: at(2))
    source_lock.release(store, old)  # late, and it does not free the new holder's lock
    source_lock.check(store, new, now=lambda: at(2))


def test_hold_gives_the_source_up_even_after_a_failure(store: Store) -> None:
    with pytest.raises(RuntimeError, match="load failed"), source_lock.hold(store, SRC, "a"):
        raise RuntimeError("load failed")
    with source_lock.hold(store, SRC, "b") as lock:
        assert lock.number == 2


def test_another_storage_error_is_not_taken_for_a_lock(store: Store) -> None:
    def broken(*_: object) -> bytes:
        raise urllib.error.HTTPError("u", 400, "Bad", {}, io.BytesIO(b"invalid key"))  # type: ignore[arg-type]

    with pytest.raises(urllib.error.HTTPError):
        source_lock.create(Store(transport=broken), "k", b"")
    with pytest.raises(ValueError, match="bad source name"):
        source_lock.current(store, "../x")
