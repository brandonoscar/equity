"""Tie payoffs (satisfactions) that name no lot and cite nothing to the loans they pay, from the
parties alone (exact rules, no AI).

Hernando County (FL) prints a lot on most mortgages but on few satisfactions, and never says
which mortgage a satisfaction pays. equity.matching.release_links needs both papers on one lot,
so those payoffs reach no loan and every paid loan looks open. This module reads the whole
county index instead of one lot.

The names alone are not enough. An index that starts in 2024 holds the payoffs of loans made
years before it: cut to such a window, Putnam County's citations show that a payoff sharing a
loan's borrower and lender pays that loan about half the time (docs/county_payoffs.md). The rest
pay an older loan from the same lender. So a payoff closes a loan only with these signs too:

  1. one source; the loan recorded on or before the payoff; neither side tied by a citation;
     when both papers name lots, they share one;
  2. the same borrowers: every borrower name on one is on the other (name_key, 2+ words);
  3. the payoff's releasing party is the loan's lender, or the new lender of a recorded
     assignment from that borrower's loan: an assignment that cites the loan, or one naming the
     loan's borrower (on either side: some clerks index it beside the new lender) and, on its
     giving side, its lender (or MERS, when the loan names MERS).
     MERS as the only releasing party never closes a loan here: it stands for every lender;
  4. the loan was at least SETTLE_DAYS old. A payoff recorded sooner usually pays the loan that
     this one replaced;
  5. the borrower bought within PURCHASE_DAYS of the loan (so it replaced no older loan on that
     property), or sold or took a newer loan within EXIT_DAYS of the payoff (so there is a
     reason this loan was paid); that deed or loan is on this loan's lot when both name lots;
  6. the payoff could not as well pay another lien: a judgment, lien or tax lien of that debtor
     and creditor recorded on or before it.

A pair that shares a borrower and a possible lender but misses one of 2 to 6 is a doubt: it
closes nothing, and it keeps the payoff from being pinned on another loan. Groups are settled by
release_links.resolve: one payoff per loan, one loan per payoff, and a loan is called paid only
when every pairing gives it the same payoff. No date ever picks between two loans.

Inputs, as tables on the connection:
  cp_docs(instrument_uid, source_id, doc_type, recorded_on)
      doc_type MORTGAGE, RELEASE, ASSIGNMENT, DEED or LIEN (another lien a payoff could pay)
  cp_names(instrument_uid, role, k)
      role borrower, lender (either side of a MORTGAGE, RELEASE or LIEN), assignor, assignee,
      grantor or grantee
  cp_suffix(instrument_uid, k, sfx)      optional: the suffix a borrower prints (JR, SR ...)
  cp_lots(instrument_uid, lot_uid)       lots, where a paper names them
  cp_cited(from_uid, to_uid)             citations from payoffs: both sides are settled
  cp_assigns(assignment_uid, mortgage_uid)  assignments that cite the loan
  cp_weak(instrument_uid)                optional: releases that may pay a loan but close none

Output: cp_link(mortgage_uid, status, release_uid, basis, candidates, releases):
  released_parties  paid by release_uid in every pairing
  one_of_n          a payoff by its lender could pay it or another of the group's N loans
  maybe_older       the only payoffs that could pay it may pay an older loan (or another lien),
                    or the one that fits is not of a kind shown to pay loans (Rule.payoff)
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity.config import CONFIG_DIR
from equity.matching.judgment_releases import JUDGMENT_TYPES, OTHER_LIENS
from equity.matching.release_links import GENERIC, _mers, resolve, suffix_sql

CONFIG = "county_payoffs.yaml"

MORTGAGES = ("MORTGAGE", "DEED_OF_TRUST")
# Liens a payoff could pay instead of a loan (schema doc types).
LIENS = (
    *JUDGMENT_TYPES,
    *(t for t in OTHER_LIENS if t not in (*MORTGAGES, "MODIFICATION")),
)
# How sources print each side of a loan, payoff or lien.
BORROWER_ROLES = ("borrower", "debtor", "defendant")
LENDER_ROLES = ("lender", "creditor", "plaintiff")

# Tuned on Putnam County FL windows 2008 to 2024-05, then scored on windows and counties not
# used for tuning (docs/county_payoffs.md).
SETTLE_DAYS = 180
PURCHASE_DAYS = 5
EXIT_DAYS = 120

BASIS = {
    1: "lender",
    2: "assignee",
    4: "doubt",
    5: "mers",
    6: "other_lien",
    7: "borrowers_differ",
    8: "older_loan",
}

CANDIDATES_SQL = f"""
CREATE OR REPLACE TEMP TABLE cp_pair AS
WITH rel AS (SELECT * FROM cp_docs WHERE doc_type = 'RELEASE'
             AND instrument_uid NOT IN (SELECT from_uid FROM cp_cited)),
