"""Golden open-encumbrance cases run through the platform's OWN as-of lien logic.

"What liens are open on this parcel as of a date?" is answered in production by
equity.schema.temporal.open_encumbrances_as_of, using the real doc-type config
(equity.config.doc_types: which doc types are encumbrances, which refs terminate a lien, and which
are parcel-scoped). These tests build a tiny in-memory DuckDB with just the instrument /
instrument_parcel / instrument_ref rows a case needs (synthetic) and call the real function,
asserting which instruments it reports still open. --disable-socket permits in-memory DuckDB, so
this runs in CI with no network and no index.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import duckdb

from equity.config import doc_types
from equity.schema import temporal

HERE = Path(__file__).parent
CASES: list[dict[str, Any]] = json.loads((HERE / "golden_encumbrances.json").read_text())["cases"]

_INGESTED = dt.datetime(2000, 1, 1)  # noqa: DTZ001 - naive to match tz-naive DuckDB TIMESTAMP cols
_KNOWN = dt.datetime(2030, 1, 1)  # noqa: DTZ001 - same
_DOC_TYPES = doc_types()  # real config/doc_types.yaml


def _con_for(case: dict[str, Any]) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    con.execute(
        "CREATE TABLE instrument (instrument_uid VARCHAR, doc_type VARCHAR, recorded_on DATE, "
        "recorded_seq INTEGER, principal_amount DOUBLE, row_id VARCHAR, "
        "ingested_at TIMESTAMP, superseded_at TIMESTAMP)"
    )
    con.execute(
        "CREATE TABLE instrument_parcel (instrument_uid VARCHAR, parcel_uid VARCHAR, "
        "ingested_at TIMESTAMP, superseded_at TIMESTAMP)"
    )
    con.execute(
        "CREATE TABLE instrument_ref (from_uid VARCHAR, to_uid VARCHAR, ref_type VARCHAR, "
        "scope_parcel_uid VARCHAR, ingested_at TIMESTAMP, superseded_at TIMESTAMP)"
    )
    for ins in case["instruments"]:
        con.execute(
            "INSERT INTO instrument VALUES (?, ?, ?, ?, ?, ?, ?, NULL)",
            [
                ins["uid"],
                ins["doc_type"],
                dt.date.fromisoformat(ins["recorded_on"]),
                ins["recorded_seq"],
                ins["principal"],
                f"{case['id']}:{ins['uid']}",
                _INGESTED,
            ],
        )
    for uid in case["on_parcel"]:
        con.execute(
            "INSERT INTO instrument_parcel VALUES (?, ?, ?, NULL)",
            [uid, case["parcel_uid"], _INGESTED],
        )
    for r in case["refs"]:
        con.execute(
            "INSERT INTO instrument_ref VALUES (?, ?, ?, ?, ?, NULL)",
            [r["from_uid"], r["to_uid"], r["ref_type"], r["scope_parcel_uid"], _INGESTED],
        )
    return con


def test_open_encumbrances_match_the_real_temporal_logic() -> None:
    wrong: list[str] = []
    for c in CASES:
        con = _con_for(c)
        on = dt.date.fromisoformat(c["as_of"])
        rows = temporal.open_encumbrances_as_of(con, c["parcel_uid"], on, _KNOWN, _DOC_TYPES)
        con.close()
        got = sorted(e.instrument_uid for e in rows)
        want = sorted(c["expect_open_uids"])
        if got != want:
            wrong.append(f"{c['id']}: open {got}, expected {want}")
    assert not wrong, "open_encumbrances_as_of disagrees with recorded cases:\n" + "\n".join(wrong)


def test_encumbrance_fixtures_are_synthetic() -> None:
    for c in CASES:
        assert str(c["parcel_uid"]).startswith("parcel:test:"), f"{c['id']} parcel not synthetic"
