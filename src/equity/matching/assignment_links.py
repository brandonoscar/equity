"""Tie assignments that cite no mortgage to the mortgage they assign (exact rules, no AI).

A buyer deals with whoever holds a loan now. Many recorders index an assignment of mortgage
without naming the mortgage it assigns, so the holder of record is lost at the first uncited
transfer. This module ties such an assignment to a mortgage only when the records leave no
other reading, and says so when they do not.

For an assignment A on a lot, a mortgage M on the same lot is a candidate when, in order:

  1. seller   A's assignor is M's holder at A's date: its lender until a known assignment of
              M, then that assignment's assignee (holder_at). Tie 1: the same name key;
              tie 3: MERS on both sides, naming the same lender or none (a MERS name that
              names none stands for the lender printed beside it); tie 4 (a doubt): the
              two names share a word that is not generic, or one is the other plus generic
              words only (MERS as nominee for a lender against that lender counts here).
              Two MERS names for different lenders, or names that differ otherwise: no tie.
              A past holder that has assigned M away is not its holder.
  2. borrower where A prints a borrower and M does too, they share one; one that is the other
              plus words (DOE JANE and DOE JANE M) holds only as a doubt; else not a
              candidate;
  3. date     M was recorded on or before A. An undated mortgage is a candidate, as a doubt.
  4. later    no later known assignment of M is made by the holder A would have sold it away
              from (then A did not move M), unless it names A's parties again (A
              re-recorded with its citation).

M's holder is only known while every transfer of it is (else a seller that may hold it is
tied as a doubt): it is not known when M prints no readable lender, when a known assignment
of it prints no readable assignee, or when an undated or undecided assignment may have moved
it (below), or when a later assignment on its lot finds no candidate but is made by one who
held M of record and assigned it away (the earlier tie was wrong, or the record skips a
step). Assignments recorded the same day are read in no order: one that may move M the same
day makes every tie to M that day a doubt.

Known assignments are those that cite their mortgage (on every lot of that mortgage), and
those this module has tied, taken in date order (an assignment tied today can make a later
one decidable). A is tied (status 'linked') only when it has exactly one candidate, the tie
is 1 or 3, and nothing says its seller may hold a loan on the lot that is not loaded.
Otherwise:

  one_of_n      several candidates, or one held only by a doubt: one or more of the N is
                assigned, and the records do not say which (an assignment may carry every
                loan its assignor holds on the lot). No candidate is picked by date. Each of
                the N may have moved: its holder is not known from then on.
  coverage_gap  one candidate among the records loaded, but a mortgage that is not loaded
                could be the one assigned: the records begin after the lot's owner took title
                (covered_from, below), or an earlier or same-day assignment on the lot that
                ties to no mortgage loaded on that lot (no_candidate, coverage_gap, one tied
                or cited on other lots only, or a cited one whose mortgage is not loaded)
                moved a loan to the seller. Not tied.
  no_candidate  no mortgage on the lot fits: its mortgage is not loaded, or the seller is
                not its holder of record (an unrecorded transfer: a gap in the chain).

An assignment that names several lots is decided over all of them (combine) before the
decision is used for any later one.

A known assignment whose assignor is not M's holder at its date marks a gap in M's chain
(chain_gaps): the record skips a transfer, so the holder of record may not be who holds it.

Coverage. Where the loaded records begin on covered_from (a source loaded for some years
only), a mortgage counts as covered on a lot only when a borrower's first appearance on the
lot's loaded deeds (by name, or the name plus words) is as a grantee of a new title,
recorded on or after covered_from and on or before the mortgage: every mortgage of that
owner is then loaded. An owner who appears first as a grantor owned the lot before the
records (deeding out and back is no new title), and a deed that keeps a grantor on title
(adding a spouse, re-titling DOE JANE M to DOE JANE) is no new title for anyone on it.
Without covered_from (the whole history is loaded) every mortgage is covered.

Inputs, as tables on the connection:
  al_docs(instrument_uid, lot_uid, doc_type, recorded_on)  doc_type MORTGAGE, ASSIGNMENT or
                                     DEED (deeds are read only for coverage); recorded_on
                                     may be NULL (undated)
  al_names(instrument_uid, role, k)  role borrower, lender, assignor, assignee, grantee or
                                     grantor; k a name_key of 2+ words
  al_cited(assignment_uid, mortgage_uid)  assignments that cite the document they assign

Output: al_link(assignment_uid, status, mortgage_uid, basis, candidates), one row per dated
uncited assignment; mortgage_uid set only when linked; basis the seller's tie (holder, mers,
doubt); candidates the distinct mortgages over all its lots.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from itertools import groupby
from typing import Any

import duckdb

from equity.matching.release_links import GENERIC as LENDER_GENERIC

_GENERIC = frozenset(LENDER_GENERIC)
BASIS = {1: "holder", 3: "mers", 4: "doubt"}

# a known transfer (date, assignment uid, assignors, assignees); a possible one may be undated
Event = tuple[dt.date, str, set[str], set[str]]
Maybe = tuple[dt.date | None, str, set[str], set[str]]
# an assignment that may have moved a loan not loaded on the lot: (date, uid, assignees)
Unplaced = tuple[dt.date | None, str, set[str]]
# a decision on one lot, or over all lots: candidates as the mortgage uids
Row = tuple[str, str, str | None, str | None, frozenset[str]]
Out = tuple[str, str, str | None, str | None, int]


def is_mers(k: str) -> bool:
    w = set(k.split())
    return "MERS" in w or {"ELECTRONIC", "MORTGAGE", "REGISTRATION"} <= w


def _distinct(k: str) -> set[str]:
    return set(k.split()) - _GENERIC


def _lender_words(k: str, side: set[str]) -> set[str]:
    """The lender a MERS name stands for: the one it names, else the other (non-MERS) names
    printed beside it (a mortgage indexed with MERS and its lender as two parties)."""
    return _distinct(k) or set().union(*(_distinct(x) for x in side if not is_mers(x)))


def same_name(a: str, b: str) -> bool:
    """The same person or business by name key: equal, or one key is the other plus words
    (DOE JANE and DOE JANE M), both of 2+ words."""
    if a == b:
        return True
    wa, wb = set(a.split()), set(b.split())
    return min(len(wa), len(wb)) >= 2 and (wa <= wb or wb <= wa)


def tie(sellers: set[str], holders: set[str]) -> int | None:
    """The seller's tie to a holder set: 1 the same key (not MERS), 3 MERS on both naming the
    same lender or none (the lender a MERS name stands for: the one it names, else the names
    printed beside it), 4 a doubt (a shared distinctive word, or keys apart only by generic
    words), None no tie."""
    if any(s == h and not is_mers(s) for s in sellers for h in holders):
        return 1
    best: int | None = None
    for s in sellers:
        for h in holders:
            if is_mers(s) and is_mers(h):
                rs, rh = _lender_words(s, sellers), _lender_words(h, holders)
                if rs == rh or not rs or not rh:
                    return 3
                if rs & rh:
                    best = 4
                continue
            ws, wh = set(s.split()), set(h.split())
            if (ws & wh) - _GENERIC:
                best = 4
            elif not (is_mers(s) or is_mers(h)) and (ws <= wh or wh <= ws):
                best = 4  # e.g. AMERICAN HOME LOANS and AMERICAN HOME LOANS INC
    return best


def _strong(t: int | None) -> bool:
    return t is not None and t <= 3


def _fold(held: set[str], evs: Iterable[Event]) -> tuple[set[str], list[str]]:
    """The holder after one day's known transfers, and those that skip a transfer. The day's
    transfers are read in the one order that chains them (each assignor the holder before
    it); with no single such order the holder is not known (empty) and the rest are gaps."""
    rest = sorted(evs, key=lambda e: e[1])
    gaps: list[str] = []
    while rest:
        fit = [e for e in rest if _strong(tie(e[2], held))]
        if len(fit) == 1:
            e = fit[0]
        elif len(rest) == 1:
            e = rest[0]
            gaps.append(e[1])
        else:
            return set(), gaps + [x[1] for x in rest]
        rest.remove(e)
        held = set(e[3])  # an assignee that is not readable: the holder is not known
    return held, gaps


@dataclass
class Mortgage:
    uid: str
    on: dt.date | None
    lenders: set[str]
    borrowers: set[str]
    # whether every mortgage that could precede it is loaded (see Coverage), on every lot
    covered: bool = True
    # known transfers: (date, assignment uid, assignors, assignees)
    events: list[Event] = field(default_factory=list)
    # transfers that may have moved it (undecided, undated, or citing what is not loaded)
    maybe: list[Maybe] = field(default_factory=list)

    def _days(self, on: dt.date, before: str | None) -> list[list[Event]]:
        evs = sorted(
            (
                e
                for e in self.events
                if e[1] != before and (e[0] < on or (before is None and e[0] == on))
            ),
            key=lambda e: (e[0], e[1]),
        )
        return [list(g) for _d, g in groupby(evs, key=lambda e: e[0])]

    def holder_at(self, on: dt.date, before: str | None = None) -> set[str]:
        """M's holder of record at the end of day `on`; with `before` (the assignment being
        decided that day) at its start, without that day's transfers, whose order is not
        recorded. Empty when not known (no readable lender or assignee, or a day's transfers
        that do not chain). Possible transfers (maybe) are not read here."""
        held = set(self.lenders)
        for day in self._days(on, before):
            held, _gaps = _fold(held, day)
        return held

    def settled(self) -> bool:
        """No possible transfer since the last known one: the holder of record stands."""
        last = max((e[0] for e in self.events), default=self.on)
        return not any(x[0] is None or last is None or x[0] >= last for x in self.maybe)


@dataclass
class Assignment:
    uid: str
    on: dt.date
    sellers: set[str]
    buyers: set[str]
    borrowers: set[str]


# same-day assignments by lot: (uid, assignors, assignees)
Others = dict[str, list[tuple[str, set[str], set[str]]]]


@dataclass
class _Day:
    """What the assignments of one day read of one mortgage: the same for each of them."""

    start: set[str]  # the holder at the start of the day (empty: not known)
    possible: set[str]  # it, and whoever a possible transfer since may have moved M to
    anyone: bool  # a possible holder is not readable
    doubt: bool  # the holder is not known for sure (possible transfers, undated M)
    roots: set[str]  # the day's other transfers that may move M from the start of the day
    day_possible: set[str]  # possible, and whoever the day's transfers may move M to
    day_anyone: bool
    nxt: list[Event]  # the known transfers of the first later day


def _day(m: Mortgage, on: dt.date, m_lots: Iterable[str], others: Others) -> _Day:
    start = m.holder_at(on, "")
    last = max((e[0] for e in m.events if e[0] < on), default=None)
    unsure = [x for x in m.maybe if x[0] is None or (x[0] < on and (last is None or x[0] >= last))]
    possible, anyone = set(start), not start
    for x in unsure:
        possible |= x[3]
        anyone |= not x[3]
    # the day's other transfers that may move M, in any order
    items = [(e[1], e[2], e[3]) for e in m.events if e[0] == on]
    seen = {u for u, _s, _b in items}
    for lot in sorted(m_lots):
        for o in others.get(lot, []):
            if o[0] not in seen:
                seen.add(o[0])
                items.append(o)
    roots = {u for u, sel, _b in items if anyone or tie(sel, possible) is not None}
    day_possible, day_anyone = set(possible), anyone
    grew = bool(roots)
    while grew:
        grew, keep = False, []
        for o in items:
            if day_anyone or tie(o[1], day_possible) is not None:
                day_possible |= o[2]
                day_anyone |= not o[2]
                grew = True
            else:
                keep.append(o)
        items = keep
    later = sorted(e for e in m.events if e[0] > on)
    nxt = [e for e in later if e[0] == later[0][0]] if later else []
    doubt = bool(unsure) or anyone or m.on is None
    return _Day(start, possible, anyone, doubt, roots, day_possible, day_anyone, nxt)


def _borrowers(a: Assignment, m: Mortgage) -> bool | None:
    """Whether A's and M's borrowers agree: False the same key (or one side prints none),
    True only as variants of one name (a doubt), None not the same borrower."""
    if not (a.borrowers and m.borrowers) or a.borrowers & m.borrowers:
        return False
    if any(same_name(x, y) for x in a.borrowers for y in m.borrowers):
        return True
    return None


def _tie_to(a: Assignment, m: Mortgage, d: _Day) -> int | None:
    """A's tie to M (module docstring), or None when M is not a candidate."""
    if m.on is not None and m.on > a.on:
        return None
    loose = _borrowers(a, m)
    if loose is None:
        return None
    moved = len(d.roots) > (a.uid in d.roots)  # another transfer that day may move M
    possible, anyone = (d.day_possible, d.day_anyone) if moved else (d.possible, d.anyone)
    t = tie(a.sellers, d.start) if d.start else None
    if d.doubt or moved or loose or not _strong(t):
        t = 4 if (anyone or t is not None or tie(a.sellers, possible) is not None) else None
    if t is None:
        return None

    # a later known transfer made by the holder A would have sold M away from: A was not M,
    # unless that transfer is A again (the same parties: a re-recording with its citation)
    def twin(e: Event) -> bool:
        return _strong(tie(e[2], a.sellers)) and _strong(tie(e[3], a.buyers))

    if any(_strong(tie(e[2], d.start)) and not twin(e) for e in d.nxt) and not any(
        _strong(tie(e[2], a.buyers)) or twin(e) for e in d.nxt
    ):
        return None
    return t


