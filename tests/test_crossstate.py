"""Owners elsewhere: a debtor reaches property in another state, and in another run's counties."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.matching import crossstate, resolve
from equity.matching.resolve import run

from .test_resolve import _write

HOME = {"line1": "1 ELM ST", "city": "TESTVILLE", "state": "TX", "zip5": "75001"}
Lot = tuple[str, str, dict[str, Any], dict[str, Any]]  # parcel, owner name, mailing, situs


def _roll(lake: Path, source: str, lots: list[Lot]) -> None:
    f = lake / source
    _write(f / "address" / "0.parquet", [
        {"address_id": f"{source}{kind}{n}", **a}
        for n, (_, _, mail, situs) in enumerate(lots) for kind, a in (("m", mail), ("s", situs))
    ])  # fmt: skip
    _write(f / "party" / "0.parquet", [
        {"party_id": f"{source}{n}", "raw_name": name,
         "party_kind": "org" if name.endswith("LLC") else "person",
         "org_name_norm": name if name.endswith("LLC") else None, "address_id": f"{source}m{n}"}
        for n, (_, name, _, _) in enumerate(lots)])  # fmt: skip
    _write(f / "owner_snapshot" / "0.parquet", [
        {"parcel_uid": p, "party_id": f"{source}{n}"}
        for n, (p, *_) in enumerate(lots)])  # fmt: skip
    _write(f / "parcel" / "0.parquet", [
        {"parcel_uid": p, "situs_address_id": f"{source}s{n}"}
        for n, (p, *_) in enumerate(lots)])  # fmt: skip
    _write(f / "parcel_assessment" / "0.parquet", [
        {"parcel_uid": p, "tax_year": 2025, "appraised_total": 90000.0, "assessed_value": None}
        for p, *_ in lots])  # fmt: skip
    (f / "_counts.json").write_text(json.dumps({"party": len(lots)}))


def _at(line1: str | None, city: str, state: str | None, zip5: str | None) -> dict[str, Any]:
    return {"line1": line1, "city": city, "state": state, "zip5": zip5}


@pytest.fixture
def lake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Two Texas runs that each read one county's roll, and a Florida one. The debtor lives in
    the first Texas county and owns there, in the second one and in Florida."""
    lk = tmp_path / "lake"
    d = lk / "tx.t.debts"
    _write(d / "address" / "0.parquet", [{"address_id": "a1", **HOME}])
    _write(d / "party" / "0.parquet", [
        {"party_id": "d1", "raw_name": "ANN TESTOWNER", "party_kind": "person",
         "org_name_norm": None, "address_id": "a1"}])  # fmt: skip
    _write(d / "instrument_party" / "0.parquet",
           [{"instrument_uid": "i1", "party_id": "d1", "role": "debtor"}])  # fmt: skip
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": "i1", "source_id": "tx.t.debts", "doc_type": "JUDGMENT_LIEN",
         "recorded_on": "2025-01-01", "principal_amount": 10.0}])  # fmt: skip
    lot = _at("9 LAKE RD", "FARTOWN", "TX", "79001")
    _roll(lk, "tx.one.parcels", [("48001-1", "TESTOWNER ANN", HOME, HOME)])
    _roll(lk, "tx.two.parcels", [
        ("48002-1", "TESTOWNER ANN", HOME, lot),
        ("48002-2", "TESTOWNER RAY", _at("2 OAK ST", "FARTOWN", "TX", "79001"), lot),
        # the roll prints no mailing state: a Texas owner of a Texas lot
        ("48002-3", "ANN TESTOWNER", _at("1 Elm Street", "TESTVILLE", None, "75001"), lot),
    ])  # fmt: skip
    beach = _at("7 BEACH RD", "TESTTOWN", "FL", "33001")
    _roll(lk, "fl.t.parcels", [
        ("12086-1", "TESTOWNER ANN", {**HOME, "line1": "1 Elm Street"}, beach),
        ("12086-2", "TESTOWNER RAY", beach, beach),
        ("12086-3", "TESTOWNER KIM", _at("5 PINE ST", "TESTBURG", None, "75099"), beach),
    ])  # fmt: skip
    monkeypatch.setattr(resolve, "STATES", {
        "TX-ONE": {"debtors": ["tx.t.debts"], "owners": ["tx.one.parcels"]},
        "TX-TWO": {"debtors": [], "owners": ["tx.two.parcels"]},
        "FL": {"debtors": [], "owners": ["fl.t.parcels"]}})  # fmt: skip
    return lk


def _lookup(lake: Path, out: Path) -> Path:
    for name in resolve.STATES:
        crossstate.build(lake, out, name)
    return out


def _matches(out: Path) -> list[tuple[Any, ...]]:
    return duckdb.sql(
        "SELECT parcel_uid, rule_id, decision, owner_basis "
        f"FROM '{out.as_posix()}/matches.parquet' ORDER BY 1"
    ).fetchall()


