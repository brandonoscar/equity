"""The order of liens on one parcel, by recording date and as recorded subordinations state it.

A subordination is a paper in which the holder of one lien agrees to stand behind another. This
module says what each one does to the recording order, or why the record leaves that open. It
never guesses: the recording order is always shown, and the second order only when every
subordination that could change it is settled.

A citation alone settles nothing. Counties index the loan a subordination cites either as the
one that gives way or as the new loan that moves ahead, and the index does not say which. (In
New York City it is mostly the new loan: docs/lien_order.md.) So the two sides are read from the
names: the paper's giving side, whose lien goes behind, and its receiving side.

A subordination is settled when all of these hold:
  - the index prints both sides (`gives`, `takes`);
  - each side's names hold exactly one debt on the parcel on the day the paper was recorded, as
    lender, creditor or recorded assignee. The liens the paper cites are read first; a cited
    lien may also be recorded later than the paper;
  - every lien it cites here is held by one of the two sides, and none by both;
  - no other open lien stands between the two. Such a lien is in no agreement here, and how
    three liens then share is state law, not a recorded fact.

A nominee's name (MERS) counts as no name. Liens recorded on one day have no known order, so an
agreement between two of them changes the picture even when the list stays the same.

why (unsettled):
  sides_not_recorded          the index prints the names but not which side each is on
  one_side_named              only one side has a name
  cited_holder_not_named      it cites a lien here whose holder of record it does not name
  giving_lien_not_found       no lien here is held by the giving side
  receiving_lien_not_found    no lien here is held by the receiving side
  giving_lien_one_of_several, receiving_lien_one_of_several  more than one debt fits
  same_lender_both_sides      one lien fits both sides
  liens_between               the two liens are known, a third stands between them

effect:
  changes      settled, and it moves a lien behind another, or orders two of one day
  confirms     settled, and the recording order already says so
  none_now     fewer than two of the liens it could touch are still open, or a lien it settles
               is paid
  lease        a tenant's lease put behind a mortgage: no lien moves
  not_settled  see why
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Any

# A lease subordination, by the recorder's own words.
LEASE = re.compile(r"\bLEASE|\bTENAN|ATTORN|DISTURB|\bSNDA\b", re.IGNORECASE)
# Nominee for many lenders: its name says nothing about who holds the loan.
NOMINEE = re.compile(r"\bMERS\b|ELECTRONIC.*REGISTRATION|REGISTRATION.*ELECTRONIC")


@dataclass(frozen=True)
class Lien:
    """One recorded lien (its re-recordings and corrections are one). `debt`: the debt it is
    part of: a consolidation's loans share one. `closed_on` None with open False: paid on a day
    the record does not give."""

    uid: str
    on: date | None
    holders: frozenset[str] = frozenset()
    debt: str = ""
    open: bool = True
    closed_on: date | None = None
    assignees: tuple[tuple[date | None, str], ...] = ()  # by recorded assignment, with its day


@dataclass(frozen=True)
class Subordination:
    uid: str
    on: date | None
    gives: frozenset[str] = frozenset()  # names on the side whose lien goes behind
    takes: frozenset[str] = frozenset()  # names on the side whose lien goes ahead
    named: frozenset[str] = frozenset()  # names printed with no side
    cites: frozenset[str] = frozenset()  # the liens here that it cites
    raw: str | None = None


def names(keys: Iterable[str]) -> frozenset[str]:
    """Names that can say who holds a lien: a nominee's cannot."""
    return frozenset(k for k in keys if k and not NOMINEE.search(k))


def _held(lien: Lien, sub: Subordination) -> frozenset[str]:
    """Who held the lien of record when the paper was recorded: its lender, or an assignee."""
    return lien.holders | names(
        k for on, k in lien.assignees if on is None or sub.on is None or on <= sub.on)  # fmt: skip


def _there(lien: Lien, sub: Subordination) -> bool:
    """Whether the lien was on the parcel when the paper was recorded, or is cited by it."""
    if lien.uid in sub.cites:
        return True
    if lien.on is None or sub.on is None or lien.on > sub.on:
        return False
    return lien.open or lien.closed_on is None or lien.closed_on >= sub.on


def _side(who: frozenset[str], liens: list[Lien], sub: Subordination) -> list[Lien]:
    """The liens a side holds: the cited ones if it holds any of those."""
    held = [x for x in liens if _held(x, sub) & who]
    cited = [x for x in held if x.uid in sub.cites]
    return cited or held


