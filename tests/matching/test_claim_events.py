"""equity.matching.claim_events: released / assigned / renewed statements from stored rows."""

from __future__ import annotations

from pathlib import Path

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
