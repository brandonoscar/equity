"""Tests for the judgment type-rule coverage inventory (quality/judgment_coverage.py).

Counts from real config: these fail if a judgment source or a rule set is added/removed without
the inventory being refreshed, which is the point -- the inventory must track the configs.
"""

from __future__ import annotations

from quality.judgment_coverage import coverage


def test_counts_match_the_configs() -> None:
    cov = coverage()
    assert cov.total == 140
    assert len(cov.typed) == 36
    assert len(cov.untyped) == 104
    assert cov.total == len(cov.typed) + len(cov.untyped)


def test_only_three_rule_set_prefixes_today() -> None:
    cov = coverage()
    assert set(cov.prefixes) == {"wv.", "fl.walton.", "fl.gadsden."}
    # every typed source is matched by one of them
    assert all(any(s.startswith(p) for p in cov.prefixes) for s in cov.typed)
    # no untyped source is
    assert not any(any(s.startswith(p) for p in cov.prefixes) for s in cov.untyped)


def test_untyped_sources_grouped_by_state_cover_every_untyped() -> None:
    cov = coverage()
    grouped = sum(len(f.sources) for f in cov.families)
    assert grouped == len(cov.untyped)
    counts = {f.state: len(f.sources) for f in cov.families}
    # the two largest families, as the configs stand
    assert counts["tx"] == 37
    assert counts["ca"] == 11


def test_every_untyped_family_lists_its_printed_types() -> None:
    cov = coverage()
    for fam in cov.families:
        assert fam.printed_types, f"{fam.state}: no printed types captured"
        assert all(t == t.upper().strip() for t in fam.printed_types)


def test_coverage_is_deterministic() -> None:
    assert coverage() == coverage()
