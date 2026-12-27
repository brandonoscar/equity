"""Alaska Court System 'General Civil Cases Filed' report: the text-layer PDF read by column
(runs split inside a word, wrapped case types and party names), skipped case types dropped
before storage, court_case + case_party rows with the config's roles, the scrubbed fixture,
and the daily append poll (no debt kind, no match run: these are filings)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

import duckdb
import pytest
import yaml

from equity import refresh
from equity.adapters.ak.courts_civil_filed import (
    SOURCE_ID,
    URL,
    AlaskaGeneralCivilFiled,
    kept,
    load_config,
    parse_report,
    us_date,
)
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.registry import REGISTRY, by_source_id
from equity.config import CONFIG_DIR
from equity.matching.resolve import STATES, debt_kinds

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract
from .test_sale_listings import _client, _pdf

CASE, PTYPE, NAME, FILED = 30.9, 178.7, 246.0, 510.0
REPORT = _pdf([
    [(250, 769, "Alaska Court System")],
    [(234, 755, "General Civil Cases Filed")],
    [(224, 740, "Cases Filed:  12/3/2026 to 12/9/2026")],
    [(252, 729, "Data updated 12/10/2026 at 6:01 am")],
    [(18, 713, "Anchorage")],
    [(CASE, 692, "Case Number"), (PTYPE, 692, "Party "), (PTYPE, 692, "Type"),
     (NAME, 692, "Party Name"), (FILED, 692, "File Date")],
    [(CASE, 680, "3AN-26-00001CI"), (PTYPE, 680, "Plainti"), (PTYPE, 680, "ff"),
     (NAME, 680, "TESTOWNER BANK NA"), (FILED, 680, "12/03/2026")],
    [(CASE, 669, "Debt Collection"), (PTYPE, 669, "Defendant"), (NAME, 669, "TESTOWNER, "),
     (NAME, 669, "ANN")],
    [(PTYPE, 658, "Defendant"), (NAME, 658, "TESTOWNER ZED LLC")],
    [(CASE, 640, "3AN-26-00002CI"), (PTYPE, 640, "Plaintiff"), (NAME, 640, "TESTOWNER, BOB"),
     (FILED, 640, "12/04/2026")],
    [(CASE, 629, "Claim against Owner of Real "), (PTYPE, 629, "Defendant"),
     (NAME, 629, "TESTOWNER PROPERTY MANAGEMENT AND")],
    [(CASE, 618, "Property for Personal Injury"), (NAME, 618, "LEASING LLC")],
    [(CASE, 600, "3AN-26-00003PR"), (PTYPE, 600, "Applicant"), (NAME, 600, "TESTOWNER, DEE"),
     (FILED, 600, "12/05/2026")],
    [(CASE, 589, "Post-Conviction Relief (after "), (PTYPE, 589, "Respondent"),
     (NAME, 589, "State of Alaska")],
    [(CASE, 578, "felony or misdemeanor")],
    [(18, 560, "Fairbanks")],
    [(CASE, 548, "4FA-26-00004CI"), (PTYPE, 548, "Petitioner"), (NAME, 548, "TESTOWNER, EVE"),
     (FILED, 548, "12/11/2026")],
    [(CASE, 537, "Foreclosure"), (PTYPE, 537, "Respondent"), (NAME, 537, "TESTOWNER, FAY")],
    [(PTYPE, 526, "Appellee"), (NAME, 526, "TESTOWNER, GUS")],
    [(PTYPE, 515, "Respondent"), (NAME, 515, "TESTOWNER, FAY")],
    [(PTYPE, 504, "Defendant"), (NAME, 504, "")],
    [(30, 480, "NOTE: Forcible Entry and Detainer cases and Change of Name cases are reported "
               "separately.")],
    [(270, 460, "End of report")],
])  # fmt: skip


def _fetched(content: bytes) -> Fetched:
    return Fetched(SOURCE_ID, URL, datetime(2026, 12, 10, 6, 30, tzinfo=UTC), 200, content,
                   "application/json")  # fmt: skip


def test_us_date() -> None:
    assert us_date("12/03/2026") == date(2026, 12, 3)
    assert us_date("2/9/2026") == date(2026, 2, 9)
    assert us_date("13/40/2026") is None and us_date("") is None and us_date(None) is None


def test_parse_report_reads_locations_cases_and_parties() -> None:
    report = parse_report(REPORT)
    assert (report["from"], report["to"], report["updated"]) == (
        "12/3/2026",
        "12/9/2026",
        "12/10/2026 6:01 am",
    )
    cases = report["cases"]
    assert [(c["location"], c["case_number"], c["case_type"], c["filed"]) for c in cases] == [
        ("Anchorage", "3AN-26-00001CI", "Debt Collection", "12/03/2026"),
        ("Anchorage", "3AN-26-00002CI",
         "Claim against Owner of Real Property for Personal Injury", "12/04/2026"),
        ("Anchorage", "3AN-26-00003PR",
         "Post-Conviction Relief (after felony or misdemeanor", "12/05/2026"),
        ("Fairbanks", "4FA-26-00004CI", "Foreclosure", "12/11/2026"),
    ]  # fmt: skip
    assert cases[0]["parties"] == [
        {"type": "Plaintiff", "name": "TESTOWNER BANK NA"},  # 'Plainti' + 'ff': one word
        {"type": "Defendant", "name": "TESTOWNER, ANN"},
        {"type": "Defendant", "name": "TESTOWNER ZED LLC"}]  # fmt: skip
    assert cases[1]["parties"][1] == {
        "type": "Defendant",
        "name": "TESTOWNER PROPERTY MANAGEMENT AND LEASING LLC",
    }
    # a party type with no name is dropped; the note and the end line are not rows
    assert [p["type"] for p in cases[3]["parties"]] == [
        "Petitioner",
        "Respondent",
        "Appellee",
        "Respondent",
    ]


def test_skipped_case_types_are_dropped_by_prefix_in_any_case() -> None:
    cases = parse_report(REPORT)["cases"]
    assert load_config().skip_case_types == (
        "Juror Order to Show Cause", "Post-Conviction Relief", "Writ of Habeas Corpus",
        "Vehicle Impoundment/Forfeiture")  # fmt: skip
    assert [c["case_number"] for c in kept(cases, load_config().skip_case_types)] == [
        "3AN-26-00001CI",
        "3AN-26-00002CI",
        "4FA-26-00004CI",
    ]
    assert [c["case_number"] for c in kept(cases, ("debt collection", "FORECLOSURE"))] == [
        "3AN-26-00002CI",
        "3AN-26-00003PR",
    ]
    assert kept([{"case_number": "1", "case_type": None}], ("Debt",)) == [
        {"case_number": "1", "case_type": None}
    ]


def test_fetch_keeps_only_stored_case_types_and_honours_limit() -> None:
    seen: list[str] = []
    a = AlaskaGeneralCivilFiled(client=_client({URL: REPORT}, seen))
    assert list(a.partitions()) == [{}]
    body = json.loads(a.fetch(FetchRequest({"poll": "2026-12-10T06:30"})).content)
    assert seen == [URL]
    assert (body["url"], body["from"], body["to"]) == (URL, "12/3/2026", "12/9/2026")
    assert [c["case_number"] for c in body["cases"]] == [
        "3AN-26-00001CI",
        "3AN-26-00002CI",
        "4FA-26-00004CI",
    ]  # post-conviction: never stored
    limited = json.loads(a.fetch(FetchRequest({"limit": "1"})).content)
    assert [c["case_number"] for c in limited["cases"]] == ["3AN-26-00001CI"]


def test_fetch_and_health_report_http_errors() -> None:
    a = AlaskaGeneralCivilFiled(client=_client({}))
    with pytest.raises(RuntimeError, match="HTTP 404"):
        a.fetch(FetchRequest({}))
    assert not a.health().ok
    report = AlaskaGeneralCivilFiled(client=_client({URL: REPORT})).health()
    assert report.ok and report.detail == "12/3/2026 to 12/9/2026: 4 cases"
    assert report.rows == 4


def test_normalize_writes_cases_and_parties_with_the_config_roles() -> None:
    a = AlaskaGeneralCivilFiled(client=_client({URL: REPORT}))
    out = list(a.normalize(_fetched(a.fetch(FetchRequest({})).content)))
    cases = {r.row["case_uid"]: r.row for r in out if r.table == "court_case"}
    assert {k: (v["court_id"], v["case_type"], v["filed_on"]) for k, v in cases.items()} == {
        "ak.courts:3AN-26-00001CI": ("ak.trial_courts.anchorage", "Debt Collection",
                                     date(2026, 12, 3)),
        "ak.courts:3AN-26-00002CI": ("ak.trial_courts.anchorage",
                                     "Claim against Owner of Real Property for Personal Injury",
                                     date(2026, 12, 4)),
        "ak.courts:4FA-26-00004CI": ("ak.trial_courts.fairbanks", "Foreclosure",
                                     None),  # filed after the fetch: not trusted
    }  # fmt: skip
    assert {r.row["jurisdiction"] for r in out if r.table != "source_record"} == {"02"}
    names = {r.row["party_id"]: r.row for r in out if r.table == "party"}
    roles = sorted((r.row["case_uid"][10:], r.row["role"], names[r.row["party_id"]]["raw_name"])
                   for r in out if r.table == "case_party")  # fmt: skip
    assert roles == [
        ("3AN-26-00001CI", "defendant", "TESTOWNER ZED LLC"),
        ("3AN-26-00001CI", "defendant", "TESTOWNER, ANN"),
        ("3AN-26-00001CI", "plaintiff", "TESTOWNER BANK NA"),
        ("3AN-26-00002CI", "defendant", "TESTOWNER PROPERTY MANAGEMENT AND LEASING LLC"),
        ("3AN-26-00002CI", "plaintiff", "TESTOWNER, BOB"),
        ("4FA-26-00004CI", "defendant", "TESTOWNER, FAY"),  # Respondent, listed twice: once
        ("4FA-26-00004CI", "other", "TESTOWNER, GUS"),  # Appellee: no plaintiff/defendant role
        ("4FA-26-00004CI", "plaintiff", "TESTOWNER, EVE"),  # Petitioner
    ]
    assert all(p["address_id"] is None for p in names.values())  # the report has no addresses
    kinds = {p["raw_name"]: p["party_kind"] for p in names.values()}
    assert kinds["TESTOWNER ZED LLC"] != kinds["TESTOWNER, ANN"]


def test_scrub_fixture_pseudonymizes_every_party_name() -> None:
    a = AlaskaGeneralCivilFiled(client=_client({URL: REPORT}))
    raw = a.fetch(FetchRequest({})).content
    scrubbed = json.loads(AlaskaGeneralCivilFiled.scrub_fixture(raw))
    before = [p["name"] for c in json.loads(raw)["cases"] for p in c["parties"]]
    after = [p["name"] for c in scrubbed["cases"] for p in c["parties"]]
    assert len(before) == len(after) and not set(before) & set(after)
    assert all(n.startswith("TESTOWNER ") for n in after)
    assert [c["case_number"] for c in scrubbed["cases"]] == [
        c["case_number"] for c in json.loads(raw)["cases"]
    ]


def test_recorded_fixture_loads(empty_db: duckdb.DuckDBPyConnection) -> None:
    files = sorted((ADAPTER_FIXTURES / SOURCE_ID).glob("*.json"))
    check_contract(AlaskaGeneralCivilFiled, files, empty_db)
    data = json.loads(files[0].read_text())
    assert all(p["name"].startswith("TESTOWNER ") for c in data["cases"] for p in c["parties"])
    tables = [r.table for r in AlaskaGeneralCivilFiled().normalize(_fetched(files[0].read_bytes()))]
    assert tables.count("court_case") == 12 and tables.count("case_party") == 25


def test_registered_polled_daily_and_kept_out_of_matching() -> None:
    assert AlaskaGeneralCivilFiled in REGISTRY
    assert by_source_id(SOURCE_ID) is AlaskaGeneralCivilFiled
    sources = yaml.safe_load((CONFIG_DIR / "sources.yaml").read_text())
    assert sources[SOURCE_ID]["min_interval_s"] == 2.0
    rule = refresh.rule_for(SOURCE_ID, refresh.rules())
    assert rule is not None and rule.mode == "append" and rule.every == timedelta(hours=24)
    assert AlaskaGeneralCivilFiled.append_polls
    assert SOURCE_ID not in debt_kinds()  # filings, not judgments
    assert not any(SOURCE_ID in v for run in STATES.values() for v in run.values()
                   if isinstance(v, list))  # fmt: skip
    raw = (CONFIG_DIR / "courts_state" / f"{SOURCE_ID}.yaml").read_text()
    assert "TODO(Brandon)" in raw and "fedfiled.pdf" in raw  # the eviction report: not built
    assert AlaskaGeneralCivilFiled().source_row()["kind"] == "court"


def test_birth_dates_and_ssns_are_cut_from_party_names() -> None:
    pdf = _pdf([
        [(18, 713, "Anchorage")],
        [(CASE, 680, "3AN-26-00009CI"), (PTYPE, 680, "Plaintiff"),
         (NAME, 680, "TESTOWNER, ANN (DOB 1/2/1900)"), (FILED, 680, "12/03/2026")],
        [(CASE, 669, "Debt Collection"), (PTYPE, 669, "Defendant"), (NAME, 669, "TESTOWNER, BOB")],
        [(NAME, 658, "(DOB 1/2/1900)")],  # on the next line
        [(PTYPE, 647, "Defendant"), (NAME, 647, "(DOB 1/2/1900)")],  # nothing but the date
        [(PTYPE, 636, "Defendant"), (NAME, 636, "TESTOWNER, CAL SSN 000-00-0000")],
        [(PTYPE, 625, "Defendant"), (NAME, 625, "TESTOWNER 2019 TRUST NO. 12345678")],
        [(PTYPE, 614, "Defendant"), (NAME, 614, "DOBSON TESTOWNER, BORN FREE LLC")],
    ])  # fmt: skip
    (case,) = parse_report(pdf)["cases"]
    assert [p["name"] for p in case["parties"]] == [
        "TESTOWNER, ANN", "TESTOWNER, BOB", "TESTOWNER, CAL",
        "TESTOWNER 2019 TRUST NO. 12345678", "DOBSON TESTOWNER, BORN FREE LLC",
    ]  # fmt: skip


def test_a_birth_date_in_an_older_stored_report_is_not_normalized() -> None:
    body = json.dumps(
        {
            "cases": [
                {
                    "location": "Anchorage",
                    "case_number": "3AN-26-00009CI",
                    "case_type": "Debt Collection",
                    "filed": "12/03/2026",
                    "parties": [
                        {"type": "Defendant", "name": "(DOB 1/2/1900)"},
                        {"type": "Defendant", "name": "TESTOWNER, BOB"},
                    ],
                }
            ]
        }
    )
    fetched = Fetched(SOURCE_ID, URL, datetime(2026, 12, 10, tzinfo=UTC), 200, body.encode(),
                      "application/json")  # fmt: skip
    rows = list(AlaskaGeneralCivilFiled().normalize(fetched))
    assert "1900" not in repr(rows)
    assert sum(r.table == "party" for r in rows) == 1
