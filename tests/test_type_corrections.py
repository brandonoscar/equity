"""Tests for the OTHER->exact-type correction proposal.

Covers the name classifier (quality/hidden_types), the runtime reader (equity.type_corrections),
and the two invariants that make the proposal safe: a correction never changes a code already
mapped to another type, and the committed table is exactly what the generator emits.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from quality.hidden_types import (
    CodeEntry,
    corrections,
    emit_corrections,
    learned_types,
    name_exact_type,
)

from equity import type_corrections as tc

CONFIG = Path(__file__).resolve().parent.parent / "config"
TABLE = CONFIG / "type_corrections.yaml"


# --- the name classifier reads the exact type only when the name states it ------------------
def test_name_states_the_exact_lien_subtype() -> None:
    assert name_exact_type("FEDERAL TAX LIEN", "lien") == "TAX_LIEN_FEDERAL"
    assert name_exact_type("IRS LIEN", "lien") == "TAX_LIEN_FEDERAL"
    assert name_exact_type("STATE TAX LIEN", "lien") == "TAX_LIEN_STATE"
    assert name_exact_type("CONSTRUCTION LIEN", "lien") == "MECHANICS_LIEN"
    assert name_exact_type("MECHANIC'S LIEN", "lien") == "MECHANICS_LIEN"
    assert name_exact_type("HOA LIEN", "lien") == "HOA_LIEN"
    assert name_exact_type("ABSTRACT OF JUDGMENT", "lien") == "ABSTRACT_OF_JUDGMENT"
    assert name_exact_type("JUDGMENT LIEN", "lien") == "JUDGMENT_LIEN"


def test_release_of_a_lien_is_release_partial_is_partial() -> None:
    assert name_exact_type("RELEASE OF LIEN", "release") == "RELEASE"
    assert name_exact_type("SATISFACTION OF JUDGMENT", "release") == "RELEASE"
    assert name_exact_type("PARTIAL RELEASE OF MORTGAGE", "release") == "PARTIAL_RELEASE"


def test_release_spelling_variants_read_as_release_not_a_lien() -> None:
    # County labels spell the release word in their own way (truncated, British, abbreviated) next
    # to a lien/judgment word. The payoff must win over the lien noun, else a satisfied lien is
    # typed as an active one. Regression for the hidden_types verdict() word lists.
    from quality.hidden_types import verdict

    for name in [
        "RELEASE TRANSCRIPT OF JUDGEMENT",  # JUDGEMENT (British) was missed by LIEN_OBJECT
        "COUNTY CLERK JUDGEMENT-RELEASE",
        "JUDGMENT SATISFACTN",  # SATISFACTION truncated
        "CANCEL JUDGMENT",  # CANCEL, not CANCELLATION
        "FEDERAL ESTATE TAX LIEN RELEAS",  # RELEASE truncated
        "FULL RECONVEYENCE",  # RECONVEYANCE misspelled
    ]:
        assert verdict(name) == "release", name
        assert name_exact_type(name, "release") == "RELEASE", name
    for name in ["PARTIAL RELEASE OF JUDGEMENT", "JUDGMENT SATISFATION PARTIAL"]:
        assert name_exact_type(name, "release") == "PARTIAL_RELEASE", name
    # a real lien with no payoff word stays a lien; a non-lien "release" stays unclear
    assert verdict("FEDERAL TAX LIEN") == "lien"
    assert verdict("CONSTRUCTION LIEN") == "lien"
    assert verdict("RELEASE OF MAINTENANCE JURISDICTION") == "unclear"
    assert name_exact_type("UCC RELEASE", "release") is None


def test_undoing_a_release_is_never_a_release() -> None:
    # These put the lien back in force, or do not say whether the lien or its release was undone.
    for name in [
        "REVOCATION OF RELEASE OF FED TAX LIEN",
        "RESCISSION OF RECONVEYANCE - MTGS",
        "TRUST DEED - PARTIAL RECONVEYANCE RESCISSION",
        "US-IRS REVOCATION OF TAX LIEN SATISFACTION",
        "REVOCAT/REINSTATE TAX LIEN",
        "FEDERAL TAX LIEN REVOKED",
    ]:
        assert name_exact_type(name, "release") is None, name


def test_ambiguous_or_non_lien_names_are_not_guessed() -> None:
    # Bare "TAX LIEN" does not say state or federal.
    assert name_exact_type("TAX LIEN", "lien") is None
    # A modifier makes it a change to the lien, not the lien itself.
    assert name_exact_type("STATE TAX LIEN RENEWAL", "lien") is None
    assert name_exact_type("ASSIGNMENT OF JUDGMENT", "lien") is None
    # A UCC / financing-statement / transfer-on-death "release" is not a real-property lien release.
    assert name_exact_type("UCC RELEASE", "release") is None
    assert name_exact_type("TERMINATION OF UCC", "release") is None
    assert name_exact_type("REVOCATION OF TRANSFER ON DEATH DEED", "release") is None
    # "RELEASE OF DEED" names no lien object.
    assert name_exact_type("RELEASE OF DEED", "release") is None


# --- a planted county: the clear code is corrected, an already-mapped code is never touched --
PLANTED = [
    CodeEntry("zz.test.recorder_index", "FTL", "FEDERAL TAX LIEN", "OTHER"),  # clear -> correct
    CodeEntry("zz.test.recorder_index", "DEED", "WARRANTY DEED", "DEED"),  # mapped -> untouched
    CodeEntry("zz.test.recorder_index", "UCCR", "UCC RELEASE", "OTHER"),  # review, not corrected
]


def test_planted_clear_code_is_corrected_and_mapped_code_is_left_alone() -> None:
    confident, review = corrections(PLANTED)
    corrected = {(c.source_id, c.code): c.to for c in confident}
    assert corrected == {("zz.test.recorder_index", "FTL"): "TAX_LIEN_FEDERAL"}
    # the already-mapped DEED code is not in either list; the UCC release is review-only
    assert all(c.code != "DEED" for c in confident)
    assert ("zz.test.recorder_index", "UCCR") in {(e.source_id, e.code) for e in review}


def test_learned_consensus_only_counts_lien_release_types() -> None:
    entries = [
        CodeEntry("a", "x", "WIDGET LIEN", "STATUTORY_LIEN"),
        CodeEntry("b", "y", "WIDGET LIEN", "STATUTORY_LIEN"),
        CodeEntry("c", "z", "GADGET DOC", "ASSIGNMENT"),  # not a lien/release type: ignored
    ]
    learned = learned_types(entries)
    assert learned.get("WIDGET LIEN") == "STATUTORY_LIEN"
    assert "GADGET DOC" not in learned


# --- the committed table: valid, reproducible, and only ever moves codes out of OTHER --------
def test_committed_table_loads_and_every_target_is_a_valid_type() -> None:
    loaded = tc.load()
    assert loaded, "expected a non-empty correction table"
    allowed = tc._release_and_lien_types(CONFIG)
    assert {c.to for c in loaded} <= allowed


def test_no_correction_changes_an_already_mapped_code() -> None:
    from quality.hidden_types import load_code_tables

    current = {(e.source_id, e.code): e.doc_type for e in load_code_tables()}
    assert tc.conflicts(tc.load(), current) == []


def test_committed_table_matches_the_generator() -> None:
    from quality.hidden_types import load_code_tables

    fresh = emit_corrections(load_code_tables())
    assert TABLE.read_text(encoding="utf-8") == fresh, (
        "config/type_corrections.yaml is stale; regenerate with "
        "`uv run python quality/hidden_types.py --corrections config/type_corrections.yaml`"
    )


def test_as_map_keys_by_source_and_code() -> None:
    loaded = tc.load()
    m = tc.as_map(loaded)
    assert len(m) == len(loaded)
    first = loaded[0]
    assert m[(first.source_id, first.code)] == first.to


def test_summary_counts_are_internally_consistent() -> None:
    data = yaml.safe_load(TABLE.read_text(encoding="utf-8"))
    s = data["summary"]
    assert s["confident"] == len(data["corrections"])
    assert s["review"] == len(data["review"])
    assert s["clear_codes"] == s["confident"] + s["review"]
