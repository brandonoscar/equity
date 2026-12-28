"""Tie assignments that cite no mortgage to the mortgage they assign (exact rules, no AI).

A buyer deals with whoever holds a loan now. Many recorders index an assignment of mortgage
without naming the mortgage it assigns, so the holder of record is lost at the first uncited
transfer. This module ties such an assignment to a mortgage only when the records leave no
other reading, and says so when they do not.

For an assignment A on a lot, a mortgage M on the same lot is a candidate when, in order:

  1. seller   A's assignor is M's holder at A's date: its lender until a known assignment of
              M, then that assignment's assignee (holder_at). Tie 1: the same name key;
              tie 3: MERS on both sides (MERS as nominee); tie 4 (a doubt): the two names
              share a word that is not generic. A past holder that has assigned M away is
              not its holder. Names that differ otherwise: not a candidate.
  2. borrower where A prints a borrower and M does too, they share one (else not a candidate);
  3. date     M was recorded on or before A.

Known assignments are those that cite their mortgage, and those this module has tied, taken
in date order (an assignment tied today can make a later one decidable). A is tied
(status 'linked') only when it has exactly one candidate and the tie is 1 or 3. Otherwise:

  one_of_n      several candidates, or one held only by a doubt: one or more of the N is
                assigned, and the records do not say which (an assignment may carry every
                loan its assignor holds on the lot). No candidate is picked by date.
  coverage_gap  one candidate among the records loaded, but the records begin after the
                lot's owner took title (covered_from, below), so an older mortgage that is
                not loaded could be the one assigned. Not tied.
  no_candidate  no mortgage on the lot fits: its mortgage is not loaded, or the seller is
                not its holder of record (an unrecorded transfer: a gap in the chain).

A known assignment whose assignor is not M's holder at its date marks a gap in M's chain
(chain_gaps): the record skips a transfer, so the holder of record may not be who holds it.

Coverage. Where the loaded records begin on covered_from (a source loaded for some years
only), a mortgage counts as covered only when its borrower took title on the lot by a deed
recorded on or after covered_from and on or before the mortgage: every mortgage of that owner
is then loaded. A deed whose grantor is also its grantee (an owner deeding to itself and
another) is no new title. Without covered_from (the whole history is loaded) every mortgage
is covered.

Inputs, as tables on the connection:
  al_docs(instrument_uid, lot_uid, doc_type, recorded_on)  doc_type MORTGAGE, ASSIGNMENT or
                                     DEED (deeds are read only for coverage)
  al_names(instrument_uid, role, k)  role borrower, lender, assignor, assignee, grantee or
                                     grantor; k
                                     a name_key of 2+ words
  al_cited(assignment_uid, mortgage_uid)  assignments that cite the mortgage they assign

Output: al_link(assignment_uid, status, mortgage_uid, basis, candidates), one row per uncited
assignment; mortgage_uid set only when linked; basis the seller's tie (holder, mers, doubt).
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

import duckdb

from equity.matching.release_links import GENERIC as LENDER_GENERIC

_GENERIC = frozenset(LENDER_GENERIC)
BASIS = {1: "holder", 3: "mers", 4: "doubt"}


def is_mers(k: str) -> bool:
    w = set(k.split())
    return "MERS" in w or {"ELECTRONIC", "MORTGAGE", "REGISTRATION"} <= w


def tie(sellers: set[str], holders: set[str]) -> int | None:
    """The seller's tie to a holder set: 1 the same key (not MERS), 3 MERS on both, 4 a
    shared distinctive word, None no tie."""
    if any(s == h and not is_mers(s) for s in sellers for h in holders):
        return 1
    if any(is_mers(s) for s in sellers) and any(is_mers(h) for h in holders):
        return 3
    for s in sellers:
        for h in holders:
            if not (is_mers(s) or is_mers(h)) and (set(s.split()) & set(h.split())) - _GENERIC:
                return 4
    return None


@dataclass
class Mortgage:
    uid: str
    on: dt.date
    lenders: set[str]
    borrowers: set[str]
    # whether every mortgage that could precede it is loaded (see coverage in _lots)
    covered: bool = True
    # known transfers: (date, assignment uid, assignors, assignees), in date order
    events: list[tuple[dt.date, str, set[str], set[str]]] = field(default_factory=list)

    def holder_at(self, on: dt.date, before: str | None = None) -> set[str]:
        """M's holder of record on `on`: the latest known assignee on or before it (an
        assignment of the same day counts when its uid sorts first; `before`: the
        assignment being decided, which never counts), else the lender."""
        held = self.lenders
        for day, uid, _sellers, buyers in sorted(self.events, key=lambda e: (e[0], e[1])):
            if uid == before or (day, uid) > (on, before or "\uffff"):
                break
            held = buyers or held
        return held


@dataclass
class Assignment:
    uid: str
    on: dt.date
    sellers: set[str]
    buyers: set[str]
    borrowers: set[str]


def candidates(a: Assignment, mortgages: list[Mortgage]) -> dict[str, int]:
    """{mortgage uid: tie} for the mortgages A may assign (module docstring)."""
    out: dict[str, int] = {}
    for m in mortgages:
        if m.on > a.on:
            continue
        if a.borrowers and m.borrowers and not (a.borrowers & m.borrowers):
            continue
        t = tie(a.sellers, m.holder_at(a.on, a.uid))
        if t is not None:
            out[m.uid] = t
    return out


def resolve_lot(
    mortgages: list[Mortgage], assignments: list[Assignment]
) -> list[tuple[str, str, str | None, str | None, int]]:
    """Rows (assignment_uid, status, mortgage_uid, basis, candidates) for a lot's uncited
    assignments, in date order; a tied one joins its mortgage's known transfers."""
    by_uid = {m.uid: m for m in mortgages}
    out: list[tuple[str, str, str | None, str | None, int]] = []
    for a in sorted(assignments, key=lambda x: (x.on, x.uid)):
        cand = candidates(a, mortgages)
        best = min(cand.values(), default=None)
        if len(cand) == 1 and best is not None and best <= 3:
            (uid,) = cand
            if not by_uid[uid].covered:
                out.append((a.uid, "coverage_gap", None, BASIS[best], 1))
                continue
            by_uid[uid].events.append((a.on, a.uid, a.sellers, a.buyers))
            out.append((a.uid, "linked", uid, BASIS[best], 1))
        elif cand:
            out.append((a.uid, "one_of_n", None, BASIS[min(cand.values())], len(cand)))
        else:
            out.append((a.uid, "no_candidate", None, None, 0))
    return out


