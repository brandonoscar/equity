"""Mortgage chains of one recorder: every recorded mortgage, its maturity date when the index
gives one, and every later document that names it. Exact rules, no AI.

    uv run python -m equity.mortgage_chain fl.putnam.or --from 2006-01-01 --to 2016-12-31 \\
        --roll fl.statewide.parcels --county 12107
    uv run python -m equity.mortgage_chain fl.putnam.or --from 2006-01-01 --to 2016-12-31 \\
        --lender-exclude '\\b(BANK|MORTGAGE|FINANCIAL|CREDIT UNION|LENDING|FUNDING)\\b' \\
        --no-citing

Reads the local lake (data/lake/<source>/: pull it with `equity.lake_sync pull-parts`), current
rows only. One row per MORTGAGE or DEED_OF_TRUST of the source recorded in the range:

  loan          instrument number, book and page, recorded_on, doc_type_raw, the legal text as
                indexed, borrowers and lenders as printed, principal_amount
  maturity      maturity_date as the index gives it; blank means the index has none and the
                date must be read from the document. maturity_plus_5y and recorded_plus_20y
                are date arithmetic only: Fla. Stat. 95.281 counts from those dates, the rule
                is proposed and not approved (config/state_rules_proposed.yaml), and whether
                the record makes a maturity ascertainable is for a person to decide
  cited_*       every document of the same source whose index text cites this loan's book and
                page or instrument number (the source's patterns in
                config/claim_citations.yaml, applied to every document type) and that was
                recorded on or after it: releases, partial releases, assignments,
                modifications, lis pendens, and any other type. A count, and "number (date)"
                for each
  loose_text    releases, partial releases, modifications and assignments recorded on or after
                the loan that the pattern did not tie to it but whose text holds its book and
                page as two numbers in a row ("OR 1234 OG 567", "1234 PG 567") or its
                instrument number on its own ("CFN 200812345678"): a misprinted or unusual
                citation of this loan, or a coincidence. Read them
  uncited_*     releases, partial releases, modifications and assignments recorded on or after
                the loan whose text cites no record at all and that name a borrower AND a
                lender of this loan (same name_key; a borrower's key needs two words, and the
                two keys differ). They may be about this loan, or about another loan between
                the same parties: read them
  same_parties  other mortgages of the source naming a borrower and a lender of this loan: an
                uncited document may belong to one of them
  deed_in       a deed to a borrower recorded within PURCHASE_DAYS days before the loan (or the
                same day), and whether a lender of this loan is among its grantors (the seller
                took the mortgage)
  deeds_out     deeds recorded on or after the loan with a borrower as grantor, and how many of
                them carry this loan's legal text
  owner_*       with --roll and --county: parcels of that county whose current owner of record
                has a borrower's name_key, with the roll's appraised_total (its tax year) and
                homestead flag. Same name in the same county: a lead, never proof that it is
                the mortgaged land

Nothing is stored and nothing is concluded: a loan with no cited release is one for which the
loaded index text shows none. A release indexed with an unusual citation shows up under
loose_text, one with no citation under uncited when it names both parties, and one with a
misprinted number and other names not at all. index_through is the latest
recording date of the source in the lake; years_since_recorded counts to it.

Screens are arguments, not stored facts: --from and --to; --lender-exclude drops loans with a
lender whose printed name matches the pattern (DuckDB regular expression, upper case);
--no-citing keeps loans that no release, partial release, assignment or modification cites,
by the pattern or as loose text; --instrument keeps one loan.

A cell lists at most LIST_MAX documents or parcels ("+N more"); its _n column has the count.

Output: data/derived/mortgage_chains/<source>_<from>_<to>.csv (git-ignored: it names real
borrowers) and a JSON summary of counts on stdout.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import duckdb

from equity.matching.claim_events import _lit, citations, cite_sql
from equity.matching.resolve import STOP, _view, memory_limit

LAKE = Path("data/lake")
OUT = Path("data/derived/mortgage_chains")
V = "VARCHAR"
INST_COLS = {"instrument_uid": V, "source_id": V, "doc_type": V, "doc_type_raw": V,
             "recorded_on": "DATE", "instrument_number": V, "book": V, "page": V,
             "legal_desc_raw": V, "principal_amount": "DOUBLE", "maturity_date": "DATE",
             "superseded_at": V}  # fmt: skip
IP_COLS = {"instrument_uid": V, "party_id": V, "role": V, "seq": "INTEGER", "superseded_at": V}
PARTY_COLS = {"party_id": V, "raw_name": V, "superseded_at": V}
OWNER_COLS = {"parcel_uid": V, "party_id": V, "superseded_at": V}
VALUE_COLS = {"parcel_uid": V, "tax_year": "INTEGER", "appraised_total": "DOUBLE",
              "homestead": "BOOLEAN", "superseded_at": V}  # fmt: skip

LOAN_TYPES = ("MORTGAGE", "DEED_OF_TRUST")
UNCITED_TYPES = ("RELEASE", "PARTIAL_RELEASE", "MODIFICATION", "ASSIGNMENT")
BORROWER_ROLES = ("borrower",)
LENDER_ROLES = ("lender",)
# Citing document types reported in their own columns; every other type goes to cited_other.
CITED_GROUPS = {"RELEASE": "release", "PARTIAL_RELEASE": "partial_release",
                "ASSIGNMENT": "assignment", "MODIFICATION": "modification",
                "LIS_PENDENS": "lis_pendens"}  # fmt: skip
# The groups that say something was done to the loan (--no-citing).
ACTED = ("release", "partial_release", "assignment", "modification")
PURCHASE_DAYS = 7
LOOSE_DIGITS = 10  # a bare number this long in index text is read as an instrument number
LIST_MAX = 20  # documents or parcels listed in one cell; the _n column has the full count
# The type shown for a citing document: the raw code when the source's type is OTHER.
SHOWN_TYPE = (
    "CASE WHEN i.doc_type = 'OTHER' THEN coalesce(i.doc_type_raw, 'OTHER') ELSE i.doc_type END"
)


def _in(values: tuple[str, ...]) -> str:
    return ", ".join(_lit(v) for v in values)


def _macros(con: duckdb.DuckDBPyConnection) -> None:
    """name_key and name_words as equity.matching.resolve.connect defines them."""
    stop = ", ".join(_lit(w) for w in STOP)
    con.execute(f"""
        CREATE OR REPLACE MACRO name_key(n) AS array_to_string(list_sort(list_distinct(
            list_filter(string_split(trim(regexp_replace(upper(coalesce(n, '')),
            '[^A-Z0-9]+', ' ', 'g')), ' '), lambda w: length(w) >= 1 AND w NOT IN ({stop})))),
            ' ');
        CREATE OR REPLACE MACRO name_words(k) AS
            CASE WHEN k = '' THEN 0 ELSE len(string_split(k, ' ')) END;
        CREATE OR REPLACE MACRO legal_norm(s) AS
            trim(regexp_replace(upper(coalesce(s, '')), '[^A-Z0-9]+', ' ', 'g'));
    """)


def _load(con: duckdb.DuckDBPyConnection, lake: Path, source: str) -> None:
    _view(con, "mc_inst_v", lake, [source], "instrument", INST_COLS)
    _view(con, "mc_ip_v", lake, [source], "instrument_party", IP_COLS)
    _view(con, "mc_party_v", lake, [source], "party", PARTY_COLS)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE mc_inst AS SELECT * EXCLUDE (superseded_at)
        FROM mc_inst_v WHERE superseded_at IS NULL AND source_id = {_lit(source)};
        CREATE OR REPLACE TEMP TABLE mc_names AS
        SELECT DISTINCT ip.instrument_uid, ip.role, coalesce(ip.seq, 0) AS seq, p.raw_name,
               name_key(p.raw_name) AS k
        FROM mc_ip_v ip JOIN mc_party_v p ON p.party_id = ip.party_id
        WHERE ip.superseded_at IS NULL AND p.superseded_at IS NULL
          AND ip.instrument_uid IN (SELECT instrument_uid FROM mc_inst);
    """)  # noqa: S608


