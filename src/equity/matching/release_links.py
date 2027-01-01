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

A release whose lender is only a doubt (the names share a word, or MERS stands on one side) still
closes a mortgage when the borrowers' whole time as owners is on the record (basis 'purchase'):

  - every borrower the release names bought the lot by one recorded deed, on or before the
    release's day, and none of them conveyed the lot on or before that deed;
  - exactly one uncited mortgage recorded on the lot by then has one of them as borrower;
  - the release came 90 days or more after that mortgage.

No loan from before the index can then explain the release. Of 10,011 New York releases by
owners whose purchase is recorded, 2.2% have no mortgage of theirs on the lot: the share of loans
the index misses (docs/release_links.md).

And a release that comes within 90 days of a mortgage is only a doubt for it, whatever its
lender, unless the borrowers' purchase is on the record as above: a refinance's new loan is
recorded weeks before the release of the old one, which may be older than the index. Before this
rule such a release closed the new loan (docs/release_links.md). When the borrower also has an
older candidate, recorded 90 days or more before the release, a mortgage under 60 days old is no
candidate at all: in four counties that print the loan each release pays, the older one is it in
31,313 of 31,533.

Two borrowers with one name_key are one person only when their printed suffixes do not say
otherwise (name_key drops them): PAT TESTOWNER SR's payoff pays no loan of PAT TESTOWNER JR. When
only one of the two papers prints a suffix the pair is a doubt, unless another borrower they share
settles it; no co-borrower settles a JR against a SR.

A paper loaded twice is one paper. An index gives a paper one id, so two ids in one index are two
papers. Papers of two indexes, on one lot and of one day, with the same borrowers (and, for a
mortgage, the same lenders) are copies: the index with the most of them is read. A copy of a
release pays nothing more; a copy of a mortgage is closed when every mortgage it may be a copy of
is.

One release closes one mortgage, and one mortgage is closed by at most one release. Within a
group of releases and mortgages joined by candidate pairs, many pairings can fit. A mortgage is
called paid (status 'released_parties') only when every pairing that ties the most releases
needs it; the release that pays it is named only when every such pairing uses the same one.
A doubt is no proof: a release with nothing but doubtful pairs may pay a loan the index does not
hold, so it never pushes another release onto a mortgage, and what holds only if a doubtful pair is
true does not hold.
Any other mortgage with a candidate pair is 'one_of_n': one or more of the group's N candidate
mortgages are paid and the records do not say which. Beyond the two day counts above, no tie is
broken by date.

Inputs, as tables on the connection:
  rl_docs(instrument_uid, lot_uid, doc_type, recorded_on)   doc_type MORTGAGE or RELEASE
  rl_names(instrument_uid, role, k)       role borrower or lender; k a name_key of 2+ words, or
                                          a lender's of one (usable_name)
  rl_assignee(mortgage_uid, k)            assignee name keys of assignments that cite it
  rl_cited(mortgage_uid, release_uid)     releases that cite the mortgage they pay
  rl_deeds(instrument_uid, lot_uid, recorded_on, side, k)   optional: recorded deeds, side
                                          grantee or grantor; without it no purchase is known
  rl_suffix(instrument_uid, k, sfx)       optional: the printed suffix (suffix_sql) of a borrower,
                                          or of a deed's buyer, '' for none; without it no
                                          suffix is known
  rl_source(instrument_uid, source)       optional: the index each paper comes from; without it
                                          no paper is known to be a copy

Output: rl_link(mortgage_uid, status, release_uid, basis, candidates, releases), one row per
mortgage in a group: status 'released_parties' or 'one_of_n'; release_uid set only when one
release pays it in every pairing; basis the releasing party's tie (lender, assignee, mers,
purchase; copy for a mortgage whose other copy a release cites);
candidates the group's mortgage count; releases its release count.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from typing import Any

import duckdb


# MERS (Mortgage Electronic Registration Systems) is named on mortgages as nominee for the
# lender and on releases as the releasing party. A name_key sorts and dedupes words.
def suffix_sql(col: str) -> str:
    """SQL for the generational suffixes a printed name carries (JR, SR, II, III, IV), '' for
    none: name_key drops them, and a father and a son share a name_key."""
    return (
        f"array_to_string(list_sort(list_distinct(regexp_extract_all(regexp_replace(upper("
        f"coalesce({col}, '')), '[^A-Z0-9]+', ' ', 'g'), '\\b(JR|SR|II|III|IV)\\b'))), ' ')"
    )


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


