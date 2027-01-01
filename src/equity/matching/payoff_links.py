"""Tie a county's payoff papers that cite nothing to the mortgages they pay (exact rules, no AI).

The pairing is equity.matching.release_links, the rule the weekly match and the lien stack use:
same parcel, the mortgage recorded on or before the payoff, a shared borrower, and a releasing
party that is the mortgage's lender, its assignee, or MERS on both; its 90-day, purchase-deed and
JR/SR checks included. This module feeds it one recorder source of the search index at a time, for
the sources in config/payoff_links.yaml, and adds what such an index needs:

  payoff papers only  the raw codes that pay a loan off (`payoff`). A code that frees part of the
                      land (`partial`, a Pennsylvania release of mortgage) pays nothing off.
  assignments         one that cites no mortgage counts for a mortgage on its parcel, recorded on
                      or before it, whose lender (or an earlier assignee) is its assignor.
                      When it may be of several loans, its assignee's payoffs are doubts.
  names printed       "BY AIF" and "BY TR" left off; "L.P." read as "LP" (FORMS); a name one letter,
  differently         one initial or one company word off (NEAR_SQL); a bank taken over or renamed,
                      from that day on (config/bank_successors.yaml). A near name that fits
                      several loans is a doubt (DOUBT_SQL).

Statuses, one row per mortgage some payoff may pay:

  paid          release_links' 'released_parties', by a payoff 90 days or more after the loan.
                release_links lets a sooner one pay when the borrower's purchase is on record; in
                Butler County's answer key that was right only 121 times in 164
  likely_paid   every reading would need it paid if the doubtful payoffs were good ones: the
                releasing party is not shown to hold it (a servicer, a renamed bank, MERS on one
                side), or only one paper prints the borrower's JR or SR
  recent_loan   the only payoffs that fit came under 90 days after it: more likely an older loan's
  one_of_n      a payoff pays one of `candidates` mortgages and the records do not say which

`release_uid` is set only when a single payoff fits, doubtful ones counted. A mortgage with no
row has no payoff that could be its own in the loaded records. Only `paid` closes a mortgage;
every other one still counts as open, with its status saying why it may not be.

`apply_to_index` runs at the end of an index build and in a full compact, on the index only (the
lake is not touched). It stores the rows in `payoff_links` and, for each `paid` mortgage, a
'releases' row in `instrument_refs`, where every reader looks for a payoff. from_uid is NULL when
the mortgage is paid by one of several payoffs and which one is unknown. first_on and last_on
are the first and last day a payoff that could pay the mortgage was recorded (the payoff's own
day when it is known).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity.matching import release_links
from equity.matching.names import first_names

CONFIG = Path(__file__).resolve().parents[3] / "config" / "payoff_links.yaml"
HEIRS = Path(__file__).resolve().parents[3] / "config" / "bank_successors.yaml"
SIGNER = r"(\s+BY\s+(AIF|POA|IAF|TR)\.?)+\s*$"  # by an attorney in fact or a trustee
# A company form spelled out or with its letters apart, and how the other paper prints it. LP and
# LLP are read only right after a comma or in a name with none: 'SMITH, JOHN L.P.' is a person.
FORMS = (
    (r"\b(LIMITED|LTD\.?)\s+LIABILITY\s+(COMPANY|CO)\.?\s*$", "LLC"),
    (r"\bL\.?\s?L\.?\s?C\.?\s*$", "LLC"),
    (r"^(.*,\s?|[^,]*\S\s)\s*L\.?\s?L\.?\s?P\.?\s*$", r"\1LLP"),
    (r"^(.*,\s?|[^,]*\S\s)\s*L\.?\s?P\.?\s*$", r"\1LP"),
)
WORDS_MACRO = """CREATE OR REPLACE TEMP MACRO name_words(k) AS
    CASE WHEN k = '' THEN 0 ELSE len(string_split(k, ' ')) END"""  # usable_name reads it
STATUSES = ("paid", "likely_paid", "recent_loan", "one_of_n")


def load_config(path: Path = CONFIG) -> dict[str, dict[str, list[str]]]:
    """{source_id: {payoff: [...], partial: [...]}}"""
    out: dict[str, dict[str, list[str]]] = {}
    for sid, spec in ((yaml.safe_load(path.read_text()) or {}).get("sources") or {}).items():
        payoff, partial = spec.get("payoff"), spec.get("partial") or []
        if not payoff or not all(isinstance(t, str) for t in [*payoff, *partial]):
            raise ValueError(f"{sid}: payoff and partial list raw document codes")
        if set(payoff) & set(partial):
            raise ValueError(f"{sid}: a code is a payoff or a partial release, not both")
        out[str(sid)] = {"payoff": payoff, "partial": partial}
    return out


# From pl_doc(uid, doc_type, doc_type_raw, recorded_on), pl_lot(uid, lot), pl_name(uid, role, k,
# sfx) and pl_cited(mortgage_uid, release_uid), the pairs the source's own citations settle.
INPUTS_SQL = """
CREATE OR REPLACE TEMP TABLE rl_docs AS
SELECT DISTINCT d.uid AS instrument_uid, l.lot AS lot_uid,
       CASE WHEN d.doc_type = 'RELEASE' THEN 'RELEASE' ELSE 'MORTGAGE' END AS doc_type,
       d.recorded_on
