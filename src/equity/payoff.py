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

:func:`owed` is what the claim package prints: it takes one judgment's own stored facts
(principal, entry date, printed rate, payments and endings on record), and answers with the
figure, or with the reason there is none. It never states a figure the record leaves open: a
payment with no amount, a judgment already satisfied, a rate that is not a fraction, or two
judgments in one case all refuse. Where the court's payments are not in the data at all, the
figure is given only as "before any payment", never as what is owed.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

__all__ = [
    "METHOD_NOTE",
    "Line",
    "Payment",
    "Payoff",
    "PayoffRefused",
    "owed",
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


# How every figure of owed() is worked out, printed beside it.
METHOD_NOTE = "simple interest, actual/365, payments to interest first"


def _refused(why: str, **extra: Any) -> dict[str, Any]:
    return {"status": "not calculated", "amount": None, "reason": why,
            "fact": f"payoff: not calculated ({why})", **extra}  # fmt: skip


def owed(judgments: Sequence[dict[str, Any]], as_of: date,
         payments_known: bool) -> dict[str, Any]:  # fmt: skip
    """What a claim's one court judgment comes to on `as_of`, from its own record, or why not.

    Each judgment is a dict of stored facts: judgment_uid, entered_on, principal, rate (a
    fraction, as the schema stores it), interest and costs where the court prints them apart,
    and events ({event, event_date, amount} of judgment_event). `payments_known` is False when
    the data does not hold the court's payment records: no payment can be ruled out then, so
    the figure is `before_payments` and `amount` stays None. No state rate is ever used."""
    if not judgments:
        return _refused("no court judgment is loaded for this claim, and a recording date is "
                        "not the entry date interest runs from")  # fmt: skip
    if len(judgments) > 1:
        return _refused(f"the case holds {len(judgments)} judgments, and the record does not "
                        "say which are still owed or whether one replaces another")  # fmt: skip
    (j,) = judgments
    events = j.get("events") or []
    for name in ("satisfied", "vacated"):
        found = [e for e in events if e["event"] == name]
        done = [e for e in found if e["event_date"] and e["event_date"] <= as_of]
        if done:
            on = min(e["event_date"] for e in done)
            return _refused(f"the court shows the judgment {name} on {on}")
        if any(e["event_date"] is None for e in found):
            return _refused(f"the court shows the judgment {name}, with no date")
    parts = [e for e in events if e["event"] == "partial_satisfaction"
             and (e["event_date"] is None or e["event_date"] <= as_of)]  # fmt: skip
    if any(e["amount"] is None or e["event_date"] is None for e in parts):
        return _refused("a payment is on record without its amount or its date")
    if any(e["amount"] <= 0 for e in parts):
        return _refused("a payment is on record with an amount of zero or less")
    if len({(e["event_date"], e["amount"]) for e in parts}) < len(parts):
        return _refused("two payments on record have the same date and amount: they may be "
                        "one payment entered twice")  # fmt: skip
    if j.get("principal") is None:
        return _refused("the court record gives no judgment amount")
    again = [e for e in events if e["event"] in ("renewed", "revived")
             and (e["event_date"] is None or e["event_date"] <= as_of)]  # fmt: skip
    for e in again:
        if e["event"] == "renewed" or e["amount"] not in (None, j["principal"]):
            return _refused(f"the judgment was {e['event']} on {e['event_date'] or 'no date'}, and "
                            "a renewal may restate the amount interest runs on")  # fmt: skip
    if j.get("entered_on") is None:
        return _refused("the court record gives no entry date")
    paid = sum((_money(e["amount"], "payment") for e in parts), Decimal(0))
    known = f"; payments on record come to ${paid:,.2f}" if parts else ""
    rate = j.get("rate")
    if rate is None:
        return _refused("the court record prints no interest rate and no state rate is "
                        f"approved; the judgment was ${_money(j['principal'], 'principal'):,.2f} "
                        f"on {j['entered_on']}{known}", payments=paid)  # fmt: skip
    r = _money(rate, "rate")
    if not 0 < r < 1:
        return _refused(f"the stored rate {r.normalize():f} is not a fraction between 0 and 1")
    try:
        result = payoff(j["principal"], j["entered_on"], as_of, r,
                        [Payment(e["event_date"], e["amount"]) for e in parts])  # fmt: skip
    except PayoffRefused as exc:
        return _refused(str(exc))
    if result.paid_total > result.principal + result.interest_total:
        return _refused(f"payments on record, ${result.paid_total:,.2f}, are more than the "
                        "judgment and its interest")  # fmt: skip
    pct = f"{(r * 100).normalize():f}%"
    sums = (f"${result.principal:,.2f} from {result.entered_on} at {pct} a year, printed by the "
            f"court, is ${result.interest_total:,.2f} interest")  # fmt: skip
    sums += f", less ${result.paid_total:,.2f} paid" if parts else ""
    apart = [f"{k} of ${_money(j[k], k):,.2f}" for k in ("interest", "costs") if j.get(k)]
    note = (f"; the court also prints {' and '.join(apart)}, not added: the record does not say "
            "whether the amount already holds it") if apart else ""  # fmt: skip
    note += "".join(f"; revived on {e['event_date'] or 'no date'}" for e in again)
    how = f"{sums}; {METHOD_NOTE}{note}"
    out: dict[str, Any] = {
        "as_of": as_of, "principal": result.principal, "entered_on": result.entered_on,
        "annual_rate": r, "rate_source": "printed by the court", "method": METHOD_NOTE,
        "interest": result.interest_total, "payments": result.paid_total,
        "judgment_uid": j.get("judgment_uid"), "not_added": apart,
        "schedule": render(result).splitlines(),
    }  # fmt: skip
    if not payments_known:
        why = ("the data does not hold this court's payment records, so a payment cannot be "
               "ruled out")  # fmt: skip
        return {**out, "status": "before payments", "amount": None, "reason": why,
                "before_payments": result.balance,
                "fact": f"payoff: can't tell what is owed on {as_of}: {why}. Before any payment "
                        f"it comes to ${result.balance:,.2f} ({how})"}  # fmt: skip
    return {**out, "status": "calculated", "amount": result.balance, "reason": None,
            "fact": f"payoff: ${result.balance:,.2f} on {as_of} ({how})"}  # fmt: skip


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
                f"balance now ${(ln.principal_after or Decimal(0)) + (ln.interest_after or Decimal(0)):,.2f}"  # noqa: E501
            )
    out += [
        "",
        f"  Interest accrued:  ${result.interest_total:,.2f}",
        f"  Payments applied:  ${result.paid_total:,.2f}",
        f"  BALANCE DUE:       ${result.balance:,.2f}",
        "",
        "  Proposed figures. The allocation method needs the buyer's sign-off before",
        "  this is used; no state interest rate is approved yet.",
    ]
    return "\n".join(out) + "\n"