mtg AS (SELECT * FROM cp_docs WHERE doc_type = 'MORTGAGE'
        AND instrument_uid NOT IN (SELECT to_uid FROM cp_cited)),
b AS (SELECT n.instrument_uid, n.k, d.source_id, d.doc_type, d.recorded_on FROM cp_names n
      JOIN cp_docs d USING (instrument_uid)
      WHERE n.role = 'borrower' AND len(string_split(n.k, ' ')) >= 2),
-- each borrower with the suffix it prints: PAT JR and PAT SR share a name key
bs AS (SELECT b.instrument_uid,
              list(DISTINCT b.k || '|' || coalesce(s.sfx, '')
                   ORDER BY b.k || '|' || coalesce(s.sfx, '')) AS ks
       FROM b LEFT JOIN cp_suffix s ON s.instrument_uid = b.instrument_uid AND s.k = b.k
       GROUP BY 1),
lots AS (SELECT instrument_uid, list(DISTINCT lot_uid) AS ls FROM cp_lots GROUP BY 1),
pair AS (
    SELECT DISTINCT r.instrument_uid AS release_uid, m.instrument_uid AS mortgage_uid,
           r.source_id, r.recorded_on AS r_on, m.recorded_on AS m_on
    FROM b r JOIN b m ON m.k = r.k AND m.source_id = r.source_id
                     AND m.doc_type = 'MORTGAGE' AND r.doc_type = 'RELEASE'
                     AND m.recorded_on <= r.recorded_on
    LEFT JOIN lots rl ON rl.instrument_uid = r.instrument_uid
    LEFT JOIN lots ml ON ml.instrument_uid = m.instrument_uid
    WHERE r.instrument_uid IN (SELECT instrument_uid FROM rel)
      AND m.instrument_uid IN (SELECT instrument_uid FROM mtg)
      AND (rl.ls IS NULL OR ml.ls IS NULL OR list_has_any(rl.ls, ml.ls))),
lend AS (SELECT instrument_uid, k FROM cp_names WHERE role = 'lender' AND k <> ''),
-- assignments of a candidate loan: they cite it, or they name one of its borrowers and its
-- lender (or MERS, when the loan names MERS) on the giving side, recorded on or after it.
-- The borrower may be indexed on either side
asg AS (
    SELECT assignment_uid, mortgage_uid FROM cp_assigns
    UNION
    SELECT a.instrument_uid, m.mortgage_uid
    FROM (SELECT DISTINCT mortgage_uid, source_id, m_on FROM pair) m
    JOIN b mb ON mb.instrument_uid = m.mortgage_uid
    JOIN cp_names ab ON ab.role IN ('assignor', 'assignee') AND ab.k = mb.k
    JOIN cp_docs a ON a.instrument_uid = ab.instrument_uid AND a.doc_type = 'ASSIGNMENT'
                  AND a.source_id = m.source_id AND a.recorded_on >= m.m_on
    JOIN cp_names al ON al.instrument_uid = a.instrument_uid AND al.role = 'assignor'
    JOIN lend ml ON ml.instrument_uid = m.mortgage_uid
                AND (ml.k = al.k OR ({_mers("ml.k")} AND {_mers("al.k")}))
    WHERE a.instrument_uid NOT IN (SELECT assignment_uid FROM cp_assigns)),
