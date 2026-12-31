"""Pin the pilot lead-check verdict rules (see docs/pilots/check_log.md).

Pure, synthetic, no data access. The rules decide a verdict of "PASS", "REJECT" or "CAN'T TELL"
for a judgment lead from the five raw-record checks, in priority order. These mirror the rules
applied by hand to the Westchester NY and Butler PA pilot leads; the real cases (with real names)
stay git-ignored under data/derived/pilots/golden/, so this test stands in for them in CI.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LeadFacts:
    """What the raw records show about one judgment lead."""

    debt_is_money_judgment: bool  # False e.g. for a tax lien -> outside these checks
    has_satisfaction: bool  # a satisfied / vacated event on the judgment
    already_sold: bool  # an owned parcel already went to a forced/sheriff sale
    entireties: bool  # couple owns the parcel, only one spouse owes (PA)
    lien_in_date: bool | None  # within state lien life; None = unknown
    owns_reachable_parcel: bool | None  # owns a parcel in the lien's county; None = unknown
    payoff_data_available: bool  # does the county store satisfaction/payoff data?


def verdict(f: LeadFacts) -> tuple[str, str]:
    """Return (verdict, cause). Unknown is "CAN'T TELL", never a bare "REJECT"."""
    if not f.debt_is_money_judgment:
        return "CAN'T TELL", "not-a-judgment"
    if f.has_satisfaction:
        return "REJECT", "paid-or-vacated"
    if f.already_sold:
        return "REJECT", "already-sold"
    if f.entireties:
        return "REJECT", "entireties"
    if f.lien_in_date is False:
        return "REJECT", "lien-stale"
    if f.owns_reachable_parcel is not True:
        return "CAN'T TELL", "no-reachable-property"
    if not f.payoff_data_available:
        return "CAN'T TELL", "unpaid-unknown"
    return "PASS", ""


def _facts(
    *,
    debt_is_money_judgment: bool = True,
    has_satisfaction: bool = False,
    already_sold: bool = False,
    entireties: bool = False,
    lien_in_date: bool | None = True,
    owns_reachable_parcel: bool | None = True,
    payoff_data_available: bool = True,
) -> LeadFacts:
    return LeadFacts(
        debt_is_money_judgment=debt_is_money_judgment,
        has_satisfaction=has_satisfaction,
        already_sold=already_sold,
        entireties=entireties,
        lien_in_date=lien_in_date,
        owns_reachable_parcel=owns_reachable_parcel,
        payoff_data_available=payoff_data_available,
    )


def test_clean_lead_passes() -> None:
    assert verdict(_facts()) == ("PASS", "")


def test_satisfied_judgment_rejects_even_if_owns_property() -> None:
    assert verdict(_facts(has_satisfaction=True)) == ("REJECT", "paid-or-vacated")


def test_stale_lien_rejects() -> None:
    assert verdict(_facts(lien_in_date=False)) == ("REJECT", "lien-stale")


def test_entireties_rejects() -> None:
    assert verdict(_facts(entireties=True)) == ("REJECT", "entireties")


def test_already_sold_rejects() -> None:
    assert verdict(_facts(already_sold=True)) == ("REJECT", "already-sold")


def test_no_confirmable_parcel_is_cant_tell_not_reject() -> None:
    # a coverage gap in our parcel data is not proof of non-ownership
    assert verdict(_facts(owns_reachable_parcel=None)) == ("CAN'T TELL", "no-reachable-property")
    assert verdict(_facts(owns_reachable_parcel=False)) == ("CAN'T TELL", "no-reachable-property")


def test_no_payoff_data_leaves_unpaid_unknown() -> None:
    # owns + in-date, but the county stores no payoff data (e.g. Butler PA)
    assert verdict(_facts(payoff_data_available=False)) == ("CAN'T TELL", "unpaid-unknown")


def test_tax_lien_is_out_of_scope() -> None:
    assert verdict(_facts(debt_is_money_judgment=False)) == ("CAN'T TELL", "not-a-judgment")


def test_satisfaction_beats_ownership_and_payoff_gaps() -> None:
    assert verdict(
        _facts(has_satisfaction=True, owns_reachable_parcel=True, payoff_data_available=False)
    ) == ("REJECT", "paid-or-vacated")
