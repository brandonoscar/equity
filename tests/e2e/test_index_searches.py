"""Saved searches over the search index (`over: index` in config/searches/, run by
equity.rules.searches --index), and the claim package's mortgages between two recordings of a
judgment, on the pseudonymized worlds of the e2e scenarios."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

from equity import claim_package
from equity.rules import searches
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources

SCENARIOS = Path(__file__).parent / "scenarios"


def _world(tmp: Path, name: str) -> Path:
    sc: dict[str, Any] = yaml.safe_load((SCENARIOS / f"{name}.yaml").read_text())
    write_sources(tmp / "lake", sc["sources"])
    db = tmp / "index.duckdb"
    _index(tmp / "lake", db).close()
    return db


def test_the_cli_runs_index_searches_read_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = _world(tmp_path, "saved_search_lender_sued_mortgagor")
    derived = tmp_path / "derived"
    assert searches.main(["--index", "--db", str(db), "--derived", str(derived),
                          "--search", "lender_sued_mortgagor", "--search", "open_claims",
                          "--param", "state=OH"]) == 0  # fmt: skip
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert lines == [{"search": "lender_sued_mortgagor", "rows": 1}]  # run searches skipped
    out = derived / "index" / "searches" / "lender_sued_mortgagor.parquet"
    got = (
        duckdb.connect()
        .execute("SELECT mortgage_ref, case_ref FROM read_parquet(?)", [out.as_posix()])
        .fetchall()
    )
    assert got == [("oh.testcounty.recorder:m1", "oh.testcounty.civil:c1")]


def test_index_searches_check_their_params_and_tables(tmp_path: Path) -> None:
    db = _world(tmp_path, "saved_search_lender_sued_mortgagor")
    spec = searches.load(searches.SEARCH_DIR / "upcoming_sale_with_junior.yaml")
    from equity.search_index import connect

    con = connect(db, read_only=True)
    with pytest.raises(ValueError, match="no such parameters"):
        searches.run_index_search(spec, con, tmp_path / "out", {"stat": "OH"})
    con.close()
    con = duckdb.connect()  # an empty catalog: every table missing
    got = searches.run_index_search(spec, con, tmp_path / "out", {"state": "OH"})
    assert got["skipped"].startswith("missing forced_sales")
    run = searches.load(searches.SEARCH_DIR / "open_claims.yaml")
    assert "skipped" in searches.run_index_search(run, con, tmp_path / "out")
    assert searches.run_search(spec, "OH", tmp_path)["skipped"].startswith("over the search")


def test_no_index_search_reads_every_documents_parcels_for_a_few(tmp_path: Path) -> None:
    """A subquery that lists parcels per row is run by DuckDB over the whole table first: at
    full size (68M rows) it fills the disk. The searches join a list of their own rows instead."""
    for f in sorted(searches.SEARCH_DIR.glob("*.yaml")):
        spec = searches.load(f)
        if searches.over(spec) == "index":
            assert "(SELECT list(" not in " ".join(spec["sql"].split()), f.name


def test_the_claim_package_lists_mortgages_between_recordings(tmp_path: Path) -> None:
    db = _world(tmp_path, "stack_mortgage_between_judgment_recordings")
    from equity.search_index import connect

    con = connect(db, read_only=True)
    p = claim_package.package(con, "oh.testcounty.recorder:j1")
    con.close()
    assert p is not None
    between = p["questions"]["4_what_defeats"]["mortgages_between_recordings"]
    assert [(x["parcel_uid"], x["instrument_uid"], x["after_recording"], x["before_recording"])
            for x in between] == [("39001-0001", "m1", "j1", "rn1")]  # fmt: skip
    assert "oh.testcounty.recorder:m1" in p["questions"]["5_evidence"]
    md = claim_package.markdown(p)
    assert "Mortgage `oh.testcounty.recorder:m1` 2017-06-01 on `39001-0001`" in md
    assert "no lapse period" in md
