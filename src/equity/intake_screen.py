"""Screens for the buyer's judgment intake export (config/intake_screens.yaml).

Written from the buyer's review of the first 1,000-row intake sheet (2026-12-15): most rows
came from the FJC statistics file (no docket: no award, no satisfaction, names cut at about
30 characters), a quarter were "Schedule A" trademark cases against anonymous sellers, some
debtors were public companies and banks, and the recorded liens were mostly consumer debt.

Each screen is a pattern, a code list or an exact organization-name match against a registry
in the lake; none scores or guesses. `screen` gives a row's reasons to leave the main sheet
and its flags; `lead_export intake` writes screened-out rows to a second file with the
reason, so nothing is dropped unseen.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import duckdb
import yaml

from equity.matching.orgs import _FORMS, clean

if TYPE_CHECKING:
    from equity.big_creditors import BigCreditors

CONFIG = Path(__file__).resolve().parents[2] / "config" / "intake_screens.yaml"
REASONS = ("placeholder_debtor", "ip_case", "solvent_debtor", "big_creditor",
           "consumer_below_minimum", "statistics_only")  # fmt: skip
_NA = re.compile(r"\s+(NATIONAL ASSOCIATION|N A|NA)$")
_AMP = re.compile(r"\s+&\s+")
_ET_AL = re.compile(r"\s+ET\s+AL$")


@dataclass(frozen=True)
class Screens:
    statistics_sources: frozenset[str]
    name_cut_length: int
    placeholder: re.Pattern[str]
    ip_nature_of_suit: frozenset[str]
    solvent_sources: dict[str, dict[str, str]]
    consumer_creditors: re.Pattern[str]
    consumer_min_amount: float
    exclude: frozenset[str]
    big_creditor_min_assets: int = 10_000_000


def _any(patterns: Iterable[str]) -> re.Pattern[str]:
    return re.compile("|".join(f"(?:{p})" for p in patterns), re.IGNORECASE)


def load(path: Path = CONFIG) -> Screens:
    d = yaml.safe_load(path.read_text())
    exclude = frozenset(d.get("exclude") or [])
    if exclude - set(REASONS):
        raise ValueError(f"{path}: unknown exclude reasons {sorted(exclude - set(REASONS))}")
    return Screens(
        statistics_sources=frozenset(d["statistics_sources"]),
        name_cut_length=int(d["name_cut_length"]),
        placeholder=_any(d["placeholder_debtor"]),
        ip_nature_of_suit=frozenset(str(x) for x in d["ip_nature_of_suit"]),
        solvent_sources={str(k): dict(v or {}) for k, v in d["solvent_sources"].items()},
        consumer_creditors=_any(d["consumer_creditors"]),
        consumer_min_amount=float(d["consumer_min_amount"]),
        exclude=exclude,
        big_creditor_min_assets=int(d["big_creditors"]["min_assets_thousands"]),
    )


def org_key(name: str) -> str:
    """Uppercase, punctuation dropped, a spaced '&' read as AND, and a trailing ET AL, a
    leading THE and a trailing entity form or NATIONAL ASSOCIATION removed: 'Fifth Third
    Bank, N.A., et al.' and 'FIFTH THIRD BANK' get one key. Exact keys only; nothing fuzzy."""
    c = _AMP.sub(" AND ", clean(name))  # "Marshall & Ilsley" = "Marshall and Ilsley"
    c = _ET_AL.sub("", c)  # the statistics file adds ", ET AL" when there are more parties
    c = c[4:] if c.startswith("THE ") else c
    c = _NA.sub("", c)
    for phrase, _form in _FORMS:
        if c != phrase and c.endswith(" " + phrase):
            return c[: -len(phrase) - 1].strip()
    return c


@dataclass
class Solvent:
    """org key -> registry label, and the registries the lake did not have."""

    keys: dict[str, str] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)