FROM pl_doc d JOIN pl_lot l USING (uid)
WHERE d.recorded_on IS NOT NULL
  AND (d.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST')
       OR (d.doc_type = 'RELEASE' AND list_contains($payoff, d.doc_type_raw)));
CREATE OR REPLACE TEMP TABLE rl_names AS
SELECT DISTINCT uid AS instrument_uid, role, k FROM pl_name
WHERE role IN ('borrower', 'lender') AND uid IN (SELECT instrument_uid FROM rl_docs);
CREATE OR REPLACE TEMP TABLE rl_cited AS SELECT DISTINCT mortgage_uid, release_uid FROM pl_cited;
CREATE OR REPLACE TEMP TABLE rl_deeds AS
SELECT DISTINCT d.uid AS instrument_uid, l.lot AS lot_uid, d.recorded_on, n.role AS side, n.k
FROM pl_doc d JOIN pl_lot l USING (uid) JOIN pl_name n USING (uid)
WHERE d.doc_type = 'DEED' AND n.role IN ('grantee', 'grantor') AND d.recorded_on IS NOT NULL;
CREATE OR REPLACE TEMP TABLE rl_suffix AS
SELECT DISTINCT uid AS instrument_uid, k, sfx FROM pl_name WHERE role IN ('borrower', 'grantee');
CREATE OR REPLACE TEMP TABLE pl_held AS
WITH RECURSIVE a AS (
    SELECT DISTINCT l.lot, d.uid, d.recorded_on AS on_, f.k AS giver, t.k AS taker
    FROM pl_doc d JOIN pl_lot l USING (uid)
    JOIN pl_name f ON f.uid = d.uid AND f.role = 'assignor'
    JOIN pl_name t ON t.uid = d.uid AND t.role = 'assignee'
    WHERE d.doc_type = 'ASSIGNMENT'
), held AS (
    SELECT DISTINCT m.instrument_uid AS mortgage_uid, m.lot_uid, m.recorded_on AS since, n.k,
           NULL::VARCHAR AS by_uid
    FROM rl_docs m JOIN rl_names n ON n.instrument_uid = m.instrument_uid AND n.role = 'lender'
    WHERE m.doc_type = 'MORTGAGE' AND m.lot_uid IN (SELECT lot FROM a)
    UNION
    SELECT h.mortgage_uid, h.lot_uid, a.on_, a.taker, a.uid
    FROM held h JOIN a ON a.lot = h.lot_uid AND a.on_ >= h.since AND a.giver = h.k
)
SELECT DISTINCT mortgage_uid, k, by_uid FROM held WHERE by_uid IS NOT NULL;
CREATE OR REPLACE TEMP TABLE rl_assignee AS
SELECT DISTINCT mortgage_uid, k FROM pl_held EXCEPT
SELECT instrument_uid, k FROM rl_names WHERE role = 'lender';
CREATE OR REPLACE TEMP TABLE pl_firm AS  -- held by an assignment that fits this loan alone
SELECT DISTINCT mortgage_uid, k FROM pl_held WHERE by_uid IN (
    SELECT h.by_uid FROM pl_held h LEFT JOIN rl_again a ON a.uid = h.mortgage_uid
    GROUP BY h.by_uid HAVING count(DISTINCT coalesce(a.loan, h.mortgage_uid)) = 1)
"""

# Pairs that are only a doubt, so they close nothing by themselves nor by counting: a payoff by an
# assignee whose assignment may be of several loans on the parcel, and a payoff that fits only by a
# near name and fits several.
DOUBT_SQL = """
CREATE OR REPLACE TEMP TABLE pl_doubt AS
WITH many AS (
    SELECT p.release_uid FROM rl_pair p LEFT JOIN rl_again a ON a.uid = p.mortgage_uid
    GROUP BY 1 HAVING count(DISTINCT coalesce(a.loan, p.mortgage_uid)) > 1),
