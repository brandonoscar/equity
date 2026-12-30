"""`search_index build --only` reads the named sources and nothing else: on 2026-12-30 a trial of
one 2.6 MB source went on to download the supplements of every source in storage."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pytest

from equity import search_index, watch

OH, PA = "oh.testcounty.judgments", "pa.testcounty.judgments"


def _put(path: Path, select: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    duckdb.connect().execute(f"COPY ({select}) TO '{path}' (FORMAT parquet)")


@pytest.fixture
def stored(tmp_path: Path) -> Path:
    """Two built sources, each with a judgment, and two states' matcher output."""
    for src in (OH, PA):
        folder = tmp_path / "lake" / src
        _put(folder / "judgment" / "0.parquet",
             "SELECT 'j1' AS judgment_uid, 'c1' AS case_uid, DATE '2024-01-02' AS entered_on, "
             f"1000 AS principal, 'money' AS judgment_type, '{src}' AS source_id, "
             "NULL::TIMESTAMP AS superseded_at")  # fmt: skip
        _put(folder / "party" / "0.parquet",
             "SELECT 'p1' AS party_id, 'TESTOWNER ALPHA' AS raw_name, 'person' AS party_kind, "
             f"NULL AS address_id, '{src}' AS source_id, "
             "NULL::TIMESTAMP AS superseded_at")  # fmt: skip
        (folder / "_counts.json").write_text(json.dumps({"judgment": 1, "party": 1}))
        _put(tmp_path / "derived" / src[:2].upper() / "person_of.parquet",
             "SELECT 'p1' AS party_id, 'x1' AS person_id")  # fmt: skip
    return tmp_path / "lake"


def _built(db: Path) -> tuple[list[str], list[str], list[str]]:
    con = duckdb.connect(str(db), read_only=True)
    try:
        return tuple(  # type: ignore[return-value]
            [str(r[0]) for r in con.execute(f"SELECT DISTINCT {c} FROM {t} ORDER BY 1").fetchall()]
            for t, c in (("sources", "source_id"), ("supplement_runs", "source_id"),
                         ("matcher_runs", "state")))  # fmt: skip
    finally:
        con.close()


@pytest.mark.parametrize(
    ("limits", "sources", "states"),
    [
        (["--only", OH], [OH], ["OH"]),
        (["--states", "pa"], [PA], ["PA"]),
        ([], [OH, PA], ["OH", "PA"]),
    ],
)
def test_a_limited_build_reads_only_what_was_asked(
    stored: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    limits: list[str], sources: list[str], states: list[str],
) -> None:  # fmt: skip
    monkeypatch.setattr(watch, "run", lambda *_a, **_k: None)
    db = tmp_path / "s.duckdb"
    search_index.main(["--db", str(db), "build", "--lake", str(stored), *limits])
    assert _built(db) == (sources, sources, states)


@pytest.mark.parametrize("flag", ["--only", "--states"])
def test_an_empty_list_is_an_error_not_everything(tmp_path: Path, flag: str) -> None:
    with pytest.raises(SystemExit):
        search_index.main(["--db", str(tmp_path / "s.duckdb"), "build", flag])
