"""Reading chosen days of a stored source again and replacing them (quality/repair_days.py)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import duckdb
import pytest

from equity.adapters.base import Adapter
from equity.adapters.recorder_platform import ChallengeError
from equity.lake_sync import BUNDLE, STOPPED, Store, pull_parts, pull_state, push
from equity.quality import repair_days as r
from tests.test_lake_sync import FakeBucket

SID = "xx.test.recorder_index"
STAMP = "20261228T230000Z"
LATER = "20261229T230000Z"
DAYS = ("2020-01-01", "2020-01-02", "2020-01-03")
ADAPTER = cast(Adapter, object())


def parquet(path: Path, table: str, keys: list[str]) -> None:
    """A small table file: its key column and one more."""
    path.parent.mkdir(parents=True, exist_ok=True)
    column = {"instrument": "instrument_uid", "data_issue": "issue_code",
              "court_case": "case_uid"}.get(table, "party_id")  # fmt: skip
    other = {"instrument": "doc_type", "party": "raw_name"}.get(table, "other")
    rows = ", ".join(f"('{k}', 'v')" for k in keys)
    duckdb.sql(f"COPY (SELECT * FROM (VALUES {rows}) t({column}, {other})) "
               f"TO '{path.as_posix()}' (FORMAT PARQUET)")  # fmt: skip


class Lake:
    """A stored source of three days, each with two documents, and a site to read them from."""

    def __init__(self, tmp: Path, finished: bool = True) -> None:
        self.bucket, self.stage = FakeBucket(), tmp / "stage"
        self.store = Store(base_url="https://s.test", transport=self.bucket, sleep=lambda _s: None)
        self.site: dict[str, dict[str, list[str]] | Exception] = {}
        state: dict[str, str] = {}
        for i, day in enumerate(DAYS):
            held = {"instrument": [f"{day}-a", f"{day}-b"], "party": ["p1"],
                    "data_issue": ["search_capped"]}  # fmt: skip
            for table, keys in held.items():
                f = tmp / "make" / table / f"{i:05d}.parquet"
                parquet(f, table, keys)
                self.bucket.objects[f"{SID}/{table}/{f.name}"] = f.read_bytes()
            counts = {t: len(k) for t, k in held.items()}
            state[f"_parts/{i:05d}.json"] = json.dumps({"params": {"day": day}, "counts": counts})
            self.site[day] = {"instrument": [*held["instrument"], f"{day}-c"], "party": ["p1"]}
        if finished:
            state["_counts.json"] = json.dumps({"instrument": 6, "party": 3, "data_issue": 3})
        self.bucket.objects[f"{SID}/{BUNDLE}"] = json.dumps(state).encode()
        self.first = dict(self.bucket.objects)
        self.asked: list[str] = []

    def reader(self, _a: Adapter, params: dict[str, str], out: Path, part: str) -> dict[str, int]:
        self.asked.append(params["day"])
        found = self.site[params["day"]]
        if isinstance(found, Exception):
            raise found
        for table, keys in found.items():
            parquet(out / table / f"{part}.parquet", table, keys)
        return {t: len(k) for t, k in found.items()}

    def read(self, *days: str, limit: int | None = None) -> list[r.Day]:
        return r.read(self.store, SID, list(days or DAYS), self.stage, self.reader, ADAPTER,
                      limit, log=lambda _l: None)  # fmt: skip

    def replace(self, stamp: str = STAMP) -> int:
        return r.replace(self.store, SID, stamp, self.stage, log=lambda _l: None)

    def undo(self, stamp: str = STAMP) -> int:
        return r.undo(self.store, SID, stamp, self.stage, log=lambda _l: None)

    def as_first(self) -> bool:
        """Whether every file of the days as they were is stored again, byte for byte."""
        return all(self.bucket.objects.get(k) == v for k, v in self.first.items()
                   if k.startswith(f"{SID}/") and k.endswith(".parquet"))  # fmt: skip

    def down_after(self, n: int) -> list[int]:
        """The network is lost after n requests. Returns the count of requests made."""
        seen = [0]

        def call(method: str, url: str, data: Any, headers: dict[str, str]) -> bytes:
            seen[0] += 1
            if seen[0] > n:
                raise OSError("network down")
            return self.bucket(method, url, data, headers)

        self.store.transport = call
        return seen

    def keys(self, table: str, part: str) -> list[str]:
        f = self.stage / "look.parquet"
        f.write_bytes(self.bucket.objects[f"{SID}/{table}/{part}.parquet"])
        return [str(k) for k, _ in duckdb.sql(f"SELECT * FROM '{f.as_posix()}'").fetchall()]

    def source(self) -> dict[str, bytes]:
        return {k: v for k, v in self.bucket.objects.items() if k.startswith(f"{SID}/")}


def test_reading_stores_nothing_and_goes_on_where_it_stopped(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    assert len(lake.read(limit=1)) == 1 and lake.asked == [DAYS[0]]
    found = lake.read()
    assert lake.asked == list(DAYS)  # the first is not asked for again
    assert lake.bucket.objects == lake.first
    assert [(d.gained, d.ready) for d in found] == [(1, True)] * 3
    assert "3 days read, 3 ready, +3 records" in r.report(SID, lake.stage)


def test_replacing_saves_the_old_files_and_names_the_new_counts(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    lake.read(DAYS[1])
    assert lake.replace() == 1
    assert lake.keys("instrument", "00001") == [f"{DAYS[1]}-{x}" for x in "abc"]
    assert lake.keys("data_issue", "00001") == []  # the day no longer has one: kept, empty
    for part in ("00000", "00002"):  # no other day is touched
        key = f"{SID}/instrument/{part}.parquet"
        assert lake.bucket.objects[key] == lake.first[key]
    saved = f"{r.BACKUP}/{SID}/{STAMP}"
    for table in ("instrument", "party", "data_issue"):
        assert (lake.bucket.objects[f"{saved}/{table}/00001.parquet"]
                == lake.first[f"{SID}/{table}/00001.parquet"])  # fmt: skip
    state = json.loads(lake.bucket.objects[f"{SID}/{BUNDLE}"])
    marker = json.loads(state["_parts/00001.json"])
    assert len(marker.pop("build")) == 32  # another fetch of the day than the one before
    assert marker == {"params": {"day": DAYS[1]}, "counts": {"instrument": 3, "party": 1}}
    assert json.loads(state["_counts.json"]) == {"instrument": 7, "party": 3, "data_issue": 2}
    assert not [c for c in lake.bucket.calls if c[0] == "DELETE"]
    assert lake.replace() == 0  # done once


def test_undo_puts_every_old_row_back(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    lake.site[DAYS[0]] = {"instrument": [f"{DAYS[0]}-{x}" for x in "abc"], "court_case": ["n"]}
    lake.read()
    lake.replace()
    r.undo(lake.store, SID, STAMP, lake.stage)
    now = lake.source()
    for key, data in lake.first.items():
        if key.endswith(".parquet"):
            assert now[key] == data, key
    assert lake.keys("court_case", "00000") == []  # only the new reading had it
    old, new = (json.loads(x[f"{SID}/{BUNDLE}"]) for x in (lake.first, now))
    assert json.loads(new["_counts.json"]) == json.loads(old["_counts.json"])


def test_an_older_copy_cannot_put_the_old_days_back(tmp_path: Path) -> None:
    """A machine that pulled the source before the repair, and has its files, pushes it after."""
    lake = Lake(tmp_path)
    here = tmp_path / "older" / "lake"
    pull_state(lake.store, here, frozenset({SID}))
    pull_parts(lake.store, here, [SID])
    lake.read()
    assert lake.replace() == 3
    before = lake.source()
    assert push(lake.store, here).behind == {SID: [f"{i:05d}.json" for i in range(3)]}
    pull_state(lake.store, here, frozenset({SID}))
    assert push(lake.store, here).behind == {}
    now = lake.source()
    assert {k: now[k] for k in before if k.endswith(".parquet")} == {
        k: v for k, v in before.items() if k.endswith(".parquet")}  # fmt: skip
    r.undo(lake.store, SID, STAMP, lake.stage)
    assert SID in push(lake.store, here).behind  # and the same after an undo


@pytest.mark.parametrize("code", ["result_count_mismatch", "day_types_unread", "rows_read_unknown"])
def test_every_warning_of_a_day_not_read_whole_counts_as_short(tmp_path: Path, code: str) -> None:
    lake = Lake(tmp_path)
    lake.site[DAYS[0]] = {"instrument": [f"{DAYS[0]}-{x}" for x in "ab"], "party": ["p1"],
                          "data_issue": [code]}  # fmt: skip
    (day,) = lake.read(DAYS[0])
    assert day.short == [code] and not day.ready


def test_a_day_that_would_lose_a_record_or_is_no_better_is_left(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    lake.site[DAYS[0]] = {"instrument": [f"{DAYS[0]}-{x}" for x in "acde"], "party": ["p1"]}
    lake.site[DAYS[1]] = {"instrument": [f"{DAYS[1]}-{x}" for x in "ab"], "party": ["p1"],
                          "data_issue": ["search_capped"]}  # fmt: skip
    lake.site[DAYS[2]] = {"party": ["p2"]}
    found = lake.read()
    assert [d.lost for d in found] == [{"instrument": 1}, {}, {"instrument": 2}]
    assert [d.short for d in found] == [[], ["search_capped"], []]
    assert found[2].changed == {"party": 1}
    assert not any(d.ready for d in found) and lake.replace() == 0
    assert lake.source() == {k: v for k, v in lake.first.items() if k.startswith(f"{SID}/")}
    text = r.report(SID, lake.stage)
    assert "would lose 1 instrument" in text and "still search_capped" in text


def test_a_day_still_short_is_ready_only_if_it_is_plainly_better(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    better = {"instrument": [f"{DAYS[0]}-{x}" for x in "abc"], "data_issue": ["search_capped"]}
    lake.site[DAYS[0]] = {**better, "party": ["p1"]}
    lake.site[DAYS[1]] = {"instrument": [f"{DAYS[1]}-{x}" for x in "abc"], "party": ["p2"],
                          "data_issue": ["search_capped"]}  # fmt: skip
    one, two = lake.read(*DAYS[:2])
    assert one.ready and not two.ready
    assert "ready, still search_capped" in r.report(SID, lake.stage)
    lake.replace()
    assert lake.keys("data_issue", "00000") == ["search_capped"]  # the warning stays


def test_a_day_stored_again_since_it_was_read_is_refused(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    lake.read()
    lake.bucket.objects[f"{SID}/party/00002.parquet"] += b"x"
    before = dict(lake.bucket.objects)
    with pytest.raises(r.RepairError, match="1 days were stored again"):
        lake.replace()
    assert {k: v for k, v in lake.bucket.objects.items() if "_locks/" not in k} == before


def test_a_damaged_local_copy_is_never_taken_for_a_backup(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    lake.read()
    (lake.stage / SID / "old" / "instrument" / "00000.parquet").write_bytes(b"cut")
    with pytest.raises(r.RepairError, match="not the stored file"):
        lake.replace()
    assert lake.source() == {k: v for k, v in lake.first.items() if k.startswith(f"{SID}/")}


def test_storage_that_does_not_keep_the_backup_stops_before_any_change(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    lake.read()
    send = lake.bucket.__call__

    def loses(method: str, url: str, data: Any, headers: dict[str, str]) -> bytes:
        if method == "POST" and f"/{r.BACKUP}/" in url:
            return b"{}"  # says yes, keeps nothing
        return send(method, url, data, headers)

    lake.store.transport = loses
    with pytest.raises(r.RepairError, match="does not hold what was sent"):
        lake.replace()
    assert lake.source() == {k: v for k, v in lake.first.items() if k.startswith(f"{SID}/")}


@pytest.mark.parametrize("nth", range(12))
def test_stopped_at_any_file_the_old_days_can_be_put_back(tmp_path: Path, nth: int) -> None:
    lake = Lake(tmp_path)
    lake.read()
    send, left = lake.bucket.__call__, [nth]

    def stops(method: str, url: str, data: Any, headers: dict[str, str]) -> bytes:
        if method == "POST" and f"/lake/{SID}/" in url:
            if left[0] <= 0:
                raise OSError("connection reset")
            left[0] -= 1
        return send(method, url, data, headers)

    lake.store.transport = stops
    with pytest.raises(r.RepairError, match=f"undo {SID} {STAMP} --yes"):
        lake.replace()
    lake.store.transport = lake.bucket
    r.undo(lake.store, SID, STAMP, lake.stage)
    now = lake.source()
    assert all(now[k] == v for k, v in lake.first.items() if k.endswith(".parquet"))


def test_a_source_that_is_still_loading_is_not_touched(tmp_path: Path) -> None:
    """Its loader holds the old days and would store them again over the repaired ones."""
    lake = Lake(tmp_path, finished=False)
    lake.read()
    with pytest.raises(r.RepairError, match="has not finished loading"):
        lake.replace()
    assert {k: v for k, v in lake.bucket.objects.items() if "_locks/" not in k} == lake.first


def test_a_refusal_or_three_failures_stop_the_reading(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    lake.site[DAYS[1]] = ChallengeError("a CAPTCHA")
    with pytest.raises(r.RepairError, match="the site refused 2020-01-02"):
        lake.read()
    assert lake.asked == list(DAYS[:2])
    down = Lake(tmp_path / "down")
    down.site = {d: OSError("no answer") for d in DAYS}
    with pytest.raises(r.RepairError, match="3 days in a row"):
        down.read()
    assert r.results(SID, down.stage) == []


def test_a_paper_that_comes_back_without_a_name_or_its_type_is_a_loss(tmp_path: Path) -> None:
    old, new = tmp_path / "old", tmp_path / "new"

    def day(folder: Path, kinds: dict[str, str], names: dict[str, list[str]]) -> None:
        tables = {
            "instrument": ("instrument_uid, doc_type", list(kinds.items())),
            "instrument_party": ("instrument_uid, role, seq, party_id", [
                (u, "grantee", str(i), f"{u}{n}") for u in names for i, n in enumerate(names[u])]),
            "party": ("party_id, raw_name", [(f"{u}{n}", n) for u in names for n in names[u]]),
        }  # fmt: skip
        for table, (columns, rows) in tables.items():
            (folder / table).mkdir(parents=True)
            values = ", ".join(str(row) for row in rows)
            duckdb.sql(f"COPY (SELECT * FROM (VALUES {values}) t({columns})) "
                       f"TO '{(folder / table / '00000.parquet').as_posix()}'")  # fmt: skip

    day(old, {"a": "RELEASE", "b": "OTHER"}, {"a": ["BORROWER"], "b": ["X"]})
    day(new, {"a": "SUBSTITUTE_TRUSTEE", "b": "DEED"}, {"a": ["BANK"], "b": ["X", "Y"]})
    found = r.compare(old, new, "00000", DAYS[0], {})
    assert found.lost == {"instrument_party names": 1, "instrument doc types": 1}
    assert not found.ready


def test_a_private_number_cut_from_a_name_is_no_loss(tmp_path: Path) -> None:
    """Days stored before equity.privacy kept such numbers; a new reading rightly has none."""

    def write(side: str, names: list[str]) -> None:
        for table, columns, rows in (
            ("instrument_party", "instrument_uid, party_id",
             [f"('i{n}', 'p{n}')" for n in range(len(names))]),
            ("party", "party_id, raw_name", [f"('p{n}', '{x}')" for n, x in enumerate(names)]),
        ):  # fmt: skip
            f = tmp_path / side / table / "00000.parquet"
            f.parent.mkdir(parents=True, exist_ok=True)
            duckdb.sql(f"COPY (SELECT * FROM (VALUES {', '.join(rows)}) t({columns})) "
                       f"TO '{f.as_posix()}' (FORMAT PARQUET)")  # fmt: skip

    def lost() -> dict[str, int]:
        with duckdb.connect() as con:
            return r._lost_from_records(con, tmp_path / "old", tmp_path / "new", "00000")

    write("old", ["TESTOWNER A XX-XXX0000", "XXX-XX-0000", "TESTOWNER B"])
    write("new", ["TESTOWNER A", "-", "TESTOWNER B"])
    assert lost() == {}
    write("new", ["TESTOWNER A", "-", "-"])
    assert lost() == {"instrument_party names": 1}


def test_days_of_months_and_years_and_days_never_read() -> None:
    state = {"_parts/00000.json": '{"params": {"month": "2020-02"}}',
             "_parts/00001.json": '{"params": {"from": "2019-01-01", "to": "2020-01-01"}}',
             "_plan.json": "[]"}  # fmt: skip
    assert r.parts_of(state, ["2019-01-01", "2020-02-01"]) == {
        "00000": ("2020-02-01", {"month": "2020-02"}),
        "00001": ("2019-01-01", {"from": "2019-01-01", "to": "2020-01-01"}),
    }
    with pytest.raises(r.RepairError, match="no finished part for 1 days"):
        r.parts_of(state, ["2018-01-01"])


def test_the_command_changes_nothing_without_yes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lake = Lake(tmp_path)
    monkeypatch.setattr(r, "STAGE", tmp_path / "none")
    monkeypatch.setattr(r, "Store", lambda **_k: lake.store)
    assert r.main(["replace", SID]) == 0
    assert r.main(["undo", SID, STAMP]) == 0
    assert "Nothing was changed" in capsys.readouterr().out
    assert r.main(["read", SID]) == 1  # a source the list does not name
    assert "no days" in capsys.readouterr().out
    assert lake.bucket.objects == lake.first


def table(folder: Path, name: str, columns: str, *rows: str, file: str = "00000") -> None:
    """A table file with these rows, written as SQL values."""
    f = folder / name / f"{file}.parquet"
    f.parent.mkdir(parents=True, exist_ok=True)
    duckdb.sql(f"COPY (SELECT * FROM (VALUES {', '.join(rows)}) t({columns})) "
               f"TO '{f.as_posix()}' (FORMAT PARQUET)")  # fmt: skip


PARTY = "party_id, raw_name"
# What the old day has and the new one lacks: (table, columns, the row, what is lost).
GONE = [
    ("instrument_party", "instrument_uid, role, seq, party_id", "('a', 'grantor', 1, 'p')",
     "instrument_party names"),
    ("instrument_year_party", "instrument_uid, role, seq, party_id", "('a', 'grantor', 1, 'p')",
     "instrument_year_party names"),
    ("case_party", "case_uid, role, party_id", "('c', 'defendant', 'p')", "case_party names"),
    ("claim_holder", "claim_uid, claim_kind, holder_party_id", "('j', 'judgment', 'p')",
     "claim_holder names"),
    ("instrument_ref", "from_uid, to_uid, ref_type", "('a', 'm', 'releases')", "instrument_ref"),
    ("instrument_parcel", "instrument_uid, parcel_uid", "('a', 'x')", "instrument_parcel"),
    ("instrument_year", "instrument_uid", "('y')", "instrument_year"),
    ("judgment_obligor", "judgment_uid, party_id, liable_amount",
     "('j', 'none', 5.00::DECIMAL(14,2))", "judgment_obligor liable_amount"),
]  # fmt: skip


@pytest.mark.parametrize(("name", "columns", "row", "lost"), GONE)
def test_a_table_the_new_day_lacks_holds_the_day(
    tmp_path: Path, name: str, columns: str, row: str, lost: str
) -> None:
    old, new = tmp_path / "old", tmp_path / "new"
    for side in (old, new):
        table(side, "instrument", "instrument_uid, doc_type", "('a', 'DEED')")
        table(side, "party", PARTY, "('p', 'TESTOWNER A')")
    table(old, name, columns, row)
    found = r.compare(old, new, "00000", DAYS[0], {})
    assert found.lost.get(lost) == 1 and not found.ready


def test_an_amount_that_becomes_blank_holds_the_day_and_one_that_appears_does_not(
    tmp_path: Path,
) -> None:
    old, new, columns = tmp_path / "old", tmp_path / "new", "judgment_uid, principal"
    table(old, "judgment", columns, "('j', 5.00::DECIMAL(14,2))", "('k', NULL)")
    table(new, "judgment", columns, "('j', NULL::DECIMAL(14,2))", "('k', 7.00)")
    assert r.compare(old, new, "00000", DAYS[0], {}).lost == {"judgment principal": 1}
    table(new, "judgment", columns, "('j', 6.00::DECIMAL(14,2))", "('k', 7.00)")
    assert r.compare(old, new, "00000", DAYS[0], {}).ready


def test_split_files_are_one_part_and_a_missing_key_column_holds_the_day(tmp_path: Path) -> None:
    old, new, columns = tmp_path / "old", tmp_path / "new", "instrument_uid, doc_type"
    table(old, "instrument", columns, "('a', 'DEED')")
    table(old, "instrument", columns, "('b', 'DEED')", file="00000_1")
    table(new, "instrument", f"{columns}, more", "('a', 'DEED', 1)")
    found = r.compare(old, new, "00000", DAYS[0], {})
    assert found.before == {"instrument": 2} and found.lost == {"instrument": 1}
    table(old, "instrument_party", "instrument_uid, role", "('a', 'grantor')")
    table(new, "instrument_party", "instrument_uid, role, seq", "('a', 'grantor', 1)")
    found = r.compare(old, new, "00000", DAYS[0], {})
    assert found.lost["tables that cannot be compared"] == 1 and not found.ready


def with_a_new_table(folder: Path, replaced: bool = False) -> Lake:
    lake = Lake(folder)
    lake.site[DAYS[0]] = {"instrument": [f"{DAYS[0]}-{x}" for x in "abc"], "party": ["p1"],
                          "court_case": ["n"]}  # fmt: skip
    lake.read()
    if replaced:
        lake.replace()
    return lake


def test_a_replace_stopped_at_any_request_can_be_undone(tmp_path: Path) -> None:
    lake = with_a_new_table(tmp_path / "whole")
    seen = lake.down_after(10**9)
    assert lake.replace() == 3
    for n in range(seen[0] - 1):  # the last request only gives the lock up
        lake = with_a_new_table(tmp_path / str(n))
        lake.down_after(n)
        with pytest.raises((r.RepairError, OSError)) as stopped:
            lake.replace()
        lake.store.transport = lake.bucket
        if not lake.as_first() or f"{SID}/court_case/00000.parquet" in lake.bucket.objects:
            assert f"undo {SID} {STAMP} --yes" in str(stopped.value), n
            lake.undo()
        assert lake.as_first(), n


def test_an_undo_stopped_at_any_request_can_be_run_again(tmp_path: Path) -> None:
    lake = with_a_new_table(tmp_path / "whole", replaced=True)
    seen = lake.down_after(10**9)
    lake.undo()
    for n in range(seen[0] - 1):
        lake = with_a_new_table(tmp_path / str(n), replaced=True)
        lake.down_after(n)
        with pytest.raises(OSError, match=r"network down|may be locked"):
            lake.undo()
        lake.store.transport = lake.bucket
        lake.undo()
        assert lake.as_first() and lake.keys("court_case", "00000") == [], n
        state = json.loads(lake.bucket.objects[f"{SID}/{BUNDLE}"])
        assert json.loads(state["_counts.json"]) == {"instrument": 6, "party": 3, "data_issue": 3}


def test_a_lock_that_cannot_be_given_up_hides_nothing(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    lake.read()
    seen = lake.down_after(10**9)
    lake.replace()
    lake = Lake(tmp_path / "again")
    lake.read()
    lake.down_after(seen[0] - 1)
    said: list[str] = []
    assert r.replace(lake.store, SID, STAMP, lake.stage, log=said.append) == 3
    assert "the lock was not given up (OSError)" in said[-1]


@pytest.mark.parametrize("manifest", [True, False])
def test_a_backup_that_misses_a_file_is_never_put_back(tmp_path: Path, manifest: bool) -> None:
    """Without a manifest, as those of 29 December 2026 are, the saved counts tell."""
    lake = Lake(tmp_path)
    lake.read()
    lake.replace()
    saved = f"{r.BACKUP}/{SID}/{STAMP}"
    if not manifest:
        del lake.bucket.objects[f"{saved}/{r.MANIFEST}"]
    del lake.bucket.objects[f"{saved}/instrument/00001.parquet"]
    before = lake.source()
    with pytest.raises(r.RepairError, match="no whole copy"):
        lake.undo()
    assert lake.source() == before


def test_a_backup_that_failed_its_check_cannot_blank_the_stored_days(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    lake.read()

    def loses(method: str, url: str, data: Any, headers: dict[str, str]) -> bytes:
        if method == "POST" and f"/{r.BACKUP}/" in url and "/instrument/" in url:
            return b"{}"
        return lake.bucket(method, url, data, headers)

    lake.store.transport = loses
    with pytest.raises(r.RepairError, match="does not hold what was sent"):
        lake.replace()
    lake.store.transport = lake.bucket
    with pytest.raises(r.RepairError, match="no whole copy"):
        lake.undo()
    assert lake.as_first()


def as_before_the_manifests(lake: Lake) -> None:
    """Storage as the repairs of 29 December 2026 left it: no manifest, no new build ids."""
    del lake.bucket.objects[f"{r.BACKUP}/{SID}/{STAMP}/{r.MANIFEST}"]
    state = json.loads(lake.bucket.objects[f"{SID}/{BUNDLE}"])
    for name in [n for n in state if n.startswith("_parts/")]:
        marker = json.loads(state[name])
        marker.pop("build", None)
        state[name] = json.dumps(marker)
    lake.bucket.objects[f"{SID}/{BUNDLE}"] = json.dumps(state).encode()


def test_a_whole_backup_without_a_manifest_is_put_back(tmp_path: Path) -> None:
    lake = with_a_new_table(tmp_path, replaced=True)
    as_before_the_manifests(lake)
    lake.undo()
    assert lake.as_first() and lake.keys("court_case", "00000") == []


@pytest.mark.parametrize(
    ("change", "manifest"),
    [({"params": {"day": "2024-05-05"}}, True), ({"build": "x"}, False)],
)
def test_a_part_loaded_again_since_is_not_undone(
    tmp_path: Path, change: dict[str, Any], manifest: bool
) -> None:
    lake = Lake(tmp_path)
    lake.read(DAYS[0])
    lake.replace()
    if not manifest:
        as_before_the_manifests(lake)
    state = json.loads(lake.bucket.objects[f"{SID}/{BUNDLE}"])
    state["_parts/00000.json"] = json.dumps({**json.loads(state["_parts/00000.json"]), **change})
    lake.bucket.objects[f"{SID}/{BUNDLE}"] = json.dumps(state).encode()
    before = lake.source()
    with pytest.raises(r.RepairError, match="loaded again since"):
        lake.undo()
    assert lake.source() == before


def test_of_two_repairs_of_a_day_the_later_is_undone_first(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    lake.read(DAYS[0])
    lake.replace()
    lake.stage = tmp_path / "another machine"
    lake.site[DAYS[0]] = {"instrument": [f"{DAYS[0]}-{x}" for x in "abcd"], "party": ["p1"]}
    lake.read(DAYS[0])
    lake.replace(LATER)
    before = lake.source()
    with pytest.raises(r.RepairError, match="undo a later repair first"):
        lake.undo()
    assert lake.source() == before
    lake.undo(LATER)
    assert len(lake.keys("instrument", "00000")) == 3
    lake.undo()
    assert lake.as_first()


@pytest.mark.parametrize("extra", [False, True])
def test_undone_days_are_read_and_replaced_again(tmp_path: Path, extra: bool) -> None:
    lake = with_a_new_table(tmp_path) if extra else Lake(tmp_path)
    lake.read()
    lake.replace()
    lake.undo()
    lake.read()
    assert len(lake.asked) == 6 and lake.replace(LATER) == 3
    lake.undo(LATER)
    assert lake.as_first()


def test_undoing_one_repair_leaves_the_others_done(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    lake.read(DAYS[0])
    lake.replace()
    lake.read(DAYS[1])
    lake.replace(LATER)
    lake.undo()
    assert len(lake.keys("instrument", "00001")) == 3
    lake.read(DAYS[2])
    assert lake.replace("20261230T230000Z") == 1  # the third day, and no other


def test_a_day_stored_again_is_read_again(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    lake.read()
    parquet(tmp_path / "x.parquet", "party", ["p1", "p1"])
    lake.bucket.objects[f"{SID}/party/00002.parquet"] = (tmp_path / "x.parquet").read_bytes()
    with pytest.raises(r.RepairError, match="read them again"):
        lake.replace()
    lake.read()
    assert lake.asked == [*DAYS, DAYS[2]] and lake.replace() == 3


def test_a_stamp_with_only_part_of_a_backup_is_not_used_again(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    lake.read()
    lake.bucket.objects[f"{r.BACKUP}/{SID}/{STAMP}/instrument/00009.parquet"] = b"old"
    with pytest.raises(r.RepairError, match="another stamp"):
        lake.replace()


def test_a_paused_or_stopped_source_is_not_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lake = Lake(tmp_path)
    state = json.loads(lake.bucket.objects[f"{SID}/{BUNDLE}"])
    lake.bucket.objects[f"{SID}/{BUNDLE}"] = json.dumps({**state, STOPPED: "{}"}).encode()
    with pytest.raises(r.RepairError, match="is stopped"):
        lake.read()
    monkeypatch.setattr("equity.paused.paused", lambda *_a: {SID: "its terms"})
    monkeypatch.setattr(r, "Store", lambda **_k: lake.store)
    assert r.main(["read", SID, "--days", DAYS[0]]) == 1
    assert "is paused" in capsys.readouterr().out and lake.asked == []


def test_an_error_is_told_without_what_it_quotes(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    lake.site[DAYS[0]] = ValueError("cannot read 'TESTOWNER ANN'")
    said: list[str] = []
    r.read(lake.store, SID, [DAYS[0]], lake.stage, lake.reader, ADAPTER, log=said.append)
    assert said == [f"{SID} {DAYS[0]}: not read (ValueError)"]
    assert "TESTOWNER" in (lake.stage / SID / "failed" / "00000.txt").read_text()
