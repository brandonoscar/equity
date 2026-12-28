"""One loader per website at a time, across every session and GitHub job.

    with hold(store, "ne.adams.recorder_index", "GitHub run 812", stop) as lease:
        ...      # any other loader of www.nebraskadeedsonline.us is refused here

A county's site sees every loader as one visitor, so two sessions that each keep a polite pace
are together an impolite one, and one bot check costs the county for good. `groups` says what a
source needs before its first request: its website, and any vendor group of
config/site_limits.yaml (two Tyler loads at once in all, one of them in Texas).

A lease is a lock of equity.source_lock under the name site.<website> or group.<name>.<slot>,
so two loaders that ask at the same moment cannot both get it. It lapses HOURS after its last
renewal: a machine that is killed holds the site for that long and no longer. A thread renews it
while the load runs. A load that cannot renew in time (storage unreachable, a machine that slept)
gives up MARGIN before the lapse, or as soon as it wakes, and `stop` is called to end it.

`python -m equity.lake build` takes the lease when SITE_LEASE=1 and exits with BUSY when another
loader has the site. SITE_LEASE is not set anywhere yet. Not covered: programs that ask a site for
something without `lake build` (a probe by hand, equity.refresh gate reading edit dates).
"""

from __future__ import annotations

import fnmatch
import os
import re
import signal
import socket
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from equity import source_lock
from equity.config import _load
from equity.lake_sync import LockedError, Store

HOURS = 0.5
RENEW = timedelta(minutes=5)
MARGIN = timedelta(minutes=2)  # more than two machines' clocks differ, or a renewal takes
LOOK_S = 15.0  # how often the thread looks at the clock
BUSY = 4  # exit code of `lake build` when another loader has the site


class Lost(LockedError):
    """This load may no longer read its site."""


@dataclass(frozen=True)
class Group:
    """Something only `at_once` loaders may use together."""

    name: str
    at_once: int = 1

    @property
    def slots(self) -> list[str]:
        return [self.name] if self.at_once == 1 else [
            f"{self.name}.{i + 1}" for i in range(self.at_once)]  # fmt: skip


def limits(config_dir: Path | None = None) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = _load("site_limits.yaml", config_dir)["groups"]
    return found


def groups_of(source_id: str, host: str, adapters: frozenset[str],
              limit_list: list[dict[str, Any]]) -> list[Group]:  # fmt: skip
    """What a source with this website and these adapter classes needs, the website first."""
    out = [Group("site." + re.sub(r"[^A-Za-z0-9_.-]", "_", host.lower()))]
    for limit in limit_list:
        if not (any(fnmatch.fnmatchcase(host.lower(), p) for p in limit.get("hosts") or ())
                or adapters.intersection(limit.get("adapters") or ())):  # fmt: skip
            continue
        split = limit["split"]
        state = source_id.partition(".")[0]
        key = state if state in split else "other"
        out.append(Group(f"group.{limit['name']}.{key}", int(split[key])))
    return out


def groups(source_id: str) -> list[Group]:
    from equity.adapters.registry import by_source_id
    from equity.lake import _host

    host = _host(source_id)
    try:
        names = frozenset(c.__name__ for c in by_source_id(source_id).__mro__)
    except KeyError:  # not registered: its build says so
        names = frozenset()
    return groups_of(source_id, host, names, limits())


def is_on() -> bool:
    return os.environ.get("SITE_LEASE") == "1"


def whoami() -> str:
    run = os.environ.get("GITHUB_RUN_ID")
    return f"GitHub run {run}" if run else f"a load on {socket.gethostname()}"


class Lease:
    """The locks one load holds, all renewed together."""

    def __init__(self, store: Store, now: Callable[[], datetime]) -> None:
        self.store, self.now = store, now
        self.locks: list[source_lock.Lock] = []
        self.renewed = now()

    def take(self, group: Group, holder: str) -> None:
        """Take one free slot of a group, or raise LockedError naming who has it."""
        refused = ""
        for slot in group.slots:
            try:
                self.locks.append(source_lock.take(self.store, slot, holder, HOURS, self.now))
                return
            except LockedError as exc:
                refused = str(exc)
        raise LockedError(refused)

    def tick(self) -> None:
        """Renew when it is time. Raises Lost once the site may be someone else's."""
        at = self.now()
        until = min(datetime.fromisoformat(k.until) for k in self.locks)
        if at >= until - MARGIN:
            raise Lost(f"the lease on {self.locks[0].source} could not be renewed in time")
        if at - self.renewed < RENEW:
            return
        renewed = []
        for lock in self.locks:
            try:
                renewed.append(source_lock.renew(self.store, lock, HOURS, self.now))
            except LockedError as exc:
                raise Lost(str(exc)) from exc
            except Exception:  # storage did not answer: there is time to try again
                return
        if self.now() >= until - MARGIN:  # it took too long: another loader may have looked
            raise Lost(f"the lease on {self.locks[0].source} was renewed too late")
        self.locks, self.renewed = renewed, at

    def release(self) -> None:
        for lock in reversed(self.locks):
            with suppress(Exception):  # it lapses by itself
                source_lock.release(self.store, lock)
        self.locks = []


def acquire(store: Store, source_groups: list[Group], holder: str,
            now: Callable[[], datetime] | None = None) -> Lease:  # fmt: skip
    """Take everything a source needs, or nothing."""
    lease = Lease(store, now or source_lock._now)
    try:
        for group in source_groups:
            lease.take(group, holder)
    except BaseException:
        lease.release()
        raise
    return lease


@contextmanager
def hold(store: Store, source_id: str, holder: str, stop: Callable[[], None]) -> Iterator[Lease]:
    """Hold a source's site while the block runs. `stop` is called, from another thread, if the
    lease is lost: it must end the load."""
    lease = acquire(store, groups(source_id), holder)
    over = threading.Event()

    def renew() -> None:
        while not over.wait(LOOK_S):
            try:
                lease.tick()
            except Lost as exc:
                print(f"{source_id}: {exc}; stopping", flush=True)
                stop()
                return

    thread = threading.Thread(target=renew, daemon=True)
    thread.start()
    try:
        yield lease
    finally:
        over.set()
        thread.join()
        lease.release()


def guarded(store: Store, source_id: str, load: Callable[[], int]) -> int:
    """Run a load as the only one on its site and return its exit code, or BUSY when another
    loader has the site or took it over. A terminated load gives the site back at once."""
    lost = threading.Event()

    def end(signum: int, frame: Any) -> None:
        raise SystemExit(128 + signum)

    def stop() -> None:
        lost.set()
        os.kill(os.getpid(), signal.SIGTERM)

    before = signal.signal(signal.SIGTERM, end)
    try:
        with hold(store, source_id, whoami(), stop):
            return load()
    except LockedError as exc:
        print(f"{source_id}: not started: {exc}", flush=True)
        return BUSY
    except SystemExit:
        if not lost.is_set():
            raise
        return BUSY
    finally:
        signal.signal(signal.SIGTERM, before)