by_near AS (
    SELECT DISTINCT p.release_uid, p.mortgage_uid
    FROM rl_pair p JOIN many USING (release_uid) JOIN pl_near n ON n.uid = p.release_uid
    JOIN rl_names m ON m.instrument_uid = p.mortgage_uid AND m.role = n.role AND m.k = n.k),
by_assignee AS (
    SELECT p.release_uid, p.mortgage_uid FROM rl_pair p WHERE p.tie = 2 AND NOT EXISTS (
        SELECT 1 FROM rl_names n JOIN pl_firm f ON f.k = n.k
        WHERE n.instrument_uid = p.release_uid AND n.role = 'lender'
          AND f.mortgage_uid = p.mortgage_uid))
SELECT * FROM by_near UNION SELECT * FROM by_assignee
"""

# The papers of a loan recorded twice (rl_again) become one loan, after every paper was paired on
# its own. A payoff that fits each of them fits the loan as the weakest of those pairs does. One
# that does not fit them all (recorded before the last, or too soon after it, or by a lender only
# one of them names) is a doubt: it may be this loan's, so it closes neither this nor another.
MERGE_SQL = """
CREATE OR REPLACE TEMP TABLE pl_merged AS
WITH papers AS (SELECT loan, count(*) AS n FROM rl_again GROUP BY loan)
SELECT p.release_uid, a.loan AS mortgage_uid,
       CASE WHEN count(*) < any_value(n) THEN greatest(max(p.tie), 4) ELSE max(p.tie) END AS tie,
       bool_and(p.same_person) AS same_person
