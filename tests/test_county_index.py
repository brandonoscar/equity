"""One county's index from storage (equity.county_index), on a tiny made-up lake kept in memory."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from equity import county_index as ci
from equity.search import search
from equity.search_coverage import Registered
from equity.search_index import (
    COUNTY_TABLE,
    ExportRefusedError,
    FileSource,
    RemoteSource,
    connect,
    export,
)
from equity.search_index import build as build_index
from tests.test_search_index import MemStore, _party, _write

BUTLER, WARREN = "42019", "42123"
ROLL, COURT, STATE, BIZ = (
    "pa.butler.parcels", "pa.butler.civil_judgments", "pa.statewide.parcels", "pa.dos.business",
)  # fmt: skip
KNOWN = {
    s: Registered(s, st, fips, "x")
    for s, st, fips in (
        (ROLL, "PA", BUTLER),
        (COURT, "PA", BUTLER),
        ("pa.butler.gone", "PA", BUTLER),
        (STATE, "PA", ""),
        (BIZ, "PA", ""),
        ("pa.warren.parcels", "PA", WARREN),
        ("ny.statewide.parcels", "NY", ""),
    )
}


def _owner(pid: str, uid: str, sid: str) -> dict[str, Any]:
    return {"party_id": pid, "parcel_uid": uid, "observed_on": "2026-11-01",
            "source_id": sid, "superseded_at": None}  # fmt: skip


def _parcel(uid: str, sid: str) -> dict[str, Any]:
    return {"parcel_uid": uid, "jurisdiction": uid[:5], "parid_raw": uid[6:],
            "situs_address_id": None, "source_id": sid, "superseded_at": None}  # fmt: skip


class Bucket(MemStore):
    """The lake bucket: MemStore plus what RemoteSource asks of a real Store."""

    base_url, bucket = "mem", "lake"
    retries: int = 0
    log: Any = None

    def __init__(self) -> None:
        super().__init__()
        self.read: list[str] = []

    def __replace__(self, **_kw: Any) -> Bucket:
        return self

    def download(self, key: str) -> bytes:
        if key.endswith(".parquet"):
            self.read.append(key)
        return super().download(key)

    def add(self, lake: Path, sid: str, state: dict[str, Any]) -> None:
        """Store a source of a local lake with its state bundle."""
        for f in (lake / sid).glob("*/*.parquet"):
            self.objects[f"{sid}/{f.parent.name}/{f.name}"] = f.read_bytes()
        self.objects[f"{sid}/_state.json"] = json.dumps(
            {k: json.dumps(v) for k, v in state.items()}).encode()  # fmt: skip


@pytest.fixture
def bucket(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Bucket:
    monkeypatch.setattr("dataclasses.replace", lambda store, **_kw: store)
    lake, b = tmp_path / "lake", Bucket()
    _write(lake, ROLL, "party", [_party("o1", "TESTOWNER, ALMA", "unknown", ROLL)])
    _write(lake, ROLL, "owner_snapshot", [_owner("o1", "42019-1", ROLL)])
    _write(lake, ROLL, "parcel", [_parcel("42019-1", ROLL)])
    b.add(lake, ROLL, {"_counts.json": {"party": 1, "owner_snapshot": 1, "parcel": 1}})
    _write(lake, COURT, "party", [_party("d1", "TESTOWNER ALMA", "unknown", COURT)])
    _write(lake, COURT, "court_case", [
        {"case_uid": "c1", "court_id": "x", "case_number_raw": "T-1", "case_type": "civil",
         "filed_on": "2025-01-02", "status": "open", "source_id": COURT, "superseded_at": None},
    ])  # fmt: skip
    _write(lake, COURT, "case_party", [
        {"case_uid": "c1", "party_id": "d1", "role": "defendant", "source_id": COURT,
         "superseded_at": None}])  # fmt: skip
    _write(lake, COURT, "judgment", [
        {"case_uid": "c1", "judgment_uid": "j1", "entered_on": "2025-02-03", "principal": 41000.0,
         "judgment_type": "default", "source_id": COURT, "superseded_at": None}])  # fmt: skip
    b.add(lake, COURT, {"_counts.json": {
        "party": 1, "court_case": 1, "case_party": 1, "judgment": 1}})  # fmt: skip
    for part, uid, name in (("00000", "42019-2", "TESTOWNER, BUTLER ROW"),
                            ("00001", "42123-2", "TESTOWNER, WARREN ROW")):  # fmt: skip
        one = tmp_path / part
        _write(one, STATE, "party", [_party("s" + part, name, "unknown", STATE)])
        _write(one, STATE, "owner_snapshot", [_owner("s" + part, uid, STATE)])
        _write(one, STATE, "parcel", [_parcel(uid, STATE)])
        for f in (one / STATE).glob("*/*.parquet"):
            b.objects[f"{STATE}/{f.parent.name}/{part}.parquet"] = f.read_bytes()
    b.objects[f"{STATE}/_state.json"] = json.dumps({
        "_counts.json": json.dumps({"party": 2, "owner_snapshot": 2, "parcel": 2, "address": 9}),
        "_parts/00000.json": json.dumps({"params": {"county_fips": "019"}}),
        "_parts/00001.json": json.dumps({"params": {"county_fips": "123"}}),
    }).encode()  # fmt: skip
    _write(lake, BIZ, "business", [
        {"sos_id": "B1", "name": "TESTOWNER ROW LLC", "org_form": "LLC", "status": "Active",
         "source_id": BIZ, "superseded_at": None}])  # fmt: skip
    b.add(lake, BIZ, {"_counts.json": {"business": 1}, "_parts/00000.json": {"params": {"lo": 1}}})
    return b


@pytest.fixture
def whole() -> None:
    """Asked for by the tests that run compact too."""


@pytest.fixture(autouse=True)
def quick(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """compact (every stored view and the leads) takes seconds even on an empty index: only the
    tests that search or run the whole command do it."""
    if "whole" not in request.fixturenames:
        monkeypatch.setattr(ci, "compact", lambda _con: None)


def plan_of(b: Bucket, *extra: str) -> ci.Plan:
    return ci.make_plan(RemoteSource(b), ci.find_county(BUTLER), extra, KNOWN)


def built(b: Bucket, tmp: Path, *extra: str) -> Any:
    con = connect(tmp / "county.duckdb")
    ci.build(con, RemoteSource(b), plan_of(b, *extra), tmp / "work", log=lambda _m: None)
    return con


def names(con: Any) -> list[str]:
    return [r[0] for r in con.execute("SELECT raw_name FROM names ORDER BY 1").fetchall()]


@pytest.mark.parametrize("text", ["42019", "pa.butler", "Butler, PA", "butler county, pa"])
def test_a_county_is_named_by_code_source_or_name(text: str) -> None:
    assert ci.find_county(text).fips5 == BUTLER


@pytest.mark.parametrize("text", ["butler", "pa.nowhere", "99999", ""])
def test_a_county_that_is_not_one_is_refused(text: str) -> None:
    with pytest.raises(LookupError, match="0 counties"):
        ci.find_county(text)


def test_a_county_and_a_city_of_one_name_stay_apart() -> None:
    assert ci.find_county("Baltimore County, MD").fips5 == "24005"
    assert ci.find_county("Baltimore city, MD").fips5 == "24510"
    with pytest.raises(LookupError, match="2 counties"):
        ci.find_county("md.baltimore")


@pytest.mark.usefixtures("whole")
def test_the_index_holds_the_county_and_its_part_of_the_state(
    bucket: Bucket, tmp_path: Path
) -> None:
    con = built(bucket, tmp_path)
    assert names(con) == ["TESTOWNER ALMA", "TESTOWNER, ALMA", "TESTOWNER, BUTLER ROW"]
    assert not [k for k in bucket.read if STATE in k and "00001" in k]  # Warren's never downloaded
    hits = search(con, "ALMA TESTOWNER", state="PA")
    assert {h.source_id for h in hits} == {ROLL, COURT}
    assert con.execute("SELECT principal FROM judgment_ids").fetchall()[0][0] == 41000  # supplement


def test_what_is_not_in_the_index_is_listed_with_the_reason(bucket: Bucket, tmp_path: Path) -> None:
    con = built(bucket, tmp_path)
    kept = {s: (held, note) for s, held, note in con.execute(
        f"SELECT source, held, note FROM {COUNTY_TABLE}").fetchall()}  # fmt: skip
    assert kept[STATE] == (True, "this county's 1 parts")
    assert kept[ROLL] == (True, "whole")
    assert kept["pa.butler.gone"] == (False, "not in storage")
    assert kept[BIZ][0] is False and "--with" in kept[BIZ][1]
    assert "pa.warren.parcels" not in kept
    assert "Not in it" in ci.render(plan_of(bucket))


def test_an_unfinished_source_is_named_not_dropped(bucket: Bucket, tmp_path: Path) -> None:
    del bucket.objects[f"{COURT}/_state.json"]
    con = built(bucket, tmp_path)
    assert con.execute(f"SELECT note FROM {COUNTY_TABLE} WHERE source = ?",
                       [COURT]).fetchall() == [(ci.UNREAD,)]  # fmt: skip


def test_a_source_whose_files_are_missing_is_reported(bucket: Bucket, tmp_path: Path) -> None:
    del bucket.objects[f"{COURT}/court_case/00000.parquet"]
    con = built(bucket, tmp_path)
    assert "TESTOWNER ALMA" not in names(con)
    assert con.execute(f"SELECT held, note FROM {COUNTY_TABLE} WHERE source = ?",
                       [COURT]).fetchall() == [(False, ci.SHORT)]  # fmt: skip


def test_a_statewide_source_is_added_whole_when_asked(bucket: Bucket, tmp_path: Path) -> None:
    con = built(bucket, tmp_path, BIZ)
    assert con.execute("SELECT name FROM businesses").fetchall() == [("TESTOWNER ROW LLC",)]


def test_the_same_rows_as_the_whole_index_gives(bucket: Bucket, tmp_path: Path) -> None:
    con = built(bucket, tmp_path)
    whole = connect(tmp_path / "whole.duckdb")
    for sid in (ROLL, COURT):
        counts = json.loads(bucket.objects[f"{sid}/_state.json"])["_counts.json"]
        (tmp_path / "lake" / sid / "_counts.json").write_text(counts)
    build_index(whole, FileSource(tmp_path / "lake"), log=lambda _m: None)
    for table in ("names", "owners", "parcels", "cases", "case_parties", "judgments"):
        sql = f"SELECT * FROM {table} WHERE source_id IN ('{ROLL}', '{COURT}') ORDER BY ALL"
        assert con.execute(sql).fetchall() == whole.execute(sql).fetchall() != []


def test_a_second_build_reads_only_what_changed(bucket: Bucket, tmp_path: Path) -> None:
    con = built(bucket, tmp_path)
    con.close()
    bucket.read.clear()
    built(bucket, tmp_path).close()
    assert bucket.read == []
    state = json.loads(bucket.objects[f"{ROLL}/_state.json"])
    bucket.objects[f"{ROLL}/_state.json"] = json.dumps(state | {"_refreshed.json": "1"}).encode()
    con = built(bucket, tmp_path)
    assert {k.split("/")[0] for k in bucket.read} == {ROLL}
    assert names(con).count("TESTOWNER, ALMA") == 1


def test_a_source_whose_new_files_are_missing_keeps_its_rows_and_says_so(
    bucket: Bucket, tmp_path: Path
) -> None:
    built(bucket, tmp_path).close()
    del bucket.objects[f"{COURT}/court_case/00000.parquet"]
    state = json.loads(bucket.objects[f"{COURT}/_state.json"])
    bucket.objects[f"{COURT}/_state.json"] = json.dumps(state | {"x": "1"}).encode()
    con = built(bucket, tmp_path)
    assert "TESTOWNER ALMA" in names(con)
    assert con.execute(f"SELECT held, note FROM {COUNTY_TABLE} WHERE source = ?",
                       [COURT]).fetchall() == [(True, f"an earlier copy: {ci.SHORT}")]  # fmt: skip


def test_a_build_cut_off_goes_on_where_it_stopped(bucket: Bucket, tmp_path: Path) -> None:
    whole = Bucket.download

    def cut(self: Bucket, key: str) -> bytes:
        if key == f"{COURT}/party/00000.parquet":
            raise OSError("cut off")
        return whole(self, key)

    with pytest.MonkeyPatch.context() as m:
        m.setattr(Bucket, "download", cut)
        with pytest.raises(OSError, match="cut off"):
            built(bucket, tmp_path)
    first = [k for k in bucket.read if COURT in k]
    assert first  # its other tables came before
    bucket.read.clear()
    con = built(bucket, tmp_path)
    assert not set(first) & set(bucket.read)
    assert "TESTOWNER ALMA" in names(con)


def test_a_build_cut_off_before_its_leads_makes_them_next_time(
    bucket: Bucket, tmp_path: Path
) -> None:
    runs: list[str] = []
    with pytest.MonkeyPatch.context() as m:
        m.setattr(ci, "compact", lambda _con: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            built(bucket, tmp_path)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(ci, "compact", lambda _con: runs.append("compact"))
        built(bucket, tmp_path).close()  # every source is read already
        built(bucket, tmp_path).close()  # and now there is nothing to do
    assert runs == ["compact"]


def test_parts_of_an_older_build_are_not_used_after_a_cut(bucket: Bucket, tmp_path: Path) -> None:
    remote = RemoteSource(bucket)
    piece = next(p for p in plan_of(bucket).pieces if p.source_id == COURT)
    source = ci.Fetched(tmp_path / "work" / "lake", remote, piece)
    ci.fetch(remote, source, tmp_path / "work")
    state = json.loads(bucket.objects[f"{COURT}/_state.json"])
    bucket.objects[f"{COURT}/_state.json"] = json.dumps(state | {"x": "1"}).encode()
    bucket.read.clear()
    remote = RemoteSource(bucket)
    ci.fetch(remote, ci.Fetched(tmp_path / "work" / "lake", remote, piece), tmp_path / "work")
    assert len(bucket.read) == sum(len(f) for f in piece.files.values())


def test_a_source_gone_from_storage_leaves_the_index(bucket: Bucket, tmp_path: Path) -> None:
    built(bucket, tmp_path).close()
    for k in [k for k in bucket.objects if k.startswith(COURT)]:
        del bucket.objects[k]
    con = built(bucket, tmp_path)
    assert "TESTOWNER ALMA" not in names(con)


def test_a_large_county_is_refused_before_a_download(bucket: Bucket, tmp_path: Path) -> None:
    con = connect(tmp_path / "c.duckdb")
    with pytest.raises(ci.TooLargeError, match="over the"):
        ci.build(con, RemoteSource(bucket), plan_of(bucket), tmp_path / "w", max_gb=1e-9)
    assert bucket.read == []


def test_one_file_holds_one_county(bucket: Bucket, tmp_path: Path) -> None:
    con = built(bucket, tmp_path)
    other = ci.make_plan(RemoteSource(bucket), ci.find_county(WARREN), (), KNOWN)
    with pytest.raises(ValueError, match="index of 42019"):
        ci.build(con, RemoteSource(bucket), other, tmp_path / "w")


def test_a_county_index_is_never_exported(bucket: Bucket, tmp_path: Path) -> None:
    con = built(bucket, tmp_path)
    shared = MemStore()
    for yes in (False, True):
        with pytest.raises(ExportRefusedError, match="one county"):
            export(con, shared, tmp_path / "x", log=lambda _m: None, accept_losses=yes)
    assert shared.objects == {}


def test_a_search_of_a_county_index_says_it_is_one_countys(bucket: Bucket, tmp_path: Path) -> None:
    from equity.search import coverage_note, search

    con = built(bucket, tmp_path)
    hits = search(con, "TESTOWNER ALMA")
    assert hits
    said = coverage_note(con, "TESTOWNER ALMA", None, hits, 25)
    assert said.startswith("This index holds only the sources of Butler")
    said = coverage_note(con, "ZZ NOBODY", "pa", [], 25)
    assert "nothing found in" in said and "not that it does not exist" in said
    con.execute("DELETE FROM county_index")  # the shared index: only an empty answer is explained
    assert coverage_note(con, "TESTOWNER ALMA", None, hits, 25) == ""
    assert coverage_note(con, "ZZ NOBODY", None, [], 25).startswith("Coverage: nothing found in")


@pytest.mark.usefixtures("whole")
def test_the_command_plans_builds_and_says_what_is_missing(
    bucket: Bucket, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    monkeypatch.setattr(ci, "registered", lambda: KNOWN)
    monkeypatch.chdir(tmp_path)
    assert ci.main(["plan", "Butler, PA"], RemoteSource(bucket)) == 0
    assert "3 sources" in capsys.readouterr().out and bucket.read == []
    assert ci.main(["build", "Butler, PA"], RemoteSource(bucket)) == 0
    assert (tmp_path / "data/county/pa.butler.duckdb").exists()
    assert "equity.search --db data/county/pa.butler.duckdb" in capsys.readouterr().out
    del bucket.objects[f"{COURT}/court_case/00000.parquet"]
    state = json.loads(bucket.objects[f"{COURT}/_state.json"])
    bucket.objects[f"{COURT}/_state.json"] = json.dumps(state | {"x": "1"}).encode()
    assert ci.main(["build", "Butler, PA"], RemoteSource(bucket)) == 1
    assert f"MISSING {COURT}: an earlier copy" in capsys.readouterr().out