def chain_gaps(m: Mortgage) -> list[str]:
    """The known transfers of M whose assignor was not its holder at the time (no tie 1 or
    3): the record skips a transfer there."""
    gaps = []
    for day, uid, sellers, _buyers in sorted(m.events, key=lambda e: (e[0], e[1])):
        t = tie(sellers, m.holder_at(day, uid))
        if t is None or t > 3:
            gaps.append(uid)
    return gaps


def _lots(
    con: duckdb.DuckDBPyConnection, covered_from: dt.date | None = None
) -> dict[str, tuple[list[Mortgage], list[Assignment]]]:
    names: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for uid, role, k in con.execute("SELECT instrument_uid, role, k FROM al_names").fetchall():
        names[uid][role].add(k)
    lots: dict[str, tuple[list[Mortgage], list[Assignment]]] = defaultdict(lambda: ([], []))
    seen: dict[tuple[str, str], Any] = {}
    rows = con.execute(
        "SELECT instrument_uid, lot_uid, doc_type, recorded_on FROM al_docs "
        "WHERE recorded_on IS NOT NULL ORDER BY lot_uid, recorded_on, instrument_uid"
    ).fetchall()
    # grantees of the deeds on each lot recorded since the records begin: an owner who took
    # title then has no mortgage on the lot older than the records
    took_title: dict[str, list[tuple[dt.date, set[str]]]] = defaultdict(list)
    for uid, lot, kind, on in rows:
        # a deed from someone else (not one an owner records to itself, its trust or a spouse)
        if kind == "DEED" and covered_from is not None and on >= covered_from:
            took_title[lot].append((on, names[uid]["grantee"] - names[uid]["grantor"]))
    for uid, lot, kind, on in rows:
        n = names[uid]
        if kind == "DEED":
            continue
        if kind == "MORTGAGE":
            covered = covered_from is None or any(
                day <= on and n["borrower"] & who for day, who in took_title[lot]
            )
            m = Mortgage(uid, on, n["lender"], n["borrower"], covered)
            lots[lot][0].append(m)
            seen[(lot, uid)] = m
        else:
            a = Assignment(uid, on, n["assignor"], n["assignee"], n["borrower"])
            lots[lot][1].append(a)
            seen[(lot, uid)] = a
    # cited assignments are known transfers of the mortgage they cite, on lots they share
    cited = con.execute("SELECT assignment_uid, mortgage_uid FROM al_cited ORDER BY ALL").fetchall()
    is_cited = {a for a, _m in cited}
    lots_of: dict[str, set[str]] = defaultdict(set)
    for lot, uid in seen:
        lots_of[uid].add(lot)
    for a_uid, m_uid in cited:
        for lot in lots_of[a_uid] & lots_of[m_uid]:
            mo, asg = seen[(lot, m_uid)], seen[(lot, a_uid)]
            if isinstance(mo, Mortgage) and isinstance(asg, Assignment):
                mo.events.append((asg.on, asg.uid, asg.sellers, asg.buyers))
    for lot, (ms, as_) in list(lots.items()):
        lots[lot] = (ms, [a for a in as_ if a.uid not in is_cited])
    return lots


