"""Draft Nebraska Deeds Online county configs from the site's own lists (an operator tool).

    uv run python -m equity.adapters.nebraska_deeds_scaffold [--county Hall ...] \\
        [--types DIR] [--write]

Nothing here runs in a build. It reads robots.txt, the site's county list and, for each county,
the instrument-type drop-down of the advanced search (NebraskaDeedsOnline.type_list), requests
spaced MIN_INTERVAL_S apart. --types DIR keeps each county's list as DIR/<county number>.json
and reads it from there next time, so a re-render costs two requests. It stops, writing
nothing, on a robots.txt that disallows the search or names Claude crawlers, and on a CAPTCHA
or bot challenge (never attempted).

Each type is mapped by its name, first match wins:
 1. VITAL: vital, family, medical and military records go to exclude_codes (data
    minimization), except a deed or trust deed recorded with a death certificate attached
    (WARRANTY DEED & DEATH CERT): that is a deed;
 2. tyler_scaffold.V0057_RULES and NOTICE_RULES, shared with Texas: transfer on death deeds,
    lien release bonds, homestead declarations, affixation affidavits, restrictive covenants,
    and notices of default or sale (amended or re-recorded; not a request for one);
 3. RULES: Nebraska's own names (DEED RECONVEYANCE, CONST LIEN, STATE TAX LIEN TERM, ...),
    precision over recall: a name that does not say what it is stays OTHER;
 4. tyler_scaffold.map_type for NE: a name the reviewed Tyler configs map one way, then the
    Tyler description rules, else OTHER with other/other roles.
The drop-down leaves out some codes that date searches return (HIDDEN: death certificates);
every draft excludes them.
Refs are dropped: this index never cites the instrument a release acts on.

Party direction was checked on 103 Hall County rows (2026-12-15): trust deeds and mortgages
name the lender as grantee; reconveyances, mortgage releases and assignments name the lender
as grantor; the state tax lien notice names the State as grantor. Tax lien codes find the
creditor by the government's name (creditor_side); construction liens, judgments and lis
pendens keep other/other until their rows are sampled.

The drafts carry the same TODO(Brandon) as every reviewed config: confirm every mapping.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.robotparser
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import yaml

from equity.adapters import tyler_scaffold
from equity.adapters.fl.citrus_civil import CookieTransport
from equity.adapters.http import USER_AGENT, PoliteClient
from equity.adapters.nebraska_deeds_online import (
    BASE_URL,
    CREDITOR_NAMES,
    PLATFORM,
    NebraskaConfig,
    NebraskaDeedsOnline,
    site_counties,
)
from equity.adapters.recorder_platform import ChallengeError
from equity.adapters.tyler_scaffold import Lexicon, Spec, load_lexicon, q, slug
from equity.adapters.tyler_selfservice import RECORDERS_DIR, norm_desc
from equity.geo import county_by_name

MIN_INTERVAL_S = 3.0
FIRST_DAY = date(2016, 12, 11)  # owner decision 2026-12-11: load 10 years
INDEX_LAG_DAYS = 14
SPAN_DAYS = 7
SKIP_NAMES = ("PUBLIC", "THE PUBLIC")

# Vital, family, medical and military records. The words are the ones
# tests/adapters/test_nebraska_deeds_online.py accepts for exclude_codes.
VITAL = re.compile(
    r"DEATH CERT|CERTIFICATE (OF )?- ?DEATH|CERTIFICATE OF DEATH|CERT(IFICATE)? \(DEATH"
    r"|BIRTH|MARRIAGE|DIVORCE|\bADOPTION\b(?!.*\b(COV|REST|PLAT|ORD|RES))|GUARDIAN"
    r"|\bCONSERV(ATORS?|ATORSHIP)?\b|MEDICAL|MILITARY|DD ?214"
)
# A deed is a land record even when a guardian or conservator signs it or a death certificate
# is attached (WARRANTY DEED & DEATH CERT): the name says DEED or TRUST DEED before any death
# certificate. A death certificate recorded as the deed (DEATH CERTIFICATE DEED) is not one,
# and a conservation easement (EASEMENT CONSERV) is no conservatorship.
_A_DEED = re.compile(r"^(?:(?!DEATH CERT).)*\b(DEED|D OF T|DOT)\b")

_FED = r"(FED(ERAL|RAL)?|FEDERALTAX)"
_STATE = r"(STATE|ST)"
_TAX = r" ?TAX( LIEN)?"
_REL = r"(RELEASE|RELEA|REL|RLS|RELEASED)"
_END = r"(TERMINATION|TERM|WITHDRAWAL|WITHDRAW|SATISFACTION|SATISFACT|CANCELLATION|CANCEL)"
_PART = r"(PARTIAL|PART|PT|PTL)"
_CONST = r"(CONST(R(UCTION)?)?|CONS|MECH(ANIC'?S?)?|MATERIALM[AE]N'?S?)"
_JUDG = r"(JUDG(E)?(M(E(N(T)?)?)?|MT)?|JUDJMT)"
_DOT = r"(DEED OF TRUST|DEED OF TR|TRUST DEED|TR DEED|D OF T|DOTRUST|DEED TRU)"
_TRUST_DEED = (
    r"((NEBR(ASKA)? |REAL ESTATE |SHORT FORM |SECOND |2ND |OPEN END |CONSTRUCTION "
    r"|SUBORDINATE )?(DEED OF TRUST|TRUST DEED)( (AND|&) (SEC(URITY)? (AGREEMENT|AGMT)"
    r"|ASSI?G?N?(MEN)?T( OF)? RENTS|ASSMT RENTS)| FOR NE| FOR NEBRASKA)?)"
)
# A trust deed recorded with the homestead papers Nebraska asks of a married borrower
# (acknowledgment, designation, waiver or disclaimer of homestead) or a preface: a trust deed.
_WITH_DOT = r"(ACK(NOWLEDGE?MENT)?|DESIGNATION|DESIG|WAIVER|PREFACE|DISC(L(AIMER)?)?|DISC WAIV)"
# Who signs a deed, and what kind of deed: any run of these words, then DEED.
_DEED_WORDS = (
    r"CORR(ECT(ED|ION|IVE)?)?|CORP(ORAT(E|ION))?|PARTNERSHIP|LLC|TRUSTEE'?S?|SUCC(ESSOR)?"
    r"|PERS(ONAL)?|REP(RE|RESENTATIVE'?S?)?|PR|JOINT|JOIN|TENANCY|J ?T|SURV(IVORSHIP)?"
    r"|TREASURER'?S?|TAX|MASTER COMMISSIONER'?S?|REFEREE'?S?|SHERIFF'?S?|SPECIAL|GENERAL"
    r"|LIMITED|EXECUTOR'?S?|ADMINISTRATOR'?S?|CONSERVATOR'?S?|GUARDIAN(SHIP|'?S)?"
    r"|WARRANTY|WARRANT|WARANTY|WAR|WTY|WARR|QUIT ?CLAIM|Q ?C|&|AND"
)
_PRIOR = re.compile(r"^-? ?PRIOR ?- ?")
_DEATH_CERT = r"( ?(&|AND|W/|/|-) ?| )DEATH CERT\w*\.?"

RULES: tuple[tuple[re.Pattern[str], Spec], ...] = tuple(
    (re.compile(p), s)
    for p, s in (
        # Federal tax liens: the creditor is the side naming the United States. A refiled,
        # amended or revoked notice stays OTHER (an IRS revocation can reinstate a lien).
        (rf"^{_PART} ?{_REL}( OF)? {_FED}{_TAX}$|^{_FED}{_TAX} {_PART} ?{_REL}(EASE)?$"
         rf"|^{_FED} TAX ({_PART} )?DISCHARGE$|^{_FED}{_TAX}[- ](CERT(IFICATE)? OF )?"
         r"DISCHARGE( OF PROP(ERTY)?)?$|^CERT(IFICATE)?[ /]?(OF )?DISCHARGE (OF )?(PROPERTY )?"
         rf"(FTL|{_FED}{_TAX})$|^{_FED} {_PART} ?{_REL}$",
         Spec("PARTIAL_RELEASE", "other", "other", None, "us_government")),
        (rf"^({_REL}|{_END})( OF)? (NOTICE OF )?{_FED}( ESTATE)?{_TAX}$"
         rf"|^{_FED}( ESTATE)?{_TAX}[- ]?({_REL}|{_END})$|^{_FED}{_TAX} - CERT OF TER$"
         rf"|^{_FED} ({_REL}|{_END})$",
         Spec("RELEASE", "other", "other", None, "us_government")),
        (rf"^{_FED}{_TAX}[- ]?SUBORDINATI?O?N?$",
         Spec("SUBORDINATION", "other", "other", None, "us_government")),
        (rf"^(NOTICE OF )?{_FED}( ESTATE)? TAX LIEN([- ]NOTICE)?$",
         Spec("TAX_LIEN_FEDERAL", "other", "other", None, "us_government")),
        # State tax liens and the Department of Labor's lien for unpaid contributions.
        (rf"^{_STATE}{_TAX}[- ]?{_PART} ?{_REL}$|^{_PART} ?{_REL}( OF)? {_STATE}{_TAX}$",
         Spec("PARTIAL_RELEASE", "other", "other", None, "nebraska_state")),
        (rf"^{_STATE}{_TAX}[- ]?({_REL}|{_END})$|^({_REL}|{_END})( OF)? {_STATE}{_TAX}$"
         rf"|^STL CERT TERM OF LIEN|^STATE ({_REL}|{_END})$",
         Spec("RELEASE", "other", "other", None, "nebraska_state")),
        (rf"^{_STATE}{_TAX}[- ]?SUBORDINATI?O?N?$",
         Spec("SUBORDINATION", "other", "other", None, "nebraska_state")),
        (r"^(NOTICE OF )?(STATE|ST) TAX LIEN([- ]NOTICE)?$|^STATE TAX$",
         Spec("TAX_LIEN_STATE", "other", "other", None, "nebraska_state")),
        (r"^CERT(IFICATE)? (OF )?LIEN[- ]?(NE(BR(ASKA)?)? )?DEP(ARTMEN)?T (OF )?LABOR$",
         Spec("STATUTORY_LIEN", "other", "other", None, "nebraska_state")),
        # Construction (mechanic's) liens. Amended, corrected and assigned ones stay OTHER:
        # each lien is counted once.
        (rf"^{_CONST} LIEN[- ]?{_PART} ?{_REL}(EASE)?$"
         rf"|^{_PART} ?{_REL}( OF)? {_CONST} (LIEN|LN)$",
         Spec("PARTIAL_RELEASE")),
        (rf"^{_CONST} LIEN[- ]?({_REL}|{_END}|DISCHARGE)$"
         rf"|^({_REL}|{_END})( OF)? {_CONST} LIEN$",
         Spec("RELEASE")),
        (rf"^(NOTICE OF |AFFIDAVIT OF )?{_CONST} LIEN( AFFIDAVIT| CLAIM)?$",
         Spec("MECHANICS_LIEN")),
        (r"^(HOMEOWNERS?|HOA) (ASSOCIATION )?(ASSESSMENT )?LIEN$", Spec("HOA_LIEN")),
        (r"^(MUNICIPAL|WEED|NUISANCE|UTILITY|SPECIAL ASSESSMENT|ASSESSMENT) LIEN$",
         Spec("STATUTORY_LIEN")),
        # Judgments: neutral roles; which recorded documents are NE judgment liens is open.
        (rf"^(TERM(INATION)?|SATISFACTION|{_REL})( OF)? (ABST(RACT)? (OF )?)?{_JUDG}( LIEN)?$"
         rf"|^{_JUDG} {_REL}$|^ABSTRACT {_JUDG}[- ]TERMINATION$",
         Spec("RELEASE")),
        (rf"^ABSTR? {_JUDG} {_PART} ?{_REL}$|^{_PART} ?{_REL}( OF)? (ABSTRACT (OF )?)?{_JUDG}$",
         Spec("PARTIAL_RELEASE")),
        (rf"^(FEDERAL )?ABST(RACT|R)?( OF)? {_JUDG}$", Spec("ABSTRACT_OF_JUDGMENT")),
        (rf"^((CERTIFI(ED)?|CERT) COPY (OF )?|DEFAULT |CONSENT/?){_JUDG}$|^{_JUDG}$"
         rf"|^DECREE/{_JUDG}$",
         Spec("COURT_ORDER")),
        # Lis pendens and their releases.
        (r"^((NOTICE|COUNTY) (OF )?)?LIS PEN(DENS)?( NO CHARGE)?$", Spec("LIS_PENDENS")),
        (r"^((RELEASE|CANCEL(LATION)?)( OF)?[- ](NOTICE |NTC |NOT )?(OF )?LIS PENDENS"
         r"|LIS PENDENS RELEASE)( NO CHARGE)?$",
         Spec("RELEASE")),
        # Trust deeds, mortgages and their releases (the lender is grantor on a release).
        (r"^(PART(IAL)? (TRU?(STEE'?S?)? )?(DEED (OF )?|D )?RECON(VEY(ANCE)?)?"
         r"|PART(IAL)? TRU? DEED OF REC|TR DEED PART RECON"
         r"|PARTIAL RELEASE( OF)? (MORTGAGE|MTG|DEED OF TRUST|TRUST DEED))$"
         r"|^(MORTGAGE|MTG) PARTIAL RELEASE$",
         Spec("PARTIAL_RELEASE", "lender", "borrower")),
        (r"^((TRUSTEE'?S? )?(DEED (OF )?)?RECONVEY(ANCE)?|FULL RECONVEYANCE|DEED RECON"
         r"|RECON(VEYANCE)? DEED|SUBSTIT(UTE|UTION)? DEED OF RECO(NVEYANCE)?"
         r"|(RELEASE|SATISFACTION|DISCHARGE)( OF)? (MORTGAGE|MTG|REAL ESTATE MORTGAGE"
         r"|DEED OF TRUST|TRUST DEED)S?|(MORTGAGE|MTG|TRUST DEED|DEED OF TRUST)"
         r" (RELEASE|SATISFACTION))$",
         Spec("RELEASE", "lender", "borrower")),
        (rf"^{_TRUST_DEED}({_DEATH_CERT})?$|^D ?O ?T$"
         rf"|^{_WITH_DOT} ?(&|AND|,)? ?(SECOND |2ND )?{_DOT}$",
         Spec("DEED_OF_TRUST", "borrower", "lender")),
        (r"^((REAL ESTATE|REAL ESTATE MORTGAGE|SECOND|THIRD|OPEN END|LIEN|SUBORDINATE) )?"
         r"(MORTGAGE|MTG|MTGE)$",
         Spec("MORTGAGE", "borrower", "lender")),
        (rf"^({_DOT}|TRUST DEED|MORTGAGE|MTGE?) (EXTENSION( AGMT| AGREEMENT)?)$",
         Spec("EXTENSION", "borrower", "lender")),
        (rf"^({_DOT} MODIFICA?T?I?O?N?|TRUST DEED MODIFICATION|(AMENDMENT|SUPPLEMENT) (TO )?"
         rf"(MTGE|MORTGAGE|{_DOT}))$",
         Spec("MODIFICATION", "borrower", "lender")),
        (r"^ASSIGNMENT (OF )?(DEED OF TRUST|TRUST DEED|MORTGAGE|MTG|BENEFICIAL INTEREST)$",
         Spec("ASSIGNMENT", "assignor", "assignee")),
        (r"^ASSIGNMENT (OF )?RENTS( (AND|&) LEASES)?$|^ASSIGNMENT (OF )?LEASES (AND|&) RENTS$",
         Spec("ASSIGNMENT_OF_RENTS", "borrower", "lender")),
        (r"^(SUB(ST?(ITUTION)?)?|SUBSTITUTE|SUCCESSOR)( OF)? TRUSTEE$",
         Spec("SUBSTITUTE_TRUSTEE", "lender", "trustee")),
        (r"^SUBORDINATION AGREE(MENT|MT)?$", Spec("SUBORDINATION", "lender", "other")),
        (r"^NOTICE OF DEFAULT$", Spec("NOTICE_OF_DEFAULT")),
        (r"^NOTICE OF (TRUSTEE'?S? )?SALE$", Spec("NOTICE_OF_SALE")),
        (r"^FIXTURE FILINGS?$", Spec("FIXTURE_FILING")),
        (r"^MEMO(RANDUM)? (OF )?LAND CONTRACT$", Spec("LAND_CONTRACT", "grantor", "grantee")),
        # Transfers on death (a revocation is not one) and deeds, a death certificate
        # attached or not. Mineral, cemetery, master and re-recorded deeds stay OTHER.
        (r"^(CORRECT(IVE)? )?(TRANSFER (ON )?DEATH|TRFR ON DEATH) DEED( CORRECTIVE)?$"
         r"|^T ?O ?D ?D$",
         Spec("TRANSFER_ON_DEATH_DEED", "grantor", "grantee")),
        (rf"^(({_DEED_WORDS}) )*(DEED|QCD|WARRANTY|WARANTY D)( OF (DISTRIBUTION|PARTITION"
         rf"|CORRECTION))?({_DEATH_CERT})?$|^DEED (TO|IN) TRUST$|^TRUST TRANSFER DEED$"
         r"|^(CORRECT )?DEED (OF )?DIST(RIBUTION)?$",
         Spec("DEED", "grantor", "grantee")),
    )
)  # fmt: skip


@dataclass(frozen=True)
class Mapped:
    code: str
    name: str
    spec: Spec | None  # None: excluded
    how: str  # excluded, ne_rule, lexicon, lexicon_conflict, rule, default (+ _neutral)


def map_type(code: str, name: str, lex: Lexicon) -> Mapped:
    # A retired code keeps its name behind "- PRIOR -" (Hall County).
    key = _PRIOR.sub("", norm_desc(name))
    if VITAL.search(key) and not _A_DEED.search(key) and "EASEMENT" not in key:
        return Mapped(code, name, None, "excluded")
    for rx, rule in tyler_scaffold.V0057_RULES + tyler_scaffold.NOTICE_RULES:
        if rx.search(key):
            return Mapped(code, name, rule, "rule")
    for rx, rule in RULES:
        if rx.search(key):
            return Mapped(code, name, rule, "ne_rule")
    # A bare RELEASE keeps the Texas lender/borrower roles the Nebraska configs were made with.
    t = tyler_scaffold.map_type(code, name, "NE", lex, named_releases_only=False)
    if t.spec is None:  # a deed or easement the Tyler words would drop
        return Mapped(code, name, Spec("OTHER"), "default")
    s = t.spec  # without its ref: this index cites no instrument
    if s.creditor_side not in (None, *CREDITOR_NAMES) or "creditor" in (s.grantors, s.grantees):
        # A Texas creditor (the Attorney General) or a lien direction seen only in Texas.
        return Mapped(code, name, Spec(s.doc_type), t.how.removesuffix("_neutral") + "_neutral")
    return Mapped(code, name, Spec(s.doc_type, s.grantors, s.grantees, None, s.creditor_side),
                  t.how)  # fmt: skip


# Codes the type drop-down leaves out but date searches return, named from a live detail page
# ("Instrument Type"): DC in Fillmore, Jefferson, Keith, Pawnee and Valley, DEATH in Saline
# and Seward (2026-12-15). Every draft lists them, so a county that starts using one drops it.
HIDDEN = {"DC": "DEATH CERTIFICATE", "DEATH": "DEATH CERTIFICATE"}


def map_types(types: Sequence[Mapping[str, str]], lex: Lexicon) -> list[Mapped]:
    """The site's list ({name: code, value: type name}) and the HIDDEN codes it lacks, by code."""
    out = [map_type(str(t["name"]), str(t["value"]), lex) for t in types]
    listed = {m.code for m in out}
    for code, name in HIDDEN.items():
        if code not in listed:
            m = map_type(code, name, lex)
            out.append(Mapped(code, name, m.spec, "hidden" if m.spec is None else m.how))
    return sorted(out, key=lambda m: m.code)


