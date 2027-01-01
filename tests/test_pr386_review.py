"""Review tests for PR #386 (the match gate): each FAILS where the gate is wrong. Invented names;
every street ends in TEST ST."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import match_lanes
from equity.matching import run_gate
from equity.matching.resolve import run
from tests.test_resolve import _addr, _write

STATE = "AK"
DEBTS, MORE = "zz.debts", "zz.more"
OWNERS, OWNERS_B = "zz.parcels", "zz.parcels_b"
N = 12


def _finish(lake: Path) -> None:
    con = duckdb.connect()
    for src in (p for p in lake.iterdir() if p.is_dir()):
        counts = {}
        for t in (p for p in src.iterdir() if p.is_dir()):
            row = con.execute(f"SELECT count(*) FROM '{t.as_posix()}/*.parquet'").fetchone()
            counts[t.name] = row[0] if row else 0
        (src / "_counts.json").write_text(json.dumps(counts))


def _debts(lake: Path, src: str, people: range, doc_type: str = "JUDGMENT_LIEN") -> None:
    d = lake / src
    _write(d / "address" / "0.parquet",
           [_addr(f"{src}a{n}", f"{n} MAIN TEST ST", "10001") for n in people])  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": f"{src}d{n}", "raw_name": f"TESTOWNER ALPHA P{n}", "party_kind": "person",
         "org_name_norm": None, "address_id": f"{src}a{n}"} for n in people])  # fmt: skip
    _write(d / "instrument_party" / "0.parquet", [
        {"instrument_uid": f"{src}i{n}", "party_id": f"{src}d{n}", "role": "debtor"}
        for n in people])  # fmt: skip
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"{src}i{n}", "source_id": src, "doc_type": doc_type,
         "recorded_on": "2026-01-01", "principal_amount": 100.0} for n in people])  # fmt: skip
    _write(d / "instrument_ref" / "0.parquet", [
        {"from_uid": "r-1", "to_uid": f"{src}i-1", "ref_type": "releases"}])  # fmt: skip


def _owners(lake: Path, src: str, holders: dict[int, str]) -> None:
    o = lake / src
    _write(o / "address" / "0.parquet",
           [_addr(f"{src}s{n}", f"{n} MAIN TEST ST", "10001") for n in holders])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [
        {"parcel_uid": f"99001-{n}", "situs_address_id": f"{src}s{n}"}
        for n in holders])  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": f"{src}o{name}", "raw_name": f"TESTOWNER ALPHA {name}",
         "party_kind": "person", "org_name_norm": None, "address_id": f"{src}s{n}"}
        for n, name in holders.items()])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet", [
        {"parcel_uid": f"99001-{n}", "party_id": f"{src}o{name}", "observed_on": "2026-01-01"}
        for n, name in holders.items()])  # fmt: skip


def _people() -> dict[int, str]:
    return {n: f"P{n}" for n in [*range(1, N + 1), *range(101, 101 + N)]}


def _run(lake: Path, derived: Path, owner_sources: list[str], rules: str = "r1") -> Path:
    _finish(lake)
    out = derived / STATE.lower()
    run(lake, out, [DEBTS, MORE], owner_sources)
    summary = json.loads((out / "summary.json").read_text())
    (out / "summary.json").write_text(json.dumps({**summary, "rules_digest": rules}))
    return out


def _spec(monkeypatch: pytest.MonkeyPatch, sources: list[str], spec: dict[str, Any]) -> None:
    monkeypatch.setattr(run_gate, "state_sources", lambda _: sources)
    monkeypatch.setitem(run_gate.STATES, STATE, spec)


# 1. An accepted gap turns ordinary owner turnover anywhere in the run into "source missing".


@pytest.mark.parametrize("gap", ["owner", "bankruptcy"])
def test_an_accepted_gap_does_not_hold_a_run_whose_only_loss_is_a_house_sold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, gap: str
) -> None:
    """The owner lists a never-stored source as an accepted gap (an owner list of another
    county, or a bankruptcy feed). The run's only loss is house 4, sold to someone else in a
    county whose list is whole. Without the gap the same loss passes (owner_changed)."""
    gap_src = OWNERS_B if gap == "owner" else "zz.bk_feed"
    spec: dict[str, Any] = {"debtors": [DEBTS, MORE], "owners": [OWNERS]}
    if gap == "owner":
        spec["owners"] = [OWNERS, OWNERS_B]
    _spec(monkeypatch, [DEBTS, MORE, OWNERS, gap_src], spec)
    monkeypatch.setattr(run_gate, "known_gaps", lambda: {gap_src})

    lake0 = tmp_path / "lake0"
    _debts(lake0, DEBTS, range(1, N + 1))
    _debts(lake0, MORE, range(101, 101 + N))
    _owners(lake0, OWNERS, _people())
    stored = _run(lake0, tmp_path / "stored", [OWNERS])

    lake = tmp_path / "lake"
    _debts(lake, DEBTS, range(1, N + 1))
    _debts(lake, MORE, range(101, 101 + N))
    _owners(lake, OWNERS, {**_people(), 4: "Q4"})
    _run(lake, tmp_path / "derived", [OWNERS])
    r = run_gate.check(STATE, lake, tmp_path / "derived", stored)
    assert r["missing"] == {gap_src: "not in the lake"}
    assert r["known_gaps"] == [gap_src]
    assert sum(r["lost"].values()) == 1
    assert not r["held"], (r["lost"], r["reasons"])
    assert r["lost"]["owner_changed"] == 1, r["lost"]


# 2. An owner list that finished empty loses its matches without holding the run.


def test_an_owner_list_now_empty_holds_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two county owner lists; the second (5 houses) finishes with no rows this week. Its 5
    matches vanish. A debt list that does the same holds the run
    (test_a_finished_source_that_is_now_empty_holds_the_run); an owner list does not."""
    _spec(monkeypatch, [DEBTS, MORE, OWNERS, OWNERS_B],
          {"debtors": [DEBTS, MORE], "owners": [OWNERS, OWNERS_B]})  # fmt: skip
    in_b = range(101, 106)
    a = {n: p for n, p in _people().items() if n not in in_b}
    b = {n: p for n, p in _people().items() if n in in_b}

    lake0 = tmp_path / "lake0"
    _debts(lake0, DEBTS, range(1, N + 1))
    _debts(lake0, MORE, range(101, 101 + N))
    _owners(lake0, OWNERS, a)
    _owners(lake0, OWNERS_B, b)
    stored = _run(lake0, tmp_path / "stored", [OWNERS, OWNERS_B])

    lake = tmp_path / "lake"
    _debts(lake, DEBTS, range(1, N + 1))
    _debts(lake, MORE, range(101, 101 + N))
    _owners(lake, OWNERS, a)
    (lake / OWNERS_B).mkdir()  # its build finished with no rows
    _run(lake, tmp_path / "derived", [OWNERS, OWNERS_B])
    r = run_gate.check(STATE, lake, tmp_path / "derived", stored)
    assert r["missing"] == {}
    assert r["matches"] == [2 * N, 2 * N - len(in_b)]
    assert r["held"], (r["lost"], r["reasons"])