FROM rl_pair p JOIN rl_again a ON a.uid = p.mortgage_uid JOIN papers USING (loan)
GROUP BY p.release_uid, a.loan;
DELETE FROM rl_pair WHERE mortgage_uid IN (SELECT uid FROM rl_again);
INSERT INTO rl_pair BY NAME SELECT * FROM pl_merged;
INSERT INTO rl_soon SELECT DISTINCT s.release_uid, a.loan FROM rl_soon s
JOIN rl_again a ON a.uid = s.mortgage_uid WHERE a.loan <> a.uid;
INSERT INTO pl_doubt SELECT DISTINCT d.release_uid, a.loan FROM pl_doubt d
JOIN rl_again a ON a.uid = d.mortgage_uid WHERE a.loan <> a.uid
"""


# A payoff often prints a name one letter or one initial off the loan's: 'SOENCER B' for
# 'SPENCER B', 'LEE W' for 'LEE WILLIAM', 'NAOH BANK' for 'NOAH BANK'. Two name keys are near when
# at least one word is the same and they differ only by
#   an initial one of them leaves out, or prints as a whole word (two more words the same), or
#   one word of 4 letters or more, by one letter added, dropped, changed or swapped, or
#   a company form one paper leaves out (TESTFIRM REALTY, TESTFIRM REALTY LLC) or shortens
#   (CORP, CORPORATION). LLC and LP are two companies, never near. The name without the form must
#   not be a person's (pl_org): PAT SMITH is not PAT SMITH LLC.
# Numbers are never near (1141 and 1142 TESTSTREET LLC), nor are two first names in DISTINCT
# (JOAN, JOHN), nor an initial's worth of a company name (PROPERTIES A). Lenders that share only a
# common word (CITY BANK, CITI BANK) are near only by two letters swapped.
# Two different initials (JAMES G, JAMES H) are not near: they may be two people. Borrowers are
# compared with borrowers and lenders with lenders, on one parcel only, for a payoff whose exact
# name is on no loan recorded 90 days or more before it. A near name is then read as the loan's
# own, a borrower's with the payoff's printed suffix. The other party, the days and the
# one-payoff-one-loan rule still have to fit.
DISTINCT = (
    "ALAN ALANA", "ALAN ALLAN", "ANDRE ANDREA", "ANDRE ANDREW", "ANDREA ANDREW", "ANGEL ANGELA",
    "ANGEL ANGELO", "ANGELA ANGELO", "ANNA ANNE", "ANNE ANNIE", "ANTONIA ANTONIO", "BARRY HARRY",
    "BARRY LARRY", "BRIAN BRIANA", "BRYAN RYAN", "CARL CARLA", "CARL KARL", "CARLA CARLO",
    "CARLO CARLOS", "CAROL CAROLE", "CAROL KAROL", "CARY GARY", "CHRISTIAN CHRISTINA",
    "DANIEL DANIELA", "DARREL DARREN", "DEAN JEAN", "DEAN SEAN", "DENIS DENISE", "DEVIN KEVIN",
    "DICK NICK", "DICK RICK", "DINA TINA", "DONNA DONNY", "ELLEN HELEN", "ERIC ERICA",
    "ERIC ERIK", "ERICA ERIKA", "FRANCES FRANCIS", "GABRIEL GABRIELA", "GARY MARY", "GERRY JERRY",
    "GERRY TERRY", "GINA NINA", "GINA TINA", "GLEN GLENN", "HARRY LARRY", "HENRI HENRY",
    "JANE JANET", "JANE JUNE", "JASON MASON", "JEAN JOAN", "JEAN SEAN", "JERRY PERRY",
    "JERRY TERRY", "JOAN JOHN", "JODI JODY", "JOSEPH JOSEPHA", "JUAN JUANA", "JUDY RUDY",
    "JULIA JULIE", "JULIA JULIO", "JULIAN JULIANA", "JULIE JULIO", "KELLI KELLY", "KYLE LYLE",
    "LAURA LAUREN", "LISA LIZA", "LOUIS LOUISE", "LUIS LUISA", "MARC MARK", "MARC MARY",
    "MARIA MARIE", "MARIA MARIO", "MARIE MARIO", "MARK MARY", "MICHAEL MICHAELA",
    "MICHAEL MICHEL", "MICHEL MICHELE", "MICHELE MICHELLE", "MICK NICK", "MICK RICK", "NICK RICK",
    "NINA TINA", "PAUL PAULA", "PERRY TERRY", "ROBERT ROBERTA", "ROSA ROSE", "STEFAN STEPAN",
    "TERRI TERRY",
)  # fmt: skip
# words that make a name a company's, trust's or bank's
FIRM = [
    "LLC", "INC", "LP", "LLP", "LTD", "CO", "CORP",
    "CORPORATION", "COMPANY", "TRUST", "BANK", "UNION", "ASSOCIATION", "ASSOCIATES",
    "PARTNERS", "PARTNERSHIP", "PROPERTIES", "HOLDINGS", "REALTY", "INVESTMENTS", "ENTERPRISES",
    "GROUP", "FUND", "MORTGAGE", "LENDING", "FINANCIAL", "SERVICES", "BK",
    "NA", "FCU", "ACA",
]  # fmt: skip
FORM_WORDS = ("LLC", "INC", "INCORPORATED", "LP", "LLP", "LTD", "LIMITED", "CORP", "CORPORATION",
              "CO", "COMPANY")  # fmt: skip
SAME_FORM = ("CORP CORPORATION", "INC INCORPORATED", "CO COMPANY", "LIMITED LTD")
NEAR_SQL = f"""
CREATE OR REPLACE TEMP TABLE pl_on AS  -- each name on each parcel
SELECT d.lot_uid, d.doc_type, n.role, n.k, d.instrument_uid AS uid, d.recorded_on
FROM rl_docs d JOIN rl_names n USING (instrument_uid);
CREATE OR REPLACE TEMP TABLE pl_loan AS
SELECT lot_uid, role, k, min(recorded_on) AS first_on FROM pl_on WHERE doc_type = 'MORTGAGE'
GROUP BY ALL;
CREATE OR REPLACE TEMP TABLE pl_odd AS  -- payoffs' names that no loan of 90 days or more has
SELECT r.uid, r.lot_uid, r.role, r.k, r.recorded_on FROM pl_on r
WHERE r.doc_type = 'RELEASE' AND (r.uid, r.role) NOT IN (
    SELECT DISTINCT (x.uid, x.role) FROM pl_on x JOIN pl_loan l USING (lot_uid, role, k)
    WHERE x.doc_type = 'RELEASE' AND l.first_on <= x.recorded_on - $soon);
CREATE OR REPLACE TEMP TABLE pl_alike AS
WITH two AS (
    SELECT DISTINCT role, o.k AS rk, l.k AS mk FROM pl_odd o JOIN pl_loan l USING (lot_uid, role)
    WHERE l.first_on <= o.recorded_on AND l.k <> o.k),
word AS (
    SELECT role, rk, mk, list_intersect(string_split(rk, ' '), string_split(mk, ' ')) AS both_,
           list_filter(string_split(rk, ' '), lambda x: NOT list_contains(
               string_split(mk, ' '), x)) AS ro,
           list_filter(string_split(mk, ' '), lambda x: NOT list_contains(
               string_split(rk, ' '), x)) AS mo
    FROM two),