# --- rendering ---------------------------------------------------------------------------


def source_id(county: str) -> str:
    return f"ne.{slug(county)}.recorder_index"


def render(
    county: str,
    county_id: int,
    fips: str,
    mapped: Sequence[Mapped],
    *,
    checked_on: date,
    robots_status: int,
) -> str:
    sid = source_id(county)
    url = f"{BASE_URL}search.aspx?county={county_id}"
    counts = Counter(m.how for m in mapped)
    summary = (
        "Nebraska Deeds Online (MIPS Inc.) has no terms of use on its home, search, advanced"
        " search or document pages (checked " + checked_on.isoformat() + "), only the footer"
        " 'Copyright 2009 MIPS Inc. All rights reserved', not a bar under the owner's"
        " 2026-12-15 ruling. Index search is free and works without logging in; no CAPTCHA. "
        + ("robots.txt is 404 (RFC 9309: no restrictions)." if robots_status == 404
           else f"robots.txt (HTTP {robots_status}) allows the search pages.")
        + " Requests are spaced min_interval_s apart; every county is on the one host."
    )  # fmt: skip
    lines = [
        f"# {county} County, NE: register of deeds index on Nebraska Deeds Online (MIPS Inc.,",
        f"# {url}). Read by the generic adapter",
        "# src/equity/adapters/nebraska_deeds_online.py (platform: nebraska_deeds_online).",
        "#",
        f"# Drafted by equity.adapters.nebraska_deeds_scaffold on {checked_on.isoformat()} from",
        f"# the county's own instrument-type list ({len(mapped) - counts['hidden']} types)."
        " How each was mapped:",
        "# " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())),
        "# (ne_rule = a Nebraska name pattern; lexicon = same name in a reviewed Tyler config;",
        "# rule = a Tyler description pattern; default = OTHER; _neutral = other/other roles;",
        "# hidden = a death certificate code the list leaves out but searches return).",
        "#",
        "# TODO(Brandon): confirm every mapping. In particular:",
        "#  - party direction was checked on Hall County rows for trust deeds, releases and the",
        "#    state tax lien; construction liens, judgments and lis pendens keep other/other;",
        "#  - NE: which recorded documents are judgment liens is not settled here (district court",
        "#    judgments are liens from entry, Neb. Rev. Stat. 25-1504, to confirm); no",
        "#    judgment_filings.yaml entry until it is;",
        "#  - exclude_codes: vital, family, guardianship, medical and military records are dropped",
        "#    before anything is stored (data minimization).",
        f"platform: {PLATFORM}",
        f"source_id: {sid}",
        f"name: {county} County NE Register of Deeds index (Nebraska Deeds Online)",
        f"county_name: {county}",
        f"county_fips: {q(fips)}",
        f"county_id: {county_id}",
        f"first_day: {FIRST_DAY.isoformat()}  # Owner decision 2026-12-11: load 10 years",
        "# A window is loaded once its last day is this many days old (names are indexed after",
        "# recording; a built window is not re-read).",
        f"index_lag_days: {INDEX_LAG_DAYS}",
        f"span_days: {SPAN_DAYS}",
        f"min_interval_s: {MIN_INTERVAL_S}",
        f"skip_names: [{', '.join(q(s) for s in SKIP_NAMES)}]",
        "terms:",
        f"  url: {BASE_URL}",
        f"  summary: {q(summary)}",
        f"  checked_on: {checked_on.isoformat()}",
        f"  robots_checked_on: {checked_on.isoformat()}",
        "  cost_model: free",
        '  owner_decision: "2026-12-11: owner allowed search-form postbacks (no login, no'
        ' CAPTCHA); 2026-12-15: a bare copyright footer is not a bar"',
        "codes:",
    ]
    for m in mapped:
        if m.spec is None:
            continue
        s = m.spec
        side = f", creditor_side: {s.creditor_side}" if s.creditor_side else ""
        lines.append(
            f"  {q(m.code)}: {{name: {q(m.name)}, doc_type: {s.doc_type},"
            f" grantors: {s.grantors}, grantees: {s.grantees}{side}}}"
        )
    excluded = [m for m in mapped if m.spec is None]
    if excluded:
        lines.append("exclude_codes:")
        lines += [
            f"  {q(m.code)}: {q(m.name)}"
            + ("  # hidden: not in the type list" if m.how == "hidden" else "")
            for m in excluded
        ]
    return "\n".join(lines) + "\n"