def _loans(con: duckdb.DuckDBPyConnection, start: date, end: date, lender_exclude: str | None,
           instrument: str | None) -> None:  # fmt: skip
    one = ("" if instrument is None
           else f"AND ltrim(instrument_number, '0') = ltrim({_lit(instrument)}, '0')")  # fmt: skip
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE mc_loan AS SELECT * FROM mc_inst
        WHERE doc_type IN ({_in(LOAN_TYPES)})
          AND recorded_on BETWEEN DATE {_lit(start.isoformat())} AND DATE {_lit(end.isoformat())}
          {one};
        CREATE OR REPLACE TEMP TABLE mc_bk AS SELECT DISTINCT instrument_uid AS loan_uid, k
        FROM mc_names WHERE role IN ({_in(BORROWER_ROLES)}) AND name_words(k) >= 2
          AND instrument_uid IN (SELECT instrument_uid FROM mc_loan);
        CREATE OR REPLACE TEMP TABLE mc_lk AS SELECT DISTINCT instrument_uid AS loan_uid, k
        FROM mc_names WHERE role IN ({_in(LENDER_ROLES)}) AND k <> ''
          AND instrument_uid IN (SELECT instrument_uid FROM mc_loan);
    """)  # noqa: S608
    if lender_exclude:
        con.execute(f"""
            DELETE FROM mc_loan WHERE instrument_uid IN (
                SELECT instrument_uid FROM mc_names WHERE role IN ({_in(LENDER_ROLES)})
                  AND regexp_matches(upper(coalesce(raw_name, '')), {_lit(lender_exclude)}))
        """)  # noqa: S608


def _cited(con: duckdb.DuckDBPyConnection, source: str, config_dir: Path | None) -> str:
    """mc_cited: documents citing each loan. Returns the SQL test 'this text cites a record'."""
    rule = citations(config_dir).get(source)
    if rule is None:
        raise ValueError(f"{source}: no citation patterns in config/claim_citations.yaml")
    types = con.execute("SELECT DISTINCT doc_type FROM mc_inst WHERE doc_type IS NOT NULL")
    every = replace(rule, ref_types={str(t): str(t) for (t,) in types.fetchall()})
    con.execute(cite_sql({source: every}, "mc_inst", "mc_cite"))
    groups = ", ".join(f"({_lit(k)}, {_lit(v)})" for k, v in sorted(CITED_GROUPS.items()))
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE mc_cited AS
        SELECT DISTINCT c.to_uid AS loan_uid, coalesce(g.grp, 'other') AS grp,
               i.instrument_uid, {SHOWN_TYPE} AS doc_type, i.recorded_on, i.instrument_number
        FROM mc_cite c JOIN mc_loan l ON l.instrument_uid = c.to_uid
        JOIN mc_inst i ON i.instrument_uid = c.from_uid
        LEFT JOIN (VALUES {groups}) g(doc_type, grp) ON g.doc_type = i.doc_type
    """)  # noqa: S608
    pats = [p for p in (rule.book_page, rule.instrument) if p is not None]
    return " OR ".join(f"regexp_matches(coalesce(i.{rule.field}, ''), {_lit(p)})" for p in pats)


