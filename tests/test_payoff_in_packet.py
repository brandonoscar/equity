"""The payoff the claim package prints (equity.payoff.owed, claim_package.payoff): ten made-up
judgments worked by hand to the cent, and a refusal, with its reason, for every fact the
record leaves open. Hand sums: principal x rate x days / 365, days counted on the calendar."""

from __future__ import annotations

from datetime import date
from decimal import Decimal as D
from typing import Any

import duckdb
import pytest

from equity import claim_package as cp
from equity.payoff import METHOD_NOTE, owed

DAY = date.fromisoformat


def _j(principal: Any, entered: str | None, rate: Any, *events: tuple[str, str | None, Any],
       **more: Any) -> dict[str, Any]:  # fmt: skip
    return {"judgment_uid": "j1", "entered_on": DAY(entered) if entered else None,
            "principal": None if principal is None else D(str(principal)),
            "rate": None if rate is None else D(str(rate)), "interest": None, "costs": None,
            "events": [{"event": k, "event_date": DAY(d) if d else None,
                        "amount": None if a is None else D(str(a))} for k, d, a in events],
            **more}  # fmt: skip


PAID = "partial_satisfaction"
TEN = [
    # 10,000 x .08 x 365/365 = 800.00
    (_j(10000, "2023-01-01", "0.08"), "2024-01-01", "800.00", "10800.00"),
    # 731 days (2024 is a leap year): 24,500 x .09 x 731/365 = 4,416.041
    (_j(24500, "2023-03-15", "0.09"), "2025-03-15", "4416.04", "28916.04"),
    # 2,191 days: 153,275.40 x .09 x 2191/365 = 82,806.5099
    (_j("153275.40", "2020-06-30", "0.09"), "2026-06-30", "82806.51", "236081.91"),
    # one day: 1,000 x .0375 / 365 = 0.1027
    (_j(1000, "2025-01-01", "0.0375"), "2025-01-02", "0.10", "1000.10"),
    # 731 days ending on Feb 29: 8,750.25 x .0725 x 731/365 = 1,270.524
    (_j("8750.25", "2022-02-28", "0.0725"), "2024-02-29", "1270.52", "10020.77"),
    # 3,652 days: 500,000 x .05 x 3652/365 = 250,136.986
    (_j(500000, "2016-12-11", "0.05"), "2026-12-11", "250136.99", "750136.99"),
    # 335 days: 31,250 x .12 x 335/365 = 3,441.7808
    (_j(31250, "2024-01-31", "0.12"), "2024-12-31", "3441.78", "34691.78"),
    # entered and read the same day: no interest yet
    (_j("7123.45", "2025-05-05", "0.10"), "2025-05-05", "0.00", "7123.45"),
    # 182 days: 20,000 x .09 x 182/365 = 897.53. 5,000 paid: 897.53 to interest, 4,102.47 to
    # principal, 15,897.53 left. 184 days: 15,897.53 x .09 x 184/365 = 721.27. 16,618.80
    (_j(20000, "2024-01-01", "0.09", (PAID, "2024-07-01", 5000)), "2025-01-01",
     "1618.80", "16618.80"),
    # 365 days: 12,000 x .10 = 1,200.00. 500 paid, all to interest: 700.00 interest unpaid,
    # never interest on it. 365 days more: 1,200.00. 12,000 + 1,900
    (_j(12000, "2021-01-01", "0.10", (PAID, "2022-01-01", 500)), "2023-01-01",
     "2400.00", "13900.00"),
]  # fmt: skip


@pytest.mark.parametrize(("j", "on", "interest", "balance"), TEN)
def test_ten_judgments_worked_by_hand(
    j: dict[str, Any], on: str, interest: str, balance: str
) -> None:
    r = owed([j], DAY(on), True)
    assert r["status"] == "calculated", r["fact"]
    assert (str(r["interest"]), str(r["amount"])) == (interest, balance)
    assert f"payoff: ${D(balance):,.2f} on {on}" in r["fact"]
    assert METHOD_NOTE in r["fact"] and "printed by the court" in r["fact"]


