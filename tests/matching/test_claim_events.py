"""equity.matching.claim_events: released / assigned / renewed statements from stored rows."""

from __future__ import annotations

import re
from pathlib import Path

import duckdb
import pytest

from equity.matching import claim_events

HILLS = "fl.hillsborough.or"
PUTNAM = "fl.putnam.or"
SANTA_ROSA = "fl.santa_rosa.recorder_index"
DUVAL = "fl.duval.recorder_index"
COURT = "xx.test.court"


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
    assert set(rules) == {HILLS, PUTNAM, SANTA_ROSA, DUVAL}
    assert all(set(c.ref_types.values()) <= claim_events.CITE_REF_TYPES for c in rules.values())


def test_santa_rosa_citations() -> None:
    """fl.santa_rosa.recorder_index cites "OR 1238 PG 610", "OR 1853/1768", "OR BK 1704/215";
    a bare "14/307" reads the same as a lot and block and is not a citation."""
    c = claim_events.citations()[SANTA_ROSA]
    assert c.book_page is not None and c.instrument is not None
    texts = {
        "OR 1238 PG 610": [("1238", "610")],
        "OR 1853/1768": [("1853", "1768")],
        "OR BK 1704/215": [("1704", "215")],
        "SUBDIVISION 8/9 OR BKS 1760/311": [("1760", "311")],
        "SUBDIVISION 14/307": [],
        "HARBOR 12/3": [],
    }
    for text, cited in texts.items():
        assert re.findall(c.book_page, text) == cited, text
    assert re.findall(c.instrument, "CLK #200006545 2/24/2000") == ["200006545"]


def test_duval_citations() -> None:
    """fl.duval.recorder_index cites "OR 9277 1217", "O R 8355 11", "OR BOOK 18733 OR PAGE
    1707"; plat references and "LOT 5 OR 6" are not citations."""
    c = claim_events.citations()[DUVAL]
    assert c.book_page is not None and c.instrument is not None
    texts = {
        "OR 9277 1217": [("9277", "1217")],
        "O R 8355 11": [("8355", "11")],
        "L32 B17 SUBDIVISION UN2 OR 10598 478": [("10598", "478")],
        "OR BOOK 18733 OR PAGE 1707": [("18733", "1707")],
        "U 346 CONDO OR BOOK 12496 PAGE 2257": [("12496", "2257")],
        "PLAT 57 PG 79-79N": [],
        "PLAT BOOK 39 PLAT PAGE 2 2A": [],
        "L 5 OR 6 B 3": [],
    }
    for text, cited in texts.items():
        assert re.findall(c.book_page, text) == cited, text
    for text, number in {
        "CLK NO 2002281085": "2002281085",
        "INST #2003036821": "2003036821",
        "OR 8150 2337 CLK 95154530": "95154530",
    }.items():
        assert re.findall(c.instrument, text) == [number], text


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
