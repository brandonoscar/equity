"""Tie releases (satisfactions) that cite nothing to the mortgages they pay (exact rules, no AI).

Many recorders index a satisfaction without naming the mortgage it pays. The rule this module
replaces closed the newest earlier mortgage on the lot with a shared borrower; after a
refinance that is often the live loan. Here a release closes a mortgage only when the records
leave no other reading.

A release R may pay a mortgage M (a candidate pair) when all of these hold:

  - R and M are on the same lot;
  - M was recorded on or before R;
  - they share a borrower (the same name_key, a key of at least two words);
  - R's releasing party (its lender-side names) is M's lender, an assignee of M on a recorded
    assignment that cites M, or MERS, when MERS is also on M (as lender or assignee);
  - neither is already tied by a citation (a release that cites a mortgage, and the mortgage it
    cites, are settled by that citation and take no part here).

One release closes one mortgage, and one mortgage is closed by at most one release. Within a
group of releases and mortgages joined by candidate pairs, many pairings can fit. A mortgage is
called paid (status 'released_parties') only when every pairing that ties the most releases
needs it; the release that pays it is named only when every such pairing uses the same one.
Any other mortgage with a candidate pair is 'one_of_n': one or more of the group's N candidate
mortgages are paid and the records do not say which. No tie is broken by date.

Inputs, as tables on the connection:
  rl_docs(instrument_uid, lot_uid, doc_type, recorded_on)   doc_type MORTGAGE or RELEASE
  rl_names(instrument_uid, role, k)       role borrower or lender; k a name_key of 2+ words
  rl_assignee(mortgage_uid, k)            assignee name keys of assignments that cite it
  rl_cited(mortgage_uid, release_uid)     releases that cite the mortgage they pay

Output: rl_link(mortgage_uid, status, release_uid, basis, candidates, releases), one row per
mortgage in a group: status 'released_parties' or 'one_of_n'; release_uid set only when one
release pays it in every pairing; basis the releasing party's tie (lender, assignee, mers);
candidates the group's mortgage count; releases its release count.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Any

import duckdb


# MERS (Mortgage Electronic Registration Systems) is named on mortgages as nominee for the
# lender and on releases as the releasing party. A name_key sorts and dedupes words.
def _mers(col: str) -> str:
    return (
        f"(list_has_all(string_split({col}, ' '), ['ELECTRONIC', 'MORTGAGE', 'REGISTRATION'])"
        f" OR list_contains(string_split({col}, ' '), 'MERS'))"
    )


# Words too common in lender names to tie two of them (BANK, NA, INC, FEDERAL ...).
GENERIC = (
    "BANK",
    "NA",
    "N",
    "A",
    "INC",
    "LLC",
    "CORP",
    "CORPORATION",
    "CO",
    "COMPANY",
    "THE",
    "OF",
    "FSB",
    "FEDERAL",
    "NATIONAL",
    "ASSOCIATION",
    "SAVINGS",
    "CREDIT",
    "UNION",
    "FCU",
    "MORTGAGE",
    "MORTGAGES",
    "HOME",
    "LOANS",
    "LOAN",
    "FUNDING",
    "FINANCIAL",
    "SERVICES",
    "SERVICING",
    "LENDING",
    "TRUST",
    "AMERICA",
    "AMERICAN",
    "US",
    "USA",
    "GROUP",
    "LP",
    "LTD",
    "CAPITAL",
    "COMMUNITY",
    "FIRST",
    "AS",
    "FOR",
    "NOMINEE",
    "SUCCESSOR",
    "BY",
    "MERGER",
    "TO",
    "ITS",
    "AND",
    "ELECTRONIC",
    "REGISTRATION",
    "SYSTEMS",
    "MERS",
)

CANDIDATES_SQL = f"""
CREATE OR REPLACE TEMP TABLE rl_pair AS
WITH rel AS (
    SELECT * FROM rl_docs WHERE doc_type = 'RELEASE'
      AND instrument_uid NOT IN (SELECT release_uid FROM rl_cited)),
mtg AS (
    SELECT * FROM rl_docs WHERE doc_type = 'MORTGAGE'
      AND instrument_uid NOT IN (SELECT mortgage_uid FROM rl_cited)),
-- every name that may release a mortgage: its lender and the assignees of recorded assignments
holder AS (
    SELECT instrument_uid AS mortgage_uid, k, 'lender' AS basis
    FROM rl_names WHERE role = 'lender'
    UNION
    SELECT mortgage_uid, k, 'assignee' FROM rl_assignee),
