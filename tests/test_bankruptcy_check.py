"""No bankruptcy under a debtor's name is a pass only when one would have been found. Synthetic."""

from __future__ import annotations

import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import bankruptcy_facts as bf
from equity.collect_grade import checks, rubric
from equity.facts import bankruptcy_state
from equity.matching import bankruptcy as screen
from equity.schema import enums
from equity.search_index import connect

CL = bf.HISTORY
OHIO = ("ohnb", "ohsb")
SNAPSHOT = date(2026, 9, 30)
TODAY = date(2026, 12, 22)
NAME = "TESTOWNER ALPHA SMITH"


@pytest.fixture
def con(tmp_path: Path) -> duckdb.DuckDBPyConnection:
    c = connect(tmp_path / "i.duckdb")
    c.execute("INSERT INTO sources VALUES (?, 'US', '1', now(), '{}')", [CL])
    for court in OHIO:
        c.execute("INSERT INTO sources VALUES (?, 'OH', '1', now(), '{}')", [f"us.{court}.rss"])
    return c


def case(con: duckdb.DuckDBPyConnection, src: str, uid: str, debtor: str,
         filed: date | None = None, role: str = "debtor") -> None:  # fmt: skip
    con.execute("INSERT INTO cases (source_id, case_uid, court_id, case_type, filed_on) "
                "VALUES (?, ?, ?, 'bk', ?)", [src, uid, uid.split(":")[0], filed])  # fmt: skip
    con.execute("INSERT INTO names (source_id, party_id, raw_name, name_key) "
                "VALUES (?, ?, ?, name_key(?))", [src, uid + role, debtor, debtor])  # fmt: skip
    con.execute("INSERT INTO case_parties VALUES (?, ?, ?, ?)", [src, uid, uid + role, role])


def feed(con: duckdb.DuckDBPyConnection, court: str, first: date, last: date,
         skip: tuple[date, ...] = (), petition: bool = True) -> None:  # fmt: skip
    """A weekday entry on every date the feed was read, and a petition on the last."""
    if petition:
        con.execute("INSERT INTO bankruptcies (source_id, case_uid, chapter, petition_on) "
                    "VALUES (?, 'y', '7', ?)", [f"us.{court}.rss", last])  # fmt: skip
    for i in range((last - first).days + 1):
        d = first + timedelta(days=i)
        if d.weekday() < 5 and d not in skip:
            con.execute("INSERT INTO docket_entries VALUES (?, 'x', NULL, ?, '[Notice]')",
                        [f"us.{court}.rss", d])  # fmt: skip


def history(con: duckdb.DuckDBPyConnection, courts: tuple[str, ...] = OHIO) -> None:
    for court in courts:
        case(con, CL, f"{court}:1:26-bk-99999", "TESTOWNER OTHER PERSON", SNAPSHOT)


def same(con: duckdb.DuckDBPyConnection, name: str = NAME, state: str = "OH") -> Any:
    con.execute("CREATE OR REPLACE TEMP TABLE want AS SELECT name_key(?) AS name_key", [name])
    bf.same_name_counts(con, "SELECT name_key FROM want")
    got = con.execute("SELECT cases, last_petition_on, any_discharge FROM _bk_same "
                      "WHERE state = ?", [state]).fetchall()  # fmt: skip
    return got[0] if got else (0, None, None)


def verdict(con: duckdb.DuckDBPyConnection, name: str = NAME, today: date = TODAY,
            **row: Any) -> tuple[str, str]:  # fmt: skip
    bf.begin_coverage(con, "leads")
    bf.finish_coverage(con, "leads")
    r = {"state": "OH", "debtor_name": name, "same_name_bankruptcies": same(con, name)[0], **row}
    cl = checks(r, None, rubric(), None, bf.checked_through(con), today)
    c = next(c for c in cl if c["check"] == "bankruptcy")
    return c["status"], c["fact"]