def candidates(a: Assignment, mortgages: list[Mortgage]) -> dict[str, int]:
    """{mortgage uid: tie} for the mortgages A may assign (module docstring), with no other
    assignment recorded that day."""
    out: dict[str, int] = {}
    for m in mortgages:
        t = _tie_to(a, m, _day(m, a.on, (), {}))
        if t is not None:
            out[m.uid] = t
    return out


def _on_lot(
    a: Assignment,
    lot: str,
    mortgages: list[Mortgage],
    day: dict[str, _Day],
    others: Others,
    unplaced: dict[str, list[Unplaced]],
    gap: set[tuple[str, str]],
) -> Row:
    cand: dict[str, int] = {}
    for m in mortgages:
        t = _tie_to(a, m, day[m.uid])
        if t is not None:
            cand[m.uid] = t
    best = min(cand.values(), default=None)
    if best is None:
        return (a.uid, "no_candidate", None, None, frozenset())
    if len(cand) > 1 or best > 3:
        return (a.uid, "one_of_n", None, BASIS[best], frozenset(cand))
    (uid,) = cand
    # the seller may hold a loan on this lot that is not loaded (bought that day or before)
    bought = any(
        u != a.uid and (d is None or d <= a.on) and tie(a.sellers, b) is not None
        for d, u, b in unplaced.get(lot, [])
    ) or any(u != a.uid and tie(a.sellers, b) is not None for u, _s, b in others.get(lot, []))
    if (lot, uid) in gap or bought:
        return (a.uid, "coverage_gap", None, BASIS[best], frozenset(cand))
    return (a.uid, "linked", uid, BASIS[best], frozenset(cand))