def usable_name(k: str, role: str | None = None) -> str:
    """SQL: may this name_key tie two papers? A borrower needs two words. A lender or assignee
    may have one, as the short names a county prints (MERS, PSECU, LINKBANK), when it has four
    characters or more and is no common lender word (BANK, HOME). `role` is the SQL of the
    paper's role; None when every name read is a lender's or an assignee's."""
    one = f"(length({k}) >= 4 AND ({k} = 'MERS' OR {k} NOT IN {GENERIC}))"
    lender = one if role is None else f"({role} IN ('lender', 'creditor') AND {one})"
    return f"(name_words({k}) >= 2 OR {lender})"


CANDIDATES_SQL = f"""
CREATE OR REPLACE TEMP TABLE rl_pair AS
WITH rel AS (
    SELECT * FROM rl_docs WHERE doc_type = 'RELEASE'
      AND instrument_uid NOT IN (SELECT release_uid FROM rl_cited)
      AND instrument_uid NOT IN (SELECT copy_uid FROM rl_copy)),
mtg AS (
    SELECT * FROM rl_docs WHERE doc_type = 'MORTGAGE'
      AND instrument_uid NOT IN (SELECT copy_uid FROM rl_copy)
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
-- whole: each key with its suffix; bare: the keys printed without one, which may be anyone's of
-- that name. A shared key with two different suffixes is two people.
bk AS (SELECT n.instrument_uid, list(DISTINCT n.k) AS ks,
              list(DISTINCT n.k || '|' || coalesce(s.sfx, '')) AS whole,
              coalesce(list(DISTINCT n.k) FILTER (WHERE coalesce(s.sfx, '') = ''), []) AS bare,
              coalesce(list(DISTINCT n.k) FILTER (WHERE s.sfx <> ''), []) AS marked
       FROM rl_names n LEFT JOIN rl_suffix s ON s.instrument_uid = n.instrument_uid AND s.k = n.k
       WHERE n.role = 'borrower' GROUP BY n.instrument_uid),
pair AS (
    SELECT DISTINCT r.instrument_uid AS release_uid, m.instrument_uid AS mortgage_uid,
           list_has_any(rb.whole, mb.whole) AND len(list_filter(
               list_intersect(rb.marked, mb.marked), lambda k: NOT list_contains(list_transform(
                   list_intersect(rb.whole, mb.whole), lambda w: split_part(w, '|', 1)), k))) = 0
               AS same_person
    FROM rel r JOIN mtg m ON m.lot_uid = r.lot_uid AND m.recorded_on <= r.recorded_on
    JOIN bk rb ON rb.instrument_uid = r.instrument_uid
    JOIN bk mb ON mb.instrument_uid = m.instrument_uid
    WHERE list_has_any(rb.whole, mb.whole)
       OR list_has_any(rb.bare, mb.ks) OR list_has_any(rb.ks, mb.bare)),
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
-- same_person false: only one of the two papers prints the borrower's suffix, or a borrower they
-- share stands beside a JR on one and a SR of that name on the other.
SELECT release_uid, mortgage_uid, tie, same_person FROM (
    SELECT p.release_uid, p.mortgage_uid, p.same_person,
           CASE WHEN t.tie IN (3, 5) AND p.release_uid IN (SELECT release_uid FROM named)
                THEN 9 ELSE coalesce(t.tie, 4) END AS tie
    FROM pair p LEFT JOIN tie t USING (release_uid, mortgage_uid))
WHERE tie < 9
"""  # noqa: S608 - only fixed word lists are interpolated

# A release this soon after a loan more often pays the older loan it refinanced.
SOON_DAYS = 90
# With an older candidate on the lot (SOON_DAYS or more), it is not the loan this new.
NEW_DAYS = 60