one AS (
    SELECT role, rk, mk, both_, len(both_) AS same, ro[1] AS r, mo[1] AS m,
           list_has_any(string_split(rk || ' ' || mk, ' '), {FIRM}) AS firm
    FROM word WHERE len(both_) >= 1 AND len(ro) <= 1 AND len(mo) <= 1)
SELECT role, rk, mk FROM one
WHERE (same >= 2 AND r IS NULL AND m IN {FORM_WORDS} AND rk IN (SELECT k FROM pl_org))
   OR (same >= 2 AND m IS NULL AND r IN {FORM_WORDS} AND mk IN (SELECT k FROM pl_org))
   OR concat_ws(' ', least(r, m), greatest(r, m)) IN {SAME_FORM}
   OR NOT regexp_matches(concat(r, m), '[0-9]') AND (
    (same >= 2 AND NOT firm AND (r IS NULL OR m IS NULL) AND length(coalesce(r, m)) = 1)
    OR (same >= 2 AND NOT firm AND least(length(r), length(m)) = 1
        AND greatest(length(r), length(m)) > 1 AND left(r, 1) = left(m, 1))
    OR (least(length(r), length(m)) >= 4 AND damerau_levenshtein(r, m) = 1
        AND concat_ws(' ', least(r, m), greatest(r, m)) NOT IN {DISTINCT}
        AND (role = 'borrower'
             OR len(list_filter(both_, lambda w: w NOT IN {release_links.GENERIC})) > 0
             OR list_sort(string_split(r, '')) = list_sort(string_split(m, '')))));
CREATE OR REPLACE TEMP TABLE pl_near AS
SELECT DISTINCT o.uid, o.role, o.k AS rk, l.k
FROM pl_odd o JOIN pl_alike a ON a.rk = o.k AND a.role = o.role
JOIN pl_loan l ON l.lot_uid = o.lot_uid AND l.role = o.role AND l.k = a.mk
WHERE l.first_on <= o.recorded_on
  AND NOT EXISTS (SELECT 1 FROM rl_names n
                  WHERE n.instrument_uid = o.uid AND n.role = o.role AND n.k = l.k);
INSERT INTO rl_suffix SELECT DISTINCT n.uid, n.k, s.sfx
FROM pl_near n JOIN rl_suffix s ON s.instrument_uid = n.uid AND s.k = n.rk
WHERE n.role = 'borrower';
INSERT INTO rl_names SELECT DISTINCT uid, role, k FROM pl_near
"""  # noqa: S608 - fixed word lists

# A payoff by a bank that took another over is the old lender's too, from that day on, and so for
# the bank before it (Gratz Bank, LINKBANK, Burke & Herbert).
HEIR_SQL = """
INSERT INTO rl_names
WITH RECURSIVE heir AS (
    SELECT d.instrument_uid, d.recorded_on, h.was AS k
    FROM rl_docs d JOIN rl_names n USING (instrument_uid) JOIN pl_heir h ON h.now = n.k
    WHERE d.doc_type = 'RELEASE' AND n.role = 'lender' AND d.recorded_on >= h.on_
    UNION
    SELECT p.instrument_uid, p.recorded_on, h.was
    FROM heir p JOIN pl_heir h ON h.now = p.k AND p.recorded_on >= h.on_)
SELECT DISTINCT instrument_uid, 'lender', k FROM heir EXCEPT SELECT * FROM rl_names
"""


def load_heirs(path: Path = HEIRS) -> list[tuple[str, str, date]]:
    """(old name, new name, day it took over) as printed; `same` names go both ways."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    out: list[tuple[str, str, date]] = []
    for row in raw["successors"]:
        if set(row) != {"was", "now", "from_day", "source"} or type(row["from_day"]) is not date:
            raise ValueError(f"a successor has was, now, from_day (a date) and source: {row}")
        out += [(str(a), str(b), row["from_day"]) for a in row["was"] for b in row["now"]]
    for names in raw["same"]:
        out += [(str(a), str(b), date.min) for a in names for b in names if a != b]
    return out


