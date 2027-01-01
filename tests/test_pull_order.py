"""An index pulled from storage holds each table in the order of its lookup key, whatever order
its parts were written in: otherwise a lookup reads tens of blocks where one would do."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pytest

from equity import search_index
from equity.search_index import (
    SHARE_PREFIX,
    connect,
    export,
    insert_in_order,
    part_key,
    pull,
)
from tests.test_search_index import MemStore


def _parts(folder: Path, groups: list[list[str | None]]) -> list[str]:
    """One Parquet file per list of keys, as threads writing side by side leave them."""
    files = []
    for n, keys in enumerate(groups):
        f = folder / f"data_{n}.parquet"
        duckdb.connect().execute(
            f"COPY (SELECT unnest(?::VARCHAR[]) AS name_key, 'p{n}' AS party_id, 's' AS source_id) "
            f"TO '{f}' (FORMAT parquet)", [keys])  # fmt: skip
        files.append(str(f))
    return files


@pytest.mark.parametrize("chunk", [1, 3, 1_000_000])  # one range a part, a few, one for all
def test_parts_written_side_by_side_load_in_key_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, chunk: int
) -> None:
    keys: list[list[str | None]] = [
        ["ALPHA TESTOWNER", "DELTA TESTOWNER", "GAMMA TESTOWNER"],
        ["BRAVO TESTOWNER", "CEDAR TESTOWNER", "CEDAR TESTOWNER", None],
        ["", "ALPHA TESTOWNER", "ÉLAN TESTOWNER", "O'TESTOWNER"],
        [None, None],
    ]
    monkeypatch.setattr(search_index, "SORT_CHUNK_ROWS", chunk)
    con = connect(tmp_path / "i.duckdb")
    insert_in_order(con, "names", "name_key", _parts(tmp_path, keys))
    got = [r[0] for r in con.execute("SELECT name_key FROM names ORDER BY rowid").fetchall()]
    want = [k for part in keys for k in part]
    assert got == [*sorted(k for k in want if k is not None), None, None, None]


def test_a_pulled_index_is_in_key_order(tmp_path: Path) -> None:
    db = connect(tmp_path / "i.duckdb")
    names = [f"TESTOWNER {w}" for w in ("ALPHA", "BRAVO", "CEDAR", "DELTA", "GAMMA", "OMEGA")]
    for n, name in enumerate(names):
        db.execute("INSERT INTO names (source_id, party_id, raw_name, name_key) "
                   "VALUES ('oh.testcounty.parcels', ?, ?, ?)", [f"p{n}", name, name])  # fmt: skip
    store = MemStore()
    export(db, store, tmp_path / "exp", log=lambda _m: None)
    # the parts as two threads leave them: every other name each
    key = f"{SHARE_PREFIX}/manifest.json"
    manifest = json.loads(store.objects[key])
    whole = tmp_path / "names.parquet"
    whole.write_bytes(store.objects[part_key(manifest, "names", manifest["tables"]["names"][0])])
    for n in (0, 1):
        half = tmp_path / f"half_{n}.parquet"
        duckdb.connect().execute(
            f"COPY (SELECT * FROM '{whole}' WHERE party_id[2:]::INT % 2 = {n}) "
            f"TO '{half}' (FORMAT parquet)")  # fmt: skip
        store.objects[part_key(manifest, "names", half.name)] = half.read_bytes()
    manifest["tables"]["names"], manifest["sha256"] = ["half_0.parquet", "half_1.parquet"], {}
    store.objects[key] = json.dumps(manifest).encode()
    pull(store, tmp_path / "pulled.duckdb", tmp_path / "pull", log=lambda _m: None)
    con = connect(tmp_path / "pulled.duckdb", read_only=True)
    assert [r[0] for r in con.execute("SELECT name_key FROM names ORDER BY rowid").fetchall()] == (
        names)  # fmt: skip
