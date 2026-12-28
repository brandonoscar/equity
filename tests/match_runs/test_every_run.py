"""Every match run, start to finish, on seven planted cases (tests/match_runs/world.py), with the
run's own settings. config/match_floors.yaml holds per-rule floors that cannot fall."""

from __future__ import annotations

import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity.matching import resolve
from tests.match_runs import world

FLOORS = Path(__file__).resolve().parents[2] / "config" / "match_floors.yaml"
RUNS = sorted(resolve.STATES)


def _one(run: str) -> dict[str, Any]:
    start = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        lake, out = Path(tmp) / "lake", Path(tmp) / "out"
        planted = world.plant(run, lake)
        world.run_match(run, lake, out)
        got = world.outcomes(out, planted)
    return {"planted": planted, "got": got, "seconds": time.monotonic() - start}


def problems(planted: dict[str, Any], got: dict[str, dict[str, Any]]) -> list[str]:
    """What the run got wrong on its planted cases ([] when nothing)."""
    bad: list[str] = []

    def want(case: str, rule: str, parcel: str, owner: str | None, amount: float) -> None:
        g = got[case]
        if (g["decision"], g["rule"], g["parcel"]) != ("auto", rule, parcel):
            bad.append(f"{case}: want auto {rule} on {parcel}, got {g}")
        elif owner is not None and g["owner"] != owner:
            bad.append(f"{case}: matched owner {g['owner']}, want {owner}")
        if g["open_amount"] != amount:
            bad.append(f"{case}: open amount {g['open_amount']}, want {amount}")

    want("true_match", "person_name_address", "T101", "true_match-o0", 5000.0)
    want("joint", "person_name_address", "T606", "joint-o1", 10000.0)
    if "parcel_on_lien" in planted["cases"]:
        want("parcel_on_lien", "lien_names_parcel", "T505", None, 9000.0)
    if "old_parcel" in planted["cases"]:
        want("old_parcel", "lien_names_parcel", "T808", None, 12000.0)
    if got["namesake"]["decision"] == "auto":
        bad.append(f"namesake: auto match {got['namesake']}")
    for case in ("released", "vacated"):
        if got[case]["open_amount"]:
            bad.append(f"{case}: {got[case]['open_amount']} still open")
    return bad


@pytest.fixture(scope="module")
def results() -> dict[str, dict[str, Any]]:
    with ProcessPoolExecutor(max_workers=4) as pool:
        return dict(zip(RUNS, pool.map(_one, RUNS), strict=True))


@pytest.mark.parametrize("run", RUNS)
def test_run_gets_its_planted_cases_right(run: str, results: dict[str, dict[str, Any]]) -> None:
    r = results[run]
    assert problems(r["planted"], r["got"]) == [], (run, r["planted"]["debts"])
    limit = yaml.safe_load(FLOORS.read_text())["seconds_per_run"]
    assert r["seconds"] < limit, f"{run} took {r['seconds']:.1f}s, limit {limit}s"


@pytest.mark.xfail(strict=True, reason="the matcher has no rule refusing a creditor named as "
                   "the debtor (docs/match_runs.md); remove this mark when it does")  # fmt: skip
def test_no_run_matches_the_creditor_named_as_debtor(results: dict[str, dict[str, Any]]) -> None:
    matched = [run for run, r in results.items() if r["got"]["creditor"]["decision"] == "auto"]
    assert matched == []


def test_rule_floors_hold_and_cannot_fall(results: dict[str, dict[str, Any]]) -> None:
    floors = yaml.safe_load(FLOORS.read_text())["floors"]
    assert set(floors) == {"true_match", "parcel_on_lien", "old_parcel", "joint"}
    for case, f in floors.items():
        set_up = sum(case in r["planted"]["cases"] for r in results.values())
        fired = sum(case in r["planted"]["cases"] and r["got"][case]["decision"] == "auto"
                    and r["got"][case]["rule"] == f["rule"] for r in results.values())  # fmt: skip
        assert f["runs"] >= set_up, f"{case}: floor {f['runs']} under the {set_up} runs set up"
        assert fired >= f["runs"], f"{case}: {f['rule']} fired in {fired} runs, floor {f['runs']}"


def test_every_run_is_tested() -> None:
    floors = yaml.safe_load(FLOORS.read_text())["floors"]
    assert floors["true_match"]["runs"] == len(RUNS) == floors["joint"]["runs"]


@pytest.mark.parametrize("broken", ["names", "parcel_on_lien", "releases"])
def test_a_broken_rule_fails(broken: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Each check catches its rule breaking: person_name_address that never fires, a run that
    stops reading the parcel on the lien, releases that are never read."""
    run = "OH"
    assert resolve.STATES[run].get("parcel_on_lien")
    if broken == "names":
        rule = "AND d.addr_key IS NOT NULL AND d.addr_key IN (o.mail_key, o.situs_key)\nUNION ALL"
        assert resolve.MATCH_SQL.index(rule) < resolve.MATCH_SQL.index("'org_name_address'")
        broke = resolve.MATCH_SQL.replace(rule, "AND false\nUNION ALL", 1)
        monkeypatch.setattr(resolve, "MATCH_SQL", broke)
    elif broken == "parcel_on_lien":
        real_run = world.run_match

        def without(r: str, lake: Path, out: Path) -> dict[str, object]:
            monkeypatch.setitem(resolve.STATES, r, {**resolve.STATES[r], "parcel_on_lien": False})
            return real_run(r, lake, out)

        monkeypatch.setattr(world, "run_match", without)
    else:
        real = world.plant

        def no_refs(r: str, lake: Path) -> dict[str, Any]:
            planted = real(r, lake)
            for f in (lake / planted["debts"] / "instrument_ref").glob("*.parquet"):
                f.unlink()
            return planted

        monkeypatch.setattr(world, "plant", no_refs)
    r = _one(run)
    assert problems(r["planted"], r["got"]) != [], broken


def test_an_old_parcel_number_follows_its_renumbering_link(monkeypatch: pytest.MonkeyPatch) -> None:
    """No run reads parcel links with parcel_on_lien yet (floor 0): OH with a link source added
    shows the case works the day one does."""
    run = "OH"
    monkeypatch.setitem(resolve.STATES, run, {**resolve.STATES[run], "links": ["oh.test.links"]})
    r = _one(run)
    assert "old_parcel" in r["planted"]["cases"]
    assert problems(r["planted"], r["got"]) == []
    assert r["got"]["old_parcel"]["parcel"] == "T808"


def test_the_unbroken_run_has_no_problems() -> None:
    """The broken-rule tests' run, unbroken: their failures come from the break."""
    r = _one("OH")
    assert problems(r["planted"], r["got"]) == []