REFUSED = [
    ([], "no court judgment is loaded"),
    ([_j(100, "2024-01-01", "0.08"), _j(200, "2024-01-01", "0.08")], "the case holds 2 judgments"),
    ([_j(100, "2024-01-01", None)], "prints no interest rate and no state rate is approved"),
    ([_j(None, "2024-01-01", "0.08")], "gives no judgment amount"),
    ([_j(100, None, "0.08")], "gives no entry date"),
    ([_j(100, "2024-01-01", 8)], "not a fraction between 0 and 1"),
    ([_j(100, "2024-01-01", 1)], "not a fraction between 0 and 1"),
    ([_j(100, "2024-01-01", 0)], "not a fraction between 0 and 1"),
    ([_j(100, "2027-01-01", "0.08")], "before the entry date"),
    ([_j(0, "2024-01-01", "0.08")], "principal is not positive"),
    ([_j(100, "2024-01-01", "0.08", (PAID, "2024-02-01", None))], "without its amount"),
    ([_j(100, "2024-01-01", "0.08", (PAID, None, 10))], "without its amount or its date"),
    ([_j(100, "2024-01-01", "0.08", (PAID, "2024-02-01", 10), (PAID, "2024-02-01", 10))],
     "entered twice"),
    ([_j(100, "2024-01-01", "0.08", ("satisfied", "2024-02-01", None))],
     "shows the judgment satisfied on 2024-02-01"),
    ([_j(100, "2024-01-01", "0.08", ("vacated", None, None))], "vacated, with no date"),
    # a renewal restates what is owed: never figured from the first judgment as if untouched
    ([_j(100, "2010-01-01", "0.08", ("renewed", "2020-01-01", 200))], "renewed on 2020-01-01"),
    ([_j(100, "2010-01-01", "0.08", ("renewed", "2020-01-01", None))], "renewed on 2020-01-01"),
    ([_j(100, "2010-01-01", "0.08", ("revived", "2020-01-01", 200))], "revived on 2020-01-01"),
    ([_j(100, "2024-01-01", "0.08", (PAID, "2025-01-01", 5000))], "more than the judgment"),
]  # fmt: skip


@pytest.mark.parametrize(("js", "why"), REFUSED)
def test_a_fact_left_open_refuses_with_the_reason(js: list[dict[str, Any]], why: str) -> None:
    r = owed(js, DAY("2026-01-01"), True)
    assert r["status"] == "not calculated" and r["amount"] is None
    assert why in r["reason"] and r["reason"] in r["fact"]


def test_a_later_event_does_not_count_before_it_happened() -> None:
    j = _j(10000, "2023-01-01", "0.08", ("satisfied", "2025-01-01", None), (PAID, "2024-06-01", 9))
    r = owed([j], DAY("2024-01-01"), True)
    assert str(r["amount"]) == "10800.00" and r["payments"] == 0


def test_no_payment_records_never_states_what_is_owed() -> None:
    r = owed([_j(10000, "2023-01-01", "0.08")], DAY("2024-01-01"), False)
    assert r["status"] == "before payments" and r["amount"] is None
    assert str(r["before_payments"]) == "10800.00" and "can't tell what is owed" in r["fact"]


def test_interest_and_costs_printed_apart_are_named_not_added() -> None:
    r = owed([_j(10000, "2023-01-01", "0.08", costs=D("125"), interest=D("40.5"))],
             DAY("2024-01-01"), True)  # fmt: skip
    assert str(r["amount"]) == "10800.00"
    assert "interest of $40.50 and costs of $125.00, not added" in r["fact"]


def _con(terms: list[tuple[Any, ...]], events: list[tuple[Any, ...]] | None,
         ids: list[tuple[Any, ...]]) -> duckdb.DuckDBPyConnection:  # fmt: skip
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE judgment_ids (source_id VARCHAR, case_uid VARCHAR, judgment_uid "
        "VARCHAR, entered_on DATE, principal DECIMAL(14,2), judgment_type VARCHAR);"
        "CREATE TABLE judgment_terms (source_id VARCHAR, case_uid VARCHAR, judgment_uid "
        "VARCHAR, principal DECIMAL(14,2), interest DECIMAL(14,2), costs DECIMAL(14,2), "
        "rate DECIMAL(9,6), lien_instrument_uid VARCHAR)"
    )
    if events is not None:
        con.execute("CREATE TABLE judgment_events (source_id VARCHAR, judgment_uid VARCHAR, "
                    "event VARCHAR, event_date DATE, amount DECIMAL(14,2))")  # fmt: skip
    for table, rows in (("judgment_ids", ids), ("judgment_terms", terms),
                        ("judgment_events", events or [])):  # fmt: skip
        for row in rows:
            con.execute(f"INSERT INTO {table} VALUES ({', '.join('?' * len(row))})", list(row))
    return con