def _loose(con: duckdb.DuckDBPyConnection) -> None:
    """mc_loose: releases, partial releases, modifications and assignments recorded on or after
    a loan whose text holds the loan's book and page as two numbers in a row, or its instrument
    number (LOOSE_DIGITS digits or more), and that the source's pattern did not tie to it."""
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE mc_tok AS
        SELECT instrument_uid, doc_type, recorded_on, instrument_number,
               regexp_extract_all(coalesce(legal_desc_raw, ''), '[0-9]+') AS tok
        FROM mc_inst WHERE doc_type IN ({_in(UNCITED_TYPES)});
        CREATE OR REPLACE TEMP TABLE mc_loose AS
        WITH pairs AS (
            SELECT instrument_uid, ltrim(tok[i], '0') AS a, ltrim(tok[i + 1], '0') AS b
            FROM (SELECT instrument_uid, tok, unnest(range(1, len(tok))) AS i FROM mc_tok)),
        nums AS (
            SELECT DISTINCT instrument_uid, num FROM (
                SELECT instrument_uid, ltrim(unnest(tok), '0') AS num FROM mc_tok)
            WHERE length(num) >= {LOOSE_DIGITS}),
        hit AS (
            SELECT l.instrument_uid AS loan_uid, p.instrument_uid FROM mc_loan l
            JOIN pairs p ON p.a = ltrim(l.book, '0') AND p.b = ltrim(l.page, '0')
            UNION
            SELECT l.instrument_uid, n.instrument_uid FROM mc_loan l
            JOIN nums n ON n.num = ltrim(l.instrument_number, '0'))
        SELECT DISTINCT h.loan_uid, d.instrument_uid, d.doc_type, d.recorded_on,
               d.instrument_number
        FROM hit h JOIN mc_tok d ON d.instrument_uid = h.instrument_uid
        JOIN mc_loan l ON l.instrument_uid = h.loan_uid AND d.recorded_on >= l.recorded_on
        WHERE NOT EXISTS (SELECT 1 FROM mc_cited c WHERE c.loan_uid = h.loan_uid
                            AND c.instrument_uid = h.instrument_uid);
    """)  # noqa: S608


def _same_parties(con: duckdb.DuckDBPyConnection, cites_any: str) -> None:
    """mc_uncited (uncited documents naming a borrower and a lender of the loan, not already in
    mc_loose for it) and mc_sib (other mortgages naming both).

    The borrower's documents are gathered first and the lender is then a semi-join on (loan,
    name): joined freely, the planner can pair each lender with every document naming it before
    narrowing to the loan, and on fl.duval (a bank lending on thousands of loans and named on
    60,000+ documents) that ran to billions of rows and filled the disk."""
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE mc_doc AS
        SELECT i.instrument_uid, i.doc_type, i.recorded_on, i.instrument_number,
               i.doc_type IN ({_in(LOAN_TYPES)}) AS is_loan
        FROM mc_inst i
        WHERE i.doc_type IN ({_in(LOAN_TYPES)})
           OR (i.doc_type IN ({_in(UNCITED_TYPES)}) AND NOT ({cites_any}));
        CREATE OR REPLACE TEMP TABLE mc_bdoc AS
        SELECT DISTINCT b.loan_uid, b.k AS bk, nb.role AS brole, d.instrument_uid, d.doc_type,
               d.recorded_on, d.instrument_number, d.is_loan
        FROM mc_bk b
        JOIN mc_names nb ON nb.k = b.k
        JOIN mc_doc d ON d.instrument_uid = nb.instrument_uid AND d.instrument_uid <> b.loan_uid;
        CREATE OR REPLACE TEMP TABLE mc_pair AS
        SELECT DISTINCT x.loan_uid, x.instrument_uid, x.doc_type, x.recorded_on,
               x.instrument_number, x.is_loan
        FROM mc_bdoc x
        JOIN mc_names nl ON nl.instrument_uid = x.instrument_uid AND nl.k <> x.bk
        WHERE EXISTS (SELECT 1 FROM mc_lk lk WHERE lk.loan_uid = x.loan_uid AND lk.k = nl.k)
          AND (NOT x.is_loan OR (x.brole IN ({_in(BORROWER_ROLES)})
                                 AND nl.role IN ({_in(LENDER_ROLES)})));
        DROP TABLE mc_bdoc;
        CREATE OR REPLACE TEMP TABLE mc_uncited AS
        SELECT p.* FROM mc_pair p JOIN mc_loan l ON l.instrument_uid = p.loan_uid
        WHERE NOT p.is_loan AND p.recorded_on >= l.recorded_on
          AND NOT EXISTS (SELECT 1 FROM mc_loose x WHERE x.loan_uid = p.loan_uid
                            AND x.instrument_uid = p.instrument_uid);
        CREATE OR REPLACE TEMP TABLE mc_sib AS SELECT * FROM mc_pair WHERE is_loan;
    """)  # noqa: S608


