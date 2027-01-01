"""Search the query catalog (equity.search_index) by name or address, with every hit explained.

    uv run python -m equity.search "JOHN A SMITH" --state OH
    uv run python -m equity.search "ACME HOLDINGS LLC" --kind org --json
    uv run python -m equity.search --address "123 MAIN ST" --zip 43215
    uv run python -m equity.search --show ia.scott.parcels:<party_id>

Name hits are ranked by fixed rules, best first. A query's name_key is built exactly as the
matcher builds it (upper-case words, punctuation and JR/SR/AND/TR/... dropped, de-duplicated,
sorted), so word order and punctuation never matter:

  exact        same name_key                                          score 1.00
  all_words    every query word is in the name, plus 1-2 more words   0.95 / 0.90
  initial      all query words but one are in the name, and that one   0.85
               is an initial of a name word (or the name has its initial);
               every full name word is in the query or expands a query initial
  sounds_like  every query word is in the name or has the same        0.82
               sound as a name word (3+ letters): Soundex after the first
               letters' sound (PH = F, CHR = KR, C = K...); counts within 1
  company_begins  a company whose longer name begins with the words   0.80 to 0.74
               typed (TESTMID: TESTMID CREDIT MANAGEMENT INC), 3+ words more
  joint_name   one of the people in a record of several (SMITH JOHN R    0.83 to 0.77
               & MARY ELLEN), when the record has 3+ words more
  similar      each query word's best Jaro-Winkler similarity to a    0.80 x similarity
               name word, averaged, >= 0.90 (word counts within 1), among
               names sharing one of the query's two rarest words

  other spellings (equity.name_spellings): accents, words joined or     0.97 to 0.74
               apart (O'BRIEN, OBRIEN), legal forms (LLC, L.L.C.), words cut short (WM,
               PROPS), nicknames (BILL), and a word fewer; "read as" says what was changed

A court's case number ("50919-49", punctuation aside) finds everyone in that case, debtors first,
and no one else (rule case_number).

Registered businesses (Secretary of State records) are searched too; their refs read
source_id:business:<sos_id>, and --show lists their officers, agents and members.
--network walks a party's links outward (parcels, co-owners, documents and the parcels they
are recorded against, cases, businesses, same address, same name elsewhere) as nodes and
edges. --parcel shows a parcel's owners, value and recorded documents.

Each hit carries what the catalog links to it: parcels owned (with the latest value), debts
and recorded documents it is a party to, court cases, and businesses it holds a role in.
Address search standardizes the street with the matcher's street_norm (USPS Publication 28
words) and finds parcels at that situs and parties mailed there; a whole address on one line
is split into its street, city, state and ZIP (equity.address_lines).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb

from equity import address_lines as al
from equity import name_spellings as ns
from equity import restricted_docs
from equity.matching import orgs
from equity.matching.names import BUSINESS_WORDS, trust_facts
from equity.matching.resolve import STOP
from equity.search_index import (
    DEFAULT_DB,
    INITIAL_SOUNDS,
    UNSPLIT,
    VALUE_HISTORY_PARTS,
    by_key,
    connect,
    not_restricted,
    positions,
    restricted_ref,
    restricted_sources,
    value_history_sql,
)

# Doc types that are debts or liens against the party (not deeds or mortgages they hold).
# (The schema's doc_type vocabulary: equity/schema/migrations/V0004__instruments.sql.)
DEBT_TYPES = (
    "JUDGMENT_LIEN", "ABSTRACT_OF_JUDGMENT", "EXECUTION", "LIS_PENDENS", "MECHANICS_LIEN",
    "STATUTORY_LIEN", "TAX_LIEN_STATE", "TAX_LIEN_FEDERAL", "COURT_ORDER",
)  # fmt: skip
OWING_ROLES = ("debtor", "borrower", "grantor", "defendant")  # who owes, on such a document
SIMILAR_MIN = 0.90
CASE_DIGITS = 4  # a search with fewer digits is not read as a court's case number, nor is 2020
# A federal docket number: office, year, kind and sequence, then the judge, the chapter or a
# defendant, which say nothing of which case it is ("49-64253-xyw", "49-34102-abc7",
# "1-49-40528-abd", "1:49-cv-01234-ABC-DEF"). Nothing else may follow: "94-1234 MAIN LLC" is a name.
_DOCKET = (r"^\s*(?:0?([0-9]{1,2})[:-])?([0-9]{2})(?:-|-?([A-Za-z]{2})-?)0*([0-9]{1,7})"
           r"(?:-[A-Za-z0-9]+)*-?\s*$")  # fmt: skip
# network(): parties in these roles are shown but not walked through (a creditor such as a
# county treasurer is on thousands of documents), nor names shared by more records than this.
HUB_ROLES = frozenset({"creditor", "lender", "plaintiff", "trustee", "assignee"})
MAX_SAME_NAME = 25
MAX_CANDIDATES = 20000  # name_keys per candidate branch that are scored
# A cut in a fixed order, so the same search gives the same answer every time; by hash, so it
# does not favor names early in the alphabet.
_CAPPED = f"GROUP BY name_key ORDER BY hash(name_key), name_key LIMIT {MAX_CANDIDATES}"
JOINT = 0.86  # one of several names in a record, less 0.01 for each word that is not asked for
COMPANY = 0.83  # a longer company name that begins with the words typed, less 0.01 for each other
MAX_JOINT = 9  # more other words than this is a list of people, not two owners
MAX_KEYS = 500  # best-scored name_keys whose parties are fetched
STRICT_ENOUGH = 50  # strict candidates that make the capped fallback unnecessary
SOUNDS_JW = 0.80  # sounds_like also needs the words to look alike (Soundex alone is loose)
ALIKE = 0.85  # Jaro-Winkler floor for a same-Soundex word to count as a form of a query word


@dataclass
class Hit:
    source_id: str
    party_id: str
    raw_name: str
    party_kind: str | None
    rule: str
    score: float
    state: str | None
    address: str | None = None
    parcels: int = 0
    parcel_value: float | None = None
    debts: int = 0
    debt_amount: float | None = None
    documents: int = 0
    cases: int = 0
    judgments: int = 0  # court judgments against this party, paid or not (_judgments_owed)
    judgment_amount: float | None = None  # their principal as entered; None: no amount stored
    businesses: int = 0  # business roles this party holds
    officers: int = 0  # for a business hit: officer, agent and member rows
    name_key: str = ""
    name_flag: str | None = None  # why this name cannot be a lead (search_index NAME_FLAGS)
    matcher: str | None = None  # the matcher's strongest link for this party: decision rule
    person_id: str | None = None  # the matcher's merged person (people.parquet)
    bankruptcy: bool = False  # the matcher flagged a bankruptcy case for this party
    gate: str | None = None  # equity.matching.gate: "eligible", or "blocked: <reasons>"
    deceased: bool = False  # equity.matching.deaths: the name is on a death list
    same_name: int = 0  # records found under this name key (JR and SR alike), with this one
    change: str | None = None  # what the rule changed in the name typed: "BILL -> WILLIAM";
    # for case_number, the party's role, the number as printed, the court and the case's ref

    @property
    def ref(self) -> str:
        return f"{self.source_id}:{self.party_id}"


@dataclass
class Entity:
    ref: str
    raw_name: str
    party_kind: str | None
    address: str | None
    parcels: list[dict[str, Any]] = field(default_factory=list)
    documents: list[dict[str, Any]] = field(default_factory=list)
    cases: list[dict[str, Any]] = field(default_factory=list)
    businesses: list[dict[str, Any]] = field(default_factory=list)
    same_name: list[dict[str, Any]] = field(default_factory=list)
    # Records naming this party, or a party of the same name (two or more name words), as the
    # one owed: lender, creditor, assignee, plaintiff. Same name elsewhere is a lead only.
    held_as_creditor: list[dict[str, Any]] = field(default_factory=list)
    name_flag: str | None = None
    matcher: dict[str, Any] = field(default_factory=dict)
    # Opportunity categories its records fall in, each with the rule (equity.opportunities).
    categories: list[dict[str, Any]] = field(default_factory=list)
    # Stored bankruptcy facts (equity.bankruptcy_facts) about this record, its cases or its
    # documents: earlier filings, days between filings, trustee, a holder or officer in
    # bankruptcy. Same-name links are leads, as the rule_id says.
    bankruptcy_facts: list[dict[str, Any]] = field(default_factory=list)
    # What the printed name states about a trust (trust_rows): its name, revocability, date.
    trust_facts: list[dict[str, Any]] = field(default_factory=list)
    # Stored docket events (equity.docket_events) of its cases: clock, enforcement (writs,
    # returns, garnishment outcomes), vacate and appeal entries, as the docket prints them.
    docket_events: list[dict[str, Any]] = field(default_factory=list)
    # Permits, rental registrations and short-term rental licences naming a party with this
    # name key (equity.parcel_context.same_name_listings): leads, never identity.
    listings_same_name: list[dict[str, Any]] = field(default_factory=list)
    # Organizations the IRS Exempt Organizations Business Master File lists (EXEMPT_ORG_SOURCES)
    # under this name key (two or more words): EIN, name and exemption status as the file
    # prints them (the index keeps no ruling date). A same-name lead that the obligor may be a
    # recognized tax-exempt organization, never identity; what that means for enforcement is
    # the buyer's call.
    exempt_org_same_name: list[dict[str, Any]] = field(default_factory=list)


def query_key(con: duckdb.DuckDBPyConnection, name: str) -> str:
    row = con.execute("SELECT name_key(?)", [name]).fetchone()
    return str(row[0]) if row and row[0] else ""


def _rows(con: duckdb.DuckDBPyConnection, sql: str,
          params: list[Any] | dict[str, Any]) -> list[dict[str, Any]]:  # fmt: skip
    cur = con.execute(sql, params)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def suppression_keys(folder: Path | None = None) -> frozenset[str] | None:
    """The name keys on the private suppression lists (equity.suppression: protected person,
    do not contact, deletion request), or None when no list folder exists (not checked)."""
    from equity import suppression

    sup = suppression.load(folder)
    return None if sup is None else suppression.listed_keys(sup)


def suppressed(name: str | None, keys: frozenset[str] | None) -> bool:
    """Whether a printed name is on a suppression list (name alone: over-suppression is the
    safe side, as in equity.suppression)."""
    from equity.suppression import name_keys

    return bool(keys) and bool(name_keys(name) & (keys or frozenset()))


def _has(con: duckdb.DuckDBPyConnection, table: str) -> bool:
    """Whether the index has this table (one built by an older version may lack it)."""
    row = con.execute("SELECT count(*) FROM duckdb_tables() WHERE table_name = ?", [table])
    return bool(row.fetchone()[0])  # type: ignore[index]


def value_summary(recs: list[dict[str, Any]], docs: list[dict[str, Any]],
                  lots: dict[tuple[str, str], int]) -> dict[str, Any]:  # fmt: skip
    """Every value the index holds for one parcel, each with its basis, source and year, as
    the source gives it: each source's latest appraisal and assessment, and the stated price
    of each deed that conveys this parcel alone (`lots`: parcels per deed). Per basis, the
    count, low, high, average and spread (high minus low) of those values. Bases are never
    mixed, and no value is adjusted, converted or indexed (the buyer's answers Q16)."""
    values: list[dict[str, Any]] = []
    for r in recs:
        for basis, col in (("appraised", "appraised_total"), ("assessed", "assessed_value")):
            if r.get(col) is not None:
                values.append({"basis": basis, "source_id": r["source_id"],
                               "year": r.get("tax_year"), "value": float(r[col])})  # fmt: skip
    for d in deed_prices("", docs, lots):
        values.append({"basis": "sale_price", "source_id": d["source_id"],
                       "year": d["year"], "value": d["value"], "recorded_on": d["dated"],
                       "ref": d["ref"]})  # fmt: skip
    by_basis: dict[str, dict[str, Any]] = {}
    for basis in ("appraised", "assessed", "sale_price"):
        got = [v["value"] for v in values if v["basis"] == basis]
        if got:
            by_basis[basis] = {
                "count": len(got), "low": min(got), "high": max(got),
                "average": round(sum(got) / len(got), 2), "spread": max(got) - min(got),
                "years": sorted({v["year"] for v in values
                                 if v["basis"] == basis and v["year"] is not None}),
            }  # fmt: skip
    return {"values": values, "by_basis": by_basis}


def value_history(con: duckdb.DuckDBPyConnection, uids: set[str]) -> list[dict[str, Any]]:
    """Every roll value, stated period sale price and value estimate the index holds for
    these parcels, one row per value with its basis, year and source field
    (search_index.VALUE_HISTORY_PARTS, the v_value_history view): newest year first. Tables an
    older index lacks are left out."""
    if not uids:
        return []
    have = {t for t, _sql in VALUE_HISTORY_PARTS if _has(con, t)}
    sql = (f"SELECT * FROM ({value_history_sql(have)}) WHERE parcel_uid IN {_in(uids)} "  # noqa: S608
           "ORDER BY year DESC NULLS LAST, basis, source_id, value")  # fmt: skip
    return [{**r, "ref": None} for r in _rows(con, sql, [])]  # a deed price's ref: deed_prices


def deed_prices(uid: str, docs: list[dict[str, Any]],
                lots: dict[tuple[str, str], int]) -> list[dict[str, Any]]:  # fmt: skip
    """The stated price of each deed that conveys this parcel alone (`lots`: parcels per deed),
    as value-history rows: basis sale_price, the recording year, the deed's ref."""
    out = []
    for d in docs:
        key = (d["source_id"], d["instrument_uid"])
        price = d.get("consideration")
        if d.get("doc_type") == "DEED" and price and price > 0 and lots.get(key) == 1:
            on = d.get("recorded_on")
            out.append({"parcel_uid": uid, "source_id": d["source_id"], "basis": "sale_price",
                        "value": float(price), "year": on.year if on else None,
                        "year_of": "sale_date", "dated": on, "provider": None,
                        "source_field": "instrument.consideration",
                        "ref": f"{key[0]}:{key[1]}"})  # fmt: skip
    return out


def latest_year(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Per basis, the values of its latest year across sources: the year, how many values and
    sources, the low, the high and the spread (high minus low). Bases are never mixed and no
    value is adjusted; a basis with no dated value is left out."""
    out: dict[str, dict[str, Any]] = {}
    for basis in sorted({r["basis"] for r in rows}):
        years = [r["year"] for r in rows if r["basis"] == basis and r["year"] is not None]
        if not years:
            continue
        year = max(years)
        got = [r for r in rows if r["basis"] == basis and r["year"] == year]
        vals = [float(r["value"]) for r in got]
        out[basis] = {"year": year, "count": len(vals),
                      "sources": sorted({r["source_id"] for r in got}),
                      "low": min(vals), "high": max(vals),
                      "spread": max(vals) - min(vals)}  # fmt: skip
    return out


def trust_rows(raw: str | None) -> list[dict[str, Any]]:
    """The trust facts a printed name states (equity.matching.names.trust_facts: trust_name,
    trust_revocability, trust_date), each with the field it was read from. Empty when the
    name prints none."""
    return [{**f, "source_field": "party.raw_name"} for f in trust_facts(raw)]


def _doc_table(con: duckdb.DuckDBPyConnection) -> str:
    """The parties-by-document table: doc_parties (sorted by instrument_uid) when the index
    has it, else instrument_parties (sorted by party: a lookup by document scans it)."""
    return "doc_parties" if _has(con, "doc_parties") else "instrument_parties"


def _named(con: duckdb.DuckDBPyConnection, pairs: Iterable[tuple[str, str]],
           cols: str = "*") -> list[dict[str, Any]]:  # fmt: skip
    """names rows for these (source_id, party_id) pairs: from party_names (sorted by party,
    the parties leads and judgments refer to) first, the rest from names (by_key)."""
    want = {(str(s), str(p)) for s, p in pairs}
    rows: list[dict[str, Any]] = []
    if want and _has(con, "party_names"):
        sql = f"SELECT {cols} FROM party_names WHERE party_id IN {_in(p for _s, p in want)}"  # noqa: S608
        rows = [r for r in _rows(con, sql, []) if (r["source_id"], r["party_id"]) in want]
    missing = want - {(r["source_id"], r["party_id"]) for r in rows}
    if missing:
        at = by_key(con, "names", "party_id", (p for _s, p in missing))
        sql = f"SELECT {cols} FROM names WHERE {at}"  # noqa: S608
        rows += [r for r in _rows(con, sql, []) if (r["source_id"], r["party_id"]) in missing]
    return rows


def lots_of(con: duckdb.DuckDBPyConnection, docs: Iterable[tuple[str, str]]
            ) -> dict[tuple[str, str], list[str]]:  # fmt: skip
    """The parcel_uids each document (source_id, instrument_uid) is recorded against, in
    stored order, a parcel twice when the source lists it twice (by_key)."""
    want = {(str(s), str(u)) for s, u in docs}
    out: dict[tuple[str, str], list[str]] = defaultdict(list)
    if want:
        at = by_key(con, "instrument_parcels", "instrument_uid", (u for _s, u in want))
        sql = ("SELECT source_id, instrument_uid, parcel_uid FROM instrument_parcels "  # noqa: S608
               f"WHERE {at} ORDER BY rowid")  # fmt: skip
        for src, uid, parcel in con.execute(sql).fetchall():
            if (src, uid) in want:
                out[(src, uid)].append(parcel)
    return out


def _in(values: Iterable[str]) -> str:
    """A literal SQL list. Literal lists (not joins) let DuckDB prune row groups by their
    min/max on the sorted catalog tables, so a lookup reads a few blocks, not the table."""
    vals = sorted({v for v in values if v is not None})
    if not vals:
        return "(NULL)"
    return "(" + ", ".join("'" + v.replace("'", "''") + "'" for v in vals) + ")"


RULES_SQL = f"""
WITH k AS (SELECT DISTINCT unnest($keys::VARCHAR[]) AS name_key),
w AS (SELECT name_key, string_split(name_key, ' ') AS w FROM k WHERE name_key <> ''),
scored AS (
    SELECT *,
      -- each query word against its closest name word, averaged
      list_avg(list_transform($words::VARCHAR[], lambda q: list_max(list_transform(w,
          lambda x: jaro_winkler_similarity(q, x))))) AS sim,
      list_transform(w, lambda x: sound_key(x)) AS ws
    FROM w
), ruled AS (
    SELECT *, CASE
      WHEN name_key = $key THEN 'exact'
      WHEN list_contains($alts::VARCHAR[], name_key) THEN 'nickname'
      WHEN list_has_all(w, $words::VARCHAR[]) AND len(w) - $n BETWEEN 1 AND 2 THEN 'all_words'
      -- same word count, every query word but one is in the name, and that one is one edit
      -- (a letter dropped, added, changed or two swapped) from a name word; 4+ letters
      WHEN len(w) = $n
           AND len(list_filter($words::VARCHAR[], lambda q: NOT list_contains(w, q))) = 1
           AND len(list_filter($words::VARCHAR[], lambda q: NOT list_contains(w, q)
             AND length(q) >= 4 AND len(list_filter(w, lambda x: length(x) >= 4
               AND NOT list_contains($words::VARCHAR[], x)
               AND damerau_levenshtein(q, x) = 1)) > 0)) = 1 THEN 'typo'
      -- every query word but one is in the name; that one is an initial of a name word (or
      -- the name has its initial); word counts within 1; no full name word unexplained
      WHEN len(list_filter($words::VARCHAR[], lambda q: list_contains(w, q))) = $n - 1
           AND len(list_filter($words::VARCHAR[], lambda q: NOT list_contains(w, q)
             AND ((length(q) = 1 AND len(list_filter(w, lambda x: x[1] = q)) > 0)
               OR len(list_filter(w, lambda x: length(x) = 1 AND q[1] = x
                                          AND NOT list_contains($words::VARCHAR[], x))) > 0))) = 1
           AND len(list_filter(w, lambda x: length(x) >= 2
               AND NOT list_contains($words::VARCHAR[], x)
               AND NOT list_contains($words::VARCHAR[], x[1]))) = 0
           AND abs(len(w) - $n) <= 1 THEN 'initial'
      -- every query word is in the name or sounds like a name word (Soundex, 3+ letters)
      WHEN len(list_filter(range(1, $n + 1), lambda j: list_contains(w, $words[j])
             OR (length($words[j]) >= 3 AND len(list_filter(range(1, len(w) + 1),
               lambda i: ws[i] = $sounds[j]
                 AND jaro_winkler_similarity(phon_initial($words[j]), phon_initial(w[i]))
                     >= {SOUNDS_JW})) > 0))) = $n
           AND abs(len(w) - $n) <= 1 THEN 'sounds_like'
      WHEN sim >= {SIMILAR_MIN} AND abs(len(w) - $n) <= 1 THEN 'similar'
    END AS rule
    FROM scored
)
SELECT name_key, rule,
       -- how close, to order names of one score: a name that matched by sound, by sound
       CASE rule WHEN 'sounds_like' THEN list_avg(list_transform($words::VARCHAR[], lambda q:
           list_max(list_transform(w, lambda x: jaro_winkler_similarity(
               phon_initial(q), phon_initial(x)))))) ELSE sim END AS near,
       CASE rule WHEN 'exact' THEN 1.0
                 WHEN 'all_words' THEN 1.0 - 0.05 * (len(w) - $n)
                 WHEN 'nickname' THEN 0.9
                 WHEN 'typo' THEN 0.88
                 WHEN 'initial' THEN 0.85
                 WHEN 'sounds_like' THEN 0.82 - 0.03 * greatest(len(w) - $n, 0)
                 ELSE round(0.8 * sim, 4) END AS score
FROM ruled WHERE rule IS NOT NULL
ORDER BY score DESC, near DESC, name_key
LIMIT {MAX_KEYS}
"""  # noqa: S608


def rank(con: duckdb.DuckDBPyConnection, key: str, keys: list[str]) -> list[tuple[Any, ...]]:
    """Score candidate name_keys against the query's key: (name_key, rule, sim, score), best
    first, at most MAX_KEYS."""
    words = key.split(" ")
    return con.execute(RULES_SQL, {"keys": keys, "words": words, "key": key, "n": len(words),
                                   "sounds": _sounds_of(con, words),
                                   "alts": nickname_keys(con, key)}).fetchall()  # fmt: skip


def phon_initial(word: str) -> str:
    """A word's first letters as they sound (search_index.INITIAL_SOUNDS; the SQL macro
    phon_initial applies the same rules)."""
    for spelling, sound in INITIAL_SOUNDS:
        if word.startswith(spelling):
            return sound + word[len(spelling) :]
    if len(word) >= 2 and word[0] == "C" and word[1] not in "EIYH":
        return "K" + word[1:]
    return word


def spellings(word: str) -> set[str]:
    """Every spelling of the word's first letters that sounds the same (PHLOYD -> FLOYD,
    PHLOYD; KRISTINE -> CHRISTINE, KRISTINE), so a candidate lookup keyed on the stored
    Soundex code (which keeps the first letter) reaches them all."""
    p = phon_initial(word)
    out = {word, p}
    for spelling, sound in INITIAL_SOUNDS:
        if p.startswith(sound):
            out.add(spelling + p[len(sound) :])
    if len(p) >= 2 and p[0] == "K" and p[1] not in "EIYH":
        out.add("C" + p[1:])
    return {w for w in out if phon_initial(w) == p}


def _sounds_of(con: duckdb.DuckDBPyConnection, words: list[str]) -> list[str]:
    """Each word's sound key (Soundex after the first-letter sound rules), in order."""
    rows = con.execute("SELECT list_transform(?::VARCHAR[], lambda x: sound_key(x))", [words])
    got = rows.fetchone()
    return [str(x) for x in got[0]] if got else []


