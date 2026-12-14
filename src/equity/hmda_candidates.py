"""Which HMDA loans could be a recorded mortgage: candidate loan terms (rate, term, program)
for a mortgage or deed of trust, by a written rule over the loaded hmda_loan rows, written as
mortgage_loan_candidate rows (V0047).

    uv run python -m equity.hmda_candidates --county 49049

The public HMDA file names no borrower and no property, so no HMDA row is ever known to be a
given mortgage. A candidate is a loan that passes every test below; a document with exactly
one candidate still has only a candidate. Loan terms copied onto a row are the HMDA row's,
cited by loan_row_id, never the document's.

Inputs (current rows from the lake, data/lake/*/<table>/*.parquet):
  instrument, instrument_party, party  the county's MORTGAGE and DEED_OF_TRUST documents
                     (jurisdiction = the county FIPS) and their lender / beneficiary parties
  instrument_parcel, point_in_area     the census tracts of the documents' parcels
                     (equity.area_points; boundary vintage tiger2010 = 2010 tracts, tiger2020
                     and later = 2020 tracts)
  tract_relationship                   the Census 2020-to-2010 tract relationship file
  hmda_loan                            the county's HMDA originations

Rule hmda.loan_candidate, version 1. A loan is a candidate for a document when all hold:
  * Same county: the loan's county_fips is the document's jurisdiction.
  * Year: the loan's activity_year is the year the document was signed (executed_on) when
    the document states it; otherwise the year it was recorded, or the year before when it
    was recorded in January or February. Only years whose HMDA rows for the county are loaded
    are searched; a document with none gets no row.
  * Lender: lender_key(the HMDA respondent name) equals lender_key(a lender or beneficiary
    party's name on the document). lender_key: upper case; a trailing NATIONAL ASSOCIATION
    becomes NA; then the matcher's org_key (punctuation dropped, one trailing entity form
    removed, equity.matching.entities) and org_loose (AND, THE and & dropped, then every
    character but A-Z and 0-9). A document with no such party gets no row.
  * Amount: when the document states a principal amount above zero, the loan's loan_amount
    is the midpoint of the $10,000 interval holding it (floor(amount / 10,000) * 10,000 +
    5,000), which is how HMDA publishes the amount. With no amount, this test is skipped.
  * Tract: for a loan of a 2020-tract year (2022 on), a parcel of the document lies in the
    loan's census_tract by its 2020-vintage point_in_area row; for a 2010-tract year (2018-
    2021), by its tiger2010 point_in_area row, or, with none, the loan's tract shares area
    with the parcel's 2020 tract in tract_relationship. When the document has no parcel
    tract of the needed kind, this test is skipped (county-level). A loan with no published
    tract fails the test whenever the test applies.
One row per (document, candidate) for 1 to 10 candidates; else one row with no loan
(candidates 0, or more than 10). loan_candidate_of counts the documents of the run a listed
loan is a candidate for. No ranking among candidates and no likelihood: a search chooses.

Output: data/lake/us.ffiec.hmda_lar/mortgage_loan_candidate/<county_fips>.parquet (rewritten
per run), so the lake catalog shows it as the mortgage_loan_candidate view.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb

from equity.flood_zones import _globs, _read
from equity.matching.entities import org_key_macro
from equity.matching.resolve import ORG_LOOSE_MACRO
from equity.schema.ids import stable_id

RULE_ID = "hmda.loan_candidate"
RULE_VERSION = "1"
TABLE = "mortgage_loan_candidate"
SOURCE_ID = "us.ffiec.hmda_lar"
LAKE = Path("data/lake")
MAX_LISTED = 10
BASIS_ORDER = ("tract", "tract_2010_overlap", "county")  # strongest first
# Terms copied from the HMDA row onto a listed candidate.
TERMS = ("activity_year", "lei", "respondent_name", "census_tract", "loan_amount", "loan_type",
         "loan_purpose", "lien_status", "open_end_line_of_credit", "interest_rate",
         "rate_spread", "loan_term", "intro_rate_period", "balloon_payment",
         "interest_only_payment", "occupancy_type", "loan_to_value_ratio",
         "property_value")  # fmt: skip
LENDER_KEY_MACRO = """
CREATE OR REPLACE MACRO lender_key(n) AS org_loose(org_key(
    regexp_replace(upper(coalesce(n, '')), '[ ,]+NATIONAL ASSOCIATION\\s*$', ' NA')));