# One paper loaded from two indexes. An index gives a paper one id, so two ids in one index are two
# papers; papers of two indexes on one lot, of one day and kind, with the same borrowers (suffixes
# and all), and for a mortgage the same lenders, are copies. The index that holds the most of them
# is read (then the one whose papers cite, then the one that prints more lots) and the others' are
# copies: rl_copy, with the papers they repeat. A release that cites its mortgage in another index
# uses up one here.
COPY_SQL = """
CREATE OR REPLACE TEMP TABLE rl_copy AS
WITH doc AS (
    SELECT DISTINCT d.instrument_uid, d.lot_uid, d.recorded_on, d.doc_type, s.source,
           coalesce(d.instrument_uid IN (SELECT release_uid FROM rl_cited
                    UNION ALL SELECT mortgage_uid FROM rl_cited), false) AS cites
    FROM rl_docs d JOIN rl_source s USING (instrument_uid)),
day AS (  -- the days on which a lot has papers of two indexes
    SELECT lot_uid, recorded_on, doc_type FROM doc GROUP BY ALL HAVING count(DISTINCT source) > 1),
near AS (SELECT doc.* FROM doc JOIN day USING (lot_uid, recorded_on, doc_type)),
who AS (
    SELECT n.instrument_uid,
           list(DISTINCT n.k || '|' || coalesce(s.sfx, '')
                ORDER BY n.k || '|' || coalesce(s.sfx, ''))
               FILTER (WHERE n.role = 'borrower') AS borrowers,
           list(DISTINCT n.k ORDER BY n.k) FILTER (WHERE n.role = 'lender') AS lenders
    FROM rl_names n LEFT JOIN rl_suffix s ON s.instrument_uid = n.instrument_uid AND s.k = n.k
                                         AND n.role = 'borrower'
    WHERE n.instrument_uid IN (SELECT instrument_uid FROM near) GROUP BY n.instrument_uid),
lots AS (SELECT instrument_uid, count(DISTINCT lot_uid) AS lots FROM rl_docs
         WHERE instrument_uid IN (SELECT instrument_uid FROM near) GROUP BY instrument_uid),
paper AS (
    SELECT near.*, lots.lots, md5(concat_ws('~', near.lot_uid, near.recorded_on, near.doc_type,
               w.borrowers::VARCHAR,
               -- indexes print a payoff's lenders in different ways; one left out closes nothing
               CASE WHEN near.doc_type = 'RELEASE' THEN '' ELSE w.lenders::VARCHAR END)) AS grp
    FROM near JOIN who w USING (instrument_uid) JOIN lots USING (instrument_uid)
    WHERE w.borrowers IS NOT NULL),
by_source AS (
    SELECT grp, source, count(*) AS n, count(*) FILTER (WHERE cites) AS cites, max(lots) AS lots
    FROM paper GROUP BY grp, source),
picked AS (  -- first: the index that is read; elsewhere: the settled papers of the others
    SELECT grp, arg_min(source, place) AS first, count(*) AS sources,
           max(cites) FILTER (WHERE place > 1) AS elsewhere
    FROM (SELECT *, row_number() OVER (PARTITION BY grp
              ORDER BY n DESC, cites DESC, lots DESC, source) AS place FROM by_source)
    GROUP BY grp HAVING count(*) > 1),
ranked AS (
    SELECT p.*, k.first, coalesce(k.elsewhere, 0) AS elsewhere,
           row_number() OVER (PARTITION BY p.grp, p.source, p.cites
                              ORDER BY p.instrument_uid) AS nth,
           count(*) FILTER (WHERE p.cites) OVER (PARTITION BY p.grp, p.source) AS own
    FROM paper p JOIN picked k USING (grp))
SELECT DISTINCT r.instrument_uid AS copy_uid, r.doc_type, o.instrument_uid AS paper_uid
FROM ranked r JOIN ranked o ON o.grp = r.grp AND o.instrument_uid <> r.instrument_uid
WHERE NOT r.cites
  AND ((r.source <> r.first AND o.source = r.first)
       OR (r.source = r.first AND r.nth <= r.elsewhere - r.own AND o.source <> r.first
           AND o.cites))
"""