def _merge(uid: str, rows: list[Row]) -> Row:
    """One decision from an assignment's rows on each lot it names (combine)."""
    found = [r for r in rows if r[1] != "no_candidate"]
    cands = frozenset().union(*(r[4] for r in found))
    if not found:
        return (uid, "no_candidate", None, None, frozenset())
    gap = next((r for r in found if r[1] == "coverage_gap"), None)
    if gap is not None:
        return (uid, "coverage_gap", None, gap[3], cands)
    linked = {r[2] for r in found if r[1] == "linked"}
    if all(r[1] == "linked" for r in found) and len(linked) == 1:
        return (uid, "linked", linked.pop(), found[0][3], cands)
    order = ("holder", "mers", "doubt")
    worst = max((r[3] or "holder" for r in found), key=order.index)
    return (uid, "one_of_n", None, worst, cands)


def _count(r: Row) -> Out:
    return (r[0], r[1], r[2], r[3], len(r[4]))


def combine(rows: Iterable[tuple[str, str, str | None, str | None, Collection[str]]]) -> list[Out]:
    """One row per assignment from its rows on each lot it names (each with its candidate
    mortgage uids): linked when every lot that finds a candidate ties it to the same one
    mortgage; coverage_gap when any lot says so; one_of_n when any lot finds several, or the
    lots name different ones; no_candidate when no lot finds one. Candidates: the distinct
    mortgages over all lots."""
    by: dict[str, list[Row]] = defaultdict(list)
    for uid, status, mortgage, basis, cands in rows:
        by[uid].append((uid, status, mortgage, basis, frozenset(cands)))
    return [_count(_merge(uid, by[uid])) for uid in sorted(by)]