def combine(
    rows: list[tuple[str, str, str | None, str | None, int]],
) -> list[tuple[str, str, str | None, str | None, int]]:
    """One row per assignment from its rows on each lot it names: linked when every lot that
    finds a candidate ties it to the same one mortgage; one_of_n when any lot finds several,
    or the lots name different ones (candidates: the distinct mortgages over all lots);
    no_candidate when no lot finds one."""
    by: dict[str, list[tuple[str, str | None, str | None, int]]] = defaultdict(list)
    for uid, status, mortgage, basis, n in rows:
        by[uid].append((status, mortgage, basis, n))
    out: list[tuple[str, str, str | None, str | None, int]] = []
    for uid in sorted(by):
        found = [r for r in by[uid] if r[0] != "no_candidate"]
        if any(r[0] == "coverage_gap" for r in found):
            gap = next(r for r in found if r[0] == "coverage_gap")
            out.append((uid, "coverage_gap", None, gap[2], gap[3]))
            continue
        linked = {r[1] for r in found if r[0] == "linked"}
        if not found:
            out.append((uid, "no_candidate", None, None, 0))
        elif all(r[0] == "linked" for r in found) and len(linked) == 1:
            out.append((uid, "linked", linked.pop(), found[0][2], 1))
        else:
            n = max(sum(r[3] for r in found if r[0] == "one_of_n") + len(linked), 2)
            worst = max(
                (r[2] or "" for r in found), key=lambda b: ("holder", "mers", "doubt").index(b)
            )
            out.append((uid, "one_of_n", None, worst, n))
    return out


def link(
    con: duckdb.DuckDBPyConnection, covered_from: dt.date | None = None
) -> dict[str, list[Mortgage]]:
    """Build al_link from the al_* input tables, one row per uncited assignment (combine).
    Returns each lot's mortgages with their known transfers (cited and linked), for
    chain_gaps and holder_at."""
    con.execute("""CREATE OR REPLACE TEMP TABLE al_link (assignment_uid VARCHAR,
                   status VARCHAR, mortgage_uid VARCHAR, basis VARCHAR, candidates INTEGER)""")
    rows: list[tuple[str, str, str | None, str | None, int]] = []
    lots = _lots(con, covered_from)
    for ms, as_ in lots.values():
        rows += resolve_lot(ms, as_)
    rows = combine(rows)
    if rows:
        con.executemany("INSERT INTO al_link VALUES (?, ?, ?, ?, ?)", rows)
    return {lot: ms for lot, (ms, _a) in lots.items()}


