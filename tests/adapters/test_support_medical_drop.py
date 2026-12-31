"""Child-support and hospital / medical liens are dropped on every county at load, even where
a county's config maps the code; wage liens are kept (owner, 2026-12-30).

The sweep reads every config/recorders/*.yaml. Its own word list, not the adapters'
classifier, says which types are support or medical liens, with the look-alikes that are not
listed by name (a "NON SUPPORT" judgment, an AFFIDAVIT OF SUPPORT, directives to physicians,
health-department liens and orders)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity.adapters import day_index
from equity.adapters.recorder_platform import (
    HELD_PLATFORMS,
    RECORDERS_DIR,
    platform_configs,
    support_or_medical_lien,
)

# The test's own reading of a type's words (upper case, punctuation as spaces).
SUPPORT_WORDS = re.compile(
    r"\bCHILD ?SUPP?\w*|\bSUPPORT (ENFORCEMENT|JUDGE?MENT|JDGT|ORD\w*|LIEN|WITHHOLDING)"
    r"|\bJUDGE?MENT OF SUPPORT\b|\bNOTICE OF SUPPORT\b|\bNT SUPPORT\b|\bFAMILY SUPPORT\b"
    r"|\bWITHHOLDING FOR SUPPORT\b|\bSUPP (LIEN|JDG)|\bACCRUED SUPP|\bABST SUPP"
    r"|\bCS LIEN|\bDCSS\b|\bOCSE\b|\bIV D\b"
)
MEDICAL_WORDS = re.compile(
    r"\bHOSPITAL|\bHOSP LIEN|\bMEDICAID|\bMEDICADE|\bMEDICARE|\bMEDICAL ASSIST"
    r"|\bMEDICAL LIEN|\bMED LIEN|\b(HEALTH|HLTH) CARE LIEN|\bPHYSICIANS? LIEN"
    r"|\b(AMBULANCE|AMB|EMS) LIEN|\bESTATE RECOVERY"
)
WAGE_WORDS = re.compile(r"\bWAGES?\b")
# Types that look like support or medical liens and are not: kept. A tax is always kept.
NOT_SUPPORT = re.compile(
    r"\bNON ?SUPPORT\b|\bAFFIDAVIT OF SUPPORT\b|\bTAX\b|\bHOSPITAL (DIST|DISTRICT|AUTHORITY)\b"
    r"|\bAMEND\w* SUPP\b"
)

# Where the plan found mapped support / hospital codes getting through, by county.
PINNED_DROPS = {
    "tx.ector.recorder_index": {"CSL", "RCSL", "PCS", "ACSL", "HL", "RHL"},
    "tx.winkler.recorder_index": {"CSL", "HL"},
    "ut.sevier.recorder_index": {"CHILD SUPPORT LIEN"},
    "ky.henderson.recorder_index": {"KY STATE CHILD SUPPORT LIEN"},
    "ne.burt.recorder_index": {"HSPLEN", "NCSL"},
    "or.klamath.recorder_index": {"HL"},
    "al.shelby.recorder_index": {"HOSL", "HOSLR"},
    "tx.mitchell.recorder_index": {"CHILD SUPPORT LIEN", "RELEASE CHILD SUPPORT LIEN"},
    "ca.orange.recorder_index": {"155"},
    "wa.pierce.archive_land_records": {"SUPPORT ENFORCEMENT LIEN"},
    "wv.tyler.recorder_index": {"AFFIDAVIT OF ACCRUED SUPP"},
    "ca.humboldt.recorder_index": {"AJ01"},  # ABST SUPP JDG
}
PINNED_KEPT = {
    "wa.spokane.recorder_index": {"WAGE LIEN", "ASSIGNMENT OF WAGES"},
    "wa.garfield.recorder_index": {"WAGEL", "RELEASEWL", "ASW"},
    "ca.del_norte.recorder_index": {"JDGTAB"},  # JUDGMENT ABSTRACT NON SUPPORT
    "ny.dutchess.clerk_index": {"82"},  # Notice of Health Department Lien
    "tx.fayette.recorder_index": {"AMEND & SUPP LIEN AFFD"},  # supplemental, not support
    "oh.crawford.recorder_index": {"JOB & FAMILY LIEN"},  # Brandon's call (PR body)
}

TYLER = ("tyler_selfservice", "tyler_eagleweb")  # read by tyler_selfservice.load_config


def words(code: str, v: Any) -> str:
    text = f"{code} {v.get('name') or ''} {v.get('desc') or ''}" if isinstance(v, dict) else code
    return " ".join(re.sub(r"[^A-Z0-9]+", " ", text.upper()).split())


def is_support_or_medical(text: str) -> bool:
    if NOT_SUPPORT.search(text):
        return False
    if SUPPORT_WORDS.search(text):
        return True  # a wage assignment for child support is child support
    return not WAGE_WORDS.search(text) and bool(MEDICAL_WORDS.search(text))


def raw_configs() -> list[tuple[Path, dict[str, Any]]]:
    out = []
    for p in sorted(RECORDERS_DIR.glob("*.yaml")):
        d = yaml.safe_load(p.read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("platform"):
            out.append((p, d))
    return out


def raw_types(d: dict[str, Any]) -> dict[str, str]:
    """{code: its words} of every type a config maps (codes; Acclaim types and other_types)."""
    out = {str(c): words(str(c), v) for c, v in (d.get("codes") or {}).items()}
    out.update({str(t): words(str(t), None) for t in d.get("types") or {}})
    out.update({str(t): words(str(t), None) for t in d.get("other_types") or ()})
    return out


def mapped(d: dict[str, Any]) -> set[str]:
    return {
        *map(str, d.get("codes") or {}),
        *map(str, d.get("types") or {}),
        *map(str, d.get("other_types") or ()),
    }


def effective() -> dict[str, dict[str, Any]]:
    """Every non-Tyler config as its adapter reads it (platform_configs)."""
    platforms = {str(d["platform"]) for _, d in raw_configs()} - set(TYLER)
    return {str(d["source_id"]): d for p in sorted(platforms) for d in platform_configs(p)}


def expected_drops() -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for _, d in raw_configs():
        hit = {c for c, t in raw_types(d).items() if is_support_or_medical(t)}
        if hit:
            out[str(d["source_id"])] = hit
    return out


def test_the_sweep_finds_support_and_medical_codes_in_many_counties() -> None:
    drops = expected_drops()
    assert len(drops) >= 25
    for sid, codes in PINNED_DROPS.items():
        assert codes <= drops[sid], sid
    for sid, codes in PINNED_KEPT.items():
        assert not codes & drops.get(sid, set()), sid


def mapped_through(held: bool) -> dict[str, list[str]]:
    """{county: its support / medical lien types still mapped or not dropped at load}, over the
    held platforms (held) or all the others."""
    eff = effective()
    through: dict[str, list[str]] = {}
    for sid, codes in expected_drops().items():
        if sid not in eff or (eff[sid]["platform"] in HELD_PLATFORMS) != held:
            continue  # Tyler counties: test_tyler_counties_drop_support_and_medical_liens
        d = eff[sid]
        left = codes & mapped(d)
        if d["platform"] == "recorderworks":
            searched = {str(c) for g in d.get("search_groups") or () for c in g}
            left |= codes & (searched | {str(c) for c in d.get("number_codes") or ()})
        else:
            dropped = {
                *map(str, d.get("exclude_codes") or ()),
                *map(str, d.get("exclude") or ()),
                *map(str, d.get("exclude_types") or ()),
            }
            left |= codes - dropped
        if left:
            through[sid] = sorted(left)
    return through


def test_no_county_config_maps_a_support_or_medical_lien() -> None:
    """Every mapped support / medical lien type of a non-Tyler county is out of its map at load
    and in what the platform drops (RecorderWorks: out of every search)."""
    assert mapped_through(held=False) == {}


@pytest.mark.xfail(
    strict=True,
    reason="HELD_PLATFORMS (Nebraska, dts_paxworld, eagleweb_list, RecorderWorks, "
    "compiled_idx) wait for the owner's test updates in the PR body; remove this mark once "
    "HELD_PLATFORMS is empty",
)
def test_held_platforms_drop_support_and_medical_liens() -> None:
    assert mapped_through(held=True) == {}


def test_day_index_counties_drop_the_documents() -> None:
    """A document of such a type is left out before anything is stored (DayIndexConfig.drops),
    and a wage lien is not."""
    users = {"bis_davidson", "bis_lookup", "bis_namepick", "clerktrack", "computer_arts",
             "duprocess", "eagleweb", "edoctec_records", "edoctec_webforms",
             "helion_drr", "wa_digital_archives", "dutchess_clerk"}  # fmt: skip
    drops = expected_drops()
    checked = 0
    for _, raw in raw_configs():
        if raw["platform"] not in users:
            continue
        cfg = day_index.load_config(raw)  # the file as written, not platform_configs' copy
        for code in drops.get(cfg.source_id, ()):
            assert cfg.drops({"code": code, "number": "1"}), (cfg.source_id, code)
            checked += 1
        for code, text in raw_types(raw).items():
            if WAGE_WORDS.search(text):
                assert not cfg.drops({"code": code, "number": "1"}), (cfg.source_id, code)
                assert code in cfg.codes, (cfg.source_id, code)
    assert checked >= 50


def test_an_unknown_type_naming_support_or_a_hospital_lien_is_dropped() -> None:
    cfg = day_index.load_config(next(d for _, d in raw_configs() if d["platform"] == "eagleweb"))
    for code in ("HOSPITAL LIEN", "NOTICE OF CHILD SUPPORT LIEN", "AMBULANCE LIEN"):
        assert code not in cfg.codes
        assert cfg.drops({"code": code, "number": "1"}), code
    assert not cfg.drops({"code": "WAGE LIEN TESTONLY", "number": "1"})


def test_wage_liens_stay_mapped_everywhere() -> None:
    eff = effective()
    for _, raw in raw_configs():
        sid = str(raw["source_id"])
        if sid not in eff or raw["platform"] in HELD_PLATFORMS:
            continue
        for code, text in raw_types(raw).items():
            if WAGE_WORDS.search(text):
                assert code in mapped(eff[sid]), (sid, code)
    for sid, codes in PINNED_KEPT.items():
        if sid in eff:
            assert codes <= mapped(eff[sid]), sid


@pytest.mark.parametrize(
    ("text", "dropped"),
    [
        ("CSL CHILD SUPPORT LIEN", True),
        ("CHILDSUPTLN CHILD SUPPORT LIEN", True),
        ("PARTIAL RELEASE OF CHILD-SUPPORT LIEN", True),
        ("SUBORDINATION CHILD SUPP LIEN", True),
        ("SEL SUPPORT ENFORCEMENT LIEN", True),
        ("155 NT SUPPORT JDGT", True),
        ("0282 NOTICE OF SUPPORT JUDGMENT", True),
        ("SUPPORT ORD", True),
        ("HL HOSPITAL LIEN", True),
        ("CORR HOSP LIEN", True),
        ("RHL Release Of Health Care Lien", True),
        ("321 PHYSICIANS LIENS", True),
        ("AMBULANCE LIEN SATIS", True),
        ("MEDICAID LIEN/FEDERAL", True),
        ("MAL MEDICAL ASSISTANCE LIEN", True),
        ("AJ01 ABST SUPP JDG", True),
        ("AFFIDAVIT OF ACCRUED SUPP", True),
        ("INCOME WITHHOLDING FOR SUPPORT", True),
        ("WAGE ASSIGNMENT FOR CHILD SUPPORT", True),
        ("CHILD SUPPORT WAGE WITHHOLDING ORDER", True),
        ("HOSP LIENS", True),
        ("MED LIEN", True),
        ("HLTH CARE LIEN", True),
        ("DCSS LIEN", True),
        ("OCSE LIEN", True),
        ("IV-D LIEN", True),
        ("ESTATE RECOVERY LIEN", True),
        ("EMS LIEN", True),
        ("AMB LIEN", True),
        ("SUPP LIEN", True),
        ("CS LIEN", True),
        ("WAGE LIEN", False),
        ("WAGE RELEASE OF LIEN", False),
        ("ASW ASSIGNMENT OF WAGES", False),
        ("JDGTAB JUDGMENT ABSTRACT NON SUPPORT", False),
        ("AFFIDAVIT OF SUPPORT", False),
        ("DIRECTIVE TO PHYSICIANS AND FAMILY", False),
        ("82 Notice of Health Department Lien", False),
        ("PHL PHYSICIAN LICENSE", False),
        ("AGREEMENTS-AMBULANCE", False),
        ("HOSPITAL DISTRICT DEED", False),
        ("ABSTRACT OF JUDGMENT", False),
        ("HOSPITAL DIST TAX LIEN", False),
        ("HOSPITAL AUTHORITY TAX LIEN", False),
        ("TAX LIEN - HOSPITAL", False),
        ("HOSPITAL DISTRICT", False),
        ("LATERAL SUPPORT AGREEMENT", False),
        ("SUPPORT AGREEMENT", False),
        ("JUDGMENT NONSUPPORT", False),
        ("WAGE CLAIM LIEN", False),
        ("AMEND & SUPP LIEN AFFD", False),
        ("JOB & FAMILY LIEN", False),
        ("MECHANICS LIEN", False),
        ("FEDERAL TAX LIEN", False),
    ],
)
def test_classifier(text: str, dropped: bool) -> None:
    assert support_or_medical_lien(text) is dropped


@pytest.mark.xfail(
    strict=True,
    reason="needs the owner's lines for tyler_selfservice.py load_config (PR body); "
    "remove this mark once they are in",
)
def test_tyler_counties_drop_support_and_medical_liens() -> None:
    from equity.adapters.tyler_selfservice import load_config as tyler_config

    drops = expected_drops()
    through: dict[str, list[str]] = {}
    for path, raw in raw_configs():
        if raw["platform"] not in TYLER:
            continue
        cfg = tyler_config(path, str(raw["platform"]))
        left = sorted(c for c in drops.get(cfg.source_id, ()) if c in cfg.codes)
        if left:
            through[cfg.source_id] = left
        for code, text in raw_types(raw).items():
            if WAGE_WORDS.search(text):
                assert code in cfg.codes, (cfg.source_id, code)
    assert through == {}
