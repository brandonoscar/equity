"""Satisfaction history: of past judgments in one court, what share it shows satisfied, and when.

    uv run python -m equity.payoff_history table   --lake data/lake SOURCE ... [--same-day-in]
    uv run python -m equity.payoff_history similar --lake data/lake SOURCE JUDGMENT_UID

`table` reads each source's stored judgment rows (judgment, judgment_event, claim_holder, party,
court_case where present) and writes, per source x judgment kind x creditor class x amount band
x entry-year cohort, the number of debts and the share with a `satisfied` ending dated within
1, 3 and 5 years of entry, and the share with a `vacated` ending within the same horizons, to
data/derived/satisfaction_history/satisfaction_history.csv and .json, with a printed summary.
`similar` prints the history of past judgments similar to one judgment (same source, kind,
class and band, then coarser): it describes those judgments, and is no forecast for this one.

Every rule is exact and stated here; no model, no fitted score, no guess:

  * **Debts, not rows.** A court can enter one judgment row per defendant. Rows of one source
    with the same case, entry date and principal are one debt (`merge_debts`), satisfied when
    any of its rows is; every count and share is over debts (`n_debts`; `n_judgment_rows` is
    also given).
  * **Censoring.** A judgment counts toward the h-year share only when entry + h years is on or
    before the day the source last read it (`retrieved_at` of its judgment row): a judgment
    entered two years before it was read is in the 1-year share and not in the 3- or 5-year
    shares. A cohort too young for a horizon shows `not old enough`. A debt entered after the
    day it was read (a typo year) is in no row: it is counted under `entered_after_read`.
  * **Dense-ending start.** A source reads cases by day from its config's `first_day`. A
    judgment entered before the first whole year of that window is in the data only because
    something later happened on its case (often the satisfaction itself), so its shares would
    be inflated. Those judgments are never put in the shares: they are counted in a separate
    `not recorded` list. The start year is the year of `first_day` when it is 1 January, else
    the year after (`dense_start_year`); `--dense-start SOURCE=YEAR` sets it by hand.
  * **Undated endings.** A satisfied or vacated ending with no date cannot be placed in a
    horizon: the judgment is left out of every horizon's denominator and counted as `undated`.
    An ending dated before the entry date is left out the same way (`ended_before_entry`). A
    satisfaction dated the entry day itself is a source artifact as often as a payment (one
    court dates a third of its satisfactions so): it is left out the same way and counted in
    `satisfied_dated_same_day_as_entry`; `--same-day-in` writes a second table with them in.
  * **Cohorts.** Each entry year; `all` pools every dense year (each horizon over the judgments
    old enough for it, so the 5-year share is over older cohorts than the 1-year share and can
    be lower); `all_5y_old` pools only judgments old enough for every horizon, so its 1-, 3-
    and 5-year shares are over the same judgments and never fall.
  * **Too few.** A share over fewer than MIN_N judgments shows `too few`.
  * **Not printed.** When a source has no ending of a kind (satisfied, or vacated) on any of its
    judgments, every share of that kind shows `source prints none`, never 0: there the court's
    data cannot tell.
  * **Creditor class** comes from the name of the judgment's original holder (claim_holder,
    via original, else the case's plaintiff): a whole name in EXACT_NAMES; else government when
    a government word is in the name (or a GOVERNMENT_START word starts it) and no insurer word
    is; else the other word lists in CREDITOR_WORDS, first class in CLASS_ORDER that matches;
    a name matching no list is
    `business` when it carries a business form word (BUSINESS_WORDS) or the party is an org,
    else `individual` (so an org the source did not mark, with no form word, reads as an
    individual); no holder or no name is `unknown`. A judgment with several holders takes the
    first class in CLASS_ORDER among them.
  * **Kind** is the case's own case type (court_case.case_type) read by the word lists in
    KIND_WORDS, first kind in KIND_ORDER that matches, else `other_case_type`; a judgment whose
    case has no case type is `no_case_type_<judgment_type>` (the judgment row's money / other).
    **Amount band** is the printed principal, in AMOUNT_BANDS; no principal is
    `unknown`.

These are historical shares of what one court recorded. They are not a forecast for any one
debtor, and must not be used for credit, insurance, employment or housing decisions or as a
consumer report (FCRA). A judgment with no satisfied ending is not proof it is unpaid: debtors
pay without a satisfaction being filed.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import yaml

__all__ = [
    "AMOUNT_BANDS",
    "CLASS_ORDER",
    "CREDITOR_WORDS",
    "HORIZONS",
    "MIN_N",
    "HistoryRow",
    "Judgment",
    "amount_band",
    "creditor_class",
    "dense_start_year",
    "history_table",
    "judgment_kind",
    "load_source",
    "merge_debts",
    "similar_rows",
    "within",
]

HORIZONS = (1, 3, 5)  # years after entry
MIN_N = 30  # judgments behind a share, or it shows "too few"
ALL = "all"
FIXED = f"all_{max(HORIZONS)}y_old"  # pooled, only judgments old enough for every horizon
TOO_FEW = "too few"
NOT_OLD = "not old enough"
NOT_PRINTED = "source prints none"

# Amount bands on the printed principal: (label, low inclusive, high exclusive).
AMOUNT_BANDS: tuple[tuple[str, float, float], ...] = (
    ("under_1k", 0.0, 1_000.0),
    ("1k_5k", 1_000.0, 5_000.0),
    ("5k_25k", 5_000.0, 25_000.0),
    ("25k_100k", 25_000.0, 100_000.0),
    ("100k_plus", 100_000.0, float("inf")),
)

CLASS_ORDER = (
    "government",
    "consumer_debt_buyer",
    "bank_or_lender",
    "medical",
    "insurer",
    "landlord_or_housing",
    "business",
    "individual",
    "unknown",
)

# Whole words or phrases, matched on the name upper-cased with every non-letter/digit as a space.
CREDITOR_WORDS: dict[str, tuple[str, ...]] = {
    "government": (
        "COMMONWEALTH OF PENNSYLVANIA",
        "COMM OF PA",
        "COMMONWEALTH OF PENNA",
        "COMMONWEALTH OF PA",
        "COMMONWEALTH PA",
        "COUNTY OF",
        "CITY OF",
        "TOWNSHIP",
        "TWP",
        "BOROUGH",
        "BORO",
        "SCHOOL DISTRICT",
        "SCH DIST",
        "TAX CLAIM BUREAU",
        "DEPARTMENT OF",
        "DEPT OF",
        "INTERNAL REVENUE",
        "TREASURY",
        "TURNPIKE",
        "PROBATION",
        "CLERK OF COURTS",
        "CLERK OF COURT",
        "AUTHORITY",
        "MUNICIPAL",
        "TREASURER",
        "DOMESTIC RELATIONS",
        "SMALL BUSINESS ADMINISTRATION",
        "HOUSING FINANCE AGENCY",
        "WORKERS COMPENSATION",
    ),
    "consumer_debt_buyer": (
        "MIDLAND FUNDING",
        "MIDLAND CREDIT",
        "PORTFOLIO RECOVERY",
        "LVNV FUNDING",
        "CAVALRY SPV",
        "CAVALRY PORTFOLIO",
        "CACH",
        "JEFFERSON CAPITAL",
        "ASSET ACCEPTANCE",
        "UNIFUND",
        "VELOCITY INVESTMENTS",
        "CROWN ASSET",
        "PALISADES COLLECTION",
        "ATLANTIC CREDIT",
        "SECURITY CREDIT SERVICES",
        "RESURGENT",
        "NCB MANAGEMENT",
        "JH PORTFOLIO",
        "PERSOLVE",
        "ABSOLUTE RESOLUTIONS",
        "PREMIUM ASSET RECOVERY",
        "SHERMAN ORIGINATOR",
        "COLLECT AMERICA",
        "HILCO RECEIVABLES",
        "WORLDWIDE ASSET",
        "NORTHSTAR CAPITAL",
        "CAVALRY",
        "CALVARY SPV",
        "CREDIT CORP SOLUTIONS",
        "SECOND ROUND SUB",
        "CADLEROCK",
        "CKS PRIME INVESTMENTS",
        "UHG I",
        "PCA ACQUISITIONS",
        "ACCELERATED INVENTORY MANAGEMENT",
        "SPRING OAKS CAPITAL",
        "CVI SGP",
        "JUDGMENT RECOVERY",
        "BUREAUS INVESTMENT GROUP",
    ),
    "bank_or_lender": (
        "BANK",
        "BANCORP",
        "NATIONAL ASSOCIATION",
        "CREDIT UNION",
        "FCU",
        "SAVINGS",
        "TRUST COMPANY",
        "MORTGAGE",
        "MTG",
        "LENDING",
        "LOAN",
        "LOANS",
        "FINANCE",
        "FINANCIAL",
        "CAPITAL ONE",
        "DISCOVER",
        "SYNCHRONY",
        "CITIBANK",
        "AMERICAN EXPRESS",
        "WELLS FARGO",
        "SANTANDER",
        "ALLY",
        "TD AUTO",
        "FANNIE MAE",
        "FREDDIE MAC",
        "FEDERAL NATIONAL MORTGAGE",
        "FEDERAL HOME LOAN",
        "SERVICING",
        "NAVIENT",
        "NELNET",
        "PEOPLESBANK",
        "MR COOPER",
        "JPMORGAN",
        "CHASE",
        "CITIMORTGAGE",
        "NEWREZ",
        "SHELLPOINT",
        "NATIONSTAR",
        "PENNYMAC",
        "MOTOR CREDIT",
        "CREDIT ACCEPTANCE",
        "WESTLAKE SERVICES",
        "EQUIPMENT CAPITAL",
        "MTGLQ",
        "LSF9",
        "ACQUISITION TRUST",
        "MASTER PARTICIPATION TRUST",
    ),
    "medical": (
        "HOSPITAL",
        "MEDICAL",
        "HEALTH",
        "HEALTHCARE",
        "CLINIC",
        "PHYSICIANS",
        "DENTAL",
        "AMBULANCE",
        "PHARMACY",
        "SURGERY",
        "SURGICAL",
        "NURSING",
        "REHABILITATION",
        "ORTHOPAEDIC",
        "ORTHOPEDIC",
        "PEDIATRIC",
        "ANESTHESIA",
        "RADIOLOGY",
    ),
    "insurer": (
        "INSURANCE",
        "MUTUAL",
        "CASUALTY",
        "INDEMNITY",
        "ASSURANCE",
        "UNDERWRITERS",
        "FIDELITY",
        "GUARANTY",
        "SURETY",
    ),
    "landlord_or_housing": (
        "APARTMENTS",
        "APARTMENT",
        "APTS",
        "PROPERTY MANAGEMENT",
        "PROPERTIES",
        "REALTY",
        "HOMEOWNERS ASSOCIATION",
        "CONDOMINIUM",
        "CONDO ASSOCIATION",
        "HOUSING",
    ),
}
# Judgment kind from the case's own case type, matched the same way; first kind that matches.
KIND_ORDER = (
    "lien_or_certified_copy",
    "confession",
    "magistrate_transfer",
    "foreign_judgment",
    "revival",
    "real_property",
    "contract",
    "tort",
)
KIND_WORDS: dict[str, tuple[str, ...]] = {
    "lien_or_certified_copy": (
        "LIEN",
        "LIENS",
        "TAX",
        "CERTIFIED COPY",
        "JUDGMENT MUNICIPAL",
        "JUDGMENT STATE",
        "JUDGMENT FEDERAL",
        "GOVERNMENT FILING",
        "COMMONWEALTH",
    ),
    "confession": ("CONFESSION", "CONF OF JUDGMENT", "CONFESSED", "JUDGMENT NOTE"),
    "magistrate_transfer": ("MDJ", "M D J", "MAGISTERIAL", "MAGISTRATE", "DISTRICT JUSTICE"),
    "foreign_judgment": ("FOREIGN JUDGMENT", "FOREIGN", "ANOTHER COUNTY"),
    "revival": ("REVIVAL", "REVIVE"),
    "real_property": ("REAL PROPERTY", "MORTGAGE", "FORECLOSURE", "EJECTMENT", "QUIET TITLE"),
    "contract": ("CONTRACT", "CREDIT CARD", "ASSUMPSIT", "DEBT COLLECTION"),
    "tort": ("TORT", "PROFESSIONAL LIABILITY", "MOTOR VEHICLE", "PERSONAL INJURY"),
}


def judgment_kind(case_type: str | None, judgment_type: str | None = None) -> str:
    """The kind of one judgment: its case type by KIND_WORDS (first in KIND_ORDER), else
    `other_case_type`; with no case type, `no_case_type_<judgment_type>`."""
    if not case_type or not case_type.strip():
        return f"no_case_type_{(judgment_type or 'unknown').strip().lower() or 'unknown'}"
    norm = _norm(case_type)
    return next((k for k in KIND_ORDER if _has(norm, KIND_WORDS[k])), "other_case_type")


# Government words that count only at the start of a name ("UNITED STATES FIDELITY ..." is not).
GOVERNMENT_START = ("UNITED STATES", "U S", "USA")
# Whole names (after the same normalising) that are a class by themselves.
EXACT_NAMES: dict[str, str] = {
    "USA": "government",
    "US": "government",
    "U S A": "government",
    "U S": "government",
    "UNITED STATES OF AMERICA": "government",
    "PAUCF": "government",  # PA unemployment compensation fund
    "COMMONWEALTH": "government",
}
BUSINESS_WORDS = (
    "LLC",
    "L L C",
    "INC",
    "INCORPORATED",
    "CORP",
    "CORPORATION",
    "CO",
    "COMPANY",
    "LP",
    "LLP",
    "LTD",
    "PC",
    "ASSOCIATES",
    "ASSOCIATION",
    "ASSN",
    "GROUP",
    "ENTERPRISES",
    "SERVICES",
    "TRUST",
    "PARTNERSHIP",
    "DBA",
    "FUNDING",
    "ACCEPTANCE",
    "CAPITAL",
    "RECOVERY",
    "RECEIVABLES",
    "LIMITED",
    "PLLC",
    "PLC",
    "HOLDINGS",
    "PARTNERS",
    "INVESTMENTS",
    "MANAGEMENT",
    "SOLUTIONS",
    "SYSTEM",
    "SYSTEMS",
    "INDUSTRIES",
    "FOUNDATION",
    "UNIVERSITY",
    "COLLEGE",
    "CENTER",
)

_NON = re.compile(r"[^A-Z0-9]+")


def _norm(name: str) -> str:
    return " " + " ".join(_NON.sub(" ", name.upper()).split()) + " "


def _has(norm: str, words: Iterable[str]) -> bool:
    return any(f" {w} " in norm for w in words)


def creditor_class(name: str | None, party_kind: str | None = None) -> str:
    """The class of one creditor name (module docstring): word lists first, in CLASS_ORDER."""
    if not name or not name.strip():
        return "unknown"
    norm = _norm(name)
    if norm.strip() in EXACT_NAMES:
        return EXACT_NAMES[norm.strip()]
    government = _has(norm, CREDITOR_WORDS["government"]) or any(
        norm.startswith(f" {w} ") for w in GOVERNMENT_START
    )
    if government and not _has(norm, CREDITOR_WORDS["insurer"]):
        return "government"
    for cls in CLASS_ORDER[1:]:
        if cls in CREDITOR_WORDS and _has(norm, CREDITOR_WORDS[cls]):
            return cls
    if party_kind == "org" or _has(norm, BUSINESS_WORDS):
        return "business"
    return "individual"


def first_class(classes: Iterable[str]) -> str:
    """Of several holders' classes, the first in CLASS_ORDER ('unknown' when none)."""
    got = set(classes)
    return next((c for c in CLASS_ORDER if c in got), "unknown")


