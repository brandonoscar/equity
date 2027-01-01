"""Payoffs that cite nothing, tied to their mortgages in the index (equity.matching.payoff_links).
Made-up records only."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import search_index
from equity.claim_package import _open_mortgages_on
from equity.forensic import priority_stack
from equity.matching import payoff_links, recorded_again
from equity.title_report import _payoff_note, _release

SID = "pa.test.recorder_index"
SPEC = {SID: {"payoff": ["SATP"], "partial": ["REL MTG"]}}
LOT = "42999-1"
OWNER, BANK, MERS = "TESTOWNER ALPHA", "TESTBANK ONE NA", "MERS"


@pytest.fixture
def con(tmp_path: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    c = search_index.connect(tmp_path / "i.duckdb")
    yield c
    c.close()


def add(con: duckdb.DuckDBPyConnection, uid: str, kind: str, on: str, side: dict[str, str],
        lot: str = LOT, raw: str | None = None) -> None:  # fmt: skip
    raw = raw or {"MORTGAGE": "MTG", "RELEASE": "SATP", "ASSIGNMENT": "ASG MTG"}[kind]
    con.execute("INSERT INTO instruments VALUES (?, ?, ?, ?, ?, 1000, NULL, NULL)",
                [SID, uid, kind, raw, on])  # fmt: skip
    con.execute("INSERT INTO instrument_parcels (source_id, instrument_uid, parcel_uid) "
                "VALUES (?, ?, ?)", [SID, uid, lot])  # fmt: skip
    for role, name in side.items():
        con.execute("INSERT INTO names (source_id, party_id, raw_name, name_key) "
                    "VALUES (?, ?, ?, name_key(?))",
                    [SID, f"{uid}-{role}", name, name])  # fmt: skip
        con.execute("INSERT INTO instrument_parties VALUES (?, ?, ?, ?)",
                    [SID, uid, f"{uid}-{role}", role])  # fmt: skip


def loan(con: Any, uid: str, on: str, lender: str = BANK, who: str = OWNER, **kw: Any) -> None:
    add(con, uid, "MORTGAGE", on, {"borrower": who, "lender": lender}, **kw)


def payoff(con: Any, uid: str, on: str, lender: str = BANK, who: str = OWNER, **kw: Any) -> None:
    add(con, uid, "RELEASE", on, {"borrower": who, "lender": lender}, **kw)


def links(con: duckdb.DuckDBPyConnection) -> dict[str, tuple[Any, ...]]:
    payoff_links.apply_to_index(con, SPEC)
    return {r[0]: r[1:] for r in con.execute(
        "SELECT mortgage_uid, status, release_uid, basis FROM payoff_links"
    ).fetchall()}  # fmt: skip


def closed(con: duckdb.DuckDBPyConnection) -> set[tuple[Any, ...]]:
    return set(con.execute("SELECT to_uid, from_uid FROM instrument_refs "
                           "WHERE ref_type = 'releases'").fetchall())  # fmt: skip


def test_the_lender_the_assignee_and_mers_close_a_loan(con: duckdb.DuckDBPyConnection) -> None:
    loan(con, "m1", "2020-01-02")
    payoff(con, "r1", "2022-01-02")
    loan(con, "m2", "2020-01-02", lot="42999-2")
    parties = {"assignor": BANK, "assignee": "TESTFUND TWO LLC"}
    add(con, "a2", "ASSIGNMENT", "2020-02-02", parties, lot="42999-2")
    again = {"assignor": "TESTFUND TWO LLC", "assignee": "TESTHOLDER THREE LP"}
    add(con, "a3", "ASSIGNMENT", "2021-02-02", again, lot="42999-2")
    payoff(con, "r2", "2022-01-02", lender="TESTHOLDER THREE LP", lot="42999-2")
    loan(con, "m3", "2020-01-02", lender=MERS, lot="42999-3")
    long = "MORTGAGE ELECTRONIC REGISTRATION SYSTEMS INC"
    payoff(con, "r3", "2022-01-02", lender=long, lot="42999-3")
    loan(con, "m4", "2020-01-02", lender="TESTCU", lot="42999-4")  # a one-word lender
    payoff(con, "r4", "2022-01-02", lender="TESTCU", lot="42999-4")
    assert links(con) == {
        "m1": ("paid", "r1", "lender"),
        "m2": ("paid", "r2", "assignee"),
        "m3": ("paid", "r3", "mers"),
        "m4": ("paid", "r4", "lender"),
    }
    assert closed(con) == {("m1", "r1"), ("m2", "r2"), ("m3", "r3"), ("m4", "r4")}


def test_an_assignment_must_follow_the_loan_and_come_from_its_holder(
    con: duckdb.DuckDBPyConnection,
) -> None:
    loan(con, "m1", "2020-01-02")
    add(con, "a0", "ASSIGNMENT", "2019-01-02", {"assignor": BANK, "assignee": "TESTFUND TWO LLC"})
    add(con, "a1", "ASSIGNMENT", "2021-01-02",
        {"assignor": "TESTOTHER BANK", "assignee": "TESTFUND TWO LLC"})  # fmt: skip
    payoff(con, "r1", "2022-01-02", lender="TESTFUND TWO LLC")
    assert links(con) == {} and closed(con) == set()


def test_what_never_ties(con: duckdb.DuckDBPyConnection) -> None:
    """Another borrower, another parcel, another lender, a payoff before the loan, a one-word
    borrower and a partial release: no row and nothing closed."""
    loan(con, "m1", "2020-01-02")
    payoff(con, "r1", "2022-01-02", who="TESTOWNER BETA")
    payoff(con, "r2", "2022-01-02", lot="42999-2")
    payoff(con, "r3", "2022-01-02", lender="OTHERLENDER ZETA")
    payoff(con, "r4", "2019-01-02")
    payoff(con, "r5", "2022-01-02", raw="REL MTG")
    loan(con, "m6", "2020-01-02", who="TESTOWNER", lot="42999-6")
    payoff(con, "r6", "2022-01-02", who="TESTOWNER", lot="42999-6")
    assert links(con) == {} and closed(con) == set()


def test_uncertain_fits_are_named_and_stay_open(con: duckdb.DuckDBPyConnection) -> None:
    # two loans, one payoff: which one is unknown, whatever the dates
    loan(con, "m1", "2018-01-02")
    loan(con, "m2", "2021-01-02")
    payoff(con, "r1", "2022-01-02")
    # days after a refinance: the payoff is more likely the older, unloaded loan's
    loan(con, "m3", "2021-01-02", lot="42999-3")
    payoff(con, "r3", "2021-01-20", lot="42999-3")
    # MERS on one side only
    loan(con, "m4", "2020-01-02", lot="42999-4")
    payoff(con, "r4", "2022-01-02", lender=MERS, lot="42999-4")
    got = links(con)
    assert got == {
        "m1": ("one_of_n", None, "lender"),
        "m2": ("one_of_n", None, "lender"),
        "m3": ("recent_loan", None, "doubt"),
        "m4": ("likely_paid", "r4", "doubt"),
    }
    assert closed(con) == set()


def test_a_payoff_under_90_days_is_not_this_loans(con: duckdb.DuckDBPyConnection) -> None:
    loan(con, "m1", "2021-01-01")
    payoff(con, "r1", "2021-03-31")  # 89 days
    loan(con, "m2", "2021-01-01", lot="42999-2")
    payoff(con, "r2", "2021-04-01", lot="42999-2")  # 90 days
    assert {k: v[0] for k, v in links(con).items()} == {"m1": "recent_loan", "m2": "paid"}


def test_a_purchase_on_record_and_a_suffix_count(con: duckdb.DuckDBPyConnection) -> None:
    """The shared rule's own checks get this source's deeds and printed suffixes."""
    # bought by a recorded deed, one loan ever: a payoff by an unshown holder closes it
    add(con, "d1", "DEED", "2020-01-02", {"grantor": "TESTSELLER GAMMA", "grantee": OWNER},
        raw="DEED")  # fmt: skip
    loan(con, "m1", "2020-01-02")
    payoff(con, "r1", "2022-01-02", lender=MERS)
    # the purchase does not let a payoff that comes this soon close the loan
    add(con, "d3", "DEED", "2020-01-02", {"grantor": "TESTSELLER GAMMA", "grantee": OWNER},
        lot="42999-3", raw="DEED")  # fmt: skip
    loan(con, "m3", "2020-01-02", lot="42999-3")
    payoff(con, "r3", "2020-03-20", lot="42999-3")
    # a father's payoff and a son's loan
    loan(con, "m2", "2020-01-02", who="TESTOWNER DELTA JR", lot="42999-2")
    payoff(con, "r2", "2022-01-02", who="TESTOWNER DELTA SR", lot="42999-2")
    assert links(con) == {
        "m1": ("paid", "r1", "purchase"), "m3": ("recent_loan", None, "lender")}  # fmt: skip


def test_a_doubtful_payoff_never_helps_close_a_loan(con: duckdb.DuckDBPyConnection) -> None:
    """Two loans, one good payoff and one days after both: only one is known to be paid."""
    loan(con, "m1", "2018-01-02")
    loan(con, "m2", "2018-01-02")
    payoff(con, "r1", "2018-01-12")
    payoff(con, "r2", "2023-01-02")
    assert {k: v[:2] for k, v in links(con).items()} == {
        "m1": ("one_of_n", None), "m2": ("one_of_n", None)}  # fmt: skip
    assert closed(con) == set()


def test_a_payoff_too_soon_closes_no_other_loan_even_with_the_purchase_on_record(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """The shared rule trusts an early payoff when the deed is loaded; it must not push here."""
    deed = {"grantor": "TESTSELLER GAMMA", "grantee": OWNER}
    # one good payoff, two loans
    add(con, "d1", "DEED", "2018-01-02", deed, raw="DEED")
    loan(con, "m1", "2018-01-02")
    loan(con, "m2", "2018-01-02")
    payoff(con, "r1", "2018-03-05")
    payoff(con, "r2", "2023-01-02")
    # the early payoff would take the second loan and leave the later one the first
    two = "42999-2"
    add(con, "d3", "DEED", "2018-01-02", deed, lot=two, raw="DEED")
    loan(con, "m3", "2018-01-02", lot=two)
    loan(con, "m4", "2020-01-02", lot=two)
    con.execute("INSERT INTO names (source_id, party_id, raw_name, name_key) "
                "VALUES (?, 'm4-second', 'TESTCU ZETA', name_key('TESTCU ZETA'))",
                [SID])  # fmt: skip
    con.execute("INSERT INTO instrument_parties VALUES (?, 'm4', 'm4-second', 'lender')", [SID])
    payoff(con, "r3", "2020-03-12", lender="TESTCU ZETA", lot=two)
    payoff(con, "r4", "2023-01-02", lot=two)
    assert {k: v[0] for k, v in links(con).items()} == dict.fromkeys(
        ("m1", "m2", "m3", "m4"), "one_of_n")  # fmt: skip
    assert closed(con) == set()


def test_a_payoff_is_not_named_when_a_doubtful_one_could_be_it(
    con: duckdb.DuckDBPyConnection,
) -> None:
    loan(con, "m1", "2018-01-02")
    payoff(con, "r1", "2018-01-12")
    payoff(con, "r2", "2023-01-02")
    assert links(con) == {"m1": ("paid", None, "lender")}


def test_the_rows_travel_with_a_shared_index_and_go_with_their_source() -> None:
    """Without payoff_links a pulled index would take the rule's references for citations."""
    assert "payoff_links" in search_index.TABLES