def solvent_names(lake: Path | None, screens: Screens) -> Solvent:
    """The organization keys of every registry entry the config names, read from the lake's
    business tables (with a status filter where the config gives one)."""
    out = Solvent()
    for src, spec in sorted(screens.solvent_sources.items()):
        files = sorted((lake / src / "business").glob("*.parquet")) if lake else []
        if not files:
            out.missing.append(src)
            continue
        paths = [str(f) for f in files]
        con = duckdb.connect()
        cols = {
            r[0]
            for r in con.execute(
                "DESCRIBE SELECT * FROM read_parquet(?, union_by_name=true)", [paths]
            ).fetchall()
        }
        status = spec.get("status") if "status" in cols else None
        sql = "SELECT DISTINCT name FROM read_parquet(?, union_by_name=true) WHERE name IS NOT NULL"
        if status:
            rows = con.execute(sql + " AND status = ?", [paths, status]).fetchall()
        else:
            rows = con.execute(sql, [paths]).fetchall()
        con.close()
        for (name,) in rows:
            key = org_key(str(name))
            if key:
                out.keys.setdefault(key, str(spec.get("label") or src))
    return out


@dataclass
class Verdict:
    reasons: list[str]  # why the row leaves the main sheet (empty: it stays)
    flags: list[str]  # always shown
    amount: Any  # the amount to report (None for a statistics-file figure)
    amount_source: str | None
    notes: list[str]


def _names(text: Any) -> list[str]:
    return [x for x in str(text or "").split("; ") if x]


def screen(
    row: dict[str, Any], screens: Screens, solvent: Solvent, big: BigCreditors | None = None
) -> Verdict:
    """Screen one intake row (lead_export.intake_rows: source_id, debtor_names,
    creditor_names, debtor_kind, amount, case_type) plus its `nature_of_suit`."""
    reasons: list[str] = []
    flags: list[str] = []
    notes: list[str] = []
    debtors = _names(row.get("debtor_names"))
    creditors = _names(row.get("creditor_names"))
    source = str(row.get("source_id") or "")
    amount = row.get("amount")
    amount_source = None
    if debtors and all(screens.placeholder.search(d) for d in debtors):
        reasons.append("placeholder_debtor")
    if str(row.get("nature_of_suit") or "") in screens.ip_nature_of_suit:
        reasons.append("ip_case")
    hits = sorted({f"{d} ({solvent.keys[k]})" for d in debtors
                   if (k := org_key(d)) and k in solvent.keys})  # fmt: skip
    if hits:
        reasons.append("solvent_debtor")
        notes.append("registry match " + "; ".join(hits))
    if big is not None:
        won = sorted({f"{c} ({label})" for c in creditors if (label := big.match(c))})
        if won:
            reasons.append("big_creditor")
            notes.append("creditor match " + "; ".join(won))
        maybe = sorted({f"{c} ({label})" for c in creditors if (label := big.shared(c))})
        if maybe and not won:
            flags.append("maybe_big_creditor")
            notes.append("creditor name also used by a smaller bank, not screened: check which "
                         "bank won it: " + "; ".join(maybe))  # fmt: skip
    consumer = row.get("debtor_kind") == "person" and any(
        screens.consumer_creditors.search(c) for c in creditors)  # fmt: skip
    if consumer:
        flags.append("consumer_creditor")
        if amount is None or float(amount) < screens.consumer_min_amount:
            reasons.append("consumer_below_minimum")
    if source in screens.statistics_sources:
        reasons.append("statistics_only")
        flags.append("needs_docket")
        if amount is not None:
            amount_source = (f"FJC statistics file: about ${float(amount):,.0f} received "
                             "(in thousands; not the award; check the docket)")  # fmt: skip
        else:
            amount_source = "FJC statistics file: $9,999,000 or more (top code); check the docket"
        amount = None
        # A name of exactly the cut length (or one more) is likely cut; a docket's full name
        # (us.courtlistener.dockets, joined by the matcher) is usually some other length.
        if any(len(d) in (screens.name_cut_length, screens.name_cut_length + 1) for d in debtors):
            flags.append("name_cut")
    elif amount is not None:
        amount_source = "as the source states it"
    return Verdict(reasons, flags, amount, amount_source, notes)