def _deeds(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE mc_deed AS
        SELECT i.instrument_uid, i.recorded_on, i.instrument_number, i.legal_desc_raw
        FROM mc_inst i WHERE i.doc_type = 'DEED';
        CREATE OR REPLACE TEMP TABLE mc_out AS
        SELECT DISTINCT b.loan_uid, d.instrument_uid, d.recorded_on, d.instrument_number,
               legal_norm(l.legal_desc_raw) <> ''
                 AND legal_norm(d.legal_desc_raw) = legal_norm(l.legal_desc_raw) AS same_legal
        FROM mc_bk b JOIN mc_names n ON n.k = b.k AND n.role = 'grantor'
        JOIN mc_deed d ON d.instrument_uid = n.instrument_uid
        JOIN mc_loan l ON l.instrument_uid = b.loan_uid AND d.recorded_on >= l.recorded_on;
        CREATE OR REPLACE TEMP TABLE mc_in AS
        SELECT b.loan_uid, d.instrument_uid, d.recorded_on, d.instrument_number,
               bool_or(lk.k IS NOT NULL) AS from_lender
        FROM mc_bk b JOIN mc_names n ON n.k = b.k AND n.role = 'grantee'
        JOIN mc_deed d ON d.instrument_uid = n.instrument_uid
        JOIN mc_loan l ON l.instrument_uid = b.loan_uid
         AND d.recorded_on BETWEEN l.recorded_on - {PURCHASE_DAYS} AND l.recorded_on
        LEFT JOIN mc_names g ON g.instrument_uid = d.instrument_uid AND g.role = 'grantor'
        LEFT JOIN mc_lk lk ON lk.loan_uid = b.loan_uid AND lk.k = g.k
        GROUP BY ALL;
    """)  # noqa: S608


def _owners(con: duckdb.DuckDBPyConnection, lake: Path, roll: str | None,
            county: str | None) -> None:  # fmt: skip
    if roll is None or county is None:
        con.execute("CREATE OR REPLACE TEMP TABLE mc_owner (loan_uid VARCHAR, parcel_uid VARCHAR, "
                    "tax_year INTEGER, value DOUBLE, homestead BOOLEAN)")  # fmt: skip
        return
    _view(con, "mc_os_v", lake, [roll], "owner_snapshot", OWNER_COLS)
    _view(con, "mc_rp_v", lake, [roll], "party", PARTY_COLS)
    _view(con, "mc_val_v", lake, [roll], "parcel_assessment", VALUE_COLS)
    like = _lit(county + "-%")
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE mc_owner AS
        WITH own AS (
            SELECT DISTINCT o.parcel_uid, name_key(p.raw_name) AS k
            FROM mc_os_v o JOIN mc_rp_v p ON p.party_id = o.party_id
            WHERE o.superseded_at IS NULL AND p.superseded_at IS NULL AND o.parcel_uid LIKE {like}),
        val AS (
            SELECT parcel_uid, max(tax_year) AS tax_year,
                   arg_max(appraised_total, tax_year) AS value,
                   arg_max(homestead, tax_year) AS homestead
            FROM mc_val_v WHERE superseded_at IS NULL AND parcel_uid LIKE {like} GROUP BY 1)
        SELECT DISTINCT b.loan_uid, o.parcel_uid, v.tax_year, v.value, v.homestead
        FROM mc_bk b JOIN own o ON o.k = b.k LEFT JOIN val v ON v.parcel_uid = o.parcel_uid
    """)  # noqa: S608


