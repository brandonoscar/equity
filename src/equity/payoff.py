"""Simple-interest payoff on a money judgment, shown line by line.

Piece 13 of docs/fifteen_sessions.md. This module does arithmetic only. It works
out what is owed today on a judgment: the principal, plus **simple** interest from
the entry date to a chosen date, less payments, with every step shown.

It never supplies a fact a record does not. The interest **rate** must come from
one of two places:

  * the rate **printed on the judgment** (a recorded fact the caller passes in), or
  * an **approved** state rate (``confirmed_by`` set in ``config/sol.yaml``).

``config/sol.yaml`` today holds no interest rate for any state, and the prose rates
in ``config/sol_proposed.yaml`` are unapproved research, so in practice a payoff
runs only when the judgment itself prints its rate. With neither, :func:`payoff`
**refuses** (raises :class:`PayoffRefused`) rather than guess.

No legal conclusion is stored or returned. The allocation method (US Rule: a
payment pays accrued interest first, then principal; unpaid interest does not
itself bear interest) and the day count (actual/365 by default) are stated
arithmetic conventions, reported on every result for the buyer to confirm, not a
ruling about any state's law.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

__all__ = [
    "Line",
    "Payment",
    "Payoff",
    "PayoffRefused",
    "payoff",
    "render",
]

_CENTS = Decimal("0.01")
_DAY_COUNTS = {"actual/365": 365, "actual/360": 360}
_METHODS = ("us_rule",)


class PayoffRefused(Exception):
    """Raised when a payoff cannot be computed from recorded, approved facts.

    The message says which fact is missing (no rate, rate not approved, bad
    dates, ...). Callers show it instead of a number.
    """


def _money(value: object, what: str) -> Decimal:
    try:
        d = Decimal(str(value))
    except Exception as exc:
        raise PayoffRefused(f"{what} is not a number: {value!r}") from exc
    if not d.is_finite():
        raise PayoffRefused(f"{what} is not finite: {value!r}")
    return d


@dataclass(frozen=True)
class Payment:
    """One payment recorded against the judgment."""

    on: date
    amount: Decimal

    def __post_init__(self) -> None:
        amt = _money(self.amount, "payment amount")
        if amt <= 0:
            raise PayoffRefused(f"payment on {self.on} is not positive: {amt}")
        object.__setattr__(self, "amount", amt)


@dataclass(frozen=True)
class Line:
    """One row of the shown schedule.

    An ``accrual`` row covers a span over which interest built up on the
    then-current principal. A ``payment`` row records a payment and how it was
    split between interest and principal.
    """

    kind: str  # "accrual" or "payment"
    on: date
    to: date | None = None
    days: int | None = None
    rate: Decimal | None = None
    principal_base: Decimal | None = None
    interest: Decimal | None = None
    payment: Decimal | None = None
    to_interest: Decimal | None = None
    to_principal: Decimal | None = None
    principal_after: Decimal | None = None
    interest_after: Decimal | None = None


@dataclass(frozen=True)
class Payoff:
    """The result of :func:`payoff`: totals plus the shown schedule."""

    principal: Decimal
    entered_on: date
    as_of: date
    annual_rate: Decimal
    rate_source: str
    day_count: str
    method: str
    interest_total: Decimal
    paid_total: Decimal
    balance: Decimal
    schedule: Sequence[Line] = field(default_factory=tuple)


def _simple_interest(principal: Decimal, annual_rate: Decimal, days: int, denom: int) -> Decimal:
    """Simple interest on ``principal`` for ``days`` at ``annual_rate`` (a fraction)."""
    return (principal * annual_rate * Decimal(days) / Decimal(denom)).quantize(
        _CENTS, rounding=ROUND_HALF_UP
    )


def payoff(
    principal: Decimal | int | str,
    entered_on: date,
    as_of: date,
    annual_rate: Decimal | int | str | None,
    payments: Iterable[Payment] = (),
    *,
    rate_source: str = "printed on the judgment",
    day_count: str = "actual/365",
    method: str = "us_rule",
) -> Payoff:
    """Compute a simple-interest payoff, line by line.

    ``annual_rate`` is a fraction (``Decimal("0.10")`` for 10% per year). Pass
    ``None`` when the record prints no rate and no approved state rate applies:
    the call then refuses. ``rate_source`` is free text naming where the rate
    came from, echoed on the result and the refusal has nothing to do with it.
    """
    if annual_rate is None:
        raise PayoffRefused(
            "no interest rate: the judgment prints none and no approved state "
            "rate exists (config/sol.yaml holds no rate). Cannot compute a payoff."
        )
    if day_count not in _DAY_COUNTS:
        raise PayoffRefused(f"unknown day count {day_count!r}; use one of {sorted(_DAY_COUNTS)}")
    if method not in _METHODS:
        raise PayoffRefused(f"unknown method {method!r}; use one of {list(_METHODS)}")

    p0 = _money(principal, "principal")
    if p0 <= 0:
        raise PayoffRefused(f"principal is not positive: {p0}")
    rate = _money(annual_rate, "annual rate")
    if rate < 0:
        raise PayoffRefused(f"annual rate is negative: {rate}")
    if as_of < entered_on:
        raise PayoffRefused(f"as-of date {as_of} is before the entry date {entered_on}")

    pays = sorted(payments, key=lambda q: q.on)
    for q in pays:
        if q.on < entered_on:
            raise PayoffRefused(f"payment on {q.on} is before the entry date {entered_on}")
        if q.on > as_of:
            raise PayoffRefused(f"payment on {q.on} is after the as-of date {as_of}")

    denom = _DAY_COUNTS[day_count]
    principal_bal = p0
    interest_bal = Decimal("0.00")
    interest_total = Decimal("0.00")
    paid_total = Decimal("0.00")
    schedule: list[Line] = []

    pay_at: dict[date, list[Payment]] = {}
    for q in pays:
        pay_at.setdefault(q.on, []).append(q)

    cursor = entered_on
    # Each distinct event date, in order, with the as-of date as the final boundary.
    events = sorted(set(pay_at) | {as_of})
    for when in events:
        days = (when - cursor).days
        if days > 0:
            accrued = _simple_interest(principal_bal, rate, days, denom)
            interest_bal += accrued
            interest_total += accrued
            schedule.append(
                Line(
                    kind="accrual",
                    on=cursor,
                    to=when,
                    days=days,
                    rate=rate,
                    principal_base=principal_bal,
                    interest=accrued,
                    principal_after=principal_bal,
                    interest_after=interest_bal,
                )
            )
            cursor = when
        # Apply any payments dated on this event day (US Rule: interest first).
        for q in pay_at.get(when, []):
            to_interest = min(q.amount, interest_bal)
            remainder = q.amount - to_interest
            to_principal = min(remainder, principal_bal)
            interest_bal -= to_interest
            principal_bal -= to_principal
            paid_total += q.amount
            schedule.append(
                Line(
                    kind="payment",
                    on=q.on,
                    payment=q.amount,
                    to_interest=to_interest,
                    to_principal=to_principal,
                    principal_after=principal_bal,
                    interest_after=interest_bal,
                )
            )

    balance = (principal_bal + interest_bal).quantize(_CENTS, rounding=ROUND_HALF_UP)
    return Payoff(
        principal=p0,
        entered_on=entered_on,
        as_of=as_of,
        annual_rate=rate,
        rate_source=rate_source,
        day_count=day_count,
        method=method,
        interest_total=interest_total.quantize(_CENTS, rounding=ROUND_HALF_UP),
        paid_total=paid_total.quantize(_CENTS, rounding=ROUND_HALF_UP),
        balance=balance,
        schedule=tuple(schedule),
    )


def render(result: Payoff) -> str:
    """Render a payoff as a plain, line-by-line text block."""
    pct = (result.annual_rate * 100).quantize(Decimal("0.0001")).normalize()
    out = [
        f"Payoff as of {result.as_of.isoformat()}",
        f"  Judgment entered {result.entered_on.isoformat()}, principal ${result.principal:,.2f}",
        f"  Rate {pct}% per year ({result.rate_source}); "
        f"method {result.method}, day count {result.day_count}",
        "",
    ]
    for ln in result.schedule:
        if ln.kind == "accrual":
            out.append(
                f"  {ln.on.isoformat()} -> {ln.to.isoformat()}  {ln.days:>5} days  "  # type: ignore[union-attr]
                f"on ${ln.principal_base:,.2f}  interest ${ln.interest:,.2f}"
            )
        else:
            out.append(
                f"  {ln.on.isoformat()}  payment ${ln.payment:,.2f}  "
                f"(to interest ${ln.to_interest:,.2f}, to principal ${ln.to_principal:,.2f})  "
                f"balance now ${ (ln.principal_after or Decimal(0)) + (ln.interest_after or Decimal(0)):,.2f}"  # noqa: E501
            )
    out += [
        "",
        f"  Interest accrued:  ${result.interest_total:,.2f}",
        f"  Payments applied:  ${result.paid_total:,.2f}",
        f"  BALANCE DUE:       ${result.balance:,.2f}",
        "",
        "  Proposed figures. The rate and the allocation method need the buyer's",
        "  sign-off before this is used; no state interest rate is approved yet.",
    ]
    return "\n".join(out) + "\n"
