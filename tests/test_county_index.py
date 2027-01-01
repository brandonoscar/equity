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


def noted(con: Any) -> dict[str, tuple[bool, str]]:
    rows = con.execute(f"SELECT source, held, note FROM {COUNTY_TABLE}").fetchall()
    return {s: (held, note) for s, held, note in rows}


def restate(b: Bucket, sid: str, **state: Any) -> None:
    """Change a source's stored state: its row counts (counts=) or a part's marker."""
    now = json.loads(b.objects[f"{sid}/_state.json"])
    counts = json.loads(now["_counts.json"]) | state.pop("counts", {})
    more = {f"_parts/{k[1:]}.json": json.dumps(v) for k, v in state.items()}
    b.objects[f"{sid}/_state.json"] = json.dumps(
        now | {"_counts.json": json.dumps(counts)} | more).encode()  # fmt: skip


def put(b: Bucket, tmp: Path, sid: str, table: str, rows: list[dict[str, Any]],
        part: str = "00000") -> None:  # fmt: skip
    one = tmp / f"put{len(b.objects)}"
    _write(one, sid, table, rows)
    b.objects[f"{sid}/{table}/{part}.parquet"] = (one / sid / table / "00000.parquet").read_bytes()


def names(con: Any) -> list[str]:
    return [r[0] for r in con.execute("SELECT raw_name FROM names ORDER BY 1").fetchall()]


@pytest.mark.parametrize("text", ["42019", "pa.butler", "Butler, PA", "butler county, pa"])
def test_a_county_is_named_by_code_source_or_name(text: str) -> None:
    assert ci.find_county(text).fips5 == BUTLER


@pytest.mark.parametrize("text", ["butler", "pa.nowhere", "99999", ""])
def test_a_county_that_is_not_one_is_refused(text: str) -> None:
    with pytest.raises(LookupError, match="0 counties"):
        ci.find_county(text)


@pytest.mark.parametrize(
    ("text", "fips"),
    [
        ("James City, VA", "51095"),
        ("Charles City, VA", "51036"),
        ("Juneau, AK", "02110"),
        ("Dona Ana, NM", "35013"),
        ("nm.donaana", "35013"),
        ("Saint Louis County, MO", "29189"),
        ("St. Louis city, MO", "29510"),
        ("O'Brien, IA", "19141"),
    ],
)
def test_a_county_is_found_as_people_write_it(text: str, fips: str) -> None:
    assert ci.find_county(text).fips5 == fips


def test_two_counties_of_one_name_get_two_files() -> None:
    county, city = (ci.path_of(ci.find_county(f)) for f in ("24005", "24510"))
    assert county != city
    assert ci.path_of(ci.find_county(BUTLER)).name == "pa.butler.duckdb"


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
    from equity.search import county_note, coverage_note, search

    con = built(bucket, tmp_path)
    assert county_note(con).startswith("This index holds only the sources of Butler County, PA (")
    hits = search(con, "TESTOWNER ALMA")
    assert hits and coverage_note(con, "TESTOWNER ALMA", None, hits, 25) == ""
    said = coverage_note(con, "ZZ NOBODY", "pa", [], 25)
    assert "nothing found in" in said and "not that it does not exist" in said
    con.execute(f"UPDATE {COUNTY_TABLE} SET note = 'NOT WHOLE: x' WHERE source = '{COURT}'")
    assert "1 of them not whole" in county_note(con)
    con.execute(f"DELETE FROM {COUNTY_TABLE}")  # the shared index
    assert county_note(con) == ""


# -- what a review of the first version broke -----------------------------------------------------


def test_every_column_the_index_reads_is_downloaded() -> None:
    """Acres were read by a one-worker build only: the column was in no list of what to fetch."""
    from equity.search_index import INDEXED, LAKE_TABLES, NEEDED

    for table, (lake, cols, _current) in INDEXED.items():
        assert lake in LAKE_TABLES, table
        plain = {sql for sql in cols.values() if sql.isidentifier()}
        assert plain <= NEEDED[lake], table