def nickname_keys(con: duckdb.DuckDBPyConnection, key: str, limit: int = 24) -> list[str]:
    """The query's name_key with one word swapped for an equivalent given name (BOB <->
    ROBERT, BILL <-> WILLIAM; equity/data/nicknames.csv), at most `limit` keys."""
    words = key.split(" ")
    alts = con.execute(
        f"SELECT word, alt FROM nicknames WHERE word IN {_in(words)} ORDER BY word, alt"  # noqa: S608
    ).fetchall()
    out: list[str] = []
    for w, alt in alts:
        swapped = sorted({*(x for x in words if x != w), str(alt)})
        k = " ".join(swapped)
        if k != key and k not in out:
            out.append(k)
    return out[:limit]


def word_forms(con: duckdb.DuckDBPyConnection, words: list[str]) -> dict[str, set[str]]:
    """Each query word's accepted forms: itself, its equivalent given names, and indexed words
    with the same Soundex code and Jaro-Winkler similarity >= 0.85 (3+ letters)."""
    forms: dict[str, set[str]] = {w: {w} for w in words}
    for w, alt in con.execute(
        f"SELECT word, alt FROM nicknames WHERE word IN {_in(words)}"  # noqa: S608
    ).fetchall():
        forms[str(w)].add(str(alt))
    for w in words:
        forms[w] |= set(ns.SHORTENED.get(w, ()))
    long_words = [w for w in words if len(w) >= 3 and w.isalpha()]
    if long_words:
        for w, alike in con.execute(f"""
            SELECT q.w, s.word FROM (SELECT unnest(?::VARCHAR[]) AS w) q
            JOIN word_sounds s ON sound_key(s.word) = sound_key(q.w)
            WHERE s.sound IN {_in(_sounds(con, long_words))}
              AND jaro_winkler_similarity(phon_initial(q.w), phon_initial(s.word)) >= {ALIKE}
        """, [long_words]).fetchall():  # noqa: S608  # fmt: skip
            forms[str(w)].add(str(alike))
    edit_words = [w for w in long_words if len(w) >= 4]
    if edit_words:
        dels = {w: {w, *(w[:i] + w[i + 1 :] for i in range(len(w)))} for w in edit_words}
        found = con.execute(
            f"SELECT DISTINCT word FROM word_edits WHERE del IN {_in(set().union(*dels.values()))}"  # noqa: S608
        ).fetchall()
        for (word,) in found:
            for w in edit_words:
                if _one_edit(w, str(word)):
                    forms[w].add(str(word))
    return forms


def _one_edit(a: str, b: str) -> bool:
    """True when b is a with one letter dropped, added, changed, or two neighbours swapped."""
    if a == b or abs(len(a) - len(b)) > 1:
        return a == b
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        if len(diff) == 1:
            return True
        i, j = [*diff, 0, 0][:2]
        return len(diff) == 2 and j == i + 1 and a[i] == b[j] and a[j] == b[i]
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    return any(long_[:i] + long_[i + 1 :] == short for i in range(len(long_)))


def _sounds(con: duckdb.DuckDBPyConnection, words: list[str]) -> list[str]:
    """The stored Soundex codes to look up for these words: those of every spelling that
    sounds like them (spellings)."""
    every = sorted({s for w in words for s in spellings(w)})
    rows = con.execute("SELECT DISTINCT soundex(w) FROM unnest(?::VARCHAR[]) t(w)", [every])
    return [str(r[0]) for r in rows.fetchall()]


def strict_keys(con: duckdb.DuckDBPyConnection, key: str,
                also: dict[str, set[str]] | None = None) -> set[str]:  # fmt: skip
    """Every name_key holding all the query's full words (2+ letters) in some accepted form
    (word_forms, and `also`: further words that stand for a query word). Not capped, so a
    common word cannot crowd the right name out."""
    words = [w for w in key.split(" ") if len(w) >= 2]
    if len(words) < 2:
        return set()
    forms = word_forms(con, words)
    for w in words:
        forms[w] |= (also or {}).get(w, set())
    pairs = sorted({(f, w) for w, fs in forms.items() for f in fs})
    values = ", ".join(f"('{f}', '{w}')" for f, w in pairs if "'" not in f + w)
    rows = con.execute(f"""
        SELECT nw.name_key FROM name_words nw
        JOIN (VALUES {values}) f(form, q) ON f.form = nw.word
        WHERE nw.word IN {_in(f for f, _ in pairs)}
        GROUP BY nw.name_key HAVING count(DISTINCT f.q) = {len(words)}
    """).fetchall()  # noqa: S608  # fmt: skip
    return {str(r[0]) for r in rows}


# The candidate names that hold every word of one reading of the query, each as it is, as a
# word it is cut short to or stands for, or as an equivalent given name; an initial typed may
# stand for a name no other typed word stands for. One reading at a time; $short and $nick hold
# each word's other forms, $taken all of them.
READINGS_SQL = f"""
WITH k AS (SELECT DISTINCT unnest($keys::VARCHAR[]) AS name_key),
w AS (SELECT name_key, string_split(name_key, ' ') AS w FROM k WHERE name_key <> ''),
m AS (
    SELECT name_key, len(w) - $n AS extra, list_transform(range(1, $n + 1), lambda j: CASE
        WHEN list_contains(w, $words[j]) THEN 0
        WHEN list_has_any(w, $short[j]::VARCHAR[]) THEN 1
        WHEN list_has_any(w, $nick[j]::VARCHAR[]) THEN 2
        WHEN list_contains($initials::VARCHAR[], $words[j]) AND len(list_filter(w, lambda x:
            x[1] = $words[j] AND NOT list_contains($taken::VARCHAR[], x))) > 0 THEN 3
        ELSE 9 END) AS how
    FROM w WHERE len(w) - $n BETWEEN 0 AND 2
)
SELECT name_key, extra, how FROM m
WHERE list_max(how) < 9 AND ($changed OR list_has_any(how, [1, 2]))
ORDER BY len(list_filter(how, lambda h: h > 0)), extra, name_key LIMIT {MAX_KEYS}
"""  # noqa: S608


@dataclass
class Match:
    """How a name_key answers the query: the rule, its score, and what it changed."""

    rule: str
    score: float
    sim: float = 0.0
    change: str | None = None
    accented: bool = False  # holds only for a record printed with accents
    form: str | None = None  # holds only for a record printed with this legal form
    begins: frozenset[str] = frozenset()  # holds only for a company whose name begins with these
    joint: frozenset[str] = frozenset()  # holds only when one of the record's names has these


def _spelled(con: duckdb.DuckDBPyConnection, name: str, key: str, reads: list[ns.Reading],
             base: list[str]) -> dict[str, list[Match]]:  # fmt: skip
    """name_keys that are the query's name written another way (equity.name_spellings), each with
    every rule that may hold. `base`: the candidates (candidate_keys)."""
    out: dict[str, list[Match]] = defaultdict(list)

    def add(k: str, m: Match) -> None:
        if k != key:
            out[k].append(m)

    if not reads:
        return out
    toks = list(reads[0].words)
    words = sorted({w for r in reads for w in r.words})
    nick: dict[str, list[str]] = defaultdict(list)
    for w, alt in con.execute(
        f"SELECT word, alt FROM nicknames WHERE word IN {_in(words)} ORDER BY ALL"  # noqa: S608
    ).fetchall():
        nick[str(w)].append(str(alt))
    initials_typed = sorted(ns.lone_letters(name))
    core, form = ns.form_of(frozenset(toks))
    keys = {*base, *(r.key for r in reads)}
    if form:
        keys |= ns.with_forms(core)
    pool = sorted(keys)
    for r in reads:
        ws = list(r.words)
        short, nicks = [list(ns.SHORTENED.get(w, ())) for w in ws], [nick.get(w, []) for w in ws]
        taken = sorted({*ws, *(x for alts in short + nicks for x in alts)})
        rows = con.execute(READINGS_SQL, {
            "keys": pool, "words": ws, "n": len(ws), "changed": bool(r.rule),
            "initials": initials_typed, "taken": taken,
            "short": short, "nick": nicks}).fetchall()  # fmt: skip
        for k, extra, how in rows:
            kinds = [r.rule] if r.rule else []
            said = [r.change] if r.change else []
            has, initials = set(str(k).split(" ")), 0
            for w, h in zip(ws, how, strict=True):
                if h in (1, 2):
                    alts = ns.SHORTENED[w] if h == 1 else nick[w]
                    kinds.append(ns.SHORT if h == 1 else ns.NICK)
                    said.append(f"{w} -> {next(a for a in alts if a in has)}")
                elif h == 3:
                    initials += 1
                    said.append(
                        f"{w} -> {next(x for x in sorted(has) if x[0] == w and x not in taken)}"
                    )
            rule = min(kinds, key=lambda x: ns.SCORES[x])
            score = (ns.SCORES[rule] - ns.EXTRA_CHANGE * (len(kinds) - 1)
                     - ns.EXTRA_WORD * (extra + initials))  # fmt: skip
            add(str(k), Match(rule, round(score, 2), change=", ".join(said)))
    if form:
        for k in pool:
            has = set(k.split(" "))
            if not core <= has or len(has) > len(core) + 4:
                continue
            left, other = ns.form_of(frozenset(has), letters=True)
            if left != core:
                continue
            # a name_key drops CO, so a key with no form may be of a record printed with one
            if other == form or (form, other) == ("CO", ""):
                add(k, Match(ns.FORM, ns.SCORES[ns.FORM],
                             change=f"{form} in other words", form=form))  # fmt: skip
            if other != form:
                said1 = f"{form} -> {other or 'no legal form'}"
                add(k, Match(ns.OTHER_FORM, ns.SCORES[ns.OTHER_FORM],
                             change=said1, form=other))  # fmt: skip
    surname_first = re.match(r"\s*[^\s,]+\s*,", name) is not None
    for k, said1 in ns.fewer(toks, surname_first).items():
        add(k, Match(ns.FEWER, ns.SCORES[ns.FEWER], change=said1))
    if reads[0].rule != ns.ACCENT:
        for k, said1 in ns.accented(toks).items():
            add(k, Match(ns.ACCENT, ns.SCORES[ns.ACCENT], change=said1,
                         accented=True))  # fmt: skip
    return out


def _printed(m: Match, raw: str, kind: str | None = None) -> bool:
    """Whether the record as printed bears the match out: an accented reading needs an accent
    (JOSE as JOS is Joseph otherwise), and a legal form must be printed as one (JOHN C L SMITH
    is no JOHN SMITH LLC). The names of a joint record are people's, not a company's."""
    if m.accented:
        return any(ord(c) > 127 for c in raw)
    if m.form == "CO":
        return bool({"CO", "COMPANY"} & set(ns.tokens(ns.fold(raw), frozenset())))
    if m.form is not None:
        toks = ns.tokens(ns.undot(ns.fold(raw)), frozenset(STOP))
        return ns.form_of(frozenset(toks))[1] == m.form
    if m.begins:
        toks = ns.tokens(raw, frozenset(STOP))[: len(m.begins)]
        return _is_org(raw, kind) and m.begins == frozenset(toks)
    if m.joint:
        return kind not in ("org", "business") and any(
            m.joint <= p and len(p) - len(m.joint) <= 2 for p in _people(raw)
        )
    return True


_AND = re.compile(r"\s*(?:[&;/+]|\bAND\b)\s*")


def _people(raw: str) -> list[set[str]]:
    """The words of each name in a record of several ("SMITH JOHN R & MARY ELLEN"): as printed,
    and, for a name of fewer words, with the surname at the start or the end of the record."""
    parts = [ns.tokens(p, frozenset(STOP)) for p in _AND.split(ns.fold(raw))]
    parts = [p for p in parts if p]
    if len(parts) < 2:
        return []
    ends = (parts[0][0], parts[-1][-1])
    return [{*p, *more} for p in parts for more in ((), ends[:1], ends[1:])]


def _joint(con: duckdb.DuckDBPyConnection, key: str, keys: list[str]) -> list[tuple[str, int]]:
    """Candidates that hold every word typed and three or more others, which may be a second
    person's or the rest of a company's name (fewest first), and how many others."""
    words = key.split(" ")
    return [(str(k), int(n)) for k, n in con.execute(f"""
        SELECT name_key, len(string_split(name_key, ' ')) - $n AS extra
        FROM (SELECT DISTINCT unnest($keys::VARCHAR[]) AS name_key)
        WHERE list_has_all(string_split(name_key, ' '), $words::VARCHAR[])
          AND extra BETWEEN 3 AND {MAX_JOINT} ORDER BY extra, name_key LIMIT {MAX_KEYS}
    """, {"keys": keys, "words": words, "n": len(words)}).fetchall()]  # noqa: S608  # fmt: skip


def matches(con: duckdb.DuckDBPyConnection, name: str, key: str) -> dict[str, list[Match]]:
    """Every name_key that answers the query, with its rules, best first: the name as typed
    (RULES_SQL) and written another way (_spelled). A record goes by the first one that it, as
    printed, bears out (best): a rule that fails must not hide one that holds."""
    reads = ns.readings(name, key, frozenset(STOP))
    keys = candidate_keys(con, key, reads)
    out = {str(k): [Match(str(r), float(sc), float(sim or 0))]
           for k, r, sim, sc in rank(con, key, keys)}  # fmt: skip
    for k, ms in _spelled(con, name, key, reads, keys).items():
        typed = out.setdefault(k, [])
        for m in ms:
            m.sim = typed[0].sim if typed else 0.0
        typed += ms
    words = frozenset(key.split(" "))
    for k, extra in _joint(con, key, keys):
        if k not in out:
            longer = "a longer company name that begins so"
            out[k] = [Match("company_begins", round(COMPANY - 0.01 * extra, 2),
                            change=longer, begins=words)]  # fmt: skip
            if sum(len(w) >= 2 for w in words) >= 2:
                one = "one of the names in the record"
                out[k].append(Match("joint_name", round(JOINT - 0.01 * extra, 2),
                                    change=one, joint=words))  # fmt: skip
    return {k: sorted(ms, key=lambda m: -m.score) for k, ms in out.items()}


def best(ms: list[Match], raw: str, kind: str | None = None) -> Match | None:
    """The best of a name_key's rules that a record printed `raw` bears out."""
    return next((m for m in ms if _printed(m, raw, kind)), None)


def _lookup(key: str, reads: list[ns.Reading]) -> tuple[str, dict[str, set[str]]]:
    """The words one lookup (strict_keys) asks for so that it finds every reading's names: the
    name read without accents, dots and its legal form (which any form then answers), and for
    each word the joined or split words that stand for it."""
    if not reads:
        return key, {}
    toks = set(reads[0].words)
    core, form = ns.form_of(frozenset(toks))
    also: dict[str, set[str]] = defaultdict(set)
    for r in reads[1:]:
        new = max(set(r.words) - toks, key=len, default="")
        for w in toks - set(r.words):
            also[w].add(new)
    whole = sum(len(w) >= 2 for w in core) >= 2
    return " ".join(sorted(core if form and whole else toks)), also


def candidate_keys(con: duckdb.DuckDBPyConnection, key: str,
                   reads: list[ns.Reading] | None = None) -> list[str]:  # fmt: skip
    """name_keys worth scoring: the exact key and its nickname variants, every name holding all
    the query's words in some form (strict_keys), and, only when that finds few, names holding
    one of the query's two rarest words or a word that sounds like one of its two longest words
    (capped: a typo that changes a word's sound)."""
    words_asked, also = _lookup(key, reads or [])
    strict = strict_keys(con, words_asked, also)
    if words_asked != key:  # a record may be printed just as typed: with the accent, the dots
        strict |= strict_keys(con, key)
    if len(strict) >= STRICT_ENOUGH:
        return sorted({key} | strict | set(nickname_keys(con, key)))
    words = key.split(" ")
    counts = con.execute(
        f"SELECT word, count(*) FROM name_words WHERE word IN {_in(words)} GROUP BY word"  # noqa: S608
    ).fetchall()
    present = {str(w): int(n) for w, n in counts}
    rare = sorted(present, key=lambda w: (present[w], -len(w), w))[:2]
    out = {key}
    for word in rare:
        out |= {str(r[0]) for r in con.execute(
            f"SELECT name_key FROM name_words WHERE word = ? {_CAPPED}",  # noqa: S608
            [word]).fetchall()}  # fmt: skip
    long_words = sorted((w for w in words if len(w) >= 3 and w.isalpha()),
                        key=lambda w: (-len(w), w))[:2]  # fmt: skip
    if long_words:
        sounds = _sounds(con, long_words)
        alike = [str(r[0]) for r in con.execute(
            f"SELECT word FROM word_sounds WHERE sound IN {_in(sounds)} "  # noqa: S608
            "ORDER BY hash(word), word LIMIT 2000"
        ).fetchall()]  # fmt: skip
        if alike:
            out |= {str(r[0]) for r in con.execute(
                f"SELECT name_key FROM name_words WHERE word IN {_in(alike)} "  # noqa: S608
                f"{_CAPPED}").fetchall()}  # fmt: skip
    return sorted(out | strict | set(nickname_keys(con, key)))


