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
gives up MARGIN before the lapse, or as soon as it wakes, and `stop` is called to end it. The thread
that watches the clock asks storage for nothing, so storage that hangs does not hold it up.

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
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from equity import source_lock
from equity.config import _load
from equity.lake_sync import Body, LockedError, Store, _tls, urllib_transport

HOURS = 0.5
RENEW = timedelta(minutes=5)
MARGIN = timedelta(minutes=2)  # more than two machines' clocks differ, or a renewal takes
LOOK_S = 15.0  # how often the threads look at the clock
ANSWER_S = 20.0  # a renewal's requests: storage that is slower is asked again at the next look
BUSY = 4  # exit code of `lake build` when another loader has the site


def _soon(method: str, url: str, data: Body, headers: dict[str, str]) -> bytes:
    """lake_sync.urllib_transport for a lock's few bytes, which waits ANSWER_S and not 600 s."""
    assert not isinstance(data, Path)
    req = urllib.request.Request(url, data=data, method=method, headers=headers)  # noqa: S310
    with urllib.request.urlopen(req, timeout=ANSWER_S, context=_tls()) as resp:  # noqa: S310
        body: bytes = resp.read()
        return body


def _impatient(store: Store, retries: int = 0) -> Store:
    """The same storage, asked once (or 1 + `retries` times) and not waited for long."""
    transport = _soon if store.transport is urllib_transport else store.transport
    return replace(store, retries=retries, transport=transport)


def site_of(host: str) -> str:
    """One name for a website: no capitals, no `www.`, and only what a file name may hold."""
    return re.sub(r"[^A-Za-z0-9_.-]", "_", host.lower().removeprefix("www."))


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
    out = [Group("site." + site_of(host))]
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
        self.unsure = False  # a lock may be there that is not in `locks`
        self.ending = False  # the load is over and the site is being given back

    def take(self, group: Group, holder: str) -> None:
        """Take one free slot of a group, or raise LockedError naming who has it."""
        refused, store = "", _impatient(self.store, retries=2)
        for slot in group.slots:
            try:
                self.locks.append(source_lock.take(store, slot, holder, HOURS, self.now))
                return
            except LockedError as exc:
                refused = str(exc)
            except source_lock.Unsure:
                self.unsure = True
                raise
        raise LockedError(refused)

    def look(self) -> None:
        """Raise Lost once the site may be someone else's. Asks storage for nothing."""
        until = min(datetime.fromisoformat(k.until) for k in self.locks)
        if self.now() >= until - MARGIN:
            raise Lost(f"the lease on {self.locks[0].source} could not be renewed in time")

    def tick(self) -> None:
        """Renew when it is time. Raises Lost once the site may be someone else's."""
        self.look()
        at = self.now()
        if at - self.renewed < RENEW:
            return
        until = min(datetime.fromisoformat(k.until) for k in self.locks)
        store, renewed = _impatient(self.store), []
        for lock in self.locks:
            try:
                renewed.append(source_lock.renew(store, lock, HOURS, self.now))
            except LockedError as exc:
                raise Lost(str(exc)) from exc
            except Exception:  # storage did not answer: there is time to try again
                return
        if self.now() >= until - MARGIN:  # it took too long: another loader may have looked
            raise Lost(f"the lease on {self.locks[0].source} was renewed too late")
        self.locks, self.renewed = renewed, at

    def release(self) -> None:
        """Give the site back. What storage did not take stays in `locks`: it lapses by itself."""
        kept = []
        for lock in reversed(self.locks):
            try:
                source_lock.release(_impatient(self.store, retries=2), lock)
            except Exception:
                kept.append(lock)
        self.locks = kept


def acquire(store: Store, source_groups: list[Group], holder: str,
            now: Callable[[], datetime] | None = None, lease: Lease | None = None,
            ) -> Lease:  # fmt: skip
    """Take everything a source needs, or nothing. What could not be given back again stays in
    `lease`, where the caller passed one."""
    lease = lease or Lease(store, now or source_lock._now)
    try:
        for group in source_groups:
            lease.take(group, holder)
    except BaseException:
        lease.release()
        raise
    return lease


@contextmanager
def hold(store: Store, source_id: str, holder: str, stop: Callable[[], None],
         lease: Lease | None = None) -> Iterator[Lease]:  # fmt: skip
    """Hold a source's site while the block runs. `stop` is called, from another thread, if the
    lease is lost: it must end the load."""
    lease = acquire(store, groups(source_id), holder, lease=lease)
    over, lost = threading.Event(), threading.Lock()

    def every_look(step: Callable[[], None]) -> None:
        while not over.wait(LOOK_S):
            try:
                step()
            except Lost as exc:
                if lost.acquire(blocking=False):  # the first of the two threads to see it
                    print(f"{source_id}: {exc}; stopping", flush=True)
                    stop()
                return

    threads = [threading.Thread(target=every_look, args=(step,), daemon=True)
               for step in (lease.tick, lease.look)]  # fmt: skip
    try:
        lease.look()  # storage may have been slow to give it
        for thread in threads:
            thread.start()
        yield lease
    finally:
        lease.ending = True
        over.set()
        for thread in threads:
            if thread.ident is not None:
                thread.join(4 * ANSWER_S)
        lease.release()


def busy_note(lake: Path, source_id: str) -> Path:
    """There when the last build of a source did not start, or stopped, because another loader
    has its site: nothing is wrong with the source (equity.refresh.finish)."""
    return lake / f".{source_id}.site_busy"


def kept_note(lake: Path, source_id: str) -> Path:
    """There when the last build of a source could not give its site back: its own machine has to
    wait until the lease lapses (equity.lake.run_all)."""
    return lake / f".{source_id}.site_kept"


def guarded(store: Store, source_id: str, load: Callable[[], int],
            kept: Path | None = None) -> int:  # fmt: skip
    """Run a load as the only one on its site and return its exit code, or BUSY when another
    loader has the site or took it over. A terminated load gives the site back at once. `kept`
    is written when the site could not be given back."""
    lost, loading = threading.Event(), threading.Event()
    lease = Lease(store, source_lock._now)
    early: list[int] = []

    def end(signum: int, frame: Any) -> None:
        if lease.ending:  # `timeout`, then `pkill`: the first one is being obeyed
            return
        if not loading.is_set():  # a lock may be made and not known here yet: a moment later
            early.append(signum)
            return
        raise SystemExit(128 + signum)

    def stop() -> None:
        lost.set()
        os.kill(os.getpid(), signal.SIGTERM)

    before = signal.signal(signal.SIGTERM, end)
    try:
        with hold(store, source_id, whoami(), stop, lease):
            loading.set()
            if early:
                raise SystemExit(128 + early[0])
            return load()
    except LockedError as exc:
        print(f"{source_id}: not started: {exc}", flush=True)
        if early:
            raise SystemExit(128 + early[0]) from exc
        return BUSY
    except SystemExit:
        if not lost.is_set():
            raise
        return BUSY
    finally:
        if kept is not None and (lease.locks or lease.unsure):
            kept.parent.mkdir(parents=True, exist_ok=True)
            kept.touch()
        signal.signal(signal.SIGTERM, before)