-- same lot, recorded on or before the release, a shared borrower
-- each document's borrower keys as one list: pairs come from the lot first, then the lists are
-- compared (a join on the names themselves filled the disk on New York, PR 318)
bk AS (SELECT instrument_uid, list(DISTINCT k) AS ks FROM rl_names WHERE role = 'borrower'
       GROUP BY instrument_uid),
pair AS (
    SELECT DISTINCT r.instrument_uid AS release_uid, m.instrument_uid AS mortgage_uid
    FROM rel r JOIN mtg m ON m.lot_uid = r.lot_uid AND m.recorded_on <= r.recorded_on
    JOIN bk rb ON rb.instrument_uid = r.instrument_uid
    JOIN bk mb ON mb.instrument_uid = m.instrument_uid
    WHERE list_has_any(rb.ks, mb.ks)),
rk AS (SELECT instrument_uid AS release_uid, k FROM rl_names WHERE role = 'lender'),
tie AS (
    SELECT p.release_uid, p.mortgage_uid,
        min(CASE
            WHEN h.k = rl.k AND NOT {_mers("rl.k")} AND h.basis = 'lender' THEN 1
            WHEN h.k = rl.k AND NOT {_mers("rl.k")} THEN 2
            WHEN {_mers("rl.k")} AND {_mers("h.k")} THEN 3
            -- not a tie, only a doubt: the two names share a distinctive word (4), or MERS is
            -- on one side only (5)
            WHEN len(list_filter(list_intersect(string_split(rl.k, ' '), string_split(h.k, ' ')),
                                 lambda w: w NOT IN {GENERIC})) > 0 THEN 4
            WHEN {_mers("rl.k")} OR {_mers("h.k")} THEN 5
            ELSE 9 END) AS tie
    FROM pair p JOIN rk rl USING (release_uid) JOIN holder h USING (mortgage_uid)
    GROUP BY ALL),
-- releases whose own lender name (not MERS) is a candidate's lender or assignee
named AS (SELECT DISTINCT release_uid FROM tie WHERE tie IN (1, 2))
-- tie 1 lender, 2 assignee, 3 MERS on both: the release may close it. 4 and 5: it may not, but
-- it is a possible answer, as is a mortgage when either side names no lender. A release that
-- names a candidate's own lender is tied by MERS (3, 5) to no other mortgage: a release printed
-- 'LENDER X, MERS as nominee' is X's. tie 9: the names differ; not a candidate.
SELECT release_uid, mortgage_uid, tie FROM (
    SELECT p.release_uid, p.mortgage_uid,
           CASE WHEN t.tie IN (3, 5) AND p.release_uid IN (SELECT release_uid FROM named)
                THEN 9 ELSE coalesce(t.tie, 4) END AS tie
    FROM pair p LEFT JOIN tie t USING (release_uid, mortgage_uid))
