"""Open court judgments read "unpaid" only where their source records payments
(config/payment_records.yaml, equity.matching.payoffs). Made-up data only."""

from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path

import duckdb
import pytest
import yaml

from equity import debt_status, lead_export
from equity.matching import payoffs, resolve
from equity.quality import endings
from tests.test_entities import _write

NEVER = "pa.testb.civil_judgments"  # a Butler-like court: never prints an ending
FROM_2016 = "pa.testd.civil_judgments"  # a Dauphin-like court: records payments from 2016
UNMEASURED = "pa.testu.civil_judgments"  # not in the measure
FUTURE = (dt.datetime.now(dt.UTC).date() + dt.timedelta(days=400)).isoformat()


def _court(lake: Path, source: str, judgments: list[tuple[str, str | None]],
           events: list[dict[str, object]] | None = None) -> None:  # fmt: skip
    c = lake / source
    _write(c / "party" / "0.parquet", [
        {"party_id": f"{source}:{u}", "raw_name": f"TESTOWNER {u}", "party_kind": "person",
         "org_name_norm": None, "address_id": None} for u, _ in judgments])  # fmt: skip
    _write(c / "case_party" / "0.parquet", [
        {"case_uid": f"c-{u}", "party_id": f"{source}:{u}", "role": "debtor"}
        for u, _ in judgments])  # fmt: skip
    _write(c / "judgment" / "0.parquet", [
        {"judgment_uid": u, "case_uid": f"c-{u}", "source_id": source, "entered_on": on,
         "principal": 5000.0, "jurisdiction": "42019", "judgment_type": "money"}
        for u, on in judgments])  # fmt: skip
    if events:
        _write(c / "judgment_event" / "0.parquet", events)


@pytest.fixture
def run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    lake = tmp_path / "lake"
    _court(lake, NEVER, [("B1", "2020-05-01"), ("B2", "2010-05-01"), ("B3", None)])
    _court(lake, FROM_2016, [
        ("D1", "2018-03-01"),  # covered: unpaid
        ("D2", "2010-03-01"),  # before the court recorded payments
        ("D3", None),  # no date
        ("D4", FUTURE),  # typed after today
        ("D5", "2019-01-01"),  # satisfied
        ("D6", "2019-02-01"),  # partly paid, in a covered year
        ("D7", "2011-02-01"),  # partly paid, before the court recorded payments
    ], [
        {"judgment_uid": "D5", "event": "satisfied", "event_date": "2020-01-01"},
        {"judgment_uid": "D6", "event": "partial_satisfaction", "event_date": "2020-01-01"},
        {"judgment_uid": "D7", "event": "partial_satisfaction", "event_date": "2018-01-01"},
    ])  # fmt: skip
    _court(lake, UNMEASURED, [("U1", "2010-01-01")])
    _court(
        lake,
        "pa.testv.civil_judgments",
        [("V1", "2012-01-01")],
        [{"judgment_uid": "V1", "event": "partial_satisfaction", "event_date": "2018-01-01"}],
    )
    _write(lake / "pa.p" / "parcel" / "1.parquet",
           [{"parcel_uid": "42019-1", "source_id": "pa.p"}])  # fmt: skip
    _write(lake / "pa.p" / "owner_snapshot" / "1.parquet",
           [{"parcel_uid": "42019-1", "party_id": "o1", "source_id": "pa.p"}])  # fmt: skip
    _write(lake / "pa.p" / "party" / "1.parquet", [
        {"party_id": "o1", "raw_name": "TESTOWNER NOBODY", "party_kind": "person",
         "org_name_norm": None, "address_id": None}])  # fmt: skip
    measure = {NEVER: None, FROM_2016: 2016}
    monkeypatch.setattr(payoffs, "records_since", lambda config_dir=None: measure,
                        raising=False)  # fmt: skip
    courts = [NEVER, FROM_2016, UNMEASURED, "pa.testv.civil_judgments"]
    resolve.run(lake, tmp_path / "pa", [], ["pa.p"], court_sources=courts)
    return tmp_path


