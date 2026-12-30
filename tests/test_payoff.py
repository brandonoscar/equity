"""Worked examples for equity.payoff (piece 13)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from equity.payoff import Payment, PayoffRefused, payoff, render


def test_refuses_without_a_rate() -> None:
    with pytest.raises(PayoffRefused, match="no interest rate"):
        payoff(10_000, date(2021, 1, 1), date(2022, 1, 1), None)


def test_one_year_simple_interest_no_payments() -> None:
    # 2021 is not a leap year: 365 days, actual/365 -> exactly one year of interest.
    r = payoff(10_000, date(2021, 1, 1), date(2022, 1, 1), Decimal("0.10"))
    assert r.interest_total == Decimal("1000.00")
    assert r.paid_total == Decimal("0.00")
    assert r.balance == Decimal("11000.00")
    assert len(r.schedule) == 1
    assert r.schedule[0].kind == "accrual"
    assert r.schedule[0].days == 365


def test_zero_days_when_as_of_equals_entry() -> None:
    r = payoff(5_000, date(2021, 1, 1), date(2021, 1, 1), Decimal("0.09"))
    assert r.interest_total == Decimal("0.00")
    assert r.balance == Decimal("5000.00")
    assert r.schedule == ()


def test_us_rule_payment_pays_interest_first() -> None:
    # Payment of $500 after ~half a year, when accrued interest is $495.89.
    pay = Payment(date(2021, 7, 1), Decimal("500"))
    r = payoff(10_000, date(2021, 1, 1), date(2022, 1, 1), Decimal("0.10"), [pay])
    kinds = [ln.kind for ln in r.schedule]
    assert kinds == ["accrual", "payment", "accrual"]
    seg1 = r.schedule[0]
    assert seg1.days == 181  # 2021-01-01 -> 2021-07-01
    assert seg1.interest == Decimal("495.89")
    payline = r.schedule[1]
    assert payline.to_interest == Decimal("495.89")
    assert payline.to_principal == Decimal("4.11")  # 500 - 495.89
    assert payline.principal_after == Decimal("9995.89")
    assert payline.interest_after == Decimal("0.00")
    # Second segment accrues on the reduced principal.
    assert r.schedule[2].principal_base == Decimal("9995.89")
    # Totals are internally consistent.
    assert r.balance == (r.schedule[2].principal_after or Decimal(0)) + (
        r.schedule[2].interest_after or Decimal(0)
    )
    assert r.paid_total == Decimal("500.00")


def test_payment_larger_than_balance_pays_it_off() -> None:
    pay = Payment(date(2021, 7, 1), Decimal("20000"))
    r = payoff(10_000, date(2021, 1, 1), date(2022, 1, 1), Decimal("0.10"), [pay])
    # Everything owed at the payment date is cleared; nothing accrues afterward.
    assert r.balance == Decimal("0.00")
    last_pay = next(ln for ln in r.schedule if ln.kind == "payment")
    assert last_pay.principal_after == Decimal("0.00")
    assert last_pay.interest_after == Decimal("0.00")


def test_payment_on_the_as_of_date_is_applied_once() -> None:
    pay = Payment(date(2022, 1, 1), Decimal("100"))
    r = payoff(10_000, date(2021, 1, 1), date(2022, 1, 1), Decimal("0.10"), [pay])
    assert [ln.kind for ln in r.schedule] == ["accrual", "payment"]
    assert r.paid_total == Decimal("100.00")


def test_refuses_bad_dates_and_amounts() -> None:
    with pytest.raises(PayoffRefused, match="before the entry date"):
        payoff(10_000, date(2022, 1, 1), date(2021, 1, 1), Decimal("0.10"))
    with pytest.raises(PayoffRefused, match="principal is not positive"):
        payoff(0, date(2021, 1, 1), date(2022, 1, 1), Decimal("0.10"))
    with pytest.raises(PayoffRefused, match="annual rate is negative"):
        payoff(10_000, date(2021, 1, 1), date(2022, 1, 1), Decimal("-0.05"))
    with pytest.raises(PayoffRefused, match=r"payment on .* is after"):
        payoff(
            10_000, date(2021, 1, 1), date(2022, 1, 1), Decimal("0.10"),
            [Payment(date(2023, 1, 1), Decimal("50"))],
        )  # fmt: skip


def test_rejects_unknown_day_count_and_method() -> None:
    with pytest.raises(PayoffRefused, match="day count"):
        payoff(10_000, date(2021, 1, 1), date(2022, 1, 1), Decimal("0.10"), day_count="30/360")
    with pytest.raises(PayoffRefused, match="method"):
        payoff(10_000, date(2021, 1, 1), date(2022, 1, 1), Decimal("0.10"), method="compound")


def test_actual_360_accrues_more_than_365() -> None:
    a365 = payoff(10_000, date(2021, 1, 1), date(2022, 1, 1), Decimal("0.10"))
    a360 = payoff(
        10_000, date(2021, 1, 1), date(2022, 1, 1), Decimal("0.10"), day_count="actual/360"
    )
    assert a360.interest_total > a365.interest_total


def test_render_marks_figures_proposed() -> None:
    r = payoff(10_000, date(2021, 1, 1), date(2022, 1, 1), Decimal("0.10"))
    text = render(r)
    assert "BALANCE DUE" in text
    assert "Proposed figures" in text
    assert "no state interest rate is approved" in text