WHERE tie < 9
"""  # noqa: S608 - only fixed word lists are interpolated

BASIS = {1: "lender", 2: "assignee", 3: "mers", 4: "doubt", 5: "doubt"}


def _max_matching(
    releases: list[str], adj: dict[str, list[str]], banned: str | None = None
) -> dict[str, str]:
    """A maximum matching release -> mortgage (augmenting paths; groups are small)."""
    owner: dict[str, str] = {}

    def augment(r: str, seen: set[str]) -> bool:
        for m in adj[r]:
            if m == banned or m in seen:
                continue
            seen.add(m)
            if m not in owner or augment(owner[m], seen):
                owner[m] = r
                return True
        return False

    for r in releases:
        augment(r, set())
    return {r: m for m, r in owner.items()}


def resolve(
    pairs: Iterable[tuple[str, str, int]], basis: dict[int, str] | None = None
) -> list[tuple[str, str, str | None, str, int, int]]:
    """Rows (mortgage_uid, status, release_uid, basis, candidates, releases) from candidate
    pairs (release_uid, mortgage_uid, tie); basis names each tie (default BASIS). A pair whose
    tie is above 3 never closes its debt (equity.matching.judgment_releases reuses this)."""
    names = BASIS if basis is None else basis
    adj: dict[str, list[str]] = defaultdict(list)
    radj: dict[str, list[str]] = defaultdict(list)
    tie: dict[tuple[str, str], int] = {}
    for r, m, t in pairs:
        adj[r].append(m)
        radj[m].append(r)
        tie[(r, m)] = t
    for v in adj.values():
        v.sort()
    seen: set[str] = set()
    out = []
    for start in sorted(adj):
        if start in seen:
            continue
        # one group: releases and mortgages joined by candidate pairs
        rels, mtgs, todo = [], [], [("r", start)]
        seen.add(start)
        mseen: set[str] = set()
        while todo:
            kind, x = todo.pop()
            if kind == "r":
                rels.append(x)
                for m in adj[x]:
                    if m not in mseen:
                        mseen.add(m)
                        todo.append(("m", m))
            else:
                mtgs.append(x)
                for r in radj[x]:
                    if r not in seen:
                        seen.add(r)
                        todo.append(("r", r))
        rels.sort()
        mtgs.sort()
        best = _max_matching(rels, adj)
        size = len(best)
        payer = {m: r for r, m in best.items()}
        for m in mtgs:
            # needed by every maximum pairing <=> without it fewer releases can be tied
            needed = m in payer and len(_max_matching(rels, adj, banned=m)) < size
            release = None
            if needed:
                # the same release in every maximum pairing <=> no other release can take it
                # while the rest still pair as many
                others = [r for r in radj[m] if r != payer[m]]
                if not any(_fits(rels, adj, r, m, size) for r in others):
                    release = payer[m]
            ties = [tie[(r, m)] for r in radj[m]] if release is None else [tie[(release, m)]]
            # paid only when needed and the release's party is its lender, an assignee or MERS
            paid = needed and min(ties) <= 3
            out.append(
                (
                    m,
                    "released_parties" if paid else "one_of_n",
                    release if paid else None,
                    names[min(ties)],
                    len(mtgs),
                    len(rels),
                )
            )
    return out


def _fits(rels: list[str], adj: dict[str, list[str]], r: str, m: str, size: int) -> bool:
    """Whether a maximum pairing can pair release r with mortgage m."""
    rest = [x for x in rels if x != r]
    sub = {x: [y for y in adj[x] if y != m] for x in rest}
    return len(_max_matching(rest, sub)) + 1 == size


def link(con: duckdb.DuckDBPyConnection) -> None:
    """Build rl_pair and rl_link from the rl_* input tables."""
    con.execute(CANDIDATES_SQL)
    rows = resolve(
        con.execute("SELECT release_uid, mortgage_uid, tie FROM rl_pair ORDER BY ALL").fetchall()
    )
    con.execute("""CREATE OR REPLACE TEMP TABLE rl_link (mortgage_uid VARCHAR, status VARCHAR,
                   release_uid VARCHAR, basis VARCHAR, candidates INTEGER, releases INTEGER)""")
    if rows:
        con.executemany("INSERT INTO rl_link VALUES (?, ?, ?, ?, ?, ?)", rows)


def connect() -> duckdb.DuckDBPyConnection:
    """An in-memory connection with the matcher's name_key and name_words macros."""
    from equity.matching.resolve import STOP

    con = duckdb.connect()
    stop = ", ".join(f"'{w}'" for w in STOP)
    con.execute(f"""
        CREATE MACRO name_key(n) AS array_to_string(list_sort(list_distinct(list_filter(
            string_split(trim(regexp_replace(upper(coalesce(n, '')), '[^A-Z0-9]+', ' ', 'g')), ' '),
            lambda w: length(w) >= 1 AND w NOT IN ({stop})))), ' ');
        CREATE MACRO name_words(k) AS CASE WHEN k = '' THEN 0 ELSE len(string_split(k, ' ')) END;
    """)
    return con