def solve(con: duckdb.DuckDBPyConnection, spec: Mapping[str, Any]) -> dict[str, int]:
    """Build pay_link(mortgage_uid, status, release_uid, basis, candidates, releases, first_on,
    last_on) from pl_doc, pl_lot, pl_name and pl_cited. Returns its rows by status. The papers of
    one loan in rl_again(loan, uid), if the caller made it, are read as that loan."""
    con.execute("CREATE TEMP TABLE IF NOT EXISTS rl_again (loan VARCHAR, uid VARCHAR)")
    con.execute("CREATE OR REPLACE TEMP TABLE pl_heir (was VARCHAR, now VARCHAR, on_ DATE)")
    con.executemany("INSERT INTO pl_heir VALUES (name_key(?), name_key(?), ?)", load_heirs())
    for sql in ";\n".join((INPUTS_SQL, HEIR_SQL, NEAR_SQL)).split(";\n"):
        given = {"payoff": list(spec["payoff"]), "soon": release_links.SOON_DAYS}
        con.execute(sql, {k: v for k, v in given.items() if f"${k}" in sql})
    release_links.link(con)
    con.execute(DOUBT_SQL)
    if con.execute("SELECT 1 FROM rl_again LIMIT 1").fetchone():
        con.execute(MERGE_SQL)
        release_links.settle(con)
    # the pairing again with every too soon payoff (whatever the purchase deeds say) and every
    # pl_doubt pair a doubt, so it neither closes its loan nor pushes another payoff onto a second
    # one (pay_sure); and what every reading would need if each doubtful pair were a good one: all
    # of them, to name a payoff (pay_named), and all but the too soon ones, for likely_paid
    # (pay_likely)
    soon = "(release_uid, mortgage_uid) IN (SELECT (release_uid, mortgage_uid) FROM rl_soon)"
    doubt = "(release_uid, mortgage_uid) IN (SELECT (release_uid, mortgage_uid) FROM pl_doubt)"
    for table, tie, which in (
        ("pay_sure", f"CASE WHEN {soon} OR {doubt} THEN greatest(tie, 4) ELSE tie END", "true"),
        ("pay_named", "1", "true"),
        ("pay_likely", "1", f"NOT {soon}"),
    ):
        pairs = con.execute(f"""SELECT release_uid, mortgage_uid, {tie} FROM rl_pair
            WHERE {which} ORDER BY ALL""").fetchall()  # noqa: S608
        need = [(r[0], r[2]) for r in release_links.resolve(pairs) if r[1] == "released_parties"]
        con.execute(f"CREATE OR REPLACE TEMP TABLE {table} (uid VARCHAR, release_uid VARCHAR)")
        if need:
            con.execute(f"INSERT INTO {table} SELECT unnest(?), unnest(?)",
                        [list(c) for c in zip(*need, strict=True)])  # fmt: skip
    con.execute(
        """CREATE OR REPLACE TEMP TABLE pay_link AS
        WITH pair AS (
            SELECT p.mortgage_uid, min(r.recorded_on) AS first_on, max(r.recorded_on) AS last_on,
                   bool_and(s.release_uid IS NOT NULL) AS soon
            FROM rl_pair p JOIN rl_docs r ON r.instrument_uid = p.release_uid
            LEFT JOIN rl_soon s
              ON s.release_uid = p.release_uid AND s.mortgage_uid = p.mortgage_uid
            GROUP BY 1
        ), said AS (
            SELECT l.mortgage_uid, l.basis, l.candidates, l.releases, pair.first_on, pair.last_on,
                   CASE WHEN l.status = 'released_parties' AND y.uid IS NOT NULL THEN 'paid'
                        WHEN pair.soon THEN 'recent_loan'
                        WHEN k.uid IS NOT NULL THEN 'likely_paid'
                        ELSE 'one_of_n' END AS status,
                   CASE WHEN l.status = 'released_parties' AND y.uid IS NOT NULL
                             THEN CASE WHEN a.release_uid = y.release_uid THEN a.release_uid END
                        WHEN NOT pair.soon THEN k.release_uid END AS release_uid
            FROM rl_link l JOIN pair USING (mortgage_uid)
            LEFT JOIN pay_sure y ON y.uid = l.mortgage_uid
            LEFT JOIN pay_likely k ON k.uid = l.mortgage_uid
            LEFT JOIN pay_named a ON a.uid = l.mortgage_uid
        )
        SELECT s.mortgage_uid, s.status, s.release_uid, s.basis, s.candidates, s.releases,
               coalesce(d.recorded_on, s.first_on) AS first_on,
               coalesce(d.recorded_on, s.last_on) AS last_on
        FROM said s LEFT JOIN pl_doc d ON d.uid = s.release_uid ORDER BY s.mortgage_uid"""
    )
    counts = dict(con.execute("SELECT status, count(*) FROM pay_link GROUP BY 1").fetchall())
    return {s: int(counts.get(s, 0)) for s in STATUSES}


