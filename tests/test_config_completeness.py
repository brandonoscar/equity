"""Recorder configs, read as YAML rather than line by line: a notice of default or sale is typed
as one however its label is spelt, and a recorded abstract of judgment is listed as a filing.

Both checks are ratchets. What main already had when they were written is in the two KNOWN_ sets
below, for the owner to map or to confirm; anything new fails. Delete an entry once it is mapped.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from functools import cache
from typing import Any

import pytest
import yaml

from equity import judgment_filings
from equity.config import CONFIG_DIR

_LOADER: Any = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def coded_types(data: Mapping[str, Any]) -> Iterator[tuple[str, str, Mapping[str, Any]]]:
    """(code, label, spec) of a config's `codes:` (most platforms) and `doc_types:` (Acclaim,
    LandmarkWeb) maps."""
    for section in ("codes", "doc_types"):
        entries = data.get(section)
        for code, spec in entries.items() if isinstance(entries, dict) else ():
            if isinstance(spec, dict) and "doc_type" in spec:
                label = str(spec.get("desc") or spec.get("name") or code)
                yield str(code), " ".join(label.upper().split()), spec


@cache
def recorder_types() -> tuple[tuple[str, str, str, Mapping[str, Any]], ...]:
    out = []
    for path in sorted((CONFIG_DIR / "recorders").rglob("*.yaml")):
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=_LOADER)  # noqa: S506
        if isinstance(data, dict):
            source_id = str(data.get("source_id") or path.stem)
            out += [(source_id, *entry) for entry in coded_types(data)]
    return tuple(out)


_N = r"\b(?:NOTICE|NOTC|NTC|NOT|NT)\b"
NOTICE = re.compile(
    rf"{_N}[ /-]*(?:OF )?(?:AMEND\w* )?(?:DEFAULT|DEF)\b"
    rf"|{_N}.*\bTRUSTEE'?S?'? SALE\b"
    rf"|{_N} (?:OF )?(?:FORECLOSURE )?SALE\b(?! AGREEMENT)"
)
# Another document about a notice (see test_notice_doc_types), or one that ends or serves it.
ABOUT_A_NOTICE = re.compile(
    r"REQ|RQST|DEMAND|CANC|\bCAN\b|RELEASE|\bRELS?\b|WITHDR|TERMINAT|RESCI|RECISS|DISC|POSTPON|CONTINU"
    r"|AFF|INSTRUCTION|PROOF|\bPRF\b|\bTAX\b|JUDG|\bLIEN SALE\b"
)


def is_notice(label: str) -> bool:
    return NOTICE.search(label) is not None and ABOUT_A_NOTICE.search(label) is None


@pytest.mark.parametrize(
    "label",
    [
        "NOTICE OF DEFAULT",
        "NOTICE OF DEFAULT AND ELECTION TO SELL",
        "NOTICE/DEFAULT",
        "NOTICE AMEND DEFAULT",
        "NTC OF TRUSTEES SALE",
        "NOTICE OF TRUSTEE'S SALE",
        "TRUSTEES NOTICE OF SALE",
        "MORTGAGE - NOTICE OF SALE",
    ],
)
def test_a_notice_is_recognised_however_it_is_spelt(label: str) -> None:
    assert is_notice(label)


@pytest.mark.parametrize(
    "label",
    [
        "REQUEST FOR NOTICE OF DEFAULT",
        "RESCISSION OF NOTICE OF DEFAULT",
        "NOTICE OF DISCON. OF TRUSTEES SALE",
        "NOTICE OF SALE AGREEMENT",
        "AFFIDAVIT OF MAILING NOTICE OF SALE",
        "RESCISSION NOTICE TAX SALE",
        "SUB AGRMT & CAN NOT DEFAULT",
        "LIEN SALE NOTICE",
        "DEFAULT JUDGMENT",
    ],
)
def test_a_document_about_a_notice_is_not_one(label: str) -> None:
    assert not is_notice(label)


KNOWN_UNTYPED_NOTICES: frozenset[tuple[str, str]] = frozenset({
    ("ne.boone.recorder_index", "NOAMDE"),  # NOTICE AMEND DEFAULT
    ("ne.burt.recorder_index", "ANOTS"),  # AMENDED NTC TRUSTEES SALE
    ("ne.burt.recorder_index", "NOTS"),  # NTC OF TRUSTEES SALE
    ("ne.butler.recorder_index", "NOAMDE"),  # NOTICE AMEND DEFAULT
    ("ne.cass.recorder_index", "NOTDFS"),  # NOTICE DEF & FORECLOSURE SALE
    ("ne.gage.recorder_index", "NOAMDE"),  # NOTICE AMEND DEFAULT
    ("ne.hamilton.recorder_index", "NDES"),  # NOTICE OF DEF-ELECT TO SELL
    ("ne.harlan.recorder_index", "NOAMDE"),  # NOTICE AMEND DEFAULT
    ("ne.hitchcock.recorder_index", "NOAMDE"),  # NOTICE AMEND DEFAULT
    ("ne.howard.recorder_index", "NOAMDE"),  # NOTICE AMEND DEFAULT
    ("ne.nance.recorder_index", "CORRNS"),  # CORRECTIVE NOTICE OF SALE
    ("ne.nance.recorder_index", "NOAMDE"),  # NOTICE AMEND DEFAULT
    ("ne.nemaha.recorder_index", "NOAMDE"),  # NOTICE AMEND DEFAULT
    ("ne.red_willow.recorder_index", "NSRE"),  # NOTICE OF SALE REAL ESTATE
    ("ne.saline.recorder_index", "NOAMDE"),  # NOTICE AMEND DEFAULT
    ("ne.webster.recorder_index", "ANS"),  # AMENDED NOTICE OF SALE
    ("or.benton.recorder_index", "MORTGAGE - NOTICE OF SALE"),
    ("or.klamath.recorder_index", "TNS"),  # TRUSTEES NOTICE OF SALE
    ("or.malheur.recorder_index", "NOTC DEF SELL"),
    ("or.malheur.recorder_index", "NOTC DEFAULT"),
    ("or.polk.recorder_index", "TNS"),  # TRUSTEES NOTICE OF SALE
    ("or.tillamook.recorder_index", "AMEND NOT DEFAULT"),
    ("or.tillamook.recorder_index", "NOT SALE REAL PROP"),
    ("or.tillamook.recorder_index", "TRUSTEE NOTICE SALE"),
    ("or.umatilla.recorder_index", "DEED - NOTICE OF SALE"),
    ("or.umatilla.recorder_index", "MORTGAGE - NOTICE OF SALE"),
    ("or.umatilla.recorder_index", "TRUST DEED - AMENDED NOTICE OF SALE"),
    ("or.umatilla.recorder_index", "TRUSTEES NOTICE OF SALE ON FORECLOSURE"),
    ("wa.mason.archive_land_records", "Ntc Of Trustee Sale"),
    ("wa.spokane.archive_land_records", "Notice of Trustee Sale Commercial"),
    ("wa.walla_walla.archive_land_records", "Notice of Trustees Sale Commercial Loan"),
    ("wa.whitman.archive_land_records", "Notice/default"),
    ("wv.jefferson.recorder_index", "NOTICE OF SALE U/DEED TRUST"),
})  # fmt: skip


def test_no_new_notice_of_default_or_sale_loads_as_other() -> None:
    """PR 285: California counties loaded their notices of default and sale as OTHER."""
    left = {(s, code): label for s, code, label, spec in recorder_types()
            if spec["doc_type"] == "OTHER" and is_notice(label)}  # fmt: skip
    new = {k: v for k, v in left.items() if k not in KNOWN_UNTYPED_NOTICES}
    assert not new, f"map to NOTICE_OF_DEFAULT or NOTICE_OF_SALE: {new}"


def test_a_notice_written_over_several_lines_is_read_too() -> None:
    """The line-by-line check in test_notice_doc_types sees neither of these."""
    data = yaml.safe_load(
        "codes:\n  ND:\n    desc: Notice of Default\n    doc_type: OTHER\n"
        "doc_types:\n  NOTICE OF TRUSTEE SALE: {direct: other,\n    doc_type: OTHER}\n"
    )
    assert [is_notice(label) for _, label, _ in coded_types(data)] == [True, True]


# Utah and the two California support codes are left out on purpose (the config file says why).
KNOWN_UNLISTED_ABSTRACTS: frozenset[tuple[str, str]] = frozenset({
    ("ca.contra_costa.recorder_index", "1"),  # ABSTRACT JUDGMENT
    ("ca.orange.recorder_index", "155"),  # NT SUPPORT JDGT
    ("ca.san_mateo.recorder_index", "JS"),  # JUDGEMENT OF SUPPORT OR ABSTRACT OF JS
    ("co.montrose.recorder_index", "TJ"),  # TRANSCRIPT OF JUDGMENT
    ("ne.antelope.recorder_index", "FEDABS"),  # FEDERAL ABSTRACT OF JUDGMENT
    ("ne.boone.recorder_index", "ABSJUG"),  # ABSTRACT OF JUDGEMEN
    ("ne.butler.recorder_index", "ABSJUG"),  # ABSTRACT OF JUDGEMEN
    ("ne.cass.recorder_index", "ABSJUG"),  # ABSTRACT JUDGEMENT
    ("ne.colfax.recorder_index", "ABS"),  # ABSTRACT OF JUDGEMENT
    ("ne.colfax.recorder_index", "ABSJUG"),  # ABSTRACT OF JUDGEMENT
    ("ne.gage.recorder_index", "ABSJUG"),  # ABSTRACT OF JUDGEMEN
    ("ne.harlan.recorder_index", "ABSJUG"),  # ABSTRACT OF JUDGEMEN
    ("ne.hitchcock.recorder_index", "ABSJUG"),  # ABSTRACT OF JUDGEMEN
    ("ne.howard.recorder_index", "ABSJUG"),  # ABSTRACT OF JUDGEMEN
    ("ne.nance.recorder_index", "ABSJUG"),  # ABSTRACT OF JUDGEMEN
    ("ne.rock.recorder_index", "ABSJUG"),  # ABSTRACT OF JUDGEMEN
    ("ne.saline.recorder_index", "ABSJUG"),  # ABSTRACT OF JUDGEMEN
    ("ne.seward.recorder_index", "ABSJUG"),  # ABSTRACT OF JUDGEMENT
    ("ne.webster.recorder_index", "ABS"),  # ABSTRACT OF JUDGEMENT NOTICE
    ("oh.crawford.recorder_index", "ABSTRACT JUDGEMENT LIEN"),
    ("oh.noble.recorder_index", "ABSTR JUDG"),
    ("ok.canadian.recorder_index", "SJ"),  # STATEMENT OF JUDGEMENT
    ("tx.fayette.recorder_index", "ABSTRACT JUDGEMENT ETC"),
    ("tx.fayette.recorder_index", "ABSTRACT JUDGMENT"),
    ("ut.utah.recorder_index", "ABST J"),
})  # fmt: skip


def test_no_new_abstract_of_judgment_is_missing_from_the_filings_config() -> None:
    """A code typed ABSTRACT_OF_JUDGMENT gives no judgment_lien_filing row until its stored
    value is in config/judgment_filings.yaml, and nothing else says so. (Assignments of a
    judgment have their own check in test_judgment_filings.)"""
    listed = judgment_filings.load()
    new = {}
    for source_id, code, label, spec in recorder_types():
        if spec["doc_type"] != "ABSTRACT_OF_JUDGMENT" or (
            (source_id, code) in KNOWN_UNLISTED_ABSTRACTS
        ):
            continue
        # What a platform stores is the code or its description; either being listed will do.
        stored = {judgment_filings.norm(code), judgment_filings.norm(label)}
        if not stored & set(listed.get(source_id, {})):
            new[(source_id, code)] = label
    assert not new, f"list in config/judgment_filings.yaml, or say why not here: {new}"
