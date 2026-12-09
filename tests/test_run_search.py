"""Name and address search over a run's parties: ranking, ZIP filter, deterministic ties."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from equity import run_search as search


def _lake(tmp_path: Path) -> Path:
    lake = tmp_path / "lake"
    con = duckdb.connect()
    for src, parties, addrs in (
        ("xx.test.liens",
         [("p1", "SMITH, JOHN A", "a1"), ("p2", "JOHN SMYTHE", "a2"), ("p3", "ACME LLC", None)],
         [("a1", "12 MAIN STREET", "TOWN", "NY", "10001"),
          ("a2", "99 ELM ST", "TOWN", "NY", "10002")]),
        ("xx.test.parcels",
         [("o1", "JOHN SMITH", "b1"), ("o2", "JON SMITH", "b2")],
         [("b1", "12 Main St.", "TOWN", "NY", "10001"),
          ("b2", "5 OAK AVE", "CITY", "NY", "10009")]),
    ):  # fmt: skip
        for table, rows, cols in (
            ("party", parties, "party_id, raw_name, address_id"),
            ("address", addrs, "address_id, line1, city, state, zip5"),
        ):
            d = lake / src / table
            d.mkdir(parents=True)
            typed = ", ".join(c + " VARCHAR" for c in cols.split(", "))
            con.execute(f"CREATE OR REPLACE TABLE t ({typed})")
            con.executemany(f"INSERT INTO t VALUES ({', '.join('?' * len(rows[0]))})", rows)
            con.execute(f"COPY t TO '{(d / 'part.parquet').as_posix()}' (FORMAT PARQUET)")
    return lake


def test_build_and_rank(tmp_path: Path) -> None:
    lake = _lake(tmp_path)
    out = tmp_path / "search.duckdb"
    counts = search.build(lake, ["xx.test.liens", "xx.test.parcels"], out)
    assert counts["party_index"] == 5
    hits = search.find(out, "John Smith")
    names = [h["raw_name"] for h in hits]
    # Both words match first (order of words ignored), then one word; exact spellings rank
    # above near ones; ties fall back to party_id.
    assert names[:2] == ["JOHN SMITH", "SMITH, JOHN A"]
    assert set(names[2:]) == {"JOHN SMYTHE", "JON SMITH"}
    assert "ACME LLC" not in names
    assert {h["source_id"] for h in hits} == {"xx.test.liens", "xx.test.parcels"}
    # A street line spelled another way counts toward the rank; a ZIP narrows the list.
    by_addr = search.find(out, "SMITH", address="12 Main Street")
    assert {h["party_id"] for h in by_addr[:2]} == {"p1", "o1"}
    assert [h["party_id"] for h in search.find(out, "SMITH", zip5="10009")] == ["o2"]
    assert search.find(out, "JOHN SMITH") == hits  # same order every time


def test_empty_lake_and_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                            capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    import importlib

    # The module search.main imports (sys.modules), not the package attribute, which a
    # test that reruns resolve as __main__ can leave pointing at another copy.
    resolve = importlib.import_module("equity.matching.resolve")

    assert search.build(tmp_path / "nolake", ["xx.none"], tmp_path / "e.duckdb") == {
        "party_index": 0,
        "name_token": 0,
        "addr_token": 0,
    }
    lake = _lake(tmp_path)
    monkeypatch.setitem(
        resolve.STATES, "XX", {"debtors": ["xx.test.liens"], "owners": ["xx.test.parcels"]}
    )
    monkeypatch.setattr(resolve, "DERIVED", tmp_path / "derived")
    assert search.main(["build", "--state", "XX", "--lake", str(lake)]) == 0
    assert '"party_index": 5' in capsys.readouterr().out
    assert search.main(["find", "JON SMITH", "--state", "XX", "--limit", "1"]) == 0
    assert '"JON SMITH"' in capsys.readouterr().out
    with pytest.raises(SystemExit):
        search.main(["find", "X", "--state", "NOPE"])