DOC = "instrument_number || ' (' || coalesce(CAST(recorded_on AS VARCHAR), '?') || ')'"
TYPED = "doc_type || ' ' || " + DOC
PARCEL = ("parcel_uid || ' (' || coalesce(CAST(round(value) AS BIGINT)::VARCHAR, '?') "
          "|| ' appraised ' || coalesce(tax_year::VARCHAR, '?') "
          "|| CASE WHEN homestead THEN ', homestead' ELSE '' END || ')'")  # fmt: skip


def _list(expr: str, where: str = "", order: str = "recorded_on, instrument_number") -> str:
    """The first LIST_MAX values, '; '-joined, then '+N more'; NULL when there are none."""
    f = f" FILTER (WHERE {where})" if where else ""
    return (f"nullif(array_to_string((list({expr} ORDER BY {order}){f})[1:{LIST_MAX}], '; ') "
            f"|| CASE WHEN count(*){f} > {LIST_MAX} THEN '; +' || (count(*){f} - {LIST_MAX}) "
            "|| ' more' ELSE '' END, '')")  # fmt: skip


def _select(no_citing: bool) -> str:
    groups = (*CITED_GROUPS.values(), "other")
    cited = ",\n".join(
        f"count(*) FILTER (WHERE grp = {_lit(g)}) AS cited_{g}_n, "
        f"{_list(TYPED if g == 'other' else DOC, f'grp = {_lit(g)}')} AS cited_{g}"
        for g in groups
    )
    cited_cols = ", ".join(
        f"coalesce(c.cited_{g}_n, 0) AS cited_{g}_n, c.cited_{g}" for g in groups
    )
    none = [f"coalesce(c.cited_{g}_n, 0) = 0" for g in ACTED] + ["lo.n IS NULL"]
    where = "WHERE " + " AND ".join(none) if no_citing else ""
    return f"""
        WITH thru AS (SELECT max(recorded_on) AS d FROM mc_inst),
        names AS (
            SELECT instrument_uid,
                   string_agg(raw_name, '; ' ORDER BY seq, raw_name)
                       FILTER (WHERE role IN ({_in(BORROWER_ROLES)})) AS borrowers,
                   string_agg(raw_name, '; ' ORDER BY seq, raw_name)
                       FILTER (WHERE role IN ({_in(LENDER_ROLES)})) AS lenders
            FROM mc_names WHERE instrument_uid IN (SELECT instrument_uid FROM mc_loan)
            GROUP BY 1),
        c AS (SELECT loan_uid, {cited} FROM mc_cited GROUP BY 1),
        lo AS (SELECT loan_uid, count(*) AS n, {_list(TYPED)} AS docs FROM mc_loose GROUP BY 1),
        u AS (SELECT loan_uid, count(*) AS n, {_list(TYPED)} AS docs FROM mc_uncited GROUP BY 1),
        s AS (SELECT loan_uid, count(*) AS n, {_list(DOC)} AS docs FROM mc_sib GROUP BY 1),
        din AS (SELECT loan_uid, {_list(DOC)} AS docs, bool_or(from_lender) AS from_lender
                FROM mc_in GROUP BY 1),
        dout AS (SELECT loan_uid, count(*) AS n, count(*) FILTER (WHERE same_legal) AS same_legal,
                        {_list(DOC)} AS docs
                 FROM mc_out GROUP BY 1),
        o AS (SELECT loan_uid, count(*) AS n, {_list(PARCEL, order="parcel_uid")} AS parcels
              FROM mc_owner GROUP BY 1)
        SELECT l.instrument_uid, l.instrument_number, l.book, l.page, l.recorded_on,
               l.doc_type_raw, l.legal_desc_raw AS legal_text, n.borrowers, n.lenders,
               l.principal_amount, l.maturity_date,
               CAST(l.maturity_date + INTERVAL 5 YEAR AS DATE) AS maturity_plus_5y,
               CAST(l.recorded_on + INTERVAL 20 YEAR AS DATE) AS recorded_plus_20y,
               round(date_diff('day', l.recorded_on, thru.d) / 365.25, 1) AS years_since_recorded,
               {cited_cols},
               coalesce(lo.n, 0) AS loose_text_n, lo.docs AS loose_text,
               coalesce(u.n, 0) AS uncited_same_parties_n, u.docs AS uncited_same_parties,
               coalesce(s.n, 0) AS same_parties_other_loans_n, s.docs AS same_parties_other_loans,
               din.docs AS deed_in, coalesce(din.from_lender, false) AS deed_in_from_lender,
               coalesce(dout.n, 0) AS deeds_out_n,
               coalesce(dout.same_legal, 0) AS deeds_out_same_legal_n, dout.docs AS deeds_out,
               coalesce(o.n, 0) AS owner_parcels_n, o.parcels AS owner_parcels,
               thru.d AS index_through
        FROM mc_loan l CROSS JOIN thru
        LEFT JOIN names n ON n.instrument_uid = l.instrument_uid
        LEFT JOIN c ON c.loan_uid = l.instrument_uid
        LEFT JOIN lo ON lo.loan_uid = l.instrument_uid
        LEFT JOIN u ON u.loan_uid = l.instrument_uid
        LEFT JOIN s ON s.loan_uid = l.instrument_uid
        LEFT JOIN din ON din.loan_uid = l.instrument_uid
        LEFT JOIN dout ON dout.loan_uid = l.instrument_uid
        LEFT JOIN o ON o.loan_uid = l.instrument_uid
        {where}
        ORDER BY l.recorded_on, l.instrument_number
    """  # noqa: S608


