"""The fuzzy name side index (equity.name_index) and search --fuzzy, on synthetic TESTOWNER
names: a tiny search index built from Parquet, then a Tantivy index built from it."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import name_index as ni
from equity.search import FuzzyHit, search, search_fuzzy
from equity.search_index import FileSource, build, connect

SRC = "oh.testcounty.parcels"
NAMES = {
    "t1": "TESTOWNER, JOHNSON ALPHA",
    "t2": "TESTOWNER SMITH BRAVO",
    "t3": "TESTOWNER BANKS WILL",  # WILL and BANKS: an English stopword list would drop or stem
    "t4": "TESTOWNER RUNNING CHARLIE",
    "t5": "TESTOWNER JOHNSTON DELTA",
    "t6": "TESTOWNERS QUEBEC",
    "t7": "TESTOWNER KILO LIMA",
}


def _write(lake: Path, table: str, rows: list[dict[str, Any]]) -> None:
    out = lake / SRC / table
    out.mkdir(parents=True, exist_ok=True)
    src = lake / f"_{table}.json"
    src.write_text("\n".join(json.dumps(r) for r in rows))
    con = duckdb.connect()
    con.execute("CREATE TABLE t AS SELECT * FROM read_json_auto(?)", [str(src)])
    con.execute(f"COPY t TO '{out / '00000.parquet'}' (FORMAT parquet)")


@pytest.fixture
def db(tmp_path: Path) -> Path:
    lake = tmp_path / "lake"
    _write(lake, "party", [
        {"party_id": pid, "raw_name": name, "party_kind": "person", "org_form": None,
         "address_id": None, "source_id": SRC, "jurisdiction": "39999", "superseded_at": None}
        for pid, name in NAMES.items()
    ])  # fmt: skip
    (lake / SRC / "_counts.json").write_text(json.dumps({"party": len(NAMES)}))
    path = tmp_path / "c.duckdb"
    con = connect(path)
    assert build(con, FileSource(lake), log=lambda _m: None) == [SRC]
    con.close()
    return path


@pytest.fixture
def root(db: Path, tmp_path: Path) -> Path:
    root = tmp_path / "name_index"
    meta = ni.build("oh", db, root / "OH", min_free_mb=0, log=lambda _m: None)
    assert (meta["state"], meta["rows"], meta["layout"]) == ("OH", len(NAMES), ni.LAYOUT)
    assert len(meta["index_version"]) == 16 and meta["built_at"]
    assert not (root / "OH.building").exists()
    return root


def _refs(root: Path, name: str, edits: int = 1) -> dict[str, tuple[int, int]]:
    return {m.party_id: (m.edits, m.exact_words) for m in ni.lookup(name, "OH", edits, root=root)}


def test_exact_words_match_with_no_edits(root: Path) -> None:
    assert _refs(root, "Johnson, Testowner Alpha") == {"t1": (0, 3)}
    m = ni.lookup("TESTOWNER JOHNSON ALPHA", "oh", root=root)[0]
    assert (m.ref, m.state, m.name_key, m.match) == (
        f"{SRC}:t1", "OH", "ALPHA JOHNSON TESTOWNER", "fuzzy (0 edits)")  # fmt: skip


def test_one_changed_letter_is_one_edit(root: Path) -> None:
    assert _refs(root, "TESTOWNER SMITT BRAVO") == {"t2": (1, 2)}


def test_transposed_letters_are_one_edit_in_every_word(root: Path) -> None:
    # SMIHT and TESTOWENR: a swap in two words, beyond the search index's one-word typo rule.
    assert _refs(root, "TESTOWENR SMIHT BRAVO") == {"t2": (2, 1)}
    assert _refs(root, "TESTOWNER JOHNOSN ALPHA") == {"t1": (1, 2)}


def test_missing_letter(root: Path) -> None:
    assert _refs(root, "TESTOWNER JONSON ALPHA") == {"t1": (1, 2)}
    assert _refs(root, "TESTOWNER JOHNSN") == {"t1": (1, 1)}  # JOHNSTON is two edits away


def test_two_edits_need_edits_two(root: Path) -> None:
    assert _refs(root, "TESTOWNER JHONSN ALPHA") == {}
    assert _refs(root, "TESTOWNER JHONSN ALPHA", edits=2) == {"t1": (2, 2)}
    with pytest.raises(ValueError, match="edits"):
        ni.NameIndex(root / "OH").query("TESTOWNER", edits=3)


def test_every_word_is_required(root: Path) -> None:
    assert _refs(root, "TESTOWNER SMITH ALPHA") == {}  # ALPHA is t1's, SMITH is t2's
    assert _refs(root, "TESTOWNER JOHNSON ALPHA ZULU") == {}


def test_ranked_by_exact_words_then_edits(root: Path) -> None:
    ranked = [m.party_id for m in ni.lookup("TESTOWNER JOHNSON", "OH", root=root)]
    assert ranked == ["t1", "t5"]  # JOHNSON exact before JOHNSTON one edit away
    # TESTOWNERS is one edit from TESTOWNER, so t6 is a candidate, ranked after exact words.
    assert [m.party_id for m in ni.lookup("TESTOWNER", "OH", root=root)][-1] == "t6"


def test_no_stemming_and_no_stopwords(root: Path) -> None:
    assert _refs(root, "TESTOWNER BANKS WILL", edits=0) == {"t3": (0, 3)}
    assert _refs(root, "TESTOWNER BANK", edits=0) == {}  # not stemmed to BANK
    assert _refs(root, "TESTOWNER RUN", edits=0) == {}  # not stemmed to RUN
    assert _refs(root, "TESTOWNER RUNNING", edits=0) == {"t4": (0, 2)}


def test_short_words_get_a_smaller_budget() -> None:
    assert [ni.word_budget(w, 2) for w in ("AB", "ABC", "ABCDE", "ABCDEF")] == [0, 1, 1, 2]
    assert ni.osa("SMITH", "SMIHT") == 1 and ni.osa("JOHNSON", "JHONSN") == 2
    assert ni.pair_words(["JOHN", "JON"], ["JOHN"], [1, 1]) is None  # one name word each


def test_status_dirs_and_typo_bench(root: Path) -> None:
    assert ni.index_dirs("oh", root) == [root / "OH"] == ni.index_dirs(None, root)
    assert ni.index_dirs("NJ", root) == [] and ni.index_dirs(None, root / "none") == []
    out = ni.bench(root / "OH", n=5)
    assert out["queries"] >= 1 and out["found"] <= out["queries"] and out["p50_ms"] is not None


def test_disk_guard_removes_a_partial_build(db: Path, tmp_path: Path) -> None:
    with pytest.raises(ni.DiskGuardError):
        ni.build("OH", db, tmp_path / "g" / "OH", min_free_mb=10**9, log=lambda _m: None)
    assert not (tmp_path / "g" / "OH.building").exists() and not (tmp_path / "g" / "OH").exists()
    with pytest.raises(LookupError):
        ni.build("ZZ", db, tmp_path / "z" / "ZZ", min_free_mb=0, log=lambda _m: None)


def test_search_fuzzy_adds_labelled_hits_after_exact_ones(db: Path, root: Path) -> None:
    con = connect(db, read_only=True)
    # Two short words off, neither by sound nor closely enough for Jaro-Winkler: the search
    # index's rules find nothing.
    assert search(con, "TESTOWNER XILO ZIMA", "OH") == []
    hits, status = search_fuzzy(con, "TESTOWNER XILO ZIMA", "OH", root=root)
    assert status["fuzzy"] == "used" and status["added"] == 1
    assert [(h.ref, h.rule, h.score, h.match) for h in hits] == [
        (f"{SRC}:t7", "fuzzy", 0.0, "fuzzy (2 edits)")]  # fmt: skip
    assert isinstance(hits[0], FuzzyHit) and hits[0].edits == 2
    # Exact hits come first and are not repeated as fuzzy ones; 0-edit records are left out.
    hits, _ = search_fuzzy(con, "TESTOWNER JOHNSON", "OH", root=root)
    assert hits[0].rule != "fuzzy"
    assert len({h.ref for h in hits}) == len(hits)
    assert all(h.edits > 0 for h in hits if isinstance(h, FuzzyHit))
    assert hits[: len(search(con, "TESTOWNER JOHNSON", "OH"))] == search(
        con, "TESTOWNER JOHNSON", "OH")  # fmt: skip


def test_search_fuzzy_without_an_index_falls_back(db: Path, tmp_path: Path) -> None:
    con = connect(db, read_only=True)
    hits, status = search_fuzzy(con, "TESTOWNER JOHNSON", "OH", root=tmp_path / "missing")
    assert hits == search(con, "TESTOWNER JOHNSON", "OH")
    assert status["fuzzy"] == "unavailable" and "no fuzzy side index for OH" in status["note"]
    hits, status = search_fuzzy(con, "TESTOWNER XILO ZIMA", "OH", "business",
                                root=tmp_path / "missing")  # fmt: skip
    assert hits == [] and status["fuzzy"] == "skipped"  # businesses are not in the side index


def test_mcp_search_takes_fuzzy(db: Path, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from equity.mcp_server import call

    monkeypatch.setattr(ni, "DEFAULT_ROOT", root)
    out = call("search", {"name": "TESTOWNER XILO ZIMA", "state": "OH", "fuzzy": True}, db)
    assert out["fuzzy"]["fuzzy"] == "used"
    assert [(h["ref"], h["match"]) for h in out["hits"]] == [(f"{SRC}:t7", "fuzzy (2 edits)")]
    assert call("search", {"name": "TESTOWNER XILO ZIMA", "state": "OH"}, db) == []
    monkeypatch.setattr(ni, "DEFAULT_ROOT", root / "missing")
    out = call("search", {"name": "TESTOWNER XILO ZIMA", "state": "OH", "fuzzy": True}, db)
    assert out == {"hits": [], "fuzzy": out["fuzzy"]} and out["fuzzy"]["fuzzy"] == "unavailable"
