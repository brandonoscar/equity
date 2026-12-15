"""Rank intake rows by the buyer's buy box (config/buy_box.yaml). Ranks; never drops a row.

A row meets each of these or not, from its own columns (nothing is inferred):

    buy_box_state      its state is one of the buyer's states (a federal row's state is its
                       district court's: equity.intake_docket.federal_state)
    commercial         claim_class commercial, or every debtor is an organization (and the
                       row is not classed consumer)
    at_least_minimum   its amount is at least min_amount
    sweet_spot         its amount is within sweet_spot
    record_backed      not a statistics-file row, or its docket was pulled (docket_pulled)
    property_linked    the matcher linked at least one parcel to the debtor
    no_bankruptcy_name no bankruptcy case under the debtor's name was found
    no_release_found   no release or satisfaction of the claim was found (a paid claim stays
                       on the sheet, flagged, and ranks below open ones)

Rank: flags met (most first), then amount (largest first; none last), then entry date
(oldest first). `priority` is the 1-based rank; `buy_box` names the flags met.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import yaml

from equity import intake_docket

CONFIG = Path("config/buy_box.yaml")
FLAGS = (
    "buy_box_state",
    "commercial",
    "at_least_minimum",
    "sweet_spot",
    "record_backed",
    "property_linked",
    "no_bankruptcy_name",
    "no_release_found",
)


@dataclass(frozen=True)
class BuyBox:
    states: frozenset[str]
    min_amount: float
    sweet_spot: tuple[float, float]


@cache
def load(path: Path = CONFIG) -> BuyBox:
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    lo, hi = d["sweet_spot"]
    return BuyBox(frozenset(d["states"]), float(d["min_amount"]), (float(lo), float(hi)))


def _amount(row: Mapping[str, Any]) -> float | None:
    a = row.get("amount")
    return float(a) if a is not None and a != "" else None


def met(row: Mapping[str, Any], box: BuyBox, statistics: frozenset[str] = frozenset(),
        amount: Callable[[Mapping[str, Any]], float | None] = _amount) -> list[str]:  # fmt: skip
    state = row.get("state") or intake_docket.federal_state(row)
    a = amount(row)
    flags = set(str(row.get("lead_flags") or "").split("; "))
    out = {
        "buy_box_state": state in box.states,
        "commercial": row.get("claim_class") == "commercial"
        or (row.get("debtor_kind") == "org" and row.get("claim_class") != "consumer"),
        "at_least_minimum": a is not None and a >= box.min_amount,
        "sweet_spot": a is not None and box.sweet_spot[0] <= a <= box.sweet_spot[1],
        "record_backed": row.get("source_id") not in statistics or "docket_pulled" in flags,
        "property_linked": bool(row.get("parcels_matched")),
        "no_bankruptcy_name": not row.get("bankruptcy"),
        "no_release_found": "release_found" not in flags and row.get("satisfaction") is None,
    }
    return [f for f in FLAGS if out[f]]


def rank(rows: list[dict[str, Any]], box: BuyBox, statistics: frozenset[str] = frozenset(),
         amount: Callable[[Mapping[str, Any]], float | None] = _amount,
         ) -> list[dict[str, Any]]:  # fmt: skip
    """Rows in buy-box order, each with `buy_box` (flags met) and `priority` (1-based)."""
    keyed = []
    for r in rows:
        hits = met(r, box, statistics, amount)
        r["buy_box"] = f"{len(hits)} of {len(FLAGS)}: " + ", ".join(hits)
        a = amount(r)
        keyed.append(((-len(hits), -(a if a is not None else -1.0),
                       str(r.get("entry_date") or "9999")), r))  # fmt: skip
    keyed.sort(key=lambda k: k[0])
    for i, (_, r) in enumerate(keyed, 1):
        r["priority"] = i
    return [r for _, r in keyed]