def chains(
    con: duckdb.DuckDBPyConnection,
    lake: Path,
    source: str,
    start: date,
    end: date,
    *,
    roll: str | None = None,
    county: str | None = None,
    lender_exclude: str | None = None,
    no_citing: bool = False,
    instrument: str | None = None,
    config_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """One dict per loan (module docstring). Temp tables it makes are prefixed mc_."""
    _macros(con)
    _load(con, lake, source)
    _loans(con, start, end, lender_exclude, instrument)
    cites_any = _cited(con, source, config_dir)
    _loose(con)
    _same_parties(con, cites_any)
    _deeds(con)
    _owners(con, lake, roll, county)
    cur = con.execute(_select(no_citing))
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Counts only. The 'open_' counts split the loans that no release, partial release,
    assignment or modification cites: a loose text hit, else an uncited same-party document,
    else nothing found in the loaded index."""

    def n(test: Any) -> int:
        return sum(1 for r in rows if test(r))

    def open_(r: dict[str, Any]) -> bool:
        return not any(r[f"cited_{g}_n"] for g in ACTED)

    return {
        "loans": len(rows),
        "maturity_in_index": n(lambda r: r["maturity_date"] is not None),
        "cited_release": n(lambda r: r["cited_release_n"] or r["cited_partial_release_n"]),
        "cited_assignment": n(lambda r: r["cited_assignment_n"]),
        "cited_modification": n(lambda r: r["cited_modification_n"]),
        "cited_lis_pendens": n(lambda r: r["cited_lis_pendens_n"]),
        "open_no_cited_release_assignment_modification": n(open_),
        "open_loose_text": n(lambda r: open_(r) and r["loose_text_n"]),
        "open_uncited_same_parties": n(
            lambda r: open_(r) and not r["loose_text_n"] and r["uncited_same_parties_n"]
        ),
        "open_nothing_found": n(
            lambda r: open_(r) and not r["loose_text_n"] and not r["uncited_same_parties_n"]
        ),
        "deeds_out_same_legal": n(lambda r: r["deeds_out_same_legal_n"]),
        "deed_in_from_lender": n(lambda r: r["deed_in_from_lender"]),
        "owner_name_match": n(lambda r: r["owner_parcels_n"]),
        "index_through": str(rows[0]["index_through"]) if rows else None,
    }


def write_csv(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        if not rows:
            return
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser(prog="equity.mortgage_chain", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)  # fmt: skip
    ap.add_argument("source", help="recorder source id, e.g. fl.putnam.or")
    ap.add_argument("--from", dest="start", type=date.fromisoformat, required=True)
    ap.add_argument("--to", dest="end", type=date.fromisoformat, required=True)
    ap.add_argument("--roll", help="assessment roll source, e.g. fl.statewide.parcels")
    ap.add_argument("--county", help="county FIPS of the roll's parcel ids, e.g. 12107")
    ap.add_argument("--lender-exclude", help="drop loans with a lender matching this pattern")
    ap.add_argument("--no-citing", action="store_true",
                    help="keep loans no release, assignment or modification cites")  # fmt: skip
    ap.add_argument("--instrument", help="one loan by instrument number")
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--out", type=Path, help="CSV path (default under data/derived/)")
    a = ap.parse_args(argv)
    con = duckdb.connect()
    limit = memory_limit()
    if limit:
        con.execute(f"SET memory_limit = '{limit}'")
    rows = chains(con, a.lake, a.source, a.start, a.end, roll=a.roll, county=a.county,
                  lender_exclude=a.lender_exclude, no_citing=a.no_citing,
                  instrument=a.instrument)  # fmt: skip
    out = a.out or OUT / f"{a.source}_{a.start.isoformat()}_{a.end.isoformat()}.csv"
    write_csv(rows, out)
    print(json.dumps({**summary(rows), "csv": str(out)}, indent=2, default=str))
    if a.instrument:
        print(json.dumps(rows, indent=2, default=str))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