def test_a_reindexed_source_keeps_a_citation_the_rule_had_guessed(
    con: duckdb.DuckDBPyConnection,
) -> None:
    class Empty:
        def files(self, *_a: Any) -> list[str]:
            return []

        def tables(self, *_a: Any) -> set[str]:
            return set()

    loan(con, "m1", "2018-01-02")
    payoff(con, "r1", "2023-01-02")
    before = search_index._payoffs_mark(con)
    links(con)
    assert search_index._payoffs_mark(con) != before
    search_index.index_source(con, Empty(), SID)
    assert con.execute("SELECT count(*) FROM payoff_links").fetchone() == (0,)
    con.execute("INSERT INTO instrument_refs VALUES (?, 'r1', 'm1', 'releases')", [SID])
    payoff_links.apply_to_index(con, {})
    assert closed(con) == {("m1", "r1")}


def test_two_loans_and_two_payoffs_close_both_without_naming_which(
    con: duckdb.DuckDBPyConnection,
) -> None:
    for uid in ("m1", "m2"):
        loan(con, uid, "2018-01-02")
    for uid in ("r1", "r2"):
        payoff(con, uid, "2022-01-02")
    assert links(con) == {"m1": ("paid", None, "lender"), "m2": ("paid", None, "lender")}
    assert closed(con) == {("m1", None), ("m2", None)}
    now = {d["instrument_uid"]: d for d in priority_stack(con, LOT)["encumbrances"]}
    assert all(d["released"] for d in now.values())
    con.execute("UPDATE payoff_links SET last_on = '2022-06-01'")  # the payoffs months apart
    want = {"2021-01-01": (False, None, 2), "2022-03-01": (False, "date_unknown", 2),
            "2022-06-01": (True, "released_parties", 0)}  # fmt: skip
    for day, (released, status, still_open) in want.items():
        on = date.fromisoformat(day)
        for d in priority_stack(con, LOT, as_of=on)["encumbrances"]:
            assert (d["released"], (d["release_link"] or {}).get("status")) == (released, status)
            if released:
                assert _release(d, {"as_of": day}) == "recorded by 2022-06-01"
        got = _open_mortgages_on(con, LOT, on, {LOT[:5]: True})
        assert len(got["mortgages"]) == still_open