def test_cases_with_no_petition_entry_are_counted(con: duckdb.DuckDBPyConnection) -> None:
    history(con)
    for court in OHIO:
        feed(con, court, SNAPSHOT, TODAY)
    assert verdict(con)[0] == "pass"  # complete, and nobody has the name
    case(con, "us.ohnb.rss", "ohnb:1:19-bk-00001", NAME)  # filed before the feed was read
    assert verdict(con) == ("unknown", "1 bankruptcy records with this name")
    case(con, CL, "ohsb:1:15-bk-00002", "Smith, Testowner Alpha", date(2015, 3, 1))
    case(con, CL, "ohnb:1:19-bk-00001", NAME, date(2019, 2, 1))  # the same case, once
    case(con, CL, "flmb:1:15-bk-00003", NAME, date(2015, 3, 1))  # another state's
    case(con, CL, "ohsb:1:16-bk-00004", NAME, date(2016, 3, 1), role="trustee")
    assert same(con) == (2, date(2019, 2, 1), False)
    con.execute("INSERT INTO bankruptcy_events VALUES ('us.ohnb.rss', 'ohnb:1:19-bk-00001', "
                "'discharged', DATE '2026-12-01', NULL)")  # fmt: skip
    assert same(con)[2] is True
    assert verdict(con)[0] == "unknown"


def test_the_discharge_event_is_the_schemas_name() -> None:
    allowed = enums.VOCABULARIES["bankruptcy_event", "event"]
    used = re.findall(r"WHERE event = '(\w+)'", bf._SAME_CASE)
    assert used == ["discharged"] and set(used) <= set(allowed)


def test_joint_names_and_aliases_are_counted(con: duckdb.DuckDBPyConnection) -> None:
    case(con, CL, "ohnb:1:20-bk-1", f"TESTOWNER BETA JONES AKA {NAME}", date(2020, 1, 1))
    assert same(con)[0] == 1
    case(con, CL, "ohnb:1:20-bk-2", "TESTOWNER GAMMA LLC DBA TESTOWNER WIDGETS", date(2020, 1, 1))
    assert same(con, "TESTOWNER WIDGETS")[0] == 1


def test_a_company_is_found_whatever_its_legal_form(con: duckdb.DuckDBPyConnection) -> None:
    for i, (debtor, filer) in enumerate([
        ("TESTOWNER WIDGETS INC", "TESTOWNER WIDGETS, INCORPORATED"),
        ("TESTOWNER TOOLS LLC", "TESTOWNER TOOLS"),
        ("TESTOWNER PAINT, L.L.C.", "TESTOWNER BETA DBA TESTOWNER PAINT LLC"),
    ]):  # fmt: skip
        con.execute("INSERT INTO names (source_id, party_id, raw_name, name_key, party_kind) "
                    "VALUES ('oh.x.liens', ?, ?, name_key(?), 'org')",
                    [f"d{i}", debtor, debtor])  # fmt: skip
        case(con, CL, f"ohsb:1:20-bk-{i}", filer, date(2020, 1, 1))
        assert same(con, debtor)[0] == 1, debtor


def test_a_newer_coverage_never_vouches_for_older_counts(con: duckdb.DuckDBPyConnection) -> None:
    history(con)
    for t in ("leads", "court_judgments"):
        con.execute(f"CREATE TABLE {t} (x INTEGER)")
    bf.begin_coverage(con, "leads")
    bf.finish_coverage(con, "leads")
    assert bf.checked_through(con) == {}  # court_judgments has no note yet
    for court in OHIO:
        feed(con, court, SNAPSHOT, TODAY)
    bf.begin_coverage(con, "court_judgments")
    bf.finish_coverage(con, "court_judgments")
    assert bf.checked_through(con)["OH"][0] == SNAPSHOT  # the leads were counted before
    con.execute("CREATE OR REPLACE TABLE _bkcov_leads AS SELECT * EXCLUDE (counted) "
                "FROM bankruptcy_coverage WHERE counted = 'leads'")  # fmt: skip
    bf.begin_coverage(con, "leads", resume=True)  # keeps the note of the unfinished build
    bf.finish_coverage(con, "leads")
    assert bf.checked_through(con)["OH"][0] == SNAPSHOT
    bf.begin_coverage(con, "leads")
    bf.finish_coverage(con, "leads")
    assert bf.checked_through(con)["OH"][0] == TODAY


