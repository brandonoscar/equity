"""The Python vocabularies match the SQL CHECK constraints exactly."""

from __future__ import annotations

import re

import pytest

from equity.schema.enums import (
    DOC_TYPES,
    JUDGMENT_EVENTS,
    REF_TYPES,
    TAX_SALE_EVENTS,
    VOCABULARIES,
)


def _check_values(con, table: str, column: str) -> set[str]:  # type: ignore[no-untyped-def]
    texts = [
        r[0]
        for r in con.execute(
            "SELECT expression FROM duckdb_constraints() "
            "WHERE table_name = ? AND constraint_type = 'CHECK'",
            [table],
        ).fetchall()
    ]
    for text in texts:
        # DuckDB quotes column names that are keywords ("level", "event", "role").
        m = re.search(rf"(?<!\w){column}\"?\s+IN\s*\((.*?)\)\)?$", text, flags=re.S)
        if m:
            return set(re.findall(r"'([^']+)'", m.group(1)))
    raise AssertionError(f"no IN-list CHECK on {table}.{column}: {texts}")


def test_doc_types_match_sql(empty_db) -> None:  # type: ignore[no-untyped-def]
    assert _check_values(empty_db, "instrument", "doc_type") == set(DOC_TYPES)


def test_ref_types_match_sql(empty_db) -> None:  # type: ignore[no-untyped-def]
    assert _check_values(empty_db, "instrument_ref", "ref_type") == set(REF_TYPES)


def test_judgment_events_match_sql(empty_db) -> None:  # type: ignore[no-untyped-def]
    assert _check_values(empty_db, "judgment_event", "event") == set(JUDGMENT_EVENTS)


def test_tax_sale_events_match_sql(empty_db) -> None:  # type: ignore[no-untyped-def]
    assert _check_values(empty_db, "tax_sale_event", "event") == set(TAX_SALE_EVENTS)


@pytest.mark.parametrize(("table", "column"), sorted(VOCABULARIES))
def test_v0025_vocabularies_match_sql(empty_db, table: str, column: str) -> None:  # type: ignore[no-untyped-def]
    assert _check_values(empty_db, table, column) == set(VOCABULARIES[(table, column)])
