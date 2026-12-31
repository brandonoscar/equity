"""Task 7: the Oregon clerk's-lien judgment rule, and proof it leaves the other rule sets alone.

Synthetic inputs only (the stored records are real people's and pseudonymized here). The point of
the Oregon rule set is narrow: an entry that prints it is recorded AS a lien is a judgment_lien;
every other Oregon judgment type, and every family with no rule set, stays as it was.
"""

from __future__ import annotations

from equity.judgment_filings import judgment_class, load_classes

RS = load_classes()


def cls(source_id: str, doc_type_raw: str, text: str = "") -> str | None:
    return judgment_class(
        {"source_id": source_id, "doc_type_raw": doc_type_raw, "legal_desc_raw": text}, RS
    )


def test_oregon_clerks_lien_types_are_judgment_liens() -> None:
    jl = "judgment_lien"
    assert cls("or.yamhill.recorder_index", "JUDGMENT ACTING AS LIEN") == jl
    assert cls("or.jackson.recorder_index", "CLERKS - LIEN TRANSCRIPT OF JUDGEMENT") == jl
    # a property description in the text does not change the type-driven result
    assert cls("or.yamhill.recorder_index", "JUDGMENT ACTING AS LIEN", "L 1 OAKBROOK") == jl


def test_oregon_modifiers_and_generic_judgments_stay_unclear() -> None:
    for dt in (
        "CLERKS LIEN - TRANSCRIPT OF JUDGEMENT ASSIGNMENT",
        "CLERKS LIEN - ASSIGNMENT OF JUDGMENT",
        "CLERKS LIEN - JUDGMENT EXTENSION",
        "ABSTRACT OF JUDGMENT",
        "JUDGMENT RENEWAL",
    ):
        assert cls("or.washington.recorder_index", dt) == "unclear", dt


def test_families_without_a_rule_set_are_unchanged() -> None:
    # No rule set covers these, so judgment_class returns None (not unclear): untouched by task 7.
    assert cls("fl.duval.recorder_index", "JUDGMENT", "L 104 OAKBROOK") is None
    assert cls("ca.orange.recorder_index", "ABSTRACT OF JUDGMENT") is None
    assert cls("tx.lubbock.recorder_index", "ABSTRACT OF JUDGMENT", "SEE INSTRUMENT") is None


def test_adding_oregon_did_not_disturb_the_existing_rule_sets() -> None:
    assert cls("fl.walton.recorder_index", "CERT COPY", "FINES & COSTS") == "drop"
    assert cls("fl.walton.recorder_index", "FINAL JUDGMENT", "DEFAULT") == "unclear"
    assert cls("fl.gadsden.recorder_index", "JUDGMENT", "2019-CF-123") == "criminal_case_judgment"
    assert cls("wv.boone.recorder_index", "JUDGMENT", "20-M03C-00012") == "state_money_judgment"
    assert cls("wv.brooke.recorder_index", "JUDGMENT", "2:20-CV-00012") == "federal_money_judgment"
