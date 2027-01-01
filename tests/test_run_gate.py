"""The gate between a match run and its upload, each cause broken on purpose. Invented names."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.matching import explain_changes, run_gate
from equity.matching.resolve import run
from tests.test_resolve import _addr, _write

STATE = "AK"
DEBTS, MORE, OWNERS = "zz.debts", "zz.more", "zz.parcels"
N = 12  # debtors per source


def _finish(lake: Path) -> None:
    """Write each source's finished-build marker, as a build does."""
    con = duckdb.connect()
    for src in (p for p in lake.iterdir() if p.is_dir()):
        counts = {}
        for t in (p for p in src.iterdir() if p.is_dir()):
            row = con.execute(f"SELECT count(*) FROM '{t.as_posix()}/*.parquet'").fetchone()
            counts[t.name] = row[0] if row else 0
        (src / "_counts.json").write_text(json.dumps(counts))


def _debts(lake: Path, src: str, people: range, released: frozenset[int] = frozenset(),
           street: str = "MAIN ST") -> None:  # fmt: skip
    d = lake / src
    _write(d / "address" / "0.parquet",
           [_addr(f"{src}a{n}", f"{n} {street}", "10001") for n in people])  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": f"{src}d{n}", "raw_name": f"TESTOWNER P{n}", "party_kind": "person",
         "org_name_norm": None, "address_id": f"{src}a{n}"} for n in people])  # fmt: skip
    _write(d / "instrument_party" / "0.parquet", [
        {"instrument_uid": f"{src}i{n}", "party_id": f"{src}d{n}", "role": "debtor"}
        for n in people])  # fmt: skip
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"{src}i{n}", "source_id": src, "doc_type": "JUDGMENT_LIEN",
         "recorded_on": "2026-01-01", "principal_amount": 100.0} for n in people])  # fmt: skip
    _write(d / "instrument_ref" / "0.parquet", [
        {"from_uid": f"r{n}", "to_uid": f"{src}i{n}", "ref_type": "releases"}
        for n in [*released, -1]])  # fmt: skip


def _owners(lake: Path, holders: dict[int, str], seen: str = "2026-01-01") -> None:
    o = lake / OWNERS
    _write(o / "address" / "0.parquet",
           [_addr(f"s{n}", f"{n} MAIN ST", "10001") for n in holders])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [
        {"parcel_uid": f"99001-{n}", "situs_address_id": f"s{n}"} for n in holders])  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": f"o{name}", "raw_name": f"TESTOWNER {name}", "party_kind": "person",
         "org_name_norm": None, "address_id": f"s{n}"} for n, name in holders.items()])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet", [
        {"parcel_uid": f"99001-{n}", "party_id": f"o{name}", "observed_on": seen}
        for n, name in holders.items()])  # fmt: skip


def _match(lake: Path, derived: Path, rules: str = "r1") -> Path:
    """Run the match; returns its folder (derived/ak)."""
    _finish(lake)
    out = derived / STATE.lower()
    run(lake, out, [DEBTS, MORE], [OWNERS])
    summary = json.loads((out / "summary.json").read_text())
    (out / "summary.json").write_text(json.dumps({**summary, "rules_digest": rules}))
    return out


def _lake(path: Path, **change: Any) -> Path:
    """Two debt lists of N debtors who each own the house they live in, with one thing changed."""
    _debts(path, DEBTS, change.get("people", range(1, N + 1)),
           change.get("released", frozenset()))  # fmt: skip
    if "more" not in change:
        _debts(path, MORE, range(101, 101 + N))
    owners = {n: f"P{n}" for n in [*range(1, N + 1), *range(101, 101 + N)]}
    _owners(path, {**owners, **change.get("owners", {})})
    return path


@pytest.fixture
def stored(tmp_path: Path) -> Path:
    return _match(_lake(tmp_path / "lake0"), tmp_path / "stored")


@pytest.fixture(autouse=True)
def _one_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run_gate, "state_sources", lambda _: [DEBTS, MORE, OWNERS])
    monkeypatch.setitem(run_gate.STATES, STATE, {"debtors": [DEBTS, MORE], "owners": [OWNERS]})


def _check(tmp_path: Path, stored: Path, lake: Path, rules: str = "r1") -> dict[str, Any]:
    _match(lake, tmp_path / "derived", rules)
    return run_gate.check(STATE, lake, tmp_path / "derived", stored)


def _only(cause: str, n: int) -> dict[str, int]:
    return {**dict.fromkeys(explain_changes.CAUSES, 0), cause: n}


