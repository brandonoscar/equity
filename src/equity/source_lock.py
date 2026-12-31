"""One loader per source at a time: a lock kept in object storage.

    with hold(store, "oh.brown.parcels", "refresh run 812"):
        ...  # a second loader of the same source is refused here and told who holds it

A lock is a small file, _locks/<source>/<number>.json: who took it, when, and when it lapses.
Taking a lock creates the next number. Storage refuses to create a file that exists, so of two
loaders that try at the same moment one gets the number and the other is told who won. Nothing is
deleted to take over a lapsed lock, which is what would let two loaders in.

The holder renews before it lapses (a load longer than HOURS calls renew between parts), and must
check it still holds the lock before each upload: a machine that slept past the lapse has lost it.
A loader that dies leaves a lock that lapses by itself.

Used by `equity.lake_sync push` when LAKE_LOCKS=1. A lock covers a source's uploads, from the
first change to the end of the push (or of the load, with --watch), not a build before its first
push. How storage answers a refused create comes from its documentation and has not been tried on
the real bucket: try it on one made-up source before turning LAKE_LOCKS on.
"""

from __future__ import annotations

import http.client
import json
import re
import urllib.error
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from equity.lake_sync import LockedError, Store

HOURS = 3.0
RECHECK = 600.0  # seconds a push goes on before it checks and renews its lock
SOURCE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")


@dataclass(frozen=True)
class Lock:
    source: str
    number: int
    holder: str
    token: str  # tells two loaders with the same name apart
    taken_at: str
    until: str
    released: bool = False

    @property
    def key(self) -> str:
        return f"_locks/{self.source}/{self.number:08d}.json"

    def dump(self) -> bytes:
        return json.dumps(self.__dict__, sort_keys=True).encode()

    def live(self, now: datetime) -> bool:
        return not self.released and now < datetime.fromisoformat(self.until)


def _now() -> datetime:
    return datetime.now(UTC)


def create(store: Store, key: str, data: bytes) -> bool:
    """Store data under key only if nothing is there. False when something is. Sent once, never
    retried: a retry of a request that did arrive would be refused by our own file."""
    headers = {"Content-Type": "application/octet-stream", "x-upsert": "false"}
    url = f"{store.base_url}/object/{store.bucket}/{key}"
    try:
        store.transport("POST", url, data, store._headers(headers))
    except urllib.error.HTTPError as exc:
        # Storage answers 400 with "409"/"Duplicate" in its body, or 409, for a file that exists.
        if exc.code == 409 or (
            exc.code == 400 and re.search(rb"[Dd]uplicate|already exists", exc.read())
        ):
            return False
        raise
    return True


def current(store: Store, source: str) -> Lock | None:
    """The newest lock on a source, whether or not it is live."""
    if not SOURCE.fullmatch(source):
        raise ValueError(f"bad source name {source!r}")
    names = [n for n in store.list_dir(f"_locks/{source}/")[0] if re.fullmatch(r"\d{8}\.json", n)]
    if not names:
        return None
    return Lock(**json.loads(store.download(f"_locks/{source}/{max(names)}")))


class Unsure(OSError):
    """Our own lock may have been made, and storage cannot be asked."""


def take(store: Store, source: str, holder: str, hours: float = HOURS,
         now: Callable[[], datetime] = _now) -> Lock:  # fmt: skip
    """Take the lock, or raise LockedError naming the holder."""
    last = current(store, source)
    at = now()
    if last and last.live(at):
        raise LockedError(f"{source} is being loaded by {last.holder} since {last.taken_at}, "
                          f"until {last.until}")  # fmt: skip
    lock = Lock(source, last.number + 1 if last else 1, holder, uuid.uuid4().hex,
                at.isoformat(), (at + timedelta(hours=hours)).isoformat())  # fmt: skip
    try:
        made = create(store, lock.key, lock.dump())
    except (OSError, http.client.HTTPException):
        # The file may have been made and only the answer lost. Left there, our own lock would
        # keep everybody out, us too, until it lapses.
        try:
            now_there = current(store, source)
        except (OSError, http.client.HTTPException) as exc:
            raise Unsure(f"{source} may be locked: storage did not say") from exc
        if now_there is None or now_there.token != lock.token:
            raise
        return lock
    if not made:
        raise LockedError(f"{source} was taken by another loader a moment ago")
    return lock


def check(store: Store, lock: Lock, now: Callable[[], datetime] = _now) -> None:
    """Raise unless this lock is still the newest and has not lapsed."""
    last = current(store, lock.source)
    if last is None or last.token != lock.token or not last.live(now()):
        who = f": {last.holder} has it" if last and last.token != lock.token else ""
        raise LockedError(f"{lock.holder} no longer holds {lock.source}{who}")


def renew(store: Store, lock: Lock, hours: float = HOURS,
          now: Callable[[], datetime] = _now) -> Lock:  # fmt: skip
    """Push the lapse forward. A lock that has lapsed is lost, even if nobody else took it."""
    check(store, lock, now)
    until = (now() + timedelta(hours=hours)).isoformat()
    new = Lock(**{**lock.__dict__, "until": until})
    store.upload(new.key, new.dump())
    return new


def keep(store: Store, source: str, holder: str, mine: Lock | None) -> Lock:
    """The lock a loader needs to go on: its own pushed forward, or a new one when it has none or
    its own lapsed and nobody took the source since."""
    if mine:
        last = current(store, source)
        if last and last.token == mine.token and last.live(_now()):
            return renew(store, mine)
        if last and last.token != mine.token:  # someone loaded it since: our parts may be stale
            raise LockedError(f"{source} was taken by {last.holder} at {last.taken_at}, after "
                              f"this load's lock lapsed")  # fmt: skip
    return take(store, source, holder)


def release(store: Store, lock: Lock) -> None:
    """Give the source up. Writes only this lock's own file, so a later holder is untouched."""
    store.upload(lock.key, Lock(**{**lock.__dict__, "released": True}).dump())


@contextmanager
def hold(store: Store, source: str, holder: str, hours: float = HOURS) -> Iterator[Lock]:
    lock = take(store, source, holder, hours)
    try:
        yield lock
    finally:
        release(store, lock)