"""


@dataclass(frozen=True)
class Doc:
    instrument_uid: str
    source_id: str
    row_id: str
    doc_type: str
    recorded_on: date
    executed_on: date | None
    principal_amount: Decimal | None
    lender_keys: tuple[str, ...]
    tracts_2020: frozenset[str]
    tracts_2010: frozenset[str]


@dataclass(frozen=True)
class Loan:
    row_id: str
    loan_uid: str
    source_id: str
    key: str
    activity_year: int
    census_tract: str | None
    loan_amount: float | None
    terms: Mapping[str, Any]


def years_for(doc: Doc) -> list[int]:
    if doc.executed_on is not None:
        return [doc.executed_on.year]
    y = doc.recorded_on.year
    return [y - 1, y] if doc.recorded_on.month <= 2 else [y]


def amount_band(amount: Decimal | None) -> float | None:
    """The HMDA published value for a stated amount: the midpoint of its $10,000 interval."""
    if amount is None or amount <= 0:
        return None
    return float(math.floor(amount / 10_000) * 10_000 + 5_000)


def tract_test(doc: Doc, year: int,
               rel: Mapping[str, frozenset[str]]) -> tuple[frozenset[str] | None, str]:  # fmt: skip
    """(the tracts a loan of this year must lie in, or None for no tract test; the basis)."""
    if year >= 2022:
        return (doc.tracts_2020, "tract") if doc.tracts_2020 else (None, "county")
    if doc.tracts_2010:
        return doc.tracts_2010, "tract"
    related = frozenset(t10 for t20 in doc.tracts_2020 for t10 in rel.get(t20, ()))
    return (related, "tract_2010_overlap") if related else (None, "county")


def link(docs: Sequence[Doc], loans: Sequence[Loan], rel: Mapping[str, frozenset[str]],
         fips: str, computed_on: date) -> list[dict[str, Any]]:  # fmt: skip
    """mortgage_loan_candidate rows (pure: the rule above, nothing else)."""
    index: dict[tuple[int, str], list[Loan]] = defaultdict(list)
    for loan in sorted(loans, key=lambda x: x.row_id):
        if loan.key:
            index[(loan.activity_year, loan.key)].append(loan)
    loaded = {loan.activity_year for loan in loans}
    found: list[tuple[Doc, list[int], str, list[Loan]]] = []
    for doc in sorted(docs, key=lambda d: (d.instrument_uid, d.source_id, d.row_id)):
        years = [y for y in years_for(doc) if y in loaded]
        if not years or not doc.lender_keys:
            continue
        band = amount_band(doc.principal_amount)
        bases: set[str] = set()
        cands: dict[str, Loan] = {}
        for y in years:
            allowed, basis = tract_test(doc, y, rel)
            bases.add(basis)
            for k in doc.lender_keys:
                for loan in index.get((y, k), ()):
                    if band is not None and loan.loan_amount != band:
                        continue
                    if allowed is not None and loan.census_tract not in allowed:
                        continue
                    cands[loan.row_id] = loan
        found.append((doc, years, max(bases, key=BASIS_ORDER.index),
                      [cands[k] for k in sorted(cands)]))  # fmt: skip
    of = Counter(loan.row_id for _d, _y, _b, cs in found for loan in cs)
    out: list[dict[str, Any]] = []
    for doc, years, basis, listed_all in found:
        tracts = sorted([f"2020:{t}" for t in doc.tracts_2020]
                        + [f"2010:{t}" for t in doc.tracts_2010])  # fmt: skip
        base: dict[str, Any] = {
            "rule_id": RULE_ID, "rule_version": RULE_VERSION, "computed_on": computed_on,
            "instrument_uid": doc.instrument_uid, "instrument_source_id": doc.source_id,
            "instrument_row_id": doc.row_id, "county_fips": fips, "doc_type": doc.doc_type,
            "recorded_on": doc.recorded_on, "executed_on": doc.executed_on,
            "principal_amount": doc.principal_amount,
            "lender_keys": ";".join(doc.lender_keys), "tract_basis": basis,
            "parcel_tracts": ";".join(tracts) or None,
            "years_searched": ";".join(str(y) for y in years), "candidates": len(listed_all),
        }  # fmt: skip
        listed: list[Loan | None] = (list(listed_all) if 1 <= len(listed_all) <= MAX_LISTED
                                     else [None])  # fmt: skip
        for pick in listed:
            row: dict[str, Any] = {**base, **dict.fromkeys(TERMS), "loan_row_id": None,
                                   "loan_uid": None, "loan_source_id": None,
                                   "loan_candidate_of": None}  # fmt: skip
            if pick is not None:
                row.update({t: pick.terms.get(t) for t in TERMS})
                row.update({"loan_row_id": pick.row_id, "loan_uid": pick.loan_uid,
                            "loan_source_id": pick.source_id,
                            "loan_candidate_of": of[pick.row_id]})  # fmt: skip
            row["row_id"] = stable_id(RULE_ID, RULE_VERSION, doc.row_id,
                                      pick.row_id if pick else "-")  # fmt: skip
            out.append(row)
    return out


def _macros(con: duckdb.DuckDBPyConnection) -> None:
    org_key_macro(con)
    con.execute(ORG_LOOSE_MACRO)
    con.execute(LENDER_KEY_MACRO)


def lender_key(con: duckdb.DuckDBPyConnection, name: str) -> str:
    _macros(con)
    row = con.execute("SELECT lender_key(?)", [name]).fetchone()
    return "" if row is None else str(row[0])


def _src(files: Iterable[str]) -> str:
    return "read_parquet([" + ", ".join(f"'{f}'" for f in files) + "], union_by_name = true)"


def documents(con: duckdb.DuckDBPyConnection, lake: Path, fips: str) -> list[Doc]:
    inst, ip, party = (_globs(lake, t) for t in ("instrument", "instrument_party", "party"))
    if not (inst and ip and party):
        return []
    _macros(con)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE hc_docs AS
        SELECT instrument_uid, source_id, row_id, doc_type, recorded_on, executed_on,
               principal_amount
        FROM {_src(inst)}
        WHERE superseded_at IS NULL AND jurisdiction = ?
          AND doc_type IN ('MORTGAGE', 'DEED_OF_TRUST')
        QUALIFY row_number() OVER (PARTITION BY instrument_uid ORDER BY source_id, row_id) = 1
    """, [fips])  # noqa: S608  # fmt: skip
    keys = con.execute(f"""
        SELECT ip.instrument_uid, list(DISTINCT lender_key(p.raw_name) ORDER BY
                                       lender_key(p.raw_name)) AS keys
        FROM {_src(ip)} ip
        JOIN hc_docs d ON d.instrument_uid = ip.instrument_uid AND d.source_id = ip.source_id
        JOIN {_src(party)} p ON p.party_id = ip.party_id AND p.source_id = ip.source_id
        WHERE ip.superseded_at IS NULL AND p.superseded_at IS NULL
          AND ip.role IN ('lender', 'beneficiary') AND lender_key(p.raw_name) <> ''
        GROUP BY ip.instrument_uid
    """).fetchall()  # noqa: S608  # fmt: skip
    lenders = {str(u): tuple(str(k) for k in ks) for u, ks in keys}
    tracts: dict[str, dict[str, set[str]]] = defaultdict(lambda: {"2020": set(), "2010": set()})
    links, pia = _globs(lake, "instrument_parcel"), _globs(lake, "point_in_area")
    if links and pia:
        for uid, geoid, vintage in con.execute(f"""
            SELECT DISTINCT l.instrument_uid, a.geoid, a.boundary_vintage
            FROM {_src(links)} l
            JOIN hc_docs d ON d.instrument_uid = l.instrument_uid
            JOIN {_src(pia)} a ON a.subject_id = l.parcel_uid
            WHERE l.superseded_at IS NULL AND a.geo_type = 'tract' AND a.geoid IS NOT NULL
              AND regexp_full_match(a.boundary_vintage, 'tiger[0-9]{{4}}')
        """).fetchall():  # noqa: S608  # fmt: skip
            v = "2010" if int(str(vintage)[5:]) < 2020 else "2020"
            tracts[str(uid)][v].add(str(geoid))
    out = []
    for r in con.execute("SELECT * FROM hc_docs ORDER BY instrument_uid").fetchall():
        uid = str(r[0])
        t = tracts.get(uid, {"2020": set(), "2010": set()})
        out.append(Doc(uid, str(r[1]), str(r[2]), str(r[3]), r[4], r[5], r[6],
                       lenders.get(uid, ()), frozenset(t["2020"]),
                       frozenset(t["2010"])))  # fmt: skip
    return out