def for_lot(
    mortgages: list[tuple[str, Any]],
    releases: list[tuple[str, Any]],
    names: list[tuple[str, str, str]],
    assignees: list[tuple[str, str]],
    cited: list[tuple[str, str]],
) -> dict[str, tuple[str, str | None, str, int, int]]:
    """link() on one lot's documents, from printed names: mortgages and releases as
    (uid, recorded_on); names as (uid, role, raw name) with role borrower or lender;
    assignees as (mortgage uid, raw name); cited as (mortgage uid, release uid). Returns
    {mortgage uid: (status, release_uid, basis, candidates, releases)}."""
    con = connect()
    con.execute(
        "CREATE TABLE rl_docs (instrument_uid VARCHAR, lot_uid VARCHAR, "
        "doc_type VARCHAR, recorded_on DATE)"
    )
    con.execute("CREATE TABLE raw_names (instrument_uid VARCHAR, role VARCHAR, n VARCHAR)")
    con.execute("CREATE TABLE raw_assignee (mortgage_uid VARCHAR, n VARCHAR)")
    con.execute("CREATE TABLE rl_cited (mortgage_uid VARCHAR, release_uid VARCHAR)")
    rows = [(u, "LOT", "MORTGAGE", on) for u, on in mortgages if on is not None]
    rows += [(u, "LOT", "RELEASE", on) for u, on in releases if on is not None]
    for table, data, marks in (
        ("rl_docs", rows, 4),
        ("raw_names", names, 3),
        ("raw_assignee", assignees, 2),
        ("rl_cited", cited, 2),
    ):
        if data:
            sql = f"INSERT INTO {table} VALUES ({', '.join('?' * marks)})"  # noqa: S608 - fixed names
            con.executemany(sql, data)
    con.execute("""
        CREATE TABLE rl_names AS SELECT DISTINCT instrument_uid, role, name_key(n) AS k
        FROM raw_names WHERE name_words(name_key(n)) >= 2;
        CREATE TABLE rl_assignee AS SELECT DISTINCT mortgage_uid, name_key(n) AS k
        FROM raw_assignee WHERE name_words(name_key(n)) >= 2;""")
    link(con)
    return {str(r[0]): (str(r[1]), r[2], str(r[3]), int(r[4]), int(r[5]))
            for r in con.execute("SELECT * FROM rl_link").fetchall()}  # fmt: skip


# --- The New York test: releases that cite their mortgage, with the citation hidden ----------

NY_TEST_SQL = """
CREATE TABLE t_inst AS SELECT instrument_uid, doc_type, recorded_on
  FROM read_parquet('{lake}/instrument/*.parquet', union_by_name=true)
  WHERE doc_type IN ('MORTGAGE', 'RELEASE', 'ASSIGNMENT');
CREATE TABLE t_lot AS SELECT DISTINCT instrument_uid, parcel_uid
  FROM read_parquet('{lake}/instrument_parcel/*.parquet', union_by_name=true)
  WHERE instrument_uid IN (SELECT instrument_uid FROM t_inst);
CREATE TABLE t_ref AS SELECT DISTINCT from_uid, to_uid, ref_type
  FROM read_parquet('{lake}/instrument_ref/*.parquet', union_by_name=true)
  WHERE ref_type IN ('releases', 'assigns');
CREATE TABLE t_names AS
SELECT DISTINCT ip.instrument_uid,
       CASE WHEN ip.role IN ('lender', 'creditor') THEN 'lender' ELSE ip.role END AS role,
       name_key(p.raw_name) AS k
FROM read_parquet('{lake}/instrument_party/*.parquet', union_by_name=true) ip
JOIN read_parquet('{lake}/party/*.parquet', union_by_name=true) p USING (party_id)
WHERE ip.role IN ('borrower', 'lender', 'creditor', 'assignee')
  AND ip.instrument_uid IN (SELECT instrument_uid FROM t_inst)
  AND name_words(name_key(p.raw_name)) >= 2;
CREATE TABLE rl_docs AS
SELECT DISTINCT l.instrument_uid, l.parcel_uid AS lot_uid, i.doc_type, i.recorded_on
FROM t_lot l JOIN t_inst i USING (instrument_uid) WHERE i.doc_type IN ('MORTGAGE', 'RELEASE');
CREATE TABLE rl_names AS SELECT * FROM t_names WHERE role IN ('borrower', 'lender');
CREATE TABLE rl_assignee AS
SELECT DISTINCT r.to_uid AS mortgage_uid, n.k FROM t_ref r
JOIN t_names n ON n.instrument_uid = r.from_uid AND n.role = 'assignee'
WHERE r.ref_type = 'assigns';
-- truth: a release citing a mortgage recorded from {since}, on a lot they share
CREATE TABLE truth AS
SELECT DISTINCT r.from_uid AS release_uid, r.to_uid AS mortgage_uid FROM t_ref r
JOIN rl_docs s ON s.instrument_uid = r.from_uid AND s.doc_type = 'RELEASE'
JOIN rl_docs m ON m.instrument_uid = r.to_uid AND m.doc_type = 'MORTGAGE' AND m.lot_uid = s.lot_uid
WHERE r.ref_type = 'releases' AND m.recorded_on >= DATE '{since}';
-- a release citing two mortgages has no single answer: left out
DELETE FROM truth
WHERE release_uid IN (SELECT release_uid FROM truth GROUP BY 1 HAVING count(*) > 1);
CREATE TABLE rl_cited AS
SELECT DISTINCT to_uid AS mortgage_uid, from_uid AS release_uid FROM t_ref
WHERE ref_type = 'releases' AND from_uid NOT IN (SELECT release_uid FROM truth);
-- today's rule (equity.py party_release): the newest earlier uncited mortgage on the lot with a
-- shared borrower
CREATE TABLE old_pick AS
SELECT s.instrument_uid AS release_uid, m.instrument_uid AS mortgage_uid
FROM rl_docs s JOIN rl_docs m ON m.lot_uid = s.lot_uid AND m.doc_type = 'MORTGAGE'
                             AND m.recorded_on <= s.recorded_on
WHERE s.doc_type = 'RELEASE' AND s.instrument_uid IN (SELECT release_uid FROM truth)
  AND m.instrument_uid NOT IN (SELECT mortgage_uid FROM rl_cited)
  AND EXISTS (SELECT 1 FROM rl_names sn JOIN rl_names mn ON mn.instrument_uid = m.instrument_uid
              AND mn.role = 'borrower' AND mn.k = sn.k
              WHERE sn.instrument_uid = s.instrument_uid AND sn.role = 'borrower')
QUALIFY row_number() OVER (PARTITION BY s.instrument_uid
                           ORDER BY m.recorded_on DESC, m.instrument_uid DESC) = 1;
"""