def test_a_second_run_changes_nothing_and_a_citation_wins(con: duckdb.DuckDBPyConnection) -> None:
    loan(con, "m1", "2020-01-02")
    payoff(con, "r1", "2022-01-02")
    loan(con, "m2", "2020-01-02")
    payoff(con, "r2", "2022-01-02")
    con.execute("INSERT INTO instrument_refs VALUES (?, 'r1', 'm1', 'releases')", [SID])
    first = links(con)
    assert first == {"m2": ("paid", "r2", "lender")}
    assert links(con) == first and closed(con) == {("m1", "r1"), ("m2", "r2")}
    assert con.execute("SELECT count(*) FROM instrument_refs").fetchone() == (2,)
    # the source taken out of the config: what the rule wrote goes, the citation stays
    payoff_links.apply_to_index(con, {})
    assert closed(con) == {("m1", "r1")}
    assert con.execute("SELECT count(*) FROM payoff_links").fetchone() == (0,)
    links(con)
    # a payoff gone from the source: its row goes too
    con.execute("DELETE FROM instruments WHERE instrument_uid = 'r2'")
    assert links(con) == {} and closed(con) == {("m1", "r1")}


def test_readers_show_the_reason_and_the_date(con: duckdb.DuckDBPyConnection) -> None:
    loan(con, "m1", "2018-01-02")
    payoff(con, "r1", "2022-01-02")
    loan(con, "m2", "2022-01-02", lender="TESTCU")
    payoff(con, "r2", "2022-01-20", lender="TESTCU")
    con.execute("INSERT INTO parcel_values VALUES (?, ?, 2024, 100000, NULL, NULL)", [SID, LOT])
    links(con)
    docs = {d["instrument_uid"]: d for d in priority_stack(con, LOT)["encumbrances"]}
    assert docs["m1"]["released"] and docs["m1"]["release_status"] == "released_by_parties"
    assert not docs["m2"]["released"]
    assert _payoff_note(docs["m1"]) == " (paid, by matching parties)"
    assert "still counted open" in _payoff_note(docs["m2"])
    assert _payoff_note({"release_link": None}) == ""
    then = {d["instrument_uid"]: d for d in priority_stack(
        con, LOT, as_of=date(2022, 1, 1))["encumbrances"]}  # fmt: skip
    assert not then["m1"]["released"] and then["m1"]["release_link"] is None
    row = con.execute("SELECT mortgages, open_mortgages, open_mortgages_maybe_paid "
                      "FROM v_parcel_equity WHERE parcel_uid = ?", [LOT]).fetchone()  # fmt: skip
    assert row == (2, 1, 1)