def settle(sub: Subordination, liens: list[Lien]) -> dict[str, Any]:
    """Which liens the paper puts behind which, or why the record does not say."""
    there = [x for x in liens if _there(x, sub)]
    out: dict[str, Any] = {
        "subordination": sub.uid, "recorded_on": sub.on, "behind": [], "ahead": [],
        "why": None, "effect": "not_settled", "cites": sorted(sub.cites),
        "holders_named": sorted(
            x.uid for x in there if _held(x, sub) & (sub.gives | sub.takes | sub.named)),
        "also_held": [], "liens_between": []}  # fmt: skip
    if LEASE.search(sub.raw or ""):
        return out | {"effect": "lease"}
    if sum(x.open for x in there) < 2:
        return out | {"effect": "none_now"}
    if not sub.gives or not sub.takes:
        one = sub.gives or sub.takes
        return out | {"why": "one_side_named" if one else "sides_not_recorded"}
    if any(x.uid in sub.cites and not _held(x, sub) & (sub.gives | sub.takes) for x in there):
        return out | {"why": "cited_holder_not_named"}
    behind, ahead = _side(sub.gives, there, sub), _side(sub.takes, there, sub)
    if not behind:
        return out | {"why": "giving_lien_not_found"}
    if not ahead:
        return out | {"why": "receiving_lien_not_found"}
    if {x.uid for x in behind} & {x.uid for x in ahead}:
        return out | {"why": "same_lender_both_sides"}
    for held, why in ((behind, "giving_lien_one_of_several"),
                      (ahead, "receiving_lien_one_of_several")):  # fmt: skip
        if len({x.debt or x.uid for x in held}) > 1 and not all(x.uid in sub.cites for x in held):
            return out | {"why": why}
    if {x.debt or x.uid for x in behind} & {x.debt or x.uid for x in ahead}:
        return out | {"why": "same_lender_both_sides"}
    # the two sides' other liens, which the paper does not cite: it says nothing of them
    parties = {x.uid for x in there if _held(x, sub) & (sub.gives | sub.takes)}
    rest = parties - {x.uid for x in (*behind, *ahead)}
    return out | {"behind": [x.uid for x in behind], "ahead": [x.uid for x in ahead],
                  "also_held": sorted(rest), "effect": "settled"}  # fmt: skip


def order(liens: list[Lien], subs: Iterable[Subordination]) -> dict[str, Any]:
    """The open liens in recording order (`by_recording`), in the order the subordinations
    state (`as_subordinated`, None when not settled), and what each subordination does.

    `liens` come in recording order, liens that outrank by law (tax liens) left out. The papers
    apply in the order they were recorded, so a later one can undo an earlier one.

    status: as_recorded, changed, or not_settled."""
    recorded = [x.uid for x in liens if x.open]
    now, papers = list(recorded), []
    debt, day = {x.uid: x.debt or x.uid for x in liens}, {x.uid: x.on for x in liens}
    for sub in sorted(subs, key=lambda s: (s.on or date.max, s.uid)):
        p = settle(sub, liens)
        papers.append(p)
        if p["effect"] != "settled":
            continue
        behind, ahead = ([u for u in p[side] if u in now] for side in ("behind", "ahead"))
        if not behind or not ahead:
            p["effect"] = "none_now"
            continue
        first, last = min(map(now.index, behind)), max(map(now.index, ahead))
        moved = [u for u in now if u in behind and now.index(u) < last]
        if not moved:
            one_day = any(day[b] == day[a] for b in behind for a in ahead)
            p["effect"] = "changes" if one_day else "confirms"
            continue
        # an older loan consolidated with the one moving ahead is no third party
        gaining = {debt[u] for u in ahead}
        p["liens_between"] = [u for u in now[first:last]
                              if u not in behind and debt[u] not in gaining]  # fmt: skip
        if p["liens_between"]:
            p["effect"], p["why"] = "not_settled", "liens_between"
            continue
        p["effect"] = "changes"
        rest = [u for u in now if u not in moved]
        # Insert behind the whole debt that gains, not just the cited papers: a lien that gave
        # way to a consolidated loan (e.g. a NY CEMA) stands behind every paper of that loan,
        # even when the subordination names only its earliest paper. Mirrors `gaining` above.
        at = max(rest.index(u) for u in rest if debt[u] in gaining) + 1
        now = [*rest[:at], *moved, *rest[at:]]
    changed = any(p["effect"] == "changes" for p in papers)
    open_question = any(p["effect"] == "not_settled" for p in papers)
    return {
        "status": "not_settled" if open_question else "changed" if changed
        else "as_recorded",
        "by_recording": recorded, "as_subordinated": None if open_question else now,
        "subordinations": papers,
    }  # fmt: skip