def test_a_gap_a_missing_court_or_an_old_index_is_not_a_pass(
    con: duckdb.DuckDBPyConnection,
) -> None:
    cl = checks({"state": "OH", "debtor_name": NAME, "same_name_bankruptcies": 0}, None, rubric())
    assert next(c for c in cl if c["check"] == "bankruptcy")["status"] == "unknown"
    assert verdict(con)[0] == "unknown"  # nothing loaded
    history(con, ("ohnb",))
    feed(con, "ohnb", SNAPSHOT, TODAY)
    status, fact = verdict(con)
    assert status == "unknown" and "no history loaded for ohsb" in fact
    history(con, ("ohsb",))
    feed(con, "ohsb", date(2026, 11, 23), TODAY)  # today's real shape: 7 weeks missing
    status, fact = verdict(con)
    assert status == "unknown" and "filings after 2026-09-30" in fact and "(ohsb)" in fact
    assert verdict(con, state="ZZ")[0] == "unknown"


def test_a_pass_goes_stale_and_a_name_with_an_alias_never_passes(
    con: duckdb.DuckDBPyConnection,
) -> None:
    history(con)
    for court in OHIO:
        feed(con, court, SNAPSHOT, TODAY, skip=(date(2026, 11, 26),))  # one holiday
    status, fact = verdict(con)
    assert status == "pass" and "checked to 2026-12-22" in fact
    assert verdict(con, today=TODAY + timedelta(days=30))[0] == "pass"
    assert verdict(con, today=TODAY + timedelta(days=31))[0] == "unknown"
    assert verdict(con, name=f"{NAME} AKA TESTOWNER BETA")[0] == "unknown"
    assert verdict(con, matcher_bankruptcy=["open"])[0] == "fail"


def test_a_feed_that_never_prints_a_petition_does_not_cover_its_court(
    con: duckdb.DuckDBPyConnection,
) -> None:
    history(con)
    feed(con, "ohnb", SNAPSHOT, TODAY)
    feed(con, "ohsb", SNAPSHOT, TODAY, petition=False)
    status, fact = verdict(con)
    assert status == "unknown" and "(ohsb)" in fact


def test_only_weekends_and_federal_holidays_may_be_missing() -> None:
    assert bf.last_run([date(2026, 11, 25), date(2026, 11, 27), date(2026, 11, 30)]) == (
        date(2026, 11, 25), date(2026, 11, 30))  # fmt: skip
    assert bf.last_run([date(2026, 12, 1), date(2026, 12, 3)]) == (
        date(2026, 12, 3), date(2026, 12, 3))  # fmt: skip
    assert {date(2026, 7, 3), date(2026, 10, 12), date(2026, 5, 25)} <= bf.federal_holidays(2026)
    assert date(2027, 12, 31) in bf.federal_holidays(2027)  # New Year's Day 2028, a Saturday
    days = [date(2026, 12, d) for d in (1, 2, 3, 4, 7, 8, 11, 14)]
    assert bf.last_run(days) == (date(2026, 12, 11), date(2026, 12, 14))
    assert bf.last_run([]) is None