def for_lot(
    mortgages: list[tuple[str, Any]],
    assignments: list[tuple[str, Any]],
    names: list[tuple[str, str, str]],
    cited: list[tuple[str, str]],
    deeds: list[tuple[str, Any]] | None = None,
    covered_from: dt.date | None = None,
) -> tuple[dict[str, tuple[str, str | None, str | None, int]], dict[str, list[str]]]:
    """link() on one lot's documents, from printed names, for forensic.py: mortgages and
    assignments as (uid, recorded_on); names as (uid, role, raw name), role borrower,
    lender, assignor, assignee, grantee or grantor; cited as (assignment uid, mortgage uid);
    deeds as (uid, recorded_on), read for coverage when covered_from is given. Returns
    ({assignment uid: (status, mortgage_uid, basis, candidates)} for the uncited ones,
    {mortgage uid: holder of record today, as name keys}); a mortgage whose chain has a gap
    (chain_gaps) is left out of the second: its holder of record is not known."""
    from equity.matching.release_links import connect

    con = connect()
    con.execute("CREATE TABLE al_docs (instrument_uid VARCHAR, lot_uid VARCHAR, "
                "doc_type VARCHAR, recorded_on DATE)")  # fmt: skip
    con.execute("CREATE TABLE raw_names (instrument_uid VARCHAR, role VARCHAR, n VARCHAR)")
    con.execute("CREATE TABLE al_cited (assignment_uid VARCHAR, mortgage_uid VARCHAR)")
    rows = [(u, "LOT", "MORTGAGE", on) for u, on in mortgages if on is not None]
    rows += [(u, "LOT", "ASSIGNMENT", on) for u, on in assignments if on is not None]
    rows += [(u, "LOT", "DEED", on) for u, on in deeds or [] if on is not None]
    if rows:
        con.executemany("INSERT INTO al_docs VALUES (?, ?, ?, ?)", rows)
    if names:
        con.executemany("INSERT INTO raw_names VALUES (?, ?, ?)", names)
    if cited:
        con.executemany("INSERT INTO al_cited VALUES (?, ?)", cited)
    con.execute("""CREATE TABLE al_names AS SELECT DISTINCT instrument_uid, role,
                   name_key(n) AS k FROM raw_names WHERE name_words(name_key(n)) >= 2""")
    lots = link(con, covered_from)
    links = {str(r[0]): (str(r[1]), r[2], r[3], int(r[4]))
             for r in con.execute("SELECT * FROM al_link").fetchall()}  # fmt: skip
    today = dt.date.max
    holders = {m.uid: sorted(m.holder_at(today)) for m in lots.get("LOT", [])
               if m.events and not chain_gaps(m)}  # fmt: skip
    return links, holders


# --- The New York test: assignments that cite their mortgage, with the citation hidden ------

NY_TEST_SQL = """
CREATE TABLE t_inst AS SELECT instrument_uid, doc_type, recorded_on
  FROM read_parquet('{lake}/instrument/*.parquet', union_by_name=true)
  WHERE doc_type IN ('MORTGAGE', 'ASSIGNMENT', 'DEED');
CREATE TABLE t_ref AS SELECT DISTINCT from_uid, to_uid
  FROM read_parquet('{lake}/instrument_ref/*.parquet', union_by_name=true)
  WHERE ref_type = 'assigns';
CREATE TABLE al_docs AS
SELECT DISTINCT l.instrument_uid, l.parcel_uid AS lot_uid, i.doc_type, i.recorded_on
FROM read_parquet('{lake}/instrument_parcel/*.parquet', union_by_name=true) l
JOIN t_inst i USING (instrument_uid);
CREATE TABLE al_names AS
SELECT DISTINCT ip.instrument_uid,
       CASE WHEN ip.role = 'creditor' THEN 'lender' ELSE ip.role END AS role,
       name_key(p.raw_name) AS k
FROM read_parquet('{lake}/instrument_party/*.parquet', union_by_name=true) ip
JOIN read_parquet('{lake}/party/*.parquet', union_by_name=true) p USING (party_id)
WHERE ip.role IN ('borrower', 'lender', 'creditor', 'assignor', 'assignee', 'grantee',
                  'grantor')
  AND ip.instrument_uid IN (SELECT instrument_uid FROM t_inst)
  AND name_words(name_key(p.raw_name)) >= 2;
-- the test: assignments recorded from {since} that cite exactly one document. Its answer:
-- the document itself when it is a mortgage; the mortgages it modifies when it is a
-- modification (a New York consolidation carries them); the mortgages an earlier assignment
-- it cites cites in turn. truth_out: the cited document is not loaded (recorded before the
-- months held), so any tie the rule makes for it is wrong
CREATE TABLE t_all AS SELECT instrument_uid, doc_type
  FROM read_parquet('{lake}/instrument/*.parquet', union_by_name=true);
CREATE TABLE t_mod AS SELECT DISTINCT from_uid, to_uid
  FROM read_parquet('{lake}/instrument_ref/*.parquet', union_by_name=true)
  WHERE ref_type = 'modifies';
CREATE TABLE test AS
SELECT r.from_uid AS assignment_uid, min(r.to_uid) AS cited_uid
FROM t_ref r JOIN t_inst a ON a.instrument_uid = r.from_uid AND a.doc_type = 'ASSIGNMENT'
WHERE a.recorded_on >= DATE '{since}'
GROUP BY 1 HAVING count(DISTINCT r.to_uid) = 1;
CREATE TABLE truth_raw AS
SELECT t.assignment_uid, t.cited_uid AS mortgage_uid, 'mortgage' AS via FROM test t
JOIN t_all d ON d.instrument_uid = t.cited_uid AND d.doc_type = 'MORTGAGE'
UNION
SELECT t.assignment_uid, m.to_uid, 'modification' FROM test t
JOIN t_all d ON d.instrument_uid = t.cited_uid AND d.doc_type = 'MODIFICATION'
JOIN t_mod m ON m.from_uid = t.cited_uid
UNION
SELECT t.assignment_uid, r.to_uid, 'assignment' FROM test t
JOIN t_all d ON d.instrument_uid = t.cited_uid AND d.doc_type = 'ASSIGNMENT'
JOIN t_ref r ON r.from_uid = t.cited_uid
JOIN t_all m ON m.instrument_uid = r.to_uid AND m.doc_type = 'MORTGAGE';
-- scored where a truth mortgage is loaded on a lot the assignment names
CREATE TABLE truth_in AS SELECT DISTINCT t.* FROM truth_raw t
WHERE t.assignment_uid IN (
    SELECT t2.assignment_uid FROM truth_raw t2
    JOIN al_docs a ON a.instrument_uid = t2.assignment_uid
    JOIN al_docs m ON m.lot_uid = a.lot_uid AND m.instrument_uid = t2.mortgage_uid);
CREATE TABLE truth_out AS SELECT t.assignment_uid FROM test t
WHERE t.cited_uid NOT IN (SELECT instrument_uid FROM t_all);
CREATE TABLE al_cited AS SELECT from_uid AS assignment_uid, to_uid AS mortgage_uid FROM t_ref
WHERE from_uid NOT IN (SELECT assignment_uid FROM test);
"""