def search(
    con: duckdb.DuckDBPyConnection,
    name: str,
    state: str | None = None,
    kind: str | None = None,
    limit: int = 25,
) -> list[Hit]:
    """Name search over parties and registered businesses, scored by rule (module doc). A court's
    case number finds the people in that case, and nobody else."""
    return _by_case_number(con, name, state, kind, limit) or _by_name(
        con, name, state, kind, limit)  # fmt: skip


def _by_case_number(con: duckdb.DuckDBPyConnection, typed: str, state: str | None,
                    kind: str | None, limit: int) -> list[Hit]:  # fmt: skip
    """The parties of the cases whose number is the one typed, punctuation and case aside, who
    owes first. A federal number is compared by its year, sequence and, where both give them,
    office and kind (_DOCKET); the FJC's list prints 1:49-cv-01234 as 4901234. Courts share
    numbers, so each hit names its court and its case's ref."""
    number = re.sub(r"[^0-9A-Z]", "", typed.upper())
    digits = sum(ch.isdigit() for ch in number)
    if (digits < CASE_DIGITS or (digits == CASE_DIGITS and typed.strip().isdigit())
            or kind == "business" or not _has(con, "cases")):  # fmt: skip
        return []
    spaced = re.fullmatch(r"[\d:\s-]+(?:[A-Za-z]{2}[\d\s-]+)?", typed)  # 1:49 cv 01234
    m = re.match(_DOCKET, re.sub(r"\s+", "-", typed.strip()) if spaced else typed)
    inside = _in_cases(con, number, m)
    if not inside and re.fullmatch(r"\d{7}", typed.strip()):  # 4934102 for 49-34102
        inside = _in_cases(con, number, re.match(_DOCKET, f"{number[:2]}-{number[2:]}"))
    if not inside:
        return []
    of_kind = ("AND coalesce(n.party_kind, 'unknown') IN ($kind, 'unknown')" if kind == "person"
               else "AND n.party_kind = $kind" if kind else "")  # fmt: skip
    asked = {"state": state.upper()} if state else {}
    # the names by position: a join would read them all
    who = {(r["source_id"], r["party_id"]): r for r in _rows(con, f"""
        SELECT n.source_id, n.party_id, n.raw_name, n.party_kind, n.address_id, n.name_key,
               s.state, n.name_flag
        FROM names n JOIN sources s USING (source_id)
        WHERE {by_key(con, "names", "party_id", {r["party_id"] for r in inside}, "n")}
          {"AND s.state = $state" if state else ""} {of_kind}
    """, asked | ({"kind": kind} if kind else {}))}  # noqa: S608  # fmt: skip
    rows = [r | who[at] for r in inside if (at := (r["source_id"], r["party_id"])) in who]
    hits: dict[str, Hit] = {}
    for r in rows:
        said = (f"{r['role'] or 'party'} in case {r['case_number']}, court "
                f"{r['court_id'] or 'not given'}, {r['source_id']}:{r['case_uid']}")  # fmt: skip
        h = Hit(r["source_id"], r["party_id"], r["raw_name"], r["party_kind"], "case_number",
                1.0, r["state"], name_key=r["name_key"], name_flag=r["name_flag"],
                change=said)  # fmt: skip
        hits.setdefault(h.ref, h)
    top = list(hits.values())[:limit]
    _annotate(con, top, {(r["source_id"], r["party_id"]): r["address_id"] for r in rows})
    return top


def _in_cases(con: duckdb.DuckDBPyConnection, number: str, docket: re.Match[str] | None
              ) -> list[dict[str, Any]]:  # fmt: skip
    """The case_parties rows of the cases with this number, or with this federal docket."""
    params, federal = {"number": number}, ""
    if docket:
        office, yr, code, seq = (x or "" for x in docket.groups())
        params |= {"office": office, "yr": yr, "code": code.lower(), "seq": seq}
        federal = """ OR (starts_with(source_id, 'us.') AND d.yr = $yr AND d.seq = $seq
                          AND (d.office = '' OR $office IN ('', d.office))
                          AND (d.code = '' OR $code IN ('', lower(d.code))))"""
    return _rows(con, f"""
        WITH c AS (
            SELECT source_id, case_uid, case_number, court_id, CASE
                WHEN NOT starts_with(source_id, 'us.') THEN NULL
                WHEN regexp_full_match(case_number, '[0-9]{{7}}')
                THEN {{office: '', yr: case_number[:2], seq: ltrim(case_number[3:], '0'),
                       code: if(starts_with(source_id, 'us.fjc.'), 'cv', '')}}
                ELSE regexp_extract(case_number, '{_DOCKET}', ['office', 'yr', 'code', 'seq'])
                END AS d
            FROM cases WHERE case_number IS NOT NULL {not_restricted("source_id")}
        ), k AS (
            SELECT source_id, case_uid, case_number, court_id FROM c
            WHERE upper(regexp_replace(case_number, '[^0-9A-Za-z]', '', 'g')) = $number {federal})
        SELECT k.*, cp.party_id, cp.role FROM k JOIN case_parties cp USING (source_id, case_uid)
        ORDER BY coalesce(cp.role, '') NOT IN {_in(OWING_ROLES)}, k.source_id, k.case_uid
    """, params)  # noqa: S608  # fmt: skip


ORG_SHARE = 3  # records of one organization that keep their place while other names wait
# Rules that find every word typed in the name: only these names are worth a place that another
# record of an exact match would take.
WHOLE = frozenset({"exact", "all_words", "company_begins", "accent", "joined_word",
                   "company_form", "abbreviation"})  # fmt: skip


def _is_org(raw: str, kind: str | None) -> bool:
    if kind in ("org", "business", "person"):
        return kind != "person"
    # Most sources do not say. A legal form or two business words: JOHN CHURCH is a person.
    words = set(orgs.clean(raw).split())
    return orgs.classify(raw).org_form is not None or len(words & BUSINESS_WORDS) > 1


