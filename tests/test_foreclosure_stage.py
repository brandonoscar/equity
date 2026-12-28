"""Foreclosure-stage rules and the lake scan (synthetic lake, pseudonymized labels only)."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from equity import foreclosure_stage as fs


@pytest.mark.parametrize(
    ("raw", "stage"),
    [
        ("NOTICE OF DEFAULT", "default_notice"),
        ("AFFIDAVIT OF FORFEITURE", "default_notice"),
        ("SUBSTITUTION OF TRUSTEE", "default_notice"),
        ("LIS PENDENS", "lawsuit"),
        ("CIVIL FORECLOSURE", "lawsuit"),
        ("NOTICE OF TRUSTEE'S SALE", "sale_notice"),
        ("FINAL JUDGMENT OF FORECLOSURE", "sale_notice"),
        ("ORDER OF SALE", "sale_notice"),
        ("SALE POSTPONED", "postponed"),
        ("CONTINUANCE OF SALE", "postponed"),
        ("REPORT OF SALE", "sold"),
        ("CERTIFICATE OF SALE", "sold"),
        ("CERTIFICATE OF TITLE", "deed"),
        ("TRUSTEE'S DEED", "deed"),
        ("SHERIFF'S DEED", "deed"),
        ("RELEASE OF LIS PENDENS", "cancelled"),
        ("RESCISSION OF NOTICE OF DEFAULT", "cancelled"),
        # real labels found while hand-tracing new counties (GA/NC/WV)
        ("DEED - FORECLOSURE", "deed"),  # GA foreclosure deed, dash-separated
        ("FORECLOSURE DEED", "deed"),
        ("FORECLOSURE", "lawsuit"),  # bare label, NC
        ("SUBSTITUTION OF TRUS", "default_notice"),  # NC, truncated in the source
        ("TRUSTEE SALE", "sale_notice"),  # WV non-judicial sale
        ("COMMISSIONER DEED", "deed"),  # judicial-sale deed
        ("SUBSTITUE TRUSTEE", "default_notice"),  # WV, common misspelling of SUBSTITUTE
        ("SUBSTITUT OF TRUSTEE", "default_notice"),  # WV abbreviation
        ("TRUSTEE RPT OF SALE", "sold"),  # WV abbreviated report of sale
        ("RELEASE LIS PENDENS", "cancelled"),  # full release, missing "OF"
        ("PARTIAL RELEASE LIS PENDENS", "lawsuit"),  # partial: suit continues, not cancelled
        # trustee documents that are NOT foreclosures (WV has many) must stay unmatched
        ("CHURCH TRUSTEES", None),
        ("CEMETERY TRUSTEE", None),
        ("TRUSTEE", None),
        ("TRUSTEES REPORT", None),
        ("RESIGNATION OF TRUSTEE", None),
        # not foreclosure documents
        ("WARRANTY DEED", None),
        ("MORTGAGE", None),
        ("QUIT CLAIM DEED", None),
        ("TAX SALE DEED", None),  # tax sale, not mortgage foreclosure (repo's --category covers it)
        ("EXECUTORS & TRUSTEES DEED", None),  # estate deed, not a foreclosure trustee's deed
        ("ADMINISTRATORS DEED", None),
        ("", None),
    ],
)
def test_classify_doc(raw: str, stage: str | None) -> None:
    assert fs.classify_doc(raw) == stage


def test_classify_falls_back_to_doc_type() -> None:
    assert fs.classify_doc(None, "LIS_PENDENS".replace("_", " ")) == "lawsuit"
    assert fs.classify_doc(None, None) is None


def _ev(stage: str, on: str) -> fs.Event:
    return fs.Event(
        ref=f"s:{stage}", source_id="s", stage=stage, recorded_on=on, doc_type_raw=stage
    )


def test_peak_stage_picks_furthest() -> None:
    assert fs.peak_stage([_ev("lawsuit", "2021-01-01"), _ev("deed", "2022-01-01")]) == "deed"
    assert fs.peak_stage([]) == "none_found"


def test_cancellation_after_peak_wins_but_not_before() -> None:
    # a release dated after the furthest ladder document ends the matter
    after = [_ev("lawsuit", "2021-01-01"), _ev("cancelled", "2021-06-01")]
    assert fs.peak_stage(after) == "cancelled"
    # a release dated before a later ladder document does not
    before = [_ev("cancelled", "2021-01-01"), _ev("deed", "2022-01-01")]
    assert fs.peak_stage(before) == "deed"


def _write_lake(lake: Path) -> None:
    con = duckdb.connect()

    def inst(src: str, rows: list[tuple[str, str, str]]) -> None:
        d = lake / src / "instrument"
        d.mkdir(parents=True)
        con.execute(
            "CREATE OR REPLACE TABLE t (source_id VARCHAR, instrument_uid VARCHAR, "
            "doc_type_raw VARCHAR, doc_type VARCHAR, recorded_on DATE, superseded_at TIMESTAMP)"
        )
        con.executemany(
            "INSERT INTO t VALUES (?, ?, ?, NULL, ?, NULL)",
            [(src, uid, raw, on) for uid, raw, on in rows],
        )
        con.execute(f"COPY t TO '{d / 'p.parquet'}' (FORMAT parquet)")

    # zz: covered, a parcel that moves lawsuit -> deed, plus an unlinked lis pendens
    inst(
        "zz.test.recorder_index",
        [
            ("u1", "LIS PENDENS", "2021-01-01"),
            ("u2", "CERTIFICATE OF TITLE", "2022-02-01"),
            ("u3", "LIS PENDENS", "2023-03-03"),
            ("u4", "WARRANTY DEED", "2020-01-01"),  # ignored
        ],
    )
    ip = lake / "zz.test.recorder_index" / "instrument_parcel"
    ip.mkdir(parents=True)
    con.execute(
        "CREATE OR REPLACE TABLE p (source_id VARCHAR, instrument_uid VARCHAR, "
        "parcel_uid VARCHAR, superseded_at TIMESTAMP)"
    )
    con.executemany(
        "INSERT INTO p VALUES (?, ?, ?, NULL)",
        [
            ("zz.test.recorder_index", "u1", "PARCEL-A"),
            ("zz.test.recorder_index", "u2", "PARCEL-A"),
        ],
    )
    con.execute(f"COPY p TO '{ip / 'p.parquet'}' (FORMAT parquet)")

    # qb: covered but no foreclosure document
    inst("qb.test.recorder_index", [("w1", "WARRANTY DEED", "2020-01-01")])
    # qa: a parcels-only state, no instrument table -> not covered
    (lake / "qa.test.parcels" / "parcel").mkdir(parents=True)
    con.execute("CREATE OR REPLACE TABLE pc (source_id VARCHAR, parcel_uid VARCHAR)")
    con.execute("INSERT INTO pc VALUES ('qa.test.parcels', 'X')")
    con.execute(
        f"COPY pc TO '{lake / 'qa.test.parcels' / 'parcel' / 'p.parquet'}' (FORMAT parquet)"
    )


def test_covered_states(tmp_path: Path) -> None:
    _write_lake(tmp_path)
    assert fs.covered_states(tmp_path) == {"zz", "qb"}  # qa has no instrument table


def test_scan_and_by_parcel(tmp_path: Path) -> None:
    _write_lake(tmp_path)
    events = fs.scan_events(tmp_path, "zz")
    assert len(events) == 3  # the warranty deed is not a foreclosure document
    parcels = fs.by_parcel(events)
    assert len(parcels) == 1  # only u1,u2 carry a parcel id; u3 is unlinked
    assert parcels[0].parcel_uid == "PARCEL-A"
    assert parcels[0].stage == "deed"  # lawsuit -> certificate of title


def test_state_summary_covered_none_and_not_covered(tmp_path: Path) -> None:
    _write_lake(tmp_path)
    covered = fs.state_summary(tmp_path, "zz")
    assert covered["status"] == "covered"
    assert covered["by_stage"] == {"deed": 1, "lawsuit": 2}
    assert fs.state_summary(tmp_path, "qb")["status"] == "none_found"
    assert fs.state_summary(tmp_path, "tx")["status"] == "not_covered"


def test_run_traces_and_separates_empty_kinds(tmp_path: Path) -> None:
    _write_lake(tmp_path)
    result = fs.run(tmp_path, states=["zz", "qb", "tx"], limit=10)
    statuses = {s["state"]: s["status"] for s in result["states"]}  # type: ignore[index]
    assert statuses == {"zz": "covered", "qb": "none_found", "tx": "not_covered"}
    assert result["trace_count"] == 3
    # furthest stage first
    assert result["trace"][0]["stage"] == "deed"  # type: ignore[index]
