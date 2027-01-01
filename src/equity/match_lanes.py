"""The weekly match, several runs to a machine, so a file they all read is downloaded once.

Every run (a STATES key of equity.matching.resolve) reads the national bankruptcy dockets, 9.8 GB,
and other national lists. With a machine per run, each was downloaded once per run. Storage
charges for every download.

    python -m equity.match_lanes plan [STATE ...]   the runs in at most LANES groups, as JSON
    python -m equity.match_lanes run STATE ...      match one group, one run after another

After each download, tables of thousands of small files are packed into a few (equity.lake_pack):
read as they are, Ohio's and Pennsylvania's court tables ran the machine out of memory.

Before each run, the sources it does not read are deleted, so the disk never holds more than one
run needs. A run that fails or takes too long does not stop the ones after it; the exit status is
1 when any failed or was not started.

Each run also rebuilds its part of the owner lookup from the lists it has just downloaded, for the
next week's runs. The very first lookup has to be built before (equity.matching.crossstate build
--from-storage, once per run): without it every run stops at "reading the owner lookup".

A run whose data is incomplete or whose matches collapsed is held: the last good result stays in
storage (equity.matching.run_gate says why). Once a person has read the reasons,
`run STATE --accept STATE` publishes it.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

LANES = 8
RUN_MINUTES = 150  # New York, the longest, takes 47 minutes plus its download
LANE_MINUTES = 330  # GitHub ends a job at 360
HELD = 3  # equity.matching.run_gate's exit status for a run that must not be uploaded

FOLDER = "_national/owners_elsewhere"  # equity.matching.crossstate, in derived/

# Minutes each long run spent downloading on 2026-12-21 (Actions run 50778706763, 12 files at a
# time; it is 48 now). Only their size against each other matters, to share the runs out.
DOWNLOAD_MINUTES = {
    "CO": 45, "FL": 141, "IN": 169, "MA": 56, "MN": 43, "MS-HARRISON": 85, "NY": 211,
    "PA": 61, "SC": 43, "TX-BEXAR": 66, "UT": 49,
}  # fmt: skip
OTHER_MINUTES = 14  # the average of the runs not listed

Step = Callable[[list[str], float], int]


def _minutes(names: Sequence[str]) -> int:
    return sum(DOWNLOAD_MINUTES.get(name, OTHER_MINUTES) for name in names)


def plan(states: Sequence[str], lanes: int = LANES) -> list[str]:
    """The runs in order, cut into at most `lanes` groups so that the longest group takes as few
    minutes as it can. Cut by number of runs, one machine had 449 minutes of downloads and another
    160. Neighbours stay together: the runs of one state (TX-BEXAR, TX-COLLIN...) share its parcel
    list."""
    names = sorted(set(states))
    limit = max((_minutes([name]) for name in names), default=0)
    while True:
        groups: list[list[str]] = []
        for name in names:
            if groups and _minutes([*groups[-1], name]) <= limit:
                groups[-1].append(name)
            else:
                groups.append([name])
        if len(groups) <= lanes:
            return [" ".join(group) for group in groups]
        limit += 1


def keep_only(lake: Path, sources: Sequence[str]) -> list[str]:
    """Delete the lake's sources that are not in `sources`; returns their names."""
    gone = sorted(p.name for p in lake.glob("*") if p.is_dir() and p.name not in set(sources))
    for name in gone:
        shutil.rmtree(lake / name)
    return gone


def _step(cmd: list[str], seconds: float) -> int:
    """Run a command, its output hidden from the log only for the matcher (it prints counts that
    go to the job summary instead)."""
    quiet = "equity.matching.resolve" in cmd
    try:
        return subprocess.run(  # noqa: S603 - fixed commands
            cmd, timeout=seconds, check=False, stdout=subprocess.DEVNULL if quiet else None
        ).returncode
    except subprocess.TimeoutExpired:
        print(f"stopped after {seconds / 60:.0f} minutes", file=sys.stderr)
        return 124


def _summary(state: str, file: Path) -> None:
    out = os.environ.get("GITHUB_STEP_SUMMARY")
    if out and file.exists():
        with Path(out).open("a") as fh:
            fh.write(f"### {state}\n```json\n{file.read_text()}\n```\n")


