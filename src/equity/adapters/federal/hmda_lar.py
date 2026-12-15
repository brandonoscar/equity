"""Home Mortgage Disclosure Act loan records from the FFIEC HMDA Data Browser (free, no login,
no key): the public modified Loan/Application Register, originated loans only, one activity
year and county at a time.

    https://ffiec.cfpb.gov/v2/data-browser-api/view/csv?years=2023&counties=49049&actions_taken=1
        answers 301 to a CSV of the query on files.ffiec.cfpb.gov (99 columns, one row per
        loan; Utah County 2023: 17,074 rows)
    https://ffiec.cfpb.gov/v2/data-browser-api/view/filers?years=2023&counties=49049
        {"institutions": [{"lei", "name", "count", "period"}]}: the name of each LEI

Data Browser API documentation: https://ffiec.cfpb.gov/documentation/api/data-browser/; field
definitions: https://ffiec.cfpb.gov/documentation/publications/loan-level-datasets/
lar-data-fields. ffiec.cfpb.gov robots.txt: "User-agent: * / Disallow:" (2026-12-14).

Loan terms only (COLUMNS). The published file also carries the applicant's and co-applicant's
ethnicity, race, sex and age, income, debt-to-income ratio, credit score type, denial
reasons, automated underwriting system and tract demographics; fetch() drops every one of
them before the content is stored, so none reaches the raw store or the lake. The file names
no borrower and no property address: an HMDA row is a loan of some size, rate and term by
some lender in some tract, nothing more (equity.hmda_candidates proposes which recorded
mortgage could be which loan, as a candidate).

Partitions: (year, county) for every county in config/hmda.yaml and every year from its
first_year to last_year. fetch(year=YYYY, county=CCCCC[, limit=N]): limit keeps the first N
rows (fixtures).
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar

import yaml

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext, canonical_json

API = "https://ffiec.cfpb.gov/v2/data-browser-api/view"
DOCS = "https://ffiec.cfpb.gov/documentation/api/data-browser/"
CONFIG = Path("config/hmda.yaml")
DATASET = "ffiec_data_browser"
# The published columns loaded, as the file names them. Nothing else leaves fetch().
COLUMNS = (
    "activity_year", "lei", "state_code", "county_code", "census_tract",
    "derived_loan_product_type", "derived_dwelling_category", "action_taken",
    "purchaser_type", "loan_type", "loan_purpose", "lien_status", "reverse_mortgage",
    "open-end_line_of_credit", "business_or_commercial_purpose", "loan_amount",
    "loan_to_value_ratio", "interest_rate", "rate_spread", "hoepa_status", "loan_term",
    "prepayment_penalty_term", "intro_rate_period", "negative_amortization",
    "interest_only_payment", "balloon_payment", "other_nonamortizing_features",
    "property_value", "construction_method", "occupancy_type",
    "manufactured_home_secured_property_type", "manufactured_home_land_property_interest",
    "total_units",
)  # fmt: skip
# Integer code columns: the published code, kept as published (1111 = exempt).
CODES = (
    "action_taken", "purchaser_type", "loan_type", "loan_purpose", "lien_status",
    "reverse_mortgage", "open-end_line_of_credit", "business_or_commercial_purpose",
    "hoepa_status", "negative_amortization", "interest_only_payment", "balloon_payment",
    "other_nonamortizing_features", "construction_method", "occupancy_type",
    "manufactured_home_secured_property_type", "manufactured_home_land_property_interest",
)  # fmt: skip
NUMBERS = ("loan_amount", "interest_rate", "rate_spread", "loan_to_value_ratio",
           "property_value")  # fmt: skip
INTEGERS = ("loan_term", "intro_rate_period", "prepayment_penalty_term")
FIRST_YEAR = 2018  # the first year of the current LAR format (interest rate, loan term)


class HmdaError(RuntimeError):
    pass


def csv_url(year: int, county: str) -> str:
    return f"{API}/csv?years={year}&counties={county}&actions_taken=1"


def filers_url(year: int, county: str) -> str:
    return f"{API}/filers?years={year}&counties={county}"


def load_config(path: Path = CONFIG) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text()) or {}
    counties = [str(c) for c in data.get("counties") or []]
    bad = [c for c in counties if not re.fullmatch(r"\d{5}", c)]
    if bad:
        raise ValueError(f"{path}: counties must be 5-digit FIPS codes: {bad}")
    first, last = int(data["first_year"]), int(data["last_year"])
    if not FIRST_YEAR <= first <= last:
        raise ValueError(f"{path}: need {FIRST_YEAR} <= first_year <= last_year")
    return {"counties": counties, "first_year": first, "last_year": last}


def code(text: str | None) -> int | None:
    t = (text or "").strip()
    return int(t) if re.fullmatch(r"-?\d+", t) else None


def num(text: str | None) -> float | None:
    """A published number; None for NA, Exempt or blank."""
    t = (text or "").strip()
    try:
        return float(t) if t and t.upper() not in ("NA", "EXEMPT") else None
    except ValueError:
        return None


def keep_columns(raw: bytes, limit: int | None) -> tuple[list[str], list[list[str]]]:
    """The published header and rows, cut to COLUMNS (the rest is dropped here)."""
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig")))
    header = next(reader, [])
    missing = [c for c in COLUMNS if c not in header]
    if missing:
        raise HmdaError(f"HMDA CSV header lacks {missing}")
    pos = [header.index(c) for c in COLUMNS]
    rows: list[list[str]] = []
    for r in reader:
        if not r:
            continue
        rows.append([r[i] if i < len(r) else "" for i in pos])
        if limit is not None and len(rows) >= limit:
            break
    return list(COLUMNS), rows


def filer_names(raw: bytes) -> dict[str, str]:
    data = json.loads(raw)
    out: dict[str, str] = {}
    for f in data.get("institutions") or []:
        lei, name = str(f.get("lei") or "").strip(), str(f.get("name") or "").strip()
        if lei and name:
            out[lei] = name
    return dict(sorted(out.items()))


class HmdaLar(Adapter):
    source_id: ClassVar[str] = "us.ffiec.hmda_lar"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "api"
    pii_fields: ClassVar[tuple[str, ...]] = ()  # the public LAR names no borrower

    def __init__(self, client: PoliteClient | None = None, config: Path = CONFIG) -> None:
        self.client = client or PoliteClient(min_interval_s=2.0, timeout_s=300.0)
        self.config = config

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "loan_disclosure",
            "jurisdiction": "US",
            "access_method": "api",
            "base_url": f"{API}/csv",
            "terms_url": DOCS,
            "terms_summary": (
                "FFIEC HMDA Data Browser API (CFPB), public modified LAR by year and county, "
                "free, no login or key. U.S. government data published for public use. "
                "Loaded: loan-term columns only; applicant ethnicity, race, sex, age, income, "
                "DTI, credit score type, denial reasons, AUS and tract demographics are "
                "dropped at fetch. ffiec.cfpb.gov robots.txt allows all."
            ),
            "terms_checked_on": "2026-12-14",
            "robots_checked_on": "2026-12-14",
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        cfg = load_config(self.config)
        for year in range(cfg["first_year"], cfg["last_year"] + 1):
            for county in cfg["counties"]:
                yield {"year": str(year), "county": county}

    def fetch(self, request: FetchRequest) -> Fetched:
        p = request.params
        year, county = str(p.get("year") or ""), str(p.get("county") or "")
        if not (re.fullmatch(r"20\d\d", year) and int(year) >= FIRST_YEAR):
            raise ValueError(f"{self.source_id}: year must be {FIRST_YEAR} or later")
        if not re.fullmatch(r"\d{5}", county):
            raise ValueError(f"{self.source_id}: county must be a 5-digit FIPS code")
        limit = int(p["limit"]) if p.get("limit") else None
        names = self.client.get(filers_url(int(year), county))
        if names.status != 200:
            raise HmdaError(f"{self.source_id}: filers HTTP {names.status}")
        url = csv_url(int(year), county)
        resp = self.client.get(url)
        if resp.status != 200:
            raise HmdaError(f"{self.source_id}: HTTP {resp.status} for {url}")
        header, rows = keep_columns(resp.content, limit)
        leis = {r[header.index("lei")] for r in rows}
        filers = {k: v for k, v in filer_names(names.content).items() if k in leis}
        body = {"url": url, "year": int(year), "county": county, "filers": filers,
                "header": header, "rows": rows}  # fmt: skip
        return Fetched(self.source_id, url, resp.retrieved_at, 200, canonical_json(body),
                       "application/json")  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        header: list[str] = list(data["header"])
        filers: dict[str, str] = dict(data.get("filers") or {})
        seen: dict[str, int] = {}
        for row in data.get("rows") or []:
            r = dict(zip(header, row, strict=False))
            year = code(r.get("activity_year"))
            county = (r.get("county_code") or "").strip()
            lei = (r.get("lei") or "").strip()
            state = (r.get("state_code") or "").strip()
            action = code(r.get("action_taken"))
            if (year is None or year < FIRST_YEAR or not re.fullmatch(r"\d{5}", county)
                    or not lei or len(state) != 2 or action is None):  # fmt: skip
                continue
            digest = hashlib.sha256(canonical_json(r)).hexdigest()[:16]
            base = f"{year}:{county}:{digest}"
            seen[base] = seen.get(base, 0) + 1
            uid = base if seen[base] == 1 else f"{base}:{seen[base]}"
            tract = (r.get("census_tract") or "").strip()
            ctx = RecordContext(fetched, county, uid, "hmda_loan", r)
            yield ctx.source_record()
            yield ctx.fact(
                "hmda_loan", loan_uid=uid, activity_year=year, lei=lei,
                respondent_name=filers.get(lei), state=state, county_fips=county,
                census_tract=tract if re.fullmatch(r"\d{11}", tract) else None,
                tract_vintage="2010" if year <= 2021 else "2020",
                **{c.replace("-", "_"): code(r.get(c)) for c in CODES},
                derived_loan_product_type=(r.get("derived_loan_product_type") or None),
                derived_dwelling_category=(r.get("derived_dwelling_category") or None),
                **{c: num(r.get(c)) for c in NUMBERS},
                **{c: code(r.get(c)) for c in INTEGERS},
                total_units=(r.get("total_units") or "").strip() or None,
                dataset=DATASET,
            )  # fmt: skip

    def health(self) -> HealthReport:
        resp = self.client.get(filers_url(2023, "49049"))
        ok = resp.status == 200 and b"institutions" in resp.content
        return HealthReport(self.source_id, ok, datetime.now(UTC), f"filers HTTP {resp.status}")