def amount_band(principal: float | None) -> str:
    if principal is None or principal < 0:
        return "unknown"
    return next(lbl for lbl, lo, hi in AMOUNT_BANDS if lo <= principal < hi)


def _plus_years(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # 29 February
        return d.replace(year=d.year + years, day=28)


def dense_start_year(first_day: date) -> int:
    """The first whole calendar year a source's by-day window covers."""
    return first_day.year if (first_day.month, first_day.day) == (1, 1) else first_day.year + 1


@dataclass(frozen=True)
class Judgment:
    """One judgment row, or one debt merged from rows (all fields from stored rows)."""

    source: str
    uid: str
    entered_on: date
    read_on: date  # the day the source last read it (censoring date)
    kind: str = "unknown"
    creditor: str = "unknown"
    principal: float | None = None
    satisfied_on: date | None = None
    satisfied_undated: bool = False
    vacated_on: date | None = None
    vacated_undated: bool = False
    case_uid: str | None = None  # None: the uid up to its last ':'
    rows: int = 1  # judgment rows behind this debt

    def case(self) -> str:
        return self.case_uid or self.uid.rsplit(":", 1)[0]


def _earliest(dates: Iterable[date | None]) -> date | None:
    got = [d for d in dates if d is not None]
    return min(got) if got else None


def merge_debts(judgments: Iterable[Judgment]) -> list[Judgment]:
    """One Judgment per debt: rows of one source with the same case, entry date and principal
    (a court that enters one judgment row per defendant). The debt is satisfied (vacated) when
    any of its rows is, on the earliest such date; undated only when no row has a date. It
    takes the first creditor class in CLASS_ORDER, the first kind by name, the earliest read
    day, the smallest uid."""
    groups: dict[tuple[str, str, date, float | None], list[Judgment]] = defaultdict(list)
    for j in judgments:
        groups[(j.source, j.case(), j.entered_on, j.principal)].append(j)
    out = []
    for (source, case, entered, principal), js in groups.items():
        sat, vac = _earliest(j.satisfied_on for j in js), _earliest(j.vacated_on for j in js)
        out.append(
            Judgment(
                source=source,
                uid=min(j.uid for j in js),
                entered_on=entered,
                read_on=min(j.read_on for j in js),
                kind=min(j.kind for j in js),
                creditor=first_class(j.creditor for j in js),
                principal=principal,
                satisfied_on=sat,
                satisfied_undated=sat is None and any(j.satisfied_undated for j in js),
                vacated_on=vac,
                vacated_undated=vac is None and any(j.vacated_undated for j in js),
                case_uid=case,
                rows=sum(j.rows for j in js),
            )
        )
    return sorted(out, key=lambda j: (j.source, j.uid))


def within(j: Judgment, years: int) -> tuple[bool, bool, bool] | None:
    """(eligible, satisfied within, vacated within) for one horizon; None when the judgment
    is too young for it (entry + years after the day it was read). An ending dated before
    entry is never within (the table leaves such a judgment out of the shares)."""
    deadline = _plus_years(j.entered_on, years)
    if deadline > j.read_on:
        return None
    sat = j.satisfied_on is not None and j.entered_on <= j.satisfied_on <= deadline
    vac = j.vacated_on is not None and j.entered_on <= j.vacated_on <= deadline
    return True, sat, vac


@dataclass
class _Acc:
    n: int = 0
    rows: int = 0
    satisfied_ever: int = 0
    vacated_ever: int = 0
    undated: int = 0
    before_entry: int = 0
    same_day: int = 0
    elig: dict[int, int] = field(default_factory=lambda: dict.fromkeys(HORIZONS, 0))
    sat: dict[int, int] = field(default_factory=lambda: dict.fromkeys(HORIZONS, 0))
    vac: dict[int, int] = field(default_factory=lambda: dict.fromkeys(HORIZONS, 0))

    def add(self, j: Judgment, same_day_in: bool) -> None:
        self.n += 1
        self.rows += j.rows
        self.satisfied_ever += j.satisfied_on is not None or j.satisfied_undated
        self.vacated_ever += j.vacated_on is not None or j.vacated_undated
        same_day = j.satisfied_on == j.entered_on
        self.same_day += same_day
        before = (j.satisfied_on is not None and j.satisfied_on < j.entered_on) or (
            j.vacated_on is not None and j.vacated_on < j.entered_on
        )
        self.before_entry += before
        undated = j.satisfied_undated or j.vacated_undated
        self.undated += undated
        if undated or before or (same_day and not same_day_in):
            return  # cannot be placed in a horizon: out of every share's denominator
        for h in HORIZONS:
            w = within(j, h)
            if w is None:
                continue
            self.elig[h] += 1
            self.sat[h] += w[1]
            self.vac[h] += w[2]


def _share(num: int, den: int, min_n: int) -> str:
    if den == 0:
        return NOT_OLD
    if den < min_n:
        return TOO_FEW
    return f"{num / den:.3f}"


def _shares(num: Mapping[int, int], a: _Acc, printed: bool, min_n: int) -> dict[int, str]:
    if not printed:
        return dict.fromkeys(HORIZONS, NOT_PRINTED)
    if a.n < min_n:
        return dict.fromkeys(HORIZONS, TOO_FEW)
    return {h: _share(num[h], a.elig[h], min_n) for h in HORIZONS}


@dataclass(frozen=True)
class HistoryRow:
    source: str
    kind: str
    creditor: str
    band: str
    cohort: str  # entry year, "all" (every dense year pooled) or FIXED
    n: int  # debts
    rows: int  # judgment rows behind them
    satisfied_ever: int
    vacated_ever: int
    undated: int
    ended_before_entry: int
    satisfied_on_entry_day: int
    eligible: Mapping[int, int]
    satisfied: Mapping[int, str]
    vacated: Mapping[int, str]

    def flat(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "source": self.source,
            "kind": self.kind,
            "creditor_class": self.creditor,
            "amount_band": self.band,
            "entry_cohort": self.cohort,
            "n_debts": self.n,
            "n_judgment_rows": self.rows,
            "satisfied_ever": self.satisfied_ever,
            "vacated_ever": self.vacated_ever,
            "undated_endings": self.undated,
            "ended_before_entry": self.ended_before_entry,
            "satisfied_dated_same_day_as_entry": self.satisfied_on_entry_day,
        }
        for h in HORIZONS:
            d[f"n_{h}y"] = self.eligible[h]
            d[f"satisfied_{h}y"] = self.satisfied[h]
        for h in HORIZONS:
            d[f"vacated_{h}y"] = self.vacated[h]
        return d


# Which dimensions a row splits on; the others are ALL. Every set keeps source and cohort.
GROUPINGS: tuple[tuple[bool, bool, bool], ...] = (
    (False, False, False),  # source x cohort
    (True, False, False),  # x kind
    (False, True, False),  # x creditor class
    (False, False, True),  # x amount band
    (False, True, True),  # x class x band
    (True, True, True),  # x kind x class x band
)
AFTER_READ = "entered_after_read"  # not_recorded key: an entry date after the read day


def history_table(
    judgments: Iterable[Judgment],
    dense_start: Mapping[str, int],
    min_n: int = MIN_N,
    *,
    same_day_in: bool = False,
) -> tuple[list[HistoryRow], dict[str, dict[str, int]]]:
    """(rows, not_recorded). Rows count debts (merge_debts) entered in or after their source's
    dense start year and on or before the day they were read. not_recorded counts the other
    debts per source: by entry year (before the dense start) and under AFTER_READ; never in a
    share. same_day_in puts satisfactions dated the entry day back into the shares."""
    accs: dict[tuple[str, str, str, str, str], _Acc] = defaultdict(_Acc)
    not_recorded: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    prints: dict[str, set[str]] = defaultdict(set)  # ending kinds a source shows at all
    for j in merge_debts(judgments):
        if j.satisfied_on is not None or j.satisfied_undated:
            prints[j.source].add("satisfied")
        if j.vacated_on is not None or j.vacated_undated:
            prints[j.source].add("vacated")
        y = j.entered_on.year
        if j.entered_on > j.read_on:
            not_recorded[j.source][AFTER_READ] += 1
            continue
        if y < dense_start.get(j.source, 0):
            not_recorded[j.source][str(y)] += 1
            continue
        cohorts = (str(y), ALL, FIXED) if within(j, max(HORIZONS)) else (str(y), ALL)
        for by_kind, by_class, by_band in GROUPINGS:
            for cohort in cohorts:
                key = (
                    j.source,
                    j.kind if by_kind else ALL,
                    j.creditor if by_class else ALL,
                    amount_band(j.principal) if by_band else ALL,
                    cohort,
                )
                accs[key].add(j, same_day_in)
    rows = []
    for key in sorted(accs):
        a = accs[key]
        rows.append(
            HistoryRow(
                *key,
                n=a.n,
                rows=a.rows,
                satisfied_ever=a.satisfied_ever,
                vacated_ever=a.vacated_ever,
                undated=a.undated,
                ended_before_entry=a.before_entry,
                satisfied_on_entry_day=a.same_day,
                eligible=dict(a.elig),
                satisfied=_shares(a.sat, a, "satisfied" in prints[key[0]], min_n),
                vacated=_shares(a.vac, a, "vacated" in prints[key[0]], min_n),
            )
        )
    return rows, {s: dict(v) for s, v in not_recorded.items()}


# --- reading the lake ---------------------------------------------------------------------


def _files(lake: Path, source: str, table: str) -> list[str]:
    return sorted(p.as_posix() for p in (lake / source / table).glob("*.parquet"))


def _view(con: duckdb.DuckDBPyConnection, name: str, files: list[str]) -> bool:
    """View `name` over the current rows of these lake files (no superseded_at); False when
    there are none. The paths are the lake's own file names and `name` is ours, never user
    text."""
    if not files:
        return False
    src = f"read_parquet({files}, union_by_name = true)"
    cols = {str(r[0]) for r in con.execute(f"DESCRIBE SELECT * FROM {src}").fetchall()}  # noqa: S608
    where = " WHERE superseded_at IS NULL" if "superseded_at" in cols else ""
    con.execute(f"CREATE OR REPLACE TEMP VIEW {name} AS SELECT * FROM {src}{where}")  # noqa: S608
    return True


def source_first_day(source: str, config_dir: Path = Path("config/courts_state")) -> date | None:
    p = config_dir / f"{source}.yaml"
    if not p.exists():
        return None
    v = (yaml.safe_load(p.read_text()) or {}).get("first_day")
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)) if v else None