# 3. The first comparison with a run stored before run_debts.parquet holds a run that did not
#    change, when the run has lis pendens (claims.parquet leaves them out).


def test_an_old_stored_run_with_lis_pendens_and_nothing_changed_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _spec(monkeypatch, [DEBTS, MORE, OWNERS], {"debtors": [DEBTS, MORE], "owners": [OWNERS]})

    def lake_at(p: Path) -> Path:
        _debts(p, DEBTS, range(1, N + 1), doc_type="LIS_PENDENS")
        _debts(p, MORE, range(101, 101 + N))
        _owners(p, OWNERS, _people())
        return p

    stored = _run(lake_at(tmp_path / "lake0"), tmp_path / "stored", [OWNERS])
    (stored / "run_debts.parquet").unlink()  # stored before this PR: claims.parquet only
    lake = lake_at(tmp_path / "lake")
    _run(lake, tmp_path / "derived", [OWNERS])
    r = run_gate.check(STATE, lake, tmp_path / "derived", stored)
    assert r["matches"] == [2 * N, 2 * N]
    assert sum(r["lost"].values()) == sum(r["gained"].values()) == 0
    assert not r["held"], r["reasons"]


# 4. The workflow line the PR asks the owner to add, --accept "$ACCEPT", with no input.


def test_an_empty_accept_input_does_not_fail_the_lane(monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[tuple[list[str], list[str]]] = []
    monkeypatch.setattr(
        match_lanes, "run", lambda states, accept=(): ran.append((list(states), list(accept))) or {}
    )
    assert match_lanes.main(["run", "AK", "--accept", ""]) == 0
    assert ran == [(["AK"], [])]


def test_accept_before_the_states_does_not_swallow_them(monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[tuple[list[str], list[str]]] = []
    monkeypatch.setattr(
        match_lanes, "run", lambda states, accept=(): ran.append((list(states), list(accept))) or {}
    )
    match_lanes.main(["run", "--accept", "UT", "AK", "UT"])
    assert ran == [(["AK", "UT"], ["UT"])]
