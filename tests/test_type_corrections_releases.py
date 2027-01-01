"""No release-worded code in config/type_corrections.yaml is proposed as a lien.

A satisfaction, release, discharge, termination or withdrawal ends a lien. Typed as
JUDGMENT_LIEN or TAX_LIEN_FEDERAL it would read as a new, open lien, the opposite of what was
recorded. This test reads the committed proposal and fails on any correction whose name carries a
release word (spelled out or in the abbreviations recorders use) but whose target is not
RELEASE / PARTIAL_RELEASE. Such a name belongs in RELEASE, PARTIAL_RELEASE, or the review list.

Word list (whole words, so "ANTI-TERRORISM", "SAIF", "RELOCATION" and "SATELLITE" do not count):
RELEAS*, RELSE, REL, RLSE, RLS, SAT, SATIS*, DISCHARG*, DISCHG, DSCHG, DIS/, TERMINAT*, TERM.,
TERMS, WITHDRA*, VACAT*, VOID*, ANNUL*, EXPIR*, NONATTACH*, WAIV*/WAVIER, CANCEL*, CANC, CANCL,
RECONVEY*. A bare DIS is not a release word (e.g. a "DIS VET" exemption), only "DIS/".

Exceptions (not counted as release words): SUBORDINAT* (a subordination keeps the lien in force;
it changes priority, it does not end the lien), and REVOK*/REVOC*/RESCI*/REINSTAT* (undoing a
release puts the lien back, see quality/hidden_types.UNDOES_A_RELEASE). Neither is ever a
reason to call a lien-typed name a release.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

TABLE = Path(__file__).resolve().parent.parent / "config" / "type_corrections.yaml"
RELEASE_TYPES = frozenset({"RELEASE", "PARTIAL_RELEASE"})

RELEASE_WORD = re.compile(
    r"\b(RELEAS\w*|RELSE|REL|RLSE|RLS|SAT|SATIS\w*|DISCHARG\w*|DISCHG|DSCHG|TERMINAT\w*|TERMS|"
    r"WITHDRA\w*|VACAT\w*|VOID\w*|ANNUL\w*|EXPIR\w*|NONATTACH\w*|NON-ATTACH\w*|WAIV\w*|WAVIER|"
    r"CANCEL\w*|CANC|CANCL|RECONVEY\w*)\b|\bDIS/|\bTERM\."
)


def release_worded(name: str) -> bool:
    return bool(RELEASE_WORD.search(" ".join(name.upper().split())))


def release_rows_typed_as_liens() -> list[tuple[str, str, str]]:
    data = yaml.safe_load(TABLE.read_text(encoding="utf-8"))
    return [
        (str(r["source_id"]), str(r["name"]), str(r["to"]))
        for r in data.get("corrections") or []
        if str(r["to"]) not in RELEASE_TYPES and release_worded(str(r["name"]))
    ]


def test_word_list_flags_release_names() -> None:
    for name in (
        "SAT JUDGMENT",
        "PARTIAL SATIS OF JUDGMENT",
        "PT REL JUDGMENT",
        "PARTIAL RLSE STATE TAX LIEN",
        "CERT OF DISCHG OF FED TAX LIEN",
        "DIS/FED TAX LIEN",
        "TERM. OF CONSTRUCTION LIEN",
        "WITHDRAWL OF FEDERAL TAX LIEN",
        "FEDERAL TAX LIEN WITHDRAWN",
        "ORDER VACATING JUDGMENT",
        "CC VOID JUDGMENT",
        "ANNULMENT OF JUDGMENT",
        "Expiration Of State Tax Lien",
        "CERTIFICATE OF NONATTACHMENT FEDERAL TAX LIEN",
        "LIEN WAVIER OF CONSTRUCTION LIEN",
        "RELSE JUDGMENT",
        "RELSE FED TAX LIEN",
        "DSCHG FED TAX LIEN",
        "CANC JUDGMENT LIEN",
        "PARTL REL JUDGMENT",
        "PTL REL FED TAX LIEN",
    ):
        assert release_worded(name), name


def test_word_list_spares_true_liens() -> None:
    for name in (
        "FED TAX LIEN ANTI-TERRORISM",  # TERM inside a word
        "CONSTRUCTION - LIEN SAIF LIEN",  # SAIF is not SAT
        "LIEN FOR RELOCATION COSTS",  # RELOCATION is not REL
        "SATELLITE DISTRICT ASSESSMENT LIEN",
        "SUBORD FED TAX LIEN",  # exception: subordination keeps the lien
        "REVOCATION OF FED TAX LIEN",  # exception: REVOC* is not a release word
        "TERMINAL DISTRICT LIEN",
        "JUDGMENT LIEN DIS VET",  # bare DIS is not a release word
        "JUDGMENT LIEN",
        "FEDERAL TAX LIEN",
    ):
        assert not release_worded(name), name


def test_no_release_worded_correction_is_typed_as_a_lien() -> None:
    bad = release_rows_typed_as_liens()
    print(f"release-worded corrections typed as liens: {len(bad)}")
    assert bad == [], "\n".join(f"{s} | {n} -> {t}" for s, n, t in bad)