_JUDGMENTS = """
CREATE TEMP TABLE j AS
SELECT judgment_uid, case_uid, TRY_CAST(entered_on AS DATE) AS e, CAST(retrieved_at AS DATE) AS r,
       judgment_type AS jt, TRY_CAST(principal AS DOUBLE) AS p, NULL::VARCHAR AS ct
FROM v_judgment
QUALIFY row_number() OVER (PARTITION BY judgment_uid ORDER BY retrieved_at DESC) = 1
"""
_CASE_TYPES = """
UPDATE j SET ct = c.case_type
FROM (SELECT case_uid, arg_max(case_type, retrieved_at) AS case_type FROM v_case GROUP BY 1) c
WHERE c.case_uid = j.case_uid
"""
_ENDINGS = """
SELECT judgment_uid, event, min(TRY_CAST(event_date AS DATE)), bool_or(event_date IS NULL)
FROM v_event WHERE event IN ('satisfied', 'vacated') GROUP BY 1, 2
"""
_PARTIES = """
CREATE TEMP TABLE p AS
SELECT party_id, any_value(raw_name) AS n, any_value(party_kind) AS k FROM v_party GROUP BY 1
"""
_HOLDERS = """
SELECT h.claim_uid, p.n, p.k FROM v_holder h JOIN p ON p.party_id = h.holder_party_id
WHERE h.claim_kind = 'judgment' AND h.via = 'original'
"""
_PLAINTIFFS = """
SELECT j.judgment_uid, p.n, p.k FROM j
JOIN v_case_party c ON c.case_uid = j.case_uid AND c.role = 'plaintiff'
JOIN p ON p.party_id = c.party_id
"""