def hmda_loans(con: duckdb.DuckDBPyConnection, lake: Path, fips: str) -> list[Loan]:
    files = _globs(lake, "hmda_loan")
    if not files:
        return []
    _macros(con)
    cols = ", ".join(TERMS)  # fixed column names, no input
    head = f"SELECT row_id, loan_uid, source_id, lender_key(respondent_name) AS key, {cols} "
    sql = head + "FROM {src} WHERE superseded_at IS NULL AND county_fips = ? ORDER BY row_id"
    rows = _read(con, files, sql, [fips])
    return [Loan(r["row_id"], r["loan_uid"], r["source_id"], r["key"] or "",
                 int(r["activity_year"]), r["census_tract"], r["loan_amount"],
                 {t: r[t] for t in TERMS}) for r in rows]  # fmt: skip


def relationships(con: duckdb.DuckDBPyConnection, lake: Path,
                  fips: str) -> dict[str, frozenset[str]]:  # fmt: skip
    rows = _read(con, _globs(lake, "tract_relationship"),
                 "SELECT DISTINCT tract_2020, tract_2010 FROM {src} "
                 "WHERE superseded_at IS NULL AND left(tract_2020, 5) = ?", [fips])  # fmt: skip
    out: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        out[str(r["tract_2020"])].add(str(r["tract_2010"]))
    return {k: frozenset(v) for k, v in out.items()}


