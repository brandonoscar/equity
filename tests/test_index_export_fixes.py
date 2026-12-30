"""What a review of the index's source keeping and export folders found: each test fails without
its fix. Names are pseudonymized (TESTOWNER ...)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import search_index as si
from equity.search_index import (
    SHARE_PREFIX,
    ExportRefusedError,
    FileSource,
    build,
    connect,
    export,
    index_supplements,
    pull,
    refresh,
)
from tests.test_index_keeps_sources import A, B, _ids, _source, quiet
from tests.test_search_index import MemStore, _finish, _party, _write

C = "oh.testthree.parcels"
MAN = f"{SHARE_PREFIX}/manifest.json"


@pytest.fixture
def lake(tmp_path: Path) -> Path:
    _source(tmp_path / "lake", A, "TESTOWNER ALDERWICK", "1 ALDER ST", "TESTOWNER COMMON")
    _source(tmp_path / "lake", B, "TESTOWNER BRACKENBY", "2 BRACKEN AVE", "TESTOWNER COMMON")
    return tmp_path / "lake"


def _index(lake: Path, db: Path) -> duckdb.DuckDBPyConnection:
    c = connect(db)
    build(c, FileSource(lake), log=quiet)
    index_supplements(c, FileSource(lake), log=quiet)
    return c


def _run(db: Path, lake: Path, store: Any, said: list[str]) -> int:
    return refresh(
        db, workers=1, min_free_gb=0, log=said.append, source=FileSource(lake), store=store
    )


def test_an_old_checkout_finds_none_of_the_new_parts(lake: Path, tmp_path: Path) -> None:
    """Code from before folders reads _search_index/<table>/<name>, where the export before still
    has its data_0.parquet: loading that as the new export would go unnoticed."""
    store, con = MemStore(), _index(lake, tmp_path / "i.duckdb")
    export(con, store, tmp_path / "e", log=quiet)
    m = json.loads(store.objects[MAN])
    for t, names in m["tables"].items():  # as the export before folders left them
        store.objects[f"{SHARE_PREFIX}/{t}/data_0.parquet"] = b"old"
        assert not any(f"{SHARE_PREFIX}/{t}/{n}" in store.objects for n in names)
    assert pull(store, tmp_path / "p.duckdb", tmp_path / "w", log=quiet) == 2


def test_a_cache_from_before_hashed_names_is_not_downloaded_again(
    lake: Path, tmp_path: Path
) -> None:
    store, con, cache = MemStore(), _index(lake, tmp_path / "i.duckdb"), tmp_path / "c"
    export(con, store, tmp_path / "e", log=quiet)
    pull(store, tmp_path / "p.duckdb", tmp_path / "w", log=quiet, cache=cache)
    for part in list(cache.glob("*/*.parquet")):
        part.replace(part.with_name(part.name.split("-")[0] + ".parquet"))
    said: list[str] = []
    assert pull(store, tmp_path / "q.duckdb", tmp_path / "w", log=said.append, cache=cache) == 2
    assert any(s.startswith("0 parts downloaded") for s in said), said


def test_a_refresh_cut_off_before_its_export_shares_the_changes_next_time(
    lake: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, db, said = MemStore(), tmp_path / "r.duckdb", list[str]()
    assert _run(db, lake, store, said) == 0
    assert not si.unshared_path(db).exists()
    _source(lake, C, "TESTOWNER CARROWAY", "3 CARR LN", "TESTOWNER COMMON")

    def cut(*_a: Any, **_k: Any) -> None:
        raise OSError("cut off")

    with monkeypatch.context() as m:
        m.setattr(si, "compact", cut)
        with pytest.raises(OSError, match="cut off"):
            _run(db, lake, store, said)
    assert C not in json.loads(store.objects[MAN])["sources"]
    assert _run(db, lake, store, said) == 0
    assert C in json.loads(store.objects[MAN])["sources"]
    assert not si.unshared_path(db).exists()


def test_refresh_with_an_unreadable_supplement_does_not_export_every_time(
    lake: Path, tmp_path: Path
) -> None:
    store, db, said = MemStore(), tmp_path / "r.duckdb", list[str]()
    shutil.rmtree(lake / B / "tax_delinquency_snapshot")  # counted, no file
    assert _run(db, lake, store, said) == 0
    first = store.objects[MAN]
    n = len(store.objects)
    said.clear()
    assert _run(db, lake, store, said) == 0
    assert store.objects[MAN] == first and len(store.objects) == n, said


def test_refresh_that_keeps_a_source_keeps_the_locators(lake: Path, tmp_path: Path) -> None:
    store, db, said = MemStore(), tmp_path / "r.duckdb", list[str]()
    assert _run(db, lake, store, said) == 0
    c = connect(db)
    assert "locators" in si._tables(c)
    c.close()
    shutil.rmtree(lake / B / "party")
    _finish(lake, B, {"party": 3, "address": 2, "tax_delinquency_snapshot": 1})
    # supplements load once for the new version; the refresh after that changes nothing
    _run(db, lake, store, said)
    said.clear()
    assert _run(db, lake, store, said) == 0
    assert any("0 sources, 0 matcher states, 0 supplement" in s for s in said), said
    c = connect(db)
    assert "locators" in si._tables(c), said


def test_refresh_after_a_refused_export_does_not_report_success(lake: Path, tmp_path: Path) -> None:
    store, db, said = MemStore(), tmp_path / "r.duckdb", list[str]()
    assert _run(db, lake, store, said) == 0
    shutil.rmtree(lake / B)
    assert _run(db, lake, store, said) == 1
    said.clear()
    code = _run(db, lake, store, said)
    shared = set(json.loads(store.objects[MAN])["sources"])
    assert code == 1 or shared == {A}, (code, shared, said)


def test_a_stale_drop_does_not_excuse_losing_a_source_that_came_back(
    lake: Path, tmp_path: Path
) -> None:
    # enough rows elsewhere that the 5% guard is not what decides
    for i in range(4, 70):
        _source(
            lake, f"oh.testx{i}.parcels", "TESTOWNER ALDERWICK", "1 ALDER ST", "TESTOWNER COMMON"
        )
    _source(lake, B, "TESTOWNER ALDERWICK", "1 ALDER ST", "TESTOWNER COMMON")
    store = MemStore()
    one = _index(lake, tmp_path / "one.duckdb")
    export(one, store, tmp_path / "e", log=quiet)
    shutil.move(lake / B, tmp_path / "aside")
    build(one, FileSource(lake), log=quiet)
    export(one, store, tmp_path / "e", log=quiet)  # machine one drops B, exports
    shutil.move(tmp_path / "aside", lake / B)
    pull(store, tmp_path / "two.duckdb", tmp_path / "w", log=quiet)
    two = _index(lake, tmp_path / "two.duckdb")  # B is back; machine two shares it
    export(two, store, tmp_path / "e", log=quiet)
    assert B in json.loads(store.objects[MAN])["sources"]
    with pytest.raises(ExportRefusedError):  # machine one, not refreshed, exports again
        export(one, store, tmp_path / "e", log=quiet)


def test_an_export_that_finished_meanwhile_is_not_replaced_by_a_poorer_one(
    lake: Path, tmp_path: Path
) -> None:
    store_one = _index(lake, tmp_path / "one.duckdb")
    _source(lake, C, "TESTOWNER CARROWAY", "3 CARR LN", "TESTOWNER COMMON")
    richer = _index(lake, tmp_path / "two.duckdb")

    class Race(MemStore):
        fire = False

        def upload(self, key: str, data: bytes) -> None:
            super().upload(key, data)
            if self.fire:
                self.fire = False
                export(richer, self, tmp_path / "e2", log=quiet)

    store = Race()
    export(store_one, store, tmp_path / "e", log=quiet)
    store.fire = True
    with pytest.raises(ExportRefusedError):
        export(store_one, store, tmp_path / "e", log=quiet)
    assert C in json.loads(store.objects[MAN])["sources"]


def test_a_drop_leaves_the_matcher_tables_alone(lake: Path, tmp_path: Path) -> None:
    d = tmp_path / "derived" / "oh"
    d.mkdir(parents=True)
    duckdb.execute(
        f"COPY (SELECT 'p1' AS debtor_party_id, DATE '2020-01-01' AS death_date, "
        f"'{B}' AS source_id, true AS debt_after_death) "
        f"TO '{d}/death_flags.parquet' (FORMAT parquet)"
    )
    con = _index(lake, tmp_path / "i.duckdb")
    src = FileSource(lake)
    si.index_matcher(con, src, log=quiet)
    assert _ids(con, "m_death_flags") == {B}
    shutil.move(lake / B, tmp_path / "aside")
    build(con, src, log=quiet)
    shutil.move(tmp_path / "aside", lake / B)  # the folder is back
    build(con, src, log=quiet)
    si.index_matcher(con, src, log=quiet)
    assert _ids(con, "m_death_flags") == {B}, "death flag lost until the matcher runs again"


def test_an_offloaded_source_with_one_local_new_part_keeps_its_rows(
    lake: Path, tmp_path: Path
) -> None:
    con = _index(lake, tmp_path / "i.duckdb")
    before = con.execute("SELECT count(*) FROM names WHERE source_id = ?", [B]).fetchone()
    shutil.rmtree(lake / B / "party")
    _write(lake, B, "party", [_party("new1", "TESTOWNER NEWPART", "person", B, "a_both")])
    (lake / B / "_offloaded").write_text("x")
    _finish(lake, B, {"party": 3, "address": 2, "tax_delinquency_snapshot": 1})
    build(con, FileSource(lake), log=quiet)
    assert con.execute("SELECT count(*) FROM names WHERE source_id = ?", [B]).fetchone() >= before