# The releases whose borrowers bought every lot they name by a recorded deed, with no earlier
# conveyance by any of them: no loan of theirs can be older than the index.
BOUGHT_SQL = """
CREATE OR REPLACE TEMP TABLE rl_bought AS
WITH rel AS (SELECT * FROM rl_docs WHERE instrument_uid IN (SELECT release_uid FROM rl_pair)),
bk AS (SELECT instrument_uid, list(DISTINCT k) AS ks FROM rl_names WHERE role = 'borrower'
       GROUP BY instrument_uid),
side AS (SELECT instrument_uid, lot_uid, side, any_value(recorded_on) AS recorded_on,
                list(DISTINCT k) AS ks
         FROM rl_deeds WHERE lot_uid IN (SELECT lot_uid FROM rel) GROUP BY ALL),
bought AS (
    SELECT DISTINCT r.instrument_uid, r.lot_uid
    FROM rel r JOIN bk b USING (instrument_uid)
    JOIN side g ON g.lot_uid = r.lot_uid AND g.side = 'grantee'
               AND g.recorded_on <= r.recorded_on AND list_has_all(g.ks, b.ks)
    WHERE NOT EXISTS (SELECT 1 FROM side o WHERE o.lot_uid = r.lot_uid
                        AND o.side = 'grantor' AND o.recorded_on <= g.recorded_on
                        AND list_has_any(o.ks, b.ks))
      -- PAT JR's purchase says nothing of PAT SR
      AND NOT EXISTS (SELECT 1 FROM rl_suffix x JOIN rl_suffix y ON y.k = x.k AND y.sfx <> x.sfx
                      WHERE x.instrument_uid = r.instrument_uid AND x.sfx <> '' AND y.sfx <> ''
                        AND y.instrument_uid = g.instrument_uid))
SELECT r.instrument_uid AS release_uid
FROM rel r LEFT JOIN bought b USING (instrument_uid, lot_uid)
GROUP BY r.instrument_uid HAVING count(DISTINCT r.lot_uid) = count(DISTINCT b.lot_uid)
"""

PURCHASE_SQL = f"""
CREATE OR REPLACE TEMP TABLE rl_age AS
SELECT p.release_uid, p.mortgage_uid,
       min(date_diff('day', m.recorded_on, r.recorded_on)) AS days
FROM rl_pair p JOIN rl_docs r ON r.instrument_uid = p.release_uid
JOIN rl_docs m ON m.instrument_uid = p.mortgage_uid GROUP BY ALL;
-- a refinance: the release pays the older loan, never the one that replaced it
CREATE OR REPLACE TEMP TABLE rl_new AS
SELECT release_uid, mortgage_uid FROM rl_age WHERE days < {NEW_DAYS}
  AND release_uid IN (SELECT release_uid FROM rl_age WHERE days >= {SOON_DAYS});
DELETE FROM rl_pair WHERE (release_uid, mortgage_uid)
    IN (SELECT (release_uid, mortgage_uid) FROM rl_new);
CREATE OR REPLACE TEMP TABLE rl_soon AS
SELECT release_uid, mortgage_uid FROM rl_age WHERE days < {SOON_DAYS};
-- too soon after the loan, and an older loan is possible: a doubt
UPDATE rl_pair SET tie = 4 FROM rl_soon s
WHERE s.release_uid = rl_pair.release_uid AND s.mortgage_uid = rl_pair.mortgage_uid
  AND tie IN (1, 2, 3) AND rl_pair.release_uid NOT IN (SELECT release_uid FROM rl_bought);
-- a doubtful pair of a release whose borrowers' purchase is on the record and who have one
-- mortgage on the lot in all, whoever its lender
UPDATE rl_pair SET tie = 0 WHERE tie IN (4, 5)
  AND release_uid IN (SELECT release_uid FROM rl_bought)
  AND (release_uid, mortgage_uid) NOT IN (SELECT (release_uid, mortgage_uid) FROM rl_soon)
  AND release_uid IN (
    SELECT r.instrument_uid FROM rl_docs r
    JOIN rl_docs m ON m.lot_uid = r.lot_uid AND m.doc_type = 'MORTGAGE'
                  AND m.recorded_on <= r.recorded_on
    JOIN rl_names rb ON rb.instrument_uid = r.instrument_uid AND rb.role = 'borrower'
    JOIN rl_names mb ON mb.instrument_uid = m.instrument_uid AND mb.role = 'borrower'
                    AND mb.k = rb.k
    LEFT JOIN rl_again a ON a.uid = m.instrument_uid
    WHERE r.instrument_uid IN (SELECT release_uid FROM rl_bought)
      AND m.instrument_uid NOT IN (SELECT mortgage_uid FROM rl_cited)
      AND (r.instrument_uid, m.instrument_uid)
          NOT IN (SELECT (release_uid, mortgage_uid) FROM rl_new)
    GROUP BY r.instrument_uid HAVING count(DISTINCT coalesce(a.loan, m.instrument_uid)) = 1)
"""  # noqa: S608 - only the two day counts are interpolated