def load_source(lake: Path, source: str) -> list[Judgment]:
    """Every current judgment of one source, with its endings and holder class."""
    con = duckdb.connect()
    if not _view(con, "v_judgment", _files(lake, source, "judgment")):
        return []
    con.execute(_JUDGMENTS)
    if _view(con, "v_case", _files(lake, source, "court_case")):
        con.execute(_CASE_TYPES)
    ends: dict[str, dict[str, tuple[date | None, bool]]] = defaultdict(dict)
    if _view(con, "v_event", _files(lake, source, "judgment_event")):
        for uid, ev, d, undated in con.execute(_ENDINGS).fetchall():
            ends[uid][ev] = (d, bool(undated) and d is None)
    classes: dict[str, list[str]] = defaultdict(list)
    if _view(con, "v_party", _files(lake, source, "party")):
        con.execute(_PARTIES)
        if _view(con, "v_holder", _files(lake, source, "claim_holder")):
            for uid, n, k in con.execute(_HOLDERS).fetchall():
                classes[uid].append(creditor_class(n, k))
        if _view(con, "v_case_party", _files(lake, source, "case_party")):
            plaintiff: dict[str, list[str]] = defaultdict(list)
            for uid, n, k in con.execute(_PLAINTIFFS).fetchall():
                plaintiff[uid].append(creditor_class(n, k))
            for uid, cl in plaintiff.items():  # only judgments with no holder row
                if uid not in classes:
                    classes[uid] = cl
    out = []
    rows = con.execute("SELECT judgment_uid, case_uid, e, r, jt, ct, p FROM j").fetchall()
    for uid, case_uid, e, r, jt, ct, p in rows:
        if e is None or r is None:
            continue
        s = ends.get(uid, {})
        sat, vac = s.get("satisfied", (None, False)), s.get("vacated", (None, False))
        out.append(
            Judgment(
                source=source,
                uid=uid,
                entered_on=e,
                read_on=r,
                kind=judgment_kind(ct, jt),
                creditor=first_class(classes.get(uid, ())),
                principal=p,
                satisfied_on=sat[0],
                satisfied_undated=sat[1],
                vacated_on=vac[0],
                vacated_undated=vac[1],
                case_uid=case_uid,
            )
        )
    return out