# an assignment to decide, the lots it names, and whether it cites a document not loaded
Todo = tuple[Assignment, frozenset[str], bool]


def _run(
    by_lot: dict[str, list[Mortgage]],
    todo: list[Todo],
    unplaced: dict[str, list[Unplaced]],
    gap: set[tuple[str, str]],
) -> list[tuple[list[Row], Row]]:
    """Decide the assignments in date order, a day at a time: each from the records known at
    the start of its day, over all its lots; then the day's decisions become known (a tie a
    known transfer, any other a possible one). Returns, for each uncited assignment, its rows
    on each lot and the combined row."""
    where: dict[str, set[str]] = defaultdict(set)
    by_uid: dict[str, Mortgage] = {}
    for lot, ms in by_lot.items():
        for m in ms:
            where[m.uid].add(lot)
            by_uid[m.uid] = m
    out: list[tuple[list[Row], Row]] = []
    for _on, grp in groupby(sorted(todo, key=lambda t: (t[0].on, t[0].uid)), key=lambda t: t[0].on):
        group = list(grp)
        others: Others = defaultdict(list)
        for a, lots, _c in group:
            for lot in lots:
                others[lot].append((a.uid, a.sellers, a.buyers))
        on = group[0][0].on
        day = {
            m.uid: _day(m, on, where[m.uid], others)
            for lot in sorted({x for _a, ls, _c in group for x in ls})
            for m in by_lot.get(lot, [])
        }
        decided = []
        for a, lots, cites in group:
            rows = [
                _on_lot(a, lot, by_lot.get(lot, []), day, others, unplaced, gap)
                for lot in sorted(lots)
            ]
            decided.append((a, lots, cites, rows, _merge(a.uid, rows)))
        for a, lots, cites, rows, merged in decided:
            status, mortgage, cands = merged[1], merged[2], merged[4]
            move = (a.on, a.uid, a.sellers, a.buyers)
            if not cites:
                out.append((rows, merged))
            if status == "linked" and mortgage is not None and not cites:
                by_uid[mortgage].events.append(move)
            else:
                for c in sorted(cands):
                    by_uid[c].maybe.append(move)
            whole = cites or status in ("no_candidate", "coverage_gap")
            for lot in sorted(lots):
                # on a lot that holds none of its candidates, its buyer may hold a loan there
                # that is not loaded
                if whole or not any(m.uid in cands for m in by_lot.get(lot, [])):
                    unplaced[lot].append((a.on, a.uid, a.buyers))
                if status != "no_candidate" or cites:
                    continue
                # a sale by one who held a loan of record and assigned it away: either the
                # earlier tie was wrong or the record skips a step; its holder is not sure
                for m in by_lot.get(lot, []):
                    past = m.lenders | {k for e in m.events if e[0] < a.on for k in e[3]}
                    if (
                        (m.on is None or m.on <= a.on)
                        and _borrowers(a, m) is not None
                        and _strong(tie(a.sellers, past))
                        and all(x[1] != a.uid for x in m.maybe)
                    ):
                        m.maybe.append(move)
    return out


