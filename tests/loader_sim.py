"""Made-up machines loading one made-up source into a made-up bucket, one step at a time.

The code under test is the real one: equity.lake_sync push and pull_state, equity.refresh start
and finish, equity.source_lock. Only three things are made up: the site (a list of days), the
build (`Sim.build` writes a part's files and then its marker, in the order equity.lake.build
does), and the bucket.

Every request to the bucket, and every file a build writes, is a step. A seeded scheduler picks
whose step comes next and may kill a machine at any of them, just before or just after the
request took effect. A killed machine is lost, or comes back with the files it had. So each seed
is one exact history, and a history that breaks a rule can be run again.

The rules, checked after every change to the bucket (`Sim.check`) and at the end (`Sim.settle`):

  order  no stored state, and no marker at the moment it is stored, names a part whose files are
         not in the bucket, or are those of another day
  lost   a day storage held as finished stays finished, and stays the same fetch of that day,
         unless an accepted rebuild is replacing it
  stuck  once everyone has stopped, a new machine can finish the source, and every machine left
         can store again after a pull-state

Three modes. "locks": every push takes the source's lock (LAKE_LOCKS=1). "apart": no locks, and
no two pushes at the same moment, though machines still know nothing of each other. "racing": no
locks and pushes overlap freely; the last writer of a file wins, so a day may then become another
machine's fetch of the same day, and may be named only by the marker beside the state.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import random
import shutil
import threading
import urllib.error
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

from equity import lake, lake_sync, refresh, source_lock
from equity.lake_sync import Store

if TYPE_CHECKING:
    import pytest

SRC = "xx.made_up.liens"
TABLES = ("instrument", "party")
T0 = datetime(2026, 6, 1, tzinfo=UTC)
RULE = refresh.Rule(("*",), (), timedelta(hours=1), "rebuild", None)
EXTEND = refresh.Rule(("*",), (), timedelta(hours=1), "extend", None, max_new=3, reread_days=2)


def day(n: int) -> str:
    return f"2026-01-{n + 1:02d}"


class Broken(AssertionError):
    """A rule of the module docstring did not hold."""


class Killed(BaseException):
    """The machine died here (no `except Exception` may catch it)."""


@dataclass
class Proc:
    """One command running on one machine, in its own thread, moving only when told to."""

    name: str
    kind: str
    machine: Machine
    go: threading.Semaphore = field(default_factory=lambda: threading.Semaphore(0))
    done: bool = False
    kill: str = ""  # "before" or "after" the next request
    error: BaseException | None = None
    by_hand: bool = False  # a mirror of a whole build made with no regard to storage


@dataclass
class Machine:
    lake: Path
    accepted: bool = False  # holds an accepted rebuild that is not stored yet
    procs: list[Proc] = field(default_factory=list)

    @property
    def src(self) -> Path:
        return self.lake / SRC


def play(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, seeds: Iterable[int],
         machines: int = 2, mode: str = "locks", commands: frozenset[str] | None = None,
         rules: tuple[str, ...] = ("order", "lost", "stuck")) -> str:  # fmt: skip
    """Run one history per seed. Returns the first broken rule with the history that led to it,
    or "" when every rule held."""
    current: dict[str, Sim] = {}

    def now() -> datetime:
        return current["sim"].clock

    # A refresh asks these about a real source's tables; the made-up one has none of them.
    for target, stand_in in (
        ("equity.adapters.registry.by_source_id", lambda sid: lambda: current["sim"]),
        ("equity.ingest.partitions", lambda sim: list(sim.plan)),
        ("equity.quality.fill.of_build", lambda *a, **k: {}),
        ("equity.refresh.last_fill", lambda *a, **k: {}),
        ("equity.refresh.blanked", lambda *a, **k: None),
        ("equity.tax_balances.tax_sources", lambda *a: set()),
        ("equity.registry_history.registry_sources", lambda *a: set()),
        ("equity.source_lock._now", now),
    ):
        monkeypatch.setattr(target, stand_in)
    for f in (source_lock.take, source_lock.renew):
        monkeypatch.setattr(f, "__defaults__", (source_lock.HOURS, now))
    monkeypatch.setattr(source_lock.check, "__defaults__", (now,))
    for seed in seeds:
        sim = current["sim"] = Sim(seed, tmp_path / f"s{seed}", machines, mode, rules)
        try:
            sim.run(commands=commands)
            sim.settle()
        except Broken as exc:
            return "\n".join((f"seed {seed}: {exc}", *sim.history[-40:]))
        finally:
            sim.close()
    return ""


class Sim:
    def __init__(self, seed: int, root: Path, machines: int = 2, mode: str = "locks",
                 rules: tuple[str, ...] = ("order", "lost", "stuck")) -> None:  # fmt: skip
        self.rng = random.Random(seed)  # noqa: S311
        self.seed, self.root, self.mode, self.rules = seed, root, mode, rules
        self.objects: dict[str, bytes] = {}
        self.clock = T0
        self.plan = [{"day": day(i)} for i in range(self.rng.randint(2, 4))]
        self.made = self.turns = 0
        self.history: list[str] = []
        self.back = threading.Semaphore(0)
        self.held: dict[str, str] = {}  # day -> the fetch of it that storage holds as finished
        self.storing: Proc | None = None  # mode "apart": whose turn it is to store
        self.machines = [self.new_machine() for _ in range(machines)]

    # The made-up site and machines ------------------------------------------------------------

    def new_machine(self) -> Machine:
        self.made += 1
        folder = self.root / f"m{self.made}"
        folder.mkdir(parents=True)
        return Machine(folder)

    def token(self) -> str:
        self.made += 1
        return f"b{self.made}"

    def site_changes(self) -> None:
        """The source is cut into other partitions than last time: more, fewer, or shifted."""
        first = self.rng.randint(0, 2)
        self.plan = [{"day": day(first + i)} for i in range(self.rng.randint(1, 5))]

    def store(self, proc: Proc) -> Store:
        def transport(
            method: str, url: str, data: lake_sync.Body, headers: dict[str, str]
        ) -> bytes:
            body = data.read_bytes() if isinstance(data, Path) else data
            how = self.step(proc)
            if how == "before":
                raise Killed
            answer = self.request(proc, method, url, body, headers)
            if how == "after":
                raise Killed
            return answer

        def sleep(_: float) -> None:  # waiting for the folder: others go on meanwhile
            if self.step(proc):
                raise Killed

        return Store(base_url="https://s.test", transport=transport, sleep=sleep,
                     log=lambda _: None)  # fmt: skip

    def step(self, proc: Proc) -> str:
        """Give the turn back and wait for the next one."""
        self.back.release()
        proc.go.acquire()
        return proc.kill

    def request(self, proc: Proc, method: str, url: str, body: bytes | None,
                headers: dict[str, str]) -> bytes:  # fmt: skip
        if "/object/list/" in url:
            req = json.loads(body or b"{}")
            rows: dict[str, dict[str, object] | None] = {}
            for key, blob in self.objects.items():
                if key.startswith(req["prefix"]):
                    head, sep, _ = key[len(req["prefix"]) :].partition("/")
                    tag = hashlib.md5(blob, usedforsecurity=False).hexdigest()
                    rows[head] = None if sep else {"size": len(blob), "eTag": f'"{tag}"'}
            page = [{"name": n, "metadata": m} for n, m in sorted(rows.items())]
            return json.dumps(page[req["offset"] : req["offset"] + req["limit"]]).encode()
        if method == "DELETE":
            keys = json.loads(body or b"{}")["prefixes"]
            for k in keys:
                self.objects.pop(k, None)
            self.note(f"{proc.name} deletes {' '.join(k.partition('/')[2] for k in keys)}")
            self.check(proc)
            return b"[]"
        key = url.split("/object/lake/", 1)[1]
        if method == "GET":
            if key not in self.objects:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b""))  # type: ignore[arg-type]
            return self.objects[key]
        if headers.get("x-upsert") == "false" and key in self.objects:
            dup = io.BytesIO(b'{"error":"Duplicate"}')
            raise urllib.error.HTTPError(url, 409, "Conflict", {}, dup)  # type: ignore[arg-type]
        self.objects[key] = body or b""
        self.note(f"{proc.name} stores {key.partition('/')[2]}")
        self.check(proc, key)
        return b"{}"

    def note(self, line: str) -> None:
        self.history.append(line)

    # What each command does ---------------------------------------------------------------------

    def build(self, proc: Proc, limit: int = 99, silent: float = 0) -> None:
        """equity.lake.build's order of work: the plan, then for each unfinished day its files
        and then its marker, then the counts once every day is marked."""
        src = proc.machine.src
        (src / "_parts").mkdir(parents=True, exist_ok=True)
        plan_path = src / "_plan.json"
        if not plan_path.exists():
            plan_path.write_text(json.dumps(self.plan))
        plan = json.loads(plan_path.read_text())
        left = False
        for i, params in enumerate(plan):
            marker = src / "_parts" / f"{i:05d}.json"
            if marker.exists():
                made_for = json.loads(marker.read_text())["params"]
                if made_for != params:
                    raise RuntimeError(f"{i:05d}: finished as {made_for}, the plan has {params}")
                continue
            if limit <= 0:
                return
            limit -= 1
            if silent and self.rng.random() < silent:
                left = True  # the site has no answer for this day: it stays unread
                continue
            token = self.token()
            counts = {t: 1 for t in TABLES if t == "instrument" or self.rng.random() < 0.7}
            for table in TABLES:
                self.local_step(proc)
                file = src / table / f"{i:05d}.parquet"
                file.unlink(missing_ok=True)
                if table in counts:
                    file.parent.mkdir(exist_ok=True)
                    file.write_text(json.dumps({"params": params, "build": token}))
            self.local_step(proc)
            lake.mark_part(src, marker.stem, params, counts, token)
        self.local_step(proc)
        if left:
            raise OSError("some days were not read")
        total: dict[str, int] = {}
        for m in (src / "_parts").glob("*.json"):
            for t, n in json.loads(m.read_text())["counts"].items():
                total[t] = total.get(t, 0) + n
        (src / "_counts.json").write_text(json.dumps(total, sort_keys=True))

    def local_step(self, proc: Proc) -> None:
        if self.step(proc):
            raise Killed

    def pull(self, proc: Proc) -> None:
        lake_sync.pull_state(self.store(proc), proc.machine.lake, frozenset({SRC}))

    def push(self, proc: Proc, **how: Any) -> lake_sync.PushReport:
        proc.by_hand = proc.kind == "mirror" and not (proc.machine.src / "_base.json").exists()
        holder = proc.name if self.mode == "locks" else None
        r = lake_sync.push(self.store(proc), proc.machine.lake, only=frozenset({SRC}),
                           holder=holder, **how)  # fmt: skip
        refused = [*getattr(r, "behind", {}).values(), *r.locked]
        if not refused and not r.held:
            proc.machine.accepted = False
        self.note(f"{proc.name} pushed" + (f", refused: {refused}" if refused else ""))
        return r

    def behind(self, proc: Proc) -> bool:
        """The check `lake build` makes before it asks the site for anything."""
        ahead = getattr(lake_sync, "stored_ahead", None)
        src = proc.machine.src
        if ahead is None or (src / lake_sync.UNACCEPTED).exists():
            return False
        return bool(ahead(self.store(proc), src))

    def load(self, proc: Proc) -> None:
        """A loader's leg. One in four starts without pulling the state first, as the queue that
        was restarted in a new container on 2026-12-25 did."""
        if self.rng.random() < 0.75:
            self.pull(proc)
        if not self.behind(proc):
            self.build(proc, self.rng.randint(1, 4))

    def refresh(self, proc: Proc) -> None:
        """The refresh workflow's steps, on whatever this machine has."""
        folder, src = proc.machine.lake, proc.machine.src
        self.pull(proc)
        if not (src / "_counts.json").exists() and not (src / lake_sync.UNACCEPTED).exists():
            return
        self.site_changes()
        refresh.start(SRC, folder, self.clock, RULE)
        self.build(proc)
        if refresh.finish(SRC, folder, self.clock, RULE) is not None:
            proc.machine.accepted = True
            self.note(f"{proc.name} accepted {[p['day'] for p in self.plan_of(src)]}")
            self.push(proc, mirror=True)

    def extend(self, proc: Proc) -> None:
        """The same steps for a finished index that gets its new days (equity.extend). The site
        cannot answer for some of them."""
        folder, src = proc.machine.lake, proc.machine.src
        self.pull(proc)
        if not (src / "_counts.json").exists():
            return
        days = sorted({p["day"] for p in self.plan_of(src)})
        newest = int(days[-1][-2:])
        if newest > 25:
            return
        self.plan = [{"day": d} for d in days] + [
            {"day": day(newest + i)} for i in range(self.rng.randint(0, 4))]  # fmt: skip
        refresh.start(SRC, folder, self.clock, EXTEND)
        with contextlib.suppress(OSError):
            self.build(proc, silent=0.3 if (src / lake_sync.UNACCEPTED).exists() else 0)
        if refresh.finish(SRC, folder, self.clock, EXTEND) is not None:
            self.note(f"{proc.name} has {[p['day'] for p in self.plan_of(src)]}")
        self.push(proc, mirror=True)

    @staticmethod
    def plan_of(src: Path) -> list[dict[str, str]]:
        plan: list[dict[str, str]] = json.loads((src / "_plan.json").read_text())
        return plan

    # The scheduler ------------------------------------------------------------------------------

    COMMANDS: ClassVar[dict[str, Callable[..., Any]]] = {
        "load": load, "pull": pull, "refresh": refresh, "extend": extend,
        "push": push, "prune": lambda s, p: s.push(p, prune_finished=True),
        "mirror": lambda s, p: s.push(p, mirror=True),
    }  # fmt: skip

    def start(self, machine: Machine, kind: str, what: Callable[[Proc], Any] | None = None) -> Proc:
        self.made += 1
        proc = Proc(f"{machine.lake.name}.{kind}{self.made}", kind, machine)
        machine.procs.append(proc)

        def run() -> None:
            proc.go.acquire()
            try:
                if proc.kill:
                    raise Killed
                if what:
                    what(proc)
                else:
                    self.COMMANDS[kind](self, proc)
            except BaseException as exc:
                proc.error = exc
            proc.done = True
            self.back.release()

        threading.Thread(target=run, daemon=True).start()
        return proc

    def turn(self, proc: Proc) -> None:
        self.turns += 1
        if self.turns > 20_000:  # an ordinary history takes a few hundred
            raise Broken(f"stuck: {proc.name} waits for ever")
        proc.go.release()
        self.back.acquire()
        if proc.done:
            proc.machine.procs.remove(proc)
            if isinstance(proc.error, Broken):
                raise proc.error
            if proc.error is not None and not isinstance(proc.error, Killed):
                self.note(f"{proc.name} failed: {proc.error!r}")

    def run_to_end(self, proc: Proc) -> None:
        while not proc.done:
            self.turn(proc)

    def kill(self, machine: Machine) -> None:
        """Every program on the machine dies at its next step."""
        self.note(f"{machine.lake.name} is killed")
        others = [p for m in self.machines if m is not machine for p in m.procs]
        for proc in list(machine.procs):
            apart = self.mode != "apart" or self.alone(proc)
            proc.kill = self.rng.choice(("before", "after")) if apart else "before"
            self.run_to_end(proc)
        if self.rng.random() < 0.5:
            self.machines[self.machines.index(machine)] = self.new_machine()
        if not others:  # a long quiet: any lock it held lapses
            self.clock += timedelta(hours=self.rng.choice((0, 1, 4)))

    def may_start(self, machine: Machine) -> list[str]:
        """One program that writes the folder and one that stores it (a loader's --watch) may
        run together; a refresh and a mirror run alone, as in the workflow."""
        kinds = {p.kind for p in machine.procs}
        if not kinds:
            return ["load", "load", "push", "push", "pull", "prune", "mirror", "refresh",
                    "extend"]  # fmt: skip
        return ["push", "prune"] if kinds == {"load"} else ["load"] if kinds <= {
            "push", "prune"} else []  # fmt: skip

    def run(self, steps: int = 400, commands: frozenset[str] | None = None) -> None:
        for _ in range(steps):
            self.clock += timedelta(seconds=self.rng.choice((1, 30)))
            machine = self.rng.choice(self.machines)
            roll = self.rng.random()
            new = [k for k in self.may_start(machine) if commands is None or k in commands]
            if roll < 0.01:
                self.kill(machine)
            elif new and (roll < 0.08 or not machine.procs):
                self.start(machine, self.rng.choice(new))
            elif machine.procs:
                proc = self.rng.choice(machine.procs)
                if self.mode != "apart" or self.alone(proc):
                    self.turn(proc)
        while any(m.procs for m in self.machines):
            for machine in self.machines:
                for proc in list(machine.procs):
                    if self.mode != "apart" or self.alone(proc):
                        self.turn(proc)

    def alone(self, proc: Proc) -> bool:
        """Take the bucket for a command that stores things, if nobody else is storing."""
        if proc.kind in ("load", "pull"):
            return True
        if self.storing is None or self.storing.done:
            self.storing = proc
        return self.storing is proc

    # The rules ----------------------------------------------------------------------------------

    def state(self) -> dict[str, str]:
        raw = self.objects.get(f"{SRC}/{lake_sync.BUNDLE}")
        return json.loads(raw) if raw else {}

    def day_of(self, name: str, marker: str) -> tuple[str, str]:
        """(day, fetch) of a marker whose files are all stored and are that day's."""
        m = json.loads(marker)
        for table, n in m["counts"].items():
            blob = self.objects.get(f"{SRC}/{table}/{name[:5]}.parquet") if n else None
            if "order" not in self.rules:
                continue
            if n and blob is None:
                raise Broken(f"marker before data: part {name[:5]} ({m['params']}) is called "
                             f"finished and its {table} file is not stored")  # fmt: skip
            if blob is not None and json.loads(blob)["params"] != m["params"]:
                raise Broken(f"marker before data: part {name[:5]} is called finished as "
                             f"{m['params']}, its {table} file is {json.loads(blob)}")  # fmt: skip
        return m["params"]["day"], m["build"]

    def check(self, proc: Proc, key: str = "") -> None:
        rel = key.removeprefix(f"{SRC}/")
        if key.startswith(f"{SRC}/_parts/"):
            self.day_of(rel.partition("/")[2], self.objects[key].decode())
        found = dict(self.day_of(k.partition("/")[2], v) for k, v in self.state().items()
                     if k.startswith("_parts/"))  # fmt: skip
        if self.may_replace(proc):
            proc.machine.accepted = True  # once begun, whichever push of this machine ends it
            self.held = found
            return
        if "lost" not in self.rules:
            return
        gone = sorted(set(self.held) - set(found))
        if self.mode == "racing":  # two states written at once: a marker beside the state will do
            gone = [d for d in gone if d not in self.beside_state()]
        if gone:
            raise Broken(f"lost: {proc.name} left {gone} unfinished, which storage held")
        other = sorted(d for d, b in self.held.items() if d in found and found[d] != b)
        if other and self.mode != "racing":
            raise Broken(f"lost: {proc.name} replaced the stored fetch of {other}")
        self.held |= found

    @staticmethod
    def may_replace(proc: Proc) -> bool:
        """An accepted rebuild being stored, whichever push stores it; or a mirror by hand of a
        whole build made with no regard to storage, which is what that command is for."""
        return proc.machine.accepted or proc.by_hand

    def beside_state(self) -> set[str]:
        """Days whose marker and files are stored but which the state does not name."""
        plan = json.loads(self.state().get("_plan.json", "[]"))
        out = set()
        for key, blob in self.objects.items():
            if not key.startswith(f"{SRC}/_parts/"):
                continue
            name = key.rpartition("/")[2]
            m = json.loads(blob)
            if int(name[:5]) < len(plan) and plan[int(name[:5])] == m["params"]:
                try:
                    out.add(self.day_of(name, blob.decode())[0])
                except Broken:
                    continue
        return out

    def settle(self) -> None:
        """Everyone has stopped and every lock has lapsed. Nothing may be stuck."""
        self.clock += timedelta(days=1)
        self.mode = "locks" if self.mode == "locks" else "apart"
        if "stuck" not in self.rules or not any(k.startswith(SRC) for k in self.objects):
            return
        left = [m for m in self.machines if m.src.exists()]
        for machine in [*left, fresh := self.new_machine()]:
            if (machine.src / lake_sync.UNACCEPTED).exists():
                continue  # a refresh that did not finish: nothing of it is ever stored
            self.command(machine, self.pull, "pull")
            if not list((machine.src / "_parts").glob("*.json")):
                # A plan made here with nothing built is kept: do as the pull says.
                (machine.src / lake_sync.PLAN).unlink(missing_ok=True)
                self.command(machine, self.pull, "pull")
            blocked = self.command(machine, self.behind, "check")
            if blocked:
                raise Broken(f"stuck: {machine.lake.name} pulled the state and may not build")
            report = self.command(machine, self.push, "push")
            refused = [*getattr(report, "behind", {}).values(), *report.locked]
            if refused:
                raise Broken(f"stuck: {machine.lake.name} pulled the state and may not store: "
                             f"{refused}")  # fmt: skip
        self.command(fresh, self.build, "load")
        report = self.command(fresh, self.push, "push")
        if [*getattr(report, "behind", {}).values(), *report.locked]:
            raise Broken("stuck: a new machine finished the source and may not store it")
        state = self.state()
        plan = json.loads(state["_plan.json"])
        parts = {k for k in state if k.startswith("_parts/")}
        if "_counts.json" not in state or len(parts) != len(plan):
            raise Broken(f"stuck: {len(parts)} of {len(plan)} days finished after a whole build")

    def command(self, machine: Machine, what: Callable[[Proc], Any], kind: str) -> Any:
        """Run one command to its end with nobody else about."""
        out: list[Any] = []
        name = f"_{kind}{self.made}"
        proc = self.start(machine, name, lambda p: out.append(what(p)))
        proc.kind = kind
        self.run_to_end(proc)
        if proc.error is not None:
            raise Broken(f"stuck: {kind} on {machine.lake.name} failed: {proc.error!r}")
        return out[0]

    def close(self) -> None:
        for machine in self.machines:
            for proc in list(machine.procs):
                proc.kill = "before"
                while not proc.done:
                    proc.go.release()
                    self.back.acquire()
        shutil.rmtree(self.root, ignore_errors=True)