# --- output -------------------------------------------------------------------------------

LABEL = (
    "Satisfaction history: shares of past judgments one court recorded as satisfied or "
    "vacated. Not a forecast for any one debtor. Not for credit, insurance, employment or "
    "housing decisions, and not a consumer report (FCRA)."
)


def write(
    rows: Sequence[HistoryRow],
    not_recorded: Mapping[str, Mapping[str, int]],
    dense_start: Mapping[str, int],
    out: Path,
    stem: str = "satisfaction_history",
) -> tuple[Path, Path]:
    out.mkdir(parents=True, exist_ok=True)
    flat = [r.flat() for r in rows]
    csv_path, json_path = out / f"{stem}.csv", out / f"{stem}.json"
    with csv_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(flat[0]) if flat else ["source"])
        w.writeheader()
        w.writerows(flat)
    doc = {
        "label": LABEL,
        "counts": "n_debts (rows of one case with the same entry date and principal are one debt)",
        "min_n": MIN_N,
        "horizons_years": list(HORIZONS),
        "dense_start_year": dict(dense_start),
        "not_recorded": {s: dict(sorted(v.items())) for s, v in not_recorded.items()},
        "rows": flat,
    }
    json_path.write_text(json.dumps(doc, indent=1, sort_keys=False) + "\n")
    return csv_path, json_path


