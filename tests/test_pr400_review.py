"""Adversarial tests for PR 400 (owners elsewhere). Invented names; streets end in TEST ST.

Each test states what the PR claims and what should hold; a failure is a reproduced defect.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.matching import crossstate, resolve, run_gate
from equity.matching.resolve import run

from .test_crossstate import _at, _roll
from .test_resolve import _write

HOME = {"line1": "1 ELM TEST ST", "city": "TESTVILLE", "state": "TX", "zip5": "75001"}


def _debts(lake: Path, source: str, name: str, home: dict[str, Any],
           kind: str = "person", org: str | None = None) -> None:  # fmt: skip
    d = lake / source
    _write(d / "address" / "0.parquet", [{"address_id": f"{source}a1", **home}])
    _write(d / "party" / "0.parquet", [
        {"party_id": f"{source}d1", "raw_name": name, "party_kind": kind,
         "org_name_norm": org, "address_id": f"{source}a1"}])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"{source}i1", "party_id": f"{source}d1", "role": "debtor"}],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"{source}i1", "source_id": source, "doc_type": "JUDGMENT_LIEN",
         "recorded_on": "2025-01-01", "principal_amount": 10.0}])  # fmt: skip


def _lookup(lake: Path, out: Path) -> Path:
    for name in resolve.STATES:
        crossstate.build(lake, out, name)
    return out


def _matches(out: Path) -> list[tuple[Any, ...]]:
    return duckdb.sql(
        "SELECT parcel_uid, rule_id, decision, owner_basis "
        f"FROM '{out.as_posix()}/matches.parquet' ORDER BY 1, 2"
    ).fetchall()


# 1. A foreign mailing address whose postal code looks like a US ZIP is routed into a US state.
def test_a_foreign_mailing_address_is_not_routed_into_a_us_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A Texas lot whose bill goes to Tokyo (state printed 'TO', postal code 10601) is filed
    under New York by the ZIP fallback, and a New York debtor of the same name in ZIP 10601
    then gets a person_name_zip (B) match to a stranger's Texas lot."""
    lk = tmp_path / "lake"
    _debts(
        lk,
        "ny.t.debts",
        "KENJI TESTOWNER",
        {"line1": "5 MAPLE TEST ST", "city": "TESTPLAINS", "state": "NY", "zip5": "10601"},
    )
    lot = _at("9 LAKE TEST ST", "FARTOWN", "TX", "79001")
    _roll(
        lk,
        "tx.t.parcels",
        [("48001-1", "TESTOWNER KENJI", _at("1-2-3 TEST ST", "MINATO KU", "TO", "10601"), lot)],
    )
    _roll(lk, "ny.t.parcels", [("36001-1", "TESTOWNER OTHER", lot, lot)])
    monkeypatch.setattr(resolve, "STATES", {
        "NY": {"debtors": ["ny.t.debts"], "owners": ["ny.t.parcels"]},
        "TX": {"debtors": [], "owners": ["tx.t.parcels"]}})  # fmt: skip
    out = _lookup(lk, tmp_path / "lookup")
    rows = crossstate.entries(out)["tx.t.parcels"]["rows"]
    got = tmp_path / "out"
    run(lk, got, ["ny.t.debts"], ["ny.t.parcels"], out_of_state=(out, "NY"))
    assert (rows, _matches(got)) == ({}, [])


