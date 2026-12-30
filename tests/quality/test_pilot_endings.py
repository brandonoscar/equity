"""An open judgment reads 'unpaid' only where its source records payments (measured).

Planted recorder indexes, made-up rows only:
  NEVER  150 judgments and releases that end mortgages, never a judgment (like pa.butler: the
         index prints satisfactions, none of a judgment)
  ENDS   150 judgments, 30 of them released by a recorded release that cites them by ref
         (like pa.dauphin and ny.westchester, which print endings)
  SMALL  20 judgments, none ended: too few to tell
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from equity import debt_status
from equity.matching import payoffs
from equity.quality import endings

NEVER, ENDS, SMALL = "xx.test.index_never", "xx.test.index_ends", "xx.test.index_small"


def _index(lake: Path, src: str, judgments: int, released: int, mortgages: int) -> None:
    """judgments JUDGMENT_LIEN rows (j0..), mortgages MORTGAGE rows (m0..), one RELEASE per
    mortgage citing it by ref, and `released` RELEASE rows citing judgments j0.. by ref."""
    con = duckdb.connect()
    for t in ("instrument", "instrument_ref"):
        (lake / src / t).mkdir(parents=True, exist_ok=True)
    con.execute(f"""COPY (
        SELECT 'r-' || uid AS row_id, uid AS instrument_uid, '{src}' AS source_id, doc_type,
               doc_type AS doc_type_raw, DATE '2019-01-01' + INTERVAL (n) DAY AS recorded_on,
               NULL::TIMESTAMP AS superseded_at
        FROM (SELECT 'j' || i AS uid, 'JUDGMENT_LIEN' AS doc_type, i AS n
              FROM range({judgments}) t(i)
              UNION ALL SELECT 'm' || i, 'MORTGAGE', i FROM range({mortgages}) t(i)
              UNION ALL SELECT 'rm' || i, 'RELEASE', 400 + i FROM range({mortgages}) t(i)
              UNION ALL SELECT 'rj' || i, 'RELEASE', 400 + i FROM range({released}) t(i)))
        TO '{(lake / src / "instrument" / "p.parquet").as_posix()}'
        (FORMAT PARQUET)""")  # fmt: skip
    con.execute(f"""COPY (
        SELECT 'f-' || f AS row_id, '{src}' AS source_id, f AS from_uid, t AS to_uid,
               'releases' AS ref_type, NULL::TIMESTAMP AS superseded_at
        FROM (SELECT 'rm' || i AS f, 'm' || i AS t FROM range({mortgages}) t(i)
              UNION ALL SELECT 'rj' || i, 'j' || i FROM range({released}) t(i)))
        TO '{(lake / src / "instrument_ref" / "p.parquet").as_posix()}'
        (FORMAT PARQUET)""")  # fmt: skip
    con.close()


@pytest.fixture
def lake(tmp_path: Path) -> Path:
    lake = tmp_path / "lake"
    _index(lake, NEVER, judgments=150, released=0, mortgages=80)
    _index(lake, ENDS, judgments=150, released=30, mortgages=80)
    _index(lake, SMALL, judgments=20, released=0, mortgages=5)
    return lake


def test_a_source_that_never_records_a_payment_cannot_say_unpaid(lake: Path) -> None:
    got = {m.source_id: m for m in endings.measure(lake, [NEVER, SMALL])}
    assert (got[NEVER].judgments, got[NEVER].ended) == (150, 0)
    assert got[NEVER].label == "never prints endings"
    assert endings.records_payments(got[NEVER]) is False
    assert endings.reading(got[NEVER], "open") == "payoffs not checked"
    # too few judgments to tell, or not measured at all: can't tell is never "unpaid"
    assert got[SMALL].label == "too few judgments to tell"
    assert endings.records_payments(got[SMALL]) is None
    assert endings.reading(got[SMALL], "open") == "payoffs not checked"
    assert endings.reading(None, "open") == "payoffs not checked"
    # the words are the ones the match output already writes
    assert debt_status.NOT_CHECKED == payoffs.NOT_CHECKED


def test_a_source_that_records_payments_still_says_unpaid(lake: Path) -> None:
    m = endings.measure(lake, [ENDS])[0]
    assert (m.judgments, m.ended, m.label) == (150, 30, "prints endings")
    assert endings.records_payments(m) is True
    assert endings.reading(m, "open") == "unpaid"
    assert endings.reading(m, "paid") == "paid"  # a printed status stands


def test_payment_reading_rule() -> None:
    assert debt_status.payment_reading("open", True) == "unpaid"
    assert debt_status.payment_reading("open", False) == "payoffs not checked"
    assert debt_status.payment_reading("open", None) == "payoffs not checked"
    for closed in ("paid", "vacated", "released", "dismissed", "written_off"):
        assert debt_status.payment_reading(closed, False) == closed
    with pytest.raises(ValueError, match="unknown status"):
        debt_status.payment_reading("owed", True)


def test_index_profile_says_how_endings_are_linked(lake: Path, tmp_path: Path) -> None:
    got = {p.source_id: p for p in endings.index(lake, [NEVER, ENDS])}
    assert got[NEVER].endings == {"RELEASE": 80}
    assert (got[NEVER].endings_with_ref, got[NEVER].refs_to_judgments) == (80, 0)
    assert got[NEVER].linked == "by ref"
    assert (got[ENDS].ended_docs, got[ENDS].refs_to_loaded, got[ENDS].refs_to_judgments) == (
        110, 110, 30)  # fmt: skip
    assert got[ENDS].first_on == "2019-01-01"
    # no instrument_ref stored: endings can be tied only by the parties' names
    (lake / NEVER / "instrument_ref" / "p.parquet").unlink()
    assert endings.index(lake, [NEVER])[0].linked == "by parties only"
    assert "by parties only" in endings.render_index(endings.index(lake, [NEVER]))
    assert endings.main(["index", "--lake", str(lake), NEVER]) == 0


def _court(lake: Path, src: str, n: int, satisfied: int) -> None:
    """n judgments, each with its own docketing filing; the first `satisfied` satisfied on the
    docket (judgment_event), as pa.dauphin and ny.westchester's courts print them. With
    satisfied=0 it is pa.butler's court: docketings and transcripts, never an ending."""
    con = duckdb.connect()
    for t in ("judgment", "judgment_event", "judgment_lien_filing"):
        (lake / src / t).mkdir(parents=True, exist_ok=True)
    con.execute(f"""COPY (SELECT 'r' || i AS row_id, '{src}' AS source_id, 'cj' || i AS
                    judgment_uid, DATE '2018-01-01' + INTERVAL (i) DAY AS entered_on
                    FROM range({n}) t(i))
                    TO '{(lake / src / "judgment" / "p.parquet").as_posix()}'
                    (FORMAT PARQUET)""")  # fmt: skip
    con.execute(f"""COPY (SELECT 'f' || i AS row_id, '{src}' AS source_id, 'cj' || i AS
                    judgment_uid, 'court' AS venue, 'docketed' AS filing_kind,
                    DATE '2018-01-01' + INTERVAL (i) DAY AS filed_on FROM range({n}) t(i))
                    TO '{(lake / src / "judgment_lien_filing" / "p.parquet").as_posix()}'
                    (FORMAT PARQUET)""")  # fmt: skip
    con.execute(f"""COPY (SELECT 'e' || i AS row_id, '{src}' AS source_id, 'cj' || i AS
                    judgment_uid, 'satisfied' AS event, DATE '2022-01-01' AS event_date,
                    NULL::DECIMAL(14,2) AS amount FROM range({satisfied}) t(i))
                    TO '{(lake / src / "judgment_event" / "p.parquet").as_posix()}'
                    (FORMAT PARQUET)""")  # fmt: skip
    con.close()


def test_court_sources_like_the_pilots(tmp_path: Path) -> None:
    lake = tmp_path / "lake"
    _court(lake, "xx.test.court_never", 200, 0)
    _court(lake, "xx.test.court_ends", 200, 50)
    got = {m.source_id: m for m in endings.measure(lake, ["xx.test.court_never",
                                                          "xx.test.court_ends"])}  # fmt: skip
    never, ends = got["xx.test.court_never"], got["xx.test.court_ends"]
    assert (never.judgments, never.ended) == (200, 0)
    assert endings.reading(never, "open") == "payoffs not checked"
    assert (ends.judgments, ends.ended) == (200, 50)
    assert endings.reading(ends, "open") == "unpaid"