def test_each_source_is_filed_under_the_states_it_reaches(lake: Path, tmp_path: Path) -> None:
    out = _lookup(lake, tmp_path / "lookup")
    rows = {s: e["rows"] for s, e in crossstate.entries(out).items()}
    # A lot mailed to a Texas ZIP with no state printed reaches Texas like one that says so.
    # Florida is one run, so a Floridian's Florida lot is in no other run's way.
    assert rows == {"fl.t.parcels": {"TX": 2}, "tx.one.parcels": {"TX": 1},
                    "tx.two.parcels": {"TX": 3}}  # fmt: skip
    assert [p.name for p in crossstate.files(out, "TX", ["tx.one.parcels"])] == [
        "fl.t.parcels.parquet", "tx.two.parcels.parquet"]  # fmt: skip
    assert crossstate.files(out, "FL", ["fl.t.parcels"]) == []


def test_a_zip_prefix_is_in_one_state() -> None:
    states = crossstate.zip_states()
    assert len(set(states.values())) == 51  # 50 states and DC
    assert (states["841"], states["021"], states["100"]) == ("UT", "MA", "NY")
    assert "090" not in states  # military mail


def test_a_debtor_reaches_property_in_another_state_and_another_runs_county(
    lake: Path, tmp_path: Path
) -> None:
    alone = tmp_path / "alone"
    run(lake, alone, ["tx.t.debts"], ["tx.one.parcels"])
    assert _matches(alone) == [("48001-1", "person_name_address", "auto", "roll")]
    out = tmp_path / "out"
    lookup = _lookup(lake, tmp_path / "lookup")
    run(lake, out, ["tx.t.debts"], ["tx.one.parcels"], out_of_state=(lookup, "TX"))
    assert _matches(out) == [
        ("12086-1", "person_name_address", "auto", "out_of_state"),
        ("48001-1", "person_name_address", "auto", "roll"),
        ("48002-1", "person_name_address", "auto", "elsewhere_in_state"),
        ("48002-3", "person_name_address", "auto", "elsewhere_in_state")]  # fmt: skip
    people = duckdb.sql(f"SELECT parcels, parcel_value FROM '{out.as_posix()}/people.parquet'")
    assert people.fetchall() == [(4, 360000.0)]  # each parcel's value comes with it
    # Owners who can meet no debtor of the run stay out of it.
    summary = json.loads((out / "summary.json").read_text())
    assert summary["owner_parties"] == 4


