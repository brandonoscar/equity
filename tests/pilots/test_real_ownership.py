"""Golden ownership cases run through the platform's OWN as-of ownership logic.

"Does the debtor still own the parcel?" is answered in production by
equity.schema.temporal.owners_as_of. These tests build a tiny in-memory DuckDB with just the
ownership_period and party rows a case needs (synthetic — pseudonymized names, synthetic parcel
ids and dates) and call the real function, asserting who it reports as owner on the as-of date.
--disable-socket permits an in-memory DuckDB, so this runs in CI with no network and no index.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import duckdb

from equity.schema import temporal

HERE = Path(__file__).parent
CASES: list[dict[str, Any]] = json.loads((HERE / "golden_ownership.json").read_text())["cases"]

# fixture rows are ingested well before any as-of date and never superseded, so _known() holds.
# naive on purpose: they fill DuckDB TIMESTAMP (tz-naive) columns the real query compares against.
_INGESTED = dt.datetime(2000, 1, 1)  # noqa: DTZ001
_KNOWN = dt.datetime(2030, 1, 1)  # noqa: DTZ001


def _con_for(case: dict[str, Any]) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    con.execute(
        "CREATE TABLE party (party_id VARCHAR, raw_name VARCHAR, "
        "ingested_at TIMESTAMP, superseded_at TIMESTAMP)"
    )
    con.execute(
        "CREATE TABLE ownership_period (parcel_uid VARCHAR, party_id VARCHAR, owner_seq INTEGER, "
        "valid_from DATE, valid_to DATE, row_id VARCHAR, ingested_at TIMESTAMP, "
        "superseded_at TIMESTAMP)"
    )
    seen_parties: set[str] = set()
    for i, r in enumerate(case["rows"]):
        # party is a dimension, one row per party_id; a party holding several periods appears once
        if r["party_id"] not in seen_parties:
            seen_parties.add(r["party_id"])
            con.execute(
                "INSERT INTO party VALUES (?, ?, ?, NULL)",
                [r["party_id"], r["raw_name"], _INGESTED],
            )
        con.execute(
            "INSERT INTO ownership_period VALUES (?, ?, ?, ?, ?, ?, ?, NULL)",
            [
                case["parcel_uid"],
                r["party_id"],
                r["owner_seq"],
                dt.date.fromisoformat(r["valid_from"]),
                dt.date.fromisoformat(r["valid_to"]) if r["valid_to"] else None,
                f"{case['id']}:{i}",
                _INGESTED,
            ],
        )
    return con


def test_ownership_as_of_matches_the_real_temporal_logic() -> None:
    wrong: list[str] = []
    for c in CASES:
        con = _con_for(c)
        on = dt.date.fromisoformat(c["as_of"])
        owners = temporal.owners_as_of(con, c["parcel_uid"], on, _KNOWN)
        con.close()
        got_ids = sorted(o.party_id for o in owners)
        want_ids = sorted(c["expect_owner_party_ids"])
        if got_ids != want_ids:
            wrong.append(f"{c['id']}: owners {got_ids}, expected {want_ids}")
        still = c["debtor_party_id"] in got_ids
        if still != c["expect_debtor_still_owner"]:
            wrong.append(
                f"{c['id']}: debtor_still_owner {still}, expected {c['expect_debtor_still_owner']}"
            )
    assert not wrong, "owners_as_of disagrees with recorded cases:\n" + "\n".join(wrong)


def test_ownership_fixtures_are_synthetic() -> None:
    for c in CASES:
        assert str(c["parcel_uid"]).startswith("parcel:test:"), f"{c['id']} parcel not synthetic"
        for r in c["rows"]:
            assert str(r["raw_name"]).startswith("TESTOWNER "), f"{c['id']} name not pseudonymized"
