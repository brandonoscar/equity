"""equity.match_lanes: several match runs on one machine, sharing what they download."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from equity import match_lanes
from equity.matching.resolve import STATES, state_sources

NATIONAL = "us.courtlistener.bankruptcy_dockets"


def test_plan_has_every_run_once_with_neighbours_together() -> None:
    lanes = match_lanes.plan(sorted(STATES))
    assert len(lanes) == match_lanes.LANES
    assert " ".join(lanes).split() == sorted(STATES)
    assert match_lanes.plan(["TX-HARRIS", "AK"]) == ["AK", "TX-HARRIS"]
    assert match_lanes.plan([]) == []


def test_no_lane_has_more_downloading_than_its_time() -> None:
    assert set(match_lanes.DOWNLOAD_MINUTES) <= set(STATES)
    minutes = [match_lanes._minutes(x.split()) for x in match_lanes.plan(sorted(STATES))]
    assert max(minutes) < match_lanes.LANE_MINUTES


def test_a_long_run_is_not_put_with_others_when_a_machine_is_free() -> None:
    assert match_lanes.plan(["AK", "AL", "NY", "OH"], lanes=3) == ["AK AL", "NY", "OH"]


def test_plan_command_checks_names(capsys: pytest.CaptureFixture[str]) -> None:
    assert match_lanes.main(["plan", "UT", "AK"]) == 0
    assert json.loads(capsys.readouterr().out) == ["AK", "UT"]
    with pytest.raises(SystemExit):
        match_lanes.main(["plan", "NOPE"])


class Machine:
    """Stands in for the commands: a download writes only what is missing, as pull-parts does."""

    def __init__(self, lake: Path, derived: Path, fail: str = "") -> None:
        self.lake, self.derived, self.fail = lake, derived, fail
        self.downloaded: list[str] = []
        self.matched: list[str] = []
        self.pushed: list[str] = []
        self.steps: list[str] = []

    def __call__(self, cmd: list[str], seconds: float) -> int:
        if "pull-parts" in cmd:
            sources = cmd[cmd.index("pull-parts") + 1 : cmd.index("--tables")]
            for s in sources:
                if not (self.lake / s).exists():
                    self.downloaded.append(s)
                    (self.lake / s).mkdir(parents=True)
            assert {p.name for p in self.lake.iterdir()} == set(sources)
        elif "equity.lake_pack" in cmd:
            assert set(cmd[cmd.index("--lake") + 2 :]) == {p.name for p in self.lake.iterdir()}
            self.steps.append("pack")
            return 1 if self.fail == "pack" else 0
        elif "equity.matching.crossstate" in cmd:
            self.steps.append(f"lookup {cmd[cmd.index('--run') - 1]}")
            return 1 if self.fail == "lookup" and "pull" in cmd else 0
        elif cmd[-1] == f"derived/{match_lanes.FOLDER}":
            self.steps.append("store lookup")
        elif "push-dir" in cmd:
            self.pushed.append(cmd[-1])
            self.steps.append("upload")
        elif "equity.matching.decisions" in cmd:
            self.steps.append(" ".join(cmd[cmd.index("join") :]))
            return 1 if self.fail == "join" else 0
        elif "equity.matching.run_gate" in cmd:
            self.steps.append("accept" if "--accept" in cmd else "check")
            return match_lanes.HELD if self.fail == "gate" and "--accept" not in cmd else 0
        else:
            state = cmd[cmd.index("--state") + 1]
            if state == self.fail:
                return 1
            self.matched.append(state)
            self.steps.append("match")
            out = self.derived / state.lower()
            out.mkdir(parents=True)
            (out / "summary.json").write_text('{"n": 1}')
        return 0


def test_a_shared_source_is_downloaded_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    lake, derived = tmp_path / "lake", tmp_path / "derived"
    m = Machine(lake, derived)
    states = ["TX-BEXAR", "TX-COLLIN", "UT"]
    assert all(NATIONAL in state_sources(s) for s in states)
    assert match_lanes.run(states, lake, derived, m) == {}
    assert m.downloaded.count(NATIONAL) == 1
    assert m.downloaded.count("tx.statewide.parcels") == 1
    assert m.matched == states
    assert m.pushed == ["derived/tx-bexar", "derived/tx-collin", "derived/ut"]
    assert summary.read_text().count("###") == 3
    assert not list(derived.iterdir())


def test_decisions_are_joined_before_the_match_and_before_the_upload(tmp_path: Path) -> None:
    m = Machine(tmp_path / "lake", tmp_path / "derived")
    assert match_lanes.run(["AK"], m.lake, m.derived, m) == {}
    join = f"join --run ak --derived {m.derived}"
    assert m.steps == ["pack", "lookup pull", join, "match", "lookup build",
                       "store lookup", join, "check", "upload"]  # fmt: skip


def test_a_held_run_is_not_uploaded_unless_a_person_accepts_it(tmp_path: Path) -> None:
    m = Machine(tmp_path / "lake", tmp_path / "derived", fail="gate")
    failed = match_lanes.run(["AK", "UT"], m.lake, m.derived, m, accept=["UT"])
    assert list(failed) == ["AK"]
    assert "held, not uploaded" in failed["AK"]
    assert m.pushed == ["derived/ut"]


def test_accept_takes_one_list_of_runs_being_run(monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[tuple[list[str], list[str]]] = []
    monkeypatch.setattr(
        match_lanes, "run", lambda states, accept=(): ran.append((list(states), list(accept))) or {}
    )
    assert match_lanes.main(["run", "AK", "UT", "--accept", "AK, UT"]) == 0
    assert ran == [(["AK", "UT"], ["AK", "UT"])]
    with pytest.raises(SystemExit):  # a run not in this lane: a typo, not a pass
        match_lanes.main(["run", "AK", "--accept", "UT"])


def test_files_that_could_not_be_packed_stop_the_run(tmp_path: Path) -> None:
    m = Machine(tmp_path / "lake", tmp_path / "derived", fail="pack")
    failed = match_lanes.run(["AK"], m.lake, m.derived, m)
    assert failed == {"AK": "packing small files failed (exit 1)"}
    assert (m.matched, m.pushed) == ([], [])


def test_a_run_without_the_owner_lookup_stops(tmp_path: Path) -> None:
    m = Machine(tmp_path / "lake", tmp_path / "derived", fail="lookup")
    failed = match_lanes.run(["AK"], m.lake, m.derived, m)
    assert failed == {"AK": "reading the owner lookup failed (exit 1)"}
    assert (m.matched, m.pushed) == ([], [])


def test_a_log_that_cannot_be_read_stops_the_upload(tmp_path: Path) -> None:
    m = Machine(tmp_path / "lake", tmp_path / "derived", fail="join")
    failed = match_lanes.run(["AK"], m.lake, m.derived, m)
    assert failed == {"AK": "reading the stored decisions failed (exit 1)"}
    assert (m.matched, m.pushed) == ([], [])


def test_a_failed_run_is_reported_and_the_next_still_runs(tmp_path: Path) -> None:
    m = Machine(tmp_path / "lake", tmp_path / "derived", fail="AK")
    failed = match_lanes.run(["AK", "UT"], m.lake, m.derived, m)
    assert failed == {"AK": "match failed (exit 1)"}
    assert m.matched == ["UT"]
    assert m.pushed == ["derived/ut"]


def test_runs_the_machine_has_no_time_for_are_reported(tmp_path: Path) -> None:
    now = [0.0]

    def slow(cmd: list[str], seconds: float) -> int:
        now[0] += match_lanes.LANE_MINUTES * 60
        return 0

    failed = match_lanes.run(["AK", "UT"], tmp_path / "l", tmp_path / "d", slow, lambda: now[0])
    assert "UT" in failed
    assert "not started" in failed["UT"]


def test_a_command_over_its_time_is_stopped() -> None:
    assert match_lanes._step(["sleep", "5"], 0.1) == 124
    assert match_lanes._step(["true"], 5) == 0


def test_the_command_prints_each_failed_run_and_exits_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(match_lanes, "run", lambda states, accept=(): {"AK": "held"})
    assert match_lanes.main(["run", "AK", "UT"]) == 1
    assert "::error::AK: held" in capsys.readouterr().out
    monkeypatch.setattr(match_lanes, "run", lambda states, accept=(): {})
    assert match_lanes.main(["run", "AK"]) == 0