_SHORT = {TOO_FEW: "few", NOT_OLD: "young", NOT_PRINTED: "none"}


def _line(r: HistoryRow, label: str) -> str:
    def cell(v: str) -> str:
        if v[:1].isdigit():
            return f"{float(v):6.1%}"
        return f"{_SHORT.get(v, v):>6}"

    s = " ".join(cell(r.satisfied[h]) for h in HORIZONS)
    v = " ".join(cell(r.vacated[h]) for h in HORIZONS)
    return f"  {label:<24} {r.n:>8,} {r.rows:>8,}  sat {s}   vac {v}"


def summary(
    rows: Sequence[HistoryRow],
    not_recorded: Mapping[str, Mapping[str, int]],
    dense_start: Mapping[str, int],
) -> str:
    hz = "/".join(f"{h}y" for h in HORIZONS)
    lines = [
        LABEL,
        f"shares within {hz} of entry, cohort {FIXED}: debts entered in dense years and read"
        f" {max(HORIZONS)}+ years after entry (columns: debts, judgment rows); few = under"
        f" {MIN_N}, young = not old enough, none = the source prints no such ending",
        "",
    ]
    for src in sorted({r.source for r in rows} | set(not_recorded)):
        nr = dict(not_recorded.get(src, {}))
        after = nr.pop(AFTER_READ, 0)
        top = next(
            (r for r in rows if r.source == src and (r.kind, r.creditor, r.band, r.cohort)
             == (ALL, ALL, ALL, FIXED)),
            None,
        )  # fmt: skip
        same = top.satisfied_on_entry_day if top else 0
        before = top.ended_before_entry if top else 0
        lines.append(
            f"{src}  (dense from {dense_start.get(src, '?')}; {sum(nr.values()):,} earlier debts"
            f" and {after:,} entered after the read day not recorded; in the cohort, {same:,}"
            f" satisfactions dated the entry day and {before:,} dated before it are out of the"
            " shares)"
        )
        for r in rows:
            if r.source == src and r.cohort == FIXED and r.band == ALL and r.kind == ALL:
                lines.append(_line(r, "all" if r.creditor == ALL else r.creditor))
        lines.append("")
    return "\n".join(lines)


