"""Which recorded papers are one debt, and the one amount to count for it (exact rules, no AI).

A debt is often recorded more than once: a mortgage recorded again to fix a mistake, a judgment
filed as an abstract and renewed later, old loans rolled into one agreement. Adding up every
paper counts such a debt two or more times. This module groups the papers and gives each group
one amount. Every paper stays listed, with the reason it is in its group.

One debt, recorded again (every reason needs its own evidence; a shared amount alone is none):

  corrects, re_records, extends  the recorder's index says one paper corrects, re-records or
                                 renews the other
  same_case        two recorded judgments tied to one court case that holds one judgment, or the
                   case's own judgment and its recorded paper
  court_and_recorded  a court's judgment and one recorded paper of the same amount that share a
                   debtor and a creditor, when there is exactly one of each
  correction_type  the paper's own type says it is a correction or a re-recording (or, for a
                   judgment, a renewal), and exactly one debt of an earlier day on a shared lot
                   shares a name with it and has its amount; or, when none has its amount, exactly
                   one shares a debtor, a creditor and its signing date (and its amount is within
                   half, or is that of an agreement signed the same day, or is not stated)
  same_paper       same signing date, amount, borrowers and lots and a shared lender, recorded
                   on different days, and no two of them on one day
  recorded_again   no paper of the county prints a signing date or cites another (the sources under
                   `recorded_again` in config/payoff_links.yaml): two open mortgages with the same
                   amount, borrowers and lots and a shared lender, recorded on different days, at
                   most 30 apart, or 365 when the amount is not a whole thousand
  hud_copy         a reverse mortgage's second paper, given to HUD: the same signing date,
                   recording day, amount, borrowers and lots as exactly one mortgage to a
                   lender that is not HUD

Two papers alike in every way but recorded on one day are two debts here: people do take two
loans of one amount on one day. So are two judgments of one amount, debtor and creditor that
nothing ties, whatever their days. Each names the other in `maybe_same`, and both are counted.

Agreements (a recorded consolidation, modification or extension) join the mortgages they cover:

  modifies, extends     the agreement cites the mortgage
  assignment            it cites an assignment, which cites the mortgage
  signed_together       it ties itself to no loaded mortgage, and exactly one mortgage was signed
                        and recorded on its own days, on a shared lot, by a borrower it names.
                        Among New York agreements that do cite a mortgage, the one this rule
                        picks is the one cited 99.8% of the time (docs/same_debt.md)
  earlier_agreement     an earlier agreement joined that mortgage to one this agreement covers
  amounts_add_up        its amount is exactly the named mortgages plus every other open mortgage
                        of the borrower on the lot by then

The latest agreement's amount is counted in place of the mortgages it covers when it is no more
than they add up to and at least half of it, or when no other open mortgage on the lot could
explain the excess.
Otherwise the mortgages are counted as recorded and `note` says why:

  agreement_states_more      it states more than the mortgages it names: it covers a loan the
                             record does not name, perhaps another one on this lot
  agreement_covers_unheld_loan  it states more than the mortgages it names and every other
                             open mortgage of the lot put together, so some of it is a loan the
                             record does not hold. Its amount is counted, and the others stay
                             counted beside it: whether it covers them too is not recorded
  agreement_states_far_less  it states less than half of what they add up to: a slip in the
                             index, or an agreement about part of the debt
  agreement_states_no_amount
  two_agreements_same_day    two agreements of one day cover the same mortgages at different
                             amounts (a loan split in two, or a correction)
  part_released              only some of its mortgages have a release

A release of one recording of a debt closes the debt, unless another recording of it came on or
after the release's day: that one stays open. A release of an agreement closes the
mortgages it covers. No date or closeness of amounts ever decides that two papers are one debt,
except in `recorded_again`, whose two limits were measured (docs/same_debt.md).
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from equity.matching.lien_order import NOMINEE

SAME_REFS = ("corrects", "re_records", "extends", "recorded_again")
AGREEMENT_REFS = ("modifies", "extends", "corrects", "re_records")
REFS = (*SAME_REFS, "modifies", "assigns")
# A document type that says its paper is a correction or a second recording of another.
AGAIN = re.compile(r"\bCORR(?:ECT\w*|M|MTG|TD|DT|AJ|AOJ)?\b|\bRE-? ?REC(?:ORD\w*)?\b")
# For judgments: a type that says it renews or revives one.
RENEWS = re.compile(r"\bRENEW\w*|\bREVIV\w*")
# HUD's name key: the second mortgage of a federally insured reverse mortgage is given to it.
HUD = ({"HOUSING", "URBAN", "DEVELOPMENT"}, {"HUD"})
CENT = 0.005
FAR_LESS = 0.5
# recorded_again: days apart for any amount, and for one that is not a whole thousand
AGAIN_DAYS, AGAIN_ODD_DAYS = 30, 365
# and the most different amounts one borrower may owe on the lot: a timeshare company borrows
# hundreds of times on one lot at a few fixed prices, and the same price there is another loan
AGAIN_AMOUNTS = 6


@dataclass(frozen=True)
class Paper:
    """One recorded paper (or a court's own judgment, court=True). kind: mortgage, judgment,
    lien, land_contract or agreement. debtors and creditors are name keys."""

    uid: str
    kind: str
    on: date | None = None
    amount: float | None = None
    raw: str | None = None
    released: bool = False
    released_on: date | None = None  # the release's recording date, when known
    debtors: frozenset[str] = frozenset()
    creditors: frozenset[str] = frozenset()
    lots: frozenset[str] = frozenset()
    signed_on: date | None = None
    cases: frozenset[str] = frozenset()  # court cases with one judgment that it is tied to
    court: bool = False
    parties: frozenset[str] = frozenset()  # an agreement's names, whatever their role
    suffix: str = ""  # JR, SR or a number printed after a borrower, which the name keys drop


@dataclass
class Debt:
    """One debt: its papers with their reasons, and the one amount counted for it."""

    uid: str
    kind: str
    papers: list[dict[str, Any]]
    amount: float | None
    amount_from: str | None  # the paper whose amount is counted; None when several are added
    papers_amount: float  # every open paper's stated amount added up, as recorded
    open: bool
    recorded_debts: int  # the debts it joins: more than one only under an agreement
    unstated: list[str] = field(default_factory=list)  # debts in it whose amount no paper states
    note: str | None = None
    agreement: str | None = None
    maybe_same: list[str] = field(default_factory=list)


def _key(p: Paper) -> tuple[date, str]:
    return (p.on or date.max, p.uid)


class _Groups:
    """Union of papers. ties: each later paper's reasons, with the earlier paper of each."""

    def __init__(self, papers: Iterable[Paper]) -> None:
        self.parent = {p.uid: p.uid for p in papers}
        self.ties: dict[str, list[tuple[str, str]]] = defaultdict(list)

    def root(self, uid: str) -> str:
        while self.parent[uid] != uid:
            self.parent[uid] = self.parent[self.parent[uid]]
            uid = self.parent[uid]
        return uid

    def join(self, a: Paper, b: Paper, reason: str) -> None:
        early, late = sorted((a, b), key=_key)
        self.ties[late.uid].append((reason, early.uid))
        x, y = self.root(early.uid), self.root(late.uid)
        if x != y:
            self.parent[y] = x


def _amount(p: Paper) -> float | None:
    return p.amount if p.amount else None  # an index's 0 is "not stated"


def _alike(a: Paper, b: Paper) -> bool:
    """One stated amount, a shared debtor and a shared creditor."""
    x, y = _amount(a), _amount(b)
    return bool(x is not None and y is not None and abs(x - y) < CENT
                and a.debtors & b.debtors and a.creditors & b.creditors)  # fmt: skip


def _to_hud(p: Paper) -> bool:
    return any(name <= set(k.split()) for k in p.creditors for name in HUD)


def _identity(
    papers: list[Paper], agreements: list[Paper], refs: Iterable[tuple[str, str, str]]
) -> tuple[_Groups, dict[str, set[str]]]:
    """Papers that record one debt again, and each paper's look-alikes that nothing ties."""
    by = {p.uid: p for p in papers}
    g = _Groups(papers)
    maybe: dict[str, set[str]] = defaultdict(set)
    for a, b, ref in sorted(refs):
        if ref in SAME_REFS and a in by and b in by and a != b and by[a].kind == by[b].kind:
            g.join(by[a], by[b], ref)
    cases: dict[str, list[Paper]] = defaultdict(list)
    for p in sorted(papers, key=_key):
        for case in p.cases:
            cases[case].append(p)
    for tied in cases.values():
        for p in tied[1:]:
            g.join(tied[0], p, "same_case")
    # a court's judgment and its recorded paper, one of each
    money: dict[tuple[float, str], list[Paper]] = defaultdict(list)
    for p in papers:
        if p.kind in ("judgment", "lien") and (amt := _amount(p)) is not None:
            for d in p.debtors:
                money[(round(amt, 2), d)].append(p)
    for near in money.values():
        for c in near:
            if not c.court:
                continue
            mates = [p for p in near if not p.court and _alike(c, p)]
            rivals = [p for p in near if p.court and p.uid != c.uid
                      and any(_alike(p, m) for m in mates)]  # fmt: skip
            if len({g.root(p.uid) for p in mates}) == 1 and not {
                g.root(p.uid) for p in rivals} - {g.root(c.uid)}:  # fmt: skip
                g.join(c, mates[0], "court_and_recorded")
            else:
                for m in mates:
                    maybe[c.uid].add(m.uid)
                    maybe[m.uid].add(c.uid)
    lots: dict[tuple[str, str], list[Paper]] = defaultdict(list)
    for p in papers:
        for lot in p.lots:
            lots[(p.kind, lot)].append(p)

    def neighbours(p: Paper) -> list[Paper]:
        found = {q.uid: q for lot in p.lots for q in lots[(p.kind, lot)] if q.uid != p.uid}
        return sorted(found.values(), key=_key)

    stated = {(a.signed_on, a.amount, lot) for a in agreements if a.signed_on and a.amount
              for lot in a.lots}  # fmt: skip
    # the paper's own type says it records an earlier one again
    for p in sorted(papers, key=_key):
        raw = (p.raw or "").upper()
        if p.on is None or not (AGAIN.search(raw) or (p.kind == "judgment" and RENEWS.search(raw))):
            continue
        amt = _amount(p)
        # a correction may swap who borrowed and who lent, so names count on either side
        near = [q for q in neighbours(p) if q.on is not None and q.on < p.on
                and (q.debtors | q.creditors) & (p.debtors | p.creditors)]  # fmt: skip
        earlier = [q for q in near if amt is not None and (x := _amount(q)) is not None
                   and abs(x - amt) < CENT]  # fmt: skip
        if not earlier:  # the amount itself was corrected, or left out
            signed_with = [q for q in near if p.signed_on is not None
                           and p.signed_on == q.signed_on and q.debtors & p.debtors
                           and q.creditors & p.creditors]  # fmt: skip
            # it may restate the agreement signed with the loan; a sum far from the loan's that
            # no such agreement states may be another loan, or a slip: named, not joined
            whole = bool(signed_with) and any((p.signed_on, amt, lot) in stated for lot in p.lots)
            earlier = [q for q in signed_with if whole or amt is None or (x := _amount(q)) is None
                       or min(x, amt) >= FAR_LESS * max(x, amt)]  # fmt: skip
            if not earlier:
                for q in signed_with:
                    maybe[p.uid].add(q.uid)
                    maybe[q.uid].add(p.uid)
        if len({g.root(q.uid) for q in earlier}) == 1:
            g.join(earlier[0], p, "correction_type")
        elif g.root(p.uid) not in {g.root(q.uid) for q in earlier}:
            for q in earlier:
                maybe[p.uid].add(q.uid)
                maybe[q.uid].add(p.uid)
    # one signed paper recorded on different days
    signed: dict[tuple[Any, ...], list[Paper]] = defaultdict(list)
    for p in papers:
        if p.signed_on and p.on and _amount(p) is not None and p.debtors and p.lots:
            signed[(p.kind, p.signed_on, _amount(p), p.debtors, p.lots)].append(p)
    for same in signed.values():
        days = {p.on for p in same}
        if (
            len(same) > 1
            and len(days) == len(same)
            and all(a.creditors & b.creditors for a in same for b in same)
        ):
            first = min(same, key=_key)
            for p in same:
                if p is not first:
                    g.join(first, p, "same_paper")
    # a reverse mortgage and the copy of it given to HUD
    for p in papers:
        if p.kind != "mortgage" or not _to_hud(p) or None in (p.on, p.signed_on, _amount(p)):
            continue
        twins = [q for q in neighbours(p) if q.on == p.on and q.signed_on == p.signed_on
                 and _amount(q) == _amount(p) and q.debtors and q.debtors == p.debtors
                 and q.lots == p.lots]  # fmt: skip
        if len(twins) == 1 and twins[0].creditors and not _to_hud(twins[0]):
            g.join(twins[0], p, "hud_copy")
    # alike in every way, but nothing ties them
    for p in papers:
        for q in neighbours(p):
            if ((p.on == q.on or p.kind == "judgment") and _alike(p, q) and p.debtors == q.debtors
                    and g.root(p.uid) != g.root(q.uid)):  # fmt: skip
                maybe[p.uid].add(q.uid)
    return g, maybe


def recorded_again(papers: Iterable[Paper]) -> list[tuple[str, str, str]]:
    """(later, earlier, 'recorded_again') for each open mortgage recorded a second time. Ask it
    only about a county whose papers print no signing date and cite no other paper: elsewhere the
    record itself says so. A paid paper is left out (a loan of the same amount after a payoff is a
    new loan), and so is a set with two papers of one day (people do take two such loans). Pass
    the borrowers' other mortgages on the lot too, paid ones included (AGAIN_AMOUNTS)."""
    alike: dict[tuple[Any, ...], list[Paper]] = defaultdict(list)
    owed: dict[tuple[Any, ...], set[float]] = defaultdict(set)
    for p in papers:
        if p.kind == "mortgage" and (amt := _amount(p)) is not None:
            owed[(p.debtors, p.lots)].add(round(amt, 2))
        if (p.kind == "mortgage" and not p.released and p.on and not p.signed_on and p.debtors
                and p.lots and (amt := _amount(p)) is not None):  # fmt: skip
            alike[(round(amt, 2), p.debtors, p.lots)].append(p)
    out = []
    for (amt, who, lots), same in alike.items():
        same.sort(key=_key)
        if len({p.on for p in same}) < len(same) or len(owed[(who, lots)]) > AGAIN_AMOUNTS:
            continue
        most = AGAIN_DAYS if amt % 1000 < CENT else AGAIN_ODD_DAYS
        first = same[0]  # every later paper is held to the first one, so no chain outruns the limit
        for p in same[1:]:
            if first.on and p.on and (p.on - first.on).days <= most and _one_lender(first, p) and (
                    first.suffix == p.suffix or not (first.suffix and p.suffix)):  # fmt: skip
                out.append((p.uid, first.uid, "recorded_again"))
            else:
                first = p
    return sorted(out)


def _one_lender(a: Paper, b: Paper) -> bool:
    """A shared lender. MERS, which stands in for many, is not one when each paper names its own."""
    mine, theirs = ({c for c in p.creditors if not NOMINEE.search(c)} for p in (a, b))
    return bool(mine & theirs if mine and theirs else a.creditors & b.creditors)


def _unpaid(papers: list[Paper]) -> list[Paper]:
    """The recordings of one debt that are still open: none once a release pays the debt. A
    release recorded on or before a later recording's day (the mistaken paper let go, the
    corrected one kept) closes only its own paper."""
    for p in papers:
        if p.released and all(
            q.released or p.released_on is None or q.on is None or q.on < p.released_on
            for q in papers
        ):
            return []
    return [p for p in papers if not p.released]


def group(papers: Iterable[Paper], refs: Iterable[tuple[str, str, str]] = ()) -> list[Debt]:
    """The debts these papers record, oldest first. refs: (from_uid, to_uid, ref_type) as the
    index records them; an assignment need not be among the papers."""
    refs = list(refs)
    everything = sorted({p.uid: p for p in papers}.values(), key=_key)
    agreements = [p for p in everything if p.kind == "agreement"]
    owed = [p for p in everything if p.kind != "agreement"]
    g, maybe = _identity(owed, agreements, refs)
    members: dict[str, list[Paper]] = defaultdict(list)
    for p in owed:
        members[g.root(p.uid)].append(p)
    root = {p.uid: g.root(p.uid) for p in owed}

    unpaid = {r: _unpaid(ps) for r, ps in members.items()}

    def stated(r: str) -> Paper | None:
        """The paper whose amount an identity group counts: its latest that states one."""
        known = [p for p in unpaid[r] or members[r] if _amount(p) is not None]
        return max(known, key=lambda p: (p.on or date.min, _amount(p) or 0, p.uid), default=None)

    def worth(r: str) -> float:
        p = stated(r)
        return 0.0 if p is None else _amount(p) or 0.0

    def is_open(r: str) -> bool:
        return bool(unpaid[r])

    assigned: dict[str, set[str]] = defaultdict(set)
    cites: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for a, b, ref in sorted(refs):
        if ref == "assigns":
            assigned[a].add(b)
        if ref in AGREEMENT_REFS:
            cites[a].append((b, ref))
    agreement_uids = {a.uid for a in agreements}
    at: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for r, ps in members.items():
        for p in ps:
            for lot in p.lots if p.kind == "mortgage" else ():
                at[lot][r].add(p.uid)

    def others(a: Paper, taken: Iterable[str], borrowers: frozenset[str] | None) -> list[str]:
        """Open mortgages on the agreement's lots by its date that it does not name."""
        skip = set(taken)
        return sorted({r for lot in a.lots for r in at[lot]
                       if r not in skip and is_open(r) and _key(members[r][0]) <= _key(a)
                       and (borrowers is None
                            or any(p.debtors & borrowers for p in members[r]))})  # fmt: skip

    cover: dict[str, dict[str, tuple[str, str]]] = {}  # agreement -> {debt: (reason, via)}
    top: dict[str, str] = {}  # debt -> the latest agreement that covers it
    clash: set[str] = set()
    by_agreement = {a.uid: a for a in agreements}
    for ag in agreements:
        mine: dict[str, tuple[str, str]] = {}
        for to, ref in cites[ag.uid]:
            if to in root and members[root[to]][0].kind == "mortgage":
                mine.setdefault(root[to], (ref, to))
            elif to in agreement_uids:
                for r in cover.get(to, {}):
                    mine.setdefault(r, ("earlier_agreement", to))
            else:
                for m in sorted(assigned.get(to, ())):
                    if m in root:
                        mine.setdefault(root[m], ("assignment", to))
        if not mine and ag.on is not None and ag.signed_on is not None:
            with_it = {root[p.uid] for p in owed
                       if p.kind == "mortgage" and p.on == ag.on and p.signed_on == ag.signed_on
                       and p.lots & ag.lots and p.debtors & ag.parties}  # fmt: skip
            if len(with_it) == 1:
                mine[with_it.pop()] = ("signed_together", ag.uid)
        if not mine:
            continue
        for r in list(mine):
            if (prior := top.get(r)) is not None:
                for x in cover[prior]:
                    mine.setdefault(x, ("earlier_agreement", prior))
        amt = _amount(ag)
        if amt is not None:
            who = frozenset(k for r in mine for p in members[r] for k in p.debtors)
            rest = others(ag, mine, who)
            if rest and abs(sum(map(worth, [*mine, *rest])) - amt) < CENT:
                for r in rest:
                    mine[r] = ("amounts_add_up", ag.uid)
        for r in mine:
            before = top.get(r)
            if (before is not None and by_agreement[before].on == ag.on
                    and _amount(by_agreement[before]) != amt):  # fmt: skip
                clash.add(ag.uid)
            top[r] = ag.uid
        cover[ag.uid] = mine

    def explains(rest: list[str], excess: float) -> bool:
        """Whether these other open mortgages may be what an agreement states beyond the ones it
        names: one of them states no amount, or is under an agreement of its own (whose total
        may have been rolled into this one), or together they reach the excess."""
        return (any(stated(r) is None or r in top for r in rest)
                or excess <= sum(map(worth, rest)) + CENT)  # fmt: skip

    out: list[Debt] = []
    done: set[str] = set()
    for first in members:
        if first in done:
            continue
        last = by_agreement.get(top.get(first, ""))
        roots = [first]
        if last:
            roots = sorted((x for x in cover[last.uid] if top[x] == last.uid),
                           key=lambda x: _key(members[x][0]))  # fmt: skip
        done |= set(roots)
        listed = [
            {"uid": p.uid, "record": members[x][0].uid,
             "same_as": [{"reason": w, "uid": u} for w, u in g.ties.get(p.uid, [])],
             "agreement_reason": cover[last.uid][x][0] if last else None}
            for x in roots for p in members[x]]  # fmt: skip
        live = [x for x in roots if is_open(x)]
        counted = live or roots
        source = stated(counted[0]) if len(counted) == 1 else None
        debt = Debt(
            uid=members[roots[0]][0].uid, kind=members[roots[0]][0].kind, papers=listed,
            amount=None, amount_from=source.uid if source else None,
            papers_amount=round(sum(_amount(p) or 0.0 for x in live for p in unpaid[x]), 2),
            open=bool(live), recorded_debts=len(roots), agreement=last.uid if last else None,
            unstated=[members[x][0].uid for x in counted if stated(x) is None],
            maybe_same=sorted({m for x in roots for p in members[x] for m in maybe[p.uid]
                               if root[m] != x}),
        )  # fmt: skip
        if any(stated(x) for x in counted):
            debt.amount = round(sum(map(worth, counted)), 2)
        if last:
            listed.append({"uid": last.uid, "record": last.uid, "same_as": [],
                           "agreement_reason": "agreement"})  # fmt: skip
            amt, owed_total = _amount(last), sum(map(worth, roots))
            more = amt is not None and amt > owed_total + CENT
            rest = others(last, roots, None) if more else []
            if last.released or not live:
                debt.open = False
            elif len(live) < len(roots):
                debt.note = "part_released"
            elif amt is None:
                debt.note = "agreement_states_no_amount"
            elif last.uid in clash:
                debt.note = "two_agreements_same_day"
            elif amt < FAR_LESS * owed_total:
                debt.note = "agreement_states_far_less"
            elif rest and explains(rest, amt - owed_total):
                debt.note = "agreement_states_more"
            else:
                debt.note = "agreement_covers_unheld_loan" if rest else None

                debt.amount, debt.amount_from, debt.unstated = round(amt, 2), last.uid, []
        out.append(debt)
    return out


def total(debts: Iterable[Debt]) -> dict[str, Any]:
    """Open debts added up once each: the counted total, the total of every paper as recorded,
    how many debts and papers, and how many debts state no amount."""
    live = [d for d in debts if d.open]
    return {
        "amount": round(sum(d.amount or 0.0 for d in live), 2),
        "papers_amount": round(sum(d.papers_amount for d in live), 2),
        "debts": len(live),
        "without_amount": sum(bool(d.unstated) for d in live),
    }