holder AS (
    SELECT instrument_uid AS mortgage_uid, k, 1 AS basis, NULL::DATE AS since FROM lend
    WHERE instrument_uid IN (SELECT mortgage_uid FROM pair)
    UNION
    SELECT asg.mortgage_uid, n.k, 2, d.recorded_on FROM asg
    JOIN cp_docs d ON d.instrument_uid = asg.assignment_uid
    JOIN cp_names n ON n.instrument_uid = asg.assignment_uid AND n.role = 'assignee'
    WHERE n.k NOT IN (SELECT b.k FROM b WHERE b.instrument_uid = asg.mortgage_uid)),
tie AS (
    SELECT p.release_uid, p.mortgage_uid,
        min(CASE
            WHEN h.k = l.k AND NOT {_mers("l.k")} AND len(string_split(l.k, ' ')) >= 2
                 AND (h.since IS NULL OR h.since <= p.r_on) THEN h.basis
            WHEN h.k = l.k AND NOT {_mers("l.k")} THEN 4
            WHEN len(list_filter(list_intersect(string_split(l.k, ' '), string_split(h.k, ' ')),
                                 lambda w: w NOT IN {GENERIC})) > 0 THEN 4
            WHEN {_mers("l.k")} OR {_mers("h.k")} THEN 5
            ELSE 9 END) AS tie
    FROM pair p JOIN lend l ON l.instrument_uid = p.release_uid
    JOIN holder h USING (mortgage_uid) GROUP BY ALL),
-- a payoff that names one candidate's own lender is tied by MERS alone to no other loan
named AS (SELECT DISTINCT release_uid FROM tie WHERE tie IN (1, 2)),
other_lien AS (
    SELECT DISTINCT rb.instrument_uid AS release_uid
    FROM b rb JOIN b lb ON lb.k = rb.k AND lb.source_id = rb.source_id AND lb.doc_type = 'LIEN'
                       AND lb.recorded_on <= rb.recorded_on
    JOIN lend rl ON rl.instrument_uid = rb.instrument_uid
    JOIN lend ll ON ll.instrument_uid = lb.instrument_uid AND ll.k = rl.k
    WHERE rb.doc_type = 'RELEASE' AND rb.instrument_uid IN (SELECT release_uid FROM pair)),
-- the purchase, sale or newer loan that explains a payoff must be on the loan's own lot when
-- both papers name lots
deed AS (SELECT n.role, n.k, d.source_id, d.recorded_on, l.ls FROM cp_names n
         JOIN cp_docs d USING (instrument_uid) LEFT JOIN lots l USING (instrument_uid)
         WHERE d.doc_type = 'DEED' AND n.role IN ('grantor', 'grantee')),
loan AS (SELECT DISTINCT p.release_uid, p.mortgage_uid, p.source_id, p.r_on, p.m_on, b.k, l.ls
         FROM pair p JOIN b ON b.instrument_uid = p.mortgage_uid
         LEFT JOIN lots l ON l.instrument_uid = p.mortgage_uid),
bought AS (
    SELECT DISTINCT m.mortgage_uid FROM loan m
    JOIN deed d ON d.k = m.k AND d.source_id = m.source_id AND d.role = 'grantee'
               AND abs(d.recorded_on - m.m_on) <= {PURCHASE_DAYS}
    WHERE d.ls IS NULL OR m.ls IS NULL OR list_has_any(d.ls, m.ls)),