def _share(rows: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """The first `limit` rows, where an organization's records past ORG_SHARE make room for other
    names that have every word typed: a court prints a bank once per case, and 25 copies of it
    hid every other company the words fit. Nobody else loses a place: two records of one
    person's name can be two people. The order of the rows does not change."""
    seen: Counter[str] = Counter()
    held: list[bool] = []
    for r in rows:
        seen[r["name_key"]] += 1
        held.append(seen[r["name_key"]] > ORG_SHARE and _is_org(r["raw_name"], r["party_kind"]))
    waiting = [i for i in range(limit, len(rows)) if not held[i]
               and rows[i]["match"].rule in WHOLE]  # fmt: skip
    give = [i for i in range(min(limit, len(rows))) if held[i]][::-1][: len(waiting)]
    keep = set(range(min(limit, len(rows)))) - set(give) | set(waiting[: len(give)])
    return [rows[i] for i in sorted(keep)]


def _by_name(con: duckdb.DuckDBPyConnection, name: str, state: str | None, kind: str | None,
             limit: int) -> list[Hit]:  # fmt: skip
    key = query_key(con, name)
    if not key:
        return []
    rule = matches(con, name, key)
    if not rule:
        return []
    cond = ""
    params: list[Any] = []
    if state:
        cond += " AND s.state = ?"
        params.append(state.upper())
    # Records sort by score first, so fetch whole score tiers, best first, and stop once the
    # limit is filled: a common name's 500 scored keys can hold thousands of records. Each
    # fetch waits for twice as many keys as the last (1, 2, 4, ...), so a page of rare names
    # takes a handful of queries, not one per score.
    found: list[dict[str, Any]] = []
    tier: list[str] = []
    batch = 1
    scores = sorted({m.score for ms in rule.values() for m in ms}, reverse=True)
    asked: set[float] = set()
    for i, score in enumerate(scores):
        asked.add(score)
        tier += [k for k, ms in rule.items() if any(m.score == score for m in ms)]
        if len(tier) < batch and i < len(scores) - 1:
            continue
        for r in _records(con, sorted(set(tier)), cond, params, kind):
            m = best(rule[r["name_key"]], r["raw_name"], r["party_kind"])
            if m is not None and m.score in asked:  # else it was found, or comes, at its own score
                found.append({**r, "match": m})
        tier, batch, asked = [], batch * 2, set()
        if len(found) >= limit:
            named = Counter(r["name_key"] for r in found
                            if _is_org(r["raw_name"], r["party_kind"]))  # fmt: skip
            held = sum(max(0, n - ORG_SHARE) for n in named.values())
            left = any(m.score < score and m.rule in WHOLE for ms in rule.values() for m in ms)
            if len(found) - held >= limit or not left:
                break
    rows = sorted(
        found,
        key=lambda r: (
            -r["match"].score,
            r["name_flag"] is not None,  # flagged names after clean ones
            -r["match"].sim,
            r["raw_name"],
            r["source_id"],
            r["party_id"],
        ),
    )
    same = Counter(k for k, _s, _p in {(r["name_key"], r["source_id"], r["party_id"])
                                       for r in rows})  # fmt: skip
    rows = _share(rows, limit)
    hits = [
        Hit(
            r["source_id"],
            r["party_id"],
            r["raw_name"],
            r["party_kind"],
            r["match"].rule,
            r["match"].score,
            r["state"],
            name_key=r["name_key"],
            name_flag=r["name_flag"],
            change=r["match"].change,
            same_name=same[r["name_key"]],
        )
        for r in rows
    ]
    _annotate(con, hits, {(r["source_id"], r["party_id"]): r["address_id"] for r in rows})
    return hits


def _records(
    con: duckdb.DuckDBPyConnection,
    keys: list[str],
    cond: str,
    params: list[Any],
    kind: str | None,
) -> list[dict[str, Any]]:
    """Parties and registered businesses under these name_keys. Most sources do not say what
    a party is (`unknown`), so asking for people leaves out only what is known to be another
    kind; each hit still shows its own kind."""
    of_kind = ("coalesce(n.party_kind, 'unknown') IN (?, 'unknown')" if kind == "person"
                else "n.party_kind = ?")  # fmt: skip
    parties = [] if kind == "business" else _rows(con, f"""
        SELECT n.source_id, n.party_id, n.raw_name, n.party_kind, n.address_id, n.name_key,
               s.state, n.name_flag
        FROM names n JOIN sources s USING (source_id)
        WHERE n.name_key IN {_in(keys)} {cond} {"AND " + of_kind if kind else ""}
          {not_restricted("n.source_id")}
    """, params + ([kind] if kind else []))  # noqa: S608  # fmt: skip
    firms = [] if kind not in (None, "org", "business") else _rows(con, f"""
        SELECT b.source_id, 'business:' || b.sos_id AS party_id, b.name AS raw_name,
               'business' AS party_kind, NULL AS address_id, b.name_key, s.state,
               name_flag(b.name) AS name_flag
        FROM businesses b JOIN sources s USING (source_id)
        WHERE b.name_key IN {_in(keys)} {cond}
    """, params)  # noqa: S608  # fmt: skip
    return parties + firms


def _annotate(
    con: duckdb.DuckDBPyConnection, hits: list[Hit], addr: dict[tuple[str, str], str | None]
) -> None:
    """Link counts per hit, each a lookup on a sorted table by a literal key list."""
    if not hits:
        return
    ids = {h.party_id for h in hits}
    mine = {(h.source_id, h.party_id) for h in hits}
    owned = [r for r in con.execute(
        f"SELECT source_id, party_id, parcel_uid FROM owners WHERE party_id IN {_in(ids)}"  # noqa: S608
    ).fetchall() if (r[0], r[1]) in mine]  # fmt: skip
    values = {(str(s), str(p)): v for s, p, v in con.execute(
        "SELECT source_id, parcel_uid, coalesce(appraised_total, assessed_value) "  # noqa: S608
        f"FROM parcel_values WHERE parcel_uid IN {_in(str(r[2]) for r in owned)}"
    ).fetchall()}  # fmt: skip
    docs = [r for r in con.execute(
        "SELECT source_id, party_id, instrument_uid FROM instrument_parties "  # noqa: S608
        f"WHERE party_id IN {_in(ids)}").fetchall() if (r[0], r[1]) in mine]  # fmt: skip
    hidden = restricted_sources()
    docs = [r for r in docs if r[0] not in hidden]
    kinds = {(str(s), str(i)): (str(t), a) for s, i, t, a in con.execute(
        "SELECT source_id, instrument_uid, doc_type, amount FROM instruments "  # noqa: S608
        f"WHERE instrument_uid IN {_in(str(r[2]) for r in docs)}").fetchall()}  # fmt: skip
    cases = [r for r in con.execute(
        f"SELECT source_id, party_id, case_uid, role FROM case_parties "  # noqa: S608
        f"WHERE party_id IN {_in(ids)}").fetchall() if (r[0], r[1]) in mine]  # fmt: skip
    # a party both sides name is one who may owe: its owing role is kept
    owed = _judgments_owed(con, {
        (str(s), str(p), str(c)): str(role) for s, p, c, role in sorted(
            cases, key=lambda r: (r[3] in OWING_ROLES, r[3] == "debtor"))})  # fmt: skip
    roles = [r for r in con.execute(
        f"SELECT source_id, party_id FROM business_roles WHERE party_id IN {_in(ids)}"  # noqa: S608
    ).fetchall() if (r[0], r[1]) in mine]  # fmt: skip
    firm_ids = {h.party_id.removeprefix("business:") for h in hits
                if h.party_id.startswith("business:")}  # fmt: skip
    officers = con.execute(
        f"SELECT source_id, sos_id, count(*) FROM business_roles "  # noqa: S608
        f"WHERE {by_key(con, 'business_roles', 'sos_id', firm_ids)} "
        "GROUP BY ALL").fetchall() if firm_ids else []  # fmt: skip
    staff = {(str(s), "business:" + str(b)): int(n) for s, b, n in officers}
    addr_ids = [a for a in addr.values() if a]
    lines = {r["address_id"]: _addr_text(r) for r in _rows(
        con, f"SELECT * FROM addresses WHERE {by_key(con, 'addresses', 'address_id', addr_ids)}",  # noqa: S608
        [])
    } if addr_ids else {}  # fmt: skip
    for h in hits:
        mine_owned = {str(r[2]) for r in owned if (r[0], r[1]) == (h.source_id, h.party_id)}
        h.parcels = len(mine_owned)
        vals = [values[(h.source_id, p)] for p in mine_owned if values.get((h.source_id, p))]
        h.parcel_value = float(sum(vals)) if vals else None
        my_docs = [kinds.get((h.source_id, str(r[2]))) for r in docs
                   if (r[0], r[1]) == (h.source_id, h.party_id)]  # fmt: skip
        h.documents = len(my_docs)
        debts = [d for d in my_docs if d and d[0] in DEBT_TYPES]
        h.debts = len(debts)
        amounts = [float(d[1]) for d in debts if d[1] is not None]
        h.debt_amount = sum(amounts) if amounts else None
        h.cases = sum(1 for r in cases if (r[0], r[1]) == (h.source_id, h.party_id))
        principals = owed.get((h.source_id, h.party_id), [])
        h.judgments = len(principals)
        stated = [p for p in principals if p is not None]
        h.judgment_amount = sum(stated) if stated else None
        h.businesses = sum(1 for r in roles if (r[0], r[1]) == (h.source_id, h.party_id))
        h.officers = staff.get((h.source_id, h.party_id), 0)
        a = addr.get((h.source_id, h.party_id))
        h.address = lines.get(a) if a else None
    _annotate_matcher(con, hits)


def _judgments_owed(con: duckdb.DuckDBPyConnection, cases: dict[tuple[str, str, str], str]
                    ) -> dict[tuple[str, str], list[float | None]]:  # fmt: skip
    """(source, party) -> the principal of each court judgment against the party, from its cases
    ((source, party, case) -> its role): the judgments the court says it owes and, of those the
    court names nobody for, the ones in cases it is a debtor of, or a defendant of where the
    court names no debtor (as court_judgments reads them)."""
    if not cases or not _has(con, "judgment_ids"):
        return {}
    by_case: dict[tuple[str, str], dict[str, float | None]] = defaultdict(dict)
    for s, c, uid, principal in con.execute(
        "SELECT source_id, case_uid, judgment_uid, principal FROM judgment_ids "  # noqa: S608
        f"WHERE case_uid IN {_in(c for _s, _p, c in cases)}").fetchall():  # fmt: skip
        by_case[(str(s), str(c))][str(uid)] = None if principal is None else float(principal)
    entered = {uid for js in by_case.values() for uid in js}
    named: dict[tuple[str, str], set[str]] = defaultdict(set)
    if entered and _has(con, "judgment_obligors"):
        for s, p, uid in con.execute(
            "SELECT source_id, party_id, judgment_uid FROM judgment_obligors "  # noqa: S608
            f"WHERE judgment_uid IN {_in(entered)}").fetchall():  # fmt: skip
            named[(str(s), str(uid))].add(str(p))
    unnamed = {c for (s, c), js in by_case.items() if any((s, uid) not in named for uid in js)}
    unsure = unnamed & {c for (_s, _p, c), role in cases.items() if role == "defendant"}
    has_debtor = {(str(s), str(c)) for s, c in con.execute(
        "SELECT source_id, case_uid FROM case_parties WHERE role = 'debtor' "  # noqa: S608
        f"AND case_uid IN {_in(unsure)}").fetchall()} if unsure else set()  # fmt: skip
    out: dict[tuple[str, str], list[float | None]] = defaultdict(list)
    for (s, p, c), role in sorted(cases.items()):
        owes = role in OWING_ROLES and (role != "defendant" or (s, c) not in has_debtor)
        for uid, principal in sorted(by_case.get((s, c), {}).items()):
            who = named.get((s, uid))
            if p in who if who else owes:
                out[(s, p)].append(principal)
    return out


RANK = {"auto": 0, "review": 1}


def _annotate_matcher(con: duckdb.DuckDBPyConnection, hits: list[Hit]) -> None:
    """The matcher's verdict on each hit (m_* tables, empty when no state's output is loaded):
    its strongest link as debtor or owner, its merged person, and any bankruptcy flag."""
    ids = {h.party_id for h in hits}
    links: dict[str, tuple[str, str]] = {}
    for d, o, rule, decision in con.execute(
        "SELECT debtor_party_id, owner_party_id, rule_id, decision FROM m_matches "  # noqa: S608
        f"WHERE debtor_party_id IN {_in(ids)} OR owner_party_id IN {_in(ids)}"
    ).fetchall():
        for pid in (d, o):
            if pid in ids:
                best = links.get(pid)
                if best is None or RANK.get(decision, 9) < RANK.get(best[0], 9):
                    links[pid] = (str(decision), str(rule))
    person = dict(con.execute(
        f"SELECT party_id, person_id FROM m_person_of WHERE party_id IN {_in(ids)}"  # noqa: S608
    ).fetchall())  # fmt: skip
    bk = {str(r[0]) for r in con.execute(
        "SELECT debtor_party_id FROM m_bankruptcy_flags "  # noqa: S608
        f"WHERE debtor_party_id IN {_in(ids)}").fetchall()}  # fmt: skip
    # the record is itself the debtor of a bankruptcy case
    own = {(str(a), str(b)) for a, b in con.execute(
        "SELECT cp.source_id, cp.party_id FROM case_parties cp "  # noqa: S608
        "JOIN bankruptcies b USING (source_id, case_uid) "
        f"WHERE cp.role IN ('debtor', 'defendant') AND cp.party_id IN {_in(ids)}"
    ).fetchall()} if _has(con, "bankruptcies") else set()  # fmt: skip
    gate: dict[str, tuple[bool, set[str]]] = {}
    dead: set[str] = set()
    if _has(con, "m_action_gate"):  # absent in an index built before the gate was loaded
        sql = ("SELECT debtor_party_id, eligible, blocks FROM m_action_gate "  # noqa: S608
               f"WHERE debtor_party_id IN {_in(ids)}")  # fmt: skip
        for pid, eligible, blocks in con.execute(sql).fetchall():
            ok, why = gate.get(str(pid), (False, set()))
            gate[str(pid)] = (ok or bool(eligible), why | set(blocks or []))
    if _has(con, "m_death_flags"):
        sql = f"SELECT debtor_party_id FROM m_death_flags WHERE debtor_party_id IN {_in(ids)}"  # noqa: S608
        dead = {str(r[0]) for r in con.execute(sql).fetchall()}
    for h in hits:
        if h.party_id in links:
            h.matcher = " ".join(links[h.party_id])
        h.person_id = person.get(h.party_id)
        h.bankruptcy = h.party_id in bk or (h.source_id, h.party_id) in own
        if h.party_id in gate:
            ok, why = gate[h.party_id]
            h.gate = "eligible" if ok else "blocked: " + ", ".join(sorted(why))
        h.deceased = h.party_id in dead


def _addr_text(r: dict[str, Any]) -> str:
    tail = " ".join(x for x in (r.get("state"), r.get("zip5")) if x)
    return ", ".join(x for x in (r.get("line1"), r.get("city"), tail) if x)


def show(con: duckdb.DuckDBPyConnection, ref: str) -> Entity | None:
    """Everything the catalog links to one party: parcels (with situs and latest value),
    documents and debts, court cases, business roles, and same-name parties elsewhere."""
    if restricted_ref(ref):  # a restricted debt kind: a parcel's lien list only
        return None
    source_id, _, party_id = ref.partition(":")
    head = _named(con, [(source_id, party_id)])[:1]
    if not head:
        return None
    n = head[0]
    addr = _rows(con, "SELECT * FROM addresses WHERE address_id = ?", [n["address_id"]])
    e = Entity(ref, n["raw_name"], n["party_kind"], _addr_text(addr[0]) if addr else None)
    owned = _rows(con, "SELECT parcel_uid, observed_on FROM owners "
                       "WHERE source_id = ? AND party_id = ? ORDER BY parcel_uid",
                  [source_id, party_id])  # fmt: skip
    e.parcels = []
    for o in owned:
        rec = next((r for r in _parcel_records(con, o["parcel_uid"])
                    if r["source_id"] == source_id), None)  # fmt: skip
        rec = rec or {}
        e.parcels.append({"parcel_uid": o["parcel_uid"], "observed_on": o["observed_on"],
                          **{k: rec.get(k) for k in (
                              "land_use_desc", "zoning", "tax_year", "appraised_total",
                              "assessed_value", "homestead", "situs_line1", "situs_city",
                              "situs_zip")}})  # fmt: skip
    e.documents = _rows(con, """
        SELECT i.instrument_uid, i.doc_type, i.doc_type_raw, i.recorded_on, i.amount,
               i.consideration, ip.role
        FROM instrument_parties ip JOIN instruments i USING (source_id, instrument_uid)
        WHERE ip.source_id = ? AND ip.party_id = ?
        ORDER BY i.recorded_on DESC NULLS LAST, i.instrument_uid
    """, [source_id, party_id])  # fmt: skip
    lots = lots_of(con, ((source_id, d["instrument_uid"]) for d in e.documents))
    done = released_docs(con, (d["instrument_uid"] for d in e.documents))
    for d in e.documents:
        d["released"] = ((source_id, d["instrument_uid"]) in done
                         or str(d["doc_type_raw"] or "").endswith("(satisfied)"))  # fmt: skip
        found = {p for p in lots.get((source_id, d["instrument_uid"]), []) if p is not None}
        d["parcels"] = sorted(found) or None
    e.cases = _rows(con, """
        SELECT c.case_uid, c.court_id, c.case_number, c.case_type, c.nature_of_suit, c.filed_on,
               c.closed_on, c.status, cp.role, j.entered_on AS judgment_on,
               coalesce(j.principal, t.principal) AS judgment_principal,
               t.interest AS judgment_interest, t.costs AS judgment_costs,
               t.rate AS judgment_rate, t.lien_instrument_uid,
               b.chapter AS bankruptcy_chapter, b.petition_on, b.discharge_on,
               b.dismissed_on, b.converted_on,
               (SELECT count(*) FROM docket_entries d WHERE d.source_id = c.source_id
                  AND d.case_uid = c.case_uid) AS docket_entries
        FROM case_parties cp JOIN cases c USING (source_id, case_uid)
        LEFT JOIN judgments j USING (source_id, case_uid)
        LEFT JOIN judgment_terms t ON t.source_id = c.source_id AND t.case_uid = c.case_uid
        LEFT JOIN bankruptcies b ON b.source_id = c.source_id AND b.case_uid = c.case_uid
        WHERE cp.source_id = ? AND cp.party_id = ?
        ORDER BY c.filed_on DESC NULLS LAST, c.case_uid
    """, [source_id, party_id])  # fmt: skip
    add_case_obligors(con, source_id, e.cases)
    classes = judgment_classes(con, [(source_id, d["instrument_uid"]) for d in e.documents])
    for d in e.documents:
        if (source_id, d["instrument_uid"]) in classes:
            d["judgment_class"] = classes[(source_id, d["instrument_uid"])]
    links = case_links(con, [(source_id, d["instrument_uid"]) for d in e.documents])
    for d in e.documents:
        d["linked_cases"] = links.get((source_id, d["instrument_uid"]), [])
    case_refs = [f"{source_id}:{c['case_uid']}" for c in e.cases]
    docs, land = case_documents(con, case_refs), court_land_facts(con, case_refs)
    for c, case_ref in zip(e.cases, case_refs, strict=True):  # ref stays the party's
        c["recorded_documents"] = docs.get(case_ref, [])
        c["court_land"] = land.get(case_ref, [])
    e.businesses = _rows(con, f"""
        SELECT b.sos_id, b.name, b.org_form, b.status, r.role, r.title, {_role_to(con)}
        FROM business_roles r JOIN businesses b USING (source_id, sos_id)
        WHERE r.source_id = ? AND r.party_id = ?
        ORDER BY b.name
    """, [source_id, party_id])  # noqa: S608  # fmt: skip
    e.same_name = _rows(con, f"""
        SELECT n.source_id || ':' || n.party_id AS ref, n.raw_name, s.state
        FROM names n JOIN sources s USING (source_id)
        WHERE n.name_key = ? AND NOT (n.source_id = ? AND n.party_id = ?)
          {not_restricted("n.source_id")}
        UNION ALL
        SELECT b.source_id || ':business:' || b.sos_id, b.name, s.state
        FROM businesses b JOIN sources s USING (source_id) WHERE b.name_key = ?
          {not_restricted("b.source_id")}
        ORDER BY ref LIMIT 50
    """, [n["name_key"], source_id, party_id, n["name_key"]])  # noqa: S608  # fmt: skip
    e.held_as_creditor = held_as_creditor(con, n["name_key"])
    e.exempt_org_same_name = exempt_org_same_name(con, n["name_key"])
    from equity.parcel_context import same_name_listings

    e.listings_same_name = same_name_listings(con, n["name_key"])
    e.name_flag = n.get("name_flag")
    e.trust_facts = trust_rows(n["raw_name"])
    eq = _equity_rows(con, {p["parcel_uid"] for p in e.parcels})
    coming = _forced_sales(con, {p["parcel_uid"] for p in e.parcels})
    for p in e.parcels:
        p["equity"] = eq.get(p["parcel_uid"])
        p["forced_sales"] = coming.get(p["parcel_uid"], [])
    e.matcher = matcher_view(con, party_id)
    from equity.opportunities import entity_categories

    e.categories = entity_categories(con, ref)
    from equity.bankruptcy_facts import facts_for

    ids = {ref, *(c["case_uid"] for c in e.cases),
           *(f"{source_id}:{d['instrument_uid']}" for d in e.documents)}  # fmt: skip
    e.bankruptcy_facts = facts_for(con, ids) or []
    from equity.docket_events import events_for

    e.docket_events = events_for(con, [c["case_uid"] for c in e.cases]) or []
    return e


def add_case_obligors(con: duckdb.DuckDBPyConnection, source_id: str,
                      cases: list[dict[str, Any]]) -> None:  # fmt: skip
    """Each case row's obligors: every party the source prints as owing one of the case's
    judgments (judgment_obligors), with role and liability as printed and the judgment it
    owes; empty when the source writes none (an index built before them has neither)."""
    for c in cases:
        c["obligors"] = []
    uids = {c["case_uid"] for c in cases}
    if not uids or not (_has(con, "judgment_obligors") and _has(con, "judgment_ids")):
        return
    rows = _rows(con, f"""
        SELECT j.case_uid, o.source_id || ':' || o.party_id AS ref, n.raw_name AS name,
               o.role, o.liability, o.liable_amount,
               o.source_id || ':' || o.judgment_uid AS judgment_ref
        FROM judgment_ids j
        JOIN judgment_obligors o ON o.source_id = j.source_id AND o.judgment_uid = j.judgment_uid
        LEFT JOIN names n ON n.source_id = o.source_id AND n.party_id = o.party_id
        WHERE j.source_id = ? AND j.case_uid IN {_in(uids)}
        ORDER BY j.case_uid, judgment_ref, name, ref""", [source_id])  # noqa: S608  # fmt: skip
    by_case: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_case[r.pop("case_uid")].append(r)
    for c in cases:
        c["obligors"] = by_case.get(c["case_uid"], [])


COURT_LAND_SHOWN = ("court_land.satisfaction_dates", "court_land.renewal_dates")


def court_land_facts(con: duckdb.DuckDBPyConnection,
                     case_refs: Iterable[str]) -> dict[str, list[dict[str, Any]]]:  # fmt: skip
    """Each court case's court_land rule rows (equity.court_land, v_court_land), one entry per
    judgment of the case: its satisfaction dates and renewals on each side as the rules wrote
    them (`satisfaction`: court_land.satisfaction_dates, `renewals`: court_land.renewal_dates;
    null when the rule wrote no row) and the rows cited (`refs`). {} for an index without the
    table, and no entry for a case with no row (nothing on either side loaded)."""
    refs = {r for r in case_refs if r and ":" in r}
    if not refs or not _has(con, "court_land"):
        return {}
    sids = {r.split(":", 1)[0] for r in refs}
    rows = _rows(con, f"""
        SELECT case_ref, source_id || ':' || judgment_uid AS judgment_ref, rule_id,
               CAST(result AS VARCHAR) AS result, row_id
        FROM v_court_land WHERE source_id IN {_in(sids)} AND rule_id IN {_in(COURT_LAND_SHOWN)}
        ORDER BY judgment_ref, rule_id, row_id""", [])  # noqa: S608  # fmt: skip
    out: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for r in rows:
        if r["case_ref"] not in refs:
            continue
        j = out[r["case_ref"]].setdefault(r["judgment_ref"], {
            "judgment_ref": r["judgment_ref"], "satisfaction": None, "renewals": None,
            "refs": []})  # fmt: skip
        key = "satisfaction" if r["rule_id"].endswith("satisfaction_dates") else "renewals"
        j[key] = json.loads(r["result"])
        j["refs"].append(f"court_land:{r['row_id']}")
    return {c: list(js.values()) for c, js in out.items()}


def judgment_classes(
    con: duckdb.DuckDBPyConnection, docs: Iterable[tuple[str, str]]
) -> dict[tuple[str, str], str]:
    """{(source_id, instrument_uid): judgment_class} of the recorded judgments among docs whose
    index entry says what they are (config/judgment_classes.yaml): state_money_judgment,
    federal_money_judgment, judgment_lien, tax_lien, other_lien, criminal_case_judgment, or
    unclear. A document without one has no labelling rule; it is not shown to be of any kind."""
    want = {(s, u) for s, u in docs if s and u}
    if not want or not _has(con, "judgment_classes"):
        return {}
    rows = _rows(con, f"""
        SELECT DISTINCT source_id, instrument_uid, judgment_class FROM judgment_classes
        WHERE instrument_uid IN {_in(u for _s, u in want)}""", [])  # noqa: S608  # fmt: skip
    return {(r["source_id"], r["instrument_uid"]): str(r["judgment_class"]) for r in rows
            if (r["source_id"], r["instrument_uid"]) in want}  # fmt: skip


def case_links(
    con: duckdb.DuckDBPyConnection, docs: Iterable[tuple[str, str]]
) -> dict[tuple[str, str], list[dict[str, Any]]]:
    """The court cases each recorded document (source_id, instrument_uid) is tied to
    (v_instrument_case): by the case number its recorder's index prints ('instrument_case',
    rule case_link.exact_case_number) or because the court names it as its judgment's lien
    instrument ('judgment.lien_instrument_uid'); each with the case's court_land facts
    (court_land_facts). {} for an index without the tables; a document with no entry is not
    shown to have no case."""
    want = {(s, u) for s, u in docs if s and u}
    if not want or not _has(con, "instrument_cases"):
        return {}
    rows = _rows(con, f"""
        SELECT DISTINCT instrument_source_id, instrument_uid, case_ref, court_id, case_number,
               link, link_ref
        FROM v_instrument_case WHERE instrument_uid IN {_in(u for _s, u in want)}
        ORDER BY case_ref, link, link_ref""", [])  # noqa: S608  # fmt: skip
    facts = court_land_facts(con, {r["case_ref"] for r in rows})
    out: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        src = r.pop("instrument_source_id")
        uid = r.pop("instrument_uid")
        r["court_land"] = facts.get(r["case_ref"], [])
        for key in [(src, uid)] if src else [k for k in want if k[1] == uid]:
            if key in want:
                out[key].append(r)
    return dict(out)


def case_documents(con: duckdb.DuckDBPyConnection,
                   case_refs: Iterable[str]) -> dict[str, list[dict[str, Any]]]:  # fmt: skip
    """The recorded documents tied to each court case (v_instrument_case, the reverse of
    case_links): ref (source_id:instrument_uid, or the bare instrument_uid when the court
    names a lien instrument without its source), doc type and date where the index holds the
    document, link and link_ref. {} for an index without the tables."""
    refs = {r for r in case_refs if r and ":" in r}
    if not refs or not _has(con, "instrument_cases"):
        return {}
    hide = restricted_docs.not_hidden(con, "i")  # child-support and medical liens
    rows = _rows(con, f"""
        SELECT DISTINCT v.case_ref, v.instrument_source_id, v.instrument_uid, i.doc_type,
               i.doc_type_raw, coalesce(i.recorded_on, v.recorded_on) AS recorded_on,
               v.link, v.link_ref
        FROM v_instrument_case v
        LEFT JOIN instruments i ON i.instrument_uid = v.instrument_uid
             AND (v.instrument_source_id IS NULL OR i.source_id = v.instrument_source_id)
        WHERE v.case_uid IN {_in(r.split(":", 1)[1] for r in refs)}{hide}
        ORDER BY v.case_ref, recorded_on, v.instrument_uid, v.link""", [])  # noqa: S608  # fmt: skip
    out: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        if r["case_ref"] in refs:
            src, uid = r.pop("instrument_source_id"), r.pop("instrument_uid")
            out[r.pop("case_ref")].append({"ref": f"{src}:{uid}" if src else uid, **r})
    return dict(out)


def add_case_links(con: duckdb.DuckDBPyConnection,
                   rows: list[dict[str, Any]]) -> list[dict[str, Any]]:  # fmt: skip
    """On judgment rows (as judgments() lists them): a recorded judgment's linked_cases
    (case_links) and a court judgment's recorded_documents (case_documents) and court_land
    facts (court_land_facts); empty lists where the index ties none."""
    recorded = {(r["source_id"], r["judgment_ref"][len(r["source_id"]) + 1:]): r
                for r in rows if r.get("debt_kind") != "court_judgment"}  # fmt: skip
    court = [r for r in rows if r.get("debt_kind") == "court_judgment"]
    links = case_links(con, recorded)
    for key, r in recorded.items():
        r["linked_cases"] = links.get(key, [])
    refs = {r["judgment_ref"] for r in court}
    docs, facts = case_documents(con, refs), court_land_facts(con, refs)
    for r in court:
        r["recorded_documents"] = docs.get(r["judgment_ref"], [])
        r["court_land"] = facts.get(r["judgment_ref"], [])
    return rows


CREDITOR_SIDE = ("creditor", "lender", "assignee", "plaintiff")
# Sources listing IRS-recognized tax-exempt organizations (equity.adapters.federal.irs_eo).
EXEMPT_ORG_SOURCES = ("us.irs.eo_bmf",)


def exempt_org_same_name(con: duckdb.DuckDBPyConnection, key: str) -> list[dict[str, Any]]:
    """Businesses of EXEMPT_ORG_SOURCES with this name key (two or more words, else none):
    a same-name lead, as the Entity field says."""
    if not key or len(key.split()) < 2:
        return []
    return _rows(con, f"""
        SELECT source_id || ':' || sos_id AS ref, sos_id, name, status
        FROM businesses WHERE name_key = ? AND source_id IN {_in(EXEMPT_ORG_SOURCES)}
        ORDER BY sos_id LIMIT 20""", [key])  # noqa: S608  # fmt: skip


# The vendor on a recorded land contract (role grantor) is owed the contract price: seller
# financing, a receivable the vendor holds.
VENDOR_ROLES = ("grantor",)
LAND_CONTRACT_TYPES = ("LAND_CONTRACT",)


def released_docs(con: duckdb.DuckDBPyConnection, uids: Iterable[str]) -> set[tuple[str, str]]:
    """The documents of these ids that a recorded release or satisfaction points at."""
    ids = set(uids)
    if not ids or not _has(con, "instrument_refs"):
        return set()
    return {(str(a), str(b)) for a, b in con.execute(
        "SELECT source_id, to_uid FROM instrument_refs "  # noqa: S608
        f"WHERE ref_type IN ('releases', 'satisfies_judgment') AND to_uid IN {_in(ids)}"
    ).fetchall()}  # fmt: skip


def held_as_creditor(con: duckdb.DuckDBPyConnection, key: str) -> list[dict[str, Any]]:
    """Documents and cases where a party with this name key is the one owed (CREDITOR_SIDE
    roles, and the vendor, role grantor, on a LAND_CONTRACT): debts the debtor may hold. A
    key of one word names no one and returns nothing; every row is a same-name lead until
    the record is read."""
    if not key or len(key.split()) < 2:
        return []
    roles = ", ".join(f"'{r}'" for r in CREDITOR_SIDE)
    vendor = ", ".join(f"'{r}'" for r in VENDOR_ROLES)
    contracts = ", ".join(f"'{t}'" for t in LAND_CONTRACT_TYPES)
    rows = _rows(con, f"""
        WITH n AS (SELECT source_id, party_id FROM names WHERE name_key = ?
                   {not_restricted("source_id")})
        SELECT 'document' AS kind, ip.source_id || ':' || ip.party_id AS ref, ip.role,
               i.instrument_uid AS record_uid, i.doc_type AS record_type,
               i.recorded_on AS dated_on,
               i.amount
        FROM n JOIN instrument_parties ip USING (source_id, party_id)
        JOIN instruments i USING (source_id, instrument_uid)
        WHERE ip.role IN ({roles})
           OR (ip.role IN ({vendor}) AND i.doc_type IN ({contracts}))
        UNION ALL
        SELECT 'case', cp.source_id || ':' || cp.party_id, cp.role, c.case_uid, c.case_type,
               c.filed_on, j.principal
        FROM n JOIN case_parties cp USING (source_id, party_id)
        JOIN cases c USING (source_id, case_uid)
        LEFT JOIN judgments j USING (source_id, case_uid)
        WHERE cp.role IN ({roles})
        ORDER BY dated_on DESC NULLS LAST, record_uid, ref LIMIT 200
    """, [key])  # noqa: S608  # fmt: skip
    # a paid or sold debt is still on the record, and is no longer owed to this party
    uids = {str(r["record_uid"]) for r in rows if r["kind"] == "document"}
    done = released_docs(con, uids)
    sold = {(str(a), str(b)) for a, b in con.execute(
        "SELECT source_id, to_uid FROM instrument_refs "  # noqa: S608
        f"WHERE ref_type = 'assigns' AND to_uid IN {_in(uids)}"
    ).fetchall()} if uids else set()  # fmt: skip
    for r in rows:
        if r["kind"] == "document":
            at = (str(r["ref"]).partition(":")[0], str(r["record_uid"]))
            r["released"], r["assigned"] = at in done, at in sold
    return rows


def _equity_rows(con: duckdb.DuckDBPyConnection, uids: set[str]) -> dict[str, dict[str, Any]]:
    """Net-equity rows for parcels (parcel_equity, stored by compact; else the view)."""
    if not uids:
        return {}
    have = {str(r[0]) for r in con.execute("SELECT table_name FROM duckdb_tables()").fetchall()}
    table = "parcel_equity" if "parcel_equity" in have else "v_parcel_equity"
    return {r["parcel_uid"]: r for r in _rows(
        con, f"SELECT * FROM {table} WHERE parcel_uid IN {_in(uids)}", [])}  # noqa: S608  # fmt: skip


def _parcel_facts(con: duckdb.DuckDBPyConnection, uids: set[str]) -> dict[str, dict[str, Any]]:
    """Parcel facts (parcel_facts, stored by compact; else the view, filtered to the parcels:
    an index built before the view existed has neither)."""
    if not uids:
        return {}
    have = {str(r[0]) for r in con.execute(
        "SELECT table_name FROM duckdb_tables() UNION ALL SELECT view_name FROM duckdb_views()"
    ).fetchall()}  # fmt: skip
    table = next((t for t in ("parcel_facts", "v_parcel_facts") if t in have), None)
    if table is None:
        return {}
    return {r.pop("parcel_uid"): r for r in _rows(
        con, f"SELECT * FROM {table} WHERE parcel_uid IN {_in(uids)}", [])}  # noqa: S608  # fmt: skip


def matcher_view(con: duckdb.DuckDBPyConnection, party_id: str) -> dict[str, Any]:
    """What the deterministic matcher concluded about one party: its links as debtor and as
    owner (rule and decision), the debtor summary (open amount, parcels, equity when the
    state's recorder data allows), the merged person, and bankruptcy and transfer flags."""
    out: dict[str, Any] = {}
    out["as_debtor"] = _rows(con, "SELECT state, instrument_uid, owner_party_id, parcel_uid, "
                                  "rule_id, decision FROM m_matches WHERE debtor_party_id = ? "
                                  "ORDER BY decision, rule_id, parcel_uid", [party_id])  # fmt: skip
    out["as_owner"] = _rows(con, "SELECT state, debtor_party_id, instrument_uid, parcel_uid, "
                                 "rule_id, decision FROM m_matches WHERE owner_party_id = ? "
                                 "ORDER BY decision, rule_id, parcel_uid", [party_id])  # fmt: skip
    out["summary"] = _rows(con, "SELECT * FROM m_debtor_summary WHERE debtor_party_id = ?",
                           [party_id])  # fmt: skip
    pid = con.execute("SELECT person_id FROM m_person_of WHERE party_id = ? LIMIT 1",
                      [party_id]).fetchone()  # fmt: skip
    out["person"] = (
        _rows(con, "SELECT * FROM m_people WHERE person_id = ?", [pid[0]]) if pid else []
    )
    out["bankruptcy"] = _rows(con, "SELECT * FROM m_bankruptcy_flags WHERE debtor_party_id = ?",
                              [party_id])  # fmt: skip
    cols = {str(r[0]) for r in con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'm_transfer_flags'"
    ).fetchall()}  # fmt: skip
    key = next((c for c in ("debtor_party_id", "party_id") if c in cols), None)
    out["transfers"] = _rows(con, f"SELECT * FROM m_transfer_flags WHERE {key} = ?",  # noqa: S608
                             [party_id]) if key else []  # fmt: skip
    if _has(con, "m_action_gate"):  # absent in an index built before the gate was loaded
        out["gate"] = _rows(con, "SELECT state, instrument_uid, parcel_uid, eligible, blocks, "
                                 "as_of FROM m_action_gate WHERE debtor_party_id = ? "
                                 "ORDER BY eligible DESC, parcel_uid, instrument_uid",
                            [party_id])  # fmt: skip
    if _has(con, "m_death_flags"):
        out["deaths"] = _rows(con, "SELECT * FROM m_death_flags WHERE debtor_party_id = ?",
                              [party_id])  # fmt: skip
    return {k: v for k, v in out.items() if v}