def similar_rows(rows: Sequence[HistoryRow], j: Judgment) -> list[HistoryRow]:
    """The history of judgments similar to j (same source; same kind, class, band, then
    coarser), cohort FIXED, narrowest first. A description of past judgments, not of j."""
    band = amount_band(j.principal)
    want = [
        (j.kind, j.creditor, band),
        (ALL, j.creditor, band),
        (ALL, j.creditor, ALL),
        (ALL, ALL, band),
        (ALL, ALL, ALL),
    ]
    idx = {
        (r.kind, r.creditor, r.band): r for r in rows if r.source == j.source and r.cohort == FIXED
    }
    return [idx[k] for k in want if k in idx]


def _dense(sources: Sequence[str], overrides: Sequence[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for s in sources:
        fd = source_first_day(s)
        if fd is not None:
            out[s] = dense_start_year(fd)
    for o in overrides:
        s, _, y = o.partition("=")
        out[s] = int(y)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="equity.payoff_history",
        description="Satisfaction history of past court judgments (not a forecast for a debtor).",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("table", help="write the satisfaction-history table")
    t.add_argument("sources", nargs="+")
    t.add_argument(
        "--same-day-in",
        action="store_true",
        help="also write a second table with entry-day satisfactions kept in the shares",
    )
    sm = sub.add_parser(
        "similar",
        help="the satisfaction history of past judgments similar to one judgment (not a "
        "forecast for it)",
    )
    sm.add_argument("source")
    sm.add_argument("judgment_uid")
    for p in (t, sm):
        p.add_argument("--lake", type=Path, default=Path("data/lake"))
        p.add_argument("--out", type=Path, default=Path("data/derived/satisfaction_history"))
        p.add_argument("--dense-start", action="append", default=[], metavar="SOURCE=YEAR")
    a = ap.parse_args(argv)
    sources = list(a.sources) if a.cmd == "table" else [a.source]
    dense = _dense(sources, a.dense_start)
    missing = [s for s in sources if s not in dense]
    if missing:
        print(
            f"no first_day for {', '.join(missing)}: pass --dense-start SOURCE=YEAR",
            file=sys.stderr,
        )
        return 2
    judgments = [j for s in sources for j in load_source(a.lake, s)]
    rows, nr = history_table(judgments, dense)
    if a.cmd == "table":
        csv_path, json_path = write(rows, nr, dense, a.out)
        print(summary(rows, nr, dense))
        print(f"wrote {csv_path} and {json_path} ({len(rows):,} rows)")
        if a.same_day_in:
            rows2, nr2 = history_table(judgments, dense, same_day_in=True)
            c2, j2 = write(rows2, nr2, dense, a.out, "satisfaction_history_same_day_in")
            print("\nwith satisfactions dated the entry day kept in the shares:")
            print(summary(rows2, nr2, dense))
            print(f"wrote {c2} and {j2} ({len(rows2):,} rows)")
        return 0
    debts = merge_debts(judgments)
    row = next((j for j in judgments if j.uid == a.judgment_uid), None)
    if row is None:
        print(f"{a.judgment_uid}: not in {sources[0]}", file=sys.stderr)
        return 1
    print(LABEL)
    print("History of similar past judgments. It describes them, not this judgment.")
    if row.entered_on.year < dense[row.source]:
        print(
            f"entered {row.entered_on.year}, before the source's dense start "
            f"{dense[row.source]}: endings not recorded there, no history shown"
        )
        return 0
    mine = next(d for d in debts if d.source == row.source and d.case() == row.case()
                and d.entered_on == row.entered_on and d.principal == row.principal)  # fmt: skip
    print(f"similar = kind {mine.kind}, creditor class {mine.creditor}, "
          f"amount band {amount_band(mine.principal)}")  # fmt: skip
    print(f"  {'kind/class/band':<24} {'debts':>8} {'rows':>8}")
    for r in similar_rows(rows, mine):
        print(_line(r, f"{r.kind}/{r.creditor}/{r.band}"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