# Only one of the papers prints the borrower's suffix: whoever the lender is, it may be a father's
# payoff of another loan.
SUFFIX_SQL = "UPDATE rl_pair SET tie = 4 WHERE NOT same_person"

# The optional input tables, and their columns when the caller gives none.
OPTIONAL = {
    "rl_deeds": "instrument_uid VARCHAR, lot_uid VARCHAR, recorded_on DATE, side VARCHAR, "
    "k VARCHAR",
    "rl_suffix": "instrument_uid VARCHAR, k VARCHAR, sfx VARCHAR",
    "rl_source": "instrument_uid VARCHAR, source VARCHAR",
    # the papers of one loan recorded twice, for a caller that reads them as one
    "rl_again": "loan VARCHAR, uid VARCHAR",
}

# A pair whose tie is above this is a doubt: a possible answer that closes nothing.
SURE = 3

BASIS = {0: "purchase", 1: "lender", 2: "assignee", 3: "mers", 4: "doubt", 5: "doubt"}


# (mortgage_uid, status, release_uid, basis, candidates, releases)
Row = tuple[str, str, str | None, str, int, int]


def _max_matching(releases: list[str], adj: dict[str, list[str]]) -> dict[str, str]:
    """A maximum matching release -> mortgage (shortest augmenting paths)."""
    payer: dict[str, str] = {}
    pays: dict[str, str] = {}
    for start in releases:
        came: dict[str, str] = {}  # mortgage -> the release it was reached from
        todo = [start]
        free = None
        for r in todo:  # breadth first; todo grows as payers are displaced
            for m in adj[r]:
                if m in came:
                    continue
                came[m] = r
                if m not in payer:
                    free = m
                    break
                todo.append(payer[m])
            if free is not None:
                break
        while free is not None:  # shift every release on the path along by one
            r = came[free]
            payer[free], after = r, pays.get(r)
            pays[r], free = free, after
    return pays


def _reached(starts: list[str], step: Callable[[str], Iterable[str]]) -> set[str]:
    seen = set(starts)
    todo = list(starts)
    for x in todo:
        for y in step(x):
            if y not in seen:
                seen.add(y)
                todo.append(y)
    return seen


def _group(start: str, adj: dict[str, list[str]], radj: dict[str, list[str]]) -> set[str]:
    """Every release joined to start through mortgages they share. Each mortgage's releases are
    read once: when all of a lot's releases fit all its mortgages, reading them again from every
    release takes releases x mortgages x releases steps."""
    read: set[str] = set()

    def step(r: str) -> Iterable[str]:
        for m in adj[r]:
            if m not in read:
                read.add(m)
                yield from radj[m]

    return _reached([start], step)


def _rings(rels: list[str], adj: dict[str, list[str]], pays: dict[str, str]) -> dict[str, int]:
    """The strongly connected group of each paired release, where a release leads to the payers
    of its other mortgages: two releases of one group can trade mortgages round a ring."""
    payer = {m: r for r, m in pays.items()}
    ahead = {r: [payer[m] for m in adj[r] if m in payer and payer[m] != r] for r in rels}
    back: dict[str, list[str]] = defaultdict(list)
    for r, others in ahead.items():
        for o in others:
            back[o].append(r)
    seen: set[str] = set()
    order: list[str] = []  # by finishing time
    for start in rels:
        if start in seen:
            continue
        seen.add(start)
        stack = [(start, iter(ahead[start]))]
        while stack:
            r, rest = stack[-1]
            nxt = next((o for o in rest if o not in seen), None)
            if nxt is None:
                order.append(r)
                stack.pop()
            else:
                seen.add(nxt)
                stack.append((nxt, iter(ahead[nxt])))
    ring: dict[str, int] = {}
    for n, start in enumerate(reversed(order)):
        if start not in ring:
            for r in _reached([start], lambda x: (o for o in back[x] if o not in ring)):
                ring[r] = n
    return ring