def test_one_of_several_payoffs_has_its_dates_in_the_readers(
    con: duckdb.DuckDBPyConnection,
) -> None:
    loan(con, "m1", "2018-01-02")
    payoff(con, "r1", "2020-01-02")
    payoff(con, "r2", "2021-01-02")
    links(con)

    def at(on: date) -> tuple[bool, str]:
        (m1,) = priority_stack(con, LOT, as_of=on)["encumbrances"]
        return m1["released"], _release(m1, {"as_of": on.isoformat()})

    assert at(date(2019, 6, 1)) == (False, "recorded 2021-01-02, after 2019-06-01")
    assert at(date(2020, 6, 1)) == (False, "recorded 2021-01-02, after 2020-06-01")
    assert at(date(2021, 6, 1)) == (True, "recorded by 2021-01-02")


def test_unnamed_payoffs_do_not_close_a_correction_recorded_after_them(
    con: duckdb.DuckDBPyConnection,
) -> None:
    loan(con, "m1", "2018-01-02")
    loan(con, "m2", "2018-01-02")
    payoff(con, "r1", "2020-01-02")
    payoff(con, "r2", "2020-01-02")
    loan(con, "m3", "2021-01-02", raw="CORR MTG")
    assert set(links(con)) == {"m1", "m2"}
    docs = {d["instrument_uid"]: d["released"] for d in priority_stack(con, LOT)["encumbrances"]}
    assert docs == {"m1": True, "m2": True, "m3": False}


