"""equity.freshness: the date each source was last read, on synthetic lakes."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb

from equity import freshness as fr


def _fetch_log(lake: Path, sid: str, *times: datetime) -> None:
    d = lake / sid / "fetch_log"
    d.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("CREATE TABLE t (fetch_id VARCHAR, retrieved_at TIMESTAMPTZ)")
    con.executemany("INSERT INTO t VALUES (?, ?)", [[f"f{i}", t] for i, t in enumerate(times)])
    con.execute(f"COPY t TO '{d / '00000.parquet'}' (FORMAT parquet)")
    con.close()


def _index(*rows: tuple[str, datetime]) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("CREATE TABLE sources (source_id VARCHAR, state VARCHAR, version VARCHAR, "
                "indexed_at TIMESTAMPTZ, rows VARCHAR)")  # fmt: skip
    con.executemany("INSERT INTO sources VALUES (?, 'OH', 'v', ?, '{}')", [list(r) for r in rows])
    con.execute("CREATE TABLE parcels (source_id VARCHAR, parcel_uid VARCHAR)")
    con.execute("CREATE TABLE parcel_values (source_id VARCHAR, parcel_uid VARCHAR)")
    return con


def test_order_fetched_then_indexed_then_not_known(tmp_path: Path) -> None:
    lake = tmp_path / "lake"
    _fetch_log(lake, "oh.test.liens", datetime(2026, 11, 1, 9, tzinfo=UTC),
               datetime(2026, 11, 20, 23, tzinfo=UTC))  # fmt: skip
    con = _index(("oh.test.liens", datetime(2026, 12, 1, tzinfo=UTC)),
                 ("oh.test.parcels", datetime(2026, 12, 2, tzinfo=UTC)))  # fmt: skip
    reads = fr.last_read(["oh.test.liens", "oh.test.parcels", "oh.test.gone"], con, lake,
                         tmp_path / "none.json")  # fmt: skip
    assert (reads["oh.test.liens"].read_on, reads["oh.test.liens"].basis) == (
        date(2026, 11, 20),
        "fetched",
    )
    assert reads["oh.test.liens"].label() == "read 2026-11-20"
    assert reads["oh.test.parcels"].label() == "read on or before 2026-12-02 (indexed)"
    assert reads["oh.test.gone"].label() == "read date not known"


def test_refresh_saves_dates_for_a_machine_without_the_lake(tmp_path: Path) -> None:
    lake, cache = tmp_path / "lake", tmp_path / "freshness.json"
    _fetch_log(lake, "oh.test.liens", datetime(2026, 10, 5, tzinfo=UTC))
    cache.write_text(json.dumps({"fetched": {"ga.test.civil": "2026-09-01"}}))
    assert fr.refresh(lake, cache) == {"sources": 2, "from_this_lake": 1}
    reads = fr.last_read(["oh.test.liens", "ga.test.civil"], None, tmp_path / "no_lake", cache)
    assert reads["oh.test.liens"].read_on == date(2026, 10, 5)
    assert reads["ga.test.civil"].basis == "fetched"


def test_stale_debt_source_warns_and_unknown_warns(tmp_path: Path) -> None:
    lake = tmp_path / "lake"
    _fetch_log(lake, "oh.test.liens", datetime(2026, 11, 1, tzinfo=UTC))
    ws = fr.warnings(["oh.test.liens", "oh.test.gone"], date(2026, 12, 2), None, lake,
                     tmp_path / "none.json")  # fmt: skip
    assert len(ws) == 2
    assert ws[0].startswith("debt source oh.test.gone: read date not known")
    assert "31 days before 2026-12-02, over 30" in ws[1]
    assert fr.warnings(["oh.test.liens"], date(2026, 12, 1), None, lake,
                       tmp_path / "none.json") == []  # 30 days is not over 30  # fmt: skip


def test_parcel_ref_takes_the_weakest_date_of_its_sources(tmp_path: Path) -> None:
    con = _index(("oh.test.parcels", datetime(2026, 12, 2, tzinfo=UTC)),
                 ("oh.test.values", datetime(2026, 6, 1, tzinfo=UTC)))  # fmt: skip
    con.execute("INSERT INTO parcels VALUES ('oh.test.parcels', '39001-0001')")
    con.execute("INSERT INTO parcel_values VALUES ('oh.test.values', '39001-0001')")
    d = fr.ref_dates(["39001-0001", "39001-0002", "oh.test.parcels:o1"], con,
                     tmp_path / "lake", tmp_path / "none.json")  # fmt: skip
    assert d["39001-0001"]["read_on"] == date(2026, 6, 1)
    assert [s["source_id"] for s in d["39001-0001"]["sources"]] == [
        "oh.test.parcels", "oh.test.values"]  # fmt: skip
    assert d["39001-0002"]["label"] == "source not known"
    assert d["oh.test.parcels:o1"]["read_on"] == date(2026, 12, 2)


def test_source_of() -> None:
    assert fr.source_of("oh.test.liens:i1") == "oh.test.liens"
    assert fr.source_of("fl.x.civil:2024:CA:1") == "fl.x.civil"
    assert fr.source_of("39001-0001") is None


def test_lead_export_rows_end_with_the_source_read_date(tmp_path: Path) -> None:
    from equity.lead_export import DATE_COLUMNS, add_dates

    lake = tmp_path / "lake"
    _fetch_log(lake, "oh.test.liens", datetime(2026, 11, 1, tzinfo=UTC))
    _fetch_log(lake, "oh.test.court", datetime(2026, 12, 20, tzinfo=UTC))
    cols, rows = add_dates(["claim_uid", "source_id"],
                           [("j1", "oh.test.liens"), ("j2", "oh.test.court"), ("j3", None)],
                           date(2026, 12, 27), lake, tmp_path / "none.json")  # fmt: skip
    assert cols == ["claim_uid", "source_id", *DATE_COLUMNS]
    j1, j2, j3 = rows
    assert j1[2:4] == (date(2026, 11, 1), "fetched") and "56 days before" in str(j1[4])
    assert j2[2:] == (date(2026, 12, 20), "fetched", None)
    assert j3[2:] == (None, "not known", "source not named")