def _needed(rels: list[str], adj: dict[str, list[str]]) -> dict[str, str | None]:
    """The mortgages every maximum pairing needs, each with the release that pays it in all of
    them (None when more than one can). One pairing answers for all: any other differs from it
    by paths that start at an unpaired release or mortgage, and by rings."""
    pays = _max_matching(rels, adj)
    payer = {m: r for r, m in pays.items()}
    radj: dict[str, list[str]] = defaultdict(list)
    for r in rels:
        for m in adj[r]:
            radj[m].append(r)
    # a mortgage left out of some maximum pairing: from an unpaid one, a release that could pay
    # it gives up its own
    spare = _reached([m for m in radj if m not in payer],
                     lambda m: (pays[r] for r in radj[m] if r in pays))  # fmt: skip
    # a release left out of some maximum pairing, by the same walk from the other side
    idle = _reached([r for r in rels if r not in pays],
                    lambda r: (payer[m] for m in adj[r] if m in payer))  # fmt: skip
    ring = _rings(rels, adj, pays)
    out: dict[str, str | None] = {}
    for m, r in payer.items():
        if m not in spare:
            other = any(o in idle or ring[o] == ring[r] for o in radj[m] if o != r)
            out[m] = None if other else r
    return out


def resolve(
    pairs: Iterable[tuple[str, str, int]], basis: dict[int, str] | None = None
) -> list[Row]:
    """Rows (mortgage_uid, status, release_uid, basis, candidates, releases) from candidate
    pairs (release_uid, mortgage_uid, tie); basis names each tie (default BASIS). A pair whose
    tie is above SURE is a doubt: it never closes its debt, and no debt is closed because of it.
    A debt is paid only when it is needed both by the releases with a sure pair, whatever they
    pay, and by the sure pairs alone (equity.matching.judgment_releases, county_payoffs and
    lien_releases reuse this)."""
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
        rels = sorted(_group(start, adj, radj))
        seen.update(rels)
        mtgs = sorted({m for r in rels for m in adj[r]})
        sure = {r: [m for m in adj[r] if tie[(r, m)] <= SURE] for r in rels}
        firm = [r for r in rels if sure[r]]
        any_way = _needed(firm, adj)
        by_sure = _needed(firm, sure)
        for m in mtgs:
            paid = m in any_way and m in by_sure
            release = any_way[m] if paid and any_way[m] == by_sure[m] else None
            ties = [tie[(r, m)] for r in radj[m]] if release is None else [tie[(release, m)]]
            out.append(
                (
                    m,
                    "released_parties" if paid else "one_of_n",
                    release,
                    names[min(ties)],
                    len(mtgs),
                    len(rels),
                )
            )
    return out


def _copies(con: duckdb.DuckDBPyConnection, rows: list[Row]) -> list[Row]:
    """The rows of mortgages that are copies: paid when every paper they may repeat is, by these
    rows or by a citation."""
    of: dict[str, list[tuple[str, str | None]]] = defaultdict(list)
    for copy, paper, release in con.execute("""
            SELECT c.copy_uid, c.paper_uid, any_value(r.release_uid)
            FROM rl_copy c LEFT JOIN rl_cited r ON r.mortgage_uid = c.paper_uid
            WHERE c.doc_type = 'MORTGAGE' GROUP BY ALL ORDER BY ALL""").fetchall():
        of[copy].append((paper, release))
    known = {r[0]: r for r in rows}
    out: list[Row] = []
    for copy, papers in of.items():
        got = [(paper, "released_parties", release, "copy", 1, 1) if release else known.get(paper)
               for paper, release in papers]  # fmt: skip
        found = [g for g in got if g is not None]
        if not found:
            continue
        paid = len(found) == len(got) and all(g[1] == "released_parties" for g in found)
        first = found[0]
        out.append((copy, "released_parties" if paid else "one_of_n",
                    first[2] if paid and len(got) == 1 else None, *first[3:]))  # fmt: skip
    return out


def link(con: duckdb.DuckDBPyConnection) -> None:
    """Build rl_pair and rl_link from the rl_* input tables."""
    have = {r[0] for r in con.execute("SELECT table_name FROM duckdb_tables()").fetchall()}
    for table, cols in OPTIONAL.items():
        if table not in have:
            con.execute(f"CREATE TEMP TABLE {table} ({cols})")
    con.execute(COPY_SQL)
    con.execute(CANDIDATES_SQL)
    con.execute(BOUGHT_SQL)
    con.execute(PURCHASE_SQL)
    con.execute(SUFFIX_SQL)
    settle(con)