def test_a_partial_release_does_not_close_a_loan_in_the_stack(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """The lot rule for other sources reads any RELEASE; a covered source's stack does not."""
    loan(con, "m1", "2018-01-02")
    payoff(con, "r1", "2022-01-02", raw="REL MTG")
    loan(con, "m2", "2018-01-02", lot="42999-2")
    payoff(con, "r2", "2022-01-02", lot="42999-2")
    links(con)
    (m1,) = priority_stack(con, LOT)["encumbrances"]
    assert not m1["released"] and m1["release_link"] is None


def test_the_shipped_config_and_its_checks(tmp_path: Path) -> None:
    dauphin = payoff_links.load_config()["pa.dauphin.recorder_index"]
    assert "REL MTG" in dauphin["partial"] and "REL MTG" not in dauphin["payoff"]
    for body in ("payoff: []", "payoff: [A]\n    partial: [A]", "payoff: [1]"):
        f = tmp_path / "c.yaml"
        f.write_text(f"sources:\n  x.y:\n    {body}\n")
        with pytest.raises(ValueError, match=r"x\.y"):
            payoff_links.load_config(f)
    assert recorded_again.load_sources() == ["pa.dauphin.recorder_index"]
    f.write_text("recorded_again: pa.x")
    with pytest.raises(ValueError, match="source ids"):
        recorded_again.load_sources(f)


@pytest.mark.parametrize(
    ("on_loan", "on_payoff", "tied"),
    [
        ("TESTOWNER, SOENCER B", "TESTOWNER, SPENCER B", True),  # one letter
        ("TESTOWNER, DOANLD D", "TESTOWNER, DONALD D", True),  # two letters swapped
        ("TESTOWNER, RALPH C", "TESTOWNER, RALPH", True),  # an initial left out
        ("TESTOWNER, LEE W.", "TESTOWNER, LEE WILLIAM", True),  # an initial spelled out
        ("TESTOWNER, PAT BY AIF", "TESTOWNER, PAT", True),  # signed by an attorney in fact
        ("TESTOWNER FAMILY TRUST BY TR", "TESTOWNER FAMILY TRUST", True),  # by a trustee
        ("TESTOWNER & SONS, L.P.", "TESTOWNER & SONS LP", True),
        ("TESTOWNER RE L.L.C.", "TESTOWNER RE LLC", True),
        ("TESTOWNER REALTY LIMITED LIABILITY COMPANY", "TESTOWNER REALTY, LLC", True),
        ("TESTOWNER REALTY LTD LIABILITY CO", "TESTOWNER REALTY, LLC", True),
        ("TESTOWNER REALTY, LLC", "TESTOWNER REALTY", True),  # the form left out
        ("TESTOWNER REALTY", "TESTOWNER REALTY, INC.", True),
        ("TESTOWNER REALTY CORP.", "TESTOWNER REALTY CORPORATION", True),
        ("TESTOWNER REALTY, LLC", "TESTOWNER REALTY, LP", False),  # two companies
        ("TESTOWNER REALTY, INC.", "TESTOWNER REALTY, LLC", False),
        ("TESTOWNER PAT LLC", "TESTOWNER, PAT", False),  # the company and the person
        ("PAT TESTOWNER LLC", "PAT TESTOWNER", False),  # the same, printed with no comma
        ("TESTOWNER, PAT L P", "TESTOWNER, PAT LP", False),  # initials, not a partnership
        ("TESTOWNER, PAT L.P.", "TESTOWNER, PAT L P", True),
        ("TESTOWNER REALTY L.P.", "TESTOWNER REALTY L P", True),
        ("TESTOWNER REALTY, L.L.P.", "TESTOWNER REALTY L L P", True),
        ("TESTOWNER, JAMES G", "TESTOWNER, JAMES H", False),  # two initials: maybe two people
        ("TESTOWNER, LEE W.", "TESTOWNER, LEE THOMAS", False),
        ("TESTOWNER, JANE", "TESTOWNER, JOHN", False),
        ("TESTOWNER, AMY", "TESTOWNER, AMI", False),  # too short a word to tell
        ("TESTOWNER, PAT JR", "TESTOWNER, PAT L SR", False),  # father and son
    ],
)
def test_a_borrower_printed_a_letter_or_an_initial_off(
    con: duckdb.DuckDBPyConnection, on_loan: str, on_payoff: str, tied: bool
) -> None:
    loan(con, "m1", "2020-01-02", who=on_loan)
    payoff(con, "r1", "2022-01-02", who=on_payoff)
    assert links(con) == ({"m1": ("paid", "r1", "lender")} if tied else {})


def test_a_near_name_is_not_used_where_the_exact_borrower_has_a_loan(
    con: duckdb.DuckDBPyConnection,
) -> None:
    loan(con, "m1", "2018-01-02", who="TESTOWNER, RALPH C")
    loan(con, "m2", "2019-01-02", who="TESTOWNER, RALPH")
    payoff(con, "r1", "2022-01-02", who="TESTOWNER, RALPH")
    assert links(con) == {"m2": ("paid", "r1", "lender")}


def test_a_near_name_still_needs_the_lender_and_the_parcel(con: duckdb.DuckDBPyConnection) -> None:
    loan(con, "m1", "2020-01-02", who="TESTOWNER, RALPH C")
    payoff(con, "r1", "2022-01-02", who="TESTOWNER, RALPH", lender="OTHERLENDER ZETA")
    payoff(con, "r2", "2022-01-02", who="TESTOWNER, RALPH", lot="42999-2")
    assert closed(con) == set()


def test_a_near_name_fitting_two_loans_names_neither(con: duckdb.DuckDBPyConnection) -> None:
    loan(con, "m1", "2018-01-02", who="TESTOWNER, RALPH C")
    loan(con, "m2", "2019-01-02", who="TESTOWNER, RALPH D")
    payoff(con, "r1", "2022-01-02", who="TESTOWNER, RALPH")
    assert {k: v[0] for k, v in links(con).items()} == {"m1": "one_of_n", "m2": "one_of_n"}
    assert closed(con) == set()


@pytest.mark.parametrize(
    ("lender", "paid_by", "on", "tied"),
    [
        ("CENTRIC BANK", "FIRST COMMONWEALTH BANK", "2023-03-01", True),
        ("CENTRIC BANK", "FIRST COMMONWEALTH BANK", "2023-01-30", False),  # the day before
        ("FIRST COMMONWEALTH BANK", "CENTRIC BANK", "2023-03-01", False),  # never backwards
        ("GRATZ BANK", "BURKE & HERBERT BANK & TRUST COMPANY", "2026-06-01", True),  # two steps
        ("GRATZ BANK", "BURKE & HERBERT BANK & TRUST COMPANY", "2026-04-01", False),
        ("PSECU", "PENNSYLVANIA STATE EMPLOYEES CREDIT UNION", "2021-01-02", True),
        ("PENNSYLVANIA STATE EMPLOYEES CREDIT UNION", "PSECU", "2021-01-02", True),
        ("NOAH BANK", "NAOH BANK", "2021-01-02", True),  # two letters swapped
        ("TESTLENDER, SUSAN M.", "TESTLENDRE, SUSAN M.", "2021-01-02", True),
        ("TESTLENDER, SUSAN M.", "TESTLENDER, SUSAN K.", "2021-01-02", False),
        ("TESTNORTH BANK", "TESTSOUTH BANK", "2021-01-02", False),
    ],
)
def test_a_lender_under_another_name(
    con: duckdb.DuckDBPyConnection, lender: str, paid_by: str, on: str, tied: bool
) -> None:
    loan(con, "m1", "2020-01-02", lender=lender)
    payoff(con, "r1", on, lender=paid_by)
    assert closed(con) == set()
    links(con)
    assert closed(con) == ({("m1", "r1")} if tied else set())


def test_a_new_banks_payoff_may_be_its_own_loans(con: duckdb.DuckDBPyConnection) -> None:
    """After a merger one payoff fits the old bank's loan and the new bank's: neither closes."""
    loan(con, "m1", "2020-01-02", lender="CENTRIC BANK")
    loan(con, "m2", "2023-02-02", lender="FIRST COMMONWEALTH BANK")
    payoff(con, "r1", "2024-01-02", lender="FIRST COMMONWEALTH BANK")
    assert {k: v[0] for k, v in links(con).items()} == {"m1": "one_of_n", "m2": "one_of_n"}


def test_every_bank_taken_over_has_its_day_and_source(tmp_path: Path) -> None:
    heirs = payoff_links.load_heirs()
    assert ("RIVERVIEW BANK", "MID PENN BANK", date(2021, 11, 30)) in heirs
    bad = tmp_path / "s.yaml"
    bad.write_text("successors: [{was: [A], now: [B], from_day: soon, source: x}]\nsame: []")
    with pytest.raises(ValueError, match="a date"):
        payoff_links.load_heirs(bad)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("TESTOWNER, JOAN", "TESTOWNER, JOHN"),
        ("TESTOWNER, PAUL R", "TESTOWNER, PAULA R"),
        ("1141 TESTSTREET LLC", "1142 TESTSTREET LLC"),
        ("TESTOWNER HOLDINGS 2018 LLC", "TESTOWNER HOLDINGS 2019 LLC"),
        ("TESTOWNER PROPERTIES 2 LLC", "TESTOWNER PROPERTIES LLC"),
        ("TESTOWNER PROPERTIES A LLC", "TESTOWNER PROPERTIES LLC"),
    ],
)
def test_names_that_look_near_and_are_not(con: duckdb.DuckDBPyConnection, a: str, b: str) -> None:
    loan(con, "m1", "2020-01-02", who=a)
    payoff(con, "r1", "2022-01-02", who=b)
    assert links(con) == {}


