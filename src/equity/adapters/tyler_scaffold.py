"""Draft a Tyler Self-Service county config from the county's own site (an operator tool).

    uv run python -m equity.adapters.tyler_scaffold --state TX --county Ector --fips 48135 \\
        --url https://ectorcountytx-web.tylerhost.net/web/ [--search-id ID] [--read-terms] \\
        [--write]

Nothing here runs in a build. It reads, MIN_INTERVAL_S apart: robots.txt, the disclaimer page,
the disclaimer accept (a POST, as the adapter does), the main menu (POST homeActions), each
land-records action group, each search form it links, and the chosen form's document type list
(POST search/documentTypes/{id}?searchText=&maxValues=1000, the form's own autocomplete call).
It stops, writing nothing, on a robots.txt that disallows the search or names Claude crawlers,
on a CAPTCHA or bot challenge (never attempted), and on a disclaimer that names automated
access, robots, scraping, data mining or bulk download (TERMS_BAN): those need the owner.

Each document type is mapped, by its description, in this order:
 1. the lexicon: the same description in a reviewed Texas Tyler config (config/recorders/
    tx.*.yaml). A description mapped the same way everywhere is copied (or, for a tax lien
    whose creditor is found by the government's name, the most common mapping); one mapped two
    ways keeps its doc_type with other/other roles (the party direction differs by county).
    Configs in other states are drafts made from the lexicon and teach it nothing;
 2. RULES: a fixed table of description patterns (deeds, deeds of trust, releases, liens...),
    with the names the western and northern counties use (trust deeds, reconveyances,
    statutory warranty deeds, satisfactions of judgment, writs and levies...);
 3. otherwise OTHER with other/other roles.
Vital, family, medical and military records go to exclude_codes (data minimization). Outside
Texas, the Texas-only creditor names (texas_state) and every creditor/debtor direction not
found by a government's name (abstracts, judgments and their releases, hospital liens) are not
used, nor the lender/borrower roles of a release that names no mortgage or deed of trust (a bare
RELEASE or RELEASE OF LIEN: in Texas, the lien a deed of trust secures; elsewhere often a
mechanic's lien): those codes get other/other roles until rows are sampled in that state.

The draft carries the same TODO(Brandon) as every reviewed config: confirm every mapping.
--read-terms says the operator read the printed disclaimer in full; without it the terms
summary says it was not read and the config must not be committed.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import urllib.robotparser
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml

from equity.adapters.http import USER_AGENT
from equity.adapters.tyler_selfservice import (
    AJAX,
    JSON_ACCEPT,
    PLATFORM,
    RECORDERS_DIR,
    SessionTransport,
    check_challenge,
    config_paths,
    norm_desc,
)

MIN_INTERVAL_S = 2.5
FIRST_DAY = date(2016, 12, 11)  # owner decision 2026-12-11: load 10 years
TERMS_BAN = re.compile(
    r"automat|robot|scrap|data[- ]?min|bulk|mass download|crawl|spider|harvest", re.I
)
# Vital, family, medical and military records: dropped before anything is stored. The words
# are the ones tests/adapters/test_tyler_selfservice.py accepts for exclude_codes. Death alone
# is not one: a transfer on death deed or an affidavit of death and heirship is a land record.
EXCLUDE = re.compile(
    r"DIVORCE|MARRIAGE|DEATH CERT|CERT(IFICATE|\.)? OF DEATH|DEATH RECORD|^DEATH$|BIRTH|ADOPTION"
    r"|GUARDIAN|MEDICAL|HEALTH DIRECTIVE|MILITARY|DD ?214|VETERAN|DISCHARGE PAPERS"
    r"|DISCLOSURE OF DISCHARGE",
    re.I,
)
# Land-records action groups on the main menu (not marriage, brands, assumed names, licences).
_RECORDS_GROUP = re.compile(r"record|document|land|deed|official|real property", re.I)
_OTHER_GROUP = re.compile(r"marriage|brand|assumed|dba|vital|birth|licen[cs]e|plat", re.I)
_GROUP = re.compile(r'href="(/[^"]+/action/(ACTIONGROUP\w+))"[^>]*>(.*?)</a>', re.S)
_SEARCH_LINK = re.compile(r'/search/(\w*SEARCH\w+)"')
_DATE_FIELD = re.compile(r'name="field_(\w+)_DOT_StartDate"')
_TAG = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class Spec:
    doc_type: str
    grantors: str = "other"
    grantees: str = "other"
    ref: str | None = None
    creditor_side: str | None = None


OTHER = Spec("OTHER")


def _names(names: str, not_it: str) -> re.Pattern[str]:
    """A description that matches names and not not_it, anywhere in it."""
    return re.compile(rf"^(?!.*(?:{not_it})).*(?:{names})")


# The V0057 types, by the words that name the document and not its revocation, release,
# amendment, correction, termination or waiver, nor a lien, loan or deed that only carries it
# (tests/adapters/test_v0057_doc_types.py keeps every config to the same words). Shared with
# the Nebraska scaffolder; first in RULES, before AFFIDAVIT and DEED take them.
V0057_RULES: tuple[tuple[re.Pattern[str], Spec], ...] = (
    (_names(r"TRANSFER ON DEATH", r"REVOCATION|\bREV\.? OF\b|REVOKE"),
     Spec("TRANSFER_ON_DEATH_DEED", "grantor", "grantee")),
    (_names(r"BOND TO INDEMNIFY|BOND TO REL(EASE)? (ML|MECH|LIEN)|LIEN (SURETY|RELEASE) BOND",
            r"\bREL(EASE)? OF BOND"),
     Spec("LIEN_RELEASE_BOND")),
    (_names(r"(DESIGN\w*|DESIG|DECLARATION|NOTICE|AFFIDAVIT) (OF )?HOMESTEAD"
            r"|HOMESTEAD (DESIGN|AFFIDAVIT|DECLARATION)|HOMESTEAD/NON-HOMESTEAD",
            r"LIEN|DEED OF TRUST|D/T|TRUST DEED|RELEASE|^NON[- ]?HOMESTEAD"),
     Spec("HOMESTEAD_DECLARATION")),
    (_names(r"AFFIXATION|AFFIX\. AFFID|AFF CONVERSION REAL EST", r"\bREL(EASE)?\b|REVOC"),
     Spec("AFFIDAVIT_OF_AFFIXATION")),
    (_names(r"RESTRICT|COVENANT|CONVENANT",
            r"CORR|RELEASE|\bREL\b|AMEND|\bAMD\b|AMDMNT|PET TO ALTER|^DEED WITH|\bTERM|WAIV"
            r"|WAVIER|REPEAL|CANCEL|REVO|VARIANCE|NOT TO COMPETE"),
     Spec("RESTRICTIVE_COVENANT")),
)  # fmt: skip

# A notice of default or of a trustee's sale, amended, corrected or re-recorded; not a request
# or demand for one, nor its cancellation, release, withdrawal or termination
# (tests/adapters/test_notice_doc_types.py keeps every config to the same words).
_NOT_A_NOTICE = r"REQ|DEMAND|CANC\w*( OF)? NOTICE|RELEASE|\bRELS?\b|WITHDRAW|TERMINAT|RESCI"
NOTICE_RULES: tuple[tuple[re.Pattern[str], Spec], ...] = (
    (_names(r"NOTICE (OF )?DEFAULT", _NOT_A_NOTICE), Spec("NOTICE_OF_DEFAULT")),
    (_names(r"NOTICE (OF )?(SUBSTITUTE )?TRUSTEE'?S? SALE|NT TRUSTEE SALE"
            r"|NOTICE OF SALE BY SUBSTITUTE TRUSTEE", _NOT_A_NOTICE),
     Spec("NOTICE_OF_SALE")),
)  # fmt: skip

# Description patterns for types no reviewed config has seen, first match wins. Precision over
# recall: a pattern names the instrument it maps (a release OF A DEED OF TRUST, not a release of
# an easement or an option), and anything else stays OTHER. Roles and refs are the ones the
# reviewed Texas configs use for the same doc type.
_SECURITY = r"(DEED OF TRUST|MORTGAGE|LIEN|VENDOR'?S LIEN|(REAL ESTATE )?NOTE AND LIEN|LOAN)"
RULES: tuple[tuple[re.Pattern[str], Spec], ...] = V0057_RULES + NOTICE_RULES + tuple(
    (re.compile(p), s)
    for p, s in (
        (r"^PARTIAL RELEASE OF (NOTICE OF )?FED(ERAL)? TAX LIEN$",
         Spec("PARTIAL_RELEASE", "creditor", "debtor", None, "us_government")),
        (r"^(RELEASE|WITHDRAWAL) OF (NOTICE OF )?FED(ERAL)? TAX LIEN$",
         Spec("RELEASE", "creditor", "debtor", "releases", "us_government")),
        (r"^PARTIAL RELEASE OF " + _SECURITY + "$", Spec("PARTIAL_RELEASE", "lender", "borrower")),
        (r"^RELEASE OF STATE TAX LIEN$",
         Spec("RELEASE", "creditor", "debtor", "releases", "texas_state")),
        (r"^(RELEASE|REL)( OF)? (ABSTRACT (OF )?)?JUDG(E)?MENT( LIEN)?$",
         Spec("RELEASE", "creditor", "debtor", "releases")),
        (r"^(CERTIFICATE OF |FULL )?RELEASE( OF " + _SECURITY + ")?$",
         Spec("RELEASE", "lender", "borrower", "releases")),
        (r"^(ASSIGNMENT|ASGMT|TRANSFER)( OF)? (ABSTRACT (OF )?)?JUDG(E)?MENT$",
         Spec("ASSIGNMENT", "assignor", "assignee", "assigns")),
        (r"^ASSIGNMENT( OF " + _SECURITY + ")?$",
         Spec("ASSIGNMENT", "assignor", "assignee", "assigns")),
        (r"^SUBORDINATION( AGREEMENT| OF " + _SECURITY + ")?$",
         Spec("SUBORDINATION", "lender", "other", "subordinates")),
        (r"^((SUB(STITUTE)? )?TRUSTEE'?S?|TRUSTEE/SUBSTITUTE TRUSTEE) DEED$",
         Spec("DEED", "grantor", "grantee")),
        (r"^(APPOINTMENT OF )?(SUBSTITUTE|SUCCESSOR) TRUSTEE$|^APPOINTMENT OF TRUSTEE/SUBSTITUTE"
         r" TRUSTEE$", Spec("SUBSTITUTE_TRUSTEE", "lender", "trustee", "substitutes_trustee")),
        (r"^(MODIFICATION( AGREEMENT)?|AMENDMENT (OF|TO) (DEED OF TRUST|MORTGAGE))$"
         r"|^MODIFICATION( OF)? (A )?" + _SECURITY + "$",
         Spec("MODIFICATION", "borrower", "lender", "modifies")),
        (r"^EXTENSION( AGREEMENT|( OF)? " + _SECURITY + ")?$",
         Spec("EXTENSION", "borrower", "lender", "extends")),
        (r"^((SECOND|HOME EQUITY|TEXAS HOME EQUITY) )?DEED (OF )?TRUST"
         r"( AND SECURITY AGREEMENT|/FS/LIEN)?$|^D/T$",
         Spec("DEED_OF_TRUST", "borrower", "lender")),
        (r"^((SECOND|OPEN END) )?MORTGAGE$", Spec("MORTGAGE", "borrower", "lender")),
        (r"^(STATE OF TEXAS )?ABSTRACT (OF )?JUDG(E)?MENT\b",
         Spec("ABSTRACT_OF_JUDGMENT", "creditor", "debtor")),
        (r"^(NOTICE OF )?FED(ERAL)? TAX LIEN$",
         Spec("TAX_LIEN_FEDERAL", "creditor", "debtor", None, "us_government")),
        (r"^STATE TAX LIEN$", Spec("TAX_LIEN_STATE", "creditor", "debtor", None, "texas_state")),
        (r"^(MECHANIC'?S?|MATERIALM[AE]N'?S?|CONSTRUCTION) LIEN( AFFIDAVIT| CLAIM)?$",
         Spec("MECHANICS_LIEN")),
        (r"^(NOTICE OF )?(LIS PENDENS|PENDENCY( OF ACTION)?)$", Spec("LIS_PENDENS")),
        (r"^NOTICE OF ((SUBSTITUTE )?TRUSTEE'?S? |FORECLOSURE )?SALE$", Spec("NOTICE_OF_SALE")),
        (r"^NOTICE OF DEFAULT$", Spec("NOTICE_OF_DEFAULT")),
        (r"^(EASEMENT|RIGHT OF WAY)( AGREEMENT| DEED)?$", Spec("EASEMENT")),
        (r"^((DURABLE|GENERAL|LIMITED|SPECIAL) )?POWER OF ATTORNEY$", Spec("POWER_OF_ATTORNEY")),
        (r"^AFFIDAVIT\b", Spec("AFFIDAVIT")),
        (r"^((OIL|OIL AND GAS|MEMORANDUM OF) )?LEASE$", Spec("LEASE")),
        (r"^((SPECIAL |GENERAL |G )?WARR(ANTY)?|QUIT ?CLAIM|GIFT|CORRECTION( WARRANTY)?"
         r"|SHERIFF'?S?|MARSHAL'?S?|CONSTABLE'?S?|EXECUTO?R'?S?|EXECUTRS|ADMINISTRATO?R'?S?"
         r"|ADMINISTRS|ADMINISTRATION|TAX|SHERIFF TAX SALE|GRANT|EXCHANGE)? ?DEED"
         r"( (WITH |W/ ?)?(VENDOR'?S LIEN|VL))?$", Spec("DEED", "grantor", "grantee")),
        (r"^(CERTIFIED COPY OF )?(JUDGMENT|COURT ORDER|ORDER|DECREE)(, CERTIFIED COPY)?$",
         Spec("COURT_ORDER")),
    )
) + tuple(
    # The names the western and northern counties use (AZ, CO, ID, MI, NY, WA lists read
    # 2026-12-16). The same precision: a release names what it releases, a deed what kind of
    # deed it is; corrections, amendments of deeds, re-recordings, requests, revocations and
    # catch-all groups ("RECONVEYANCES, RELEASES & SATISFACTIONS") stay OTHER.
    (re.compile(p), s)
    for p, s in (
        # Federal tax liens: the creditor is the side naming the United States.
        (r"^FED(ERAL)? TAX (LIEN )?PART(IAL|\.)? REL(EASE|\.)?$",
         Spec("PARTIAL_RELEASE", "creditor", "debtor", None, "us_government")),
        (r"^FED(ERAL)? TAX (LIEN )?(REL\.?|RELEASE|WITHDRAWAL)$|^RELEASE, FEDERAL TAX$"
         r"|^WITHDRAW(AL)?( NOTICE)?( OF)? (FEDERAL TAX|IRS) LIEN$",
         Spec("RELEASE", "creditor", "debtor", "releases", "us_government")),
        (r"^(IRS )?FED(ERAL)? ?TAX (LIEN|LEIN)S?$|^LIEN, FEDERAL TAX$",
         Spec("TAX_LIEN_FEDERAL", "creditor", "debtor", None, "us_government")),
        # State tax liens (no creditor name outside Texas: neutral there).
        (r"^STATE TAX (LIEN )?PART(IAL|\.)? REL(EASE|\.)?$",
         Spec("PARTIAL_RELEASE", "creditor", "debtor", None, "texas_state")),
        (r"^STATE TAX (LIEN )?REL(EASE|\.)?$|^RELEASE, STATE TAX$",
         Spec("RELEASE", "creditor", "debtor", "releases", "texas_state")),
        (r"^LIEN, STATE TAX$|^STATE TAX LIENS$",
         Spec("TAX_LIEN_STATE", "creditor", "debtor", None, "texas_state")),
        # Other liens a state or local government records: unemployment contributions,
        # support enforcement, utilities and local improvement assessments.
        (r"^PARTIAL (RELEASE|SATISFACTION)( OF)?( LIEN -)? (SUPPORT ENFORCEMENT|MICHIGAN "
         r"UNEMPLOY\w*|EMPLOYMENT SECURITY)( LIEN)?$",
         Spec("PARTIAL_RELEASE")),
        (r"^(RELEASE|DISCHARGE)( OF)? (STATE|SUPPORT ENFORCEMENT|MICHIGAN UNEMPLOY\w*"
         r"|EMPLOYMENT SECURITY|CITY|COUNTY) LIEN$",
         Spec("RELEASE")),
        (r"^(STATE|SUPPORT ENFORCEMENT|CHILD SUPPORT( TRANSITION STATE)?|MICHIGAN UNEMPLOY\w*"
         r"|EMPLOYMENT SECURITY|CITY|COUNTY|WATER|SEWER WATER|LID ASSESSMENT"
         r"|NOTICE OF ASSESSMENT) LIEN$",
         Spec("STATUTORY_LIEN")),
        (r"^HOMEOWNERS LIEN$", Spec("HOA_LIEN")),
        # Mechanic's liens and lis pendens.
        (r"^NOTICE OF CLAIM OF LIEN MECHANICS$", Spec("MECHANICS_LIEN")),
        (r"^MECHANIC PARTIAL LIEN RELEASE$|^PARTIAL RELEASE OF LIS PENDENS$",
         Spec("PARTIAL_RELEASE")),
        (r"^MECH(ANIC'?S?)? LIEN REL(EASE|\.)?$|^LIS PENDENS REL(EASE|\.)?$"
         r"|^(RELEASE & )?SATISFACTION OF LIS PENDENS$",
         Spec("RELEASE")),
        (r"^NOTICE LIS PENDENS$", Spec("LIS_PENDENS")),
        # Judgments: their satisfactions, partial releases and assignments; a transcript of
        # judgment is the clerk's abstract under another name.
        (r"^(SATISFACTION|ACKNOWLEDGMENT OF SATISFACT(ION)?)( OF)? (ABSTRACT (OF )?)?JUDG(E)?MENT$"
         r"|^JUDG(E)?MENT,? (REL\.?|RELEASE|SATISFACTION( OF)?)$|^DISCHARGE OF JUDG(E)?MENT"
         r"( LIEN)?$",
         Spec("RELEASE", "creditor", "debtor", "releases")),
        (r"^JUDG(E)?MENT,? (PART\.? REL\.?|PARTIAL RELEASE( OF)?)$"
         r"|^PARTIAL (RELEASE|SATISFACTION)( OF)? (LIEN )?JUDG(E)?MENT$",
         Spec("PARTIAL_RELEASE", "creditor", "debtor")),
        (r"^JUDG(E)?MENT ASSIGN(MENT|\.)?$", Spec("ASSIGNMENT", "assignor", "assignee", "assigns")),
        (r"^JUDG(E)?MENT, ABSTRACT OF$|^TRANSCRIPT OF JUDG(E)?MENT$",
         Spec("ABSTRACT_OF_JUDGMENT", "creditor", "debtor")),
        (r"^(JUDGEMENT|JUDGMENTS|FOREIGN JUDG(E)?MENT|SUMMARY JUDG(E)?MENT)$", Spec("COURT_ORDER")),
        # Writs and levies on a judgment.
        (r"^(WRIT OF EXECUTION|LEVY/WRIT OF EXECUTION|NOTICE OF LEVY(/WRIT OF EXECUTION)?"
         r"|SHERIFF'?S LEVY|CERTIFICATE OF LEVY|JUDGMENT EXECUTION)$",
         Spec("EXECUTION")),
        # Reconveyances and releases of deeds of trust and mortgages (the lender's side is
        # the grantor), whole or partial.
        (r"^PARTIAL (DEED OF )?RECONVEYANCE$|^DEED OF PARTIAL RELEASE AND RECONVEYANCE$"
         r"|^SUB(STITUTION)?( OF)? TRUSTEE ?(/|&|AND) ?PARTIAL RECONVEYANCE$"
         r"|^(DEED OF TR(UST)?|(REAL ESTATE )?MORTGAGE) PART(IAL|\.)? REL(EASE|\.)?$"
         r"|^PARTIAL (REL(EASE)?|SATISFACTION)( OF)? (REAL ESTATE )?(MORTGAGE|DEED OF TRUST)$"
         r"|^RELEASE OF MORTGAGE - PARTIAL$",
         Spec("PARTIAL_RELEASE", "lender", "borrower")),
        (r"^(FULL |TRUSTEE'?S? )?RECONVEYANCE( WITHOUT SATISFACTION)?$"
         r"|^DEED OF (RELEASE AND )?RECONVEYANCE$"
         r"|^SUB(STITUTION)?( OF)? TRUSTEE ?(/|&|AND) ?(FULL )?RECONVEYANCE$"
         r"|^SUBSTITUTION/APPOINTMENT OF TRUSTEE ?& ?DEED OF RECONVEYANCE$"
         r"|^(DEED OF TR(UST)?|(REAL ESTATE )?MORTGAGE|MTG) (REL\.?|RELEASE|DISCHARGE"
         r"|SATISFACTION)$|^(RELEASE|DISCHARGE|SATISFACTION)( OF)? (REAL ESTATE )?(MORTGAGE"
         r"|DEED OF TRUST)( WITHOUT SATISFACTION)?$|^MORTGAGE, SATISFACTION OF$",
         Spec("RELEASE", "lender", "borrower", "releases")),
        (r"^(ASSIGN(MENT)?( OF)? (MTG|(REAL ESTATE )?MORTGAGE|TRUST DEED( AND NOTE)?)"
         r"|MORTGAGE ASSIGNMENT)$",
         Spec("ASSIGNMENT", "assignor", "assignee", "assigns")),
        (r"^ASSIGNMENT( OF)? (LEASES (&|AND) RENTS|RENTS?( (&|AND) LEASES)?)$",
         Spec("ASSIGNMENT_OF_RENTS", "borrower", "lender")),
        (r"^(RESIGNATION AND )?APPOINTMENT( OF)? (SUCCESSOR )?TRUSTEE$"
         r"|^SUBSTITUTIONS & APPOINTMENTS OF SUCCESSOR TRUSTEE$",
         Spec("SUBSTITUTE_TRUSTEE", "lender", "trustee", "substitutes_trustee")),
        (r"^(MODIFY|AMEND(ED|MENT)?) (DEED OF TRUST|MORTGAGE)$|^DEED OF TR(UST)? MODIFICATION$",
         Spec("MODIFICATION", "borrower", "lender", "modifies")),
        (r"^(MTG|MORTGAGE) SUBORD(INATION)?$",
         Spec("SUBORDINATION", "lender", "other", "subordinates")),
        (r"^((2ND|3RD|SECOND|THIRD|HOME EQUITY LINE|LINE OF CREDIT) )?(DEEDS? OF TRUST"
         r"|TRUST DEED)( AND FIXTURE FILING| - COUNTY| ASSIGNMENT RENT)?$"
         r"|^DEED OF TR(UST)?/SECURITY AGREE(MENT)?(/ASSIGNMENT OF RENTS & LEASES)?$",
         Spec("DEED_OF_TRUST", "borrower", "lender")),
        (r"^((2ND|3RD|SECOND|THIRD|SUBORDINATE) )?MORTGAGE( AGREEMENT| DEED|/FIXTURE)?$"
         r"|^MORTGAGE, REAL ESTATE$",
         Spec("MORTGAGE", "borrower", "lender")),
        # Seller-financed sales: a real estate (land) contract, or a notice of one.
        (r"^(REAL ESTATE|LAND|INSTALLMENT LAND) CONTRACT$|^NOTICE OF REAL ESTATE CONTRACT$",
         Spec("LAND_CONTRACT", "grantor", "grantee")),
        # Arizona's beneficiary deed is its transfer on death deed (a revocation is not one).
        (r"^BENEFICIARY DEED$", Spec("TRANSFER_ON_DEATH_DEED", "grantor", "grantee")),
        (r"^((STATUTORY|PARTIAL|PARTIAL STATUTORY) )?WARRANTY( FULFILLMENT)? DEED( NO CHARGE)?$"
         r"|^(PARTIAL )?FULFILLMENT DEED$|^BARGAIN (AND )?SALE DEED$"
         r"|^DEED, (BARGAIN AND SALE|WARRANTY|SPECIAL WARRANTY|CORPORATION WARRANTY|QUIT-?CLAIM"
         r"|GRANT|GIFT|PERSONAL REPRESENTATIVE|TRUSTEE'?S|TAX|REDEMPTION|TRUST TRANSFER|COUNTY"
         r"|RESERVING LIFE ESTATE|EXCHANGE \(PARTITION DEED\))$"
         r"|^(PERSONAL REP(RESENTATIVE)?'?S?|TREASURER'?S?|REDEMPTION|JOINT TENANCY"
         r"|CONSERVATOR'?S?|CONFIRMATION|CORRECTIVE|COUNTY|TRUSTEE SALE|SHERIFF'?S?/MARSHALL?'?S?)"
         r" DEED$|^DEED (CORRECTION|INTO TRUST|IN LIEU (OF )?FORECLOSURE)$"
         r"|^DEED (OF )?DISTRIBUTION( PERSONAL REPRESENTATIVE| TRUSTEE| HEIR AT LAW)?$"
         r"|^WARRANTY(, |/)QUIT ?CLAIM(, CORPORATION)? DEEDS$",
         Spec("DEED", "grantor", "grantee")),
        # Notices a trustee records, under shorter names.
        (r"^NOTICE/DEFAULT$", Spec("NOTICE_OF_DEFAULT")),
        (r"^NTC\.? OF TRUSTEE'?S? SALE$", Spec("NOTICE_OF_SALE")),
        # Michigan's short names (Wexford): a discharge of mortgage, a mortgage modification or
        # extension agreement, a deed by kind, a land contract or its memorandum, a fixture
        # filing, a discharge of lis pendens, and a recorded judgment lien (MCL 600.2803;
        # which ones count as judgment filings stays the owner's call).
        (r"^DIS(CHARGE)? (OF )?(MTG|MORTGAGE)$", Spec("RELEASE", "lender", "borrower", "releases")),
        (r"^AMEND MTG$|^MTG MOD AGR$", Spec("MODIFICATION", "borrower", "lender", "modifies")),
        (r"^MTG EX AGRE?$", Spec("EXTENSION", "borrower", "lender", "extends")),
        (r"^(WARRANTY|EXECUTOR|PER REP|SHERIFF) D$", Spec("DEED", "grantor", "grantee")),
        (r"^LAND CONTRA$|^MEM LAND CO$", Spec("LAND_CONTRACT", "grantor", "grantee")),
        (r"^FIX(TURE)? FILING$", Spec("FIXTURE_FILING")),
        (r"^DIS LIS PEN$", Spec("RELEASE")),
        (r"^(NOTICE OF )?(JUDGE|JUDGMENT) LIEN$", Spec("JUDGMENT_LIEN")),
    )
)  # fmt: skip


@dataclass(frozen=True)
class Lexicon:
    """Descriptions in the reviewed configs: the one mapping each has, or several."""

    mapped: Mapping[str, Spec]
    conflicting: Mapping[str, Spec]  # doc_type only: the roles differ by county
    excluded: frozenset[str]


def spec_of(v: Mapping[str, Any]) -> Spec:
    return Spec(
        str(v["doc_type"]),
        str(v["grantors"]),
        str(v["grantees"]),
        None if v.get("ref") is None else str(v["ref"]),
        None if v.get("creditor_side") is None else str(v["creditor_side"]),
    )


def build_lexicon(configs: Iterable[Mapping[str, Any]]) -> Lexicon:
    seen: dict[str, Counter[Spec]] = defaultdict(Counter)
    excluded: set[str] = set()
    for d in configs:
        for v in (d.get("codes") or {}).values():
            seen[norm_desc(str(v["desc"]))][spec_of(v)] += 1
        excluded.update(norm_desc(str(v)) for v in (d.get("exclude_codes") or {}).values())
    mapped: dict[str, Spec] = {}
    conflicting: dict[str, Spec] = {}
    for desc, specs in seen.items():
        top = specs.most_common(1)[0][0]
        sides = {(s.doc_type, s.ref, s.creditor_side) for s in specs}
        if len(specs) == 1 or (len(sides) == 1 and top.creditor_side is not None):
            # One mapping, or one that differs only in the fallback roles of a code whose
            # creditor is found by the government's name: the most common one.
            mapped[desc] = top
        else:
            conflicting[desc] = Spec(top.doc_type)
    return Lexicon(mapped, conflicting, frozenset(excluded))


def load_lexicon(directory: Path = RECORDERS_DIR) -> Lexicon:
    """The reviewed Texas configs. Elsewhere the configs are drafts made from this lexicon,
    their roles neutralized where Texas is not evidence, so they would only add conflicts."""
    return build_lexicon(
        yaml.safe_load(p.read_text(encoding="utf-8"))
        for p in config_paths(directory)
        if p.name.startswith("tx.")
    )


def for_state(spec: Spec, state: str) -> tuple[Spec, bool]:
    """The spec as it may be used in `state`, and whether it had to be neutralized."""
    if state == "TX":
        return spec, False
    # A creditor/debtor direction is evidence only where it was sampled (Texas), unless the
    # creditor is found by a government's name in any state (us_government).
    by_position = spec.creditor_side is None and "creditor" in (spec.grantors, spec.grantees)
    texas_only = (
        spec.creditor_side == "texas_state"
        or spec.doc_type == "ABSTRACT_OF_JUDGMENT"
        or by_position
    )
    if not texas_only:
        return spec, False
    return Spec(spec.doc_type, "other", "other", spec.ref), True


# A release that names the security it releases; outside Texas only these keep lender/borrower.
_NAMES_SECURITY = re.compile(r"MORTGAGE|\bMTGE?\b|DEED OF TR|TRUST DEED|\bD/?T\b|\bDOT\b|RECONVEY")
_RELEASES = ("RELEASE", "PARTIAL_RELEASE")


@dataclass(frozen=True)
class Mapped:
    code: str
    desc: str
    spec: Spec | None  # None: excluded
    how: str  # lexicon, lexicon_conflict, rule, default, excluded (+ "_neutral" outside TX)


def map_type(
    code: str, desc: str, state: str, lex: Lexicon, *, named_releases_only: bool = True
) -> Mapped:
    """named_releases_only: outside Texas, a release that names no mortgage or deed of trust
    gets other/other roles (the Nebraska scaffolder, whose configs keep the Texas roles for a
    bare RELEASE, passes False)."""
    key = norm_desc(desc)
    if key in lex.excluded or EXCLUDE.search(key):
        return Mapped(code, desc, None, "excluded")
    if key in lex.mapped:
        spec, how = lex.mapped[key], "lexicon"
    elif key in lex.conflicting:
        spec, how = lex.conflicting[key], "lexicon_conflict"
    else:
        spec, how = next(((s, "rule") for rx, s in RULES if rx.search(key)), (OTHER, "default"))
    spec, neutral = for_state(spec, state)
    if (
        named_releases_only
        and state != "TX"
        and spec.doc_type in _RELEASES
        and spec.grantors == "lender"
        and not _NAMES_SECURITY.search(key)
    ):
        spec, neutral = Spec(spec.doc_type, "other", "other", spec.ref), True
    return Mapped(code, desc, spec, how + ("_neutral" if neutral else ""))


def map_types(types: Sequence[Mapping[str, str]], state: str, lex: Lexicon) -> list[Mapped]:
    """The site's list ({name: code, value: description}); one description maps one way."""
    out = [map_type(str(t["name"]), str(t["value"]), state, lex) for t in types]
    return sorted(out, key=lambda m: m.code)