# 2. A source whose first build was not whole is never in the lookup, yet the gate passes.
def test_a_source_never_in_the_lookup_holds_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PR: '#386's check also holds a run whose lookup never included some source.' A source not
    whole at its first build gets an entry {'rows': {}, 'not_built': ...}; coverage() then does
    not list it under never_built, and run_gate holds only on never_built."""
    lk = tmp_path / "lake"
    _debts(lk, "tx.t.debts", "ANN TESTOWNER", HOME)
    _roll(lk, "tx.one.parcels", [("48001-1", "TESTOWNER ANN", HOME, HOME)])
    _roll(
        lk,
        "fl.t.parcels",
        [("12086-1", "TESTOWNER ANN", HOME, _at("7 BEACH TEST ST", "TESTTOWN", "FL", "33001"))],
    )
    (lk / "fl.t.parcels" / "_counts.json").unlink()  # its build did not finish
    monkeypatch.setattr(resolve, "STATES", {
        "TX": {"debtors": ["tx.t.debts"], "owners": ["tx.one.parcels"]},
        "FL": {"debtors": [], "owners": ["fl.t.parcels"]}})  # fmt: skip
    out = _lookup(lk, tmp_path / "lookup")
    cov = crossstate.coverage(out)
    assert cov["not_built"] == ["fl.t.parcels"]
    # The FL source has never contributed a row, so TX's lookup never included it:
    assert "fl.t.parcels" in cov["never_built"], cov


# 3. A manifest of a run that no longer exists keeps its sources in every run's matching.
def test_a_source_no_run_reads_any_more_is_not_loaded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Docstring: 'Only files named here are read, so an old one is never picked up.' But
    entries() reads every _built/<RUN>.json in storage, and nothing removes the manifest of a run
    taken out of STATES (renamed, split, or a source dropped by the owner)."""
    lk = tmp_path / "lake"
    _debts(lk, "tx.t.debts", "ANN TESTOWNER", HOME)
    _roll(lk, "tx.one.parcels", [("48001-1", "TESTOWNER OTHER", HOME, HOME)])
    _roll(
        lk,
        "fl.old.parcels",
        [("12086-1", "TESTOWNER ANN", HOME, _at("7 BEACH TEST ST", "TESTTOWN", "FL", "33001"))],
    )
    monkeypatch.setattr(resolve, "STATES", {
        "TX": {"debtors": ["tx.t.debts"], "owners": ["tx.one.parcels"]},
        "FL-OLD": {"debtors": [], "owners": ["fl.old.parcels"]}})  # fmt: skip
    out = _lookup(lk, tmp_path / "lookup")
    # The FL-OLD run is removed from the configuration; its manifest stays in the lookup.
    monkeypatch.setattr(resolve, "STATES", {
        "TX": {"debtors": ["tx.t.debts"], "owners": ["tx.one.parcels"]}})  # fmt: skip
    assert crossstate.files(out, "TX", ["tx.one.parcels"]) == []


