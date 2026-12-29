"""Tests for quality/hidden_types.py, including the planted misfiled-label case."""

from __future__ import annotations

from quality.hidden_types import (
    DEED_LIKE,
    OTHER,
    STRONG,
    CodeEntry,
    Spec,
    audit_code_tables,
    classify,
    clear_misses,
    common_unread_names,
    load_code_tables,
    load_specs,
    misfiled,
    name_says,
    recount,
    recount_fixtures,
    verdict,
)

# A synthetic county: it maps DEED and MORTGAGE, everything else falls to OTHER.
PLANTED = Spec(
    source_id="zz.planted.recorder_index",
    field="Document_Type",
    default=OTHER,
    mapping={"DEED": "DEED", "MORTGAGE": "MORTGAGE"},
)


def _rows(*values: str) -> list[dict[str, str]]:
    return [{"Document_Type": v} for v in values]


def test_planted_misfiled_label_is_caught() -> None:
    """A label whose name says JUDGMENT/LIEN but that the config does not map lands in OTHER,
    and the check flags it. This is the planted case the piece must catch."""
    records = {PLANTED.source_id: _rows("DEED", "DEED", "ABSTRACT OF JUDGMENT LIEN")}
    codes = recount(records, {PLANTED.source_id: PLANTED})
    # The two DEED rows are mapped; only the judgment label is in OTHER.
    assert [c.raw_value for c in codes] == ["ABSTRACT OF JUDGMENT LIEN"]
    assert codes[0].count == 1
    bad = misfiled(codes)
    assert len(bad) == 1
    assert bad[0].raw_value == "ABSTRACT OF JUDGMENT LIEN"
    assert bad[0].name_says == "misfiled"


def test_mapping_the_planted_label_clears_it() -> None:
    """Once the label is mapped to a real type, it leaves OTHER and the check passes -- proof
    the check responds to the fix, not to the label's mere presence."""
    fixed = Spec(
        PLANTED.source_id,
        PLANTED.field,
        PLANTED.default,
        {**PLANTED.mapping, "ABSTRACT OF JUDGMENT LIEN": "ABSTRACT_OF_JUDGMENT"},
    )
    records = {fixed.source_id: _rows("DEED", "ABSTRACT OF JUDGMENT LIEN")}
    codes = recount(records, {fixed.source_id: fixed})
    assert codes == []
    assert misfiled(codes) == []


def test_classify_mirrors_strip_and_upper() -> None:
    assert classify("  deed  ", PLANTED) == "DEED"
    assert classify("Mortgage", PLANTED) == "MORTGAGE"
    assert classify("Weird Local Thing", PLANTED) == OTHER


def test_name_says_categories() -> None:
    assert name_says("RELEASE OF LIEN") == "misfiled"
    assert name_says("Satisfaction of Judgment") == "misfiled"
    assert name_says("Deed of Reconveyance") == "misfiled"  # reconveyance is a release
    assert name_says("Quit Claim Deed") == "deed-like"
    assert name_says("Mortgage") == "deed-like"
    assert name_says("Declaration of Homestead") == "unclear"


def test_non_lien_release_is_not_flagged() -> None:
    """A real false positive found in the sample: the NY DOT label "Release of Maintenance
    Jurisdiction" is a road record, not a lien release, so the word RELEASE alone must not
    flag it."""
    assert name_says("Release of Maintenance Jurisdiction") == "unclear"
    assert name_says("RELEASE OF MAINTENANCE JURISDICTION") == "unclear"


def test_blank_master_form_is_not_failed() -> None:
    """A deliberate OTHER like a blank master-form deed of trust is reported (deed-like) but
    must not trip the lien/judgment/release failure."""
    assert name_says("MASTER FORM DEED OF TRUST") == "deed-like"
    assert not STRONG.search("MASTER FORM DEED OF TRUST")
    assert DEED_LIKE.search("MASTER FORM DEED OF TRUST")


def test_swapping_a_deed_label_into_misfiled_text_flips_the_verdict() -> None:
    """The name test keys on the words: a deed label reads deed-like, a judgment label reads
    misfiled. Confusing the two must change the verdict."""
    assert name_says("WARRANTY DEED") == "deed-like"
    assert name_says("JUDGMENT") == "misfiled"
    assert name_says("WARRANTY DEED") != name_says("JUDGMENT")


def test_empty_label_is_skipped() -> None:
    records = {PLANTED.source_id: _rows("", "   ", "DEED")}
    assert recount(records, {PLANTED.source_id: PLANTED}) == []


def test_real_configs_load_and_recount_over_stored_samples() -> None:
    """Smoke test over the real repo: the field/map/default family is found and recounts its
    stored samples without a download. Counts are sample-scale, not the full lake."""
    specs = load_specs()
    assert len(specs) >= 40, "expected the field/map/default doc_type family"
    codes = recount_fixtures(specs)
    # Every reported code really lands in OTHER under its own config.
    for c in codes[:200]:
        assert classify(c.raw_value, specs[c.source_id]) == OTHER
        assert c.count >= 1


