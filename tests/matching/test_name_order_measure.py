"""Measuring each source's person-name word order from a lake (equity.matching.name_order):
the reader, the command, and a config that is missing or wrong. Names are invented."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest
import yaml

from equity.matching import name_order


def _party(lake: Path, source: str, rows: list[tuple[str, str, str | None]]) -> None:
    """rows: (raw_name, party_kind, superseded_at)."""
    folder = lake / source / "party"
    folder.mkdir(parents=True)
    con = duckdb.connect()
    con.execute("CREATE TABLE p (raw_name VARCHAR, party_kind VARCHAR, superseded_at TIMESTAMP)")
    con.executemany("INSERT INTO p VALUES (?, ?, ?)", rows)
    con.execute(f"COPY p TO '{(folder / '0.parquet').as_posix()}' (FORMAT PARQUET)")


N = name_order.ORDER_MIN_NAMES


@pytest.fixture
def lake(tmp_path: Path) -> Path:
    lk = tmp_path / "lake"
    # Surname first: TESTOWNERn MARY. Companies and superseded rows are not read.
    _party(lk, "zz.last_first", [
        *((f"TESTOWNER{i} MARY", "person", None) for i in range(N)),
        *((f"MARY TESTOWNER{i}", "org", None) for i in range(N)),
        *((f"MARY TESTOWNER{i}", "person", "2026-01-01") for i in range(N)),
    ])  # fmt: skip
    _party(lk, "zz.first_last", [(f"JOHN TESTOWNER{i}", "unknown", None) for i in range(N)])
    # Too few names to call: stays unmeasured.
    _party(lk, "zz.few", [(f"JOHN TESTOWNER{i}", "person", None) for i in range(N - 1)])
    return lk


def test_each_source_is_measured_from_its_current_person_names(lake: Path) -> None:
    got = name_order.measure_lake(lake)
    assert got["zz.last_first"] == {"order": "last_first", "first_name_first": 0,
                                    "first_name_last": N, "names": N}  # fmt: skip
    assert got["zz.first_last"]["order"] == "first_last"
    assert got["zz.few"] == {"order": None, "first_name_first": N - 1, "first_name_last": 0,
                             "names": N - 1}  # fmt: skip


def test_only_the_named_sources_are_measured(lake: Path) -> None:
    assert list(name_order.measure_lake(lake, ["zz.few"])) == ["zz.few"]


def test_the_command_prints_config_yaml_and_names_what_it_could_not_call(
    lake: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert name_order.main(["--lake", str(lake)]) == 0
    out = capsys.readouterr().out
    body = yaml.safe_load(out)  # the '# not called' lines are YAML comments
    assert body == {"sources": {
        "zz.first_last": {"order": "first_last", "first_name_first": N, "first_name_last": 0,
                          "names": N},
        "zz.last_first": {"order": "last_first", "first_name_first": 0, "first_name_last": N,
                          "names": N}}}  # fmt: skip
    assert "# not called: zz.few " in out


def test_a_missing_config_measures_no_source(tmp_path: Path) -> None:
    assert name_order.source_order("zz.any", tmp_path / "none.yaml") is None
    assert name_order.source_order(None) is None


def test_a_config_with_an_unknown_order_is_refused(tmp_path: Path) -> None:
    bad = tmp_path / "name_order.yaml"
    bad.write_text("sources:\n  zz.bad: {order: sideways}\n")
    with pytest.raises(ValueError, match=r"zz\.bad: order must be one of"):
        name_order.source_order("zz.bad", bad)