def _formed(col: str) -> str:
    """SQL: a printed name with the company form at its end read one way (FORMS)."""
    for pattern, form in FORMS:
        col = f"regexp_replace({col}, '{pattern}', '{form}', 'i')"
    return col


INDEX_SQL = (
    """
CREATE OR REPLACE TEMP TABLE pl_doc AS
SELECT instrument_uid AS uid, doc_type, doc_type_raw, recorded_on FROM instruments
WHERE source_id = $sid
  AND doc_type IN ('MORTGAGE', 'DEED_OF_TRUST', 'RELEASE', 'ASSIGNMENT', 'DEED');
CREATE OR REPLACE TEMP TABLE pl_lot AS
SELECT DISTINCT instrument_uid AS uid, parcel_uid AS lot FROM instrument_parcels
WHERE source_id = $sid AND parcel_uid IS NOT NULL AND instrument_uid IN (SELECT uid FROM pl_doc);
CREATE OR REPLACE TEMP TABLE pl_read AS  -- each name without who signed for it ('BY AIF')
WITH unsigned AS (
    SELECT party_id, raw_name, name_key, regexp_replace(raw_name, '{signer}', '', 'i') AS said
    FROM names WHERE source_id = $sid
), formed AS (SELECT *, {formed} AS as_read FROM unsigned)
SELECT party_id, raw_name, as_read,
       -- an older index may hold a word name_key now drops (2ND TESTSTREET LLC): it is kept
       CASE WHEN as_read IS DISTINCT FROM raw_name THEN array_to_string(list_sort(list_distinct(
            string_split(name_key(as_read), ' ') || list_filter(string_split(name_key, ' '),
                lambda w: NOT list_contains(string_split(name_key(raw_name), ' '), w)))), ' ')
            ELSE name_key END AS name_key
FROM formed;
CREATE OR REPLACE TEMP TABLE pl_org AS  -- names that are not a person's: none printed with a
-- comma, and no name of three words or fewer with a first name in it and no company word
SELECT name_key AS k FROM pl_read GROUP BY 1
HAVING NOT bool_or(contains(as_read, ',')) AND (
    name_words(name_key) > 3 OR list_has_any(string_split(name_key, ' '), {firm})
    OR NOT list_has_any(string_split(name_key, ' '), $first_names));
CREATE OR REPLACE TEMP TABLE pl_name AS
WITH side AS (
    SELECT instrument_uid AS uid, party_id, role FROM instrument_parties
    WHERE source_id = $sid AND role IN ('borrower', 'lender', 'assignor', 'assignee',
                                         'grantor', 'grantee')
      AND instrument_uid IN (SELECT uid FROM pl_doc))
SELECT DISTINCT s.uid, s.role, n.name_key AS k, {suffix} AS sfx
FROM side s JOIN pl_read n USING (party_id)
WHERE CASE WHEN s.role IN ('borrower', 'grantor', 'grantee') THEN n.name_key LIKE '% %'
           ELSE {usable} END;
CREATE OR REPLACE TEMP TABLE pl_cited AS
SELECT to_uid AS mortgage_uid, from_uid AS release_uid FROM instrument_refs
WHERE source_id = $sid AND ref_type = 'releases' AND to_uid IS NOT NULL AND from_uid IS NOT NULL
""".replace("{firm}", str(FIRM))
    .replace("{formed}", _formed("said"))
    .replace("{signer}", SIGNER)
    .replace("{suffix}", release_links.suffix_sql("n.raw_name"))
    .replace("{usable}", release_links.usable_name("n.name_key"))
)


def _clear(con: duckdb.DuckDBPyConnection, sid: str) -> None:
    """Take out the rows an earlier run added: a mortgage it called paid had no citation."""
    con.execute(
        """DELETE FROM instrument_refs WHERE source_id = $sid AND ref_type = 'releases'
           AND EXISTS (SELECT 1 FROM payoff_links p WHERE p.source_id = $sid
               AND p.status = 'paid' AND p.mortgage_uid = instrument_refs.to_uid
               AND p.release_uid IS NOT DISTINCT FROM instrument_refs.from_uid)""",
        {"sid": sid},
    )
    con.execute("DELETE FROM payoff_links WHERE source_id = ?", [sid])


def _read_index(con: duckdb.DuckDBPyConnection, sid: str) -> None:
    """The pl_* inputs of solve, for one source."""
    given = {"sid": sid, "first_names": sorted(first_names())}
    for sql in INDEX_SQL.split(";\n"):
        con.execute(sql, {k: v for k, v in given.items() if f"${k}" in sql})


