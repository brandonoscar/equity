"""An open judgment reads 'unpaid' only where its source records payments (measured).

Planted recorder indexes, made-up rows only:
  NEVER  150 judgments and releases that end mortgages, never a judgment (like pa.butler: the
         index prints satisfactions, none of a judgment)
  ENDS   150 judgments recorded in 2019, 30 of them released in 2019 by a recorded release
         that cites them by ref (like pa.dauphin and ny.westchester, which print endings)
  SMALL  20 judgments, none ended: too few to tell
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import duckdb
import pytest

from equity import debt_status
from equity.matching import payoffs
from equity.quality import endings
from equity.quality.endings import SourceEndings, Year

AS_OF = dt.date(2026, 12, 30)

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
              UNION ALL SELECT 'rj' || i, 'RELEASE', 160 + i FROM range({released}) t(i)))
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
    assert endings.records_payments(got[NEVER], AS_OF) is False
    assert endings.reading(got[NEVER], "open", dt.date(2019, 6, 1), as_of=AS_OF) == (
        "payoffs not checked")  # fmt: skip
    # too few judgments to tell, or not measured at all: can't tell is never "unpaid"
    assert got[SMALL].label == "too few judgments to tell"
    assert endings.records_payments(got[SMALL], AS_OF) is None
    assert endings.reading(got[SMALL], "open", dt.date(2019, 6, 1)) == "payoffs not checked"
    assert endings.reading(None, "open", dt.date(2019, 6, 1)) == "payoffs not checked"
    # the words are the ones the match output already writes
    assert debt_status.NOT_CHECKED == payoffs.NOT_CHECKED


def test_a_source_that_records_payments_still_says_unpaid(lake: Path) -> None:
    m = endings.measure(lake, [ENDS])[0]
    assert (m.judgments, m.ended, m.label) == (150, 30, "prints endings")
    assert endings.records_payments(m, AS_OF) is True
    assert endings.records_payments_since(m, AS_OF) == 2019
    assert endings.reading(m, "open", dt.date(2019, 6, 1), as_of=AS_OF) == "unpaid"
    assert endings.reading(m, "open", None, as_of=AS_OF) == "payoffs not checked"  # no date
    assert endings.reading(m, "paid", dt.date(2019, 6, 1), as_of=AS_OF) == "paid"  # stands


def test_payment_reading_rule() -> None:
    assert debt_status.payment_reading("open", True) == "unpaid"
    assert debt_status.payment_reading("open", True, partly_paid=True) == (
        "partly paid, balance not checked")  # fmt: skip
    assert debt_status.payment_reading("open", None, partly_paid=True) == debt_status.PARTLY_PAID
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
                    judgment_uid, 'satisfied' AS event, DATE '2018-12-31' AS event_date,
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
    day = dt.date(2018, 3, 1)
    assert endings.reading(never, "open", day, as_of=AS_OF) == "payoffs not checked"
    assert (ends.judgments, ends.ended) == (200, 50)
    assert endings.reading(ends, "open", day, as_of=AS_OF) == "unpaid"


def _years(**counts: tuple[int, int, int]) -> SourceEndings:
    """y2015=(judgments, ended, endings dated in that year), ..."""
    return SourceEndings("xx.test.made_up", {k[1:]: Year(judgments=j, ended=e, ended_in=d)
                                             for k, (j, e, d) in counts.items()})  # fmt: skip


def test_one_stray_ending_does_not_make_a_source_record_payments() -> None:
    m = _years(y2020=(27_799, 1, 1))  # one SATISFIED typo in a Butler-sized court
    assert endings.records_payments_since(m, AS_OF) is None
    assert endings.records_payments(m, AS_OF) is None  # sparse: can't tell, not "no"
    assert endings.reading(m, "open", dt.date(2020, 5, 1), as_of=AS_OF) == "payoffs not checked"
    few = _years(y2020=(100, 9, 9), y2021=(100, 9, 9))  # under DENSE_ENDED each year
    assert endings.reading(few, "open", dt.date(2021, 5, 1), as_of=AS_OF) == "payoffs not checked"
    thin = _years(y2020=(10_000, 400, 400))  # 4%: under DENSE_SHARE
    assert endings.reading(thin, "open", dt.date(2020, 5, 1), as_of=AS_OF) == "payoffs not checked"


def test_judgments_entered_before_endings_were_recorded_read_not_checked() -> None:
    # Dauphin-like: old entries partly ended, but endings dated before 2016 are rare
    m = _years(y2010=(1_000, 800, 9), y2015=(1_600, 1_000, 40), y2016=(1_700, 1_040, 101),
               y2017=(8_000, 2_000, 3_009), y2020=(6_400, 1_400, 2_000),
               y2025=(7_500, 100, 1_500), y2026=(6_400, 0, 600))  # fmt: skip
    assert endings.records_payments_since(m, AS_OF) == 2016
    for entered, said in (
        (dt.date(2010, 6, 1), "payoffs not checked"),
        (dt.date(2015, 12, 31), "payoffs not checked"),
        (dt.date(2016, 1, 1), "unpaid"),
        (dt.date(2026, 3, 1), "unpaid"),  # a young year, after 2016
        (dt.date(3026, 1, 1), "payoffs not checked"),
    ):  # typed wrong
        assert endings.reading(m, "open", entered, as_of=AS_OF) == said, entered
    # a sparse year after the start breaks the run: from the year after it only
    gap = _years(y2016=(1_000, 300, 300), y2018=(1_000, 2, 2), y2019=(1_000, 300, 300),
                 y2020=(1_000, 300, 300))  # fmt: skip
    assert endings.records_payments_since(gap, AS_OF) == 2019
    # only the young years are dense: can't tell yet
    young = _years(y2025=(1_000, 300, 300), y2026=(1_000, 300, 300))
    assert endings.records_payments_since(young, AS_OF) is None


def test_partly_paid_never_reads_plain_unpaid() -> None:
    m = _years(y2020=(1_000, 300, 300), y2021=(1_000, 300, 300))
    day = dt.date(2021, 2, 1)
    assert endings.reading(m, "open", day, as_of=AS_OF) == "unpaid"
    assert endings.reading(m, "open", day, partly_paid=True, as_of=AS_OF) == (
        "partly paid, balance not checked")  # fmt: skip
    assert endings.reading(None, "open", day, partly_paid=True) == debt_status.PARTLY_PAID