left_ AS (
    SELECT DISTINCT p.release_uid, p.mortgage_uid FROM loan p
    JOIN deed d ON d.k = p.k AND d.source_id = p.source_id AND d.role = 'grantor'
               AND d.recorded_on > p.m_on AND abs(d.recorded_on - p.r_on) <= {EXIT_DAYS}
    WHERE d.ls IS NULL OR p.ls IS NULL OR list_has_any(d.ls, p.ls)
    UNION
    SELECT DISTINCT p.release_uid, p.mortgage_uid FROM loan p
    JOIN b n ON n.k = p.k AND n.source_id = p.source_id AND n.doc_type = 'MORTGAGE'
            AND n.instrument_uid <> p.mortgage_uid AND n.recorded_on > p.m_on
            AND abs(n.recorded_on - p.r_on) <= {EXIT_DAYS}
    LEFT JOIN lots nl ON nl.instrument_uid = n.instrument_uid
    WHERE nl.ls IS NULL OR p.ls IS NULL OR list_has_any(nl.ls, p.ls))
SELECT release_uid, mortgage_uid, tie FROM (
    SELECT p.release_uid, p.mortgage_uid,
        CASE
        WHEN t.tie = 9 THEN 9
        WHEN t.tie = 5 AND p.release_uid IN (SELECT release_uid FROM named) THEN 9
        WHEN coalesce(t.tie, 4) >= 4 THEN coalesce(t.tie, 4)
        WHEN p.release_uid IN (SELECT release_uid FROM other_lien) THEN 6
        WHEN rs.ks <> ms.ks THEN 7
        WHEN p.r_on - p.m_on < {SETTLE_DAYS}
          OR NOT (p.mortgage_uid IN (SELECT mortgage_uid FROM bought)
                  OR (p.release_uid, p.mortgage_uid) IN
                     (SELECT release_uid, mortgage_uid FROM left_)) THEN 8
        ELSE t.tie END AS tie
    FROM pair p LEFT JOIN tie t USING (release_uid, mortgage_uid)
    JOIN bs rs ON rs.instrument_uid = p.release_uid
    JOIN bs ms ON ms.instrument_uid = p.mortgage_uid)
WHERE tie < 9
"""  # noqa: S608 - only fixed word lists and day counts are interpolated


def settle(
    pairs: Iterable[tuple[str, str, int]],
) -> list[tuple[str, str, str | None, str, int, int]]:
    """Rows of cp_link from candidate pairs (release_uid, mortgage_uid, tie)."""
    out = []
    for m, status, release, basis, n, r in resolve(pairs, BASIS):
        # a loan is closed only by a payoff that can be named: more payoffs than loans in a group
        # means that some of them pay loans the index does not hold
        if status == "released_parties" and release is None:
            status = "one_of_n"
        # one_of_n needs a payoff by the loan's lender or assignee; when every pair is a doubt
        # the payoff may as well pay a loan the index does not hold
        if status == "one_of_n" and basis not in ("lender", "assignee"):
            status = "maybe_older"
        out.append((m, status, release, basis, n, r))
    return out


def link(con: duckdb.DuckDBPyConnection) -> None:
    """Build cp_pair and cp_link from the cp_* input tables (cp_suffix and cp_weak are optional)."""
    con.execute("CREATE TEMP TABLE IF NOT EXISTS cp_weak (instrument_uid VARCHAR)")
    con.execute(
        "CREATE TEMP TABLE IF NOT EXISTS cp_suffix (instrument_uid VARCHAR, k VARCHAR, sfx VARCHAR)"
    )
    con.execute(CANDIDATES_SQL)
    rows = settle(
        con.execute("SELECT release_uid, mortgage_uid, tie FROM cp_pair ORDER BY ALL").fetchall()
    )
    weak = {u for (u,) in con.execute("SELECT instrument_uid FROM cp_weak").fetchall()}
    rows = [(m, "maybe_older", None, "doubt", n, k) if release in weak
            else (m, status, release, basis, n, k)
            for m, status, release, basis, n, k in rows]  # fmt: skip
    con.execute("""CREATE OR REPLACE TEMP TABLE cp_link (mortgage_uid VARCHAR, status VARCHAR,
                   release_uid VARCHAR, basis VARCHAR, candidates INTEGER, releases INTEGER)""")
    if rows:
        con.executemany("INSERT INTO cp_link VALUES (?, ?, ?, ?, ?, ?)", rows)


@dataclass(frozen=True)
class Rule:
    """One source's entry in config/county_payoffs.yaml."""

    lot: str | None
    payoff: tuple[str, ...] = ()  # raw codes that close a loan; none given: every RELEASE
    other: str | None = None  # legal text of a payoff that ends something else (a court case)
    trustee: str | None = None  # a name on a loan's lender side that is its trustee, as printed