def _role_to(con: duckdb.DuckDBPyConnection) -> str:
    """A business_roles row's valid_to (role_last_seen: as the source prints it, or the last
    day a registry snapshot listed a role its latest snapshot does not), as `role_valid_to`;
    empty in an index built before the supplement."""
    if not _has(con, "role_last_seen"):
        return "NULL::DATE AS role_valid_to"
    return (
        "(SELECT max(l.valid_to) FROM role_last_seen l WHERE l.source_id = r.source_id "
        "AND l.sos_id = r.sos_id AND l.party_id = r.party_id AND l.role = r.role) "
        "AS role_valid_to"
    )


def show_business(con: duckdb.DuckDBPyConnection, ref: str) -> dict[str, Any] | None:
    """A registered business (ref source_id:business:<sos_id>): its record, its officers,
    agents and members, and what each of them owns or owes in the catalog."""
    source_id, _, rest = ref.partition(":")
    sos_id = rest.removeprefix("business:")
    same_id = by_key(con, "businesses", "sos_id", [sos_id])
    head = _rows(con, f"SELECT * FROM businesses WHERE source_id = ? AND {same_id} LIMIT 1",  # noqa: S608
                 [source_id])  # fmt: skip
    if not head:
        return None
    # each big table by its own keys, then joined: a join alone reads all of names or owners
    at = by_key(con, "business_roles", "sos_id", [sos_id], "r")
    held = {str(r[0]) for r in con.execute(
        f"SELECT DISTINCT party_id FROM business_roles r WHERE source_id = ? AND {at}",  # noqa: S608
        [source_id]).fetchall() if r[0] is not None}  # fmt: skip
    people = _rows(con, f"""
        SELECT r.role, r.title, {_role_to(con)}, n.source_id || ':' || n.party_id AS ref,
               n.raw_name, n.party_kind, n.name_key
        FROM business_roles r JOIN names n
          ON n.source_id = r.source_id AND n.party_id = r.party_id
        WHERE r.source_id = ? AND {at} AND {by_key(con, "names", "party_id", held, "n")}
        ORDER BY r.role, n.raw_name, ref
    """, [source_id])  # noqa: S608  # fmt: skip
    keys = {p["name_key"] for p in people if p["name_key"]}
    who = {str(r[0]) for r in con.execute(
        f"SELECT DISTINCT party_id FROM names WHERE name_key IN {_in(keys)}"  # noqa: S608
    ).fetchall()} if keys else set()  # fmt: skip
    mine = f"AND o.party_id IN {_in(who)}" if len(who) <= MAX_CANDIDATES else ""
    owners = _rows(con, f"""
        SELECT n.name_key, count(DISTINCT o.parcel_uid) AS parcels
        FROM names n JOIN owners o USING (source_id, party_id)
        WHERE n.name_key IN {_in(keys)} {mine} GROUP BY n.name_key
    """, []) if keys else []  # noqa: S608  # fmt: skip
    owned = {r["name_key"]: int(r["parcels"]) for r in owners}
    for p in people:
        p["parcels_under_same_name"] = owned.get(p.pop("name_key"), 0)
    # Every other name filed under this id, in any registry source (former and assumed names
    # from ny.sos.name_history; the active name from ny.sos.business).
    aka = _rows(con, f"""
        SELECT source_id, name, status, formed_on FROM businesses
        WHERE {same_id} AND NOT (source_id = ? AND name = ?)
          AND split_part(source_id, '.', 1) = split_part(?, '.', 1)
        ORDER BY formed_on NULLS LAST, name, source_id, status
    """, [source_id, head[0]["name"], source_id])  # noqa: S608  # fmt: skip
    ids = _rows(con, "SELECT principal_address_id AS main, mailing_address_id AS mail "
                     "FROM business_addresses WHERE source_id = ? AND sos_id = ? "
                     "ORDER BY ALL LIMIT 1", [source_id, sos_id])  # fmt: skip
    own = ids[0] if ids else {"main": None, "mail": None}
    placed = addresses_by_id(con, own.values())
    where = {k: _addr_text(placed[str(own[c])]) if own[c] in placed else None
             for k, c in (("address", "main"), ("mailing_address", "mail"))}  # fmt: skip
    from equity.opportunities import entity_categories

    return {"ref": ref, **head[0], **where, "aka": aka, "people": people,
            "categories": entity_categories(con, ref)}  # fmt: skip


def show_parcel(
    con: duckdb.DuckDBPyConnection,
    parcel: str,
    as_of: date | None = None,
    nearest: int | None = None,
) -> list[dict[str, Any]]:
    """A parcel by parcel_uid ("39049-010-1") or the id as the county prints it: each source's
    record with situs and latest value, its owners, the documents recorded against it with
    their parties and whether a recorded release points at them, the value history, and net
    equity where recorder data exists. With as_of, also who owned it on that date: the
    owner snapshots in force then, and the grantees of the last deed recorded by then.
    `chain` is each source's chain of title from its deeds (equity.chain_of_title): the
    periods, the holders with an open period, the sole-owner windows and the chain facts;
    with as_of, `as_of.chain_owners` are the holders by the chain on that date (absent when
    the chain names nobody then). `context` is the parcel's context (equity.parcel_context):
    rental registry, short-term rental and permit listings by kind, and the `nearest` other
    parcels by point (k from config/parcel_context.yaml, or `nearest`) with their owners."""
    from equity import parcel_context

    found = _parcel_records(con, parcel)
    uids = {r["parcel_uid"] for r in found}
    near = parcel_context.nearest(con, uids, nearest) if uids else None
    near_uids = parcel_context.neighbor_uids(near)
    # Each big table is read by literal keys only: a join against names (272M rows) or
    # instruments in one query makes DuckDB build a hash table over all of it (gigabytes).
    all_owner_rows = _rows(con, f"""
        SELECT parcel_uid, source_id, party_id, observed_on FROM owners
        WHERE {by_key(con, "owners", "parcel_uid", uids | near_uids)}""", []) if uids else []  # noqa: S608  # fmt: skip
    owner_rows = [o for o in all_owner_rows if o["parcel_uid"] in uids]
    links = _rows(con, f"""
        SELECT parcel_uid, source_id, instrument_uid FROM instrument_parcels
        WHERE parcel_uid IN {_in(uids)}""", []) if uids else []  # noqa: S608  # fmt: skip
    # listings on the parcel, by its parcel id or (sources that name none) its situs address
    ctx_links = parcel_context.listing_links(
        con, uids, parcel_context.situs_keys(con, uids)) if uids else []  # fmt: skip
    iids = {r["instrument_uid"] for r in links} | {r["instrument_uid"] for r in ctx_links}
    icols = "source_id, instrument_uid, doc_type, doc_type_raw, recorded_on, amount, consideration"
    isql = f"SELECT {icols} FROM instruments WHERE instrument_uid IN {_in(iids)}"  # noqa: S608
    inst = {(r["source_id"], r["instrument_uid"]): r for r in _rows(con, isql, [])} if iids else {}
    released = released_docs(con, iids)
    roles = _rows(con, f"""
        SELECT source_id, instrument_uid, party_id, role FROM {_doc_table(con)}
        WHERE {by_key(con, _doc_table(con), "instrument_uid", iids)}""", []) if iids else []  # noqa: S608  # fmt: skip
    facts: dict[tuple[str, str], dict[str, Any]] = {}
    if iids and _has(con, "instrument_facts"):  # a sale's flags, a declaration's lines
        for f in _rows(con, f"""
            SELECT source_id, instrument_uid, fact, value_num, value_text
            FROM instrument_facts WHERE instrument_uid IN {_in(iids)}
            ORDER BY fact""", []):  # noqa: S608  # fmt: skip
            v = f["value_text"] if f["value_text"] is not None else f["value_num"]
            facts.setdefault((f["source_id"], f["instrument_uid"]), {})[f["fact"]] = v
    named = {(r["source_id"], r["party_id"]): r for r in _named(
        con, [(r["source_id"], r["party_id"]) for r in all_owner_rows + roles],
        "source_id, party_id, raw_name, name_key, name_flag")}  # fmt: skip
    who = {k: str(v["raw_name"]) for k, v in named.items()}
    owners = sorted(({"parcel_uid": o["parcel_uid"], "source_id": o["source_id"],
                      "ref": f"{o['source_id']}:{o['party_id']}",
                      "raw_name": who.get((o["source_id"], o["party_id"])),
                      "observed_on": o["observed_on"],
                      "trust_facts": trust_rows(who.get((o["source_id"], o["party_id"])))}
                     for o in owner_rows),
                    key=lambda o: (str(o["raw_name"]), o["ref"]))  # fmt: skip
    parties: dict[tuple[str, str], list[str]] = {}
    for r in sorted(
        roles, key=lambda r: (r["role"], str(who.get((r["source_id"], r["party_id"]))))
    ):
        name = who.get((r["source_id"], r["party_id"]))
        if name is not None:
            parties.setdefault((r["source_id"], r["instrument_uid"]), []).append(
                f"{name} ({r['role']})"
            )
    docs = []
    classes = judgment_classes(con, inst)
    # restricted debt kinds, and child-support and medical liens among a county's recorded
    # documents: listed, flagged, parties withheld
    hidden, hidden_docs = restricted_sources(), restricted_docs.hidden(con, iids)
    for x in links:
        d = inst.get((x["source_id"], x["instrument_uid"]))
        if d is None:
            continue
        key = (d["source_id"], d["instrument_uid"])
        withheld = d["source_id"] in hidden or key in hidden_docs
        docs.append(
            {
                "parcel_uid": x["parcel_uid"],
                **d,
                # a recorded release, or the record itself marked paid ("... (satisfied)")
                "released": key in released
                or str(d.get("doc_type_raw") or "").endswith("(satisfied)"),
                "parties": [] if withheld else parties.get(key, []),
                "restricted": withheld,
                # as the source gives them; a declared outstanding mortgage is shown, never
                # netted from equity (only recorded open mortgages are)
                "facts": facts.get(key, {}),
                **({"judgment_class": classes[key]} if key in classes else {}),
            }
        )
    docs.sort(key=lambda d: (d["recorded_on"] is None, -(d["recorded_on"].toordinal())
                             if d["recorded_on"] else 0, d["instrument_uid"]))  # fmt: skip
    values = _rows(con, f"""
        SELECT parcel_uid, source_id, tax_year, appraised_total, assessed_value, valid_from
        FROM value_history WHERE parcel_uid IN {_in(uids)} ORDER BY tax_year DESC, source_id
    """, []) if uids else []  # noqa: S608  # fmt: skip
    sales = {(d["source_id"], d["instrument_uid"]) for d in docs
             if d.get("doc_type") == "DEED" and (d.get("consideration") or 0) > 0}  # fmt: skip
    lsql = f"""SELECT source_id, instrument_uid, count(DISTINCT parcel_uid)
               FROM instrument_parcels
               WHERE {by_key(con, "instrument_parcels", "instrument_uid", {u for _, u in sales})}
               GROUP BY ALL"""  # noqa: S608
    lots = {(str(a), str(b)): int(n) for a, b, n in con.execute(lsql).fetchall()} if sales else {}
    history = value_history(con, uids)
    acres = _rows(con, f"""
        SELECT DISTINCT parcel_uid, source_id, acres FROM parcel_acres
        WHERE parcel_uid IN {_in(uids)} AND acres IS NOT NULL ORDER BY source_id
    """, []) if uids and _has(con, "parcel_acres") else []  # noqa: S608  # fmt: skip
    equity = _equity_rows(con, uids)
    pfacts = _parcel_facts(con, uids)
    past = owners_as_of(con, uids, as_of) if as_of and uids else {}
    extra = _parcel_extras(con, uids)
    from equity import chain_of_title
    from equity.opportunities import parcel_categories

    chain = chain_of_title.periods(con, uids) if uids else None
    cfacts = chain_of_title.chain_facts(con, uids) if uids else None

    tags = {u: parcel_categories(con, [u]) for u in uids}
    from equity.bankruptcy_facts import facts_for

    bk = (facts_for(con, uids) or []) if uids else []  # co_owner_in_bankruptcy (a lead)
    owner_keys: dict[str, set[str]] = defaultdict(set)
    for o in owner_rows:
        n = named.get((o["source_id"], o["party_id"]))
        if n and n["name_key"] and len(str(n["name_key"]).split()) >= 2 and not n["name_flag"]:
            owner_keys[o["parcel_uid"]].add(str(n["name_key"]))
    doc_parties: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in roles:
        n = named.get((r["source_id"], r["party_id"]))
        if n is not None:
            doc_parties[(r["source_id"], r["instrument_uid"])].append({**n, "role": r["role"]})
    listings = parcel_context.summarize(
        uids, ctx_links, inst, parcel_context.listing_numbers(
            con, {x["instrument_uid"] for x in ctx_links}),
        facts, doc_parties, owner_keys, parcel_context.loaded_sources(con))  # fmt: skip
    parcel_context.add_owners(near, [o for o in all_owner_rows if o["parcel_uid"] in near_uids],
                              who)  # fmt: skip
    for r in found:
        r.update({k: v.get(r["parcel_uid"], []) for k, v in extra.items()})
        # values exactly as the source gives them: never scaled by a house price index or a
        # town assessment ratio (the buyer's answers Q16)
        uid = r["parcel_uid"]
        r["owners"] = [o for o in owners if o["parcel_uid"] == uid]
        r["documents"] = [d for d in docs if d["parcel_uid"] == uid]
        r["value_history"] = [v for v in values if v["parcel_uid"] == uid
                              and v["source_id"] == r["source_id"]]  # fmt: skip
        # every value by basis, source and year, newest first, and the latest year's spread
        years = [h for h in history if h["parcel_uid"] == uid]
        years += deed_prices(uid, r["documents"], lots)
        years.sort(key=lambda h: (-(h["year"] or 0), h["basis"], h["source_id"], h["value"]))
        r["values_by_year"] = years
        r["value_summary"] = value_summary([x for x in found if x["parcel_uid"] == uid],
                                           r["documents"], lots)  # fmt: skip
        r["value_summary"]["latest_year"] = latest_year(years)
        r["acres"] = [a for a in acres if a["parcel_uid"] == uid]
        r["equity"] = equity.get(uid)
        r["parcel_facts"] = pfacts.get(uid)
        r["categories"] = tags.get(uid, [])
        r["bankruptcy_facts"] = [f for f in bk if uid in (f["subject_id"], f["related_id"])]
        r["context"] = {
            "listings": listings.get(uid, {}),
            "nearest": None if near is None else {
                **{k: v for k, v in near.items() if k != "points"},
                "points": [p for p in near["points"] if p["parcel_uid"] == uid]},
            "not_computed": parcel_context.context_notes()
            | ({} if near is not None else {"nearest": "the index has no parcel_points table "
                                            "(built before parcel context)"}),
        }  # fmt: skip
        mine = None if chain is None else [p for p in chain if p["parcel_uid"] == uid]
        r["chain"] = chain_of_title.summary(
            mine, [f for f in cfacts or [] if f["parcel_uid"] == uid]
        )
        if as_of:
            r["as_of"] = {"date": as_of.isoformat(), **past.get(uid, {})}
            held = chain_of_title.owners_on(mine or [], as_of)
            if held:  # like the snapshot owners: absent when the chain names nobody then
                r["as_of"]["chain_owners"] = held
    return found


def _parcel_extras(
    con: duckdb.DuckDBPyConnection, uids: set[str]
) -> dict[str, dict[str, list[dict[str, Any]]]]:
    """Per parcel: tax delinquency listings, tax-sale stages, forced sales, links to other
    parcels (splits, merges, condo units), land and building values, owner types, and the
    lender or tax service the tax roll names."""
    if not uids:
        return {}
    q = {
        "tax_delinquency": "SELECT * FROM tax_delinquencies WHERE parcel_uid IN {u} "
                           "ORDER BY observed_on DESC",
        "parcel_links": "SELECT from_parcel_uid AS parcel_uid, to_parcel_uid AS other, "
                        "link_type, detail, source_id FROM parcel_links "
                        "WHERE from_parcel_uid IN {u} UNION ALL "
                        "SELECT to_parcel_uid, from_parcel_uid, link_type || ' (from)', detail, "
                        "source_id FROM parcel_links WHERE to_parcel_uid IN {u}",
        "value_parts": "SELECT * FROM value_parts WHERE parcel_uid IN {u} "
                       "ORDER BY tax_year DESC",
        "owner_types": "SELECT parcel_uid, source_id, source_id || ':' || party_id AS ref, "
                       "owner_type FROM owner_types WHERE parcel_uid IN {u}",
    }  # fmt: skip
    if _has(con, "tax_sale_events"):  # indexes built before it lack the table
        q["tax_sale_events"] = ("SELECT * FROM tax_sale_events WHERE parcel_uid IN {u} "
                                "ORDER BY event_date DESC, source_id, status_raw")  # fmt: skip
    if _has(con, "lender_listings"):
        q["lender_listing"] = ("SELECT * FROM lender_listings WHERE parcel_uid IN {u} "
                               "ORDER BY source_id")  # fmt: skip
    out: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for key, sql in q.items():
        by: dict[str, list[dict[str, Any]]] = {}
        for row in _rows(con, sql.format(u=_in(uids)), []):
            by.setdefault(row["parcel_uid"], []).append(row)
        out[key] = by
    if _has(con, "forced_sales"):
        out["forced_sales"] = _forced_sales(con, uids)
    return out