def test_a_form_left_out_is_a_doubt_when_two_companies_fit(
    con: duckdb.DuckDBPyConnection,
) -> None:
    loan(con, "m1", "2020-01-02", who="TESTOWNER REALTY, LLC")
    loan(con, "m2", "2020-01-02", who="TESTOWNER REALTY, INC.")
    payoff(con, "r1", "2022-01-02", who="TESTOWNER REALTY")
    links(con)
    assert closed(con) == set()


def test_a_loan_recorded_twice_is_ahead_of_a_judgment_once(
    con: duckdb.DuckDBPyConnection, monkeypatch: pytest.MonkeyPatch
) -> None:
    con.execute("INSERT INTO sources VALUES (?, 'PA', '1', now(), '{}')", [SID])
    con.execute("INSERT INTO parcels (source_id, parcel_uid) VALUES (?, ?)", [SID, LOT])
    con.execute("INSERT INTO parcel_values (source_id, parcel_uid, tax_year, appraised_total) "
                "VALUES (?, ?, 2025, 1000000)", [SID, LOT])  # fmt: skip
    loan(con, "m1", "2020-02-20", lender=MERS)
    loan(con, "m2", "2020-04-20", lender=MERS)
    con.execute("UPDATE instruments SET amount = 99500")
    add(con, "j1", "JUDGMENT_LIEN", "2021-01-02",
        {"debtor": OWNER, "creditor": "TESTCREDITOR GAMMA"}, raw="JUDG")  # fmt: skip
    con.execute("INSERT INTO owners (source_id, parcel_uid, party_id) VALUES (?, ?, 'j1-debtor')",
                [SID, LOT])  # fmt: skip
    monkeypatch.setattr(payoff_links, "load_config", lambda: SPEC)
    before = search_index._payoffs_mark(con)
    monkeypatch.setattr(recorded_again, "load_sources", lambda: [SID])
    search_index.compact(con)
    assert search_index._payoffs_mark(con) != before  # refresh compacts and shares the change
    assert con.execute("SELECT net_equity_known, equity_behind_lien FROM leads").fetchall() == [
        (900500, 900500)]  # fmt: skip
    assert con.execute("SELECT senior_known, equity_behind_lien FROM judgments_ranked "
                       ).fetchall() == [(99500, 900500)]  # fmt: skip
    at = priority_stack(con, LOT, lien="j1")["position"]
    assert (at["senior_amount_known"], at["equity_behind_lien"]) == (99500, 900500)