def rules(config_dir: Path | None = None) -> dict[str, Rule]:
    """source_id -> its rule, checked."""
    raw: Any = yaml.safe_load(((config_dir or CONFIG_DIR) / CONFIG).read_text()) or {}
    out = {}
    for sid, spec in (raw.get("sources") or {}).items():
        lot = (spec or {}).get("lot")
        if lot is not None and re.compile(str(lot)).groups != 2:
            raise ValueError(f"{CONFIG}: {sid}: lot needs two groups (lots, block)")
        other = (spec or {}).get("other")
        if other is not None:
            re.compile(str(other))
        trustee = (spec or {}).get("trustee")
        if trustee is not None:
            re.compile(str(trustee))
        out[str(sid)] = Rule(None if lot is None else str(lot),
                             tuple(str(c) for c in (spec or {}).get("payoff") or ()),
                             None if other is None else str(other),
                             None if trustee is None else str(trustee))  # fmt: skip
    return out


def lots(text: str | None, pattern: str | None) -> set[str]:
    """The lots a printed legal description names, as "lot/block": "L8-10 Blk2 ..." names 8/2,
    9/2 and 10/2. A range that runs backwards or over 200 lots is kept as printed."""
    out: set[str] = set()
    if not text or pattern is None:
        return out
    for m in re.finditer(pattern, text):
        for part in re.split(r"[,&]", m[1]):
            if not part:
                continue
            r = re.fullmatch(r"(\d+)-(\d+)", part)
            if r and 0 <= int(r[2]) - int(r[1]) <= 200:
                names = [str(n) for n in range(int(r[1]), int(r[2]) + 1)]
            else:
                names = [part.lstrip("0") or part]
            out |= {f"{n}/{m[2]}".upper() for n in names}
    return out


def _in(values: Iterable[str]) -> str:
    vals = [*values] or [""]
    return "(" + ", ".join("'" + v.replace("'", "''") + "'" for v in vals) + ")"


def _put(con: duckdb.DuckDBPyConnection, table: str, cols: str, rows: list[Any]) -> None:
    con.execute(f"CREATE OR REPLACE TEMP TABLE {table} ({cols})")
    if rows:
        marks = ", ".join("?" * (cols.count(",") + 1))
        con.executemany(f"INSERT INTO {table} VALUES ({marks})", rows)  # noqa: S608 - fixed names