def resolve_lot(mortgages: list[Mortgage], assignments: list[Assignment]) -> list[Out]:
    """Rows (assignment_uid, status, mortgage_uid, basis, candidates) for a lot's uncited
    assignments, in date order; a tied one joins its mortgage's known transfers."""
    gap = {("LOT", m.uid) for m in mortgages if not m.covered}
    todo = [(a, frozenset({"LOT"}), False) for a in assignments]
    return [_count(rows[0]) for rows, _m in _run({"LOT": mortgages}, todo, defaultdict(list), gap)]


def chain_gaps(m: Mortgage) -> list[str]:
    """The known transfers of M whose assignor was not its holder at the time (no tie 1 or
    3), or that share a day with others in no order that chains them: the record skips a
    transfer there."""
    held, gaps = set(m.lenders), []
    for day in m._days(dt.date.max, None):
        held, g = _fold(held, day)
        gaps += g
    return gaps


def _load(
    con: duckdb.DuckDBPyConnection, covered_from: dt.date | None = None
) -> tuple[dict[str, list[Mortgage]], list[Todo], dict[str, list[Unplaced]], set[tuple[str, str]]]:
    names: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for uid, role, k in con.execute("SELECT instrument_uid, role, k FROM al_names").fetchall():
        names[uid][role].add(k)
    rows = con.execute(
        "SELECT instrument_uid, lot_uid, doc_type, recorded_on FROM al_docs "
        "ORDER BY lot_uid, recorded_on NULLS LAST, instrument_uid"
    ).fetchall()
    kind: dict[str, str] = {}
    when: dict[str, dt.date | None] = {}
    lots_of: dict[str, set[str]] = defaultdict(set)
    # each lot's dated deeds in date order: (date, grantors, grantees)
    deeds: dict[str, list[tuple[dt.date, set[str], set[str]]]] = defaultdict(list)
    for uid, lot, k, on in rows:
        kind[uid] = k
        lots_of[uid].add(lot)
        if when.get(uid) is None:
            when[uid] = on
        if k == "DEED" and on is not None:
            deeds[lot].append((on, names[uid]["grantor"], names[uid]["grantee"]))

    def covered(lot: str, m: Mortgage) -> bool:
        """A borrower's first appearance on the lot's deeds (by name or a variant of it) is
        as a grantee of a new title, inside the records and on or before M."""
        if covered_from is None:
            return True
        if m.on is None:
            return False
        for b in m.borrowers:
            for on, gr, ge in deeds.get(lot, []):
                if not any(same_name(b, x) for x in gr | ge):
                    continue
                # a deed that keeps a grantor on title (adding a spouse, re-titling) is none
                new = not any(same_name(g, h) for g in gr for h in ge)
                if new and not any(same_name(b, x) for x in gr) and covered_from <= on <= m.on:
                    return True
                break
        return False

    by_lot: dict[str, list[Mortgage]] = defaultdict(list)
    mortgages: dict[str, Mortgage] = {}
    gap: set[tuple[str, str]] = set()
    for uid in sorted(u for u, k in kind.items() if k == "MORTGAGE"):
        n = names[uid]
        m = Mortgage(uid, when[uid], n["lender"], n["borrower"])
        mortgages[uid] = m
        for lot in sorted(lots_of[uid]):
            by_lot[lot].append(m)
            if not covered(lot, m):
                gap.add((lot, uid))
                m.covered = False
    targets: dict[str, set[str]] = defaultdict(set)
    for a_uid, m_uid in con.execute("SELECT assignment_uid, mortgage_uid FROM al_cited").fetchall():
        targets[a_uid].add(m_uid)
    todo: list[Todo] = []
    unplaced: dict[str, list[Unplaced]] = defaultdict(list)
    undated_lost: list[tuple[str, set[str], set[str]]] = []
    for uid in sorted(u for u, k in kind.items() if k == "ASSIGNMENT"):
        n, on, lots = names[uid], when[uid], frozenset(lots_of[uid])
        sellers, buyers = n["assignor"], n["assignee"]
        loaded = [mortgages[t] for t in sorted(targets.get(uid, ())) if t in mortgages]
        if uid not in targets:
            if on is not None:  # an undated uncited assignment is not decided (docs)
                todo.append((Assignment(uid, on, sellers, buyers, n["borrower"]), lots, False))
            continue
        # a cited assignment is a known transfer of its mortgage, on every lot of it
        for m in loaded:
            if on is None:
                m.maybe.append((None, uid, sellers, buyers))
            elif all(e[1] != uid for e in m.events):
                m.events.append((on, uid, sellers, buyers))
        if loaded:  # on its lots that hold none of them, its buyer holds a loan not loaded
            for lot in lots - set().union(*(set(lots_of[m.uid]) for m in loaded)):
                unplaced[lot].append((on, uid, buyers))
        elif on is not None:  # what it cites is not loaded: it may be any loan of the seller
            todo.append((Assignment(uid, on, sellers, buyers, n["borrower"]), lots, True))
        else:
            undated_lost.append((uid, sellers, buyers))
    for uid, sellers, buyers in undated_lost:
        for lot in sorted(lots_of[uid]):
            for m in by_lot.get(lot, []):
                ever = m.lenders | {k for e in m.events for k in e[3]}
                if (not ever or tie(sellers, ever) is not None) and all(
                    x[1] != uid for x in m.maybe
                ):
                    m.maybe.append((None, uid, sellers, buyers))
            unplaced[lot].append((None, uid, buyers))
    return by_lot, todo, unplaced, gap


