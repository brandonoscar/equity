"""equity.matching.claim_events: released / assigned / renewed statements from stored rows."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.matching import claim_events

HILLS = "fl.hillsborough.or"
PUTNAM = "fl.putnam.or"
COURT = "xx.test.court"
PAID, RENEWED = "Satisfaction of judgment", "Renewal of judgment"


def _write(con: duckdb.DuckDBPyConnection, lake: Path, sid: str, table: str, sql: str) -> None:
    d = lake / sid / table
    d.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY ({sql}) TO '{(d / 'part.parquet').as_posix()}' (FORMAT PARQUET)")


def _inst(rows: list[tuple[str, str, str, str, str | None, str | None, str | None, str]]) -> str:
    vals = ", ".join(
        "(" + ", ".join("NULL" if v is None else f"'{v}'" for v in r) + ")" for r in rows
    )
    return (
        "SELECT instrument_uid, source_id, doc_type, CAST(recorded_on AS DATE) AS recorded_on, "
        "instrument_number, book, page, legal_desc_raw, NULL::VARCHAR AS doc_type_raw "
        f"FROM (VALUES {vals}) t(instrument_uid, source_id, doc_type, recorded_on, "
        "instrument_number, book, page, legal_desc_raw)"
    )


def test_citations_config_loads() -> None:
    rules = claim_events.citations()
    assert set(rules) == {HILLS, PUTNAM}
    assert all(set(c.ref_types.values()) <= claim_events.CITE_REF_TYPES for c in rules.values())


@pytest.mark.parametrize(
    ("spec", "msg"),
    [
        ({"ref_types": {"RELEASE": "releases"}}, "needs book_page or instrument"),
        ({"instrument": "(\\d+)", "ref_types": {"RELEASE": "frees"}}, "bad field"),
        ({"book_page": "OR (\\d+)", "ref_types": {"RELEASE": "releases"}}, "two groups"),
        ({"instrument": "\\d+", "ref_types": {"RELEASE": "releases"}}, "needs a group"),
    ],
)
def test_citations_config_is_checked(tmp_path: Path, spec: dict[str, object], msg: str) -> None:
    import yaml

    (tmp_path / claim_events.CONFIG).write_text(yaml.safe_dump({"sources": {"xx.or": spec}}))
    with pytest.raises(ValueError, match=msg):
        claim_events.citations(tmp_path)


def test_build_reads_every_origin(tmp_path: Path) -> None:
    lake = tmp_path / "lake"
    con = duckdb.connect()
    _write(
        con,
        lake,
        COURT,
        "judgment_event",
        """SELECT * FROM (VALUES
        ('j1', 'satisfied', DATE '2021-01-01'), ('j2', 'vacated', DATE '2021-02-01'),
        ('j3', 'assigned', DATE '2021-03-01'), ('j4', 'partial_satisfaction', NULL),
        ('j5', 'docketed', NULL)) t(judgment_uid, event, event_date)""",
    )
    _write(
        con,
        lake,
        COURT,
        "clock_event",
        """SELECT * FROM (VALUES
        ('j6', 'renewal_granted', DATE '2022-01-01'), ('j7', 'renewal_motion_filed',
        DATE '2022-01-01')) t(judgment_uid, event, event_date)""",
    )
    # Hillsborough: a judgment lien (CLK 2015000123), a satisfaction citing its clerk number,
    # an assignment citing its book and page, and a release citing a record not loaded.
    _write(con, lake, HILLS, "instrument", _inst([
        ("h1", HILLS, "JUDGMENT", "2015-03-01", "2015000123", "23001", "0100", None),
        ("h2", HILLS, "RELEASE", "2020-06-01", "2020000456", None, None, "CLK# 2015000123"),
        ("h3", HILLS, "ASSIGNMENT", "2019-01-01", "2019000789", None, None,
         "OR BK 23001 PG 100"),
        ("h4", HILLS, "RELEASE", "2020-07-01", "2020000999", None, None, "CLK# 1999000001"),
    ]))  # fmt: skip
    # Putnam: a satisfaction citing two clerk numbers, one recorded after it (not counted).
    _write(con, lake, PUTNAM, "instrument", _inst([
        ("p1", PUTNAM, "JUDGMENT", "2016-01-01", "201654006278", None, None, None),
        ("p2", PUTNAM, "JUDGMENT", "2021-01-01", "202154000001", None, None, None),
        ("p3", PUTNAM, "RELEASE", "2020-01-01", "202054000002", None, None,
         "CLERK # 201654006278 & 202154000001"),
    ]))  # fmt: skip
    claim_events.build(con, lake, [COURT, HILLS, PUTNAM])
    got = set(
        con.execute(
            "SELECT uid, kind, basis, CAST(event_on AS VARCHAR), origin, from_uid FROM claim_event"
        ).fetchall()
    )
    assert got == {
        ("j1", "released", "docket", "2021-01-01", "judgment_event", None),
        ("j2", "released", "docket", "2021-02-01", "judgment_event", None),
        ("j3", "assigned", "docket", "2021-03-01", "judgment_event", None),
        ("j6", "renewed", "docket", "2022-01-01", "clock_event", None),
        ("h1", "released", "recorded", "2020-06-01", "citation", "h2"),
        ("h1", "assigned", "recorded", "2019-01-01", "citation", "h3"),
        ("p1", "released", "recorded", "2020-01-01", "citation", "p3"),
    }
    assert claim_events.summary(con)["released.citation"] == 2


def test_build_with_no_tables(tmp_path: Path) -> None:
    con = duckdb.connect()
    claim_events.build(con, tmp_path / "lake", [COURT])
    assert con.execute("SELECT count(*) FROM claim_event").fetchone() == (0,)


def test_a_satisfaction_filed_alone_is_joined_by_its_case_number(tmp_path: Path) -> None:
    lake, con, sid = tmp_path / "lake", duckdb.connect(), "ut.courts.judgment_documents"
    papers = {  # paper: (case number, day of a judgment, (day, text) of a later paper)
        "paid": ("1", "2026-07-01", None), "paid-s": ("1", None, ("2026-08-01", PAID)),
        "open": ("2", "2026-07-01", None), "open-d": ("2", None, ("2026-08-01", "Order")),
        "after": ("3", "2026-09-01", None), "after-s": ("3", None, ("2026-08-01", PAID)),
        "two-a": ("4", "2026-07-01", None), "two-b": ("4", "2026-07-02", None),
        "two-s": ("4", None, ("2026-08-01", PAID)),
        "kept": ("5", "2026-07-01", None), "kept-r": ("5", None, ("2026-08-01", RENEWED)),
    }  # fmt: skip
    _write(con, lake, sid, "court_case", " UNION ALL ".join(
        f"SELECT '{u}' case_uid, '{sid}' source_id, 'ut.district' court_id, '{n}' case_number_norm"
        for u, (n, _, _) in papers.items()))  # fmt: skip
    _write(con, lake, sid, "judgment", " UNION ALL ".join(
        f"SELECT '{u}' judgment_uid, '{u}' case_uid, '{sid}' source_id, DATE '{on}' entered_on"
        for u, (_, on, _) in papers.items() if on))  # fmt: skip
    _write(con, lake, sid, "docket_entry", " UNION ALL ".join(
        f"SELECT '{u}' case_uid, '{sid}' source_id, DATE '{p[0]}' entry_date, '{p[1]}' AS text"
        for u, (_, _, p) in papers.items() if p))  # fmt: skip
    claim_events.build(con, lake, [sid], "ev")
    got = con.execute("SELECT uid, kind, origin, CAST(event_on AS VARCHAR) FROM ev ORDER BY 1")
    assert got.fetchall() == [
        ("kept", "renewed", "docket_entry", "2026-08-01"),
        ("paid", "released", "docket_entry", "2026-08-01"),
    ]


def test_endings_say_exactly_how_each_judgment_ended(tmp_path: Path) -> None:
    """Satisfied and vacated are both endings but kept apart; a partial payment carries its
    amount and leaves the judgment standing; assignments and renewals are dated; each
    statement cites its stored row and source."""
    lake = tmp_path / "lake"
    con = duckdb.connect()
    _write(
        con,
        lake,
        COURT,
        "judgment_event",
        """SELECT * FROM (VALUES
        ('e1', 'xx.test.court', 'j1', 'partial_satisfaction', DATE '2020-05-01', 400.00),
        ('e2', 'xx.test.court', 'j1', 'partial_satisfaction', DATE '2020-09-01', 600.00),
        ('e3', 'xx.test.court', 'j1', 'satisfied', DATE '2021-01-01', NULL),
        ('e4', 'xx.test.court', 'j2', 'vacated', DATE '2021-02-01', NULL),
        ('e5', 'xx.test.court', 'j3', 'partial_satisfaction', DATE '2021-03-01', 250.00),
        ('e6', 'xx.test.court', 'j3', 'assigned', DATE '2021-04-01', NULL),
        ('e7', 'xx.test.court', 'j3', 'renewed', DATE '2025-04-01', NULL),
        ('e8', 'xx.test.court', 'j4', 'docketed', DATE '2019-01-01', NULL),
        ('e9', 'xx.test.court', 'j5', 'vacated', DATE '2022-01-01', NULL),
        ('e10', 'xx.test.court', 'j5', 'satisfied', DATE '2022-01-01', NULL))
        t(row_id, source_id, judgment_uid, event, event_date, amount)""",
    )
    _write(
        con,
        lake,
        COURT,
        "judgment_lien_filing",
        """SELECT * FROM (VALUES
        ('f1', 'xx.test.court', 'j6', 'land_records', 'release', DATE '2023-01-01', 'i9'),
        ('f2', 'xx.test.court', 'j6', 'court', 'satisfaction', DATE '2023-03-01', NULL))
        t(row_id, source_id, judgment_uid, venue, filing_kind, filed_on, instrument_uid)""",
    )
    claim_events.build(con, lake, [COURT])
    claim_events.endings(con)
    got = {r[0]: r[1:] for r in con.execute("""
        SELECT uid, ended, ended_by, CAST(ended_on AS VARCHAR), partial_payments,
               CAST(partly_paid AS DOUBLE), CAST(last_assigned_on AS VARCHAR),
               CAST(last_renewed_on AS VARCHAR), sources
        FROM claim_event_ending""").fetchall()}  # fmt: skip
    assert got == {
        "j1": (True, "satisfied", "2021-01-01", 2, 1000.0, None, None, [COURT]),
        "j2": (True, "vacated", "2021-02-01", 0, None, None, None, [COURT]),
        "j3": (False, None, None, 1, 250.0, "2021-04-01", "2025-04-01", [COURT]),
        "j5": (True, "satisfied", "2022-01-01", 0, None, None, None, [COURT]),  # same day
        "j6": (True, "released", "2023-01-01", 0, None, None, None, [COURT]),  # earliest
    }
    cites = con.execute("SELECT [s.cite FOR s IN statements] FROM claim_event_ending "
                        "WHERE uid = 'j6'").fetchone()  # fmt: skip
    assert cites == (["judgment_lien_filing:f1", "judgment_lien_filing:f2"],)
    # the kinds the gate reads are as before: a partial payment releases nothing
    kinds = set(con.execute("SELECT uid, kind FROM claim_event").fetchall())
    assert ("j3", "released") not in kinds and ("j2", "released") in kinds


def test_every_schema_event_and_filing_kind_has_a_reason() -> None:
    """A new value in the schema's lists must be given a reason here, not dropped silently."""
    import re

    root = Path(__file__).resolve().parents[2] / "src" / "equity" / "schema" / "migrations"
    sql = "\n".join(p.read_text() for p in sorted(root.glob("V*.sql")))

    def listed(col: str, table: str) -> set[str]:
        body = sql[sql.index(f"CREATE TABLE {table} (") :]
        m = re.search(rf"{col}\s+VARCHAR NOT NULL CHECK \({col} IN \(([^)]*)\)\)", body)
        assert m, (table, col)
        return set(re.findall(r"'([^']+)'", m.group(1)))

    not_statements = {"docketed", "abstracted", "execution_issued"}  # life, not ending
    assert listed("event", "judgment_event") - not_statements == set(claim_events.EVENT_REASONS)
    filings = listed("filing_kind", "judgment_lien_filing")
    lien_life = {"docketed", "certified_copy", "abstract", "certificate", "transcript",
                 "foreign_registration"}  # fmt: skip
    assert filings - lien_life == set(claim_events.FILING_REASONS)


