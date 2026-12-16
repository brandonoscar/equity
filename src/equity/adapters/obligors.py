"""judgment_obligor rows: every party a court source prints as owing one of its judgments.

A court adapter calls `obligor_rows` once per judgment with the party ids of the case's
debtors (docs/definitions.md "judgment_obligor"):

  - the parties it names 'debtor' (the losing side, as the source prints it), or
  - in a court that records only plaintiff and defendant, every defendant of a judgment whose
    type runs against the defendants (AGAINST_DEFENDANTS: the same rule
    equity.matching.resolve uses to make defendants debtors). Other judgment types (a final
    judgment that does not say it awards money, a foreclosure, possession) name no obligor.

role is what the source prints: no loaded court prints a capacity (guarantor, spouse,
successor), so every row is 'principal' (named as the judgment's debtor or defendant in its
own right); liability is 'unknown' (no loaded court prints joint and several, several or a
share) and liable_amount is empty. One row per (judgment, party): the judgment's amount stays
on the judgment and is counted once, however many obligors it has.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator

from equity.adapters.base import NormalizedRow
from equity.adapters.rows import RecordContext

# Judgment types that run against the defendants of a court that names no debtor
# (equity.matching.resolve: the court-judgment debtors and creditors).
AGAINST_DEFENDANTS = frozenset({"default", "money", "deficiency", "consent"})


def obligor_rows(
    ctx: RecordContext, judgment_uid: str, party_ids: Iterable[str], role: str = "principal"
) -> Iterator[NormalizedRow]:
    """One judgment_obligor row per distinct party id, in id order."""
    for party_id in sorted(set(party_ids)):
        yield ctx.fact(
            "judgment_obligor", judgment_uid=judgment_uid, party_id=party_id, role=role,
            liability="unknown", liable_amount=None,
        )  # fmt: skip