def test_a_loan_recorded_twice_counts_once_in_the_parcel_readers(
    con: duckdb.DuckDBPyConnection,
) -> None:
    con.execute("INSERT INTO sources VALUES (?, 'PA', '1', now(), '{}')", [SID])
    con.execute("INSERT INTO parcel_values (source_id, parcel_uid, tax_year, appraised_total) "
                "VALUES (?, ?, 2025, 900000)", [SID, LOT])  # fmt: skip
    loan(con, "m1", "2020-01-02")
    loan(con, "m2", "2020-01-20")
    loan(con, "m3", "2020-06-01")  # a whole thousand, months later: another loan
    con.execute("UPDATE instruments SET amount = 150000")

    def equity() -> Any:
        return con.execute("SELECT mortgages, open_mortgages, open_principal, oldest_open_on "
                           "FROM v_parcel_equity").fetchone()  # fmt: skip

    def claim() -> set[str]:
        found = _open_mortgages_on(con, LOT, date(2021, 1, 1), {LOT[:5]: True})["mortgages"]
        return {m["ref"] for m in found}

    assert equity() == (3, 3, 450000, date(2020, 1, 2)) and len(claim()) == 3
    assert recorded_again.apply_to_index(con, [SID]) == {SID: 1}
    assert recorded_again.apply_to_index(con, [SID]) == {SID: 1}  # a second run adds nothing
    assert con.execute("SELECT from_uid, to_uid FROM instrument_refs").fetchall() == [("m2", "m1")]
    assert equity() == (3, 2, 300000, date(2020, 1, 2))
    assert claim() == {f"{SID}:m1", f"{SID}:m3"}
    debts = priority_stack(con, LOT)["mortgage_debts"]
    assert (debts["principal_known"], debts["principal_papers"]) == (300000, 450000)
    # a payoff found for the first paper: the pair is no longer two open papers
    con.execute("INSERT INTO instrument_refs (source_id, from_uid, to_uid, ref_type) "
                "VALUES (?, 'r1', 'm1', 'releases')", [SID])  # fmt: skip
    assert recorded_again.apply_to_index(con, [SID]) == {}
    assert recorded_again.apply_to_index(con, []) == {}


@pytest.mark.parametrize(("a", "b"), [("CITY BANK", "CITI BANK"), ("UNITED BANK", "UNITEK BANK"),
                                      ("M&T BANK", "T BANK")])  # fmt: skip
def test_lenders_that_share_only_a_common_word(
    con: duckdb.DuckDBPyConnection, a: str, b: str
) -> None:
    loan(con, "m1", "2020-01-02", lender=a)
    payoff(con, "r1", "2022-01-02", lender=b)
    links(con)
    assert closed(con) == set()


def test_a_near_payoff_never_closes_a_second_loan_by_counting(
    con: duckdb.DuckDBPyConnection,
) -> None:
    loan(con, "m1", "2018-01-02", who="TESTOWNER, SPENCER")
    loan(con, "m2", "2020-01-02", who="TESTOWNER, SPENCER")
    payoff(con, "r1", "2022-01-02", who="TESTOWNER, SPENCER")
    payoff(con, "r2", "2022-03-02", who="TESTOWNER, SPENCRE")
    links(con)
    assert closed(con) == set()