def test_status_marks_keep_their_reason(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A lien list's status mark (equity.debt_status): paid releases the lien; dismissed and
    written off are statements that end nothing until the owner's setting closes them."""
    import yaml

    from equity import debt_status

    lake = tmp_path / "lake"
    con = duckdb.connect()
    marks = [("l1", " (satisfied)"), ("l2", " (dismissed)"), ("l3", " (written off)"),
             ("l4", "")]  # fmt: skip
    vals = ", ".join(f"('{u}', 'r{u}', 'xx.test.liens', 'JUDGMENT_LIEN', 'OATH judgment{m}')"
                     for u, m in marks)  # fmt: skip
    _write(con, lake, "xx.test.liens", "instrument",
           f"SELECT * FROM (VALUES {vals}) t(instrument_uid, row_id, source_id, doc_type, "
           "doc_type_raw)")  # fmt: skip

    def run() -> dict[str, tuple[Any, ...]]:
        nonlocal con
        con = duckdb.connect()  # build makes its views once per connection
        claim_events.build(con, lake, ["xx.test.liens"])
        claim_events.endings(con)
        return {r[0]: r[1:] for r in con.execute(
            "SELECT uid, ended, ended_by FROM claim_event_ending").fetchall()}  # fmt: skip

    got = run()
    assert got == {"l1": (True, "satisfied"), "l2": (False, None), "l3": (False, None)}
    assert sorted(con.execute("SELECT uid, kind FROM claim_event").fetchall()) == [
        ("l1", "released")]  # fmt: skip
    assert sorted(con.execute("SELECT uid, reason FROM claim_event_statement").fetchall()) == [
        ("l1", "satisfied"), ("l2", "dismissed"), ("l3", "written_off")]  # fmt: skip
    data = yaml.safe_load(debt_status.CONFIG.read_text())
    data["dismissed_is_closed"] = True
    config = tmp_path / "debt_status.yaml"
    config.write_text(yaml.safe_dump(data))
    monkeypatch.setattr(debt_status, "CONFIG", config)
    got = run()
    assert got["l2"] == (True, "dismissed") and got["l3"] == (False, None)