def test_the_same_data_passes_with_nothing_changed(tmp_path: Path, stored: Path) -> None:
    r = _check(tmp_path, stored, _lake(tmp_path / "lake"))
    assert (r["held"], r["reasons"], r["matches"]) == (False, [], [2 * N, 2 * N])
    assert sum(r["lost"].values()) == sum(r["gained"].values()) == 0


def test_a_missing_source_holds_the_run(tmp_path: Path, stored: Path) -> None:
    """Regression: with a debt source gone, its matches vanished and nothing said so."""
    r = _check(tmp_path, stored, _lake(tmp_path / "lake", more=None))
    assert r["held"]
    assert r["lost"] == _only("source_missing", N)
    assert f"needed source {MORE}: not in the lake" in r["reasons"]
    out = tmp_path / "derived" / "ak" / "match_changes.parquet"
    assert duckdb.sql(f"SELECT DISTINCT change, cause, source_id FROM '{out}'").fetchall() == [
        ("lost", "source_missing", MORE)]  # fmt: skip


def test_a_source_back_again_is_a_gain_under_the_same_cause(tmp_path: Path) -> None:
    short = _match(_lake(tmp_path / "lake0", more=None), tmp_path / "stored")
    r = _check(tmp_path, short, _lake(tmp_path / "lake"))
    assert (r["held"], r["gained"]) == (False, _only("source_missing", N))


def test_a_missing_owner_source_is_the_cause_not_the_owner(tmp_path: Path, stored: Path) -> None:
    lake = _lake(tmp_path / "lake")
    for f in lake.glob(f"{OWNERS}/*/*.parquet"):
        f.unlink()
    out = tmp_path / "derived" / "ak"
    run(lake, out, [DEBTS, MORE], [OWNERS])
    r = run_gate.check(STATE, lake, tmp_path / "derived", stored)
    assert r["lost"] == _only("source_missing", 2 * N)
    assert r["held"]


def test_an_accepted_owner_gap_still_holds_when_it_loses_its_matches(
    tmp_path: Path, stored: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run_gate, "known_gaps", lambda: {OWNERS})
    lake = _lake(tmp_path / "lake")
    for f in lake.glob(f"{OWNERS}/*/*.parquet"):
        f.unlink()
    run(lake, tmp_path / "derived" / "ak", [DEBTS, MORE], [OWNERS])
    r = run_gate.check(STATE, lake, tmp_path / "derived", stored)
    assert r["lost"] == _only("source_missing", 2 * N)
    assert f"{2 * N} matches lost with their owners' source: {OWNERS}" in r["reasons"]
    assert r["held"]


def test_a_finished_source_that_is_now_empty_holds_the_run(tmp_path: Path, stored: Path) -> None:
    lake = _lake(tmp_path / "lake", more=None)
    (lake / MORE).mkdir()
    _match(lake, tmp_path / "derived")
    r = run_gate.check(STATE, lake, tmp_path / "derived", stored)
    assert r["missing"] == {}
    assert f"{N} matches lost with their source: {MORE}" in r["reasons"]


def test_a_record_gone_and_a_new_record(tmp_path: Path, stored: Path) -> None:
    r = _check(tmp_path, stored, _lake(tmp_path / "lake", people=range(2, N + 2),
                                       owners={N + 1: f"P{N + 1}"}))  # fmt: skip
    assert (r["lost"], r["gained"]) == (_only("record_gone", 1), _only("record_gone", 1))
    assert not r["held"]


def test_a_debt_closed(tmp_path: Path, stored: Path) -> None:
    r = _check(tmp_path, stored, _lake(tmp_path / "lake", released=frozenset({3})))
    assert (r["lost"], r["held"]) == (_only("debt_closed", 1), False)


def test_an_owner_changed(tmp_path: Path, stored: Path) -> None:
    """House 4 is sold to someone else, under changed rules: it is still the owner."""
    r = _check(tmp_path, stored, _lake(tmp_path / "lake", owners={4: "Q4"}), rules="r2")
    assert (r["lost"], r["held"]) == (_only("owner_changed", 1), False)


