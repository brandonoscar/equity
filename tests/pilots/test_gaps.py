"""Checks the pilot lead verdict depends on that no *pure* function covers yet.

Each test below pins a real platform symbol (so renaming it breaks CI on import) and is marked
xfail because exercising it needs the 34 GB DuckDB search index, which is absent in CI. They are
recorded here, not omitted, so the gap is visible and a later pass that builds an in-memory
ontology fixture can drop the xfail. See GAPS.md.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from equity import match_review, search  # noqa: F401 - pins the grade symbols; a rename fails here
from equity.schema import temporal

INDEX = Path("data/search_index.duckdb")


@pytest.mark.xfail(
    reason="identity grade (A/B/C/reject) needs the search index, absent in CI", strict=False
)
def test_grade_pair_against_real_matcher() -> None:
    import duckdb

    assert INDEX.exists(), "no search index available in CI (expected GAP)"
    con = duckdb.connect(str(INDEX), read_only=True)
    g = search.grade_pair(con, "src:debtor", "src:owner")
    assert str(g["grade"]) in {"A", "B", "C", "reject"}


@pytest.mark.xfail(
    reason="still-owns / conveyed-out needs ontology tables in a con, absent in CI", strict=False
)
def test_ownership_as_of_against_real_temporal() -> None:
    import datetime as dt

    import duckdb

    assert INDEX.exists(), "no search index available in CI (expected GAP)"
    con = duckdb.connect(str(INDEX), read_only=True)
    now = dt.datetime.now(dt.UTC)
    owners = temporal.owners_as_of(con, "parcel:test", dt.date(2024, 1, 1), now)
    assert isinstance(owners, list)
