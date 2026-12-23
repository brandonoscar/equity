"""Court satisfactions and renewals beside the land-record documents of the same judgment.
Offline, synthetic lake."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import court_land

ON = date(2026, 12, 15)


def _part(lake: Path, source: str, table: str, rows: list[dict[str, Any]]) -> None:
    folder = lake / source / table
    folder.mkdir(parents=True, exist_ok=True)
    src = folder / "0.json"
    src.write_text("\n".join(json.dumps(r) for r in rows))
    duckdb.connect().execute(
        f"COPY (SELECT * FROM read_json_auto('{src.as_posix()}')) "
        f"TO '{(folder / '00000.parquet').as_posix()}' (FORMAT parquet)"
    )
    src.unlink()


def _inst(uid: str, doc_type: str, on: str) -> dict[str, Any]:
    return {"instrument_uid": uid, "source_id": "zz.rec", "doc_type": doc_type,
            "doc_type_raw": doc_type, "recorded_on": on, "instrument_number": uid[-2:],
            "book": None, "page": None, "legal_desc_raw": None}  # fmt: skip


def _jlf(uid: str, judgment: str, kind: str, on: str, venue: str = "land_records",
         source: str = "zz.rec") -> dict[str, Any]:  # fmt: skip
    return {
        "row_id": f"f-{uid}-{kind}",
        "judgment_uid": judgment,
        "venue": venue,
        "filing_kind": kind,
        "filed_on": on,
        "instrument_uid": uid,
        "source_id": source,
    }


def _ic(n: str, uid: str, case: str, on: str) -> dict[str, Any]:
    return {"row_id": f"ic{n}", "instrument_uid": uid, "instrument_source_id": "zz.rec",
            "case_uid": case, "recorded_on": on}  # fmt: skip


@pytest.fixture
def lake(tmp_path: Path) -> Path:
    lake = tmp_path / "lake"
    judgments = [("j1", "k1", None), ("j2", "k2", None), ("j3", "k3", None),
                 ("j4", "k4", None), ("j5", "k5", None), ("j6", "k5", None),
                 ("j7", "k7", "zz.rec:L7")]  # fmt: skip
    _part(lake, "zz.court", "judgment", [
        {"row_id": f"jr-{j}", "judgment_uid": j, "case_uid": k, "source_id": "zz.court",
         "lien_instrument_uid": lien} for j, k, lien in judgments])  # fmt: skip
    _part(lake, "zz.court", "judgment_event", [
        {"row_id": "e1", "judgment_uid": "j1", "event": "satisfied", "event_date": "2026-03-01",
         "source_id": "zz.court"},
        {"row_id": "e2", "judgment_uid": "j2", "event": "satisfied", "event_date": "2026-04-01",
         "source_id": "zz.court"},
        {"row_id": "e4", "judgment_uid": "j4", "event": "satisfied", "event_date": "2026-04-02",
         "source_id": "zz.court"},
        {"row_id": "e5", "judgment_uid": "j1", "event": "partial_satisfaction",
         "event_date": "2026-02-01", "source_id": "zz.court"},
        {"row_id": "e7", "judgment_uid": "j7", "event": "revived", "event_date": "2026-07-01",
         "source_id": "zz.court"},
        {"row_id": "e8", "judgment_uid": "j2", "event": "renewed", "event_date": "2026-08-01",
         "source_id": "zz.court"},  # renewed in court, nothing recorded for it
    ])  # fmt: skip
    _part(lake, "zz.court", "clock_event", [
        {"row_id": "c1", "judgment_uid": "j1", "event": "renewal_granted",
         "event_date": "2026-06-01"},
        {"row_id": "c2", "judgment_uid": "j1", "event": "renewal_motion_filed",
         "event_date": "2026-05-01"},  # a motion is not a renewal
    ])  # fmt: skip
    _part(
        lake,
        "zz.rec",
        "instrument",
        [
            _inst("zz.rec:R1", "JUDGMENT_LIEN", "2025-01-10"),
            _inst("zz.rec:S1", "RELEASE", "2026-03-20"),
            _inst("zz.rec:R2", "JUDGMENT_LIEN", "2025-02-10"),
            _inst("zz.rec:S3", "RELEASE", "2026-05-05"),
            _inst("zz.rec:S5", "RELEASE", "2026-05-06"),
            _inst("zz.rec:E1", "EXTENSION", "2026-06-10"),
            _inst("zz.rec:E2", "EXTENSION", "2026-06-15"),
            _inst("zz.rec:L7", "JUDGMENT_LIEN", "2016-01-01"),
            _inst("zz.rec:E7", "EXTENSION", "2026-07-20"),
            _inst("zz.rec:E3", "EXTENSION", "2026-09-01"),
        ],
    )
    _part(
        lake,
        "zz.rec",
        "instrument_ref",
        [{"from_uid": "zz.rec:S1", "to_uid": "zz.rec:R1", "ref_type": "releases"}],
    )
    _part(
        lake,
        "zz.rec",
        "judgment_lien_filing",
        [
            _jlf("zz.rec:R1", "zz.rec:R1", "certified_copy", "2025-01-10"),
            _jlf("zz.rec:R2", "zz.rec:R2", "certified_copy", "2025-02-10"),
            _jlf("zz.rec:E2", "zz.rec:R1", "renewal", "2026-06-15"),  # cites R1 (Erie style)
            _jlf("zz.rec:L7", "zz.rec:L7", "transcript", "2016-01-01"),
            _jlf("zz.rec:E7", "zz.rec:L7", "renewal", "2026-07-20"),
        ],
    )
    _part(
        lake,
        "zz.rec",
        "instrument_case",
        [
            _ic("1", "zz.rec:R1", "k1", "2025-01-10"),
            _ic("2", "zz.rec:R2", "k2", "2025-02-10"),
            _ic("3", "zz.rec:S3", "k3", "2026-05-05"),  # a satisfaction printing the case number
            _ic("5", "zz.rec:S5", "k5", "2026-05-06"),  # a case with two judgments: not attached
            _ic("6", "zz.rec:E1", "k1", "2026-06-10"),  # a renewal printing the case number
            _ic("7", "zz.rec:E3", "k3", "2026-09-01"),  # recorded renewal, none in court
        ],
    )
    return lake


def _results(rows: list[dict[str, Any]], rule: str) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        if r["rule_id"] == rule:
            out.setdefault(r["subject_id"], []).append(json.loads(r["result"]))
    return out


def test_satisfaction_dates_of_each_side(lake: Path) -> None:
    con = duckdb.connect()
    court_land.build(con, lake)
    got = court_land.rows(con, ON)
    sat = _results(got, court_land.SATISFACTION_RULE)
    # j4: court satisfied but nothing recorded for it; j5/j6: their case has two judgments.
    assert sorted(sat) == ["j1", "j2", "j3"]
    j1 = sat["j1"][0]
    assert (j1["court_satisfied_on"], j1["land_satisfied_on"], j1["land_minus_court_days"]) == (
        "2026-03-01",
        "2026-03-20",
        19,
    )
    assert j1["land_instrument_uids"] == ["zz.rec:S1"]
    assert j1["recorded_judgment_uids"] == ["zz.rec:R1"]
    assert j1["court_source_satisfied_events"] == 3
    assert (sat["j2"][0]["court_satisfied_on"], sat["j2"][0]["land_satisfied_on"]) == (
        "2026-04-01",
        None,
    )
    assert (sat["j3"][0]["court_satisfied_on"], sat["j3"][0]["land_satisfied_on"]) == (
        None,
        "2026-05-05",
    )
    row = next(r for r in got if r["subject_id"] == "j1"
               and r["rule_id"] == court_land.SATISFACTION_RULE)  # fmt: skip
    cites = json.loads(row["citations"])
    assert {"judgment:jr-j1", "judgment_event:e1", "instrument:zz.rec:S1",
            "instrument_case:ic1"} <= set(cites)  # fmt: skip
    assert (row["subject_kind"], row["rule_version"]) == ("judgment", court_land.RULE_VERSION)


def test_renewal_pairs(lake: Path) -> None:
    con = duckdb.connect()
    court_land.build(con, lake)
    pairs = _results(court_land.rows(con, ON), court_land.RENEWAL_RULE)
    assert sorted(pairs) == ["j1", "j7"]
    j1 = sorted((p["land_instrument_uid"], p["land_link"], p["land_minus_court_days"])
                for p in pairs["j1"])  # fmt: skip
    assert j1 == [("zz.rec:E1", "instrument_case", 9),
                  ("zz.rec:E2", "judgment_lien_filing", 14)]  # fmt: skip
    assert {p["court_event"] for p in pairs["j1"]} == {"renewal_granted"}
    # j7's recorded judgment is its lien_instrument_uid; the renewal cites that.
    assert pairs["j7"] == [{"court_event": "revived", "court_on": "2026-07-01",
                            "land_instrument_uid": "zz.rec:E7", "land_on": "2026-07-20",
                            "land_minus_court_days": 19,
                            "land_link": "judgment_lien_filing"}]  # fmt: skip


def test_renewal_dates_of_each_side(lake: Path) -> None:
    con = duckdb.connect()
    court_land.build(con, lake)
    got = court_land.rows(con, ON)
    ren = _results(got, court_land.RENEWAL_DATES_RULE)
    assert sorted(ren) == ["j1", "j2", "j3", "j7"]
    j1 = ren["j1"][0]
    assert (j1["court_renewal_dates"], j1["land_renewal_dates"]) == (
        ["2026-06-01"],
        ["2026-06-10", "2026-06-15"],
    )
    assert (j1["court_renewals"], j1["land_renewals"], j1["court_events"]) == (
        1,
        2,
        ["renewal_granted"],
    )
    assert j1["land_links"] == ["instrument_case", "judgment_lien_filing"]
    assert j1["court_source_renewal_events"] == 3  # c1, e7, e8
    # j2: renewed in court, its recorded judgment R2 has no renewal recorded
    j2 = ren["j2"][0]
    assert (j2["court_renewal_dates"], j2["land_renewal_dates"], j2["land_renewals"]) == (
        ["2026-08-01"],
        [],
        0,
    )
    assert j2["recorded_judgment_uids"] == ["zz.rec:R2"]
    # j3: a recorded extension printing its case number, no court renewal loaded
    j3 = ren["j3"][0]
    assert (j3["court_renewals"], j3["land_instrument_uids"]) == (0, ["zz.rec:E3"])
    row = next(r for r in got if r["subject_id"] == "j2"
               and r["rule_id"] == court_land.RENEWAL_DATES_RULE)  # fmt: skip
    assert {"judgment:jr-j2", "judgment_event:e8"} <= set(json.loads(row["citations"]))


def test_run_writes_beside_the_court_source(lake: Path, capsys: pytest.CaptureFixture[str]) -> None:
    stale = lake / "zz.gone" / "rule_output" / court_land.FILE
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"stale")
    assert court_land.run(lake, log=lambda _: None, computed_on=ON) == {"zz.court": 10}
    assert not stale.exists()
    got = duckdb.connect().execute(
        "SELECT rule_id, count(*), min(run_id) FROM read_parquet(?) GROUP BY 1 ORDER BY 1",
        [str(lake / "zz.court" / "rule_output" / court_land.FILE)]).fetchall()  # fmt: skip
    assert got == [
        ("court_land.renewal_dates", 4, "court_land.renewal_dates@1:2026-12-15"),
        ("court_land.renewal_pair", 3, "court_land.renewal_pair@1:2026-12-15"),
        ("court_land.satisfaction_dates", 3, "court_land.satisfaction_dates@1:2026-12-15"),
    ]
    assert court_land.counts(lake) == [
        ("court_land.renewal_dates", "zz.court", 4, 4),
        ("court_land.renewal_pair", "zz.court", 3, 2),
        ("court_land.satisfaction_dates", "zz.court", 3, 3),
    ]
    assert court_land.main(["counts", "--lake", str(lake)]) == 0
    assert "court_land.satisfaction_dates\tzz.court\t3\t3" in capsys.readouterr().out
    assert court_land.main(["run", "--lake", str(lake)]) == 0


def test_an_empty_lake_writes_nothing(tmp_path: Path) -> None:
    lines: list[str] = []
    assert court_land.run(tmp_path / "lake", log=lines.append, computed_on=ON) == {}
    assert court_land.counts(tmp_path / "lake") == []
    assert lines and lines[0].startswith("no court judgment")


def test_saved_searches_read_the_states_court_land_rows(tmp_path: Path) -> None:
    """equity.rules.searches' court_land view: current court_land rows of the run's state's
    court sources (a federal us.<district>.rss source by its district's state)."""
    from equity.rules import searches

    lake = tmp_path / "lake"
    for source, extra in (("fl.x.court", ", NULL::TIMESTAMPTZ AS superseded_at"),
                          ("us.flmb.rss", ""), ("oh.y.court", "")):  # fmt: skip
        out = lake / source / "rule_output"
        out.mkdir(parents=True)
        duckdb.connect().execute(
            f"COPY (SELECT 'r-{source}' AS row_id, 'court_land.renewal_dates' AS rule_id, "
            f"'1' AS rule_version, 'j1' AS subject_id, '{{}}' AS result, '[]' AS citations"
            f"{extra}) TO '{(out / court_land.FILE).as_posix()}' (FORMAT parquet)"
        )
    fl = searches.court_land_rows(lake, "FL")
    assert [r[0] for r in fl] == ["fl.x.court", "us.flmb.rss"]
    assert len(searches.court_land_rows(lake, None)) == 3
    assert searches.court_land_rows(tmp_path / "none", "FL") == []