def run(
    states: Sequence[str],
    lake: Path = Path("data/lake"),
    derived: Path = Path("data/derived"),
    step: Step = _step,
    clock: Callable[[], float] = time.monotonic,
    accept: Sequence[str] = (),
) -> dict[str, str]:
    """Match each run in turn. Returns {run: why} for those that did not finish."""
    from equity.matching.resolve import TABLES_READ, state_sources

    failed: dict[str, str] = {}
    started = clock()
    for state in states:
        left = LANE_MINUTES * 60 - (clock() - started)
        if left <= 0:
            failed[state] = "not started: the machine's time was up"
            continue
        end = clock() + min(RUN_MINUTES * 60, left)
        sources, name, out = state_sources(state), state.lower(), derived / state.lower()
        keep_only(lake, sources)
        py = [sys.executable, "-m"]
        # The stored decision log, before matching and again before the upload replaces it: a
        # person's decisions are kept, those saved while the match ran included.
        join = [*py, "equity.matching.decisions", "join", "--run", name, "--derived", str(derived)]
        lookup = derived / FOLDER  # last week's owner lookup; this run's part of the next one
        part = derived / "_lookup_part"
        cross = [*py, "equity.matching.crossstate"]
        for what, cmd in (
            ("download", [*py, "equity.lake_sync", "--lake", str(lake), "pull-parts", *sources,
                          "--tables", *TABLES_READ]),
            ("packing small files", [*py, "equity.lake_pack", "--lake", str(lake), *sources]),
            ("reading the owner lookup", [*cross, "pull", "--run", state, "--out", str(lookup)]),
            ("reading the stored decisions", join),
            ("match", [*py, "equity.matching.resolve", "--state", state, "--lake", str(lake),
                       "--out", str(derived)]),
            ("this run's part of the owner lookup",
             [*cross, "build", "--run", state, "--lake", str(lake), "--out", str(part),
              "--before", str(lookup)]),
            ("storing the owner lookup",
             [*py, "equity.lake_sync", "push-dir", str(part), f"derived/{FOLDER}"]),
            ("keeping the stored decisions", join),
            ("the check against the stored run",
             [*py, "equity.matching.run_gate", "--run", state, "--lake", str(lake),
              "--derived", str(derived), *(["--accept"] if state in accept else [])]),
            ("upload", [*py, "equity.lake_sync", "push-dir", str(out), f"derived/{name}"]),
        ):  # fmt: skip
            code = step(cmd, max(end - clock(), 1))
            if code:
                failed[state] = (
                    "held, not uploaded: its data is incomplete or its matches collapsed"
                    if code == HELD and "equity.matching.run_gate" in cmd
                    else f"{what} failed (exit {code})"
                )
                break
        else:
            _summary(state, out / "summary.json")
        print(f"{state}: {failed.get(state, 'done')}", flush=True)
        shutil.rmtree(out, ignore_errors=True)
        shutil.rmtree(part, ignore_errors=True)
        shutil.rmtree(derived / "_gate", ignore_errors=True)  # run_gate has read it
    shutil.rmtree(derived / FOLDER, ignore_errors=True)  # kept until now: Texas's runs share it
    return failed


def main(argv: list[str] | None = None) -> int:
    from equity.matching.resolve import STATES

    ap = argparse.ArgumentParser(prog="equity.match_lanes")
    ap.add_argument("cmd", choices=("plan", "run"))
    ap.add_argument("states", nargs="*", metavar="STATE")
    # One value, so it cannot swallow the states after it; empty (a workflow input left blank)
    # accepts none.
    ap.add_argument("--accept", default="", metavar="STATES",
                    help="comma- or space-separated runs to publish even if held: a person has "
                         "read the reasons; each must also be one of the states run")  # fmt: skip
    # Intermixed: Python 3.12 reads no states after an option that follows the command.
    args = ap.parse_intermixed_args(argv)
    accept = args.accept.replace(",", " ").split()
    unknown = sorted({*args.states, *accept} - set(STATES))
    if unknown:
        ap.error(f"not STATES keys: {', '.join(unknown)}")
    if extra := sorted(set(accept) - set(args.states)):
        ap.error(f"--accept names runs not being run: {', '.join(extra)}")
    if args.cmd == "plan":
        print(json.dumps(plan(args.states or sorted(STATES))))
        return 0
    failed = run(args.states, accept=accept)
    for state, why in failed.items():
        print(f"::error::{state}: {why}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
