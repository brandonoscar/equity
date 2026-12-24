"""The Compiled IDX config scaffolder: type names, party direction from counts, the draft."""

from __future__ import annotations

from collections import Counter
from datetime import date

import pytest
import yaml

from equity.adapters import compiled_idx as ci
from equity.adapters import compiled_idx_scaffold as sc
from equity.adapters.recorder_platform import ALWAYS_EXCLUDED
from equity.adapters.tyler_scaffold import Lexicon, Spec

LEX = Lexicon({}, {}, frozenset())


@pytest.mark.parametrize(
    ("name", "doc_type", "roles"),
    [
        ("TRUST DEED", "DEED_OF_TRUST", ("borrower", "lender")),
        ("DEED OF TRUST NO FEE", "DEED_OF_TRUST", ("borrower", "lender")),
        ("MORTGAGE", "MORTGAGE", ("borrower", "lender")),
        ("RELEASE OF MORTGAGE", "RELEASE", ("lender", "borrower")),
        ("JUDGEMENT NO FEE", "COURT_ORDER", ("other", "other")),
        ("JUDGMENT BACK INDEXED DOCUMENT", "COURT_ORDER", ("other", "other")),
        ("ABSTRACT OF JUDGMENT", "ABSTRACT_OF_JUDGMENT", ("other", "other")),
        ("STATE TAX LIEN", "TAX_LIEN_STATE", ("other", "other")),
        ("RELEASE OF STATE TAX LIENS", "RELEASE", ("other", "other")),
        ("FEDERAL TAX LIEN", "TAX_LIEN_FEDERAL", ("other", "other")),
        ("FEDERAL TAX LIEN RELEASES", "RELEASE", ("other", "other")),
        ("ABSTRACT OF EXECUTION", "EXECUTION", ("other", "other")),
        ("MECHANICS LIEN", "MECHANICS_LIEN", ("other", "other")),
        ("LIS PENDENS NC", "LIS_PENDENS", ("other", "other")),
        ("DEED", "DEED", ("grantor", "grantee")),
        ("SHERIFF DEED", "DEED", ("grantor", "grantee")),
        ("REVOCABLE TRANSFER ON DEATH DEED", "TRANSFER_ON_DEATH_DEED", ("grantor", "grantee")),
        ("SUBSTITUTION OF TRUSTEE", "SUBSTITUTE_TRUSTEE", ("other", "other")),
        ("TRUSTEE'S REPORT OF SALE", "TRUSTEE_REPORT", ("other", "other")),
        ("BINGO LICENSE", "OTHER", ("other", "other")),
        ("JUDGE NO FE", "COURT_ORDER", ("other", "other")),
        ("STATE JUDGEMENTS", "COURT_ORDER", ("other", "other")),
        ("JUDGEMENTS, ABSTRACTS", "COURT_ORDER", ("other", "other")),
        ("DEATH DEED", "TRANSFER_ON_DEATH_DEED", ("grantor", "grantee")),  # not a death record
        ("JUDG/LN NC", "COURT_ORDER", ("other", "other")),
        ("RELEASE LIEN NO FEE", "RELEASE", ("other", "other")),
        ("RELEASE LIENS STATE TAX", "RELEASE", ("other", "other")),
        ("STATUTORY LIEN", "STATUTORY_LIEN", ("other", "other")),
        ("CREDIT LINE D/T", "DEED_OF_TRUST", ("borrower", "lender")),
        ("REL MTG", "RELEASE", ("lender", "borrower")),
        ("ASSIGNMENT MORTAGE", "ASSIGNMENT", ("assignor", "assignee")),
        ("WRNTY DEED", "DEED", ("grantor", "grantee")),
        ("P OF ATTY", "POWER_OF_ATTORNEY", ("grantor", "grantee")),
        ("LIEN", "OTHER", ("other", "other")),  # which lien is not said
        ("TRUST", "OTHER", ("other", "other")),
        ("CORPORATE NAME CHANGE", "OTHER", ("other", "other")),
    ],
)
def test_map_type(name: str, doc_type: str, roles: tuple[str, str]) -> None:
    m = sc.map_type(name, "WV", LEX)
    assert m.spec is not None, m
    assert (m.spec.doc_type, (m.spec.grantors, m.spec.grantees)) == (doc_type, roles), m


@pytest.mark.parametrize(
    "name",
    ["DEATH RECORD", "DEATH", "DEATH CERTIFICATE", "DEATH OUT OF COUNTY VITALS", "BIRTH RECORD",
     "MARRIAGE LICENSE", "MARRIAGE", "CHILD SUPPORT", "CHILD ADVOCATE LIEN",
     "RELEASE CHILD ADVOCATE", "MILITARY DISCHARGE RECORD", "MEDICAID LIEN", "LIVING WILL",
     "HEALTH CARE POA", "CONFIDENTIAL DOCUMENT", "EXPUNGEMENT", "APP'T OF GUARDIAN/CONSERV",
     "MINISTER LICENSE", "ADOPTION", "NAME CHANGE"],
)  # fmt: skip
def test_vital_family_and_support_records_are_excluded(name: str) -> None:
    assert sc.map_type(name, "WV", LEX).spec is None
    # Whatever the config says, the adapter drops the obvious ones too.
    if not any(w in name for w in ("GUARDIAN", "MINISTER", "CONFIDENTIAL", "NAME CHANGE")):
        assert ALWAYS_EXCLUDED.search(name), name


