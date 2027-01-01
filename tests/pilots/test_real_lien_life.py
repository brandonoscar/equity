"""Golden lien-life cases, with the lien life read from the platform's OWN config.

How long a judgment lien stays enforceable is config, read in production by
equity.rules.searches.sol_rules (config/sol.yaml). These tests pin the values the hand checks
relied on (PA 5 years, NY 10) so a change to that config shows up here, then apply the real
runtime value to synthetic lien-filed dates to check the in-date / stale boundary. The date
arithmetic is the operator's synthesis (no single platform function computes it), so it is a small
helper here; the lien_years it uses come from real config at call time.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

from equity.rules.searches import sol_rules

HERE = Path(__file__).parent
DATA: dict[str, Any] = json.loads((HERE / "golden_liens.json").read_text())
CASES: list[dict[str, Any]] = DATA["cases"]

# real config, read once: state -> lien_years (index 2 of each sol_rules tuple)
_RULES: dict[str, int] = {r[0]: r[2] for r in sol_rules() if r[2] is not None}


def _lien_in_date(filed: dt.date, lien_years: int, as_of: dt.date) -> bool:
    # the lien stays live until lien_years after it was filed; boundary day counts as in date.
    try:
        expiry = filed.replace(year=filed.year + lien_years)
    except ValueError:  # Feb 29 -> Feb 28 of the target year
        expiry = filed.replace(year=filed.year + lien_years, day=28)
    return as_of <= expiry


def test_config_lien_years_are_what_the_harness_assumes() -> None:
    for state, years in DATA["expect_config"].items():
        assert _RULES.get(state) == years, (
            f"{state} lien_years is {_RULES.get(state)} in config, harness assumes {years}"
        )


def test_lien_in_date_boundary_against_real_config() -> None:
    wrong: list[str] = []
    for c in CASES:
        years = _RULES.get(c["state"])
        if years is None:
            wrong.append(f"{c['id']}: no lien_years in config for {c['state']}")
            continue
        got = _lien_in_date(
            dt.date.fromisoformat(c["lien_filed_on"]), years, dt.date.fromisoformat(c["as_of"])
        )
        if got != c["expect_in_date"]:
            wrong.append(f"{c['id']}: in_date {got}, expected {c['expect_in_date']}")
    assert not wrong, "lien-life cases disagree:\n" + "\n".join(wrong)
