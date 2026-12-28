"""equity.source_dates: how far each source has been read. Synthetic ids and state only."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import source_dates as sd
from equity.search_index import connect

SINCE = date(2026, 11, 1)


def _days(days: list[str], read: list[int]) -> dict[str, str]:
    return {"_plan.json": json.dumps([{"day": d} for d in days]),
            **{f"_parts/{i:05d}.json": "{}" for i in read}}  # fmt: skip


@pytest.mark.parametrize(
    ("state", "through"),
    [
        (_days(["2026-10-30", "2026-11-02", "2026-11-03"], [0, 1, 2]), date(2026, 11, 3)),
        # a gap: what is recorded on an unread day would not be seen
        (_days(["2026-10-30", "2026-11-02", "2026-11-03"], [0, 2]), date(2026, 11, 1)),
        (_days(["2026-10-01", "2026-10-30", "2026-10-31"], [2]), date(2026, 10, 31)),
        (_days(["2026-11-02"], []), date(2026, 11, 1)),
        (_days(["2026-10-02"], []), None),
        ({"_refreshed.json": '{"at": "2026-12-01T05:00:00+00:00"}'}, date(2026, 12, 1)),
        ({"_plan.json": '[{}, {"poll": "2026-12-02T05:00:00+00:00"}, '
                        '{"poll": "2026-12-03T05:00:00+00:00"}]',
          "_parts/00001.json": ""}, date(2026, 12, 2)),  # the last poll never finished
        ({"_plan.json": '[{"from": "2026-01-01", "to": "2027-01-01"}]',
          "_parts/00000.json": ""}, None),  # loaded once: nothing says when
        ({}, None),
    ],
)  # fmt: skip
def test_read_through(state: Mapping[str, str], through: date | None) -> None:
    assert sd.read_through(state, SINCE) == through


@pytest.fixture
def con(tmp_path: Path) -> duckdb.DuckDBPyConnection:
    c = connect(tmp_path / "s.duckdb")
    for sid, day in (("zz.county.liens", 20), ("zz.county.recorder_index", 20),
                     ("zz.county.parcels", 5)):  # fmt: skip
        c.execute("INSERT INTO sources (source_id, state, version, indexed_at) VALUES "
                  "(?, 'ZZ', 't', ?)", [sid, datetime(2026, 12, day, 12, tzinfo=UTC)])  # fmt: skip
    c.execute("INSERT INTO parcels (source_id, parcel_uid) VALUES ('zz.county.parcels', '99001-1')")
    return c


def test_an_answer_names_every_source_behind_it(con: duckdb.DuckDBPyConnection) -> None:
    counties = {"99001": ("zz.county.recorder_index", "zz.county.not_indexed")}
    found, missing = sd.behind(con, ["zz.county.liens:d1"], ["99001-1", "99003-7"],
                               lambda: counties)  # fmt: skip
    assert found == ["zz.county.liens", "zz.county.parcels", "zz.county.recorder_index"]
    assert missing == ["county 99003: " + sd.NO_RECORDS]
    states = {"zz.county.liens": {"_refreshed.json": '{"at": "2026-12-10T05:00:00+00:00"}'},
              "zz.county.parcels": {"_refreshed.json": '{"at": "2026-12-10T05:00:00+00:00"}'},
              "zz.county.recorder_index": _days(["2026-10-01", "2026-10-02"], [0, 1])}  # fmt: skip
    rows = sd.checked(con, found, SINCE, lambda s: states[s])
    lines = sd.summary(rows, missing, SINCE)
    assert lines[:3] == [
        "zz.county.liens: checked through 2026-12-10",
        "zz.county.parcels: checked through 2026-12-05",  # as far as the index has it
        "zz.county.recorder_index: not checked since 2026-10-02",
    ]
    assert lines[3:] == missing
    con.execute("CREATE OR REPLACE TABLE recorder_counties AS SELECT '99003' AS fips")
    assert sd.behind(con, [], ["99003-7"], lambda: counties) == (
        [], ["county 99003: " + sd.NO_DATE])  # fmt: skip
    unread = sd.checked(con, ["zz.county.liens"], SINCE, lambda _s: {})
    lines = sd.summary(unread, [], SINCE)
    assert "no read date on record" in lines[0] and "cannot say" in lines[1]
    assert sd.behind(con, ["zz.county.liens:d1"], []) == (["zz.county.liens"], [])


def test_state_is_read_locally_then_from_storage(tmp_path: Path) -> None:
    src = tmp_path / "zz.a"
    (src / "_parts").mkdir(parents=True)
    (src / "_plan.json").write_text('[{"day": "2026-11-05"}]')
    (src / "_parts" / "00000.json").write_text("{}")

    class Fake:
        def download(self, key: str) -> bytes:
            if key.startswith("zz.b/"):
                return b'{"_counts.json": "{}"}'
            raise OSError("not found")

    fake: Any = Fake()
    read = sd.reader(tmp_path, fake)
    assert sd.read_through(read("zz.a"), SINCE) == date(2026, 11, 5)
    assert read("zz.b") == {"_counts.json": "{}"} and read("zz.c") == {}
    assert sd.reader(tmp_path)("zz.b") == {}  # no store: nothing is fetched
    assert callable(sd.stored_reader())


def test_a_source_loaded_once_is_dated_by_its_fetch_log(tmp_path: Path) -> None:
    def log(path: Path, day: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        duckdb.sql(f"COPY (SELECT TIMESTAMPTZ '{day} 05:00:00+00' AS retrieved_at) "
                   f"TO '{path.as_posix()}' (FORMAT PARQUET)")  # fmt: skip
        return path

    files = {f"zz.b/fetch_log/{n}.parquet": log(tmp_path / f"{n}.parquet", day).read_bytes()
             for n, day in (("00000", "2026-10-09"), ("00002", "2026-10-07"))}  # fmt: skip
    state = {"_plan.json": "[{}, {}, {}]", "_parts/00000.json": "", "_parts/00002.json": ""}
    files["zz.b/_state.json"] = json.dumps(state).encode()
    files["zz.c/_state.json"] = json.dumps(state).encode()  # its logs are gone

    class Fake:
        def download(self, key: str) -> bytes:
            if key not in files:
                raise OSError("not found")
            return files[key]

    fake: Any = Fake()
    read = sd.reader(tmp_path / "lake", fake)
    assert sd.read_through(read("zz.b"), SINCE) == date(2026, 10, 7)
    assert sd.read_through(read("zz.c"), SINCE) is None
    src = tmp_path / "lake" / "zz.d"
    (src / "_parts").mkdir(parents=True)
    (src / "_plan.json").write_text("[{}, {}]")
    for n in ("00000", "00001"):
        (src / "_parts" / f"{n}.json").write_text("{}")
    log(src / "fetch_log" / "00000.parquet", "2026-10-03")
    assert sd.read_through(sd.reader(tmp_path / "lake")("zz.d"), SINCE) == date(2026, 10, 3)


def test_registered_recorders_are_found_by_county() -> None:
    found = sd.county_records()
    assert "wa.douglas.recorder_index" in found["53017"]