@pytest.mark.parametrize(("entries", "closed", "status"), [
    (["Order Dismissing Case"], None, "dismissed"),
    (["Order Dismissing Case", "Vacate dismissal order and reinstate"], None, "open"),
    (["Order Dismissing Case", "Order Granting Motion to Vacate Order Dismissing Case"], None,
     "open"),
    (["Order Dismissing Case", "Motion to Vacate Order Dismissing Case"], None, "dismissed"),
    (["Order Dismissing Case", "Order Denying Motion to Reinstate Case"], None, "dismissed"),
    (["Order Dismissing Case", "Order Reinstating Case", "Order Dismissing Case"], None,
     "dismissed"),
    (["Order Dismissing Case", "Order Reinstating Case", "Order of Discharge"], None,
     "discharged"),
    (["Order Dismissing Adversary Proceeding"], None, "open"),
    (["Order Dismissing Appeal"], None, "open"),
    (["Case Closing W/O Order of Discharge"], date(2026, 12, 9), "closed"),
    (["Order Dismissing Case", "Notice of Hearing on Motion to Reinstate Case"], None,
     "dismissed"),
    (["Order of Discharge"], None, "discharged"),
    (["BNC Certificate of Mailing - Order Dismissing Case"], None, "dismissed"),
    (["Order Dismissing Case", "Order Vacating Dismissal",
      "BNC Certificate of Mailing - Order Dismissing Case"], None, "open"),
    (["Order Dismissing Case", "Order Reinstating Chapter 13"], None, "open"),
    (["Order Dismissing Case", "Order Granting Motion to Vacate"], None, "open"),
    (["Order Dismissing Case", "Order Reinstating Automatic Stay"], None, "dismissed"),
    (["Motion for Order Dismissing Case"], None, "open"),
    (["Order Denying Motion for Order Dismissing Case"], None, "open"),
    (["Order Dismissing Motion"], None, "open"),
    (["Order Dismissing Joint Debtor"], None, "open"),
    (["Order Dismissing Case", "Order of Discharge"], None, "discharged"),
    (["Certificate of Mailing by BNC of Order Discharging Debtor and Closing Estate"], None,
     "discharged"),
    (["Order of Discharge", "Order Vacating Order of Discharge"], None, "open"),
    (["Order Denying Discharge of Debtor"], None, "open"),
    (["Motion to Vacate Order of Discharge"], None, "open"),
    (["Objection to Discharge of Debtor"], None, "open"),
    ([], date(2020, 1, 1), "closed"),
])  # fmt: skip
def test_the_last_docket_event_decides_the_status(
    entries: list[str], closed: date | None, status: str
) -> None:
    con = duckdb.connect()
    con.execute("CREATE TABLE bk_docket (case_uid VARCHAR, entry_date DATE, text VARCHAR)")
    con.execute("CREATE TABLE c AS SELECT 'x' AS case_uid, ?::DATE AS closed_on", [closed])
    for i, text in enumerate(entries):
        con.execute("INSERT INTO bk_docket VALUES ('x', ?, ?)",
                    [date(2026, 12, 1 + i), f"[{text}]"])  # fmt: skip
    con.execute(screen.SQL[screen.SQL.index("CREATE TEMP TABLE bk_status") :
                           screen.SQL.index("CREATE TEMP TABLE bk_debtor")])  # fmt: skip
    got = con.execute(f"SELECT {screen.STATUS} FROM c LEFT JOIN bk_status s USING (case_uid)")
    assert got.fetchall() == [(status,)]


def test_a_dismissal_undone_the_same_day_leaves_the_case_open() -> None:
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE bk_docket AS SELECT 'x' AS case_uid, DATE '2026-12-01' AS "
        "entry_date, unnest(['[Order Dismissing Case]', '[Case Reinstated]']) AS text"
    )
    con.execute(screen.SQL[screen.SQL.index("CREATE TEMP TABLE bk_status") :
                           screen.SQL.index("CREATE TEMP TABLE bk_debtor")])  # fmt: skip
    got = con.execute(
        f"SELECT {screen.STATUS} FROM bk_status s, (SELECT NULL::DATE AS closed_on) c"
    )
    assert got.fetchall() == [("open",)]


@pytest.mark.parametrize(("cases", "flags", "want"), [
    ([], None, (None, 0)),
    ([{"case_type": "cv"}], None, (None, 0)),
    ([], ["13 open"], (1, 0)),  # the matcher's link counts, not only the debtor's own record
    ([], ["closed"], (0, 0)),
    ([], ["7 discharged"], (0, 1)),
    ([{"case_type": "bk"}], None, (1, 0)),
    ([{"bankruptcy_chapter": "7", "discharge_on": "2020-01-01"}], None, (0, 1)),
])  # fmt: skip
def test_the_fact_sheet_reads_the_matchers_bankruptcy(
    cases: list[dict[str, Any]], flags: list[str] | None, want: tuple[int | None, int]
) -> None:
    assert bankruptcy_state(cases, flags) == want