def _forced_sales(
    con: duckdb.DuckDBPyConnection, uids: set[str]
) -> dict[str, list[dict[str, Any]]]:
    """The forced sales a sale list prints on each parcel, newest first, amounts as numbers."""
    if not uids or not _has(con, "forced_sales"):
        return {}
    by: dict[str, list[dict[str, Any]]] = {}
    for r in _rows(con, f"""
        SELECT source_id || ':' || sale_uid AS sale_ref, * FROM forced_sales
        WHERE parcel_uid IN {_in(uids)}
        ORDER BY coalesce(held_on, scheduled_on) DESC NULLS LAST, source_id, sale_uid""", []):  # noqa: S608  # fmt: skip
        by.setdefault(r["parcel_uid"], []).append(
            {k: float(v) if isinstance(v, Decimal) else v for k, v in r.items()})  # fmt: skip
    return by


def _parcel_records(con: duckdb.DuckDBPyConnection, parcel: str) -> list[dict[str, Any]]:
    """Each source's record of a parcel with situs and latest value. The parcel_uid is tried
    first (sorted: a few blocks); the county's printed id only when that finds nothing (a
    scan). Addresses and values are fetched by literal keys, so their sorted blocks prune."""
    cols = "source_id, parcel_uid, parid_raw, land_use_desc, zoning, situs_address_id"
    rows = _rows(con, f"SELECT {cols} FROM parcels WHERE parcel_uid = ?", [parcel])  # noqa: S608
    if not rows:
        at = by_key(con, "parcels", "parid_raw", [parcel])
        rows = _rows(con, f"SELECT {cols} FROM parcels WHERE {at}", [])  # noqa: S608
    if not rows:
        return []
    aids = {r["situs_address_id"] for r in rows if r["situs_address_id"]}
    addr = {r["address_id"]: r for r in _rows(con, f"""
        SELECT address_id, line1, city, zip5 FROM addresses
        WHERE {by_key(con, 'addresses', 'address_id', aids)}
    """, [])} if aids else {}  # noqa: S608  # fmt: skip
    uids = {r["parcel_uid"] for r in rows}
    vals = {(r["source_id"], r["parcel_uid"]): r for r in _rows(con, f"""
        SELECT source_id, parcel_uid, tax_year, appraised_total, assessed_value, homestead
        FROM parcel_values WHERE parcel_uid IN {_in(uids)}""", [])}  # noqa: S608  # fmt: skip
    out = []
    for r in sorted(rows, key=lambda x: (x["parcel_uid"], x["source_id"])):
        a = addr.get(r.pop("situs_address_id"), {})
        v = vals.get((r["source_id"], r["parcel_uid"]), {})
        out.append({**r, "situs_line1": a.get("line1"), "situs_city": a.get("city"),
                    "situs_zip": a.get("zip5"), "tax_year": v.get("tax_year"),
                    "appraised_total": v.get("appraised_total"),
                    "assessed_value": v.get("assessed_value"),
                    "homestead": v.get("homestead")})  # fmt: skip
    return out


def owners_as_of(
    con: duckdb.DuckDBPyConnection, uids: set[str], when: date
) -> dict[str, dict[str, Any]]:
    """Per parcel, who the data says owned it on `when`: snapshot owners observed on or before
    that date and not superseded by then (owners + owner_history), and the grantees of the
    last DEED recorded on or before it. A snapshot first observed after `when` says nothing
    about that date; when neither applies the answer is empty, not a guess."""
    snaps = _rows(con, f"""
        SELECT o.parcel_uid, o.source_id || ':' || o.party_id AS ref, n.raw_name,
               o.observed_on, NULL::TIMESTAMPTZ AS superseded_at
        FROM owners o JOIN names n USING (source_id, party_id)
        WHERE o.parcel_uid IN {_in(uids)} AND o.observed_on <= ?
        UNION ALL
        SELECT h.parcel_uid, h.source_id || ':' || h.party_id, n.raw_name, h.observed_on,
               h.superseded_at
        FROM owner_history h JOIN names n USING (source_id, party_id)
        WHERE h.parcel_uid IN {_in(uids)} AND h.observed_on <= ? AND h.superseded_at::DATE > ?
        ORDER BY 1, 4 DESC, 3
    """, [when, when, when])  # noqa: S608  # fmt: skip
    deeds = _rows(con, f"""
        SELECT x.parcel_uid, i.instrument_uid, i.recorded_on, i.consideration,
               (SELECT list(n.raw_name ORDER BY n.raw_name) FROM instrument_parties ip
                  JOIN names n USING (source_id, party_id)
                 WHERE ip.source_id = i.source_id AND ip.instrument_uid = i.instrument_uid
                   AND ip.role = 'grantee') AS grantees
        FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
        WHERE x.parcel_uid IN {_in(uids)} AND i.doc_type = 'DEED' AND i.recorded_on <= ?
        QUALIFY row_number() OVER (PARTITION BY x.parcel_uid
                                   ORDER BY i.recorded_on DESC, i.instrument_uid) = 1
    """, [when])  # noqa: S608  # fmt: skip
    out: dict[str, dict[str, Any]] = {}
    for r in snaps:
        out.setdefault(r.pop("parcel_uid"), {}).setdefault("snapshot_owners", []).append(r)
    for r in deeds:
        out.setdefault(r.pop("parcel_uid"), {})["last_deed"] = r
    return out


def network(
    con: duckdb.DuckDBPyConnection, ref: str, hops: int = 2, max_nodes: int = 200
) -> dict[str, list[dict[str, Any]]]:
    """Walk the catalog's links outward from one party, breadth first, up to `hops` steps.

    Edges: owns (party-parcel), party_to (party-document), in_case (party-case),
    role (party-business), recorded_against (document-parcel), co_owner (another owner of
    record of a parcel the party owns), co_grantee (another grantee on a DEED the party is a
    grantee of), same_address (parties with one address_id) and same_name (parties in other
    sources with the same name_key). co_owner and co_grantee are what the records print
    (shared title), not a relationship.
    same_name and same_address are name- or address-only: leads to check, not established
    identity. Creditors, lenders, plaintiffs, trustees and assignees are shown but not walked
    through, and names held by more than MAX_SAME_NAME records are not followed."""
    source_id, _, party_id = ref.partition(":")
    nodes: dict[str, dict[str, Any]] = {}
    edges: set[tuple[str, str, str]] = set()
    hidden = restricted_sources()  # restricted debt kinds: never walked, never shown
    frontier = {(source_id, party_id)}
    seen: set[tuple[str, str]] = set()
    for _hop in range(hops):
        frontier = {f for f in frontier - seen if f[0] not in hidden}
        if not frontier or len(nodes) >= max_nodes:
            break
        seen |= frontier
        pids = {p for _s, p in frontier}
        me = _named(con, frontier,
                    "source_id, party_id, raw_name, party_kind, name_key, address_id")  # fmt: skip
        nxt: set[tuple[str, str]] = set()
        for r in me:
            nodes[f"party:{r['source_id']}:{r['party_id']}"] = {
                "kind": "party",
                "label": r["raw_name"],
                "party_kind": r["party_kind"],
            }
        pnode = {(r["source_id"], r["party_id"]): f"party:{r['source_id']}:{r['party_id']}"
                 for r in me}  # fmt: skip
        # parcels, and their other owners
        own = [r for r in _rows(con, "SELECT source_id, party_id, parcel_uid FROM owners "  # noqa: S608
                                f"WHERE party_id IN {_in(pids)}", [])
               if (r["source_id"], r["party_id"]) in pnode]  # fmt: skip
        for r in own:
            n = f"parcel:{r['parcel_uid']}"
            nodes.setdefault(n, {"kind": "parcel", "label": r["parcel_uid"]})
            edges.add((pnode[(r["source_id"], r["party_id"])], n, "owns"))
        uids = {r["parcel_uid"] for r in own}
        held = {(r["source_id"], r["party_id"], r["parcel_uid"]) for r in own}
        for r in _rows(con, "SELECT source_id, party_id, parcel_uid FROM owners "  # noqa: S608
                            f"WHERE {by_key(con, 'owners', 'parcel_uid', uids)}",
                       []) if uids else []:  # fmt: skip
            nxt.add((r["source_id"], r["party_id"]))
            owner_node = f"party:{r['source_id']}:{r['party_id']}"
            edges.add((owner_node, f"parcel:{r['parcel_uid']}", "owns"))
            # co_owner: another owner of record of a parcel this party owns (a party-party
            # edge beside the two owns edges; the same record's own row is not one)
            for s_, p_, u_ in held:
                if u_ == r["parcel_uid"] and (s_, p_) != (r["source_id"], r["party_id"]):
                    edges.add((pnode[(s_, p_)], owner_node, "co_owner"))
        # documents and cases, and their other parties
        for table, key, kind, label in (
            ("instrument_parties", "instrument_uid", "party_to", "doc"),
            ("case_parties", "case_uid", "in_case", "case"),
            ("business_roles", "sos_id", "role", "business"),
        ):
            mine = [r for r in _rows(con, f"SELECT source_id, party_id, {key} AS k, role "  # noqa: S608
                                          f"FROM {table} WHERE party_id IN {_in(pids)}", [])
                    if (r["source_id"], r["party_id"]) in pnode]  # fmt: skip
            for r in mine:
                n = f"{label}:{r['source_id']}:{r['k']}"
                nodes.setdefault(n, {"kind": label, "label": r["k"]})
                edges.add((pnode[(r["source_id"], r["party_id"])], n, f"{kind}:{r['role']}"))
            ks = {r["k"] for r in mine}
            by_doc = _doc_table(con) if table == "instrument_parties" else table
            # co_grantee: on a DEED, another grantee beside a grantee this party is
            deeds = {str(x[0]) for x in con.execute(
                f"SELECT DISTINCT instrument_uid FROM instruments WHERE instrument_uid IN "  # noqa: S608
                f"{_in({r['k'] for r in mine if r['role'] == 'grantee'})} AND doc_type = 'DEED'"
            ).fetchall()} if table == "instrument_parties" else set()  # fmt: skip
            grantee = {(r["source_id"], r["k"]): pnode[(r["source_id"], r["party_id"])]
                       for r in mine if r["role"] == "grantee" and r["k"] in deeds}  # fmt: skip
            others = f"""SELECT source_id, party_id, {key} AS k, role FROM {by_doc}
                WHERE {by_key(con, by_doc, key, ks)}"""  # noqa: S608
            for r in _rows(con, others, []) if ks else []:
                if r["role"] not in HUB_ROLES:  # a county treasurer is on every lien
                    nxt.add((r["source_id"], r["party_id"]))
                me_node = f"party:{r['source_id']}:{r['party_id']}"
                edges.add((me_node, f"{label}:{r['source_id']}:{r['k']}",
                           f"{kind}:{r['role']}"))  # fmt: skip
                g = grantee.get((r["source_id"], r["k"]))
                if r["role"] == "grantee" and g is not None and g != me_node:
                    edges.add((g, me_node, "co_grantee"))
        # documents recorded against a parcel
        docs = {n.split(":", 2)[2] for n in nodes if n.startswith("doc:")}
        q = f"""SELECT source_id, instrument_uid, parcel_uid FROM instrument_parcels
            WHERE {by_key(con, "instrument_parcels", "instrument_uid", docs)}"""  # noqa: S608
        for r in _rows(con, q, []) if docs else []:
            n = f"parcel:{r['parcel_uid']}"
            nodes.setdefault(n, {"kind": "parcel", "label": r["parcel_uid"]})
            edges.add((f"doc:{r['source_id']}:{r['instrument_uid']}", n, "recorded_against"))
        # same name elsewhere, same address
        keys = {r["name_key"] for r in me if r["name_key"] and " " in r["name_key"]}
        if keys:  # a name shared by many records (JOHN SMITH) is no lead
            common = con.execute(
                f"SELECT name_key FROM names WHERE name_key IN {_in(keys)} "  # noqa: S608
                f"GROUP BY name_key HAVING count(*) > {MAX_SAME_NAME}").fetchall()  # fmt: skip
            keys -= {str(c[0]) for c in common}
        addrs = {r["address_id"] for r in me if r["address_id"]}
        # Two lookups, not one with OR (which reads every block); a record both find adds the
        # same edges twice, and edges is a set.
        near = "SELECT source_id, party_id, name_key, address_id FROM names WHERE "
        for r in (_rows(con, near + f"name_key IN {_in(keys)}", [])
                  + _rows(con, near + by_key(con, "names", "address_id", addrs), [])):  # fmt: skip
            other = (r["source_id"], r["party_id"])
            for m in me:
                if other == (m["source_id"], m["party_id"]):
                    continue
                a, b = pnode[(m["source_id"], m["party_id"])], f"party:{other[0]}:{other[1]}"
                if r["name_key"] == m["name_key"] and r["source_id"] != m["source_id"]:
                    edges.add((a, b, "same_name"))
                    nxt.add(other)
                if r["address_id"] and r["address_id"] == m["address_id"]:
                    edges.add((a, b, "same_address"))
                    nxt.add(other)
        frontier = nxt
    # label the last ring of parties
    tail = {n.split(":", 2)[2] for a, b, _k in edges for n in (a, b)
            if n.startswith("party:") and n not in nodes}  # fmt: skip
    last = f"""SELECT source_id, party_id, raw_name, party_kind FROM names
        WHERE {by_key(con, "names", "party_id", tail)}"""  # noqa: S608
    for r in _rows(con, last, []) if tail else []:
        nodes.setdefault(f"party:{r['source_id']}:{r['party_id']}",
                         {"kind": "party", "label": r["raw_name"],
                          "party_kind": r["party_kind"]})  # fmt: skip
    ids = sorted(n for n in nodes
                 if n.split(":", 1)[0] == "parcel" or n.split(":", 2)[1] not in hidden
                 )[:max_nodes]  # fmt: skip
    keep = set(ids)
    return {"nodes": [{"id": i, **nodes[i]} for i in ids],
            "edges": [{"from": a, "to": b, "kind": k} for a, b, k in sorted(edges)
                      if a in keep and b in keep]}  # fmt: skip


def _reads_as(r: al.Reading, typed: bool, row: tuple[Any, ...]) -> bool:
    """Whether an address record (street_key, city, state, zip5) is in the place a reading of
    the question names. typed: the street, ZIP and city as given (a record without a city or
    ZIP answers); else they were read out of one line, and the record must agree."""
    key, city, state, zip5 = row
    if zip5 is None and city is None:  # the whole address kept as one line
        line = f" {al.canon(key)} "
        if typed:
            return r.zip5 is None or r.zip5 in line
        if r.zip5:
            return f" {r.zip5} " in line
        return f" {al.canon(r.city)} " in line if r.city else f" {r.state} " in line
    same_city = bool(r.city and city) and al.canon(r.city or "") == al.canon(city)
    if typed:
        return (r.zip5 is None or zip5 in (None, r.zip5)) and (
            r.city is None or city is None or same_city)  # fmt: skip
    if r.state and state and r.state != state:
        return False
    if r.zip5 and zip5:
        return bool(zip5 == r.zip5 and (r.sure or same_city))
    return same_city if r.city else bool(not r.zip5 and state)


def _addresses_at(con: duckdb.DuckDBPyConnection,
                  asks: list[tuple[al.Reading, bool]]) -> list[str]:  # fmt: skip
    """The ids of the addresses that are the street and place of one of these readings (each
    with whether it is the question as given): looked up by every spelling the street may be
    stored under (equity.address_lines.keys), then compared in one spelling."""
    wanted: dict[str, list[tuple[al.Reading, bool]]] = defaultdict(list)
    streets: dict[str, None] = {}
    for r, typed in asks:
        for way in [r.street, *al.unit_ways(r.street)]:
            if al.canon(way):
                wanted[al.canon(way)].append((r, typed))
                streets.update(dict.fromkeys(al.keys(way)))
    if not wanted:
        return []
    starts = sorted({" ".join(k.split(" ")[:2]) for k in streets if " " in k})
    ones = [k for k in streets if " " not in k]
    cond = (f"(street_key IN {_in(streets)} OR (zip5 IS NULL AND city IS NULL AND ("
            f"array_to_string(string_split(street_key, ' ')[1:2], ' ') IN {_in(starts)}"
            + "".join(f" OR starts_with(street_key, '{k} ')" for k in ones) + ")))")  # fmt: skip
    # Each big table is cut to the few rows that matter by its own key, then joined.
    split = positions(con, "addresses", "street_key", list(streets))
    line = positions(con, *UNSPLIT, starts) if starts and not ones else None
    if split is not None and line is not None:
        rows = ", ".join(map(str, sorted({*split, *line}))) or "NULL"
        cond = f"rowid IN ({rows}) AND {cond}"
    out = []
    longest = max(len(k.split(" ")) for k in wanted)
    for aid, key, *place in con.execute(
        f"SELECT address_id, street_key, city, state, zip5 FROM addresses WHERE {cond}"  # noqa: S608
    ).fetchall():
        toks = al.canon(key).split(" ")
        heads = {" ".join(toks)}
        if place[0] is None and place[2] is None:
            heads |= {" ".join(toks[:i]) for i in range(1, min(len(toks), longest + 1))}
        if any(_reads_as(r, typed, (key, *place)) for h in heads for r, typed in wanted.get(h, ())):
            out.append(str(aid))
    return sorted(set(out))