def ny_test(
    lake: str, since: str = "2016-01-01", covered_from: str | None = "2016-01-01"
) -> dict[str, int]:
    """Score the rule on ACRIS assignments that cite exactly one mortgage, citation hidden.
    lake: a folder holding ny.nyc.acris.real's instrument, instrument_ref, instrument_parcel,
    instrument_party and party parts."""
    from equity.matching.release_links import connect

    con = connect()
    con.execute(NY_TEST_SQL.format(lake=lake, since=since))
    link(con, dt.date.fromisoformat(covered_from) if covered_from else None)

    def q(sql: str) -> int:
        row = con.execute(sql).fetchone()
        return int(row[0]) if row else 0

    con.execute("CREATE TABLE scored AS SELECT DISTINCT assignment_uid FROM truth_in")
    return {
        "test_assignments": q("SELECT count(*) FROM test"),
        "scored": q("SELECT count(*) FROM scored"),
        "scored_by_via": q(
            "SELECT count(DISTINCT assignment_uid) FROM truth_in WHERE via <> 'mortgage'"
        ),
        "truth_not_loaded": q("SELECT count(*) FROM truth_out"),
        "linked": q(
            "SELECT count(*) FROM al_link WHERE status = 'linked' "
            "AND assignment_uid IN (SELECT * FROM scored)"
        ),
        "linked_right": q(
            "SELECT count(*) FROM al_link l WHERE status = 'linked' AND EXISTS "
            "(SELECT 1 FROM truth_in t WHERE t.assignment_uid = l.assignment_uid "
            "AND t.mortgage_uid = l.mortgage_uid)"
        ),
        "linked_truth_not_loaded": q(
            "SELECT count(*) FROM al_link JOIN truth_out USING "
            "(assignment_uid) WHERE status = 'linked'"
        ),
        "one_of_n": q(
            "SELECT count(*) FROM al_link WHERE status = 'one_of_n' "
            "AND assignment_uid IN (SELECT * FROM scored)"
        ),
        "coverage_gap": q(
            "SELECT count(*) FROM al_link WHERE status = 'coverage_gap' "
            "AND assignment_uid IN (SELECT * FROM scored)"
        ),
        "no_candidate": q(
            "SELECT count(*) FROM al_link WHERE status = 'no_candidate' "
            "AND assignment_uid IN (SELECT * FROM scored)"
        ),
        "uncited_all": q("SELECT count(*) FROM al_link"),
        "uncited_linked": q("SELECT count(*) FROM al_link WHERE status = 'linked'"),
        "uncited_one_of_n": q("SELECT count(*) FROM al_link WHERE status = 'one_of_n'"),
        "uncited_coverage_gap": q("SELECT count(*) FROM al_link WHERE status = 'coverage_gap'"),
    }


if __name__ == "__main__":  # pragma: no cover
    import json
    import sys

    print(json.dumps(ny_test(*sys.argv[1:]), indent=1))
