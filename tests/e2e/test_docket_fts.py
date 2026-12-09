"""Full-text docket search (DuckDB's fts extension, BM25 with English stemming): a case whose
docket mentions the words is found, stemmed forms match, restricted sources stay out, and an
index without the text index says so."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from equity import search
from equity.search_index import connect, load_fts
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources

CIV = "fl.testcounty.civil"
WORLD: dict[str, dict[str, list[dict[str, Any]]]] = {
    CIV: {
        "party": [{"party_id": "p1", "raw_name": "TESTOWNER CREDIT UNION"},
                  {"party_id": "d1", "raw_name": "TESTOWNER ALPHA SMITH"},
                  {"party_id": "d2", "raw_name": "TESTOWNER BETA JONES"}],
        "court_case": [{"case_uid": "c1", "case_number_raw": "2024-CC-1", "court_id": "test",
                        "filed_on": "2024-01-10"},
                       {"case_uid": "c2", "case_number_raw": "2024-CC-2", "court_id": "test",
                        "filed_on": "2024-02-10"}],
        "case_party": [{"case_uid": "c1", "party_id": "p1", "role": "plaintiff"},
                       {"case_uid": "c1", "party_id": "d1", "role": "defendant"},
                       {"case_uid": "c2", "party_id": "d2", "role": "defendant"}],
        "docket_entry": [
            {"case_uid": "c1", "entry_no": 1, "entry_date": "2024-01-10",
             "text": "COMPLAINT FILED"},
            {"case_uid": "c1", "entry_no": 7, "entry_date": "2024-06-01",
             "text": "FINAL JUDGMENT FOR PLAINTIFF IN THE AMOUNT OF $41,250.00"},
            {"case_uid": "c1", "entry_no": 9, "entry_date": "2024-08-01",
             "text": "WRIT OF GARNISHMENTS ISSUED"},
            {"case_uid": "c2", "entry_no": 1, "entry_date": "2024-02-10",
             "text": "CASE DISMISSED FOR LACK OF PROSECUTION"}],
    },
}  # fmt: skip


def _fts_available() -> bool:
    try:
        load_fts(connect(":memory:"))
    except Exception:
        return False
    return True


pytestmark = pytest.mark.skipif(not _fts_available(), reason="fts extension not installable")


@pytest.fixture
def con(tmp_path: Path) -> Any:
    write_sources(tmp_path / "lake", WORLD)
    return _index(tmp_path / "lake", tmp_path / "i.duckdb")


def test_docket_search_finds_words_and_stems(con: Any) -> None:
    rows = search.docket_search(con, "final judgment")
    assert rows[0]["case_ref"] == f"{CIV}:c1" and rows[0]["entry_no"] == 7
    assert "TESTOWNER ALPHA SMITH (defendant)" in rows[0]["parties"]
    assert rows[0]["case_number"] == "2024-CC-1"
    garn = search.docket_search(con, "garnishment")  # stem: GARNISHMENTS
    assert [r["entry_no"] for r in garn] == [9]
    assert search.docket_search(con, "foreclosure") == []
    assert [r["case_uid"] for r in search.docket_search(con, "dismissed", state="FL")] == ["c2"]
    assert search.docket_search(con, "dismissed", state="OH") == []


def test_restricted_source_dockets_stay_out(con: Any, tmp_path: Path,
                                            monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    kinds = tmp_path / "debt_kinds.yaml"
    kinds.write_text(yaml.safe_dump({"restricted_kinds": ["child_support"],
                                     "sources": {CIV: "child_support"}}))  # fmt: skip
    monkeypatch.setenv("EQUITY_DEBT_KINDS", str(kinds))
    assert search.docket_search(con, "final judgment") == []


def test_no_text_index_says_so(tmp_path: Path) -> None:
    con = connect(tmp_path / "empty.duckdb")
    with pytest.raises(LookupError, match="docket_fts"):
        search.docket_search(con, "judgment")