def address_search(
    con: duckdb.DuckDBPyConnection,
    street: str,
    zip5: str | None = None,
    city: str | None = None,
    limit: int = 50,
) -> dict[str, list[dict[str, Any]]]:
    """Parcels whose situs is this street address, and parties whose address it is. The street
    may be a whole address on one line ("8 Main Street, Springfield, OH 12345"): the city,
    state and ZIP are read off its end (equity.address_lines). When nothing is recorded at the
    unit asked for, the building's records answer, and `notes` says so; `notes` also names a
    list cut at the limit."""
    zip5 = (zip5 or "").strip()[:5] or None
    asks = [(al.Reading(street, city, None, zip5), True)]
    for r in al.read(street):
        one = replace(r, zip5=zip5 or r.zip5, city=city or r.city, sure=r.sure or bool(city))
        asks.append((one, False))
    notes: list[dict[str, Any]] = []
    ids = _addresses_at(con, asks)
    if not ids:
        whole = [(replace(r, street=s), t) for r, t in asks if (s := al.without_unit(r.street))]
        if ids := _addresses_at(con, whole):
            notes.append({"building": "no record gives this unit: these are the records of the "
                                      "building without a unit"})  # fmt: skip
    if not ids:
        return {"parcels": [], "parties": []}

    def cut(name: str, table: str, col: str, values: Iterable[str]) -> None:
        con.execute(f"CREATE OR REPLACE TEMP TABLE {name} AS SELECT * FROM {table} "  # noqa: S608
                    f"WHERE {by_key(con, table, col, values)}")  # fmt: skip

    cut("_at_addr", "addresses", "address_id", ids)
    cut("_at_parcel", "parcels", "situs_address_id", ids)
    uids = [r[0] for r in con.execute("SELECT DISTINCT parcel_uid FROM _at_parcel").fetchall()]
    cut("_at_value", "parcel_values", "parcel_uid", uids)
    cut("_at_owner", "owners", "parcel_uid", uids)
    held = [r[0] for r in con.execute("SELECT DISTINCT party_id FROM _at_owner").fetchall()]
    cut("_at_owner_name", "names", "party_id", held)
    cut("_at_name", "names", "address_id", ids)
    parcels = _rows(con, """
        SELECT p.source_id, p.parcel_uid, a.line1, a.city, a.zip5, v.tax_year,
               v.appraised_total, v.assessed_value,
               (SELECT list(DISTINCT n.raw_name ORDER BY n.raw_name)
                FROM _at_owner o JOIN _at_owner_name n
                  ON n.source_id = o.source_id AND n.party_id = o.party_id
                WHERE o.source_id = p.source_id AND o.parcel_uid = p.parcel_uid) AS owners
        FROM _at_addr a JOIN _at_parcel p ON p.situs_address_id = a.address_id
        LEFT JOIN _at_value v ON v.source_id = p.source_id AND v.parcel_uid = p.parcel_uid
        ORDER BY p.source_id, p.parcel_uid LIMIT ?
    """, [limit + 1])  # fmt: skip
    companies = f"""
        UNION
        SELECT b.source_id || ':business:' || b.sos_id, b.name, 'org', a.line1, a.city, a.zip5
        FROM business_addresses ba JOIN businesses b USING (source_id, sos_id)
        JOIN _at_addr a ON a.address_id IN (ba.principal_address_id, ba.mailing_address_id)
        WHERE (ba.principal_address_id IN {_in(ids)} OR ba.mailing_address_id IN {_in(ids)})
          {not_restricted("b.source_id")}
    """ if ids and _has(con, "business_addresses") and _has(con, "businesses") else ""  # noqa: S608  # fmt: skip
    parties = _rows(con, f"""
        SELECT n.source_id || ':' || n.party_id AS ref, n.raw_name, n.party_kind,
               a.line1, a.city, a.zip5
        FROM _at_addr a JOIN _at_name n ON n.address_id = a.address_id
        WHERE true {not_restricted("n.source_id")}
        {companies}
        ORDER BY raw_name, ref LIMIT ?
    """, [limit + 1])  # noqa: S608  # fmt: skip
    for t in ("addr", "parcel", "value", "owner", "owner_name", "name"):
        con.execute(f"DROP TABLE _at_{t}")
    out = {"parcels": parcels[:limit], "parties": parties[:limit]}
    for k, v in (("parcels", parcels), ("parties", parties)):
        if len(v) > limit:
            notes.append({"cut": f"more than {limit} {k}: ask with a higher limit, or a ZIP"})
    return out | ({"notes": notes} if notes else {})


def judgments_from(con: duckdb.DuckDBPyConnection) -> str:
    """The judgment tables as one relation: judgments_ranked (recorded judgment liens of leads)
    and, when built, court_judgments (court cases matched to owners), by column name."""
    if not _has(con, "judgments_ranked"):
        raise LookupError("no judgments table: run `search_index compact --only judgments_ranked`")
    if _has(con, "court_judgments"):
        return ("(SELECT * FROM judgments_ranked UNION ALL BY NAME "
                "SELECT * FROM court_judgments)")  # fmt: skip
    return "judgments_ranked"


def add_collect_grade(con: duckdb.DuckDBPyConnection,
                      rows: list[dict[str, Any]]) -> list[dict[str, Any]]:  # fmt: skip
    from equity.collect_grade import add_collect_grade as add

    return add(con, rows)


def add_clock(rows: list[dict[str, Any]], as_of: date | None = None) -> list[dict[str, Any]]:
    """Each row's last day to enforce and last day of the lien under the confirmed state rule
    (config/sol.yaml, equity.collect.clock), and days left to each; null with no rule."""
    from equity.collect import clock

    for r in rows:
        if r.get("state") and r.get("recorded_on"):
            c = clock(r["state"], r["recorded_on"], as_of or datetime.now(UTC).date())
            r.update({k: c[k] for k in ("enforce_until", "enforce_days_left", "lien_until",
                                        "lien_days_left")})  # fmt: skip
            r["sol_statute"] = c["statute"]
    return rows


def judgments(
    con: duckdb.DuckDBPyConnection,
    state: str | None = None,
    min_amount: float | None = None,
    creditor_type: str | None = None,
    grades: Iterable[str] = ("A",),
    on_parcel_only: bool = False,
    limit: int = 25,
    kinds: Iterable[str] | None = None,
    include_satisfied: bool = False,
    hide_expired: bool = False,
    as_of: date | None = None,
    collect_grades: Iterable[str] | None = None,
    min_value: float | None = None,
) -> list[dict[str, Any]]:
    """Open judgments backed by the debtor's property, best recoverable first, then largest:
    the stored judgments table (search_index.store_judgments: recorded judgment liens of
    leads) and court_judgments (court cases matched to owners by name, equity.court_judgments),
    with creditor and its type, age and years left, the statute dates (add_clock), senior debt
    itemized, value basis and year, homestead, transfers, bankruptcy, gate and death flags,
    and refs. kinds filters debt_kind (court_judgment: court money judgments only). A court
    judgment whose docket records a satisfaction or a vacatur is left out unless
    include_satisfied (the answers: released or satisfied liens stay off the lead list). Leads
    are flagged, never dropped (answers Q4, Q10, Q14): a judgment past its last day to enforce
    (add_clock, as of as_of or today), in bankruptcy, assigned, on a homestead or failing any
    other check is kept and carries the flag; hide_expired is an opt-in search setting. Each
    row carries its collect grade and checklist (equity.collect_grade, a DRAFT search
    setting). With collect_grades None (the default) every grade is kept, F included, and only
    rows the record says are not a live money judgment are left out (not a money judgment at
    all, or a dismissed case: _not_live); a given collect_grades keeps exactly those grades.
    Restricted kinds and
    names on a suppression list are left out. Raises
    LookupError when the index has no judgments table (compact builds it). min_amount and
    min_value (parcel value) are search settings: a row whose amount or value is not in the
    source is left out by them, never assumed to meet them."""
    from equity.collect import without_unjoined

    src = judgments_from(con)
    conds, params = [f"grade IN {_in(str(g).upper() for g in grades)}"], list[Any]()
    if state:
        conds.append("state = ?")
        params.append(state.upper())
    if min_amount is not None:
        conds.append("amount >= ?")
        params.append(min_amount)
    if min_value is not None:
        conds.append("parcel_value >= ?")
        params.append(min_value)
    if creditor_type:
        conds.append("creditor_type = ?")
        params.append(creditor_type)
    if on_parcel_only:
        conds.append("parcel_uid IS NOT NULL")
    if kinds:
        conds.append(f"debt_kind IN {_in(kinds)}")
    if not include_satisfied and "court_judgments" in src:
        conds.append("satisfied_on IS NULL AND vacated_on IS NULL")
    where = " AND ".join(conds) + not_restricted("source_id")
    keys = suppression_keys()
    wanted = {g.upper() for g in collect_grades} if collect_grades is not None else set()
    # its own cursor: the collect grade queries con between batches
    cur = con.cursor().execute(f"""
        SELECT * FROM {src} WHERE {where}
        ORDER BY recoverable DESC NULLS LAST, amount DESC NULLS LAST,
                 parcel_value DESC NULLS LAST, judgment_ref""", params)  # noqa: S608  # fmt: skip
    cols = [d[0] for d in cur.description]
    out: list[dict[str, Any]] = []
    # a batch is graded whole, and each needs its parcels' owners: little more than is shown,
    # then more at a time when a filter leaves few of them
    size = max(limit, 25)
    while len(out) < limit and (rows := cur.fetchmany(size)):
        size = min(size * 4, 500)
        batch = add_clock([r for r in (dict(zip(cols, row, strict=True)) for row in rows)
                           if not suppressed(r["debtor_name"], keys)], as_of)  # fmt: skip
        batch = [r for r in batch if not hide_expired or (r.get("enforce_days_left") or 0) >= 0]
        flag_creditor_is_debtor(con, batch)
        batch = without_unjoined(con, batch)
        out += [r for r in add_collect_grade(con, batch)
                if (r["collect_grade"] in wanted if wanted else not _not_live(r))]  # fmt: skip
    return add_case_links(con, label_amounts(out[:limit]))


# Instrument references that make two recorded judgments one claim: a correction or a
# re-recording of a judgment records the same debt again, never a second one.
SAME_CLAIM_REFS = ("corrects", "re_records")


def other_grades(con: duckdb.DuckDBPyConnection, state: str, grades: str) -> str:
    """What the judgment tables hold for a state in the grades not asked for: an empty answer
    otherwise reads as no judgments at all."""
    where, params = "", list[Any]()
    if state.upper() != "ALL":
        where, params = "AND state = ?", [state.upper()]
    held = {str(g): int(n) for g, n in con.execute(f"""
        SELECT coalesce(grade, 'none'), count(*) FROM {judgments_from(con)}
        WHERE true {where} {not_restricted("source_id")} GROUP BY 1 ORDER BY 1
    """, params).fetchall() if str(g) not in grades.upper()}  # noqa: S608  # fmt: skip
    return ("not shown, by grade: " + ", ".join(f"{g} {n:,}" for g, n in held.items())
            + " (none = no owner matched)" if held
            else "no judgments are held for it in any other grade")  # fmt: skip