def write(rows: Sequence[Mapping[str, Any]], out: Path) -> int:
    """Check the rows against the schema and write one zstd Parquet file per county."""
    from equity.well_distance import write as write_table

    return write_table(rows, out, TABLE)


def run(fips: str, lake: Path = LAKE) -> dict[str, Any]:
    t0 = time.monotonic()
    con = duckdb.connect()
    try:
        loans = hmda_loans(con, lake, fips)
        docs = documents(con, lake, fips) if loans else []
        rel = relationships(con, lake, fips) if docs else {}
    finally:
        con.close()
    rows = link(docs, loans, rel, fips, datetime.now(UTC).date())
    n = write(rows, lake / SOURCE_ID / TABLE / f"{fips}.parquet") if loans else 0
    per_doc = {r["instrument_uid"]: r["candidates"] for r in rows}
    basis = Counter({r["instrument_uid"]: r["tract_basis"] for r in rows}.values())
    return {
        "county_fips": fips, "hmda_loans": len(loans), "documents": len(docs),
        "searched": len(per_doc), "rows": n,
        "one_candidate": sum(1 for c in per_doc.values() if c == 1),
        "several": sum(1 for c in per_doc.values() if 1 < c <= MAX_LISTED),
        "over_cap": sum(1 for c in per_doc.values() if c > MAX_LISTED),
        "none": sum(1 for c in per_doc.values() if c == 0),
        "basis": dict(sorted(basis.items())),
        "seconds": round(time.monotonic() - t0, 1),
    }  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n", 1)[0])
    ap.add_argument("--county", action="append", required=True, help="5-digit county FIPS")
    ap.add_argument("--lake", type=Path, default=LAKE)
    args = ap.parse_args(argv)
    for fips in args.county:
        if not (len(fips) == 5 and fips.isdigit()):
            print(f"county must be 5 digits: {fips!r}", file=sys.stderr)
            return 2
        print(json.dumps(run(fips, args.lake), sort_keys=True, default=str), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
