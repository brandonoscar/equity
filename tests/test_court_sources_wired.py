"""Every court judgment source is read by a matching run: one that is built but in no run gives no
lead, and nothing says so."""

from __future__ import annotations

from equity.adapters.registry import REGISTRY
from equity.matching.resolve import STATES, debt_kinds

# A second reading of a source that a run already has (config/debt_kinds.yaml says of which).
DUPLICATES = {"tx.harris.jp.judgments"}


def test_every_court_judgment_source_is_in_a_run() -> None:
    read = {s for spec in STATES.values() for v in spec.values() if isinstance(v, list) for s in v}
    judgments = {s for s, kind in debt_kinds().items() if kind == "court_judgment"}
    assert sorted((judgments & {c.source_id for c in REGISTRY}) - read - DUPLICATES) == []
