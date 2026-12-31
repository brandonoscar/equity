"""Tie releases that cite nothing to the association and statutory liens they pay (exact rules).

New York City records a condominium's lien for unpaid common charges and, once it is paid, a
termination; 98% of the terminations name no lien. A release R may pay a lien L when:

  - both are recorded against one parcel in one source, L on or before R;
  - R names one of L's creditors and one of L's debtors (the same name keys, in whatever roles
    the index gives them, less INC, LLC and the like, which one paper prints and the other leaves
    out): a condominium and a unit owner it had a lien against;
  - neither is tied by a citation, and R pays no mortgage (equity.matching.release_links).

Which lien is paid is resolved as release_links resolves mortgages: one release closes one lien,
and a lien is called paid only when every pairing that ties the most releases needs it. Any other
lien with a possible release is 'one_of_n' and stays open. No tie is broken by date.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from equity.matching.release_links import resolve

# The liens this rule closes: measured on New York's (docs/release_links.md).
LIEN_TYPES = ("STATUTORY_LIEN", "HOA_LIEN")
BASIS = {1: "both_names"}
SUFFIXES = frozenset(["CO", "CORP", "CORPORATION", "INC", "INCORPORATED", "LLC", "LTD"])


def _bare(keys: Iterable[str]) -> frozenset[str]:
    """Name keys without company suffixes; a key left with fewer than two words stays whole."""
    out = set()
    for key in keys:
        words = [w for w in key.split() if w not in SUFFIXES]
        out.add(" ".join(words) if len(words) > 1 else key)
    return frozenset(out)


@dataclass(frozen=True)
class Lien:
    uid: str
    on: date | None
    creditors: frozenset[str]
    debtors: frozenset[str]


@dataclass(frozen=True)
class Release:
    uid: str
    on: date | None
    names: frozenset[str]


def link(
    liens: Iterable[Lien], releases: Iterable[Release]
) -> dict[str, tuple[str, str | None, int, int]]:
    """{lien uid: (status, release_uid, candidates, releases)}; status released_parties or
    one_of_n, release_uid set only when one release pays it in every pairing."""
    rels = [(r, _bare(r.names)) for r in releases]
    sides = [(x, _bare(x.creditors), _bare(x.debtors)) for x in liens]
    pairs = [(r.uid, x.uid, 1) for x, creditors, debtors in sides for r, names in rels
             if x.on is not None and r.on is not None and x.on <= r.on
             and creditors & names and debtors & names
             # one name on both sides says nothing about the other side
             and len((creditors | debtors) & names) > 1]  # fmt: skip
    return {uid: (status, release, n, k)
            for uid, status, release, _basis, n, k in resolve(pairs, BASIS)}  # fmt: skip