def label_amounts(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each judgment row's amount_label: 'actual' when its source states an amount, with
    amount_basis naming where (a court row's judgment, judgment_terms or docket_text; a
    recorded row's 'recorded_index', the amount on the recorded instrument's index entry), or
    'unknown' when the source states none. No amount is estimated (Trey's Q11)."""
    for r in rows:
        if r.get("amount") is None:
            r["amount_label"], r["amount_basis"] = "unknown", None
        else:
            r["amount_label"] = "actual"
            r["amount_basis"] = r.get("amount_basis") or "recorded_index"
    return rows


def _claims_listed(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """One row per claim, by judgment_ref. The debtors of a case filed for several (court rows:
    judgment_uids, the judgments that name the row's debtor) are one claim only when they share
    a judgment; further claims under one ref are keyed ref#judgment_uid. A debtor who owes the
    judgments of several listed claims adds none: their judgments are counted already."""
    groups: dict[str, list[tuple[set[str], dict[str, Any]]]] = defaultdict(list)
    for r in sorted(rows, key=lambda r: (len(r.get("judgment_uids") or []),
                                         sorted(map(str, r.get("judgment_uids") or [])),
                                         -float(r["amount"] or 0))):  # fmt: skip
        uids, claims = {str(u) for u in r.get("judgment_uids") or []}, groups[r["judgment_ref"]]
        held = [n for n, (had, _row) in enumerate(claims) if not uids or not had or uids & had]
        if not held:
            claims.append((uids, r))
        elif len(held) == 1:
            had, row = claims[held[0]]
            claims[held[0]] = (had | uids, max(row, r, key=lambda m: float(m["amount"] or 0)))
    return {(ref if len(found) == 1 else f"{ref}#{min(uids)}"): row
            for ref, found in groups.items() for uids, row in found}  # fmt: skip


def judgment_totals(con: duckdb.DuckDBPyConnection,
                    rows: list[dict[str, Any]]) -> dict[str, Any]:  # fmt: skip
    """Headline totals over judgment rows (as judgments() returns them, so over the rows
    shown), each claim counted once. Rows with one judgment_ref are one claim (a judgment
    listed for several leads or parcels), unless its debtors owe separate judgments filed under
    one case number (judgment_uids), which are a claim each (a debtor who owes several of them
    counts at the largest, so the total is a floor). A recorded judgment that corrects
    or re-records another listed one (instrument_refs SAME_CLAIM_REFS, same source) joins its
    claim. A
    claim's amount is that of its latest-recorded member that states one; a claim no member
    of which states an amount is counted in claims_amount_unknown and never valued. A
    recorded judgment tied to a court case (case_links: the case number its index prints, or
    the court naming it as its judgment's lien instrument) joins that case's court judgment
    row when one is listed, and two recorded judgments tied to one case join when the case
    has exactly one judgment in the index (judgment_ids), so an abstract and the judgment it
    abstracts count once. merge_basis says, per merged row, which rule joined it."""
    label_amounts(rows)
    by_ref = _claims_listed(rows)
    parent = {ref: ref for ref in by_ref}

    def root(ref: str) -> str:
        while parent[ref] != ref:
            parent[ref] = parent[parent[ref]]
            ref = parent[ref]
        return ref

    basis_of: dict[str, str] = {}

    def join(a: str, b: str, why: str) -> None:
        ra, rb = root(a), root(b)
        if ra != rb:
            parent[ra] = rb
            basis_of.setdefault(a, why)
            basis_of.setdefault(ra, why)

    uid = {(r["source_id"], r["judgment_ref"][len(r["source_id"]) + 1 :]): ref
           for ref, r in by_ref.items() if r.get("debt_kind") != "court_judgment"}  # fmt: skip
    if uid and _has(con, "instrument_refs"):
        sql = f"""SELECT source_id, from_uid, to_uid FROM instrument_refs
                  WHERE ref_type IN {_in(SAME_CLAIM_REFS)}
                    AND source_id IN {_in({sid for sid, _ in uid})}"""  # noqa: S608
        for sid, a, b in con.execute(sql).fetchall():
            if (sid, a) in uid and (sid, b) in uid:
                join(uid[(sid, a)], uid[(sid, b)], "same_claim_ref")
    links = {k: by_ref[ref]["linked_cases"] for k, ref in uid.items()
             if "linked_cases" in by_ref[ref]}  # fmt: skip
    if len(links) < len(uid):
        links |= case_links(con, [k for k in uid if k not in links])
    by_case: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for key, cases in links.items():
        for c in cases:
            by_case[c["case_ref"]].append((uid[key], c["link"]))
    single = _single_judgment_cases(con, by_case)
    court: dict[str, list[str]] = defaultdict(list)
    for listed, row in by_ref.items():
        court[row["judgment_ref"]].append(listed)
    for case_ref, linked in sorted(by_case.items()):
        first = min(ref for ref, _link in linked)
        for ref, link in sorted(linked):
            if mine := court.get(case_ref):  # the case's own court judgment rows are listed
                # of several, the one nearest in amount: never one more claim beside them
                owed = float(by_ref[ref]["amount"] or 0)
                join(ref, min(mine, key=lambda k: (abs(float(by_ref[k]["amount"] or 0) - owed), k)),
                     link)  # fmt: skip
            elif case_ref in single and ref != first:
                join(ref, first, link)
    claims: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ref in sorted(by_ref):
        claims[root(ref)].append(by_ref[ref])
    total, unknown = 0.0, 0
    basis: defaultdict[str, int] = defaultdict(int)
    for members in claims.values():
        stated = [m for m in members if m["amount"] is not None]
        if not stated:
            unknown += 1
            continue
        last = max(stated, key=lambda m: (str(m.get("recorded_on") or ""), m["judgment_ref"]))
        total += float(last["amount"])
        basis[last["amount_basis"]] += 1
    return {"rows": len(rows), "claims": len(claims),
            "claims_with_amount": len(claims) - unknown, "amount_total": total,
            "claims_amount_unknown": unknown, "amount_basis": dict(sorted(basis.items())),
            "merged": sorted(ref for ref in by_ref if root(ref) != ref),
            "merge_basis": dict(sorted(basis_of.items()))}  # fmt: skip


def _single_judgment_cases(con: duckdb.DuckDBPyConnection,
                           cases: Iterable[str]) -> set[str]:  # fmt: skip
    """The case refs (source_id:case_uid) that hold exactly one judgment in judgment_ids."""
    refs = {c for c in cases if ":" in c}
    if not refs or not _has(con, "judgment_ids"):
        return set()
    rows = con.execute(f"""
        SELECT source_id || ':' || case_uid FROM judgment_ids
        WHERE case_uid IN {_in(c.split(":", 1)[1] for c in refs)}
        GROUP BY source_id, case_uid HAVING count(DISTINCT judgment_uid) = 1""").fetchall()  # noqa: S608
    return {str(r[0]) for r in rows} & refs


def flag_creditor_is_debtor(con: duckdb.DuckDBPyConnection, rows: list[dict[str, Any]]) -> None:
    """Flag a record whose creditor and debtor cannot be told apart: one of its creditors has
    the debtor's name key (two or more words; the matcher's name_key). Flagged, never dropped
    and never resolved by guessing which side is which (the buyer's answers Q20)."""
    names = {str(n) for r in rows for n in [r.get("debtor_name"), *(r.get("creditors") or [])]
             if n}  # fmt: skip
    keys = dict(con.execute("SELECT n, name_key(n) FROM unnest(?::VARCHAR[]) t(n)",
                            [sorted(names)]).fetchall()) if names else {}  # fmt: skip
    for r in rows:
        own = keys.get(str(r.get("debtor_name") or ""))
        r["creditor_is_debtor"] = (
            bool(own)
            and len(str(own).split()) >= 2
            and any(keys.get(str(c)) == own for c in r.get("creditors") or [])
        )


def _not_live(r: dict[str, Any]) -> bool:
    """The record itself says the row is not a live money judgment: its money_judgment check
    fails (a tax suit, foreclosure, eviction, administrative fine ...) or its case was
    dismissed (config/collect_grade.yaml dismissed_status). Satisfactions are handled by
    include_satisfied; every other failed check is a flag on a lead, never a reason to drop
    it."""
    from equity.collect_grade import rubric

    if any(c["check"] == "money_judgment" and c["status"] == "fail"
           for c in r.get("collect_checks") or []):  # fmt: skip
        return True
    status = str(r.get("case_status") or "")
    return bool(status) and re.search(rubric()["dismissed_status"], status, re.I) is not None


def obligor_text(o: Mapping[str, Any]) -> str:
    """'ANN DOE (principal, liability unknown, released 2026-08-03) src:id' for one obligor."""
    bits = [str(o.get("role") or "role not recorded")]
    if o.get("liability"):
        bits.append(f"liability {o['liability']}")
    if o.get("released_on"):
        bits.append(f"released {o['released_on']}")
    return f"{o.get('name')} ({', '.join(bits)}) {o.get('ref')}"


def _print_judgments(rows: list[dict[str, Any]], totals: dict[str, Any] | None = None) -> None:
    if totals is not None:
        print(
            f"{totals['claims']} claims in {totals['rows']} rows: "
            f"{totals['claims_with_amount']} with stated amounts, "
            f"{_money(totals['amount_total']) or '$0'} counted once; "
            f"{totals['claims_amount_unknown']} amounts unknown"
        )
    for r in rows:
        seniors = len(r["senior_items"] or [])
        print(
            f"{_money(r['recoverable']) or 'unknown':>10} recoverable  {r['grade']} "
            f"{r['grade_rule']}  {r['debtor_name']}  [{r['state']}]"
        )
        print(
            f"     {r['doc_type']} {r['recorded_on']} {_money(r['amount'])} "
            f"held by {', '.join(r['creditors'] or ['?'])} ({r['creditor_type']}); "
            f"{r['years_left'] if r['years_left'] is not None else '?'} yrs left; "
            f"enforce until {r.get('enforce_until') or '?'}, lien until "
            f"{r.get('lien_until') or '?'}"
        )
        if r.get("case_number"):
            print(
                f"     case {r['court_id']} {r['case_number']} ("
                f"{' / '.join(str(r[k]) for k in ('case_type', 'nature_of_suit') if r.get(k))}"
                f"; {r.get('case_status') or ''}); amount from {r.get('amount_basis')}"
            )
        if r.get("obligors"):
            print("     owed by " + "; ".join(obligor_text(o) for o in r["obligors"]))
        for c in r.get("linked_cases") or []:
            print(
                f"     court case {c['case_ref']} {c.get('case_number') or ''} "
                f"({c['link']}, {c['link_ref']}){_court_land_line(c.get('court_land'))}"
            )
        if r.get("recorded_documents"):
            print("     recorded " + "; ".join(
                f"{d.get('doc_type') or '?'} {d.get('recorded_on') or '?'} {d['ref']} "
                f"({d['link']})" for d in r["recorded_documents"]))  # fmt: skip
        if r.get("court_land"):
            print(f"    {_court_land_line(r['court_land'])}")
        if r.get("partial_satisfied_on"):
            print(f"     partly satisfied {r['partial_satisfied_on']}: "
                  f"{r.get('partial_satisfaction_text') or ''}")  # fmt: skip
        elif r.get("partial_satisfaction_text"):  # an ending that does not count, and why
            print(f"     still standing: {r['partial_satisfaction_text']}")
        print(
            f"     parcel {r['parcel_uid'] or '-'}: {_money(r['parcel_value']) or '?'} "
            f"{r['value_basis'] or ''} {r['value_tax_year'] or ''}; "
            + (
                f"can't tell what is ahead: {r['land_why']}; "
                if r.get("land_why")
                else f"{seniors} senior ({_money(r['senior_known']) or '$0'}"
                f"{', ' + str(r['senior_unknown']) + ' unknown' if r['senior_unknown'] else ''}); "
                f"deeds after {r['deeds_after_debt']}; "
            )
            + f"homestead {r['homestead']}; "
            f"name records {r['name_records_in_state']}"
        )
        if r.get("collect_grade"):
            draft = " DRAFT" if r.get("collect_rubric") != "approved" else ""
            fails = [c["check"] + ": " + c["fact"] for c in r["collect_checks"]
                     if c["status"] == "fail"]  # fmt: skip
            print(
                f"     collect grade {r['collect_grade']}{draft}; "
                + (f"fails {'; '.join(fails)}; " if fails else "")
                + f"missing {', '.join(r['collect_missing']) or 'nothing'}"
            )
        print(f"     -> {r['judgment_ref']}  debtor {r['debtor_ref']}")


def _court_land_line(entries: list[dict[str, Any]] | None) -> str:
    """'; satisfied court 2025-01-10 / recorded none loaded; renewed court 2025-05-01 /
    recorded none loaded' over a case's court_land entries (court_land_facts)."""
    out = ""
    for f in entries or []:
        sat, ren = f.get("satisfaction"), f.get("renewals")
        if sat:
            out += (f"; satisfied court {sat.get('court_satisfied_on') or 'none loaded'} / "
                    f"recorded {sat.get('land_satisfied_on') or 'none loaded'}")  # fmt: skip
        if ren:
            court = ", ".join(ren.get("court_renewal_dates") or []) or "none loaded"
            land = ", ".join(ren.get("land_renewal_dates") or []) or "none loaded"
            out += f"; renewed court {court} / recorded {land}"
    return out


def docket_search(
    con: duckdb.DuckDBPyConnection, query: str, state: str | None = None, limit: int = 25
) -> list[dict[str, Any]]:
    """Docket entries whose text matches the words (BM25 over docket_text, English stemming:
    "garnishment" finds "garnishments"), best first, with the case and its parties. Raises
    LookupError when the index has no docket text index (search_index compact builds it)."""
    from equity.search_index import load_fts

    if not _has(con, "docket_text"):
        raise LookupError("no docket text index: run `search_index compact --only docket_fts`")
    load_fts(con)
    hide = not_restricted("t.source_id")
    st = "AND s.state = ?" if state else ""
    rows = _rows(con, f"""
        SELECT score, t.source_id, t.case_uid, t.entry_no, t.entry_date, t.text, s.state
        FROM (SELECT *, fts_main_docket_text.match_bm25(doc_id, ?) AS score FROM docket_text) t
        JOIN sources s USING (source_id)
        WHERE score IS NOT NULL {hide} {st}
        ORDER BY score DESC, t.source_id, t.case_uid, t.entry_no LIMIT ?
    """, [query, *([state.upper()] if state else []), limit])  # noqa: S608  # fmt: skip
    cases = {r["case_uid"] for r in rows}
    meta = {(r["source_id"], r["case_uid"]): r for r in _rows(con, f"""
        SELECT source_id, case_uid, case_number, court_id, case_type, nature_of_suit, filed_on,
               status
        FROM cases WHERE case_uid IN {_in(cases)}""", [])} if cases else {}  # noqa: S608  # fmt: skip
    parties = _rows(con, f"""
        SELECT source_id, case_uid, party_id, role FROM case_parties
        WHERE case_uid IN {_in(cases)}""", []) if cases else []  # noqa: S608  # fmt: skip
    who = names_by_party(con, [(p["source_id"], p["party_id"]) for p in parties])
    for r in rows:
        r.update(meta.get((r["source_id"], r["case_uid"]), {}))
        r["parties"] = [f"{who.get((p['source_id'], p['party_id']))} ({p['role']})"
                        for p in parties if (p["source_id"], p["case_uid"])
                        == (r["source_id"], r["case_uid"])]  # fmt: skip
        r["case_ref"] = f"{r['source_id']}:{r['case_uid']}"
    return rows


def names_by_party(con: duckdb.DuckDBPyConnection, records: Iterable[tuple[str, str]]
                   ) -> dict[tuple[str, str], str]:  # fmt: skip
    """Printed names of (source_id, party_id) records (_named: party_names first)."""
    return {(r["source_id"], r["party_id"]): str(r["raw_name"])
            for r in _named(con, records, "source_id, party_id, raw_name")}  # fmt: skip


def addresses_by_id(con: duckdb.DuckDBPyConnection, ids: Iterable[str | None]
                    ) -> dict[str, dict[str, Any]]:  # fmt: skip
    """Address rows by literal id (addresses is sorted by address_id: a few blocks). Point
    lookups use this instead of joining addresses, which makes DuckDB build a hash table over
    all of it (134M rows: gigabytes of memory)."""
    keys = {i for i in ids if i}
    if not keys:
        return {}
    cols = "address_id, line1, city, state, zip5, street_norm(line1) AS street"
    sql = f"SELECT {cols} FROM addresses WHERE {by_key(con, 'addresses', 'address_id', keys)}"  # noqa: S608
    rows = _rows(con, sql, [])
    return {r["address_id"]: r for r in rows}


def pair_names(con: duckdb.DuckDBPyConnection, refs: Iterable[str]
               ) -> dict[tuple[str, str], dict[str, Any]]:  # fmt: skip
    """The name rows grade_pair reads, for many records in one pass over names (which is
    sorted by name_key, not party_id: each lookup by party scans it)."""
    pairs = {(a, b) for a, _, b in (r.partition(":") for r in refs)}
    cols = "source_id, party_id, name_key, name_flag, address_id, name_suffix(raw_name) AS suffix"
    rows = _named(con, pairs, cols)
    addr = addresses_by_id(con, (r["address_id"] for r in rows))
    for r in rows:
        r["zip5"] = addr.get(r["address_id"], {}).get("zip5")
    return {(r["source_id"], r["party_id"]): r for r in rows}


def grade_pair(
    con: duckdb.DuckDBPyConnection,
    debtor_ref: str,
    owner_ref: str,
    names: dict[tuple[str, str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """The identity grade for one debtor record and one owner record, by the matcher's rules
    in order (equity.matching.resolve; CLAUDE.md), with the evidence behind it:

      A lien_names_parcel  a debt document or mortgage the debtor owes on is recorded
                           against a parcel the owner record owns (never one they hold as
                           creditor, nor a deed)
      A matcher_auto       the matcher linked the two automatically
      A name_address       same name_key and the debtor's address is the owner's mailing
                           address or the owned parcel's property address
      B matcher_review     the matcher linked them for review
      B name_zip           same name_key and ZIP
      C name_only          same name_key only
      reject               either record is from a restricted debt kind (restricted_record),
                           different names, conflicting generational suffixes (JR vs SR:
                           name_key drops them, so a father and a son share one), or either
                           name is flagged (name_flag)"""
    if restricted_ref(debtor_ref) or restricted_ref(owner_ref):
        return {"grade": "reject", "rule": "restricted_record", "evidence": []}
    d_src, _, d_pid = debtor_ref.partition(":")
    o_src, _, o_pid = owner_ref.partition(":")
    rows = names if names is not None else pair_names(con, (debtor_ref, owner_ref))
    d, o = rows.get((d_src, d_pid)), rows.get((o_src, o_pid))
    if d is None or o is None:
        gone = [ref for ref, row in ((debtor_ref, d), (owner_ref, o)) if row is None]
        return {"grade": "reject", "rule": "not_found",
                "evidence": [f"no party {ref} in this index" for ref in gone]}  # fmt: skip
    owned = {str(r[0]) for r in con.execute(
        "SELECT parcel_uid FROM owners WHERE source_id = ? AND party_id = ?", [o_src, o_pid]
    ).fetchall()}  # fmt: skip
    # Only a debt or loan the party owes: a creditor's lien on a parcel, or a seller's deed of
    # it, says nothing about whether they are its owner.
    liened = {str(r[0]): str(r[1]) for r in con.execute(f"""
        SELECT x.parcel_uid, x.instrument_uid FROM instrument_parties ip
        JOIN instrument_parcels x USING (source_id, instrument_uid)
        JOIN instruments i USING (source_id, instrument_uid)
        WHERE ip.source_id = ? AND ip.party_id = ? AND x.parcel_uid IN {_in(owned)}
          AND ip.role IN {_in(OWING_ROLES)}
          AND i.doc_type IN {_in((*DEBT_TYPES, "MORTGAGE", "DEED_OF_TRUST"))}
    """, [d_src, d_pid]).fetchall()} if owned else {}  # noqa: S608  # fmt: skip
    if liened:
        uid = sorted(liened)[0]
        return {"grade": "A", "rule": "lien_names_parcel",
                "evidence": [f"{d_src}:{liened[uid]} is recorded against {uid}, owned by "
                             f"{owner_ref}"]}  # fmt: skip
    links = con.execute(
        "SELECT decision, rule_id FROM m_matches WHERE debtor_party_id = ? AND owner_party_id = ?",
        [d_pid, o_pid]).fetchall()  # fmt: skip
    if any(dec == "auto" for dec, _r in links):
        rule = next(r for dec, r in links if dec == "auto")
        return {"grade": "A", "rule": "matcher_auto", "evidence": [f"matcher rule {rule}"]}
    for r in (d, o):
        if r["name_flag"]:
            return {"grade": "reject", "rule": f"flag_{r['name_flag']}", "evidence": []}
    if d["suffix"] and o["suffix"] and d["suffix"] != o["suffix"]:
        why = f"debtor suffix {d['suffix']}, owner suffix {o['suffix']}"
        return {"grade": "reject", "rule": "suffix_conflict", "evidence": [why]}
    if d["name_key"] != o["name_key"]:
        if links:
            return {"grade": "B", "rule": "matcher_review", "evidence": [f"matcher {links[0][1]}"]}
        return {"grade": "reject", "rule": "different_names", "evidence": []}
    situs = {str(r[0]) for r in con.execute(f"""
        SELECT situs_address_id FROM parcels WHERE source_id = ? AND parcel_uid IN {_in(owned)}
          AND situs_address_id IS NOT NULL""", [o_src]).fetchall()} if owned else set()  # noqa: S608  # fmt: skip
    if d["address_id"] and (d["address_id"] == o["address_id"] or d["address_id"] in situs):
        where = "mailing" if d["address_id"] == o["address_id"] else "property"
        return {"grade": "A", "rule": "name_address",
                "evidence": [f"same name_key and the debtor's address is the owner's {where} "
                             f"address ({d['address_id']})"]}  # fmt: skip
    if links:
        return {"grade": "B", "rule": "matcher_review", "evidence": [f"matcher {links[0][1]}"]}
    if d["zip5"] and d["zip5"] == o["zip5"]:
        return {
            "grade": "B",
            "rule": "name_zip",
            "evidence": [f"same name_key and ZIP {d['zip5']}"],
        }
    return {"grade": "C", "rule": "name_only", "evidence": [f"same name_key {d['name_key']!r}"]}


def benchmark(
    con: duckdb.DuckDBPyConnection, n: int = 50, seed: int = 7, top: int = 10
) -> dict[str, Any]:
    """Recall and latency on real names. Samples n indexed person-or-unknown names of 2+
    words with letters (repeatably), searches each as written and with one typo (a letter
    dropped from its longest word), and reports how often the sampled name comes back in the
    top results (name_recall) and how often the sampled record itself does (record_recall:
    lower when many records share one name)."""
    import time

    sample = _rows(con, f"""
        SELECT * FROM (
            SELECT source_id, party_id, raw_name, name_key FROM names
            WHERE party_kind <> 'org' AND len(string_split(name_key, ' ')) >= 2
              AND regexp_matches(name_key, '[A-Z]{{3}}') AND length(name_key) >= 8)
        USING SAMPLE reservoir({int(n)} ROWS) REPEATABLE ({int(seed)})
    """, [])  # noqa: S608  # fmt: skip
    out: dict[str, Any] = {"queries": len(sample)}
    for variant in ("as_written", "one_typo"):
        names, records, times = 0, 0, []
        for r in sample:
            q = r["raw_name"]
            if variant == "one_typo":
                longest = max(r["name_key"].split(" "), key=len)
                q = r["name_key"].replace(longest, longest[:2] + longest[3:], 1)
            t0 = time.perf_counter()
            hits = search(con, q, limit=top)
            times.append(time.perf_counter() - t0)
            names += any(h.name_key == r["name_key"] for h in hits)
            records += any((h.source_id, h.party_id) == (r["source_id"], r["party_id"])
                           for h in hits)  # fmt: skip
        times.sort()
        k = len(sample) or 1
        out[variant] = {
            "name_recall": round(names / k, 3),
            "record_recall": round(records / k, 3),
            "p50_s": round(times[len(times) // 2], 3) if times else None,
            "p95_s": round(times[min(len(times) - 1, int(len(times) * 0.95))], 3)
            if times else None,
        }  # fmt: skip
    return out


def _money(x: float | None) -> str:
    return "" if x is None else f"${x:,.0f}"


def _print_hits(hits: list[Hit]) -> None:
    for h in hits:
        bits = [f"{h.parcels} parcels {_money(h.parcel_value)}".strip() if h.parcels else "",
                f"{h.debts} debts {_money(h.debt_amount)}".strip() if h.debts else "",
                f"{h.cases} cases" if h.cases else "",
                f"{h.judgments} court judgments entered {_money(h.judgment_amount)}".strip()
                if h.judgments
                else "",
                f"{h.businesses} business roles" if h.businesses else "",
                f"{h.officers} officers" if h.officers else "",
                f"{h.same_name} records of this name" if h.same_name > 1 else ""]  # fmt: skip
        links = "; ".join(b for b in bits if b) or "no links"
        print(f"{h.score:.2f} {h.rule:9} {h.raw_name}  [{h.state}] {h.address or ''}")
        print(f"     {links}  -> --show {h.ref}")
        if h.change:
            print(f"     {h.change}" if h.rule == "case_number" else f"     read as: {h.change}")
        marks = [f"matcher {h.matcher}" if h.matcher else "",
                 "bankruptcy flag" if h.bankruptcy else "",
                 f"gate {h.gate}" if h.gate else "",
                 "DECEASED FLAG (death list)" if h.deceased else ""]  # fmt: skip
        if any(marks):
            print("     " + "; ".join(m for m in marks if m))


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser(prog="equity.search")
    ap.add_argument("name", nargs="?")
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    ap.add_argument("--state")
    ap.add_argument("--kind", choices=("person", "org", "unknown", "business"))
    ap.add_argument("--limit", type=int, default=25)
    ap.add_argument("--address")
    ap.add_argument("--docket", metavar="WORDS", help="full-text search of docket entries")
    ap.add_argument("--judgments", metavar="STATE", help="ranked open judgments (ALL: any state)")
    ap.add_argument(
        "--judgment",
        metavar="JUDGMENT_REF",
        help="one judgment's collectability sheet (clock, state law, owners)",
    )
    ap.add_argument("--min-amount", type=float)
    ap.add_argument("--min-value", type=float, help="with --judgments: minimum parcel value")
    ap.add_argument(
        "--totals",
        action="store_true",
        help="with --judgments --json: {totals, rows}, each claim counted once",
    )
    ap.add_argument("--grades", default="A", help="with --judgments: grades, e.g. ABC")
    ap.add_argument(
        "--court-only", action="store_true", help="with --judgments: court money judgments only"
    )
    ap.add_argument(
        "--collect-grades",
        help="with --judgments: keep only these collect grades (e.g. ABCD); default every "
        "grade, failed checks shown as flags",
    )
    ap.add_argument(
        "--hide-expired",
        action="store_true",
        help="with --judgments: leave out judgments past their last day to enforce "
        "(shown, flagged, by default)",
    )
    ap.add_argument("--creditor-type", choices=("government", "private", "unknown"))
    ap.add_argument("--zip")
    ap.add_argument("--city")
    ap.add_argument("--show", help="source_id:party_id from a search hit")
    ap.add_argument("--network", help="source_id:party_id: walk its links outward")
    ap.add_argument("--grade", nargs=2, metavar=("DEBTOR_REF", "OWNER_REF"),
                    help="identity grade for a debtor record and an owner record")  # fmt: skip
    ap.add_argument("--parcel", help="parcel_uid, or the parcel id as the county prints it")
    ap.add_argument(
        "--as-of",
        type=date.fromisoformat,
        help="with --parcel: owners on this date; with --judgment(s): days count to it",
    )
    ap.add_argument(
        "--nearest",
        type=int,
        metavar="K",
        help="with --parcel: how many nearest parcels to list (config/parcel_context.yaml k)",
    )
    ap.add_argument(
        "--category",
        metavar="ID",
        help="records in an opportunity category (--categories lists them)",
    )
    ap.add_argument("--categories", action="store_true", help="list the opportunity categories")
    ap.add_argument("--name", dest="cat_name", help="with --category: only this name")
    ap.add_argument("--hops", type=int, default=2)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--bench", type=int, metavar="N", help="recall and latency on N names")
    args = ap.parse_args(argv)
    con = connect(args.db, read_only=True)
    out: Any
    if args.categories or args.category:
        from equity import opportunities

        if args.categories:
            out = opportunities.list_categories()
        else:
            try:
                out = opportunities.category_rows(con, args.category, args.state, args.cat_name,
                                                  args.limit)  # fmt: skip
            except LookupError as e:
                print(e, file=sys.stderr)
                return 1
            if not args.json:
                opportunities.print_rows(out)
                return 0
    elif args.grade:
        out = grade_pair(con, *args.grade)
    elif args.parcel:
        out = show_parcel(con, args.parcel, args.as_of, args.nearest)
    elif args.bench:
        out = benchmark(con, args.bench)
    elif args.network:
        out = network(con, args.network, args.hops)
    elif args.show and ":business:" in args.show:
        out = show_business(con, args.show)
        if out is None:
            print(f"no business {args.show}", file=sys.stderr)
            return 1
    elif args.show:
        out = show(con, args.show)
        if out is None:
            print(f"no party {args.show}", file=sys.stderr)
            return 1
        out = asdict(out)
    elif args.address:
        out = address_search(con, args.address, args.zip, args.city, args.limit)
    elif args.judgment:
        from equity.collect import judgment_sheet, print_sheet

        try:
            sheet = judgment_sheet(con, args.judgment, args.as_of)
        except LookupError as e:
            print(e, file=sys.stderr)
            return 1
        if sheet is None:
            print(f"no judgment {args.judgment}", file=sys.stderr)
            return 1
        if not args.json:
            print_sheet(sheet)
            return 0
        out = sheet
    elif args.judgments:
        try:
            rows = judgments(con, None if args.judgments.upper() == "ALL" else args.judgments,
                             args.min_amount, args.creditor_type, tuple(args.grades.upper()),
                             limit=args.limit,
                             kinds=("court_judgment",) if args.court_only else None,
                             hide_expired=args.hide_expired, as_of=args.as_of,
                             min_value=args.min_value,
                             collect_grades=(tuple(args.collect_grades.upper())
                                             if args.collect_grades else None))  # fmt: skip
        except LookupError as e:
            print(e, file=sys.stderr)
            return 1
        if not args.json:
            _print_judgments(rows, judgment_totals(con, rows))
            if not rows:
                print(other_grades(con, args.judgments, args.grades))
            return 0
        out = {"totals": judgment_totals(con, rows), "rows": rows} if args.totals else rows
    elif args.docket:
        try:
            out = docket_search(con, args.docket, args.state, args.limit)
        except LookupError as e:
            print(e, file=sys.stderr)
            return 1
    elif args.name:
        hits = search(con, args.name, args.state, args.kind, args.limit)
        if not args.json:
            _print_hits(hits)
            if len(hits) == args.limit:
                print(f"the best {args.limit}: there may be more, ask with --limit or --state")
            return 0
        out = [asdict(h) | {"ref": h.ref} for h in hits]
    else:
        ap.error("give a name, --address or --show")
    print(json.dumps(out, indent=2, default=str))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