# --- the code-table verdict and audit -----------------------------------------------------


def test_verdict_classes() -> None:
    assert verdict("MECHANICS LIEN") == "lien"
    assert verdict("NOTICE OF JUDGMENT LIEN") == "lien"
    assert verdict("STATE TAX LIEN") == "lien"
    assert verdict("RELEASE OF LIEN") == "release"
    assert verdict("CERTIFICATE OF SATISFACTION") == "release"
    assert verdict("DEED OF RECONVEYANCE") == "release"
    assert verdict("DISCHARGE OF MORTGAGE") == "release"
    assert verdict("WARRANTY DEED") == "deed"
    assert verdict("DECLARATION OF HOMESTEAD") == "unclear"


def test_verdict_excludes_non_real_property_liens() -> None:
    """The "never guess" rule in reverse: lien-ish words that are not a real-property lien stay
    unclear, so they are proposed for review, never auto-flagged."""
    for name in (
        "LIEN WAIVER",
        "WAIVER OF LIEN",
        "SUBORDINATION OF LIEN",
        "LIEN GUARANTY",
        "LIEN AGREEMENT",
        "JUDGMENT INFORMATION STATEMENT",
        "SUBORDINATION OF LIEN RIGHTS",
        "RELEASE OF CHATTEL MORTGAGE",
        "PARTIAL RECONVEYANCE OF WATER",
        "ASSIGNMENT OF MORTGAGE",
        "AMENDMENT TO JUDGMENT",
    ):
        assert verdict(name) == "unclear", name


def test_non_lien_release_still_unclear() -> None:
    assert verdict("RELEASE OF MAINTENANCE JURISDICTION") == "unclear"


def test_audit_flags_other_codes_whose_name_is_a_lien() -> None:
    entries = [
        CodeEntry("zz.county.recorder_index", "L", "MECHANICS LIEN", OTHER),
        CodeEntry("zz.county.recorder_index", "RL", "RELEASE OF LIEN", OTHER),
        CodeEntry("zz.county.recorder_index", "LW", "LIEN WAIVER", OTHER),  # excluded
        CodeEntry("zz.county.recorder_index", "M", "MORTGAGE", "MORTGAGE"),  # mapped, fine
        CodeEntry("zz.county.recorder_index", "WD", "WARRANTY DEED", OTHER),  # deed, not clear
    ]
    flagged = {e.code for e in audit_code_tables(entries)}
    assert flagged == {"L", "RL", "WD"}  # lien, release, deed -- not the waiver, not the mapped
    clear = {e.code for e in clear_misses(entries)}
    assert clear == {"L", "RL"}  # the build guard fails only on the clear lien/release


def test_real_code_tables_cover_100_plus_counties() -> None:
    """The code-table family covers well over the 100-county bar, read from config with no
    download, and finds clear lien/release labels sitting in OTHER."""
    entries = load_code_tables()
    counties = {e.source_id for e in entries}
    assert len(counties) >= 100, f"only {len(counties)} code-table counties"
    clear = clear_misses(entries)
    assert clear, "expected some clear lien/release labels hidden in OTHER"
    # Every clear miss really is filed OTHER and really reads as a lien or release.
    for e in clear[:300]:
        assert e.doc_type == OTHER
        assert e.says in ("lien", "release")


# --- the 200-most-common unread names list ---------------------------------------------------


def test_common_unread_names_ranks_by_county_and_keeps_the_verdict() -> None:
    entries = [
        CodeEntry("a.x.recorder_index", "PL", "PLAT", OTHER),
        CodeEntry("b.y.recorder_index", "PL", "Plat", OTHER),  # same name, second county
        CodeEntry("c.z.recorder_index", "L", "LIEN", OTHER),
        CodeEntry("a.x.recorder_index", "WD", "WARRANTY DEED", "DEED"),  # mapped, not unread
    ]
    rows = common_unread_names(entries, top=10)
    names = [r.name for r in rows]
    assert names[0] == "PLAT"  # two counties -> ranks first
    assert "WARRANTY DEED" not in names  # it is read as DEED, not OTHER
    plat = next(r for r in rows if r.name == "PLAT")
    assert plat.counties == 2
    assert plat.says == "unclear" and plat.proposed is None
    lien = next(r for r in rows if r.name == "LIEN")
    assert lien.says == "lien" and lien.proposed is not None


def test_common_unread_names_is_bounded_and_covers_real_configs() -> None:
    rows = common_unread_names(load_code_tables(), top=200)
    assert 0 < len(rows) <= 200
    assert rows == sorted(rows, key=lambda r: (-r.counties, -r.codes, r.name))
    assert all(r.counties >= 1 for r in rows)
