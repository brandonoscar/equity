"""Deceased-debtor flags: a name match on a death list, a warning only. Names are made up."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import duckdb
import pytest

from equity.matching import deaths, gate

D = dt.date


def _death(
    case: str, name: str, died: dt.date | None, alt: list[str] | None = None
) -> dict[str, object]:
    return {"case_number": case, "record_kind": "indigent_cremation", "raw_name": name,
            "name_norm": name.upper().replace(",", ""), "alternate_names": alt,
            "death_date": died, "listed_on": None, "source_id": "il.cook.me_burials"}  # fmt: skip


def test_flags_match_full_names_in_any_order() -> None:
    debtors = [("p1", "JOHN SMITH", D(2024, 5, 1)), ("p2", "John A Smith", D(2020, 1, 1)),
               ("p3", "MARY JONES", None), ("p4", "", None)]  # fmt: skip
    records = [
        _death("ME-1", "SMITH, JOHN", D(2022, 3, 1)),
        _death("ME-2", "DOE, JANE", D(2021, 1, 1), alt=["MARY ANN JONES", "MARY JONES"]),
    ]
    rows = deaths.flags(debtors, records)
    assert [(r[0], r[3], r[2], r[9]) for r in rows] == [
        ("p1", "ME-1", 2, True),  # judgment entered after the death date
        ("p3", "ME-2", 2, None),  # an alternate name; no debt date known
    ]  # p2 has a middle initial the record lacks: not the same name


def test_uncovered_run_writes_nothing(tmp_path: Path) -> None:
    assert deaths.build("NY", derived_root=tmp_path, lake=tmp_path) is None
    assert not (tmp_path / "ny").exists()


def test_gate_reads_death_flags(tmp_path: Path) -> None:
    con = duckdb.connect()
    con.execute(f"""COPY (SELECT * FROM (VALUES ('p1', 'i1', 'o1', 'x', 'person_name_address',
        'auto', 'K'), ('p2', 'i2', 'o2', 'y', 'person_name_address', 'auto', 'K'))
        t(debtor_party_id, instrument_uid, owner_party_id, parcel_uid, rule_id, decision, key))
        TO '{(tmp_path / "matches.parquet").as_posix()}' (FORMAT PARQUET)""")
    rows = gate.candidates(tmp_path, tmp_path / "lake", [], [], {})
    assert all(not c.death_checked and not c.deceased for _, c in rows)
    con.execute(f"CREATE TABLE f ({deaths.COLUMNS})")
    con.execute(
        "INSERT INTO f VALUES ('p1', 'JOHN SMITH', 2, 'ME-1', 'unclaimed', NULL, NULL, "
        "'il.cook.me_burials', NULL, NULL)"
    )
    con.execute(f"COPY f TO '{(tmp_path / 'death_flags.parquet').as_posix()}' (FORMAT PARQUET)")
    by = {k["debtor_party_id"]: c for k, c in gate.candidates(tmp_path, tmp_path / "lake", [],
                                                                [], {})}  # fmt: skip
    assert by["p1"].death_checked and by["p1"].deceased
    assert by["p2"].death_checked and not by["p2"].deceased


def test_build_flags_a_covered_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from equity.matching import resolve

    derived, lake = tmp_path / "derived", tmp_path / "lake"
    run = derived / "il-cook"
    run.mkdir(parents=True)
    con = duckdb.connect()

    def put(path: Path, sql: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        con.execute(f"COPY ({sql}) TO '{path.as_posix()}' (FORMAT PARQUET)")

    put(
        run / "matches.parquet",
        "SELECT * FROM (VALUES ('p1', 'j1'), ('p2', 'j2'), "
        "('c1', 'j3')) t(debtor_party_id, instrument_uid)",
    )
    put(
        run / "debtor_summary.parquet",
        "SELECT * FROM (VALUES ('p1', 'JOHN SMITH'), "
        "('p2', 'MARY JONES'), ('c1', 'SMITH JOHN LLC')) t(debtor_party_id, debtor_name)",
    )
    put(
        lake / "xx.court" / "party" / "a.parquet",
        "SELECT * FROM (VALUES "
        "('p1', 'person'), ('p2', 'person'), ('c1', 'org')) t(party_id, party_kind)",
    )
    put(
        lake / "xx.court" / "judgment" / "a.parquet",
        "SELECT * FROM (VALUES "
        "('j1', 'xx.court', DATE '2024-01-02', TIMESTAMPTZ '2026-11-01 00:00:00+00'), "
        "('j2', 'xx.court', DATE '2019-01-02', TIMESTAMPTZ '2026-11-01 00:00:00+00')) "
        "t(judgment_uid, source_id, entered_on, retrieved_at)",
    )
    put(
        lake / "il.cook.me_burials" / "death_record" / "a.parquet",
        "SELECT * FROM (VALUES "
        "('ME-1', 'county_burial', 'SMITH, JOHN', 'SMITH JOHN', NULL::VARCHAR[], "
        "DATE '2022-03-01', NULL::DATE, 'il.cook.me_burials', NULL::TIMESTAMPTZ)) "
        "t(case_number, record_kind, raw_name, name_norm, alternate_names, death_date, "
        "listed_on, source_id, superseded_at)",
    )
    monkeypatch.setitem(
        resolve.STATES, "IL-COOK", {"debtors": [], "courts": ["xx.court"], "owners": []}
    )
    monkeypatch.setattr(resolve, "DERIVED", derived)
    monkeypatch.setattr(resolve, "LAKE", lake)
    res = deaths.build("IL-COOK")
    assert res == {
        "death_records": 1,
        "debtors_checked": 2,
        "debtors_flagged": 1,
        "flagged_three_or_more_words": 0,
        "flagged_debt_after_death": 1,
    }
    rows = duckdb.sql(
        f"SELECT debtor_party_id, debt_after_death FROM "
        f"'{(run / 'death_flags.parquet').as_posix()}'"
    ).fetchall()
    assert rows == [("p1", True)]
    assert deaths.main(["--state", "IL-COOK"]) == 0
    assert '"debtors_flagged": 1' in capsys.readouterr().out
