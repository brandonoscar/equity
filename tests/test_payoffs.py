"""Open Florida debts say when nobody checked whether they were paid (config/payoffs.yaml)."""

from __future__ import annotations

import csv
from pathlib import Path

import duckdb
import pytest

from equity import lead_export
from equity.matching import payoffs, resolve
from tests.test_entities import _write

INST = {"doc_type": "JUDGMENT_LIEN", "doc_type_raw": "JUDGMENT", "recorded_on": "2025-03-01",
        "principal_amount": 900.0, "jurisdiction": "12001"}  # fmt: skip


def _source(lake: Path, source: str, insts: list[dict[str, object]]) -> None:
    rows = [{"source_id": source, **INST, **i} for i in insts]
    _write(lake / source / "instrument" / "1.parquet", rows)
    _write(lake / source / "party" / "1.parquet", [
        {"party_id": f"p-{r['instrument_uid']}", "raw_name": f"TESTOWNER {r['instrument_uid']}",
         "party_kind": "person", "org_name_norm": None, "address_id": None}
        for r in rows])  # fmt: skip
    _write(lake / source / "instrument_party" / "1.parquet", [
        {"instrument_uid": r["instrument_uid"], "party_id": f"p-{r['instrument_uid']}",
         "role": "debtor"} for r in rows])  # fmt: skip


@pytest.fixture
def run(tmp_path: Path) -> Path:
    lake = tmp_path / "lake"
    # A clerk whose satisfactions cite nothing; one whose satisfaction names what it pays; a
    # list of what is still owed; and another state.
    _source(lake, "fl.a.or", [{"instrument_uid": "A1"}, {"instrument_uid": "A2", "doc_type":
                              "RELEASE", "doc_type_raw": "SATISFACTION"}])  # fmt: skip
    _source(lake, "fl.b.or", [
        {"instrument_uid": "B1", "recorded_on": "2020-01-01"},
        {"instrument_uid": "B2"},
        {"instrument_uid": "B3", "recorded_on": "2019-01-01"},
        {"instrument_uid": "BR", "doc_type": "RELEASE", "recorded_on": "2021-01-01"},
    ])  # fmt: skip
    _write(lake / "fl.b.or" / "instrument_ref" / "1.parquet",
           [{"from_uid": "BR", "to_uid": "B1", "ref_type": "releases"}])  # fmt: skip
    _source(lake, "fl.dor.tax_warrants", [{"instrument_uid": "W1"}])
    _source(lake, "ga.a.or", [{"instrument_uid": "G1"}])
    _write(lake / "fl.p" / "owner_snapshot" / "1.parquet",
           [{"parcel_uid": "12001-1", "party_id": "o1", "source_id": "fl.p"}])  # fmt: skip
    _write(lake / "fl.p" / "party" / "1.parquet", [
        {"party_id": "o1", "raw_name": "TESTOWNER NOBODY", "party_kind": "person",
         "org_name_norm": None, "address_id": None}])  # fmt: skip
    resolve.run(lake, tmp_path / "fl",
                ["fl.a.or", "fl.b.or", "fl.dor.tax_warrants", "ga.a.or"], ["fl.p"],
                debtor_doc_types=["JUDGMENT_LIEN"])  # fmt: skip
    return tmp_path


def test_only_unchecked_florida_debts_are_labelled(run: Path) -> None:
    rows = duckdb.connect().execute(
        f"SELECT claim_uid, released, payoffs FROM '{run.as_posix()}/fl/claims.parquet' ORDER BY 1"
    ).fetchall()  # fmt: skip
    words = payoffs.NOT_CHECKED
    assert words == "payoffs not checked"
    assert rows == [
        ("A1", False, words),  # its clerk's satisfactions cite nothing
        ("B1", True, None),  # paid, and shown so
        ("B2", False, None),  # payoffs are loaded from 2021 on, and none is its
        ("B3", False, words),  # older than any payoff its source states
        ("G1", False, None),  # another state
        ("W1", False, None),  # the state's own list of unpaid warrants
    ]


def test_the_export_and_the_intake_sheet_show_the_label(run: Path) -> None:
    out = run / "leads.csv"
    lead_export.export("FL", out, derived=run, lake=run / "lake", log=run / "log.jsonl")
    with out.open() as f:
        got = {r["claim_uid"]: r["payoffs"] for r in csv.DictReader(f)}
    assert got == {"A1": "payoffs not checked", "B2": "", "B3": "payoffs not checked",
                   "G1": "", "W1": ""}  # fmt: skip
    con, summary = lead_export._open(run / "fl", run / "lake", [], run / "log.jsonl")
    sheet = {r["claim_uid"]: r for r in lead_export.intake_rows(con, run / "fl", summary)}
    for uid, said in (("A1", True), ("B3", True), ("B2", False), ("W1", False), ("G1", False)):
        assert ("payoffs_not_checked" in sheet[uid]["lead_flags"].split("; ")) is said
        assert ("payoffs not checked" in sheet[uid]["notes"].split("; ")) is said


def test_every_owed_list_is_a_source_of_its_states_run() -> None:
    for state, owed in payoffs.states().items():
        assert set(owed) <= set(resolve.STATES[state]["debtors"])  # type: ignore[arg-type]
        assert all(owed.values())