def _payoffs(run: Path) -> dict[str, tuple[bool, str | None]]:
    rows = duckdb.connect().execute(
        f"SELECT claim_uid, released, payoffs FROM '{(run / 'pa').as_posix()}/claims.parquet'"
    ).fetchall()  # fmt: skip
    return {str(u): (bool(r), p) for u, r, p in rows}


def test_court_judgments_read_unpaid_only_where_the_court_records_payments(run: Path) -> None:
    not_checked, partly = payoffs.NOT_CHECKED, debt_status.PARTLY_PAID
    assert _payoffs(run) == {
        "B1": (False, not_checked),  # the court never prints an ending
        "B2": (False, not_checked),
        "B3": (False, not_checked),
        "D1": (False, None),  # entered after the court recorded payments: may read unpaid
        "D2": (False, not_checked),  # entered before
        "D3": (False, not_checked),  # no date
        "D4": (False, not_checked),  # dated after today
        "D5": (True, None),  # satisfied, shown so
        "D6": (False, partly),
        "D7": (False, partly),  # a partial payment beats "not checked": it says more
        "U1": (False, None),  # not measured: unchanged (a known gap)
        "V1": (False, partly),  # partly paid, measured or not
    }


def test_a_butler_like_export_row_never_reads_unpaid(run: Path) -> None:
    out = run / "leads.csv"
    lead_export.export("PA", out, derived=run, lake=run / "lake", log=run / "log.jsonl")
    with out.open() as f:
        rows = {r["claim_uid"]: r for r in csv.DictReader(f)}
    for uid in ("B1", "B2", "B3"):
        assert rows[uid]["payoffs"] == "payoffs not checked"
        assert "unpaid" not in rows[uid]["payoffs"]
    assert rows["D6"]["payoffs"] == rows["V1"]["payoffs"] == "partly paid, balance not checked"
    assert rows["D1"]["payoffs"] == ""
    con, summary = lead_export._open(run / "pa", run / "lake", [], run / "log.jsonl")
    sheet = {r["claim_uid"]: r for r in lead_export.intake_rows(con, run / "pa", summary)}
    for uid, words in (("B1", "payoffs not checked"), ("D2", "payoffs not checked"),
                       ("D6", "partly paid, balance not checked")):  # fmt: skip
        assert words in sheet[uid]["notes"].split("; ")
        assert "payoffs_not_checked" in sheet[uid]["lead_flags"].split("; ")
    assert "payoffs_not_checked" not in sheet["D1"]["lead_flags"].split("; ")


def test_the_committed_measure_is_what_endings_since_writes(tmp_path: Path) -> None:
    years = {"2014": endings.Year(judgments=200, ended=40, ended_in=30),
             "2015": endings.Year(judgments=200, ended=2, ended_in=1),
             "2016": endings.Year(judgments=200, ended=40, ended_in=30),
             "2017": endings.Year(judgments=200, ended=40, ended_in=30),
             "2018": endings.Year(judgments=200, ended=40, ended_in=30)}  # fmt: skip
    measured = [
        endings.SourceEndings("zz.a", years),
        endings.SourceEndings("zz.b", {"2018": endings.Year(judgments=500)}),
    ]
    out = tmp_path / payoffs.RECORDS
    endings.write_since(endings.since_table(measured, dt.date(2020, 6, 1)), out)
    assert payoffs.records_since(tmp_path) == {"zz.a": 2016, "zz.b": None}
    assert payoffs.records_since(tmp_path / "none") == {}


def test_the_pilot_courts_are_measured() -> None:
    since = payoffs.records_since()
    assert since["pa.butler.civil_judgments"] is None
    assert since["pa.dauphin.civil_judgments"] == 2016
    assert since["ny.westchester.civil_judgments"] == 2017
    raw = yaml.safe_load((Path(__file__).parents[1] / "config" / payoffs.RECORDS).read_text())
    courts = {s for c in resolve.STATES.values() for s in c.get("courts", [])}
    assert set(raw["sources"]) <= courts
    for d in raw["sources"].values():  # counts only
        assert set(d) == {"since_year", "label", "judgments", "ended", "entry_years"}