# --- discovery ---------------------------------------------------------------------------


class Refused(RuntimeError):
    """The county cannot be scaffolded: robots, a CAPTCHA, terms, or no records search."""


def text_of(page: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", page)).replace("\xa0", " ").split())


def disclaimer_text(page: str) -> str:
    """The disclaimer's own words, from 'Disclaimer Content' to the accept button."""
    t = text_of(re.sub(r"<script\b.*?</script>", " ", page, flags=re.S | re.I))
    start = t.find("Disclaimer Content")
    t = t[start + len("Disclaimer Content") :] if start >= 0 else t
    end = t.find("I Accept")
    return (t[:end] if end >= 0 else t).strip()


@dataclass(frozen=True)
class Form:
    search_id: str
    heading: str
    date_fields: tuple[str, ...]
    types: tuple[Mapping[str, str], ...] = ()


@dataclass
class Discovery:
    base_url: str
    robots_status: int
    disclaimer: str
    title: str
    forms: list[Form] = field(default_factory=list)

    def choose(self, search_id: str | None) -> Form:
        usable = [f for f in self.forms if f.types and f.date_fields]
        if search_id is not None:
            usable = [f for f in usable if f.search_id == search_id]
        if not usable:
            raise Refused(f"{self.base_url}: no records search with a date field and types")
        # The broadest search: the one listing the most document types (first on ties).
        return max(usable, key=lambda f: len(f.types))


Fetch = Callable[[str, bytes | None, Mapping[str, str]], tuple[int, str]]


def session_fetch(interval_s: float = MIN_INTERVAL_S) -> Fetch:
    session = SessionTransport()
    last = [0.0]

    def fetch(url: str, body: bytes | None, headers: Mapping[str, str]) -> tuple[int, str]:
        wait = last[0] + interval_s - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        hdrs = {"User-Agent": USER_AGENT, **headers}
        if body is None:
            status, content, _ = session.get(url, hdrs, 60.0)
        else:
            status, content, _ = session.post(url, hdrs, body, 60.0)
        last[0] = time.monotonic()
        return status, content.decode("utf-8", errors="replace")

    return fetch


def base_of(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise Refused(f"{url}: not https")
    first = next((p for p in parts.path.split("/") if p), "web")
    return f"https://{parts.netloc}/{first}/"


def discover(url: str, fetch: Fetch) -> Discovery:
    base = base_of(url)
    origin = base.split("/", 3)[:3]
    robots_status, robots = fetch("/".join(origin) + "/robots.txt", None, {})
    if robots_status == 200:
        if re.search(r"claude|anthropic", robots, re.I):
            raise Refused(f"{base}: robots.txt names Claude crawlers")
        rp = urllib.robotparser.RobotFileParser()
        rp.parse(robots.lstrip("\ufeff").splitlines())  # a byte-order mark hides the first group
        if not rp.can_fetch(USER_AGENT, base + "search/"):
            raise Refused(f"{base}: robots.txt disallows the search")
    status, page = fetch(base + "user/disclaimer", None, {})
    if status != 200:
        raise Refused(f"{base}user/disclaimer: HTTP {status}")
    check_challenge(page, base + "user/disclaimer")
    words = disclaimer_text(page)
    banned = TERMS_BAN.search(words)
    if banned:
        raise Refused(f"{base}: the disclaimer names {banned.group(0)!r}")
    title_m = re.search(r"<title>(.*?)</title>", page, re.S)
    title = text_of(title_m.group(1)) if title_m else ""
    _, accepted = fetch(base + "user/disclaimer", b"", JSON_ACCEPT)
    if accepted.strip() != "true":
        raise Refused(f"{base}: disclaimer accept returned {accepted[:60]!r}")
    _, menu = fetch(base + "homeActions", b"", {"X-Requested-With": "XMLHttpRequest"})
    found = Discovery(base, robots_status, words, title)
    search_ids: list[str] = []
    for path, _gid, label in _GROUP.findall(menu):
        words_label = text_of(label)
        land = re.search(r"official|land|real", words_label, re.I)
        other = _OTHER_GROUP.search(words_label) and not land
        if not _RECORDS_GROUP.search(words_label) or other:
            continue
        _, group = fetch("/".join(origin) + path, None, {})
        check_challenge(group, path)
        search_ids += [s for s in _SEARCH_LINK.findall(group) if s not in search_ids]
    # A site with one search may link it from the menu itself, with no group (Lancaster PA):
    # such a search is kept unless its heading names another kind of record (below).
    direct = [s for s in _SEARCH_LINK.findall(menu) if s not in search_ids]
    for sid in search_ids + direct:
        _, form = fetch(base + "search/" + sid, None, {})
        check_challenge(form, base + "search/" + sid)
        dates = tuple(sorted(set(_DATE_FIELD.findall(form))))
        heading = re.search(r"<h1[^>]*>(.*?)</h1>", form, re.S)
        if sid in direct and heading and _OTHER_GROUP.search(text_of(heading.group(1))):
            continue
        types: tuple[Mapping[str, str], ...] = ()
        if dates and f"documentTypes/{sid}" in form:
            types = _document_types(fetch, base, sid)
        found.forms.append(Form(sid, text_of(heading.group(1)) if heading else "", dates, types))
    return found


def _document_types(fetch: Fetch, base: str, sid: str) -> tuple[Mapping[str, str], ...]:
    """The form's document type list. The site now and then answers the autocomplete call
    with an HTML page instead of JSON (seen 2026-12-15 on two counties that answered JSON a
    minute earlier): open the form again and ask once more."""
    url = base + f"search/documentTypes/{sid}?searchText=&maxValues=1000"
    for attempt in (0, 1):
        if attempt:
            fetch(base + "search/" + sid, None, {})
        _, listing = fetch(url, b"", AJAX)
        try:
            types = json.loads(listing)
        except ValueError:
            continue
        if isinstance(types, list):
            return tuple(types)
    return ()


# --- rendering ---------------------------------------------------------------------------


def slug(county: str) -> str:
    name = re.sub(r"\s+(county|parish|borough)$", "", county.strip(), flags=re.I)
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def q(value: str) -> str:
    """A YAML double-quoted scalar (JSON strings are valid YAML)."""
    return json.dumps(value, ensure_ascii=False)


def first_sentences(words: str, n: int = 2, limit: int = 420) -> str:
    parts = re.split(r"(?<=[.!?])\s+", words)
    out = " ".join(parts[:n])
    return out if len(out) <= limit else out[: limit - 3].rstrip() + "..."


_DIRECTION_TX = (
    "#  - party direction was not sampled in this county: lien codes use the direction",
    "#    the reviewed Texas configs found (abstracts: grantor = creditor);",
)
_DIRECTION_ELSEWHERE = (
    "#  - party direction was not sampled in this county: a creditor side is found only",
    "#    by the United States' name; deeds, deeds of trust and releases that name one",
    "#    use Tyler's grantor/grantee order as Texas showed it; other liens, judgments,",
    "#    abstracts and bare releases are other/other;",
)


def render(
    found: Discovery,
    form: Form,
    mapped: Sequence[Mapped],
    *,
    state: str,
    county: str,
    fips: str,
    checked_on: date,
    terms_read: bool,
) -> str:
    sid = f"{state.lower()}.{slug(county)}.recorder_index"
    office = form.heading or f"{county} County Clerk"
    counts = Counter(m.how for m in mapped)
    lines = [
        f"# {county}, {state}: {office} official records index on Tyler Technologies",
        f"# Self-Service ({found.base_url}). Read by the generic adapter",
        "# src/equity/adapters/tyler_selfservice.py (platform: tyler_selfservice); see",
        "# tx.burnet.recorder_index.yaml for how a day is read.",
        "#",
        f"# Drafted by equity.adapters.tyler_scaffold on {checked_on.isoformat()} from the",
        f"# site's own lists: search {form.search_id} (of {len(found.forms)} search form(s)",
        f"# linked from the records menu) and its {len(mapped)} document types",
        f"# (POST search/documentTypes/{form.search_id}).",
        "# How each type was mapped: "
        + ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
        + " (lexicon = same description in a reviewed Tyler config; rule = a description",
        "# pattern in tyler_scaffold.RULES; default = OTHER; _neutral = other/other roles outside",
        "# Texas).",
        "#",
        "# TODO(Brandon): confirm every mapping. In particular:",
        *(_DIRECTION_TX if state == "TX" else _DIRECTION_ELSEWHERE),
        "#  - exclude_codes: vital, family, guardianship, medical and military records are dropped",
        "#    before anything is stored (data minimization).",
    ]
    if state != "TX":
        lines += [
            f"#  - {state}: which recorded documents are judgment liens under {state} law is not",
            "#    settled here; no judgment_filings.yaml entry until it is.",
        ]
    summary = (
        f"{office} disclaimer ({'read in full' if terms_read else 'NOT READ'} "
        f"{checked_on.isoformat()}): {q(first_sentences(found.disclaimer))[1:-1]!s}; no clause on"
        " automated access, robots, scraping, data mining or bulk download. Index search is free"
        " and works without logging in; no CAPTCHA on the disclaimer, menu or search form. "
        + (
            "robots.txt is 404 (RFC 9309: no restrictions)."
            if found.robots_status == 404
            else f"robots.txt (HTTP {found.robots_status}) allows the search paths."
        )
        + " Requests are spaced min_interval_s apart (config/sources.yaml)."
    )
    lines += [
        f"platform: {PLATFORM}",
        f"source_id: {sid}",
        f"name: {q(office + ' official public records index (Tyler Self-Service)')}",
        f"state: {state}",
        f"county_name: {county}",
        f"fips: {q(fips)}",
        f"base_url: {found.base_url}",
        f"search_id: {form.search_id}",
        f"date_field: {form.date_fields[0]}",
        f"first_day: {FIRST_DAY.isoformat()}  # Owner decision 2026-12-11: load 10 years",
        "# A day is loaded once it is this many days old (names and related documents are indexed",
        "# after recording; a built day is not re-read).",
        "index_lag_days: 14",
        "terms:",
        f"  url: {found.base_url}user/disclaimer",
        f"  summary: {q(summary)}",
        f"  checked_on: {checked_on.isoformat()}",
        f"  robots_checked_on: {checked_on.isoformat()}",
        "  cost_model: free",
        '  owner_decision: "2026-12-11: owner allowed search-form postbacks and disclaimer'
        ' click-throughs (no login, no CAPTCHA)"',
        "codes:",
    ]
    for m in mapped:
        if m.spec is None:
            continue
        s = m.spec
        extra = (f", ref: {s.ref}" if s.ref else "") + (
            f", creditor_side: {s.creditor_side}" if s.creditor_side else ""
        )
        lines.append(
            f"  {q(m.code)}: {{desc: {q(m.desc)}, doc_type: {s.doc_type},"
            f" grantors: {s.grantors}, grantees: {s.grantees}{extra}}}"
        )
    excluded = [m for m in mapped if m.spec is None]
    if excluded:
        lines.append("exclude_codes:")
        lines += [f"  {q(m.code)}: {q(m.desc)}" for m in excluded]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--state", required=True)
    ap.add_argument("--county", required=True, help="county name without 'County'")
    ap.add_argument("--fips", required=True)
    ap.add_argument("--url", required=True, help="any URL on the county's Tyler site")
    ap.add_argument("--search-id", help="pick this search form (default: the broadest)")
    ap.add_argument("--read-terms", action="store_true", help="the disclaimer was read in full")
    ap.add_argument("--write", action="store_true", help="write config/recorders/<sid>.yaml")
    args = ap.parse_args(argv)
    state = args.state.upper()
    try:
        found = discover(args.url, session_fetch())
        form = found.choose(args.search_id)
    except Refused as err:
        print(f"refused: {err}", file=sys.stderr)
        return 2
    print(f"disclaimer: {found.disclaimer}\n", file=sys.stderr)
    mapped = map_types(form.types, state, load_lexicon())
    text = render(
        found, form, mapped, state=state, county=args.county, fips=args.fips,
        checked_on=datetime.now(UTC).date(), terms_read=args.read_terms,
    )  # fmt: skip
    yaml.safe_load(text)  # the draft must parse
    sid = f"{state.lower()}.{slug(args.county)}.recorder_index"
    if args.write:
        if not args.read_terms:
            print("refused: --write needs --read-terms (read the disclaimer)", file=sys.stderr)
            return 2
        path = RECORDERS_DIR / f"{sid}.yaml"
        if path.exists():
            print(f"refused: {path} exists", file=sys.stderr)
            return 2
        path.write_text(text, encoding="utf-8")
        print(path)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
