"""Recorder indexes whose releases name the book/page they release: edge cases from an
adversarial review (bank_pools._recorded_claims). Invented names."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import pytest

from equity import bank_pools as bp
from tests.test_bank_pools import INDEX, _bank, _index, _run

D = date(2019, 1, 1)
LATER = date(2020, 5, 1)
# releases of other liens that print a book/page, so the county counts as linked
PAD = [(f"P{i}", [f"TESTOWNER PAD{i}"], LATER) for i in range(20)]
PAD_DESC = {f"P{i}": f"G/L 900/{i}" for i in range(20)}


def _county(lake: Path, mp: pytest.MonkeyPatch, judgments, releases, described) -> None:  # type: ignore[no-untyped-def]
    mp.setattr(bp, "LINKED_MIN", 3)
    _index(lake, judgments, [*releases, *PAD], {**described, **PAD_DESC})


def _rewrite(lake: Path, table: str, sql: str) -> None:
    f = lake / INDEX / table / "00000.parquet"
    con = duckdb.connect()
    con.execute(f"CREATE TABLE t AS SELECT * FROM read_parquet('{f}')")
    con.execute(sql)
    con.execute(f"COPY t TO '{f}' (FORMAT parquet)")


def _status(rows, docket_part: str = "") -> set[str]:  # type: ignore[no-untyped-def]
    return {r["status"] for r in rows if docket_part in r["docket"]}


# ---------- what cannot be checked is never open ----------


def test_a_judgment_with_no_filed_date_is_not_read_as_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lake = tmp_path / "lake"
    _county(lake, monkeypatch, [
        ("100", "ZORVAN BANK NA", "TESTOWNER ZERO", "judgment_lien", D),        # 10/100
        ("101", "ZORVAN BANK NA", "TESTOWNER ONE", "judgment_lien", None),      # 11/101, no date
    ], [("R1", ["TESTOWNER ONE", "ZORVAN BANK NA"], LATER)], {"R1": "G/L 11/101"})  # fmt: skip
    _, rows = _run(lake, min_open=1)
    # a release citing it and naming both parties exists; the code calls it open_on_record
    assert _status(rows, "11/101") != {"open_on_record"}


def test_a_judgment_that_prints_no_book_page_is_not_read_as_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lake = tmp_path / "lake"
    _county(lake, monkeypatch, [
        ("101", "ZORVAN BANK NA", "TESTOWNER ONE", "judgment_lien", D),
    ], [("R1", ["TESTOWNER ONE", "ZORVAN BANK NA"], LATER)], {"R1": "G/L 10/100"})  # fmt: skip
    _rewrite(lake, "judgment_lien_filing", "UPDATE t SET index_reference = 'instrument 101'")
    _, rows = _run(lake, min_open=1)
    # nothing can point at it, so 'no release points at it' proves nothing: should be cant_tell
    assert {r["status"] for r in rows} != {"open_on_record"}


def test_an_undated_release_citing_the_judgment_makes_it_unclear(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lake = tmp_path / "lake"
    _county(lake, monkeypatch, [
        ("101", "ZORVAN BANK NA", "TESTOWNER ONE", "judgment_lien", D),
    ], [("R1", ["TESTOWNER ONE", "ZORVAN BANK NA"], None)], {"R1": "G/L 10/100"})  # fmt: skip
    _, rows = _run(lake, min_open=1)
    # a release points at it and names its parties, only undated: at least unclear, never open
    assert {r["status"] for r in rows} != {"open_on_record"}


@pytest.mark.parametrize(
    "desc",
    ["PAID IN FULL 12/05/2019", "UNDIVIDED 1/2 INTEREST", "LOTS 12/13 BLOCK 4", "BAL $1,234/5 DUE"],
)
def test_dates_fractions_lots_and_amounts_do_not_make_a_county_linked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, desc: str
) -> None:
    lake = tmp_path / "lake"
    monkeypatch.setattr(bp, "LINKED_MIN", 3)
    _index(lake, [
        ("101", "ZORVAN BANK NA", "TESTOWNER ONE", "judgment_lien", D),
        ("102", "ZORVAN BANK NA", "TESTOWNER TWO", "judgment_lien", D),
    ], [(f"R{i}", [f"TESTOWNER X{i}"], LATER) for i in range(5)],
        {f"R{i}": desc for i in range(5)})  # fmt: skip
    banks, rows = _run(lake, min_open=1)
    # no release prints a lien's book/page: the county is not linked and must stay cant_tell
    assert _status(rows) == {"cant_tell"}, (desc, _status(rows))
    assert _bank(banks, "FDIC 1")["open_on_record"] == 0


def test_an_instrument_table_without_descriptions_reads_as_unlinked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lake = tmp_path / "lake"
    _county(
        lake, monkeypatch, [("101", "ZORVAN BANK NA", "TESTOWNER ONE", "judgment_lien", D)], [], {}
    )
    _rewrite(lake, "instrument", "ALTER TABLE t DROP COLUMN legal_desc_raw")
    # a lake fetched before legal_desc_raw was in NEED (fetch's ledger skips it), or a source
    # whose instrument lacks the column: should read as not linked, not raise
    _, rows = _run(lake, min_open=1)
    assert _status(rows) == {"cant_tell"}


# ---------- endings that are a choice, or a missing cite ----------


def test_a_release_naming_the_creditor_at_the_same_numbers_ends_it_a_kept_choice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lake = tmp_path / "lake"
    _county(lake, monkeypatch, [
        ("101", "ZORVAN BANK NA", "TESTOWNER ONE", "judgment_lien", D),  # JB 10/100
    ], [("R1", ["ZORVAN BANK NA", "TESTOWNER NINE"], LATER)],
        {"R1": "DOT 10/100"})  # another debtor's deed of trust, trust book 10 page 100  # fmt: skip
    _, rows = _run(lake, min_open=1)
    # Kept: a release naming the creditor that cites the judgment's book/page ends it, whatever
    # book word it prints. On the linked counties' data judgment and trust book numbers do not
    # overlap (Lewis JB 37-54 vs TDB 281-468; Mineral JUD 40-47 vs DOT 340-645; Wood's G/L is
    # one series), so no such collision was found.
    assert _status(rows) == {"ended"}


def test_a_release_between_the_parties_with_an_unread_cite_is_not_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lake = tmp_path / "lake"
    _county(lake, monkeypatch, [("101", "ZORVAN BANK NA", "TESTOWNER ONE", "judgment_lien", D)],
            [("R1", ["TESTOWNER ONE", "ZORVAN BANK NA"], LATER)],
            {"R1": "G/L 10-100"})  # fmt: skip
    _, rows = _run(lake, min_open=1)
    assert _status(rows) != {"open_on_record"}


def test_a_later_release_between_the_parties_citing_nothing_makes_it_unclear(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lake = tmp_path / "lake"
    _county(lake, monkeypatch, [("101", "ZORVAN BANK NA", "TESTOWNER ONE", "judgment_lien", D)],
            [("R1", ["TESTOWNER ONE", "ZORVAN BANK NA"], LATER)],
            {"R1": "RELEASE - INST# 101"})  # fmt: skip
    _, rows = _run(lake, min_open=1)
    (r,) = rows
    assert r["release_same_parties"] is True
    assert r["status"] == "unclear"


# ---------- checks that held up (these pass) ----------


def test_holds_leading_zeros_several_refs_and_a_dated_description(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lake = tmp_path / "lake"
    _county(lake, monkeypatch, [
        ("101", "ZORVAN BANK NA", "TESTOWNER ONE", "judgment_lien", D),   # 10/100
        ("102", "ZORVAN BANK NA", "TESTOWNER TWO", "judgment_lien", D),   # 11/101
        ("103", "ZORVAN BANK NA", "TESTOWNER THREE", "judgment_lien", D),  # 12/102
    ], [
        ("R1", ["TESTOWNER ONE"], LATER),
        ("R2", ["TESTOWNER NINE"], LATER),
    ], {
        "R1": "G/L 0010/00100 & G/L 11/101 DATED 12/05/2019",  # names ONE only
        "R2": "$1,234/5 G/L 12/1020",  # neither 12/102 nor a real ref to it
    })  # fmt: skip
    _, rows = _run(lake, min_open=1)
    got = {r["docket"]: r["status"] for r in rows}
    assert got == {"10/100": "ended", "11/101": "unclear", "12/102": "open_on_record"}


def test_holds_debtor_also_listed_as_creditor_and_two_creditors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lake = tmp_path / "lake"
    _county(lake, monkeypatch, [
        ("101", "ZORVAN BANK NA|TESTOWNER ONE", "TESTOWNER ONE", "judgment_lien", D),
        ("102", "ZORVAN BANK NA|TELLMAR STATE BANK", "TESTOWNER TWO", "judgment_lien", D),
    ], [
        ("R1", ["TESTOWNER ONE"], LATER),
        ("R2", ["TELLMAR STATE BANK"], LATER),
    ], {"R1": "G/L 10/100", "R2": "G/L 11/101"})  # fmt: skip
    _, rows = _run(lake, min_open=1)
    assert {r["docket"]: r["status"] for r in rows} == {"10/100": "ended", "11/101": "ended"}


def test_holds_held_judgment_in_a_linked_county_is_left_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lake = tmp_path / "lake"
    _county(
        lake, monkeypatch, [("101", "ZORVAN BANK NA", "TESTOWNER ONE", "judgment_lien", D)], [], {}
    )
    held = bp.Held({("WV", "TESTCO", k) for k in bp._forms("10/100", "WV")})
    banks, rows = _run(lake, held=held, min_open=1)
    assert rows == [] and _bank(banks, "FDIC 1")["held_already"] == 1