def test_acres_are_indexed(bucket: Bucket, tmp_path: Path) -> None:
    put(bucket, tmp_path, ROLL, "parcel_geometry", [
        {"parcel_uid": "42019-1", "source_id": ROLL, "acres": 12.5, "lon": -79.9, "lat": 40.9,
         "location_method": "x", "superseded_at": None}])  # fmt: skip
    restate(bucket, ROLL, counts={"parcel_geometry": 1})
    con = built(bucket, tmp_path)
    assert con.execute("SELECT acres FROM parcel_acres").fetchall() == [(12.5,)]
    assert con.execute("SELECT lon FROM parcel_points").fetchall() == [(-79.9,)]


def test_two_counties_built_at_once_do_not_share_a_folder(bucket: Bucket, tmp_path: Path) -> None:
    real, asked = FileSource.files, []

    def files(self: FileSource, sid: str, table: str) -> list[str]:
        if sid == ROLL and table == "parcel":
            asked.append(1)
            if len(asked) == 3:  # the index is about to read it: Warren's build starts and ends
                r = RemoteSource(bucket)
                other = ci.make_plan(r, ci.find_county(WARREN), (), KNOWN)
                con = connect(tmp_path / "warren.duckdb")
                ci.build(con, r, other, tmp_path / "work", log=lambda _m: None)
        return real(self, sid, table)

    with pytest.MonkeyPatch.context() as m:
        m.setattr(FileSource, "files", files)
        con = built(bucket, tmp_path)
    assert len(asked) >= 3
    assert con.execute("SELECT count(*) FROM parcels WHERE source_id = ?",
                       [ROLL]).fetchone() == (1,)  # fmt: skip


def test_a_county_part_that_storage_lacks_is_said(bucket: Bucket, tmp_path: Path) -> None:
    counts = {"party": 1, "owner_snapshot": 1, "parcel": 1}
    restate(bucket, STATE, _00000={"params": {"county_fips": "019"}, "counts": counts})
    del bucket.objects[f"{STATE}/owner_snapshot/00000.parquet"]
    con = built(bucket, tmp_path)
    assert noted(con)[STATE] == (
        True, "NOT WHOLE: storage lacks 1 of the 1 files of owner_snapshot")  # fmt: skip
    con.close()
    con = built(bucket, tmp_path)  # nothing changed: it is still not whole
    assert noted(con)[STATE][1].startswith("NOT WHOLE")


def test_parts_that_hold_another_county_are_said(bucket: Bucket, tmp_path: Path) -> None:
    for t in ("party", "owner_snapshot", "parcel"):
        a, b = f"{STATE}/{t}/00000.parquet", f"{STATE}/{t}/00001.parquet"
        bucket.objects[a], bucket.objects[b] = bucket.objects[b], bucket.objects[a]
    restate(bucket, STATE, _00000={"params": {"county_fips": "019"}, "counts": {"parcel": 1}})
    note = noted(built(bucket, tmp_path))[STATE][1]
    assert "1 of the 1 parcels in its parts are another county's" in note
    assert "holds 0 of the 1 parcels its plan counted" in note


def test_state_files_no_plan_ties_to_a_county_are_said(bucket: Bucket, tmp_path: Path) -> None:
    put(bucket, tmp_path, STATE, "parcel", [_parcel("42019-77", STATE)], "00007")
    put(bucket, tmp_path, STATE, "parcel", [_parcel("42019-88", STATE)], "00002")
    restate(bucket, STATE, _00002={"params": {"layer": "1"}})
    note = noted(built(bucket, tmp_path))[STATE][1]
    assert "1 parts of the state are in no plan" in note
    assert "1 parts of the state are not cut by county" in note


def test_a_county_code_without_its_zero_is_the_countys(bucket: Bucket) -> None:
    restate(bucket, STATE, _00000={"params": {"county_fips": 19}})
    assert STATE in [p.source_id for p in plan_of(bucket).pieces]