def build_inputs(
    con: duckdb.DuckDBPyConnection,
    inst: str,
    ip: str,
    party: str,
    ref: str,
    use: Mapping[str, Rule],
    where: str = "true",
) -> None:
    """The cp_* inputs from views shaped like the lake's instrument (with source_id and
    legal_desc_raw), instrument_party, party and instrument_ref, for the sources in `use`.
    cp_cited starts with every citation from a payoff; inst needs doc_type_raw where a rule
    lists payoff codes; where: a predicate on instruments."""
    con.execute(f"""
CREATE OR REPLACE TEMP TABLE cp_docs AS
SELECT instrument_uid, any_value(source_id) AS source_id,
       any_value(CASE WHEN doc_type IN {_in(MORTGAGES)} THEN 'MORTGAGE'
                      WHEN doc_type IN {_in(LIENS)} THEN 'LIEN' ELSE doc_type END) AS doc_type,
       any_value(recorded_on) AS recorded_on
FROM {inst}
WHERE source_id IN {_in(use)} AND recorded_on IS NOT NULL AND ({where})
  AND doc_type IN {_in((*MORTGAGES, *LIENS, "RELEASE", "ASSIGNMENT", "DEED"))}
GROUP BY instrument_uid""")  # noqa: S608 - fixed type lists, and the caller's table names
    con.execute("CREATE OR REPLACE TEMP TABLE cp_weak (instrument_uid VARCHAR)")
    for sid, rule in use.items():
        if rule.other:  # it ends something else: no part in the pairing
            con.execute(
                f"""DELETE FROM cp_docs WHERE doc_type = 'RELEASE' AND source_id = ?
                    AND instrument_uid IN (SELECT instrument_uid FROM {inst}
                        WHERE source_id = ? AND regexp_matches(legal_desc_raw, ?))""",  # noqa: S608
                [sid, sid, rule.other],
            )
        if rule.payoff:
            con.execute(
                f"""INSERT INTO cp_weak SELECT d.instrument_uid FROM cp_docs d
                    WHERE d.doc_type = 'RELEASE' AND d.source_id = ? AND d.instrument_uid NOT IN
                        (SELECT instrument_uid FROM {inst}
                         WHERE source_id = ? AND list_contains(?, doc_type_raw))""",  # noqa: S608
                [sid, sid, list(rule.payoff)],
            )
    # the trustee of a deed of trust lends nothing, and is the same for many lenders
    con.execute("CREATE OR REPLACE TEMP TABLE cp_trustee (instrument_uid VARCHAR, "
                "party_id VARCHAR)")  # fmt: skip
    for sid, rule in use.items():
        if rule.trustee:
            con.execute(
                f"""INSERT INTO cp_trustee SELECT DISTINCT ip.instrument_uid, ip.party_id
                    FROM {ip} ip JOIN cp_docs d ON d.instrument_uid = ip.instrument_uid
                      AND d.doc_type = 'MORTGAGE' AND d.source_id = ?
                    JOIN {party} p ON p.party_id = ip.party_id
                    WHERE ip.role IN {_in(LENDER_ROLES)} AND regexp_matches(p.raw_name, ?)""",  # noqa: S608
                [sid, rule.trustee],
            )
    con.execute(f"""
CREATE OR REPLACE TEMP TABLE cp_names AS
SELECT DISTINCT ip.instrument_uid,
       CASE WHEN ip.role IN {_in(BORROWER_ROLES)} THEN 'borrower'
            WHEN ip.role IN {_in(LENDER_ROLES)} THEN 'lender' ELSE ip.role END AS role,
       name_key(p.raw_name) AS k
FROM {ip} ip JOIN cp_docs USING (instrument_uid) JOIN {party} p ON p.party_id = ip.party_id
WHERE name_key(p.raw_name) <> '' AND ip.role IN
      {_in((*BORROWER_ROLES, *LENDER_ROLES, "assignor", "assignee", "grantor", "grantee"))}
  AND NOT EXISTS (SELECT 1 FROM cp_trustee t
                  WHERE t.instrument_uid = ip.instrument_uid AND t.party_id = ip.party_id);
CREATE OR REPLACE TEMP TABLE cp_suffix AS
SELECT DISTINCT ip.instrument_uid, name_key(p.raw_name) AS k, {suffix_sql("p.raw_name")} AS sfx
FROM {ip} ip JOIN cp_docs USING (instrument_uid) JOIN {party} p ON p.party_id = ip.party_id
WHERE ip.role IN {_in(BORROWER_ROLES)} AND {suffix_sql("p.raw_name")} <> '';
CREATE OR REPLACE TEMP TABLE cp_cited AS
SELECT DISTINCT r.from_uid, r.to_uid FROM {ref} r
JOIN cp_docs d ON d.instrument_uid = r.from_uid AND d.doc_type = 'RELEASE'
WHERE r.to_uid IS NOT NULL;
CREATE OR REPLACE TEMP TABLE cp_assigns AS
SELECT DISTINCT r.from_uid AS assignment_uid, r.to_uid AS mortgage_uid FROM {ref} r
JOIN cp_docs a ON a.instrument_uid = r.from_uid AND a.doc_type = 'ASSIGNMENT'
JOIN cp_docs m ON m.instrument_uid = r.to_uid AND m.doc_type = 'MORTGAGE'
WHERE r.ref_type = 'assigns';
""")  # noqa: S608 - fixed role and type lists, and the caller's table names
    legal = con.execute(f"""
        SELECT DISTINCT i.instrument_uid, i.source_id, i.legal_desc_raw FROM {inst} i
        JOIN cp_docs d USING (instrument_uid)
        WHERE d.doc_type IN ('MORTGAGE', 'RELEASE', 'DEED') AND i.legal_desc_raw IS NOT NULL
          AND i.source_id IN {_in(s for s, r in use.items() if r.lot)}
        """).fetchall()  # noqa: S608
    named = [(u, x) for u, s, text in legal for x in sorted(lots(text, use[s].lot))]
    _put(con, "cp_lots", "instrument_uid VARCHAR, lot_uid VARCHAR", named)