def _store(con: duckdb.DuckDBPyConnection, sid: str, table: str) -> None:
    con.execute(f"INSERT INTO payoff_links SELECT ?, * FROM {table}", [sid])  # noqa: S608
    con.execute(f"""INSERT INTO instrument_refs (source_id, from_uid, to_uid, ref_type)
        SELECT ?, release_uid, mortgage_uid, 'releases' FROM {table}
        WHERE status = 'paid' ORDER BY mortgage_uid""", [sid])  # noqa: S608  # fmt: skip


def close_repeats(
    con: duckdb.DuckDBPyConnection, config: Mapping[str, Mapping[str, Any]] | None = None
) -> dict[str, int]:
    """Read the payoffs once more with each loan recorded twice as one loan, and close every
    paper of a loan that reading pays: {source: loans closed, repeats counted once}.

    Runs after apply_to_index and recorded_again.apply_to_index, whose references say which
    papers are one loan. A payoff closes it only if it fits every one of them (MERGE_SQL). One
    recorded between them, or under 90 days after the last, closes nothing: it may let go of the
    first, mistaken paper. Only `paid` is taken from this reading; a loan it does not pay keeps
    its first answer."""
    done: dict[str, int] = {}
    held = {str(s) for (s,) in con.execute(
        "SELECT DISTINCT source_id FROM instrument_refs WHERE ref_type = 'recorded_again'"
    ).fetchall()}  # fmt: skip
    for sid, spec in (load_config() if config is None else config).items():
        if sid not in held:
            continue
        con.execute(WORDS_MACRO)
        con.execute("BEGIN TRANSACTION")
        try:
            con.execute("""CREATE OR REPLACE TEMP TABLE pl_first AS
                SELECT * EXCLUDE (source_id) FROM payoff_links
                WHERE source_id = ?""", [sid])  # fmt: skip
            con.execute(
                """CREATE OR REPLACE TEMP TABLE rl_again AS
                SELECT to_uid AS loan, from_uid AS uid FROM instrument_refs
                WHERE source_id = $sid AND ref_type = 'recorded_again'
                UNION SELECT to_uid, to_uid FROM instrument_refs
                WHERE source_id = $sid AND ref_type = 'recorded_again'""",
                {"sid": sid},
            )
            _clear(con, sid)
            _read_index(con, sid)
            solve(con, spec)
            con.execute("""CREATE OR REPLACE TEMP TABLE pl_second AS
                WITH new AS (
                    SELECT coalesce(a.uid, l.mortgage_uid) AS mortgage_uid,
                           l.* EXCLUDE (mortgage_uid)
                    FROM pay_link l LEFT JOIN rl_again a ON a.loan = l.mortgage_uid
                    WHERE l.status = 'paid'
                      AND coalesce(a.uid, l.mortgage_uid) NOT IN (
                          SELECT mortgage_uid FROM pl_first WHERE status = 'paid'))
                SELECT * FROM new
                UNION ALL SELECT * FROM pl_first ANTI JOIN new USING (mortgage_uid)
                ORDER BY mortgage_uid""")
            _store(con, sid, "pl_second")
            row = con.execute("""SELECT count(DISTINCT coalesce(a.loan, s.mortgage_uid))
                FROM pl_second s LEFT JOIN rl_again a ON a.uid = s.mortgage_uid
                WHERE s.status = 'paid' AND s.mortgage_uid NOT IN (
                    SELECT mortgage_uid FROM pl_first WHERE status = 'paid')""").fetchone()
            con.execute("DROP TABLE rl_again")
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        done[sid] = int(row[0]) if row else 0
    return done


def apply_to_index(
    con: duckdb.DuckDBPyConnection, config: Mapping[str, Mapping[str, Any]] | None = None
) -> dict[str, dict[str, int]]:
    """Tie the payoffs of every configured source the index holds; returns {source: rows by
    status}. A second run takes out what the first wrote and writes it again."""
    done: dict[str, dict[str, int]] = {}
    todo: dict[str, Mapping[str, Any] | None] = dict(load_config() if config is None else config)
    for (sid,) in con.execute("SELECT DISTINCT source_id FROM payoff_links").fetchall():
        todo.setdefault(str(sid), None)  # taken out of the config: its rows go
    con.execute(WORDS_MACRO)
    for sid, spec in todo.items():
        con.execute("BEGIN TRANSACTION")
        try:
            _clear(con, sid)
            if spec is None:
                con.execute("COMMIT")
                continue
            _read_index(con, sid)
            counts = solve(con, spec)
            _store(con, sid, "pay_link")
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        if any(counts.values()):
            done[sid] = counts
    return done