def test_fee_suffixes() -> None:
    assert sc.base_name("judgement  no fee") == "JUDGEMENT"
    assert sc.base_name("RELEASE NC") == "RELEASE"
    assert sc.base_name("LIS PENDENS BACK INDEXED DOCUMENT") == "LIS PENDENS"
    assert sc.base_name("DEED") == "DEED"


def _pool(grantor_org: int, grantor_person: int, grantee_org: int, grantee_person: int
          ) -> dict[tuple[str, str, str], Counter[str]]:  # fmt: skip
    return {("DEED_OF_TRUST", "borrower", "lender"): Counter({
        "GRANTOR:org": grantor_org, "GRANTOR:person": grantor_person,
        "GRANTEE:org": grantee_org, "GRANTEE:person": grantee_person})}  # fmt: skip


def test_direction_is_checked_on_the_sample() -> None:
    m = sc.map_type("TRUST DEEDS", "WV", LEX)
    assert sc.directed(m, _pool(1, 9, 9, 1)).how.endswith("_checked")
    assert sc.directed(m, _pool(0, 1, 2, 0)).how.endswith("_unsampled")
    flipped = sc.directed(m, _pool(9, 1, 1, 9))
    assert flipped.how.endswith("_neutral") and flipped.spec == Spec("DEED_OF_TRUST")
    deed = sc.map_type("DEED", "WV", LEX)
    assert sc.directed(deed, {}) == deed  # no lender or creditor: nothing to check


def test_side_counts_and_pooling_keep_no_names() -> None:
    rows = [
        {"type": "TRUST DEED", "sub": "GRANTOR", "name": "TESTOWNER A", "sub2": "GRANTEE",
         "other": "TESTOWNER BANK NA"},
        {"type": "TRUST DEED NO FEE", "sub": "GRANTOR", "name": "TESTOWNER B", "sub2": "",
         "other": ""},
    ]  # fmt: skip
    counts = sc.side_counts(rows)
    assert counts == {"TRUST DEED": Counter({"GRANTOR:person": 1, "GRANTEE:org": 1}),
                      "TRUST DEED NO FEE": Counter({"GRANTOR:person": 1})}  # fmt: skip
    pool = sc.pooled([counts], "WV", LEX)
    assert pool[("DEED_OF_TRUST", "borrower", "lender")] == Counter(
        {"GRANTOR:person": 2, "GRANTEE:org": 1})  # fmt: skip


def test_check_robots() -> None:
    base = "http://129.71.0.1/"
    sc.check_robots(404, "", base)
    sc.check_robots(200, "<html><body>Not found</body></html>", base)  # an HTML error page
    sc.check_robots(200, "User-agent: *\nAllow: /\n", base)
    with pytest.raises(sc.Refused, match="names Claude"):
        sc.check_robots(200, "User-agent: ClaudeBot\nDisallow: /\n", base)
    with pytest.raises(sc.Refused, match="disallows"):
        sc.check_robots(200, "User-agent: *\nDisallow: /\n", base)


def test_render_parses_and_loads() -> None:
    sv = sc.Survey("54011", "Cabell", "http://www.example-clerk.org/", 404, date(2026, 12, 17),
                   ("DEED", "TRUST DEED", "JUDGEMENT", "DEATH RECORD", "DEED"),
                   ("GRANTOR", "GRANTEE", "CREDITOR", "DEBTOR"), 1599,
                   {"TRUST DEED": {"GRANTOR:person": 9, "GRANTEE:org": 9},
                    "ODD NEW TYPE": {"GRANTOR:person": 1}})  # fmt: skip
    assert sc.Survey.from_json(sv.to_json()) == sv
    pool = sc.pooled([sv.counts], "WV", LEX)
    text = sc.render(sv, sc.mapped_types(sv, LEX, pool))
    d = yaml.safe_load(text)
    assert d["source_id"] == "wv.cabell.recorder_index" and d["county_fips"] == "54011"
    assert set(d["codes"]) == {"DEED", "TRUST DEED", "JUDGEMENT", "ODD NEW TYPE"}
    assert d["exclude_codes"] == {"DEATH RECORD": "DEATH RECORD"}
    assert "2026-12-17" in d["terms"]["owner_decision"] and "Judgment types" in text
    assert "JUDGEMENT" in text.split("Judgment types on this county's list:")[1].split("\n")[0]
    cfg = ci.load_config(d)
    assert cfg.codes["TRUST DEED"].first == "borrower" and cfg.first_day == date(2016, 12, 11)
    assert sc.source_id("OH", "Meigs") == "oh.meigs.recorder_index"