# The hidden-citation test, cut to an index that starts late. Both the loan and the payoff are
# taken from start to end only; a payoff whose printed citation names a paper outside that
# window (an older loan) counts against the rule when the rule ties it to a loan inside.
TEST_SQL = """
-- payoffs that say what they pay, in instrument_ref or in their printed text
CREATE TEMP TABLE t_known AS
SELECT DISTINCT from_uid AS release_uid FROM t_ref WHERE ref_type = 'releases'
UNION SELECT instrument_uid FROM t_inst WHERE doc_type = 'RELEASE' AND {printed};
-- the loan each pays: cited itself, or through a cited assignment or modification of it
CREATE TEMP TABLE t_truth AS
SELECT r.from_uid AS release_uid, r.to_uid AS mortgage_uid FROM t_ref r
JOIN t_inst m ON m.instrument_uid = r.to_uid AND m.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST')
WHERE r.ref_type = 'releases'
UNION
SELECT r.from_uid, a.to_uid FROM t_ref r
JOIN t_inst x ON x.instrument_uid = r.to_uid AND x.doc_type IN ('ASSIGNMENT', 'MODIFICATION')
JOIN t_ref a ON a.from_uid = r.to_uid
JOIN t_inst m ON m.instrument_uid = a.to_uid AND m.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST')
WHERE r.ref_type = 'releases';
"""

SCORE_SQL = """
WITH called AS (SELECT * FROM cp_link WHERE status = 'released_parties'),
wrong AS (SELECT * FROM called WHERE release_uid IN (SELECT release_uid FROM t_known)
     AND (release_uid, mortgage_uid) NOT IN (SELECT release_uid, mortgage_uid FROM t_truth)),
-- of the wrong ones: the payoff cites the buyer's deed of the loan's own day (a Texas release
-- often names the deed that kept a vendor's lien), or a number one character off the loan's own
-- that is no loan's: the same debt, or a misprint of it
deeds AS (SELECT DISTINCT w.release_uid FROM wrong w
  JOIN t_ref r ON r.from_uid = w.release_uid AND r.ref_type = 'releases'
  JOIN cp_docs d ON d.instrument_uid = r.to_uid AND d.doc_type = 'DEED'
  JOIN cp_docs m ON m.instrument_uid = w.mortgage_uid AND m.recorded_on = d.recorded_on
  JOIN cp_names g ON g.instrument_uid = d.instrument_uid AND g.role = 'grantee'
  JOIN cp_names b ON b.instrument_uid = m.instrument_uid AND b.role = 'borrower' AND b.k = g.k),
typos AS (SELECT DISTINCT w.release_uid FROM wrong w
  JOIN t_ref r ON r.from_uid = w.release_uid AND r.ref_type = 'releases'
  WHERE levenshtein(r.to_uid, w.mortgage_uid) = 1 AND r.to_uid NOT IN
    (SELECT instrument_uid FROM t_inst WHERE doc_type IN ('MORTGAGE', 'DEED_OF_TRUST'))),
in_window AS (SELECT t.* FROM t_truth t JOIN cp_docs r ON r.instrument_uid = t.release_uid
              JOIN cp_docs m ON m.instrument_uid = t.mortgage_uid)
SELECT
  (SELECT count(*) FROM cp_docs WHERE doc_type = 'MORTGAGE') AS loans,
  (SELECT count(DISTINCT mortgage_uid) FROM in_window) AS loans_paid,
  (SELECT count(*) FROM called) AS called_paid,
  (SELECT count(*) FROM called WHERE (release_uid, mortgage_uid) IN
     (SELECT release_uid, mortgage_uid FROM t_truth)) AS right_payoff,
  (SELECT count(*) FROM wrong) AS wrong_payoff,
  (SELECT count(*) FROM deeds) AS wrong_cites_deed,
  (SELECT count(*) FROM typos WHERE release_uid NOT IN (SELECT * FROM deeds)) AS wrong_misprint,
  (SELECT count(*) FROM called WHERE release_uid NOT IN
     (SELECT release_uid FROM t_known)) AS no_answer,
  (SELECT count(*) FROM cp_link WHERE status = 'one_of_n') AS one_of_n,
  (SELECT count(*) FROM cp_link WHERE status = 'maybe_older') AS maybe_older
"""


