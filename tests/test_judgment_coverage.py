"""docs/judgment_coverage.md generator, against a tiny synthetic lake. Offline."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pytest

from equity import judgment_coverage as jc

NAME = "TESTOWNER ZELDA QUUX"  # a party name in the lake: must never reach the report
KINDS = {
    "fl.test.civil": "court_judgment",
    "us.fjc.idb.civil_judgments": "court_judgment",
    "ny.test.warrants": "tax_warrant",
    "ny.test.or": "recorded_judgment_or_lien",
    "tx.test.unbuilt": "administrative_judgment",
    "fl.test.taxes": "tax_delinquency",  # not a judgment kind: left out
    "ny.test.deeds": "recorded_judgment_or_lien",  # loaded, but no judgment in it
}
CLASSES = {"court_judgment": "court_judgment", "recorded_judgment_or_lien": "recorded_lien",
           "administrative_judgment": "administrative_finding",
           "tax_warrant": "tax_warrant"}  # fmt: skip
AT = "TIMESTAMPTZ '2026-11-20 00:00:00+00'"


def _table(con: duckdb.DuckDBPyConnection, lake: Path, src: str, table: str, sql: str) -> None:
    out = lake / src / table
    out.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY ({sql}) TO '{(out / '00000.parquet').as_posix()}' (FORMAT parquet)")


def synthetic_lake(tmp_path: Path) -> Path:
    lake = tmp_path / "lake"
    con = duckdb.connect()
    live = f"{AT} AS retrieved_at, NULL::TIMESTAMPTZ AS superseded_at"
    # A county civil court: two judgments (one satisfied, one renewed) and a superseded version.
    _table(con, lake, "fl.test.civil", "judgment", f"""
        SELECT * FROM (VALUES
          ('j1', 'c1', DATE '2003-05-01', 1200.00, '12057'),
          ('j2', 'c2', DATE '2019-02-03', NULL, '12057')
        ) t(judgment_uid, case_uid, entered_on, principal, jurisdiction), (SELECT {live})
        UNION ALL SELECT 'j2', 'c2', DATE '1999-01-01', 5, '12057', {AT}, {AT}""")  # fmt: skip
    _table(
        con,
        lake,
        "fl.test.civil",
        "court_case",
        f"""
        SELECT * FROM (VALUES ('c1', 'fl.13th.civil'), ('c2', 'fl.13th.civil'))
        t(case_uid, court_id), (SELECT {live})""",
    )
    _table(con, lake, "fl.test.civil", "judgment_event", f"""
        SELECT * FROM (VALUES ('j1', 'satisfied', DATE '2005-01-01'),
                              ('j2', 'renewed', DATE '2024-01-01'))
        t(judgment_uid, event, event_date), (SELECT {live})""")  # fmt: skip
    _table(con, lake, "fl.test.civil", "case_party",
           f"SELECT 'c1' AS case_uid, '{NAME}' AS name_raw")  # fmt: skip
    (lake / "fl.test.civil" / "_counts.json").write_text('{"judgment": 2}')
    (lake / "fl.test.civil" / "_refreshed.json").write_text('{"at": "2026-11-25T03:00:00+00:00"}')
    # Federal: a district court judgment in the same county.
    _table(con, lake, "us.fjc.idb.civil_judgments", "judgment", f"""
        SELECT * FROM (VALUES
          ('f1', 'fc1', DATE '1988-07-07', 50000.00, '12057'),
          ('f2', 'fc2', DATE '1999-09-09', 10.00, '36061'),  -- a NY party, a Florida court
          ('f3', 'fc1', DATE '2027-01-01', 10.00, '12057')   -- after retrieval: left out
        ) t(judgment_uid, case_uid, entered_on, principal, jurisdiction),
        (SELECT {live})""")  # fmt: skip
    _table(con, lake, "us.fjc.idb.civil_judgments", "court_case", f"""
        SELECT * FROM (VALUES ('fc1', 'us.flmd'), ('fc2', 'us.flsd')) t(case_uid, court_id),
        (SELECT {live})""")  # fmt: skip
    _table(con, lake, "ny.test.deeds", "instrument", f"""
        SELECT 'd1' AS instrument_uid, 'DEED' AS doc_type, 'DEED' AS doc_type_raw,
               DATE '2001-01-01' AS recorded_on, 1.00 AS principal_amount,
               '36061' AS jurisdiction, {live}""")  # fmt: skip
    # A statewide warrant list: one county row, one statewide row released by a RELEASE.
    _table(
        con,
        lake,
        "ny.test.warrants",
        "instrument",
        f"""
        SELECT * FROM (VALUES
          ('w1', 'TAX_LIEN_STATE', 'warrant', DATE '2010-03-03', 900.00, '36001'),
          ('w2', 'TAX_LIEN_STATE', 'warrant', DATE '2015-04-04', 100.00, '36'),
          ('w2s', 'RELEASE', 'warrant satisfied', DATE '2016-01-01', NULL, '36')
        ) t(instrument_uid, doc_type, doc_type_raw, recorded_on, principal_amount,
            jurisdiction), (SELECT {live})""",
    )
    _table(
        con,
        lake,
        "ny.test.warrants",
        "instrument_ref",
        f"SELECT 'w2s' AS from_uid, 'w2' AS to_uid, 'releases' AS ref_type, {live}",
    )
    # A mixed recorder index: only the judgment lien counts; a deed does not; one renewal.
    _table(
        con,
        lake,
        "ny.test.or",
        "instrument",
        f"""
        SELECT * FROM (VALUES
          ('o1', 'DEED', 'DEED', DATE '1990-01-01', 1.00, '36061'),
          ('o2', 'JUDGMENT_LIEN', 'JUDGMENT', DATE '2001-01-01', NULL, '36061'),
          ('o3', 'OTHER', 'JUDGMENT RENEWAL', DATE '2011-01-01', NULL, '36061')
        ) t(instrument_uid, doc_type, doc_type_raw, recorded_on, principal_amount,
            jurisdiction), (SELECT {live})""",
    )
    con.close()
    return lake


def config_dir(tmp_path: Path) -> Path:
    cfg = tmp_path / "config"
    (cfg / "courts_state").mkdir(parents=True)
    (cfg / "liens").mkdir()
    (cfg / "courts_state" / "fl.test.civil.yaml").write_text("source_id: fl.test.civil\n"
                                                             "first_year: 2001\n")  # fmt: skip
    (cfg / "liens" / "w.yaml").write_text("source_id: ny.test.warrants\nlisted_on: listed_on\n")
    return cfg


def build(tmp_path: Path) -> tuple[jc.Report, list[str]]:
    sources = jc.judgment_sources(KINDS)
    return jc.build(synthetic_lake(tmp_path), sources, KINDS, CLASSES,
                    config_dir=config_dir(tmp_path)), sources  # fmt: skip


def test_sources_are_the_judgment_kinds_plus_federal_courts() -> None:
    want = ["fl.test.civil", "ny.test.deeds", "ny.test.or", "ny.test.warrants",
            "tx.test.unbuilt", "us.fjc.idb.civil_judgments"]  # fmt: skip
    assert jc.judgment_sources(KINDS) == want
    assert "us.epa.echo.judicial_cases" in jc.judgment_sources({"us.epa.echo.judicial_cases": "x"})


def test_cells_count_judgments_amounts_satisfactions_and_history(tmp_path: Path) -> None:
    report, _ = build(tmp_path)
    cells = {(c.source_id, c.county_fips): c for c in report.cells}
    civil = cells[("fl.test.civil", "12057")]
    assert (civil.court, civil.judgments, civil.with_amount, civil.satisfied, civil.renewals) == (
        "fl.13th.civil", 2, 1, 1, 1)  # fmt: skip
    assert (civil.earliest, civil.latest) == (date(2003, 5, 1), date(2019, 2, 3))
    assert civil.refreshed == date(2026, 11, 25)  # from _refreshed.json
    assert (civil.history, civil.complete, civil.legal_form) == (
        "from 2001",
        True,
        "court_judgment",
    )
    statewide = cells[("ny.test.warrants", "36000")]
    assert (statewide.judgments, statewide.satisfied, statewide.satisfied_from) == (
        1, 1, date(2016, 1, 1))  # fmt: skip
    assert statewide.history == "current list" and not statewide.complete
    assert statewide.refreshed == date(2026, 11, 20)  # no refresh file: last retrieval
    recorder = cells[("ny.test.or", "36061")]
    assert (recorder.judgments, recorder.renewals, recorder.history) == (1, 1, "start not stated")
    fed = cells[("us.fjc.idb.civil_judgments", "12057")]
    assert (fed.court, fed.judgments, fed.state) == ("us.flmd", 1, "FL")  # 2027 one left out
    assert cells[("us.fjc.idb.civil_judgments", "36061")].state == "FL"  # the district's state
    assert report.future == {"us.fjc.idb.civil_judgments": 1}
    assert report.no_judgments == {"ny.test.deeds": "DEED (DEED)"}
    assert jc.district_state("us.flsd") == "FL" and jc.district_state("us.gud") == "GU"
    assert jc.district_state("us.district") is None and jc.district_state("fl.x") is None
    assert report.missing == ["tx.test.unbuilt"]


def test_report_tables_and_no_names(tmp_path: Path) -> None:
    report, sources = build(tmp_path)
    text = jc.render(report, sources)
    assert text.startswith("# Judgment coverage")
    assert "| FL | 1 | 2 | 2003 | 2 |" in text
    assert "| NY | 2 | 3 | 2001 | 0 |" in text
    no_source = text.split("## States with no state or local judgment source (49)")[1]
    assert "AK, AL, AR" in no_source.split("##")[0]
    assert "| us.fjc.idb.civil_judgments | us.flmd | FL | 1 | 1988-07-07 |" in text
    assert "| us.fjc.idb.civil_judgments | us.flsd | FL | 1 | 1999-09-09 |" in text
    assert "- ny.test.deeds: DEED (DEED)" in text
    assert "- us.fjc.idb.civil_judgments: 1" in text
    assert "| NY | statewide | 36000 | ny.test.warrants |" in text
    assert "| FL | Hillsborough County | 12057 | fl.test.civil | fl.13th.civil |" in text
    assert "- tx.test.unbuilt" in text
    assert NAME not in text and "ZELDA" not in text


def test_record_coverage_rows_load_and_rerun_unchanged(tmp_path: Path) -> None:
    report, _ = build(tmp_path)
    at = datetime(2026, 12, 1, tzinfo=UTC)
    rows = jc.coverage_rows(report, at)
    by_key = {(r["source_id"], r["county_fips"], r["record_class"]): r for r in rows}
    assert by_key[("fl.test.civil", "12057", "judgment")]["complete"] is True
    assert by_key[("fl.test.civil", "12057", "satisfaction")]["covered_from"] == date(2005, 1, 1)
    assert by_key[("fl.test.civil", "12057", "satisfaction")]["complete"] is False
    assert ("fl.test.civil", "12057", "judgment_renewal") in by_key
    assert ("ny.test.or", "36061", "judgment_renewal") in by_key
    assert ("ny.test.warrants", "36001", "satisfaction") not in by_key  # none published there
    db, pq = tmp_path / "cov.duckdb", tmp_path / "out" / "record_coverage.parquet"
    assert jc.write_coverage(rows, db, pq, at) == len(rows)
    assert jc.write_coverage(jc.coverage_rows(report, at), db, pq, at) == len(rows)
    con = duckdb.connect(str(db))
    total = con.execute("SELECT count(*) FROM record_coverage").fetchone()
    con.close()
    assert total == (len(rows),)  # same facts again: nothing superseded or added
    assert duckdb.sql(f"SELECT count(*) FROM '{pq.as_posix()}'").fetchall() == [(len(rows),)]


def test_main_offline_writes_report_and_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lake = synthetic_lake(tmp_path)
    monkeypatch.setattr(jc, "load_kinds", lambda: (KINDS, CLASSES))
    out = tmp_path / "report.md"
    db, pq = str(tmp_path / "c.duckdb"), str(tmp_path / "c.parquet")
    args = ["--offline", "--lake", str(lake), "--report", str(out), "--db", db, "--parquet", pq]
    assert jc.main(args) == 0
    assert out.read_text(encoding="utf-8").startswith("# Judgment coverage")
    assert "1 sources missing" in capsys.readouterr().out


def test_fetch_pulls_only_judgment_tables_and_the_state_bundle(tmp_path: Path) -> None:
    from tests.test_lake_sync import FakeBucket, make_store

    bucket = FakeBucket()
    bucket.objects = {
        "fl.test.civil/_state.json": json.dumps({"_counts.json": "{}"}).encode(),
        "fl.test.civil/judgment/00000.parquet": b"J",
        "fl.test.civil/instrument/00000.parquet": b"I",  # not needed beside judgments
        "fl.test.civil/case_party/00000.parquet": b"P",  # names: never fetched
        "ny.test.or/instrument/00000.parquet": b"I",
    }
    states = jc.fetch(make_store(bucket), tmp_path, ["fl.test.civil", "ny.test.or", "x.none"])
    assert states == {"fl.test.civil": {"_counts.json": "{}"}}
    got = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*.parquet"))
    assert got == ["fl.test.civil/judgment/00000.parquet", "ny.test.or/instrument/00000.parquet"]


def test_the_page_builds_from_todays_config_and_is_not_committed(tmp_path: Path) -> None:
    """The page is built from storage, never read from git: a committed copy put every branch
    that adds a judgment source in conflict with the next one."""
    from tests.test_lake_sync import FakeBucket, make_store

    kinds, _ = jc.load_kinds()
    sources = jc.judgment_sources(kinds)
    bucket = FakeBucket()
    bucket.objects = {f"{sources[0]}/_counts.json": b'{"judgment": 3}'}
    counts = jc.fetch_counts(make_store(bucket), sources)
    endings, detail = jc.keep_measured(jc.MEASURED)
    page = jc.render_counts(counts, kinds, date(2026, 12, 30), endings, detail)
    listed = page.split("## Every judgment source\n\n")[1].strip()
    assert listed == ", ".join(sources)
    assert page.count(jc.ENDINGS) == 1
    text = jc.MEASURED.read_text(encoding="utf-8")
    assert "## By state" not in text and "## Every judgment source" not in text
    assert jc.unpack(jc.pack(detail)) == detail
    assert "### State and local sources by county" in page

    names = "docs/judgment_coverage.md"
    tracked = subprocess.run(["git", "ls-files", "--", names], cwd=jc.ROOT,  # noqa: S603, S607
                             capture_output=True, text=True, check=True).stdout  # fmt: skip
    assert tracked == "", "git rm --cached it; equity.judgment_coverage --counts-only writes it"
    assert f"/{names}" in (jc.ROOT / ".gitignore").read_text().split()
    assert "TESTOWNER" not in jc.MEASURED.read_text(encoding="utf-8")


def test_measured_sections_are_kept_until_measured_again(tmp_path: Path) -> None:
    kept = tmp_path / "measured.md"
    assert jc.keep_measured(kept) == ("", "")
    assert not kept.exists()
    e1, e2 = f"{jc.ENDINGS} (1 source)\n\n| a |", f"{jc.ENDINGS} (2 sources)\n\n| b |"
    d1 = f"{jc.DETAIL}2026-12-09\n\n### Federal courts by district\n\n| x |"
    assert jc.keep_measured(kept, endings=e1 + "\n") == (e1, "")
    assert jc.keep_measured(kept, detail=d1) == (e1, d1)
    assert jc.keep_measured(kept, endings=e2) == (e2, d1)
    before = kept.read_text(encoding="utf-8")
    assert before.startswith("# Judgment coverage: measured sections\n")
    assert jc.keep_measured(kept) == (e2, d1)
    assert kept.read_text(encoding="utf-8") == before
    assert jc.keep_measured(kept, endings=e1, save=False) == (e1, d1)
    assert kept.read_text(encoding="utf-8") == before


def test_an_endings_file_is_one_section(tmp_path: Path) -> None:
    file = tmp_path / "e.md"
    file.write_text(f"\ufeff\n{jc.ENDINGS} (1 source)\n\n| a |\n", encoding="utf-8")
    assert jc.read_endings(file) == f"{jc.ENDINGS} (1 source)\n\n| a |"
    for bad in ("", "| no heading |", f"{jc.ENDINGS}\n\n{jc.DETAIL}2026-12-09"):
        file.write_text(bad, encoding="utf-8")
        with pytest.raises(ValueError, match="Endings measured"):
            jc.read_endings(file)


def test_a_full_run_keeps_what_it_measured_and_an_empty_one_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lake = synthetic_lake(tmp_path)
    monkeypatch.setattr(jc, "load_kinds", lambda: (KINDS, CLASSES))
    monkeypatch.setattr(jc, "fetch", lambda *a: {})
    kept = tmp_path / "measured.txt"
    endings = f"{jc.ENDINGS} (1 source)\n\n| a | b |"
    jc.keep_measured(kept, endings=endings)
    args = ["--report", str(tmp_path / "r.md"), "--db", str(tmp_path / "c.duckdb"),
            "--parquet", str(tmp_path / "c.parquet")]  # fmt: skip
    assert jc.main([*args, "--lake", str(tmp_path / "none"), "--measured", str(kept)]) == 1
    assert jc.keep_measured(kept) == (endings, "")
    assert jc.main([*args, "--lake", str(lake)]) == 0  # another --report: a trial
    assert jc.keep_measured(kept) == (endings, "")
    assert jc.main([*args, "--lake", str(lake), "--measured", str(kept)]) == 0
    now, detail = jc.keep_measured(kept)
    assert now == endings
    assert "### State and local sources by county" in detail
    capsys.readouterr()


def test_counts_only_page_from_row_counts(tmp_path: Path) -> None:
    """--counts-only: the by-state table and the states with no source come from each
    source's _counts.json alone; the older run's per-county detail is kept under its date."""
    from tests.test_lake_sync import FakeBucket, make_store

    bucket = FakeBucket()
    bucket.objects = {
        "pa.test.civil_judgments/_counts.json": json.dumps(
            {"judgment": 10, "judgment_event": 4, "court_case": 10}).encode(),
        "pa.test.civil_judgments/judgment/00000.parquet": b"J",
        "ny.test.recorder_index/_counts.json": json.dumps({"instrument": 500}).encode(),
        "us.fjc.idb.civil_judgments/_counts.json": json.dumps({"judgment": 7}).encode(),
    }  # fmt: skip
    srcs = ["ny.test.recorder_index", "pa.test.civil_judgments", "tx.none.judgments",
            "us.fjc.idb.civil_judgments"]  # fmt: skip
    counts = jc.fetch_counts(make_store(bucket), srcs)
    assert counts["tx.none.judgments"] is None and counts["pa.test.civil_judgments"] == {
        "judgment": 10, "judgment_event": 4, "court_case": 10}  # fmt: skip
    old = ("# Judgment coverage\n\nfrom the lake (latest refresh 2026-12-09).\n\n## By state\n\n"
           "## Federal courts by district\n\n| x |\n\n## State and local sources by county\n\n"
           "| y |\n\n## Judgment sources with nothing in the lake\n\n- z\n\n"
           "## Every judgment source\n\nz\n")  # fmt: skip
    page = jc.render_counts(counts, {}, date(2026, 12, 28), "## Endings\n\n| e |",
                            jc.older_detail(old))  # fmt: skip
    assert "| PA | 1 | 10 | 4 | 0 | 0 | 0 |" in page
    assert "| NY | 0 | 0 | 0 | 0 | 1 | 500 |" in page
    states = page.split("## States with no state or local judgment source loaded (")[1]
    from equity.coverage import STATES

    assert states.startswith(f"{len(STATES) - 2})") and "TX" in states.split("##")[0]
    assert "PA" not in states.split("##")[0].split("\n\n", 2)[2]
    assert "## Judgment sources with nothing in the lake (1)\n" in page
    assert "# Detail from the full run of 2026-12-09" in page
    assert "### Federal courts by district" in page and "### State and local" in page
    assert page.count("## Every judgment source\n") == 1
    assert page.split("## Every judgment source\n\n")[1].strip() == ", ".join(sorted(srcs))