def ny_test(lake: str, since: str = "2016-01-01") -> dict[str, int]:
    """Score today's rule and this module on releases that cite their mortgage, citation
    hidden. lake: a folder holding ny.nyc.acris.real's instrument, instrument_ref,
    instrument_parcel, instrument_party and party parts."""
    con = connect()
    con.execute(NY_TEST_SQL.format(lake=lake, since=since))
    link(con)

    def q(sql: str) -> int:
        row = con.execute(sql).fetchone()
        return int(row[0]) if row else 0

    out = {
        "test_releases": q("SELECT count(*) FROM truth"),
        "old_picked": q("SELECT count(*) FROM old_pick"),
        "old_right": q(
            "SELECT count(*) FROM old_pick JOIN truth USING (release_uid, mortgage_uid)"
        ),
        # the truth mortgage's status under the new rule
        "new_truth_paid": q("""SELECT count(*) FROM truth t JOIN rl_link l USING (mortgage_uid)
                               WHERE l.status = 'released_parties'"""),
        "new_truth_one_of_n": q("""SELECT count(*) FROM truth t JOIN rl_link l USING (mortgage_uid)
                                   WHERE l.status = 'one_of_n'"""),
        # releases the new rule names as paying one mortgage
        "new_named": q("SELECT count(*) FROM rl_link l JOIN truth t USING (release_uid)"),
        "new_named_right": q("""SELECT count(*) FROM rl_link l JOIN truth t
                                USING (release_uid, mortgage_uid)"""),
        # every mortgage called paid in a group that holds a test release, scored: right when a
        # test release cites it; wrong when it is no test answer and every release that could
        # pay it is a test release (whose citations name other mortgages); otherwise unknown
        # (an uncited release could pay it)
        "called_paid": q("""SELECT count(*) FROM rl_link l WHERE status = 'released_parties'
            AND EXISTS (SELECT 1 FROM rl_pair p JOIN truth t USING (release_uid)
                        WHERE p.mortgage_uid = l.mortgage_uid)"""),
        "called_paid_right": q("""SELECT count(*) FROM rl_link l WHERE status = 'released_parties'
            AND mortgage_uid IN (SELECT mortgage_uid FROM truth)"""),
        "called_paid_wrong": q("""SELECT count(*) FROM rl_link l WHERE status = 'released_parties'
            AND mortgage_uid NOT IN (SELECT mortgage_uid FROM truth)
            AND EXISTS (SELECT 1 FROM rl_pair p WHERE p.mortgage_uid = l.mortgage_uid)
            AND NOT EXISTS (SELECT 1 FROM rl_pair p WHERE p.mortgage_uid = l.mortgage_uid
                            AND p.release_uid NOT IN (SELECT release_uid FROM truth))"""),
    }
    return out


if __name__ == "__main__":  # pragma: no cover
    import json
    import sys

    print(json.dumps(ny_test(*sys.argv[1:]), indent=1))