def hidden_test(lake: str, source: str, start: str, end: str) -> dict[str, int]:
    """Score the rule on one source's papers recorded from start to end, every payoff citation
    hidden. lake: a folder holding <source>/<table>/*.parquet."""
    from equity.matching import claim_events
    from equity.matching.release_links import connect

    con = connect()

    def view(name: str, table: str, cols: str) -> None:
        folder = Path(lake, source, table)
        src = (f"read_parquet('{folder}/*.parquet', union_by_name = true)"
               if any(folder.glob("*.parquet")) else None)  # fmt: skip
        have = (
            {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {src}").fetchall()}  # noqa: S608
            if src else set()
        )  # fmt: skip
        sel = ", ".join(c if c in have else f"NULL::VARCHAR AS {c}" for c in cols.split(", "))
        live = "superseded_at IS NULL" if "superseded_at" in have else "true"
        rows = f"{src} WHERE {live}" if src else "(SELECT 1) WHERE false"
        con.execute(f"CREATE TEMP TABLE {name} AS SELECT DISTINCT {sel} FROM {rows}")  # noqa: S608

    view("t_inst", "instrument", "instrument_uid, source_id, doc_type, recorded_on, "
         "legal_desc_raw, book, page, instrument_number")  # fmt: skip
    view("t_ip", "instrument_party", "instrument_uid, party_id, role")
    view("t_party", "party", "party_id, raw_name")
    view("t_ref", "instrument_ref", "from_uid, to_uid, ref_type")
    printed = "false"
    cite = claim_events.citations().get(source)
    if cite is not None:
        con.execute(claim_events.cite_sql({source: cite}, "t_inst", "t_cite"))
        con.execute("INSERT INTO t_ref SELECT from_uid, to_uid, ref_type FROM t_cite")
        printed = " OR ".join(
            "regexp_matches(coalesce({}, ''), '{}')".format(cite.field, p.replace("'", "''"))
            for p in (cite.book_page, cite.instrument) if p is not None
        )  # fmt: skip
    con.execute(TEST_SQL.format(printed=f"({printed})"))
    build_inputs(con, "t_inst", "t_ip", "t_party", "t_ref", {source: Rule(None)},
                 f"recorded_on BETWEEN DATE '{start}' AND DATE '{end}'")  # fmt: skip
    con.execute("DELETE FROM cp_cited")
    link(con)
    cur = con.execute(SCORE_SQL)
    row = cur.fetchone()
    assert row is not None
    return dict(zip([d[0] for d in cur.description], (int(v) for v in row), strict=True))


if __name__ == "__main__":  # pragma: no cover - the hidden-citation test on a local lake folder
    import json
    import sys

    folder, sid, *windows = sys.argv[1:]  # windows: 2024-07-17:2026-11-17 ...
    for w in windows:
        print(json.dumps({"window": w, **hidden_test(folder, sid, *w.split(":"))}))