def test_a_missing_part_of_a_whole_source_is_said(bucket: Bucket, tmp_path: Path) -> None:
    put(bucket, tmp_path, ROLL, "owner_snapshot", [_owner("o2", "42019-9", ROLL)], "00001")
    one = {"params": {"day": "1"}, "counts": {"owner_snapshot": 1}}
    restate(bucket, ROLL, counts={"owner_snapshot": 2}, _00000=one, _00001=one)
    con = built(bucket, tmp_path)
    assert noted(con)[ROLL] == (True, "whole")
    con.close()
    del bucket.objects[f"{ROLL}/owner_snapshot/00001.parquet"]
    restate(bucket, ROLL, _00002={"params": {"day": "3"}, "counts": {}})
    con = built(bucket, tmp_path)
    assert noted(con)[ROLL][1] == "NOT WHOLE: storage lacks 1 of the 2 files of owner_snapshot"


def test_a_supplement_storage_lacks_is_said_once(bucket: Bucket, tmp_path: Path) -> None:
    restate(bucket, COURT, counts={"docket_entry": 500})
    con = built(bucket, tmp_path)
    assert noted(con)[COURT] == (True, "NOT WHOLE: storage lacks every file of docket_entry")
    con.close()
    bucket.read.clear()
    built(bucket, tmp_path).close()
    assert bucket.read == []  # and it is not downloaded again for that


def test_a_rule_rerun_while_a_build_was_cut_off_is_read(bucket: Bucket, tmp_path: Path) -> None:
    def rule(result: str) -> list[dict[str, Any]]:
        return [{"source_id": COURT, "row_id": "r1", "rule_id": "court_land.x", "citations": "z",
                 "rule_version": "1", "subject_id": "c1", "result": result,
                 "superseded_at": None}]  # fmt: skip

    put(bucket, tmp_path, COURT, "tax_sale_event", [
        {"source_id": COURT, "parcel_uid": "42019-1", "record_key": "k", "event": "sold",
         "event_date": "2025-01-01", "superseded_at": None}])  # fmt: skip
    restate(bucket, COURT, counts={"tax_sale_event": 1})
    put(bucket, tmp_path, COURT, "rule_output", rule("OLD"), "court_land")
    real = Bucket.download

    def cut(self: Bucket, key: str) -> bytes:
        if key == f"{COURT}/tax_sale_event/00000.parquet":  # the last table read
            raise OSError("cut off")
        return real(self, key)

    with pytest.MonkeyPatch.context() as m:
        m.setattr(Bucket, "download", cut)
        with pytest.raises(OSError, match="cut off"):
            built(bucket, tmp_path)
    put(bucket, tmp_path, COURT, "rule_output", rule("NEW RESULT"), "court_land")
    con = built(bucket, tmp_path)
    assert con.execute("SELECT result FROM court_land").fetchall() == [("NEW RESULT",)]


def test_a_file_that_changes_between_the_plan_and_the_download_stops_the_build(
    bucket: Bucket, tmp_path: Path
) -> None:
    plan = plan_of(bucket)
    put(bucket, tmp_path, ROLL, "parcel", [_parcel(f"42019-{i}", ROLL) for i in range(50)])
    con = connect(tmp_path / "c.duckdb")
    with pytest.raises(ci.ChangedError, match="run again"):
        ci.build(con, RemoteSource(bucket), plan, tmp_path / "w", log=lambda _m: None)