def test_a_run_without_the_lookup_stops(
    lake: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Regression: no job built the lookup, and every run went on without it and said nothing."""
    with pytest.raises(FileNotFoundError, match="no owner lookup"):
        run(lake, tmp_path / "o", ["tx.t.debts"], ["tx.one.parcels"],
            out_of_state=(tmp_path / "nowhere", "TX"))  # fmt: skip
    lookup = _lookup(lake, tmp_path / "lookup")
    (lookup / "TX" / "fl.t.parcels.parquet").unlink()
    with pytest.raises(FileNotFoundError, match="lacks 1 files of TX"):
        crossstate.files(lookup, "TX", [])


def test_the_match_command_stops_without_the_lookup(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["--state", "NY", "--lake", str(tmp_path / "lake"), "--out", str(tmp_path / "out")]
    assert resolve.main(args) == 2
    assert "no owner lookup" in capsys.readouterr().err
    assert resolve.main([*args, "--without-lookup"]) == 0
    summary = json.loads((tmp_path / "out" / "ny" / "summary.json").read_text())
    assert summary["owner_lookup"] is None


def test_a_source_not_whole_keeps_last_weeks_part(lake: Path, tmp_path: Path) -> None:
    before = _lookup(lake, tmp_path / "before")
    (lake / "tx.two.parcels" / "_counts.json").unlink()
    done = crossstate.build(lake, tmp_path / "now", "TX-TWO", before=before)
    assert done == {"tx.two.parcels": {"rows": {"TX": 3}, "not_built": "its build did not finish"}}
    assert not (tmp_path / "now" / "TX").exists()  # nothing to store over the old file
    assert crossstate.build(lake, tmp_path / "first", "TX-TWO")["tx.two.parcels"]["rows"] == {}


def test_coverage_names_the_sources_never_built(lake: Path, tmp_path: Path) -> None:
    out = tmp_path / "lookup"
    crossstate.build(lake, out, "FL")
    assert crossstate.coverage(out) == {
        "sources": 1, "not_built": [],
        "never_built": ["tx.one.parcels", "tx.two.parcels"]}  # fmt: skip


class Bucket:
    """Storage as a dict: {key: bytes}."""

    def __init__(self, folder: Path, prefix: str) -> None:
        self.held = {f"{prefix}/{p.relative_to(folder).as_posix()}": p.read_bytes()
                     for p in folder.rglob("*") if p.is_file()}  # fmt: skip
        self.read: list[str] = []

    def list_dir(self, prefix: str) -> tuple[dict[str, int], list[str]]:
        below = [k[len(prefix):] for k in self.held if k.startswith(prefix)]  # fmt: skip
        return ({n: len(self.held[prefix + n]) for n in below if "/" not in n},
                sorted({n.split("/")[0] for n in below if "/" in n}))  # fmt: skip

    def download(self, key: str) -> bytes:
        self.read.append(key)
        return self.held[key]


def test_a_run_downloads_only_its_states_files(lake: Path, tmp_path: Path) -> None:
    prefix = f"derived/{crossstate.FOLDER}"
    bucket: Any = Bucket(_lookup(lake, tmp_path / "lookup"), prefix)
    got = tmp_path / "got"
    assert crossstate.pull(bucket, "TX-ONE", got) == 2
    assert not [k for k in bucket.read if "tx.one.parcels" in k]
    assert len(crossstate.files(got, "TX", ["tx.one.parcels"])) == 2
    bucket.read.clear()
    assert crossstate.pull(bucket, "TX-ONE", got) == 2  # again on the same machine
    assert all("/_built/" in k for k in bucket.read)
    assert crossstate.pull(bucket, "FL", tmp_path / "fl") == 0


def test_the_first_build_downloads_one_source_at_a_time(
    lake: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored, scratch = lake, tmp_path / "scratch"
    seen: list[list[str]] = []

    def fetch(_: Any, to: Path, sources: list[str], tables: list[str]) -> int:
        import shutil

        shutil.copytree(stored / sources[0], to / sources[0])
        seen.append(sorted(p.name for p in to.iterdir()))
        return 1

    monkeypatch.setattr(crossstate, "pull_parts", fetch)
    store: Any = object()
    done = crossstate.build(scratch, tmp_path / "out", "FL", ["fl.t.parcels", "tx.two.parcels"],
                            store=store)  # fmt: skip
    assert seen == [["fl.t.parcels"], ["tx.two.parcels"]]
    assert list(scratch.iterdir()) == []
    assert {s: e["rows"] for s, e in done.items()} == {
        "fl.t.parcels": {"TX": 2}, "tx.two.parcels": {"TX": 3}}  # fmt: skip


def test_a_lookup_lot_keeps_its_value_when_the_latest_year_gives_none(
    lake: Path, tmp_path: Path
) -> None:
    """The lookup picks a lot's value by the run's own rule (resolve.py parcel_value): the
    latest year that gives a value, and in it an appraisal before an assessment."""
    _write(lake / "fl.t.parcels" / "parcel_assessment" / "0.parquet", [
        {"parcel_uid": "12086-1", "tax_year": 2026, "appraised_total": None,
         "assessed_value": None},
        {"parcel_uid": "12086-1", "tax_year": 2025, "appraised_total": None,
         "assessed_value": 30000.0},
        {"parcel_uid": "12086-1", "tax_year": 2025, "appraised_total": 90000.0,
         "assessed_value": None},
    ])  # fmt: skip
    out = tmp_path / "out"
    lookup = _lookup(lake, tmp_path / "lookup")
    run(lake, out, ["tx.t.debts"], ["tx.one.parcels"], out_of_state=(lookup, "TX"))
    people = duckdb.sql(f"SELECT parcels, parcel_value FROM '{out.as_posix()}/people.parquet'")
    assert people.fetchall() == [(4, 360000.0)]


def test_the_command_builds_a_run_and_names_the_sources_it_could_not_build(
    lake: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    out = tmp_path / "lookup"
    args = ["build", "--run", "TX-TWO", "--lake", str(lake), "--out", str(out)]
    assert crossstate.main(args) == 0
    said = capsys.readouterr().out
    assert said.startswith("TX-TWO: ") and " owner records from 1 sources" in said
    assert "not built" not in said
    # A source whose build fails is named, and the rest of the run still builds.
    real = crossstate.build

    def failing(*a: Any, **k: Any) -> dict[str, dict[str, Any]]:
        done = real(*a, **k)
        return {**done, "zz.broken": {"rows": {}, "not_built": "no files"}}

    monkeypatch.setattr(crossstate, "build", failing)
    assert crossstate.main(args) == 0
    assert "  not built: zz.broken: no files" in capsys.readouterr().out


def test_the_command_will_not_build_from_storage_into_a_full_lake(lake: Path) -> None:
    with pytest.raises(SystemExit) as stop:
        crossstate.main(["build", "--run", "TX-ONE", "--lake", str(lake), "--from-storage"])
    assert stop.value.code == 2  # --from-storage deletes what it reads


def test_the_command_pulls_a_runs_lookup_or_says_what_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(resolve, "STATES", {"TX-ONE": {"debtors": [], "owners": []}})
    monkeypatch.setattr(crossstate, "Store", lambda **_: object())
    monkeypatch.setattr(crossstate, "pull", lambda store, run, out: 7)
    args = ["pull", "--run", "TX-ONE", "--out", str(tmp_path / "lookup")]
    assert crossstate.main(args) == 0
    assert capsys.readouterr().out == "TX-ONE: 7 files of the owner lookup\n"

    def missing(store: object, run: str, out: Path) -> int:
        raise FileNotFoundError("no owner lookup stored yet")

    monkeypatch.setattr(crossstate, "pull", missing)
    assert crossstate.main(args) == 1
    assert "no owner lookup stored yet" in capsys.readouterr().err