IDS = [("s", "c1", "j1", "2023-01-01", 10000, "money")]
TERMS = [("s", "c1", "j1", 10000, None, None, "0.08", "L1")]
OTHER = ("s", "jX", PAID, "2023-05-01", 5)  # the source does record part payments
ROW: dict[str, Any] = {"source_id": "s"}
CASE = {"case_uid": "c1"}
ON = date(2024, 1, 1)


def _pay(con: duckdb.DuckDBPyConnection, row: dict[str, Any] | None = None,
         case: dict[str, Any] | None = CASE, lien: str | None = None,
         releases: list[dict[str, Any]] | None = None) -> dict[str, Any]:  # fmt: skip
    return cp.payoff(con, {**ROW, **(row or {})}, case, lien, releases or [], ON)


def test_the_packet_reads_the_stored_terms() -> None:
    con = _con(TERMS, [OTHER], IDS)
    assert str(_pay(con)["amount"]) == "10800.00"
    # a recorded lien whose court judgment names it uses that judgment's entry date
    assert str(_pay(con, case=None, lien="L1")["amount"]) == "10800.00"
    # and one with no linked judgment does not: a recording date is not an entry date
    r = _pay(con, case=None, lien="L2")
    assert r["amount"] is None and "recording date is not" in r["fact"]


def test_a_revival_that_restates_nothing_is_named() -> None:
    r = owed([_j(10000, "2023-01-01", "0.08", ("revived", "2023-06-01", None))], ON, True)
    assert str(r["amount"]) == "10800.00" and "; revived on 2023-06-01" in r["fact"]


def test_the_packet_refuses_what_the_record_leaves_open() -> None:
    con = _con(TERMS, [OTHER], IDS)
    assert "without its amount" in _pay(con, {"partial_satisfied_on": date(2023, 6, 1)})["fact"]
    assert "satisfied on 2023-06-01" in _pay(con, {"satisfied_on": date(2023, 6, 1)})["fact"]
    assert "vacated on 2023-06-01" in _pay(con, {"vacated_on": date(2023, 6, 1)})["fact"]
    rel = [{"ref": "s:r1", "recorded_on": date(2023, 7, 1)}]
    assert "a release or satisfaction is on record, s:r1" in _pay(con, releases=rel)["fact"]
    # no payment records for the court in the data: never an amount owed
    assert _pay(_con(TERMS, None, IDS))["status"] == "before payments"
    assert _pay(_con(TERMS, [], IDS))["status"] == "before payments"
    # full satisfactions of other judgments say nothing about part payments of this one
    full = ("s", "jX", "satisfied", "2023-05-01", None)
    assert _pay(_con(TERMS, [full], IDS))["status"] == "before payments"
    # a part payment after the date does not hide the one before it that has no amount
    later = ("s", "j1", PAID, "2025-03-01", 10)
    r = _pay(_con(TERMS, [later], IDS), {"partial_satisfied_on": date(2023, 6, 1)})
    assert "without its amount" in r["fact"]
    # a sale notice's date is not the judgment's
    notice = [("s", "x.writ:c1", "j1", "2023-01-01", 10000, "money")]
    r = _pay(_con(TERMS, [OTHER], notice), case={"case_uid": "x.writ:c1"})
    assert r["amount"] is None and "sale notice" in r["fact"]
    two = [("s", "c1", "j1", 10000, None, None, "0.08", None),
           ("s", "c1", "j1", 10000, None, None, "0.09", None)]  # fmt: skip
    assert "more than one rate" in _pay(_con(two, [OTHER], IDS))["fact"]
    amounts = [("s", "c1", "j1", 9000, None, None, "0.08", None)]
    assert "two amounts, $9,000.00 and $10,000.00" in _pay(_con(amounts, [OTHER], IDS))["fact"]


def test_readers_that_store_a_rate_store_a_fraction() -> None:
    """8 percent printed is 0.08 stored, in each court reader that keeps a printed rate."""
    from equity.adapters.caselook_courts import percent
    from equity.adapters.courtview_eservices import yearly_rate
    from equity.adapters.tx.harris_jp import rate

    assert percent("8.000") == D("0.08")
    assert rate("8.0000") == D("0.08")
    assert yearly_rate({"Per": "", "Interest": "8.00%"}) == D("0.08")
    # a rate stated per day is not a yearly one, and is not kept as one
    assert yearly_rate({"Per": "DAY", "Interest": "8.00"}) is None
