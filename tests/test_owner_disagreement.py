"""equity.owner_disagreement on a synthetic lake (pseudonymized TESTOWNER names)."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from equity import owner_disagreement as od

MARION, STATEWIDE, LAKE_CO = "in.marion.parcels", "in.statewide.parcels", "in.lake.parcels"


def _write(path: Path, sql: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    duckdb.sql(f"COPY ({sql}) TO '{path.as_posix()}' (FORMAT parquet)")


def _source(lake: Path, sid: str, owners: list[tuple[str, str, str, str, bool]]) -> None:
    """owners: (parcel_uid, observed_on, jurisdiction, raw_name, superseded)."""
    snap = " UNION ALL ".join(
        f"SELECT '{sid}' AS source_id, '{uid}' AS parcel_uid, 'p{i}' AS party_id, "
        f"DATE '{on}' AS observed_on, '{j}' AS jurisdiction, "
        f"{'TIMESTAMPTZ ' + repr('2026-02-01') if gone else 'NULL::TIMESTAMPTZ'} AS superseded_at"
        for i, (uid, on, j, _, gone) in enumerate(owners)
    )
    party = " UNION ALL ".join(
        f"SELECT '{sid}' AS source_id, 'p{i}' AS party_id, '{name}' AS raw_name, "
        "NULL::TIMESTAMPTZ AS superseded_at"
        for i, (_, _, _, name, _) in enumerate(owners)
    )
    _write(lake / sid / "owner_snapshot" / "00000.parquet", snap)
    _write(lake / sid / "party" / "00000.parquet", party)


@pytest.fixture
def lake(tmp_path: Path) -> Path:
    m, i = "18097", "18089"
    _source(tmp_path, STATEWIDE, [
        (f"{m}-1", "2026-01-01", m, "TESTOWNER ALPHA", False),
        (f"{m}-2", "2026-01-01", m, "TESTOWNER BETA", False),
        (f"{m}-2", "2026-01-01", m, "TESTOWNER GAMMA", False),
        (f"{m}-3", "2026-01-01", m, "TESTOWNER DELTA", False),
        (f"{m}-4", "2026-01-01", m, "TESTOWNER ONLYSTATE", False),
        (f"{m}-5", "2026-01-01", m, "TESTOWNER NEWER", False),
        (f"{m}-6", "2026-01-01", m, "TESTOWNER ZETA JR", False),
        (f"{i}-9", "2026-01-01", i, "TESTOWNER ETA", False),
    ])  # fmt: skip
    _source(tmp_path, MARION, [
        (f"{m}-1", "2026-01-05", m, "Alpha, Testowner", False),  # same key, other order
        (f"{m}-2", "2026-01-05", m, "TESTOWNER BETA", False),  # one owner dropped: shared
        (f"{m}-3", "2026-01-05", m, "TESTOWNER EPSILON", False),  # no key in common
        (f"{m}-5", "2025-06-01", m, "TESTOWNER OLDER", False),  # older snapshot: not current
        (f"{m}-5", "2026-01-05", m, "TESTOWNER NEWER", False),
        (f"{m}-6", "2026-01-05", m, "TESTOWNER ZETA", False),  # JR is a stop word
        (f"{m}-6", "2026-01-05", m, "TESTOWNER SUPERSEDED", True),  # superseded: ignored
    ])  # fmt: skip
    _source(tmp_path, LAKE_CO, [(f"{i}-77", "2026-01-05", i, "TESTOWNER THETA", False)])
    return tmp_path


def test_counts_per_county_and_pair(lake: Path) -> None:
    sources = od.built(lake, od.owner_sources([MARION, STATEWIDE, LAKE_CO, "in.dlgf.parcels",
                                               "oh.statewide.parcels"], "IN"))  # fmt: skip
    assert sources == [LAKE_CO, MARION, STATEWIDE]  # in.dlgf.parcels is not in the lake
    rows = {(r.county, r.source_a, r.source_b): r for r in od.count(lake, sources)}
    marion = rows[("18097", MARION, STATEWIDE)]
    assert (marion.parcels_a, marion.parcels_b, marion.both) == (5, 6, 5)
    assert (marion.same, marion.differ_shared, marion.differ_none) == (3, 1, 1)
    lake_co = rows[("18089", LAKE_CO, STATEWIDE)]  # different parcel ids: no overlap
    assert (lake_co.parcels_a, lake_co.parcels_b, lake_co.both, lake_co.same) == (1, 1, 0, 0)
    assert len(rows) == 2


def test_report_has_counts_only_and_names_missing_sources(lake: Path) -> None:
    text = od.run(lake, [MARION, STATEWIDE, LAKE_CO, "in.dlgf.parcels"], ["IN", "OH"])
    assert (
        "| Marion County | 18097 | `in.marion.parcels` | `in.statewide.parcels` "
        "| 5 | 6 | 5 | 3 | 1 | 1 |"
    ) in text
    assert "Not in the lake: `in.dlgf.parcels`." in text
    assert "## OH" in text and "No county has two owner sources in the lake." in text
    assert "TESTOWNER" not in text.upper()  # no name reaches the report


def test_fewer_than_two_sources_gives_no_rows(lake: Path) -> None:
    assert od.count(lake, [STATEWIDE]) == []