def settle(con: duckdb.DuckDBPyConnection) -> None:
    """Build rl_link from rl_pair (and the copies)."""
    rows = resolve(
        con.execute("SELECT release_uid, mortgage_uid, tie FROM rl_pair ORDER BY ALL").fetchall()
    )
    con.execute("""CREATE OR REPLACE TEMP TABLE rl_link (mortgage_uid VARCHAR, status VARCHAR,
                   release_uid VARCHAR, basis VARCHAR, candidates INTEGER, releases INTEGER)""")
    rows += _copies(con, rows)
    if rows:  # as columns: a row at a time takes a minute on a county
        con.execute("INSERT INTO rl_link SELECT unnest(?), unnest(?), unnest(?), unnest(?), "
                    "unnest(?), unnest(?)", [list(c) for c in zip(*rows, strict=True)])  # fmt: skip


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
    deeds: Iterable[tuple[str, Any, str, str, str | None]] = (),
    sources: Iterable[tuple[str, str]] = (),
    elsewhere: Iterable[tuple[str, str, str, Any]] = (),
) -> dict[str, tuple[str, str | None, str, int, int]]:
    """link() on one lot's documents, from printed names: mortgages and releases as
    (uid, recorded_on); names as (uid, role, raw name) with role borrower or lender;
    assignees as (mortgage uid, raw name); cited as (mortgage uid, release uid); deeds as (uid,
    recorded_on, grantee or grantor, raw name, lot, None for this one); sources as (uid, the index
    it comes from); elsewhere as (uid, lot, MORTGAGE or RELEASE, recorded_on), the papers of the
    other lots these releases are also recorded on, with their names in names: a release of two
    lots may pay the loan on the other one. Returns
    {mortgage uid: (status, release_uid, basis, candidates, releases)}."""
    con = connect()
    con.execute(
        "CREATE TABLE rl_docs (instrument_uid VARCHAR, lot_uid VARCHAR, "
        "doc_type VARCHAR, recorded_on DATE)"
    )
    con.execute("CREATE TABLE raw_names (instrument_uid VARCHAR, role VARCHAR, n VARCHAR)")
    con.execute("CREATE TABLE raw_assignee (mortgage_uid VARCHAR, n VARCHAR)")
    con.execute("CREATE TABLE rl_cited (mortgage_uid VARCHAR, release_uid VARCHAR)")
    con.execute("CREATE TABLE raw_deed (u VARCHAR, d DATE, side VARCHAR, n VARCHAR, lot VARCHAR)")
    con.execute(f"CREATE TABLE rl_source ({OPTIONAL['rl_source']})")
    rows = [(u, "LOT", "MORTGAGE", on) for u, on in mortgages if on is not None]
    rows += [(u, "LOT", "RELEASE", on) for u, on in releases if on is not None]
    rows += [(u, f"LOT {lot}", kind, on) for u, lot, kind, on in elsewhere if on is not None]
    for table, data, marks in (
        ("rl_docs", rows, 4),
        ("raw_names", names, 3),
        ("raw_assignee", assignees, 2),
        ("rl_cited", cited, 2),
        ("raw_deed", [d for d in deeds if d[1] is not None], 5),
        ("rl_source", list(sources), 2),
    ):
        if data:
            sql = f"INSERT INTO {table} VALUES ({', '.join('?' * marks)})"  # noqa: S608 - fixed names
            con.executemany(sql, data)
    con.execute(f"""
        CREATE TABLE rl_names AS SELECT DISTINCT instrument_uid, role, name_key(n) AS k
        FROM raw_names WHERE {usable_name("name_key(n)", "role")};
        CREATE TABLE rl_suffix AS
        SELECT DISTINCT instrument_uid, name_key(n) AS k, {suffix_sql("n")} AS sfx
        FROM (SELECT instrument_uid, n FROM raw_names WHERE role = 'borrower'
              UNION SELECT u, n FROM raw_deed WHERE side = 'grantee')
        WHERE name_words(name_key(n)) >= 2;
        CREATE TABLE rl_assignee AS SELECT DISTINCT mortgage_uid, name_key(n) AS k
        FROM raw_assignee WHERE {usable_name("name_key(n)")};
        CREATE TABLE rl_deeds AS SELECT DISTINCT u AS instrument_uid,
            coalesce('LOT ' || lot, 'LOT') AS lot_uid,
            d AS recorded_on, side, name_key(n) AS k
        FROM raw_deed WHERE name_words(name_key(n)) >= 2;""")  # noqa: S608 - a fixed expression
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