def test_one_assignment_that_names_no_loan_closes_at_most_one(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """A lender with many loans on a parcel (a timeshare) assigns one; which one is unknown."""
    lender = "TESTRESORT CORPORATION"
    for i in range(4):
        loan(con, f"m{i}", f"202{i}-01-02", lender=lender)
        payoff(con, f"r{i}", f"2024-0{i + 5}-02", lender="TESTBANK TWO NA")
    give = {"assignor": lender + " BY AIF", "assignee": "TESTBANK TWO NA"}
    add(con, "a1", "ASSIGNMENT", "2024-01-05", give)
    links(con)
    assert closed(con) == set()


def test_an_assignment_signed_by_an_attorney_in_fact(con: duckdb.DuckDBPyConnection) -> None:
    loan(con, "m1", "2020-01-02")
    give = {"assignor": BANK + " BY AIF", "assignee": "TESTBANK TWO NA"}
    add(con, "a1", "ASSIGNMENT", "2021-01-05", give)
    payoff(con, "r1", "2022-01-02", lender="TESTBANK TWO NA BY AIF")
    assert links(con) == {"m1": ("paid", "r1", "assignee")}


def repeats(con: duckdb.DuckDBPyConnection) -> dict[str, tuple[Any, ...]]:
    """What an index build runs: the payoffs, the loans recorded twice, the payoffs again."""
    payoff_links.apply_to_index(con, SPEC)
    recorded_again.apply_to_index(con, [SID])
    payoff_links.close_repeats(con, SPEC)
    return {r[0]: r[1:] for r in con.execute(
        "SELECT mortgage_uid, status, release_uid FROM payoff_links ORDER BY 1"
    ).fetchall()}  # fmt: skip


def priced(con: duckdb.DuckDBPyConnection, **amounts: int) -> None:
    for uid, amount in amounts.items():
        con.execute("UPDATE instruments SET amount = ? WHERE instrument_uid = ?", [amount, uid])


def test_one_payoff_closes_both_copies_of_a_loan(con: duckdb.DuckDBPyConnection) -> None:
    loan(con, "m1", "2020-01-02")
    loan(con, "m2", "2020-01-20")
    payoff(con, "r1", "2022-01-02")
    assert {r[0] for r in links(con).values()} == {"one_of_n"} and closed(con) == set()
    for _ in range(2):  # a second run changes nothing
        assert repeats(con) == {"m1": ("paid", "r1"), "m2": ("paid", "r1")}
        assert closed(con) == {("m1", "r1"), ("m2", "r1")}
    before = _open_mortgages_on(con, LOT, date(2021, 1, 1), {LOT[:5]: True})["mortgages"]
    assert [m["ref"] for m in before] == [f"{SID}:m1"]  # once, on a day before the payoff
    assert _open_mortgages_on(con, LOT, date(2023, 1, 1), {LOT[:5]: True})["mortgages"] == []
    con.execute("DELETE FROM instruments WHERE instrument_uid = 'r1'")
    repeats(con)
    assert closed(con) == set()  # nothing of the last run stays
    assert payoff_links.close_repeats(con, {}) == {}


def test_a_payoff_between_the_recordings_closes_nothing(con: duckdb.DuckDBPyConnection) -> None:
    """It may let go of the first paper, so neither the repeat nor another loan is closed by it."""
    loan(con, "m0", "2018-01-02", lender=MERS)
    loan(con, "m1", "2022-08-02")
    payoff(con, "r1", "2022-08-15")
    loan(con, "m2", "2022-08-26")
    priced(con, m0=210000)
    got = repeats(con)
    assert recorded_again.apply_to_index(con, [SID]) == {SID: 1}
    assert closed(con) == set() and not [u for u, r in got.items() if r[0] == "paid"]


def test_a_payoff_soon_after_the_second_recording_closes_nothing(
    con: duckdb.DuckDBPyConnection,
) -> None:
    loan(con, "m1", "2022-01-02")
    loan(con, "m2", "2022-01-20")
    payoff(con, "r1", "2022-02-20")
    repeats(con)
    assert closed(con) == set()
    payoff(con, "r2", "2024-02-20")  # the one that pays the loan
    assert {r[0] for r in repeats(con).values()} == {"paid"}


def test_a_repeat_and_another_loan_with_one_payoff_or_two(con: duckdb.DuckDBPyConnection) -> None:
    loan(con, "m1", "2020-01-02")
    loan(con, "m2", "2020-01-20")
    loan(con, "m3", "2020-06-02")
    priced(con, m3=7000)
    payoff(con, "r1", "2022-01-02")
    assert {r[0] for r in repeats(con).values()} == {"one_of_n"} and closed(con) == set()
    payoff(con, "r2", "2022-03-02")  # two loans, two payoffs: which paid which is unknown
    assert repeats(con) == dict.fromkeys(("m1", "m2", "m3"), ("paid", None))


FUND = "TESTFUND TWO LLC"


@pytest.mark.parametrize(
    "case",
    ["assigned between", "lender on the first only", "another lender on the first only",
     "soon after the last"],
)  # fmt: skip
def test_a_payoff_that_fits_one_copy_is_never_pinned_on_another_loan(
    con: duckdb.DuckDBPyConnection, case: str
) -> None:
    """The payoff may be the repeated loan's, so the older loan beside it stays open."""
    payer, when, last = BANK, "2024-02-02", "2022-01-20"
    if case == "another lender on the first only":
        payer = FUND
    if case == "soon after the last":
        when, last = "2022-05-20", "2022-04-01"
    loan(con, "x", "2018-01-02", lender=payer)
    loan(con, "m1", "2022-01-02")
    loan(con, "m2", last, lender=MERS if case == "lender on the first only" else BANK)
    if case == "assigned between":
        add(con, "a1", "ASSIGNMENT", "2022-01-10", {"assignor": BANK, "assignee": FUND})
        payer = FUND
    if case == "another lender on the first only" or case == "lender on the first only":
        other = FUND if payer == FUND else MERS
        con.execute("INSERT INTO names (source_id, party_id, raw_name, name_key) "
                    "VALUES (?, 'm1-too', ?, name_key(?))", [SID, other, other])  # fmt: skip
        con.execute("INSERT INTO instrument_parties VALUES (?, 'm1', 'm1-too', 'lender')", [SID])
    payoff(con, "r", when, lender=payer)
    priced(con, x=210000, m1=123450, m2=123450)
    repeats(con)
    assert recorded_again.apply_to_index(con, [SID]) == {SID: 1}
    assert closed(con) == set()


def test_a_repeat_assigned_after_both_recordings(con: duckdb.DuckDBPyConnection) -> None:
    loan(con, "m1", "2020-01-02")
    loan(con, "m2", "2020-01-20")
    add(con, "a1", "ASSIGNMENT", "2020-03-01", {"assignor": BANK, "assignee": FUND})
    payoff(con, "r1", "2022-01-02", lender=FUND)
    assert closed(con) == set()
    assert repeats(con) == {"m1": ("paid", "r1"), "m2": ("paid", "r1")}


def test_a_repeat_whose_purchase_is_on_record_is_the_only_loan(
    con: duckdb.DuckDBPyConnection,
) -> None:
    """The borrower bought the lot and has one loan there, so a shortened lender still fits it."""
    sides = {"grantor": "TESTOWNER BETA", "grantee": OWNER}
    add(con, "d1", "DEED", "2020-01-02", sides, raw="DEED")
    loan(con, "m1", "2020-01-02", lender="TESTMEMBERS FEDERAL CREDIT UNION")
    loan(con, "m2", "2020-01-20", lender="TESTMEMBERS FEDERAL CREDIT UNION")
    payoff(con, "r1", "2022-01-02", lender="TESTMEMBERS FCU")
    assert repeats(con) == {"m1": ("paid", "r1"), "m2": ("paid", "r1")}
    loan(con, "m3", "2020-06-02", lender="TESTMEMBERS FEDERAL CREDIT UNION")
    priced(con, m3=7000)
    assert repeats(con) and closed(con) == set()