def test_a_drop_cut_off_before_the_leads_still_owes_them(bucket: Bucket, tmp_path: Path) -> None:
    built(bucket, tmp_path).close()
    for k in [k for k in bucket.objects if k.startswith(COURT)]:
        del bucket.objects[k]
    ran: list[int] = []
    with pytest.MonkeyPatch.context() as m:
        m.setattr(ci, "compact", lambda _con: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            built(bucket, tmp_path)
        m.setattr(ci, "compact", lambda _con: ran.append(1))
        built(bucket, tmp_path).close()
    assert ran == [1]


def test_a_list_that_emptied_leaves_the_index(bucket: Bucket, tmp_path: Path) -> None:
    built(bucket, tmp_path).close()
    for k in [k for k in bucket.objects if k.startswith(COURT) and k.endswith(".parquet")]:
        del bucket.objects[k]
    restate(bucket, COURT,
            counts=dict.fromkeys(("party", "court_case", "case_party", "judgment"), 0))  # fmt: skip
    con = built(bucket, tmp_path)
    assert "TESTOWNER ALMA" not in names(con)
    assert noted(con)[COURT] == (False, ci.EMPTY)


def test_a_source_counted_with_no_file_at_all_is_short_not_empty(
    bucket: Bucket, tmp_path: Path
) -> None:
    for k in [k for k in bucket.objects if k.startswith(COURT) and k.endswith(".parquet")]:
        del bucket.objects[k]
    assert noted(built(bucket, tmp_path))[COURT] == (False, ci.SHORT)


def test_only_what_would_be_downloaded_counts_against_the_limit(
    bucket: Bucket, tmp_path: Path
) -> None:
    con = built(bucket, tmp_path)
    ci.build(con, RemoteSource(bucket), plan_of(bucket), tmp_path / "w", max_gb=1e-9)


def test_an_ordinary_index_is_refused(bucket: Bucket, tmp_path: Path) -> None:
    lake, sid = tmp_path / "shared", "oh.x.parcels"
    _write(lake, sid, "party", [_party("z", "TESTOWNER SHARED", "unknown", sid)])
    (lake / sid / "_counts.json").write_text('{"party":1}')
    con = connect(tmp_path / "county.duckdb")
    build_index(con, FileSource(lake), log=lambda _m: None)
    con.close()
    with pytest.raises(ValueError, match="not a county's index"):
        built(bucket, tmp_path)


def test_a_build_cut_off_at_once_is_already_marked_the_countys(
    bucket: Bucket, tmp_path: Path
) -> None:
    with pytest.MonkeyPatch.context() as m:
        m.setattr(ci, "index_supplements", lambda *_a, **_k: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            built(bucket, tmp_path)
    con = connect(tmp_path / "county.duckdb")
    assert noted(con)[STATE] == (False, ci.WAITING)
    with pytest.raises(ExportRefusedError, match="one county"):
        export(con, MemStore(), tmp_path / "x", log=lambda _m: None, accept_losses=True)
    warren = ci.make_plan(RemoteSource(bucket), ci.find_county(WARREN), (), KNOWN)
    with pytest.raises(ValueError, match="index of 42019"):
        ci.build(con, RemoteSource(bucket), warren, tmp_path / "w2", log=lambda _m: None)


def test_national_sources_are_listed_as_left_out(bucket: Bucket) -> None:
    us = {f"us.x{i}": Registered(f"us.x{i}", "US", "", "x") for i in range(20)}
    plan = ci.make_plan(RemoteSource(bucket), ci.find_county(BUTLER), (), KNOWN | us)
    assert plan.left_out["us.x3"] == ci.NATIONAL
    assert "and 8 more" in ci.render(plan)


@pytest.mark.parametrize("held", [False, True])
def test_a_source_that_could_not_be_read_fails_the_command(
    held: bool, bucket: Bucket, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    monkeypatch.setattr(ci, "registered", lambda: KNOWN)
    monkeypatch.chdir(tmp_path)
    if held:
        assert ci.main(["build", "Butler, PA"], RemoteSource(bucket)) == 0
    real = Bucket.download

    def refused(self: Bucket, key: str) -> bytes:
        if key == f"{COURT}/_state.json":
            raise OSError("429")
        return real(self, key)

    monkeypatch.setattr(Bucket, "download", refused)
    assert ci.main(["build", "Butler, PA"], RemoteSource(bucket)) == 1
    assert f"MISSING {COURT}" in capsys.readouterr().out


def test_a_misspelt_source_fails_the_command(
    bucket: Bucket, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ci, "registered", lambda: KNOWN)
    monkeypatch.chdir(tmp_path)
    args = ["build", "Butler, PA", "--with", "pa.dos.busines"]
    assert ci.main(args, RemoteSource(bucket)) == 1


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
