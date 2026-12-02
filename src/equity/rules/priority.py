"""Lien priority on one parcel: who is paid first. Exact rules from config/rules.yaml.

The base rule is the recording date (priority.method 'recording_date'): earlier recorded,
earlier paid. Some classes of lien do not take their recording date's place; each needs an
owner decision in config/rules.yaml, and a stack holding such a lien while its decision is
null is not ordered (status 'unknown', with the missing rules named), never guessed:

  property_tax          unpaid property tax: first of all, if priority.property_tax_first
  hoa_superpriority     the HOA assessments a state puts ahead of the first mortgage
                        (hoa_superpriority_months per state): placed just ahead of the
                        earliest mortgage; a state with 0 months keeps recording order
  mechanics             a mechanics lien dates from the first work on the site, not its
                        recording, where mechanics_relation_back is true for the state (the
                        lien needs a work_started_on date, or the ordering is unknown)
  purchase_money        a mortgage recorded with the deed that bought the parcel goes ahead
                        of judgment liens against the buyer recorded before it, if
                        priority.purchase_money_over_prior_judgments

Liens recorded the same day are ordered by priority.same_day_tiebreak ('recorded_seq': book
and page or sequence number; 'instrument_number'); with it null, a same-day pair is a tie
and the result names it (status 'tie').

    order(liens, config, state) -> Ordering(status, liens in order, missing rules, ties)
"""

from __future__ import annotations

import datetime as dt
import itertools
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from equity.config import CONFIG_DIR

CLASSES = ("ordinary", "property_tax", "hoa", "mechanics", "mortgage", "purchase_money",
           "judgment")  # fmt: skip
TIEBREAKS = ("recorded_seq", "instrument_number")


@dataclass(frozen=True)
class Lien:
    lien_id: str
    lien_class: str  # one of CLASSES
    recorded_on: dt.date
    recorded_seq: str | None = None
    instrument_number: str | None = None
    work_started_on: dt.date | None = None  # mechanics liens
    against_buyer: bool = False  # a judgment lien against the purchase-money borrower


@dataclass(frozen=True)
class Ordering:
    status: str  # ordered | tie | unknown
    liens: tuple[str, ...]  # lien ids, first paid first ('unknown': recording order only)
    missing: tuple[str, ...] = ()  # config rules that were needed and are null
    ties: tuple[tuple[str, str], ...] = ()


def load(config_dir: Path = CONFIG_DIR) -> Mapping[str, Any]:
    data = yaml.safe_load((config_dir / "rules.yaml").read_text())["priority"]
    if data.get("method") != "recording_date":
        raise ValueError("rules.yaml: priority.method must be 'recording_date'")
    tb = data.get("same_day_tiebreak")
    if tb is not None and tb not in TIEBREAKS:
        raise ValueError(f"rules.yaml: same_day_tiebreak must be one of {TIEBREAKS} or null")
    return dict(data)


def _seq(lien: Lien, tiebreak: str | None) -> str:
    if tiebreak == "recorded_seq":
        return lien.recorded_seq or ""
    if tiebreak == "instrument_number":
        return lien.instrument_number or ""
    return ""


def order(liens: Sequence[Lien], cfg: Mapping[str, Any], state: str) -> Ordering:
    """The paying order of one parcel's open liens (see the module doc)."""
    for lien in liens:
        if lien.lien_class not in CLASSES:
            raise ValueError(f"unknown lien class {lien.lien_class!r}")
    st = state.upper()
    classes = {lien.lien_class for lien in liens}
    missing: list[str] = []
    tax_first = cfg.get("property_tax_first")
    if "property_tax" in classes and tax_first is None:
        missing.append("property_tax_first")
    hoa_months = (cfg.get("hoa_superpriority_months") or {}).get(st)
    if "hoa" in classes and hoa_months is None:
        missing.append(f"hoa_superpriority_months.{st}")
    relation = (cfg.get("mechanics_relation_back") or {}).get(st)
    if "mechanics" in classes:
        if relation is None:
            missing.append(f"mechanics_relation_back.{st}")
        elif relation and any(lien.lien_class == "mechanics" and lien.work_started_on is None
                              for lien in liens):  # fmt: skip
            missing.append("work_started_on")
    pmm = cfg.get("purchase_money_over_prior_judgments")
    if "purchase_money" in classes and any(lien.against_buyer for lien in liens) and pmm is None:
        missing.append("purchase_money_over_prior_judgments")
    tiebreak = cfg.get("same_day_tiebreak")
    by_date = sorted(liens, key=lambda x: (x.recorded_on, _seq(x, tiebreak), x.lien_id))
    if missing:
        return Ordering("unknown", tuple(x.lien_id for x in by_date), tuple(missing))

    def effective(lien: Lien) -> dt.date:
        if lien.lien_class == "mechanics" and relation and lien.work_started_on:
            return lien.work_started_on
        return lien.recorded_on

    ranked = sorted(liens, key=lambda x: (effective(x), _seq(x, tiebreak), x.lien_id))
    if pmm:
        # A purchase-money mortgage moves ahead of every judgment lien against the buyer.
        for pm in [x for x in ranked if x.lien_class == "purchase_money"]:
            ahead = [x for x in ranked if x.against_buyer and ranked.index(x) < ranked.index(pm)]
            if ahead:
                ranked.remove(pm)
                ranked.insert(ranked.index(ahead[0]), pm)
    if hoa_months:
        firsts = [x for x in ranked if x.lien_class in ("mortgage", "purchase_money")]
        for hoa in [x for x in ranked if x.lien_class == "hoa"]:
            if firsts and ranked.index(hoa) > ranked.index(firsts[0]):
                ranked.remove(hoa)
                ranked.insert(ranked.index(firsts[0]), hoa)
    if tax_first:
        ranked = ([x for x in ranked if x.lien_class == "property_tax"]
                  + [x for x in ranked if x.lien_class != "property_tax"])  # fmt: skip
    ties: list[tuple[str, str]] = []
    if tiebreak is None:
        for a, b in itertools.pairwise(ranked):
            if effective(a) == effective(b) and a.lien_class == b.lien_class:
                ties.append((a.lien_id, b.lien_id))
    return Ordering("tie" if ties else "ordered", tuple(x.lien_id for x in ranked), (),
                    tuple(ties))  # fmt: skip