# 4. Owners of an in-state lot mailed out of state are missing for the state's other runs.
def test_another_runs_lot_mailed_out_of_state_is_found_at_its_property_address(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A row reaches one state only: its mailing state, or its parcel's state. So a Texas lot
    in a list only TX-TWO reads, whose bill goes to Oklahoma, is not in TX/<source>.parquet, and
    TX-ONE's debtor living at that lot (person_name_address on the property address, auto when
    TX-TWO's list is read directly) is never matched."""
    lk = tmp_path / "lake"
    _debts(lk, "tx.t.debts", "ANN TESTOWNER", HOME)
    _roll(
        lk,
        "tx.one.parcels",
        [
            (
                "48001-1",
                "TESTOWNER OTHER",
                _at("3 OAK TEST ST", "TESTVILLE", "TX", "75001"),
                _at("3 OAK TEST ST", "TESTVILLE", "TX", "75001"),
            )
        ],
    )
    _roll(
        lk,
        "tx.two.parcels",
        [("48002-1", "TESTOWNER ANN", _at("8 PINE TEST ST", "TESTCITY", "OK", "73001"), HOME)],
    )
    monkeypatch.setattr(resolve, "STATES", {
        "TX-ONE": {"debtors": ["tx.t.debts"], "owners": ["tx.one.parcels"]},
        "TX-TWO": {"debtors": [], "owners": ["tx.two.parcels"]}})  # fmt: skip
    direct = tmp_path / "direct"
    run(lk, direct, ["tx.t.debts"], ["tx.one.parcels", "tx.two.parcels"])
    assert _matches(direct) == [("48002-1", "person_name_address", "auto", "roll")]
    out = _lookup(lk, tmp_path / "lookup")
    via = tmp_path / "via"
    run(lk, via, ["tx.t.debts"], ["tx.one.parcels"], out_of_state=(out, "TX"))
    assert [m[:3] for m in _matches(via)] == [("48002-1", "person_name_address", "auto")]


# 5. The same lot under another source's parcel id is added again: its value counts twice.
def test_a_lot_the_runs_own_list_holds_is_not_added_again_under_another_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """NY-NYC-LIENSALE reads ny.statewide.parcels and ny.nyc.parcels; the lookup now adds
    ny.local_rolls.parcels ('elsewhere_in_state'), which holds the same lots under other parcel
    ids (Albany County in the local index: 111,025 of 113,851 local-roll lots share a property
    street line with a statewide lot; no parcel_uid in common). The debtor's lot is then two
    matches and its value is counted twice in people.parquet."""
    lk = tmp_path / "lake"
    _debts(
        lk,
        "ny.t.debts",
        "ANN TESTOWNER",
        {"line1": "1 ELM TEST ST", "city": "TESTVILLE", "state": "NY", "zip5": "12201"},
    )
    home = _at("1 ELM TEST ST", "TESTVILLE", "NY", "12201")
    _roll(lk, "ny.statewide.parcels", [("36001-0100000000001", "TESTOWNER ANN", home, home)])
    _roll(lk, "ny.local_rolls.parcels", [("36001-010100-1.-1-1", "TESTOWNER ANN", home, home)])
    monkeypatch.setattr(
        resolve,
        "STATES",
        {
            "NY": {
                "debtors": ["ny.t.debts"],
                "owners": ["ny.local_rolls.parcels", "ny.statewide.parcels"],
            },
            "NY-LIENSALE": {"debtors": ["ny.t.debts"], "owners": ["ny.statewide.parcels"]},
        },
    )
    before = tmp_path / "before"
    run(lk, before, ["ny.t.debts"], ["ny.statewide.parcels"])
    was = duckdb.sql(f"SELECT parcels, parcel_value FROM '{before.as_posix()}/people.parquet'")
    assert was.fetchall() == [(1, 90000.0)]
    out = _lookup(lk, tmp_path / "lookup")
    now = tmp_path / "now"
    run(lk, now, ["ny.t.debts"], ["ny.statewide.parcels"], out_of_state=(out, "NY"))
    got = duckdb.sql(f"SELECT parcels, parcel_value FROM '{now.as_posix()}/people.parquet'")
    assert got.fetchall() == [(1, 90000.0)], _matches(now)


# 6. A joint owner reachable by name and ZIP is never loaded (the filter reads the raw name).
def test_a_joint_owner_elsewhere_meets_the_debtor_by_name_and_zip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Read directly, 'TESTOWNER ANN & TESTOWNER RAY' is split into its people and ANN meets
    the debtor by name and ZIP (person_name_zip, review). Through the lookup the row is kept only
    if name_key of the whole raw string meets a debtor, so the same owner is never loaded."""
    lk = tmp_path / "lake"
    _debts(lk, "tx.t.debts", "ANN TESTOWNER", HOME)
    _roll(lk, "tx.one.parcels", [("48001-1", "TESTOWNER OTHER", HOME, HOME)])
    beach = _at("7 BEACH TEST ST", "TESTTOWN", "FL", "33001")
    _roll(
        lk,
        "fl.t.parcels",
        [
            (
                "12086-1",
                "TESTOWNER ANN & TESTOWNER RAY",
                _at("40 CEDAR TEST ST", "TESTVILLE", "TX", "75001"),
                beach,
            )
        ],
    )
    monkeypatch.setattr(resolve, "STATES", {
        "TX": {"debtors": ["tx.t.debts"], "owners": ["tx.one.parcels"]},
        "FL": {"debtors": [], "owners": ["fl.t.parcels"]}})  # fmt: skip
    direct = tmp_path / "direct"
    run(lk, direct, ["tx.t.debts"], ["tx.one.parcels", "fl.t.parcels"])
    want = [m[:3] for m in _matches(direct) if m[0] == "12086-1"]
    assert want == [("12086-1", "person_name_zip", "review")]
    out = _lookup(lk, tmp_path / "lookup")
    via = tmp_path / "via"
    run(lk, via, ["tx.t.debts"], ["tx.one.parcels"], out_of_state=(out, "TX"))
    assert [m[:3] for m in _matches(via) if m[0] == "12086-1"] == want


# 7. The run that builds a new source is held for it, though it reads that source itself.
def test_a_run_is_not_held_for_its_own_new_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """resolve.main writes coverage(last week's lookup) into the summary; a source just added to
    a run is never_built there until that run's own build step, so the gate holds the very run
    that reads the source directly (its own matching misses nothing)."""
    lk = tmp_path / "lake"
    _roll(lk, "zz.parcels", [("02020-1", "TESTOWNER ANN", HOME, HOME)])
    monkeypatch.setattr(resolve, "STATES", {"AK": {"debtors": [], "owners": ["zz.parcels"]}})
    lookup = _lookup(lk, tmp_path / "lookup")
    _roll(lk, "zz.new.parcels", [("02020-2", "TESTOWNER RAY", HOME, HOME)])
    monkeypatch.setattr(resolve, "STATES", {
        "AK": {"debtors": [], "owners": ["zz.parcels", "zz.new.parcels"]}})  # fmt: skip
    derived = tmp_path / "derived"
    out = derived / "ak"
    run(lk, out, [], ["zz.parcels", "zz.new.parcels"], out_of_state=(lookup, "AK"))
    summary = json.loads((out / "summary.json").read_text())
    summary["owner_lookup"] = crossstate.coverage(lookup)  # as resolve.main writes it
    (out / "summary.json").write_text(json.dumps(summary))
    monkeypatch.setattr(run_gate, "state_sources", lambda _: ["zz.parcels", "zz.new.parcels"])
    monkeypatch.setitem(run_gate.STATES, "AK", resolve.STATES["AK"])
    for s in ("zz.parcels", "zz.new.parcels"):
        (lk / s / "_counts.json").write_text(json.dumps({"party": 1}))
    report = run_gate.check("AK", lk, derived, None)
    assert report["reasons"] == [], report["reasons"]


# 6b. The same for a joint debtor: debtor name variants are made after the lookup is filtered.
def test_a_joint_debtor_meets_an_owner_elsewhere_by_name_and_zip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lk = tmp_path / "lake"
    _debts(lk, "tx.t.debts", "ANN TESTOWNER & RAY TESTOWNER", HOME)
    _roll(lk, "tx.one.parcels", [("48001-1", "TESTOWNER OTHER", HOME, HOME)])
    beach = _at("7 BEACH TEST ST", "TESTTOWN", "FL", "33001")
    _roll(
        lk,
        "fl.t.parcels",
        [("12086-1", "TESTOWNER ANN", _at("40 CEDAR TEST ST", "TESTVILLE", "TX", "75001"), beach)],
    )
    monkeypatch.setattr(resolve, "STATES", {
        "TX": {"debtors": ["tx.t.debts"], "owners": ["tx.one.parcels"]},
        "FL": {"debtors": [], "owners": ["fl.t.parcels"]}})  # fmt: skip
    direct = tmp_path / "direct"
    run(lk, direct, ["tx.t.debts"], ["tx.one.parcels", "fl.t.parcels"])
    want = [m[:3] for m in _matches(direct) if m[0] == "12086-1"]
    assert want == [("12086-1", "person_name_zip", "review")]
    out = _lookup(lk, tmp_path / "lookup")
    via = tmp_path / "via"
    run(lk, via, ["tx.t.debts"], ["tx.one.parcels"], out_of_state=(out, "TX"))
    assert [m[:3] for m in _matches(via) if m[0] == "12086-1"] == want
