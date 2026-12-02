"""Lien priority and non-judgment lien expiry: nulls give 'unknown', never a guess."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity.config import CONFIG_DIR
from equity.rules import expiry, priority
from equity.rules.priority import Lien, order

D = dt.date
DECIDED: dict[str, Any] = {
    "method": "recording_date", "same_day_tiebreak": "recorded_seq", "property_tax_first": True,
    "purchase_money_over_prior_judgments": True, "hoa_superpriority_months": {"NV": 9, "NY": 0},
    "mechanics_relation_back": {"NV": True, "NY": False},
}  # fmt: skip


def _cfg(**kw: Any) -> dict[str, Any]:
    return {**DECIDED, **kw}


def test_recording_order_with_tiebreak() -> None:
    liens = [Lien("b", "judgment", D(2020, 1, 1), recorded_seq="0002"),
             Lien("a", "mortgage", D(2020, 1, 1), recorded_seq="0001"),
             Lien("c", "judgment", D(2019, 5, 1))]  # fmt: skip
    assert order(liens, _cfg(), "NY") == priority.Ordering("ordered", ("c", "a", "b"))
    tie = order([*liens[:2], Lien("d", "judgment", D(2020, 1, 1))], _cfg(same_day_tiebreak=None),
                "NY")  # fmt: skip
    assert tie.status == "tie" and tie.ties == (("b", "d"),)


def test_classes_that_jump_the_line() -> None:
    liens = [Lien("mort", "mortgage", D(2015, 1, 1)),
             Lien("hoa", "hoa", D(2022, 1, 1)),
             Lien("tax", "property_tax", D(2024, 1, 1)),
             Lien("mech", "mechanics", D(2021, 6, 1), work_started_on=D(2014, 6, 1)),
             Lien("jdg", "judgment", D(2012, 1, 1), against_buyer=True),
             Lien("pm", "purchase_money", D(2013, 1, 1))]  # fmt: skip
    got = order(liens, _cfg(), "NV")
    # tax first; the purchase-money mortgage ahead of the buyer's earlier judgment; the HOA
    # ahead of the first mortgage; the mechanics lien dated from its first work.
    assert got.status == "ordered"
    assert got.liens == ("tax", "hoa", "pm", "jdg", "mech", "mort")
    # New York: no HOA super-priority (0 months), no relation back.
    ny = order(liens, _cfg(), "NY")
    assert ny.liens == ("tax", "pm", "jdg", "mort", "mech", "hoa")


@pytest.mark.parametrize(("lien", "cfg", "missing"), [
    (Lien("t", "property_tax", D(2024, 1, 1)), {"property_tax_first": None},
     "property_tax_first"),
    (Lien("h", "hoa", D(2024, 1, 1)), {"hoa_superpriority_months": {}},
     "hoa_superpriority_months.NV"),
    (Lien("m", "mechanics", D(2024, 1, 1)), {"mechanics_relation_back": {"NV": None}},
     "mechanics_relation_back.NV"),
    (Lien("m", "mechanics", D(2024, 1, 1)), {}, "work_started_on"),
    (Lien("p", "purchase_money", D(2024, 1, 1)), {"purchase_money_over_prior_judgments": None},
     "purchase_money_over_prior_judgments"),
])  # fmt: skip
def test_missing_rule_means_unknown(lien: Lien, cfg: dict[str, Any], missing: str) -> None:
    liens = [lien, Lien("j", "judgment", D(2020, 1, 1), against_buyer=True)]
    got = order(liens, _cfg(**cfg), "NV")
    assert got.status == "unknown" and got.missing == (missing,)
    assert got.liens == ("j", lien.lien_id)  # recording order, for reference only


def test_shipped_priority_config_is_undecided() -> None:
    cfg = priority.load()
    assert cfg["property_tax_first"] is None and cfg["same_day_tiebreak"] is None
    got = order([Lien("t", "property_tax", D(2024, 1, 1)), Lien("j", "judgment", D(2020, 1, 1))],
                cfg, "TX")  # fmt: skip
    assert got.status == "unknown"
    with pytest.raises(ValueError, match="lien class"):
        order([Lien("x", "boat", D(2020, 1, 1))], cfg, "TX")


EXPIRY: dict[str, Any] = {
    "federal_tax_lien_years": 10, "federal_tax_lien_statute": "test",
    "federal_tax_lien_confirmed_by": "test",
    "states": {
        "NV": {"mechanics_lien_enforce_months": 6, "state_tax_lien_years": 5,
               "state_tax_lien_renewable": False, "statute": "test", "confirmed_by": "test"},
        "NY": {"mechanics_lien_enforce_months": 12, "state_tax_lien_years": 10,
               "state_tax_lien_renewable": True, "statute": "test", "confirmed_by": "test"},
        "TX": {"mechanics_lien_enforce_months": 24, "state_tax_lien_years": None,
               "state_tax_lien_renewable": None, "statute": None, "confirmed_by": None},
    },
}  # fmt: skip
AS_OF = D(2026, 12, 1)


@pytest.mark.parametrize(("args", "want"), [
    (("mechanics_lien", "NV", D(2026, 6, 1)), ("live", "within_period")),
    (("mechanics_lien", "NV", D(2026, 5, 31), False), ("lapsed", "not_enforced_in_time")),
    (("mechanics_lien", "NV", D(2026, 5, 31), True), ("live", "enforcement_seen")),
    (("mechanics_lien", "NV", D(2020, 1, 1)), ("unknown", "enforcement_not_searched")),
    (("mechanics_lien", "TX", D(2020, 1, 1), False), ("unknown", "rule_missing")),
    (("state_tax_lien", "NV", D(2021, 12, 1)), ("live", "within_period")),
    (("state_tax_lien", "NV", D(2021, 11, 30)), ("lapsed", "past_period")),
    (("state_tax_lien", "NY", D(2010, 1, 1)), ("unknown", "renewal_not_tracked")),
    (("state_tax_lien", "NV", None), ("unknown", "date_unknown")),
    (("federal_tax_lien", "TX", D(2016, 11, 30)), ("lapsed", "past_period")),
    (("federal_tax_lien", "TX", D(2016, 12, 1)), ("live", "within_period")),
])  # fmt: skip
def test_expiry(args: tuple[Any, ...], want: tuple[str, str]) -> None:
    kind, st, rec, *rest = args
    assert expiry.status(kind, st, rec, AS_OF, EXPIRY,
                         enforcement_seen=rest[0] if rest else None) == want  # fmt: skip


def test_federal_uses_assessment_date_and_month_ends() -> None:
    got = expiry.status("federal_tax_lien", "NV", D(2020, 1, 1), AS_OF, EXPIRY,
                        assessed_on=D(2016, 11, 1))  # fmt: skip
    assert got == ("lapsed", "past_period")
    assert expiry._plus_months(D(2024, 1, 31), 1) == D(2024, 2, 29)


def test_shipped_expiry_config_is_undecided_and_complete() -> None:
    cfg = expiry.load()
    states = set(yaml.safe_load((CONFIG_DIR / "sol.yaml").read_text())["states"])
    assert set(cfg["states"]) == states and cfg["federal_tax_lien_years"] is None
    for st, rule in cfg["states"].items():
        assert all(v is None for v in rule.values()), st
    assert expiry.status("federal_tax_lien", "TX", D(2000, 1, 1), AS_OF, cfg) == (
        "unknown",
        "rule_missing",
    )


def test_priority_config_rejects_bad_tiebreak(tmp_path: Path) -> None:
    (tmp_path / "rules.yaml").write_text(
        "priority: {method: recording_date, same_day_tiebreak: coin_flip}\n"
    )
    with pytest.raises(ValueError, match="same_day_tiebreak"):
        priority.load(tmp_path)


def test_expiry_edges() -> None:
    with pytest.raises(ValueError, match="lien kind"):
        expiry.status("boat_lien", "NV", D(2020, 1, 1), AS_OF, EXPIRY)
    assert expiry.status("federal_tax_lien", "NV", None, AS_OF, EXPIRY) == (
        "unknown",
        "date_unknown",
    )
    cited = {
        "states": {
            "NV": {
                "statute": "x",
                "confirmed_by": "y",
                "mechanics_lien_enforce_months": None,
                "state_tax_lien_years": None,
                "state_tax_lien_renewable": None,
            }
        }
    }
    assert expiry.status("state_tax_lien", "NV", D(2020, 1, 1), AS_OF, cited) == (
        "unknown",
        "rule_missing",
    )
    assert expiry.status("mechanics_lien", "NV", D(2020, 1, 1), AS_OF, cited) == (
        "unknown",
        "rule_missing",
    )
    assert expiry._plus_months(D(2023, 3, 31), 11) == D(2024, 2, 29)


def test_instrument_number_tiebreak_and_method_check(tmp_path: Path) -> None:
    liens = [
        Lien("b", "judgment", D(2020, 1, 1), instrument_number="2020-9"),
        Lien("a", "judgment", D(2020, 1, 1), instrument_number="2020-1"),
    ]
    got = order(liens, _cfg(same_day_tiebreak="instrument_number"), "NY")
    assert got == priority.Ordering("ordered", ("a", "b"))
    (tmp_path / "rules.yaml").write_text("priority: {method: lottery}\n")
    with pytest.raises(ValueError, match="method"):
        priority.load(tmp_path)