def test_a_rule_changed(
    tmp_path: Path, stored: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # fmt: skip
    """The same data, matched by rules that no longer accept a shared name and address."""
    from equity.matching import resolve

    sql = resolve.MATCH_SQL.replace("d.addr_key IN (o.mail_key, o.situs_key)", "false")
    monkeypatch.setattr(
        resolve, "MATCH_SQL", sql.replace("d.zip5 IN (o.mail_zip", "NULL IN (o.mail_zip")
    )
    r = _check(tmp_path, stored, _lake(tmp_path / "lake"), rules="r2")
    assert r["lost"] == _only("rule_changed", 2 * N)
    assert r["held"]
    assert f"matches fell from {2 * N} to 0" in r["reasons"]


def test_half_the_matches_of_one_source_gone_holds_the_run(tmp_path: Path, stored: Path) -> None:
    r = _check(tmp_path, stored, _lake(tmp_path / "lake", people=range(1, 5)))
    assert r["reasons"] == [f"matches of source {DEBTS} fell from {N} to 4"]


def test_an_unfinished_build_and_a_table_without_its_file_hold_the_run(tmp_path: Path) -> None:
    lake = _lake(tmp_path / "lake")
    _finish(lake)
    (lake / MORE / "_counts.json").unlink()
    (lake / DEBTS / "party" / "0.parquet").unlink()
    assert run_gate.absent(lake, [DEBTS, MORE, OWNERS]) == {
        DEBTS: "no file for party", MORE: "its build did not finish"}  # fmt: skip


def test_the_first_run_is_published_only_when_whole(tmp_path: Path) -> None:
    lake = _lake(tmp_path / "lake", more=None)
    _match(lake, tmp_path / "derived")
    assert run_gate.check(STATE, lake, tmp_path / "derived", None)["held"]
    r = run_gate.check(STATE, lake, tmp_path / "derived", None, accept=True)
    assert (r["held"], r["accepted"], len(r["reasons"])) == (False, True, 1)
    _debts(lake, MORE, range(101, 101 + N))
    _match(lake, tmp_path / "derived")
    assert not run_gate.check(STATE, lake, tmp_path / "derived", None)["held"]


def test_a_paused_source_never_stored_is_not_needed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held = "wa.courts.superior_judgments"  # enabled: false until the owner rules on its terms
    lake = _lake(tmp_path / "lake")
    monkeypatch.setattr(run_gate, "state_sources", lambda _: [DEBTS, MORE, OWNERS, held])
    _match(lake, tmp_path / "derived")
    r = run_gate.check(STATE, lake, tmp_path / "derived", None)
    assert (r["held"], r["paused"]) == (False, [held])


def test_an_accepted_gap_passes_until_it_loses_a_match(
    tmp_path: Path, stored: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run_gate.known_gaps() == set()  # the file the project ships accepts none
    monkeypatch.setattr(run_gate, "known_gaps", lambda: {MORE})
    lake = _lake(tmp_path / "lake", more=None)
    _match(lake, tmp_path / "derived")
    assert not run_gate.check(STATE, lake, tmp_path / "derived", None)["held"]
    r = run_gate.check(STATE, lake, tmp_path / "derived", stored)
    assert f"{N} matches lost with their source: {MORE}" in r["reasons"]
    assert r["held"]


def test_a_run_stored_before_the_debts_file_is_compared_by_its_claims(
    tmp_path: Path, stored: Path
) -> None:
    (stored / explain_changes.RUN_DEBTS).unlink()
    r = _check(tmp_path, stored, _lake(tmp_path / "lake", released=frozenset({3}), more=None))
    assert r["lost"] == {**_only("source_missing", N), "debt_closed": 1}


def _forget_sources(stored: Path) -> Path:
    """As a run stored with only its matches and counts: Ohio's of 2026-11-23."""
    for name in (explain_changes.RUN_DEBTS, explain_changes.RUN_OWNERS, "claims.parquet"):
        (stored / name).unlink(missing_ok=True)
    return stored


def test_a_stored_run_that_never_said_its_lists_does_not_hold_a_good_one(
    tmp_path: Path, stored: Path
) -> None:
    # 5 of the 24 debts are gone from the lists: an ordinary week.
    lake = _lake(tmp_path / "lake", people=range(6, N + 1))
    r = _check(tmp_path, _forget_sources(stored), lake, rules="r2")
    assert r["reasons"] == []
    assert r["stored_without_source"] == 5
    assert r["by_source"] == {DEBTS: [N - 5, N - 5], MORE: [N, N], "unknown": [5, 0]}
    assert "5 stored matches are on debts no list has this week" in run_gate.text(r)


def test_it_is_held_when_a_list_is_now_empty(tmp_path: Path, stored: Path) -> None:
    lake = _lake(tmp_path / "lake", more=None)
    (lake / MORE).mkdir()
    _match(lake, tmp_path / "derived", "r2")
    (lake / MORE / "_counts.json").write_text('{"instrument": 0}')
    r = run_gate.check(STATE, lake, tmp_path / "derived", _forget_sources(stored))
    assert r["held"]
    assert any(f"{N} stored matches" in x and MORE in x for x in r["reasons"])


def test_it_is_held_when_most_of_its_debts_are_gone(tmp_path: Path, stored: Path) -> None:
    lake = _lake(tmp_path / "lake", people=range(1001, 1001 + N))
    _debts(lake, MORE, range(2001, 2001 + N))
    r = _check(tmp_path, _forget_sources(stored), lake, rules="r2")
    assert f"{2 * N} of {2 * N} stored matches are on debts no list has this week" in r["reasons"]


def test_the_command_reads_storage_and_exits_3_when_held(
    tmp_path: Path,
    stored: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    class Bucket:
        def __init__(self, **_: object) -> None: ...

        def list_dir(self, prefix: str) -> tuple[dict[str, int], list[str]]:
            assert prefix == "derived/ak/"
            return {p.name: 1 for p in stored.iterdir() if p.is_file()}, []

        def download(self, key: str) -> bytes:
            return (stored / key.rsplit("/", 1)[1]).read_bytes()

    monkeypatch.setattr(run_gate, "Store", Bucket)
    lake = _lake(tmp_path / "lake", more=None)
    _match(lake, tmp_path / "derived")
    args = ["--run", STATE, "--lake", str(lake), "--derived", str(tmp_path / "derived")]
    assert run_gate.main(args) == run_gate.HELD
    said = capsys.readouterr().out
    assert "AK: HELD" in said
    assert "TESTOWNER" not in said
    assert run_gate.main([*args, "--accept"]) == 0


@pytest.mark.parametrize(
    ("lookup", "why"),
    [(None, "matched without the owner lookup (--without-lookup)"),
     ({"never_built": ["zz.a"]}, "the owner lookup lacks 1 owner sources never built into it"),
     ({"never_built": []}, None)],
)  # fmt: skip
def test_a_run_without_the_whole_owner_lookup_is_held(
    tmp_path: Path, lookup: dict[str, list[str]] | None, why: str | None
) -> None:
    lake = _lake(tmp_path / "lake")
    out = _match(lake, tmp_path / "derived")
    summary = json.loads((out / "summary.json").read_text())
    (out / "summary.json").write_text(json.dumps({**summary, "owner_lookup": lookup}))
    r = run_gate.check(STATE, lake, tmp_path / "derived", None)
    assert r["reasons"] == ([why] if why else [])


def test_a_first_run_with_nothing_stored_says_so_and_writes_the_step_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class Empty:
        def __init__(self, **_: object) -> None: ...

        def list_dir(self, prefix: str) -> tuple[dict[str, int], list[str]]:
            return {}, []

        def download(self, key: str) -> bytes:  # pragma: no cover - nothing is listed
            raise AssertionError(key)

    monkeypatch.setattr(run_gate, "Store", Empty)
    step = tmp_path / "step.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(step))
    lake = _lake(tmp_path / "lake")
    _match(lake, tmp_path / "derived")
    args = ["--run", STATE, "--lake", str(lake), "--derived", str(tmp_path / "derived")]
    assert run_gate.main(args) == 0  # a whole first run is published
    said = capsys.readouterr().out
    assert "no stored run to compare with" in said
    assert "no stored run to compare with" in step.read_text()


def test_an_old_run_with_neither_debts_file_compares_with_no_debts(tmp_path: Path) -> None:
    con = duckdb.connect()
    assert not explain_changes._debts(con, "old_debts", tmp_path)
    assert con.execute("SELECT count(*) FROM old_debts").fetchone() == (0,)


def test_a_run_stored_before_the_owners_file_still_blames_a_missing_owner_source(
    tmp_path: Path, stored: Path
) -> None:
    (stored / explain_changes.RUN_OWNERS).unlink(missing_ok=True)
    lake = _lake(tmp_path / "lake")
    for f in lake.glob(f"{OWNERS}/*/*.parquet"):
        f.unlink()
    run(lake, tmp_path / "derived" / "ak", [DEBTS, MORE], [OWNERS])
    r = run_gate.check(STATE, lake, tmp_path / "derived", stored)
    assert r["lost"] == _only("source_missing", 2 * N)
    assert r["held"]