def link(
    con: duckdb.DuckDBPyConnection, covered_from: dt.date | None = None
) -> dict[str, list[Mortgage]]:
    """Build al_link from the al_* input tables, one row per dated uncited assignment
    (combine). Returns each lot's mortgages with their known transfers (cited and linked),
    for chain_gaps and holder_at; a mortgage on several lots is one object."""
    con.execute("""CREATE OR REPLACE TEMP TABLE al_link (assignment_uid VARCHAR,
                   status VARCHAR, mortgage_uid VARCHAR, basis VARCHAR, candidates INTEGER)""")
    by_lot, todo, unplaced, gap = _load(con, covered_from)
    rows = sorted(_count(merged) for _rows, merged in _run(by_lot, todo, unplaced, gap))
    if rows:
        con.executemany("INSERT INTO al_link VALUES (?, ?, ?, ?, ?)", rows)
    return dict(by_lot)


def for_lot(
    mortgages: list[tuple[str, Any]],
    assignments: list[tuple[str, Any]],
    names: list[tuple[str, str, str]],
    cited: list[tuple[str, str]],
    deeds: list[tuple[str, Any]] | None = None,
    covered_from: dt.date | None = None,
) -> tuple[dict[str, tuple[str, str | None, str | None, int]], dict[str, list[str]]]:
    """link() on one lot's documents, from printed names, for forensic.py: mortgages and
    assignments as (uid, recorded_on), recorded_on None when undated; names as (uid, role,
    raw name), role borrower, lender, assignor, assignee, grantee or grantor; cited as
    (assignment uid, cited document uid); deeds as (uid, recorded_on), read for coverage
    when covered_from is given. Returns ({assignment uid: (status, mortgage_uid, basis,
    candidates)} for the dated uncited ones, {mortgage uid: holder of record today, as name
    keys}); a mortgage whose holder is not known (a gap in its chain, chain_gaps; an
    assignee not readable; or a possible transfer since the last known one) is left out of
    the second."""
    from equity.matching.release_links import connect

    con = connect()
    con.execute("CREATE TABLE al_docs (instrument_uid VARCHAR, lot_uid VARCHAR, "
                "doc_type VARCHAR, recorded_on DATE)")  # fmt: skip
    con.execute("CREATE TABLE raw_names (instrument_uid VARCHAR, role VARCHAR, n VARCHAR)")
    con.execute("CREATE TABLE al_cited (assignment_uid VARCHAR, mortgage_uid VARCHAR)")
    rows = [(u, "LOT", "MORTGAGE", on) for u, on in mortgages]
    rows += [(u, "LOT", "ASSIGNMENT", on) for u, on in assignments]
    rows += [(u, "LOT", "DEED", on) for u, on in deeds or []]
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
    holders: dict[str, list[str]] = {}
    for m in lots.get("LOT", []):
        held = m.holder_at(dt.date.max)
        if m.events and held and m.settled() and not chain_gaps(m):
            holders[m.uid] = sorted(held)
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
-- it cites cites in turn. truth_out (below): no answer is loaded on a lot it names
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
-- every test assignment that is not scored: no answer mortgage is loaded on its lots, so any
-- tie it gets is wrong (a modification of a mortgage not loaded included)
CREATE TABLE truth_out AS SELECT t.assignment_uid FROM test t
WHERE t.assignment_uid NOT IN (SELECT assignment_uid FROM truth_in);
-- the other assignments keep their citation, read the way the answer is: a cited
-- modification also cites the mortgages it modifies, a cited assignment the ones it cites
CREATE TABLE al_cited AS
SELECT from_uid AS assignment_uid, to_uid AS mortgage_uid FROM t_ref
WHERE from_uid NOT IN (SELECT assignment_uid FROM test)
UNION
SELECT r.from_uid, m.to_uid FROM t_ref r JOIN t_mod m ON m.from_uid = r.to_uid
WHERE r.from_uid NOT IN (SELECT assignment_uid FROM test)
UNION
SELECT r.from_uid, r2.to_uid FROM t_ref r JOIN t_ref r2 ON r2.from_uid = r.to_uid
WHERE r.from_uid NOT IN (SELECT assignment_uid FROM test);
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
