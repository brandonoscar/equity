"""Whether a non-judgment lien has lapsed: mechanics liens, state and federal tax liens.

Exact rules from config/liens_expiry.yaml (judgments are in config/sol.yaml). A value counts
only with its statute and confirmer, as for sol.yaml; otherwise the answer is 'unknown'
(reason 'rule_missing'), never a guess:

  mechanics_lien        lapsed when no enforcement case was seen and recorded_on +
                        mechanics_lien_enforce_months is before as_of; an enforcement case
                        keeps it live; 'unknown' when enforcement was not searched
  state_tax_lien        lapsed when recorded_on + state_tax_lien_years is before as_of and the
                        lien is not renewable (renewable liens: 'unknown', renewals are not
                        tracked)
  federal_tax_lien      lapsed when assessed_on (or recorded_on) + federal_tax_lien_years is
                        before as_of; extensions are not tracked, so 'lapsed' reads "past the
                        ordinary period"

    status(kind, state, recorded_on, as_of, ...) -> (status, reason)
"""

from __future__ import annotations

import calendar
import datetime as dt
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from equity.config import CONFIG_DIR

KINDS = ("mechanics_lien", "state_tax_lien", "federal_tax_lien")


def load(config_dir: Path = CONFIG_DIR) -> Mapping[str, Any]:
    data: Mapping[str, Any] = yaml.safe_load((config_dir / "liens_expiry.yaml").read_text())
    return data


def _plus_months(day: dt.date, months: int) -> dt.date:
    """The same day `months` later, or that month's last day if it is shorter."""
    y, m = divmod(day.month - 1 + months, 12)
    year, month = day.year + y, m + 1
    return dt.date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def status(
    kind: str, state: str, recorded_on: dt.date | None, as_of: dt.date,
    cfg: Mapping[str, Any], enforcement_seen: bool | None = None,
    assessed_on: dt.date | None = None,
) -> tuple[str, str]:  # fmt: skip
    """('lapsed' | 'live' | 'unknown', reason)."""
    if kind not in KINDS:
        raise ValueError(f"unknown lien kind {kind!r}")
    if kind == "federal_tax_lien":
        years = cfg.get("federal_tax_lien_years")
        confirmed = cfg.get("federal_tax_lien_statute") and cfg.get("federal_tax_lien_confirmed_by")
        start = assessed_on or recorded_on
        if years is None or not confirmed:
            return "unknown", "rule_missing"
        if start is None:
            return "unknown", "date_unknown"
        return ("lapsed", "past_period") if _plus_months(start, 12 * years) < as_of else (
            "live", "within_period")  # fmt: skip
    rule = (cfg.get("states") or {}).get(state.upper()) or {}
    if not (rule.get("statute") and rule.get("confirmed_by")):
        return "unknown", "rule_missing"
    if recorded_on is None:
        return "unknown", "date_unknown"
    if kind == "mechanics_lien":
        months = rule.get("mechanics_lien_enforce_months")
        if months is None:
            return "unknown", "rule_missing"
        if enforcement_seen:
            return "live", "enforcement_seen"
        if _plus_months(recorded_on, months) >= as_of:
            return "live", "within_period"
        if enforcement_seen is None:
            return "unknown", "enforcement_not_searched"
        return "lapsed", "not_enforced_in_time"
    years = rule.get("state_tax_lien_years")
    if years is None or rule.get("state_tax_lien_renewable") is None:
        return "unknown", "rule_missing"
    if _plus_months(recorded_on, 12 * years) >= as_of:
        return "live", "within_period"
    if rule["state_tax_lien_renewable"]:
        return "unknown", "renewal_not_tracked"
    return "lapsed", "past_period"
