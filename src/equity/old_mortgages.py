"""Old mortgages with no payoff, extension or transfer on record: a working list for one clerk's
index at a time. Exact comparisons of stored records, no AI. Nothing is written to the database.

    uv run python -m equity.old_mortgages run wa.wahkiakum.recorder_index   # counts, private list
    uv run python -m equity.old_mortgages show <mortgage ref>   # every paper that could bear on it

The list says what the index does not hold. It never says a loan is paid, unpaid or expired.

How a later paper is tied to a loan (kinds in config/old_mortgages.yaml):
  cited       it cites the loan: a stored reference, its instrument number, or its book and page
              side by side in the paper's text. It then belongs to that loan only. A paper that
              cites the loan's assignment cites the loan.
  cited_only  it cites the loan but names nobody of the loan: the number may be misprinted.
  borrower    it is on the loan's lot and names its borrower: two words of the name, or the first
              word, one letter off when it has five or more, two when it has eight. An assignment
              or a new trustee's paper counts the same when it names the lender, not the borrower.
  lender      it is on the loan's lot, names no borrower of any loan there, and names its lender.
              The trustee of a deed of trust is not its lender, here or below.
  lot         it is on the loan's lot and names nobody of any loan there: it may be anyone's.
  name        one of the two has no lot, the paper cites nothing, and it names the borrower (two
              words of the name, or the surname and a first name that is not plainly another). A
              paper that cites a stranger's loan, or that the clerk marks as citing the wrong page,
              cites nothing; it then needs the whole name.
              Papers that both print a lot and share none are on different land.
  near_cite   as name, but it cites a book and page with one of the two numbers the loan's own, or
              prints the loan's own date; or it names the lender too and has the loan's page where
              the book belongs; or it cites a stranger's loan, in the same book or one digit off.
  beside      it cites the borrower's pledge of rents recorded the same day as the loan; or it names
              both borrower and lender and cites a paper of that day in the loan's book.
  empty_page  it names the borrower and the lender, is tied to nothing else, and cites a page of a
              stored book where the index holds nothing: a wrong number, or a loan never indexed.
              The borrower's whole name is enough where the loan names no lender.
  other_lot   it is on another lot and names both the borrower and the lender: a payoff can be
              indexed on the wrong one of a borrower's lots.
  through_loan  it is tied to the borrower's other mortgage, where one of the two cites the other
              or prints that it was recorded again within a year, on land that is not plainly other.
  earlier_loan  the borrower's land was sold under an earlier loan: a report of a sale, or the deed
              it gave, names the borrower and cites a loan recorded before this one, or one that
              this loan's lender let go first, on the same land (by the index, or by what the two
              descriptions print). Such a sale normally ends a later loan's hold on the land.
  land_unknown  as earlier_loan, but the papers do not print which land.
Every tie but `cited` is only a doubt, and a doubt is enough to keep a loan off the list.

What is said of each old loan, first that fits:
  paid             a payoff cites it and names somebody of the loan
  maybe_paid       a payoff is tied to it in another way, or its lender later deeds to its borrower
  foreclosure      a notice of sale, a suit, or a trustee's, sheriff's, court's or tax deed is tied
                   to it, or to an earlier loan on the same lot
  lender_took_land a later deed goes from its borrower to its lender
  extended         an extension, modification, amendment or assumption recorded after the loan's day
                   is tied to it, or an agreement that cites it
  transferred      an assignment is tied to it (a pledge of the rents is none)
  cant_tell        none of these, but a new trustee was named (that paper often comes with the
                   payoff or carries it), or some land of the borrower was sold under an earlier
                   loan and nothing prints which, or the loan was recorded before the index holds
                   payoffs steadily, or its date does not fit its number, or no borrower is named
  nothing_on_record    the working list
A partial release, a subordination, a later loan between the same two, or another later paper that
names both or cites the loan changes none of these; its date is shown.

The index holds payoffs steadily from the first year after which every full year has payoffs for a
tenth of its mortgages or more, and papers at half the middle year's count or more.

A paper's date does not fit its number when it is more than a year from the middle date of the
20 papers numbered around it. (One county gave every old paper it loaded one day's date.) The
check is left out where the numbers do not run with the dates: more than 2 papers in 100 fail it.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path
from statistics import median
from typing import Any

import duckdb

from equity.config import _load
from equity.court_land import _files
from equity.deed_links import LAKE, _absent, _current
from equity.matching.release_links import GENERIC
from equity.schema.enums import DOC_TYPES

CONFIG = "old_mortgages.yaml"
OUT = Path("data/derived/old_mortgages")
LOANS = ("MORTGAGE", "DEED_OF_TRUST")
PATTERNS = ("raw", "about", "not_about", "filed_as_loan", "agreements", "deeds", "trustee_deeds",
            "sellers")  # fmt: skip
KINDS = ("partial", "payoff", "extension", "transfer", "foreclosure", "trustee", "subordination")
STATUS = ("paid", "maybe_paid", "foreclosure", "lender_took_land", "extended",
          "transferred", "cant_tell", "nothing_on_record")  # fmt: skip
STEADY_SHARE = 10  # payoffs in a year: at least one for this many mortgages
STEADY_PAPERS = 2  # papers in a year: at least the middle year's count over this
# plats, dates and dollar amounts in a description: numbers that are no loan's book or page
NOT_CITED = (r"\bPLAT *(BOOK|BK|CABINET|CAB)?[ .#]*[A-Z0-9-]+ *,? *(PAGE|PG|SLIDE|P)?[ .#]*[0-9-]+|"
             r"\b[0-9]{1,2}[/-][0-9]{1,2}[/-][0-9]{2,4}\b|"
             r"\b(JAN|FEB|MAR|APR|MAY|JUNE?|JULY?|AUG|SEPT?|OCT|NOV|DEC)[A-Z]*\.? +[0-9]{1,2}"
             r"(ST|ND|RD|TH)?,? +[0-9]{4}\b|\$ *[0-9][0-9,.]*|"
             r"\b[0-9][0-9,]*\.[0-9]{2}\b")  # fmt: skip
# a day as a paper's text prints it: 04/21/2017, 4-21-17, or APRIL 21, 2017
DAY = "[0-9]{1,2}[/-][0-9]{1,2}[/-][0-9]{2,4}"
WORD_DAY = (
    r"\b(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]*\.? +([0-9]{1,2}),? +([0-9]{4})"
)
BOOK_LOANS = 10  # a stored book of loans holds at least this many
MISDATED_DAYS = 366
MISDATED_SHARE = 50  # no more than one paper in this many, or the numbers say nothing of dates
MISFILED_SHARE = 50  # a year's book of payoffs holds fewer loans than one paper in this many


@dataclass(frozen=True)
class Expiry:
    after_due_years: int | None
    no_due_date_years: int | None
    cite: str
    url: str
    approved_by: str | None
    before_day: date | None = None
    before_after_due: int | None = None
    before_no_due: int | None = None

    def periods(self, signed: date) -> tuple[int | None, int | None]:
        """(years after the due date, years from the paper's date when it prints none)"""
        if self.before_day and signed < self.before_day:
            return self.before_after_due, self.before_no_due
        return self.after_due_years, self.no_due_date_years


@dataclass(frozen=True)
class Source:
    state: str
    lots: bool
    owners: str | None = None
    years: int | None = None
    trust_deeds: bool = True
    lot_text: str = ""


@dataclass(frozen=True)
class Settings:
    min_years: int
    kinds: Mapping[str, Mapping[str, Any]]
    not_loans: str
    rents: str
    cites: str
    not_land_loans: str
    other_debts: str
    loan_words: str
    wrong_cites: str
    other_county: str
    other_books: str
    again: str
    sources: Mapping[str, Source]
    expiry: Mapping[str, Expiry]


def _pattern(where: str, value: Any) -> str:
    try:
        re.compile(value)
    except (re.error, TypeError) as e:
        raise ValueError(f"{CONFIG}: {where} must be a regex") from e
    return str(value)


def _years(where: str, value: Any) -> int | None:
    if value is not None and (not isinstance(value, int) or value <= 0):
        raise ValueError(f"{CONFIG}: {where} must be a number of years or null")
    return value


def parse(data: Mapping[str, Any]) -> Settings:
    kinds = data.get("kinds")
    if not isinstance(kinds, dict) or tuple(kinds) != KINDS:
        raise ValueError(f"{CONFIG}: kinds must be {', '.join(KINDS)}, in that order")
    for k, d in kinds.items():
        if not set(d) <= {"types", *PATTERNS} or not set(d["types"]) <= set(DOC_TYPES):
            raise ValueError(f"{CONFIG}: {k}: types must be instrument doc_types, beside "
                             f"{', '.join(PATTERNS)}")  # fmt: skip
        for part in PATTERNS:
            _pattern(f"{k}.{part}", d.get(part, ""))
    expiry = {}
    for state, d in data["expiry"].items():
        old = d.get("before") or {}
        if not d.get("cite") or not str(d.get("url", "")).startswith("http"):
            raise ValueError(f"{CONFIG}: expiry {state} needs its statute and a link to it")
        expiry[state] = Expiry(
            _years(f"{state}.after_due_years", d["after_due_years"]),
            _years(f"{state}.no_due_date_years", d["no_due_date_years"]),
            d["cite"], d["url"], d["approved_by"], old.get("day"),
            _years(f"{state}.before", old.get("after_due_years")),
            _years(f"{state}.before", old.get("no_due_date_years")))  # fmt: skip
    sources = {s: Source(d["state"], bool(d["lots"]), d.get("owners"),
                         _years(f"{s}.years", d.get("years")), bool(d.get("trust_deeds", True)),
                         _pattern(f"{s}.lot_text", d.get("lot_text", "")))
               for s, d in data["sources"].items()}  # fmt: skip
    for s, spec in sources.items():
        if spec.state not in expiry:
            raise ValueError(f"{CONFIG}: {s}: no expiry entry for {spec.state}")
    years = _years("min_years", data["min_years"])
    if years is None:
        raise ValueError(f"{CONFIG}: min_years must be a number of years")
    texts = ("not_loans", "rents", "cites", "not_land_loans", "other_debts", "loan_words",
             "wrong_cites", "other_county", "other_books", "again")  # fmt: skip
    words = {w: _pattern(w, data[w]) for w in texts}
    return Settings(min_years=years, kinds=kinds, sources=sources, expiry=expiry, **words)


@cache
def load(config_dir: Path | None = None) -> Settings:
    return parse(_load(CONFIG, config_dir))


def _q(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def kind_sql(cfg: Settings, trust_deeds: bool = True) -> str:
    """SQL for what a paper does, from doc_type, raw (the printed type) and said (the printed type
    and the description), all upper case. NULL: it says nothing about a loan."""
    loans = LOANS if trust_deeds else ("MORTGAGE", "MORTGAGE")
    fits = {}
    for k, d in cfg.kinds.items():
        types = ", ".join(_q(t) for t in d["types"])
        tests = [f"doc_type IN ({types})"]
        if d.get("raw"):
            tests.append(f"(doc_type = 'OTHER' AND regexp_matches(raw, {_q(d['raw'])}) "
                         f"AND NOT regexp_matches(raw, {_q(cfg.not_land_loans)}))")  # fmt: skip
        if d.get("about"):
            tests.append(f"(doc_type IN ('OTHER', 'AFFIDAVIT', 'COURT_ORDER') AND "
                         f"regexp_matches(said, {_q(d['about'])}))")  # fmt: skip
        if d.get("agreements"):
            tests.append(f"(doc_type = 'OTHER' AND regexp_matches(raw, {_q(d['agreements'])}) "
                         f"AND regexp_matches(said, {_q(cfg.cites)}) "
                         f"AND regexp_matches(said, {_q(cfg.loan_words)}) "
                         f"AND NOT regexp_matches(said, {_q(cfg.kinds['subordination']['about'])}) "
                         f"AND NOT regexp_matches(said, {_q(cfg.not_loans)}))")  # fmt: skip
        for part in ("deeds", "trustee_deeds") if trust_deeds else ("deeds",):
            if d.get(part):
                typed = "('DEED', 'OTHER')" if part == "trustee_deeds" else "('DEED')"
                tests.append(f"(doc_type IN {typed} AND regexp_matches(raw, {_q(d[part])}))")
        fits[k] = "(" + " OR ".join(tests) + ")"
        if d.get("not_about"):
            fits[k] += (f" AND NOT (regexp_matches(said, {_q(d['not_about'])}) "
                        f"AND NOT regexp_matches(said, {_q(cfg.loan_words)}))")  # fmt: skip
    loan = f"doc_type IN {loans}"
    desc = "substr(said, length(raw) + 1)"
    rents = (f"(doc_type = 'ASSIGNMENT_OF_RENTS' OR (doc_type IN ('OTHER', 'ASSIGNMENT') "
             f"AND regexp_matches(raw, {_q(cfg.rents)})) OR (({loan} OR doc_type = 'ASSIGNMENT') "
             f"AND regexp_matches({desc}, {_q(cfg.rents)}) "
             f"AND NOT regexp_matches({desc}, {_q(cfg.loan_words)}) "
             f"AND NOT regexp_matches({desc}, '\\b(ALSO|WITH)( AN)? ASSI?GN')))")  # fmt: skip
    other = (f"(regexp_matches(said, {_q(cfg.other_debts)}) "
             f"AND NOT regexp_matches(said, {_q(cfg.loan_words)}))")  # fmt: skip
    rest = " ".join(f"WHEN {fits[k]} THEN '{k}'" for k in KINDS[2:])
    return f"""CASE
        WHEN {loan} AND regexp_matches(said, {_q(cfg.not_loans)}) THEN NULL
        WHEN {rents} THEN 'rents'
        WHEN {loan} AND regexp_matches(said, {_q(cfg.kinds["extension"]["filed_as_loan"])})
            THEN 'extension'
        WHEN {loan} THEN 'loan'
        WHEN ({fits["partial"]} OR {fits["payoff"]}) AND {other} THEN NULL
        WHEN {fits["partial"]} OR (doc_type = 'RELEASE' AND regexp_matches(said, '\\bPARTIAL'))
            THEN 'partial'
        WHEN {fits["payoff"]} THEN 'payoff'
        {rest}
        WHEN doc_type = 'DEED' THEN 'deed'
        WHEN doc_type IN ('OTHER', 'AFFIDAVIT')
            AND NOT regexp_matches(said, {_q(cfg.not_land_loans)}) THEN 'other' END"""


# Names are compared by keys, so that papers are joined on equal keys and never name by name. A
# name's keys: every two of its words of two letters or more that are neither common in lenders'
# names nor a title
# (sorted, `A B`); a company's whole name run together (`=AB`), for one made of initials; a
# person's surname with the initial of the next word (`A|B`). Two names are alike when they share a
# key. Indexes print the surname first. Two
# looser comparisons are for narrower questions: the first word alone (om_first), only between
# papers on one lot; and a lender company's own words (om_lender), only beside another match.
# what someone is or signs as, printed inside the name: no part of it
TITLES = ("MEMBER", "MEMBERS", "MANAGER", "MANAGING", "PRESIDENT", "VICE", "SECRETARY", "PARTNER",
          "AGENT", "ATTORNEY", "ATTY", "FACT", "AIF", "AUTHORIZED", "SIGNER", "TRUSTEE", "TRUSTEES",
          "SUBSTITUTE", "GUARDIAN", "EXECUTOR", "EXECUTRIX", "ADMINISTRATOR", "ADMINISTRATRIX",
          "HEIR", "DECEASED", "DELINQUENT", "AKA", "FKA", "NKA", "DBA")  # fmt: skip
ENDINGS = ("LLC", "INC", "CORP", "CORPORATION", "CO", "COMPANY", "LTD", "LP", "LLP", "LLLP",
           "THE", "BY", "NOMINEE", *TITLES)  # fmt: skip
# two of these alike do not make two companies one
TRADES = ("PROPERTY", "PROPERTIES", "MANAGEMENT", "INVESTMENT", "INVESTMENTS", "HOLDING",
          "HOLDINGS", "ENTERPRISE", "ENTERPRISES", "DEVELOPMENT", "DEVELOPERS", "CONSTRUCTION",
          "BUILDERS", "HOMES", "RENTALS", "REAL", "ESTATE", "GROUP", "PARTNERS", "VENTURES",
          "SOLUTIONS", "SERVICES", "CAPITAL", "REALTY", "COUNTY", "CITY", "STATE")  # fmt: skip
# A deed of trust names a trustee, often a lawyer who serves many lenders, and some clerks index the
# trustee where the lender belongs. A bank may be a trustee and still be the lender.
TRUSTEE = (r"regexp_matches(upper({0}), '\bTRUSTEES?\b|\bTRS?$') "
           r"AND NOT regexp_matches(upper({0}), 'BANK|MORTGAGE|CREDIT|SAVINGS|FUND')")  # fmt: skip
SUFFIXES = ("JR", "SR", "II", "III", "IV")
NAMES_SQL = f"""
CREATE MACRO om_words(n) AS list_filter(string_split(regexp_replace(upper(coalesce(n, '')),
    '[^A-Z0-9]+', ' ', 'g'), ' '), lambda x: x <> '');
CREATE MACRO om_near(a, b) AS a = b OR (length(a) >= 5 AND levenshtein(a, b) = 1)
    OR (length(a) >= 8 AND levenshtein(a, b) = 2);
CREATE MACRO om_given(a, b) AS a IS NULL OR b IS NULL OR starts_with(a, b) OR starts_with(b, a)
    OR levenshtein(a, b) <= CASE WHEN length(a) >= 6 THEN 2 ELSE 1 END;
-- one person or company as far as the two names print: the surname, a first name and a middle
-- initial that do not clash; a company's whole name
CREATE MACRO om_bare_name(x) AS list_filter(x, lambda y: y NOT IN {(*ENDINGS, *SUFFIXES)});
CREATE MACRO om_one(a, b, org) AS CASE WHEN org THEN a = b ELSE a[1] = b[1] AND len(a) > 1
    AND len(b) > 1 AND om_given(a[2], b[2]) AND (len(a) < 3 OR len(b) < 3
    OR left(a[3], 1) = left(b[3], 1)) END;
CREATE MACRO om_own(x) AS list_sort(list_distinct(
    list_filter(x, lambda y: length(y) >= 2 AND y NOT IN {(*GENERIC, *SUFFIXES, *TITLES)})));
CREATE MACRO om_keys(x, org) AS list_distinct(list_concat(
    flatten(list_transform(om_own(x), lambda a: list_transform(
        list_filter(om_own(x), lambda b: b > a AND NOT (a IN {TRADES} AND b IN {TRADES})),
        lambda b: a || ' ' || b))),
    CASE WHEN org THEN ['=' || rtrim(array_to_string(list_filter(x, lambda y:
                                     y NOT IN {ENDINGS}), ''), 'S')]
         WHEN len(x) < 2 THEN [] ELSE [x[1] || '|' || left(x[2], 1)] END));
"""


def prepare(con: duckdb.DuckDBPyConnection, lake: Path, source_id: str, cfg: Settings) -> None:
    """The index's papers, names, lots and citations as om_* tables. Raises when a finished part
    is not here: the payoff that is missing would put its loan on the list."""
    files = {
        t: _files(lake, t, [source_id])
        for t in ("instrument", "instrument_party", "party", "instrument_parcel", "instrument_ref")
    }
    for table in files:
        if absent := _absent(lake / source_id, table):
            raise RuntimeError(f"{source_id}: the {table} rows of {len(absent)} finished parts "
                               f"are not in {lake} ({absent[0]} first); pull them")  # fmt: skip
    for table in ("instrument", "instrument_party", "party"):
        if not files[table]:
            raise RuntimeError(f"{source_id}: no {table} parts in {lake}")
    con.execute(NAMES_SQL)
    con.execute(f"""CREATE TEMP TABLE om_paper AS SELECT u, d, signed, doc_type, raw, said, num,
            ltrim(regexp_replace(coalesce(book, ''), '[^0-9]', '', 'g'), '0') AS b,
            ltrim(regexp_replace(coalesce(page, ''), '[^0-9]', '', 'g'), '0') AS p,
            amount, due, {kind_sql(cfg, cfg.sources[source_id].trust_deeds)} AS kind
        FROM (SELECT instrument_uid AS u, recorded_on AS d, executed_on AS signed, doc_type,
                     upper(coalesce(doc_type_raw, '')) AS raw, book, page,
                     upper(concat_ws(' | ', doc_type_raw, legal_desc_raw)) AS said,
                     instrument_number AS num, principal_amount AS amount, maturity_date AS due
              FROM {_current(con, files["instrument"])} WHERE recorded_on IS NOT NULL
              QUALIFY row_number() OVER (PARTITION BY instrument_uid
                                         ORDER BY retrieved_at DESC) = 1)""")  # noqa: S608
    trustee = TRUSTEE.format("p.raw_name") if cfg.sources[source_id].trust_deeds else "false"
    con.execute(f"""CREATE TEMP TABLE om_name AS
        SELECT DISTINCT ip.instrument_uid AS u, ip.role, p.raw_name AS name,
               p.party_kind = 'org' AS org, om_words(p.raw_name) AS x,
               ip.role = 'lender' AND {trustee} AS trustee
        FROM {_current(con, files["instrument_party"])} ip
        JOIN {_current(con, files["party"])} p USING (party_id)
        WHERE len(om_words(p.raw_name)) > 0
          AND ip.instrument_uid IN (SELECT u FROM om_paper WHERE kind IS NOT NULL);
        UPDATE om_paper SET kind = 'foreclosure' WHERE kind = 'deed' AND u IN (
            SELECT u FROM om_name WHERE role = 'grantor'
              AND regexp_matches(upper(name), {_q(cfg.kinds["foreclosure"]["sellers"])}));
        -- a pledge of rents names the lender itself: with a trustee it is a deed of trust
        UPDATE om_paper SET kind = 'loan' WHERE kind = 'rents' AND doc_type IN {LOANS}
            AND u IN (SELECT u FROM om_name WHERE trustee);
        -- a loan in a book that holds payoffs is a payoff with the wrong type
        UPDATE om_paper SET kind = 'payoff' WHERE kind = 'loan' AND (b, year(d)) IN (
            SELECT (b, year(d)) FROM om_paper WHERE b <> '' GROUP BY b, year(d)
            HAVING count(*) FILTER (WHERE kind IN ('payoff', 'partial')) * 2 > count(*)
               AND count(*) FILTER (WHERE kind = 'loan') * {MISFILED_SHARE} < count(*));
        CREATE TEMP TABLE om_key AS
        SELECT DISTINCT u, role, k, CASE WHEN contains(k, '|') THEN x[2] END AS given
        FROM (SELECT u, role, x, unnest(om_keys(x, org)) AS k FROM om_name);
        CREATE TEMP TABLE om_first AS
        SELECT DISTINCT u, role, own[1] AS k FROM (
            SELECT u, role, list_filter(x, lambda y: y NOT IN {GENERIC}) AS own FROM om_name)
        WHERE length(own[1]) >= 3;
        CREATE TEMP TABLE om_lender AS
        SELECT DISTINCT u, role, unnest(CASE WHEN org THEN list_filter(om_own(x),
            lambda y: length(y) >= 4) ELSE om_keys(x, org) END) AS k FROM om_name
        WHERE NOT trustee""")  # noqa: S608
    con.execute("CREATE TEMP TABLE om_lot (u VARCHAR, l VARCHAR)")
    if files["instrument_parcel"]:
        con.execute(f"""INSERT INTO om_lot SELECT DISTINCT instrument_uid, parcel_uid
            FROM {_current(con, files["instrument_parcel"])}
            WHERE parcel_uid IS NOT NULL""")  # noqa: S608
    con.execute("CREATE TEMP TABLE om_cited (loan VARCHAR, u VARCHAR)")
    con.execute("CREATE TEMP TABLE om_ref (u VARCHAR, cited VARCHAR)")
    if files["instrument_ref"]:
        con.execute(f"""INSERT INTO om_ref SELECT DISTINCT from_uid, to_uid
            FROM {_current(con, files["instrument_ref"])} WHERE from_uid <> to_uid;
            INSERT INTO om_cited SELECT cited, u FROM om_ref""")  # noqa: S608
    # numbers side by side in a later paper's text: book and page, whatever stands between them
    con.execute(f"""CREATE TEMP TABLE om_text AS
        SELECT u, d, kind, regexp_replace(said, {_q(NOT_CITED)}, ' ', 'g') AS text
        FROM om_paper WHERE kind NOT IN ('deed', 'rents');
        DELETE FROM om_text WHERE kind = 'loan'
          AND NOT regexp_matches(text, {_q(cfg.cites)})""")  # noqa: S608
    con.execute("""CREATE TEMP TABLE om_number AS
        SELECT u, d, kind, unnest(x) AS a, unnest(list_append(x[2:], '')) AS b FROM (
            SELECT u, d, kind, list_filter(list_transform(regexp_extract_all(text, '[0-9]+'),
                       lambda y: ltrim(y, '0')), lambda y: y <> '') AS x
            FROM om_text
            UNION ALL SELECT r.u, t.d, t.kind, list_filter(list_transform(regexp_extract_all(
                split_part(r.cited, ':', 2), '[0-9]+'), lambda y: ltrim(y, '0')), lambda y: y <> '')
            FROM om_ref r JOIN om_text t USING (u)) WHERE len(x) > 0""")
    # an index that stores what each paper cites says so itself: its texts are not read for it
    con.execute(f"""CREATE TEMP TABLE om_cites AS SELECT DISTINCT u FROM om_ref
        UNION SELECT u FROM om_text WHERE regexp_matches(text, {_q(cfg.cites)})
          AND NOT EXISTS (SELECT 1 FROM om_ref)""")  # noqa: S608
    con.execute(f"""CREATE TEMP TABLE om_dated AS
        SELECT DISTINCT u, try_strptime(y, ['%m/%d/%y', '%m/%d/%Y', '%b %d %Y'])::DATE AS d
        FROM (SELECT u, unnest(list_concat(
                list_transform(regexp_extract_all(said, '{DAY}'), lambda y: replace(y, '-', '/')),
                list_transform(regexp_extract_all(said, '{WORD_DAY}'),
                               lambda y: regexp_replace(y, '{WORD_DAY}', '\\1 \\2 \\3')))) AS y
              FROM om_paper WHERE kind NOT IN ('loan', 'deed', 'rents', 'other'));
        -- papers whose stored citation is of a paper the index holds
        CREATE TEMP TABLE om_landed AS SELECT DISTINCT u FROM om_ref
        WHERE cited IN (SELECT u FROM om_paper);
        -- papers that cite a page of a stored book of loans where the index holds nothing; the
        -- book in which the index starts is left out
        CREATE TEMP TABLE om_empty AS SELECT DISTINCT u FROM (
            SELECT u, list_transform(regexp_extract_all(y, '[0-9]+'), lambda z: ltrim(z, '0')) AS x
            FROM (SELECT u, split_part(cited, ':', 2) AS y FROM om_ref
                  WHERE cited NOT IN (SELECT u FROM om_paper)
                  UNION ALL SELECT u, unnest(regexp_extract_all(text, {_q(cfg.cites)})) FROM om_text
                  WHERE NOT EXISTS (SELECT 1 FROM om_ref)))
        WHERE x[1] IN (SELECT b FROM om_paper WHERE kind = 'loan' AND b <> ''
                       GROUP BY 1 HAVING count(*) >= {BOOK_LOANS}
                         AND min(d) > (SELECT min(d) FROM om_paper))
          AND (x[1], x[2]) NOT IN (SELECT (b, p) FROM om_paper)""")  # noqa: S608
    con.execute(f"""CREATE TEMP TABLE om_twice AS SELECT u FROM om_paper
        WHERE kind = 'loan' AND regexp_matches(said, {_q(cfg.again)})""")  # noqa: S608
    con.execute(f"""CREATE TEMP TABLE om_wrong AS SELECT u FROM om_paper
        WHERE kind NOT IN ('loan', 'deed', 'rents', 'other')
          AND regexp_matches(said, {_q(cfg.wrong_cites)})
          AND NOT regexp_matches(said, {_q(cfg.other_county)})""")  # noqa: S608
    con.execute(f"""CREATE TEMP TABLE om_elsewhere AS SELECT u FROM om_paper
        WHERE regexp_matches(said, {_q(cfg.other_books)})
          AND NOT regexp_matches(said, {_q(cfg.loan_words)})""")  # noqa: S608
    con.execute(f"""CREATE TEMP TABLE om_printed AS SELECT DISTINCT u, unnest(
            regexp_extract_all(said, {_q(cfg.sources[source_id].lot_text or "^$")})) AS l
        FROM om_paper WHERE kind IS NOT NULL""")  # noqa: S608
    con.execute("""INSERT INTO om_cited
        SELECT DISTINCT m.u, c.u FROM om_paper m JOIN om_number c ON c.a = m.b AND c.b = m.p
        WHERE m.kind IN ('loan', 'transfer', 'rents') AND m.b <> '' AND m.p <> '' AND c.d >= m.d
          AND c.u <> m.u
        UNION SELECT m.u, c.u FROM om_paper m JOIN om_number c ON c.a = ltrim(m.num, '0')
        WHERE m.kind = 'loan' AND length(ltrim(m.num, '0')) >= 6 AND c.d >= m.d
          AND m.num IN (SELECT num FROM om_paper WHERE kind = 'loan'
                        GROUP BY 1 HAVING count(*) = 1);
        -- a payoff may cite the loan's assignment in place of the loan
        INSERT INTO om_cited WITH RECURSIVE c AS (
            SELECT loan, u, 1 AS n FROM om_cited
            WHERE loan IN (SELECT u FROM om_paper WHERE kind = 'transfer')
            UNION SELECT r.loan, c.u, c.n + 1 FROM c JOIN om_cited r ON r.u = c.loan
            WHERE c.n < 5)
        SELECT DISTINCT loan, u FROM c WHERE n > 1 AND loan <> u""")


DATES_SQL = f"""
CREATE TEMP TABLE om_misdated AS
WITH n AS (SELECT u, d, try_cast(num AS BIGINT) AS n FROM om_paper),
near AS (SELECT u, d, median(epoch(d)) OVER (ORDER BY n, u ROWS BETWEEN 10 PRECEDING
                                             AND 10 FOLLOWING) AS middle
         FROM n WHERE n > 0),
off AS (SELECT u, abs(epoch(d) - middle) > {MISDATED_DAYS} * 86400 AS off FROM near)
SELECT u FROM off WHERE off AND (SELECT count(*) FILTER (WHERE off) * {MISDATED_SHARE} <= count(*)
                                 FROM off);
"""  # noqa: S608

# a foreclosure paper that shows a sale was held, by its printed type: a notice or a suit does not
SOLD = (r"(doc_type IN ('TRUSTEE_REPORT', 'DEED') OR regexp_matches(raw, 'SALE|REPORT|RPT|DEED')) "
        r"AND NOT regexp_matches(raw, 'NOTICE|\bLIS PEND')")  # fmt: skip
# The borrower's land, as two descriptions print it: the same lot, unit or measured area, or the
# same words. Every subdivision has a lot 6, so two that print different blocks, or names and none
# alike, are different land. FORMS are no names. Nor does a name settle it that stands in more than
# one description of COMMON, as a district or the county seat does: two of those may be one place.
COMMON = 50
FORMS = ("LOT", "LOTS", "LTS", "UNIT", "UNITS", "PART", "BLOCK", "BLK", "SEC", "SECTION", "PHASE",
         "PARCEL", "PARCELS", "PCL", "TRACT", "ACRE", "ACRES", "ACS", "FEET", "SUBDIVISION", "SUB",
         "SUBD", "ADDITION", "ADDN", "PLAT", "MAP", "DISTRICT", "DIST", "CITY", "CORP", "TRUST",
         "DEED", "BOOK", "BOOKS", "BKS", "PAGE", "PAGES", "AND", "THE", "ONE", "TWO", "THREE",
         "III", "RECORDED", "RERECORDED", "LESS", "RESIDUE", "ADDITIONAL", "AMOUNT",
         "CONSIDERATION")  # fmt: skip
LAND_SQL = r"""
CREATE TEMP TABLE om_loan AS SELECT *, u IN (SELECT u FROM om_lot) AS lot
FROM om_paper WHERE kind = 'loan';
CREATE MACRO om_bare(said) AS regexp_replace(regexp_replace(regexp_replace(regexp_replace(
    array_to_string(string_split(said, ' | ')[2:], ' '), '[0-9][0-9,]*\.[0-9]{{2}}$', ''),
    '([0-9]),([0-9]{{3}})', '\1\2', 'g'), '([0-9])-([A-Z])\b', '\1\2', 'g'),
    '\b(LO?TS?|UNITS?) NOS?\b\.?', '\1', 'g');
-- lots and units, with a letter behind (16A), before (D-40, DP 60) or alone (LOT E), and areas
CREATE MACRO om_lot_numbers(text) AS list_distinct(list_concat(flatten(list_transform(
    regexp_extract_all(text, '\b(LO?TS?|UNITS?) *#? *[0-9]+[A-Z]?\b'
                          || '(( *,| *&| +AND)+ *[0-9]+[A-Z]?\b)*'),
    lambda y: regexp_extract_all(y, '[0-9]+[A-Z]?'))),
    list_transform(regexp_extract_all(text, '(^[A-Z]-|\b(LO?TS?|UNITS?) '
                          || '([ABD-Z][A-Z]?|C[A-SU-Z]?)[- ]?)[0-9]+\b'),
        lambda y: regexp_replace(regexp_replace(y, '^(LO?TS?|UNITS?) ', ''), '[- ]', '', 'g')),
    regexp_extract_all(text, '\bLO?T ([A-Z])([ ,;]+[^0-9 ]|[ ,;]*$)', 1),
    regexp_extract_all(text, '([0-9.]*[0-9][0-9.][0-9][0-9.]*) *(SQ|AC)', 1)));
-- the amount that some descriptions end with
CREATE MACRO om_sum(said) AS regexp_extract(said, '[0-9][0-9,]*\.[0-9]{{2}}$');
CREATE MACRO om_blocks(text) AS regexp_extract_all(text, '\bBL(OC)?KS? *#? *([0-9]+|[A-Z]\b)', 2);
CREATE MACRO om_places(text) AS list_filter(regexp_extract_all(text, '[A-Z]{{3,}}'),
    lambda w: w NOT IN {forms});
-- two lists of names with none alike; an empty one says nothing
CREATE MACRO om_differ(a, b) AS len(a) > 0 AND len(b) > 0 AND len(list_filter(a, lambda x:
    len(list_filter(b, lambda y: om_near(x, y))) > 0)) = 0;
CREATE TEMP TABLE om_common AS SELECT coalesce(list(w), []) AS common FROM (
    SELECT w FROM (SELECT unnest(list_distinct(regexp_extract_all(om_bare(said), '[A-Z]{{3,}}')))
                       AS w FROM om_loan)
    GROUP BY 1 HAVING count(*) > 20 AND count(*) * {common} > (SELECT count(*) FROM om_loan));
CREATE MACRO om_rare(text, common) AS
    list_filter(om_places(text), lambda w: NOT list_contains(common, w));
"""

EARLIER_SQL = r"""
CREATE MACRO om_place(b, p, num) AS coalesce(
    try_cast(b AS HUGEINT) * 1000000 + try_cast(p AS HUGEINT), try_cast(num AS HUGEINT));
CREATE TEMP TABLE om_sale AS WITH sale AS (
    SELECT u, d, said FROM om_paper WHERE kind = 'foreclosure' AND {sold})
-- the loan it was held under, stored or only cited by book and page
SELECT s.u, s.d, s.said, x.u AS loan, x.d AS loan_d, om_place(x.b, x.p, x.num) AS place,
       x.said AS loan_said
FROM sale s JOIN om_cited c ON c.u = s.u JOIN om_paper x ON x.u = c.loan AND x.kind = 'loan'
UNION ALL SELECT u, d, said, NULL, NULL, om_place(x[1], x[2], NULL), NULL FROM (
    SELECT u, d, said,
           list_transform(regexp_extract_all(y, '[0-9]+'), lambda z: ltrim(z, '0')) AS x
    FROM (SELECT s.*, unnest(regexp_extract_all(t.text, {cites})) AS y
          FROM om_text t JOIN sale s USING (u) WHERE NOT EXISTS (SELECT 1 FROM om_ref)))
WHERE len(x) = 2 AND (x[1], x[2]) NOT IN (SELECT (b, p) FROM om_paper);
-- the borrower's later loans, and the earlier ones whose lender let that one go first
CREATE TEMP TABLE om_later AS
SELECT DISTINCT m.u AS loan, m.d AS loan_d, m.said, m.lot, s.u, s.d, s.loan AS first,
       s.loan_d AS first_d, s.said AS sale_said, s.loan_said AS first_said
FROM om_sale s JOIN om_key z ON z.u = s.u
JOIN om_key y ON y.k = z.k AND y.role = 'borrower' AND om_given(y.given, z.given)
JOIN om_loan m ON m.u = y.u AND m.d <= s.d
LEFT JOIN om_link b ON b.loan = m.u AND b.kind = 'subordination' AND starts_with(b.how, 'cited')
     AND b.d BETWEEN s.loan_d - 90 AND s.d
WHERE m.u NOT IN (SELECT u FROM om_misdated) AND s.loan IS DISTINCT FROM m.u
  AND (b.u IS NOT NULL OR CASE
       WHEN s.loan_d IS DISTINCT FROM m.d AND s.loan_d IS NOT NULL THEN s.loan_d < m.d
       WHEN s.loan IS NULL AND m.b = '' THEN false
       ELSE s.place < om_place(m.b, m.p, m.num) END);
INSERT INTO om_link
WITH land AS (
    SELECT loan, u, d, loan_d = first_d AS one_day, om_bare(said) AS a, om_bare(x) AS b FROM (
        SELECT *, unnest([sale_said, first_said]) AS x FROM om_later
        WHERE NOT (lot AND u IN (SELECT u FROM om_lot))) WHERE x IS NOT NULL),
words AS (
    SELECT *, om_places(a) AS pa, om_places(b) AS pb, om_blocks(a) AS ba, om_blocks(b) AS bb,
           om_rare(a, common) AS ra, om_rare(b, common) AS rb
    FROM land, om_common),
same AS (
    SELECT loan, u, d FROM words WHERE a = b AND (length(a) >= 12 OR (one_day AND a <> ''))
    UNION SELECT loan, u, d FROM words
    WHERE list_has_any(om_lot_numbers(a), om_lot_numbers(b))
      AND (len(ba) = 0 OR len(bb) = 0 OR list_has_any(ba, bb))
      AND (replace(a, ' ', '') = replace(b, ' ', '') OR NOT om_differ(ra, rb)
           AND (list_has_any(ba, bb) OR NOT om_differ(pa, pb)))
    UNION SELECT r.loan, r.u, r.d FROM om_later r JOIN om_lot f ON f.u = r.loan
    JOIN om_lot g ON g.u = r.u AND g.l = f.l),
-- no two of the papers print where the land is, and the districts they print are not two
silent AS (
    SELECT loan, u, d FROM words GROUP BY ALL HAVING NOT bool_or(om_differ(pa, pb)
        OR (len(ra) > 0 OR len(om_lot_numbers(a)) > 0)
           AND (len(rb) > 0 OR len(om_lot_numbers(b)) > 0)))
SELECT DISTINCT loan, u, 'foreclosure', d, 'earlier_loan' FROM same
WHERE (loan, u) NOT IN (SELECT (loan, u) FROM om_link)
UNION SELECT s.loan, s.u, 'foreclosure', s.d, 'land_unknown' FROM silent s
JOIN om_name f ON f.u = s.loan AND f.role = 'borrower' JOIN om_name g ON g.u = s.u
WHERE om_one(om_bare_name(f.x), om_bare_name(g.x), f.org OR g.org)
  AND s.loan NOT IN (SELECT loan FROM om_link WHERE kind = 'foreclosure'
                     UNION SELECT loan FROM same);
"""

LINK_SQL = """
-- a paper that cites a stored loan is that loan's alone
CREATE TEMP TABLE om_link AS
WITH c AS (SELECT DISTINCT c.loan, c.u, x.kind, x.d
           FROM om_cited c
           JOIN om_paper x ON x.u = c.u AND x.kind NOT IN ('loan', 'deed', 'rents')
           JOIN om_paper m ON m.u = c.loan AND m.kind = 'loan' AND m.d <= x.d),
same AS (SELECT c.loan, c.u FROM c JOIN om_key y ON y.u = c.loan AND y.role = 'borrower'
         JOIN om_key z ON z.u = c.u AND z.k = y.k
         UNION SELECT c.loan, c.u FROM c JOIN om_first y ON y.u = c.loan AND y.role = 'borrower'
         JOIN om_first z ON z.u = c.u AND om_near(y.k, z.k))
SELECT c.*, CASE WHEN same.u IS NULL THEN 'cited_only' ELSE 'cited' END AS how
FROM c LEFT JOIN same USING (loan, u);
-- a paper whose date is wrong may be as late as the index's last day
CREATE TEMP TABLE om_open AS SELECT u, CASE WHEN u IN (SELECT u FROM om_misdated)
       THEN (SELECT max(d) FROM om_paper) ELSE d END AS d, kind, u IN (SELECT u FROM om_lot) AS lot,
       u IN (SELECT u FROM om_cites) AS cites
FROM om_paper
WHERE kind NOT IN ('loan', 'deed', 'rents', 'other') AND u NOT IN (SELECT u FROM om_link);
-- a borrower's mortgage that cites an earlier one of theirs: recorded again, corrected or renewed
CREATE TEMP TABLE om_again AS
SELECT DISTINCT c.loan, c.u, x.d, 'cited' AS how
FROM om_cited c JOIN om_loan x ON x.u = c.u AND c.u <> c.loan
JOIN om_loan m ON m.u = c.loan JOIN om_key y ON y.u = c.loan AND y.role = 'borrower'
JOIN om_key z ON z.u = c.u AND z.role = 'borrower' AND z.k = y.k;
-- or that says it was recorded again and cites nothing: any of the year before, not plainly
-- elsewhere or of another amount
CREATE TEMP TABLE om_copy AS
SELECT DISTINCT x.u, x.d, x.said, om_bare(x.said) AS b, z.k, z.given
FROM om_loan x JOIN om_key z ON z.u = x.u AND z.role = 'borrower'
WHERE x.u IN (FROM om_twice) AND x.u NOT IN (SELECT u FROM om_again);
INSERT INTO om_again
WITH two AS (SELECT DISTINCT m.u AS loan, x.u, x.d, om_bare(m.said) AS a, x.b
             FROM om_copy x JOIN om_key y ON y.k = x.k AND y.role = 'borrower'
                  AND om_given(y.given, x.given)
             JOIN om_loan m ON m.u = y.u AND m.u <> x.u AND m.d BETWEEN x.d - 366 AND x.d
             WHERE (m.d < x.d OR m.u NOT IN (FROM om_twice)) AND (om_sum(m.said) = '' OR
                    om_sum(x.said) IN ('', om_sum(m.said))))
SELECT loan, u, d, 'name' FROM two, om_common
WHERE NOT om_differ(om_rare(a, common), om_rare(b, common))
  AND (len(om_lot_numbers(a)) = 0 OR len(om_lot_numbers(b)) = 0
       OR list_has_any(om_lot_numbers(a), om_lot_numbers(b)));
-- on the loan's lot: the loans whose borrower it names, else whose lender, else all of them
CREATE TEMP TABLE om_pair AS
SELECT DISTINCT m.u AS loan, x.u, x.kind, x.d
FROM om_open x JOIN om_lot a ON a.u = x.u JOIN om_lot b ON b.l = a.l
JOIN om_loan m ON m.u = b.u AND m.d <= x.d;
CREATE TEMP TABLE om_on_lot AS
WITH borrower AS (
    SELECT p.loan, p.u FROM om_pair p JOIN om_key y ON y.u = p.loan AND y.role = 'borrower'
    JOIN om_key z ON z.u = p.u AND z.k = y.k
    UNION SELECT p.loan, p.u FROM om_pair p
    JOIN om_first y ON y.u = p.loan AND y.role = 'borrower'
    JOIN om_first z ON z.u = p.u AND om_near(y.k, z.k)),
lender AS (
    SELECT DISTINCT p.loan, p.u FROM om_pair p
    JOIN om_lender y ON y.u = p.loan AND y.role = 'lender'
    JOIN om_lender z ON z.u = p.u AND z.k = y.k),
scored AS (
    SELECT p.*, CASE WHEN b.u IS NOT NULL THEN 3
                     WHEN l.u IS NOT NULL AND p.kind IN ('transfer', 'trustee') THEN 3
                     WHEN l.u IS NOT NULL THEN 2 ELSE 1 END AS score
    FROM om_pair p LEFT JOIN borrower b USING (loan, u) LEFT JOIN lender l USING (loan, u))
SELECT loan, u, kind, d,
       CASE score WHEN 3 THEN 'borrower' WHEN 2 THEN 'lender' ELSE 'lot' END AS how
FROM scored WHERE loan NOT IN (SELECT u FROM om_misdated)
QUALIFY score = max(score) OVER (PARTITION BY u);
INSERT INTO om_link SELECT * FROM om_on_lot;
-- by name, where the lot cannot decide
CREATE TEMP TABLE om_maybe AS
SELECT DISTINCT m.u AS loan, o.u, o.kind, o.d, o.cites,
       o.cites AND (EXISTS (SELECT 1 FROM om_dated t WHERE t.u = o.u AND t.d IN (m.d, m.signed))
                    OR EXISTS (SELECT 1 FROM om_number c WHERE c.u = o.u
                               AND ((c.a = m.b AND m.b <> '') OR (c.b = m.p AND m.p <> ''))
                               AND c.u NOT IN (FROM om_landed))) AS near
FROM om_loan m JOIN om_key y ON y.u = m.u AND y.role = 'borrower'
JOIN om_key z ON z.k = y.k AND om_given(y.given, z.given)
JOIN om_open o ON o.u = z.u AND m.d <= o.d
WHERE NOT (m.lot AND o.lot);
CREATE TEMP TABLE om_by_name AS
WITH apart AS (SELECT s.loan, s.u FROM om_maybe s JOIN om_printed f ON f.u = s.loan
               JOIN om_printed g ON g.u = s.u GROUP BY 1, 2 HAVING NOT bool_or(f.l = g.l))
SELECT * FROM om_maybe ANTI JOIN apart USING (loan, u);
INSERT INTO om_link
SELECT loan, u, kind, d, CASE WHEN near THEN 'near_cite' ELSE 'name' END
FROM om_by_name WHERE near OR NOT cites;
-- A paper that cites no loan of anybody it names: it cites a stranger's, the clerk calls its number
-- wrong, or the page is empty and the loan names no lender to tell by. It is meant for a loan of a
-- borrower it names: the one whose number is nearly the same, else any. Not so when it cites a book
-- of liens or deeds, or when the number that fits a stranger's loan is no citation (lots 93, 94).
CREATE TEMP TABLE om_stray AS
SELECT u, kind, d, CASE WHEN u IN (FROM om_wrong) THEN 'wrong'
       WHEN u IN (FROM om_elsewhere) OR u NOT IN (FROM om_cites) THEN NULL
       WHEN u IN (SELECT u FROM om_link WHERE how = 'cited_only') THEN 'stranger'
       WHEN u IN (FROM om_empty) THEN 'empty' END AS why FROM om_paper
WHERE why IS NOT NULL AND kind NOT IN ('loan', 'deed', 'rents', 'other')
  AND u NOT IN (SELECT u FROM om_link WHERE how = 'cited');
CREATE TEMP TABLE om_stray_pair AS
SELECT DISTINCT m.u AS loan, m.b, m.p, x.u, x.kind, x.d, x.why
FROM om_stray x JOIN om_key z ON z.u = x.u JOIN om_key y ON y.k = z.k AND y.role = 'borrower'
JOIN om_loan m ON m.u = y.u AND m.d <= x.d
JOIN om_name f ON f.u = m.u AND f.role = 'borrower'
JOIN om_name g ON g.u = x.u AND g.role NOT IN ('creditor', 'lender')
WHERE om_one(om_bare_name(f.x), om_bare_name(g.x), f.org OR g.org) AND (x.why <> 'empty'
   OR m.u NOT IN (SELECT u FROM om_name WHERE role = 'lender' AND NOT trustee));
CREATE TEMP TABLE om_astray AS
SELECT DISTINCT s.loan, s.u, s.kind, s.d, s.why, c.u IS NOT NULL AS near
FROM om_stray_pair s LEFT JOIN om_number c ON c.u = s.u AND s.b <> '' AND s.p <> ''
     AND (c.a = s.b OR levenshtein(c.a, s.b) <= 1 AND levenshtein(c.b, s.p) <= 1)
QUALIFY near OR NOT bool_or(near) OVER (PARTITION BY s.u);
-- which lot a paper is on, as the index ties it (1) or as its description prints it (2): two
-- papers that both say and share none are on different land
CREATE TEMP TABLE om_where AS SELECT u, l, 1 AS by FROM om_lot UNION SELECT u, l, 2 FROM om_printed;
INSERT INTO om_link
WITH apart AS (SELECT s.loan, s.u FROM om_astray s JOIN om_where f ON f.u = s.loan
               JOIN om_where g ON g.u = s.u AND g.by = f.by
               GROUP BY s.loan, s.u, f.by HAVING NOT bool_or(f.l = g.l))
SELECT loan, u, kind, d, CASE WHEN near THEN 'near_cite' WHEN why = 'empty' THEN 'empty_page'
                         ELSE 'name' END
FROM om_astray ANTI JOIN apart USING (loan, u)
-- what another paper closed is not in doubt by this one
WHERE loan NOT IN (SELECT loan FROM om_link
                   WHERE kind IN ('payoff', 'foreclosure', 'extension', 'transfer'));
-- Papers between the loan's two sides, joined on borrower and lender at once: either name alone
-- pairs every loan of a large lender with every other.
CREATE TEMP TABLE om_two AS
SELECT DISTINCT x.u, x.d, CASE x.kind WHEN 'deed' THEN CASE z.role WHEN 'grantee'
       THEN 'deed_from_lender' ELSE 'deed_to_lender' END WHEN 'rents' THEN 'other'
       ELSE x.kind END AS kind, z.k, b.k AS lender
FROM om_paper x JOIN om_key z ON z.u = x.u JOIN om_lender b ON b.u = x.u
WHERE CASE x.kind WHEN 'deed' THEN (z.role, b.role) IN (('grantee', 'grantor'),
                                                        ('grantor', 'grantee'))
                  WHEN 'loan' THEN z.role = 'borrower' AND b.role = 'lender'
                  WHEN 'other' THEN true WHEN 'rents' THEN true
                  ELSE x.u IN (SELECT u FROM om_open WHERE lot OR cites) END;
CREATE TEMP TABLE om_same_two AS
SELECT DISTINCT m.u AS loan, x.u, x.kind, x.d
FROM om_two m JOIN om_two x ON x.k = m.k AND x.lender = m.lender AND x.d >= m.d
WHERE m.kind = 'loan' AND (x.d > m.d OR x.kind NOT IN ('loan', 'other', 'deed_from_lender',
                                                       'deed_to_lender'));
CREATE TEMP TABLE om_apart AS
SELECT s.loan, s.u FROM om_same_two s JOIN om_where f ON f.u = s.loan
JOIN om_where g ON g.u = s.u AND g.by = f.by
GROUP BY s.loan, s.u, f.by HAVING NOT bool_or(f.l = g.l);
INSERT INTO om_link
SELECT s.loan, s.u, s.kind, s.d, 'other_lot' FROM om_same_two s
JOIN om_loan m ON m.u = s.loan AND m.lot JOIN om_open o ON o.u = s.u AND o.lot
WHERE (s.loan, s.u) NOT IN (SELECT (loan, u) FROM om_link);
-- what closes the paper recorded with the loan (its assignment of rents, a notice) may close it
INSERT INTO om_link
SELECT DISTINCT s.loan, s.u, s.kind, s.d, 'beside' FROM om_same_two s
JOIN om_loan m ON m.u = s.loan JOIN om_open o ON o.u = s.u JOIN om_cited c ON c.u = s.u
JOIN om_paper x ON x.u = c.loan AND x.d = m.d AND x.b = m.b AND m.b <> ''
WHERE (s.loan, s.u) NOT IN (SELECT (loan, u) FROM om_link);
INSERT INTO om_link
SELECT DISTINCT m.u, o.u, o.kind, o.d, 'beside' FROM om_open o JOIN om_cited c ON c.u = o.u
JOIN om_paper x ON x.u = c.loan AND x.kind = 'rents' JOIN om_loan m ON m.d = x.d
JOIN om_key y ON y.u = m.u AND y.role = 'borrower' JOIN om_key z ON z.u = x.u AND z.k = y.k
WHERE (m.u, o.u) NOT IN (SELECT (loan, u) FROM om_link);
-- a wrong number in the citation of a paper that names both and is tied to nothing so far
INSERT INTO om_link
SELECT DISTINCT s.loan, s.u, s.kind, s.d, 'near_cite' FROM om_same_two s
ANTI JOIN om_apart USING (loan, u) JOIN om_loan m ON m.u = s.loan JOIN om_open o ON o.u = s.u
JOIN om_number c ON c.u = s.u AND c.a = m.p
WHERE o.cites AND length(m.p) >= 3 AND s.u NOT IN (SELECT u FROM om_link);
INSERT INTO om_link
SELECT loan, u, kind, d, 'empty_page' FROM om_same_two ANTI JOIN om_apart USING (loan, u)
WHERE u IN (FROM om_empty) AND u IN (SELECT u FROM om_open) AND u NOT IN (SELECT u FROM om_link);
-- the borrower's later deed to the lender, the lender's to the borrower, another loan, any other
INSERT INTO om_link
SELECT s.loan, s.u, CASE s.kind WHEN 'loan' THEN 'later_loan' ELSE s.kind END, s.d,
       CASE WHEN s.kind = 'deed_to_lender' AND m.lot AND s.u IN (SELECT u FROM om_lot)
            THEN 'borrower' ELSE 'name' END
FROM om_same_two s ANTI JOIN om_apart USING (loan, u) JOIN om_loan m ON m.u = s.loan
WHERE s.kind IN ('loan', 'other', 'deed_from_lender', 'deed_to_lender');
INSERT INTO om_link SELECT loan, u, 'later_loan', d, how FROM om_again
WHERE how = 'cited' OR (loan, u) NOT IN (SELECT (loan, u) FROM om_link);
-- a paper recorded with the loan does not extend it: it is about an older one, or part of this one
DELETE FROM om_link WHERE kind = 'extension'
    AND (loan, d) IN (SELECT (u, d) FROM om_loan);
-- what closes one of the two may close the other
INSERT INTO om_link
SELECT DISTINCT m.u, k.u, k.kind, k.d, 'through_loan' FROM om_link k
JOIN (SELECT loan AS a, u AS b FROM om_again UNION SELECT u, loan FROM om_again) g ON g.a = k.loan
JOIN om_loan m ON m.u = g.b AND m.d <= k.d
WHERE k.how IN ('cited', 'borrower') AND k.kind NOT IN ('later_loan', 'other')
  AND (m.u, k.u) NOT IN (SELECT (loan, u) FROM om_link);
"""


def steady_from(con: duckdb.DuckDBPyConnection, until: date) -> int | None:
    """The first year from which the index holds payoffs steadily (module docstring), or None. An
    index that starts inside a year is held to that year's share of the papers."""
    years = con.execute("""SELECT year(d), count(*), count(*) FILTER (WHERE kind = 'loan'),
            count(*) FILTER (WHERE kind = 'payoff'), min(d) FROM om_paper WHERE year(d) < ?
            GROUP BY 1 ORDER BY 1 DESC""", [until.year]).fetchall()  # fmt: skip
    if not years:
        return None
    middle = median(n for _, n, _, _, _ in years[:10])
    first = None
    for n, (year, papers, loans, payoffs, start) in enumerate(years):
        part = (date(year, 12, 31) - start).days + 1 if start == years[-1][4] else 366
        if (year != until.year - 1 - n or not payoffs or payoffs * STEADY_SHARE < loans
                or papers * STEADY_PAPERS * 366 < middle * part):  # fmt: skip
            break
        first = year
    return first


def _plus(d: date, years: int | None) -> date | None:
    if years is None:
        return None
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # 29 February
        return date(d.year + years, 3, 1)


def _owners(con: duckdb.DuckDBPyConnection, lake: Path, source: str | None) -> bool:
    """The names on the newest owner list, by lot. False when there is no list here."""
    con.execute("CREATE TEMP TABLE om_owner (l VARCHAR, k VARCHAR)")
    files = [_files(lake, t, [source]) for t in ("owner_snapshot", "party")] if source else []
    if not files or not all(files):
        return False
    con.execute(f"""INSERT INTO om_owner
        SELECT parcel_uid, unnest(list_append(om_keys(x, org), CASE WHEN org THEN '' ELSE x[1] END))
        FROM (SELECT parcel_uid, om_words(raw_name) AS x, party_kind = 'org' AS org
              FROM {_current(con, files[0])} o JOIN {_current(con, files[1])} p USING (party_id)
              QUALIFY observed_on = max(observed_on) OVER (PARTITION BY parcel_uid))""")  # noqa: S608
    return True


def search(con: duckdb.DuckDBPyConnection, lake: Path, source_id: str, cfg: Settings,
           min_years: int | None = None,
           ) -> tuple[list[dict[str, Any]], dict[str, Any]]:  # fmt: skip
    """(one row per old loan, the counts) for one clerk's index."""
    spec = cfg.sources[source_id]
    rule = cfg.expiry[spec.state]
    years = spec.years or cfg.min_years if min_years is None else min_years
    prepare(con, lake, source_id, cfg)
    if not spec.lots:
        con.execute("DELETE FROM om_lot")
    con.execute(DATES_SQL)
    con.execute(LAND_SQL.format(common=COMMON, forms=FORMS))
    con.execute(LINK_SQL)
    con.execute(EARLIER_SQL.format(sold=SOLD, cites=_q(cfg.cites)))
    owners = _owners(con, lake, spec.owners)
    row = con.execute("SELECT min(d), max(d) FROM om_paper").fetchone()
    assert row is not None
    first, until = row
    if first is None:
        raise RuntimeError(f"{source_id}: no dated papers")
    steady = steady_from(con, until)
    got = con.execute("""
        WITH near AS (  -- the strongest tie of each kind, then the earliest
            SELECT loan, kind, count(*) AS n, arg_min(u, (how <> 'cited', d, u)) AS u,
                   arg_min(how, (how <> 'cited', d, u)) AS how, max(d) AS last
            FROM om_link GROUP BY ALL),
        of_loan AS (SELECT loan, map_from_entries(list((kind,
                        {'n': n, 'u': u, 'how': how, 'last': last}))) AS ties FROM near GROUP BY 1),
        who AS (SELECT u, list(DISTINCT name ORDER BY name) FILTER (WHERE role = 'borrower') AS bs,
                       list(DISTINCT name ORDER BY name) FILTER (WHERE role = 'lender') AS ls,
                       bool_and(trustee) FILTER (WHERE role = 'lender') AS only_trustee
                FROM om_name GROUP BY 1),
        lots AS (SELECT u, list(DISTINCT l ORDER BY l) AS ls FROM om_lot GROUP BY 1),
        sold AS (  -- the borrower's first deed out of a lot of the loan, on or after its day
            SELECT m.u, min(x.d) AS d FROM om_loan m JOIN om_lot a ON a.u = m.u
            JOIN om_lot b ON b.l = a.l
            JOIN om_paper x ON x.u = b.u AND x.kind = 'deed' AND x.d >= m.d
            JOIN om_key y ON y.u = m.u AND y.role = 'borrower'
            JOIN om_key z ON z.u = x.u AND z.role = 'grantor' AND z.k = y.k GROUP BY 1),
        later AS (SELECT m.u, count(DISTINCT x.u) AS n FROM om_loan m JOIN om_lot a ON a.u = m.u
                  JOIN om_lot b ON b.l = a.l JOIN om_loan x ON x.u = b.u AND x.d > m.d GROUP BY 1),
        owner AS (SELECT a.u, bool_or(y.k IS NOT NULL OR z.k IS NOT NULL) AS same
                  FROM om_lot a JOIN om_owner o USING (l)
                  LEFT JOIN om_key y ON y.u = a.u AND y.role = 'borrower' AND y.k = o.k
                  LEFT JOIN om_first z ON z.u = a.u AND z.role = 'borrower' AND z.k = o.k
                  GROUP BY 1)
        SELECT m.u, m.d, m.signed, m.num, m.b, m.p, m.amount, m.due, who.bs, who.ls, lots.ls,
               t.ties, sold.d, coalesce(later.n, 0), owner.same, who.only_trustee,
               m.u IN (FROM om_misdated)
        FROM om_loan m LEFT JOIN who USING (u) LEFT JOIN lots USING (u)
        LEFT JOIN of_loan t ON t.loan = m.u LEFT JOIN sold USING (u) LEFT JOIN later USING (u)
        LEFT JOIN owner USING (u) ORDER BY m.d, m.u""").fetchall()
    rows = []
    for (uid, on, signed, num, book, page, amount, due, borrowers, lenders, lots, ties, sold, later,
         same, only_trustee, misdated) in got:  # fmt: skip
        if on > (_plus(until, -years) or until):
            continue
        ties = ties or {}
        status, why = _status(ties, on, steady, bool(borrowers), misdated)
        after, without = rule.periods(signed or on)
        rows.append({
            "status": status, "why": why, "mortgage": uid, "recorded_on": on,
            "years_old": (until.year - on.year) - ((until.month, until.day) < (on.month, on.day)),
            "instrument_number": num, "book": book or None, "page": page or None,
            "amount": amount, "borrowers": "; ".join(borrowers or []),
            "lenders": "; ".join(lenders or []), "lender_is_only_a_trustee": bool(only_trustee),
            "lots": "; ".join(lots or []),
            **{f"{k}_{part}": ties[k][field] if k in ties else None
               for k in (*KINDS, "deed_to_lender", "deed_from_lender", "later_loan", "other")
               for part, field in (("ref", "u"), ("tie", "how"), ("last_on", "last"))},
            "borrower_deeded_on": sold, "later_mortgages_on_lot": later if spec.lots else None,
            "owner_now_shares_borrower_name": same,
            "due_date": due, "due_date_plus": _plus(due, after) if due else None,
            "if_no_due_date_until": None if due else _plus(signed or on, without),
            "statute": rule.cite, "statute_approved_by": rule.approved_by,
        })  # fmt: skip
    counts = {s: sum(r["status"] == s for r in rows) for s in STATUS}
    listed = [r for r in rows if r["status"] == STATUS[-1]]
    loose = con.execute("""SELECT kind, count(*) FILTER (WHERE u NOT IN (SELECT u FROM om_link)
            AND NOT cites), count(*) FROM om_open GROUP BY 1""").fetchall()  # fmt: skip
    weeks = con.execute("""SELECT count(DISTINCT date_trunc('week', d)) FROM om_paper
            WHERE d >= ?""", [date(steady or first.year, 1, 1)]).fetchone()  # fmt: skip
    assert weeks is not None
    span = (until - max(first, date(steady or first.year, 1, 1))).days // 7 + 1
    return rows, {
        "source": source_id, "state": spec.state, "first_paper": first, "last_paper": until,
        "payoffs_steady_from": steady, "weeks_with_no_paper_since": max(0, span - weeks[0]),
        "min_years": years, "old_mortgages": len(rows), **counts,
        "cant_tell_why": dict(Counter(r["why"] for r in rows if r["status"] == "cant_tell")),
        "listed_partly_released": sum(bool(r["partial_ref"]) for r in listed),
        "listed_lender_is_only_a_trustee": sum(r["lender_is_only_a_trustee"] for r in listed),
        "listed_later_loan_from_same_lender": sum(bool(r["later_loan_ref"]) for r in listed),
        "listed_other_paper_with_lender": sum(bool(r["other_ref"]) for r in listed),
        "listed_borrower_sold_since": None if not spec.lots else  # a deed is tied by its lot
            sum(bool(r["borrower_deeded_on"]) for r in listed),
        "listed_owner_now_shares_name": None if not owners else
            sum(bool(r["owner_now_shares_borrower_name"]) for r in listed),
        "listed_past_date_if_no_due_date": sum(
            bool(r["if_no_due_date_until"] and r["if_no_due_date_until"] <= until) for r in listed),
        "papers_naming_no_loan": {k: n for k, n, _ in sorted(loose) if n},
    }  # fmt: skip


def _status(ties: Mapping[str, Mapping[str, Any]], on: date, steady: int | None,
            named: bool, misdated: bool) -> tuple[str, str | None]:  # fmt: skip
    for kind, status in (("payoff", "maybe_paid"), ("foreclosure", "foreclosure"),
                         ("deed_to_lender", "lender_took_land"),
                         ("deed_from_lender", "maybe_paid"), ("extension", "extended"),
                         ("transfer", "transferred")):  # fmt: skip
        if (tie := ties.get(kind)) and tie["how"] != "land_unknown":
            sure = kind == "payoff" and tie["how"] == "cited"
            return ("paid" if sure else status), tie["how"]
    if misdated:
        return "cant_tell", "its recording date does not fit its number"
    if "foreclosure" in ties:
        return "cant_tell", ("land of the borrower was sold under an earlier loan, and the papers "
                             "do not print which")  # fmt: skip
    if "trustee" in ties:
        return "cant_tell", "a new trustee was named later: that paper may carry the payoff"
    if steady is None or on.year < steady:
        return "cant_tell", "recorded before the index holds payoffs steadily"
    return ("nothing_on_record", None) if named else ("cant_tell", "the index names no borrower")


def write(rows: list[dict[str, Any]], counts: Mapping[str, Any], out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{counts['source']}.csv"
    order = {s: n for n, s in enumerate(reversed(STATUS))}
    with path.open("w", encoding="utf-8", newline="") as fh:
        if rows:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(sorted(rows, key=lambda r: (order[r["status"]], r["recorded_on"])))
    (out / f"{counts['source']}.json").write_text(
        json.dumps(counts, indent=1, default=str) + "\n", encoding="utf-8")  # fmt: skip
    return path


def show(con: duckdb.DuckDBPyConnection, lake: Path, source_id: str, cfg: Settings,
         uid: str) -> list[dict[str, Any]]:  # fmt: skip
    """Every paper on the loan's lots and every one naming its borrower, oldest first, to check by
    hand what the search says. Private: it holds names."""
    search(con, lake, source_id, cfg, 0)
    cur = con.execute("""
        WITH lot AS (SELECT DISTINCT b.u FROM om_lot a JOIN om_lot b USING (l) WHERE a.u = $1),
        named AS (SELECT DISTINCT z.u FROM om_key y JOIN om_key z USING (k)
                  WHERE y.u = $1 AND y.role = 'borrower')
        SELECT x.d AS recorded_on, x.u AS ref, x.raw AS printed_type, x.kind,
               x.u = $1 AS this_loan, x.u IN (SELECT u FROM lot) AS on_its_lot,
               x.u IN (SELECT u FROM named) AS names_its_borrower,
               (SELECT any_value(how) FROM om_link k WHERE k.loan = $1 AND k.u = x.u) AS tie,
               (SELECT string_agg(DISTINCT role || ': ' || name, '; ' ORDER BY role || ': ' || name)
                FROM om_name n WHERE n.u = x.u) AS names, x.said
        FROM om_paper x WHERE x.u = $1 OR x.u IN (SELECT u FROM lot) OR x.u IN (SELECT u FROM named)
        ORDER BY x.d, x.u""", [uid])  # fmt: skip
    cols = [c[0] for c in cur.description or ()]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="equity.old_mortgages")
    ap.add_argument("command", choices=("run", "show"))
    ap.add_argument("refs", nargs="+", help="run: source ids; show: one mortgage ref")
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--min-years", type=int, default=None)
    args = ap.parse_args(argv)
    cfg = load()
    for ref in args.refs:
        source_id = ref if args.command == "run" else ref.split(":", 1)[0]
        if source_id not in cfg.sources:
            raise SystemExit(f"{source_id}: not in config/{CONFIG}")
        with duckdb.connect() as con:
            if args.command == "show":
                for r in show(con, args.lake, source_id, cfg, ref):
                    print(json.dumps(r, default=str))
                continue
            rows, counts = search(con, args.lake, source_id, cfg, args.min_years)
        path = write(rows, counts, args.out)
        print(json.dumps(counts, indent=1, default=str))
        print(f"{path}: private, {counts[STATUS[-1]]:,} loans on the list")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