# --- the site ----------------------------------------------------------------------------


class Refused(RuntimeError):
    """robots.txt bars the search or names Claude crawlers."""


def check_robots(status: int, text: str) -> None:
    if status != 200:
        return
    if re.search(r"claude|anthropic", text, re.I):
        raise Refused(f"{BASE_URL}robots.txt names Claude crawlers")
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(text.lstrip("\ufeff").splitlines())  # a byte-order mark hides the first group
    for page in ("search.aspx", "results.aspx"):
        if not rp.can_fetch(USER_AGENT, BASE_URL + page):
            raise Refused(f"{BASE_URL}robots.txt disallows {page}")


def county_types(client: PoliteClient, county: str, county_id: int) -> list[dict[str, str]]:
    cfg = NebraskaConfig(
        source_id=source_id(county), name=county, county_name=county,
        county_fips=county_by_name("NE", county).fips5, county_id=county_id, first_day=None,
        index_lag_days=INDEX_LAG_DAYS, span_days=SPAN_DAYS, min_interval_s=MIN_INTERVAL_S,
        skip_names=frozenset(), codes={}, creditor_sides={}, excluded={}, terms={},
    )  # fmt: skip
    cls = type("Scaffold", (NebraskaDeedsOnline,), {"source_id": cfg.source_id, "config": cfg})
    adapter: NebraskaDeedsOnline = cls(client=client)
    return adapter.type_list()


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - network
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--county", action="append", help="county name (default: every county)")
    ap.add_argument("--types", type=Path, help="keep and reuse type lists in this directory")
    ap.add_argument("--write", action="store_true", help="write config/recorders/<sid>.yaml")
    args = ap.parse_args(argv)
    transport = CookieTransport()
    client = PoliteClient(min_interval_s=MIN_INTERVAL_S, timeout_s=120.0,
                          transport=transport.get, post_transport=transport.post)  # fmt: skip
    robots = client.get(BASE_URL + "robots.txt")
    try:
        check_robots(robots.status, robots.content.decode("utf-8", errors="replace"))
        counties = site_counties(client)
    except (Refused, ChallengeError) as err:
        print(f"refused: {err}", file=sys.stderr)
        return 2
    wanted = {c.lower() for c in args.county or ()}
    lex = load_lexicon()
    today = datetime.now(UTC).date()
    for county_id, county in counties:
        if wanted and county.lower() not in wanted:
            continue
        saved = None if args.types is None else args.types / f"{county_id}.json"
        if saved is not None and saved.exists():
            types: list[dict[str, str]] = json.loads(saved.read_text())["types"]
        else:
            try:
                types = county_types(client, county, county_id)
            except (RuntimeError, OSError) as err:
                print(f"{county}: {err}", file=sys.stderr)
                continue
            if saved is not None:
                saved.parent.mkdir(parents=True, exist_ok=True)
                saved.write_text(json.dumps({"id": county_id, "name": county, "types": types}))
        fips = county_by_name("NE", county).fips5
        text = render(county, county_id, fips, map_types(types, lex), checked_on=today,
                      robots_status=robots.status)  # fmt: skip
        yaml.safe_load(text)  # the draft must parse
        path = RECORDERS_DIR / f"{source_id(county)}.yaml"
        if not args.write:
            print(text)
        elif path.exists():
            print(f"kept: {path} exists", file=sys.stderr)
        else:
            path.write_text(text, encoding="utf-8")
            print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
