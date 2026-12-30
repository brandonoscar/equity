"""When two company names agree but should not be matched on that alone.

The matcher's company rules compare org_name, the name without its legal form (orgs:
SMITH LLC and SMITH CO are both SMITH). Three things make that agreement weak:

  forms_conflict   the two names print legal forms of different kinds (an LLC and a
                   corporation, a company and a partnership): two registrations, unless a
                   state registry shows one entity that changed form (conversions)
  weak_org_name    the name has one distinctive word once generic business words are set
                   aside (SMITH, SMITH PROPERTIES, THE SMITH GROUP): many companies share it
  org_role         the name is a bank or a public body: a creditor or a government, never a
                   debtor's own company, so never a lead

org_pair_check gives the decision a pair may keep: a rule's 'auto' falls to 'review' when the
forms conflict or the name is weak alone; nothing is ever raised. Deterministic word lists, no
model. Which matcher rules use it is resolve.py's call (docs/org_conflict.md has the lines).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from equity.matching.orgs import read_org

# Legal forms by kind. Forms of one kind are the same thing written two ways (LLC / LC);
# forms of two kinds are two kinds of entity. CO and LTD name no kind of their own (a Texas
# LTD is a limited partnership, elsewhere an LTD is a corporation or an LLC, and CO is any
# of them): they conflict with nothing (NO_KIND).
FAMILY: dict[str, str] = {
        "LLC": "llc", "LC": "llc", "PLLC": "pllc",
        "INC": "corp", "CORP": "corp",
        "PC": "professional_corp", "PA": "professional_corp", "CHTD": "professional_corp",
        "PLC": "plc",
        "LP": "partnership", "LLP": "llp", "LLLP": "lllp",
        "CO": "company", "LTD": "limited",
        "NA": "bank",
}  # fmt: skip


NO_KIND = frozenset({"company", "limited"})


def form_family(form: str | None) -> str | None:
    return FAMILY.get(form or "")


# LTD CO is a limited liability company (TX, AL); "A TEXAS LIMITED PARTNERSHIP" after a name
# says its kind outright.
_LTD_CO = re.compile(r"\bLTD\.?\s+CO\.?\s*$|\bLIMITED\s+COMPANY\s*$")
_STATED_KIND = re.compile(r",?\s+AN?\s+[A-Z ]*?\b(LIMITED\s+PARTNERSHIP|LIMITED\s+LIABILITY"
                          r"\s+COMPANY|CORPORATION)\s*$")  # fmt: skip
_STATED = {"LIMITED PARTNERSHIP": "partnership", "LIMITED LIABILITY COMPANY": "llc",
           "CORPORATION": "corp"}  # fmt: skip


def base_and_family(raw: str) -> tuple[str | None, str | None]:
    """(org_name, form kind) of a raw name, read as at match time (orgs.read_org)."""
    text = (raw or "").upper()
    m = _STATED_KIND.search(text)
    stated = _STATED[re.sub(r"\s+", " ", m.group(1))] if m else None
    if m:
        text = text[: m.start()]
    if _LTD_CO.search(text):
        c = read_org(_LTD_CO.sub(" LLC", text))
        return c.org_name_norm, "llc"
    c = read_org(text)
    return c.org_name_norm, stated or form_family(c.org_form)


def forms_conflict(
    a_raw: str, b_raw: str, conversions: frozenset[tuple[str, frozenset[str]]] = frozenset()
) -> bool:
    """Both names print a legal form and the forms are of different kinds, and no registry
    shows one entity that carried both (conversions: (org_name, {kind, kind}))."""
    a_base, a_fam = base_and_family(a_raw)
    b_base, b_fam = base_and_family(b_raw)
    if a_fam is None or b_fam is None or a_fam == b_fam or {a_fam, b_fam} & NO_KIND:
        return False
    base = a_base if a_base == b_base else None
    return not (base and (base, frozenset({a_fam, b_fam})) in conversions)


def conversions_from_history(
    rows: Iterable[tuple[str, ...]],
) -> frozenset[tuple[str, frozenset[str]]]:
    """(org_name, {kind, kind}) for each registered entity whose names over time print one
    org_name with forms of two kinds: SMITH INC that became SMITH LLC. rows: (registry, entity
    id, name), e.g. ('ny.sos.name_history', '1001', 'SMITH INC'). An entity id is one
    registry's: a row that does not say which registry is skipped, since the same id in two
    registries is two entities."""
    seen: dict[tuple[str, str, str], set[str]] = {}
    for row in rows:
        if len(row) != 3:
            continue
        registry, sos_id, name = row
        base, fam = base_and_family(name or "")
        if base and fam:
            seen.setdefault((registry, sos_id, base), set()).add(fam)
    out: set[tuple[str, frozenset[str]]] = set()
    for (_reg, _sid, base), fams in seen.items():
        ordered = sorted(fams)
        out.update(
            (base, frozenset({x, y})) for i, x in enumerate(ordered) for y in ordered[i + 1 :]
        )
    return frozenset(out)


# Words that say what kind of business a name is, not which one. A name of these and one
# other word (SMITH PROPERTIES, THE SMITH GROUP) is that word alone.
# fmt: off
GENERIC = frozenset(
    [
        "THE", "AND", "&", "OF", "A", "AN", "AT", "IN", "ON", "FOR", "BY", "PROPERTIES",
        "PROPERTY", "HOLDINGS", "HOLDING", "INVESTMENTS", "INVESTMENT", "INVESTORS",
        "ENTERPRISES", "ENTERPRISE", "GROUP", "SERVICES", "SERVICE", "REALTY", "REAL", "ESTATE",
        "ESTATES", "DEVELOPMENT", "DEVELOPERS", "MANAGEMENT", "CONSTRUCTION", "CONTRACTING",
        "CONTRACTORS", "BUILDERS", "HOMES", "HOME", "LAND", "FARMS", "FARM", "RANCH",
        "VENTURES", "VENTURE", "PARTNERS", "PARTNERSHIP", "ASSOCIATES", "ASSOCIATION",
        "COMPANY", "COMPANIES", "INDUSTRIES", "INTERNATIONAL", "NATIONAL", "AMERICAN",
        "AMERICA", "USA", "US", "UNITED", "GLOBAL", "CAPITAL", "FUND", "FUNDING", "FINANCIAL",
        "FINANCE", "SOLUTIONS", "SYSTEMS", "TECHNOLOGIES", "TECHNOLOGY", "CONSULTING",
        "TRUCKING", "TRANSPORT", "AUTO", "MOTORS", "SALES", "SUPPLY", "RENTALS", "RENTAL",
        "LEASING", "TRUST", "FAMILY", "BROTHERS", "BROS", "SONS", "SON", "DAUGHTERS",
        # trades: SMITH PLUMBING is SMITH (the review of PR 390)
        "PLUMBING", "ELECTRIC", "ELECTRICAL", "HEATING", "COOLING", "AIR", "ROOFING",
        "PAINTING", "LANDSCAPING", "LAWN", "TILE", "FLOORING", "CARPET", "CABINETS", "GLASS",
        "CONCRETE", "PAVING", "EXCAVATING", "MASONRY", "WELDING", "REPAIR", "TIRE", "BODY",
        "SHOP", "STORE", "MARKET", "RESTAURANT", "CAFE", "GRILL", "SALON", "BARBER", "CLEANING",
        "CLEANERS", "PEST", "CONTROL", "MECHANICAL", "HVAC", "INSURANCE", "AGENCY", "LAW",
        "DENTAL", "MEDICAL", "CLINIC", "PHARMACY", "TOWING", "HAULING", "STORAGE",
    ]
)
# fmt: on


def distinctive_words(org_name: str | None) -> list[str]:
    """The words of an org_name that say which company it is: not GENERIC, two letters or
    more, and a number only of three digits or more (4821 ZORVAN is as distinctive as a name
    gets; the 2 of ZORVAN 2 says little)."""
    words = re.findall(r"[A-Z0-9]+", (org_name or "").upper())
    return [w for w in words if w not in GENERIC and len(w) >= 2
            and (not w.isdigit() or len(w) >= 3)]  # fmt: skip


def weak_org_name(org_name: str | None) -> str | None:
    """Why a company name is too weak to match on alone: 'no_words' (only generic words:
    THE PROPERTIES GROUP), 'one_word' (SMITH, SMITH PROPERTIES), or None."""
    n = len(set(distinctive_words(org_name)))
    return "no_words" if n == 0 else "one_word" if n == 1 else None


# A bank or a public body: patterns on the upper-cased raw name, with dots and commas taken
# out. These are creditors, lenders and governments; a match to one is never a debtor's own
# property. Tuned on registry names (docs/org_conflict.md): a bare NA, SAVINGS or NATIONAL
# ASSOCIATION, a food bank, a law office or a veterans' post of a town is neither.
BANK = re.compile(
    r"\b(BANK|BANCORP|BANCSHARES|BANCORPORATION|FSB|F S B|CREDIT UNION|"
    r"SAVINGS (BANK|AND LOAN|& LOAN|ASSOCIATION|INSTITUTION)|BUILDING (AND|&) LOAN|"
    r"BANKING (COMPANY|CORPORATION|CO)|TRUST (COMPANY|CO)|FANNIE MAE|FREDDIE MAC|"
    r"FEDERAL NATIONAL MORTGAGE|FEDERAL HOME LOAN)\b"
)
NOT_BANK = re.compile(
    # held for a private owner: a custodian of someone's IRA, a bank as trustee of a family
    # trust (the review of PR 390: about 1,400 IRA custodians)
    r"\bCUSTODIAN\b|\bFBO\b|\bF B O\b|\bIRA\b|\b(TRUSTEE|TTEE|TR) (OF|FOR) (THE )?[A-Z ]*"
    r"\b(FAMILY|LIVING|REVOCABLE|IRREVOCABLE|REV|IRREV|LIV|MARITAL|BYPASS|SURVIVORS?)\b|"
    r"\b(FOOD|BLOOD|SPERM|DATA|SEED|TIME|PIGGY|EYE|MILK|TOY|DIAPER|CLOTHING|FURNITURE|BOOK) BANK\b|"
    r"\b(FOUNDATION|REPO|REPOS|STATUTORY TRUST)\b|"
    r"\bINSURANCE AGENCY\b|\bLAND TRUST\b|\b(LEFT|WEST|SHELL|RIVER|SAND|OUTER) BANK\b|"
    r"\bBANK (STREET|ST|NOTE|CARD|TANK|GRILL|WINE|APARTMENTS?|ADVISORY|ADVISORS|POLICY|"
    r"PARENTS|YACHT|EQUITY|BRANCH|BUILDING|PLAZA|SQUARE)\b|"
    # banks register as banks, corporations or associations, not as LLCs or partnerships
    r"\b(LLC|L L C|LP|L P|LLP|LLLP|PLLC)\b"
)
PUBLIC = re.compile(
    r"^(THE )?(CITY|TOWN|TOWNSHIP|VILLAGE|COUNTY|STATE|COMMONWEALTH|PARISH|BOROUGH) OF\b|"
    r"\b(CITY|TOWN|TOWNSHIP|VILLAGE|COUNTY|BOROUGH) OF$|"
    r"^(THE )?(US |U S |UNITED STATES )?(DEPARTMENT|DEPT|DIVISION|BUREAU|COMMISSION) OF\b|"
    r"\bDEPT OF\b|\bBOARD OF (EDUCATION|COUNTY COMMISSIONERS|COMMISSIONERS|SUPERVISORS)\b|"
    r"\bDEPARTMENT OF\b|\bPOSTAL SERVICE\b|^[A-Z]+( [A-Z]+)? COUNTY$|"
    r"\b(HOUSING|PORT|TRANSIT|REDEVELOPMENT|AIRPORT|TURNPIKE|WATER|SEWER|PARKING|"
    r"SEWER AND WATER|WATER AND SEWER) AUTHORITY\b|"
    r"\b(SCHOOL|SANITARY|WATER|FIRE|IRRIGATION|UTILITY|LIBRARY|HOSPITAL|PARK) DISTRICT"
    r"( NO \d+| \d+)?$|"
    r"^(THE )?UNITED STATES( OF AMERICA)?$|^(THE )?(UNITED STATES|US|U S) (OF AMERICA )?"
    r"(DEPARTMENT|DEPT|SECRETARY|SMALL BUSINESS|INTERNAL REVENUE)\b|"
    r"\bINTERNAL REVENUE SERVICE\b|\bSMALL BUSINESS ADMINISTRATION\b|"
    r"\bSECRETARY OF (HOUSING|VETERANS|AGRICULTURE)\b|"
    r"\bCOUNTY (TREASURER|COMMISSIONERS|BOARD)\b|\bTAX COLLECTOR\b|\bLAND BANK\b"
)
# A name that registers as a club, church, post or company is not the public body it names.
NOT_PUBLIC = re.compile(
    r"\b(INC|INCORPORATED|LLC|CORP|CORPORATION|LTD|PC|PLLC|POST|LEGION|AUXILIARY|CLUB|CHURCH|"
    r"FOUNDATION|ASSOCIATION|SOCIETY|BOOSTER|FRIENDS|CHAMBER|FRATERNITY|LAW OFFICE|"
    r"BENEVOLENT|BENELOVENT|UNION|MINISTRY|MINISTRIES|FEST|FESTIVAL|VETERANS|LITERATURE|FUND|"
    r"LIMITED LIABILITY|HOMEOWNERS|HOMEOWNER|HOA|ASSN|CONDOMINIUMS?|CONDO|APARTMENTS|"
    r"LP|L P|L L C|LLP|PARTNERS|PARTNERSHIP)\b|"
    r"^(THE )?PARISH OF (ST|SAINT|OUR|THE)\b|^(THE )?CITY OF REFUGE\b|\bSTATE OF THE ART\b"
)
# What a public body's name says about itself, read out before NOT_PUBLIC: CITY OF X, A
# MUNICIPAL CORPORATION is the city; ET AL adds parties, not a kind.
_PUBLIC_SELF = re.compile(
    r"\b(A|AN) (MUNICIPAL|PUBLIC|POLITICAL|QUASI MUNICIPAL) (CORPORATION|SUBDIVISION|BODY)\b.*$|"
    r"\b(A )?BODY (POLITIC|CORPORATE)\b.*$|\bET AL\b|\bETAL\b"
)
# A person surnamed Bank: BANK opens the string and a given name or an initial follows
# (BANK QUILLAN J, BANK QUILLAN & MARVA). BANK OF X and BANK OZK do not.
_BANK_SURNAME = re.compile(r"^BANK (?!OF\b)([A-Z]+)( [A-Z])?( (&|AND) ([A-Z]+))?( [A-Z])?$")
# In care of: C/O, C/0, C O, %
_CARE_OF = re.compile(r"\bC\s*/\s*[O0]\b.*$|\bC O (?=[A-Z]).*$|%.*$")


def org_role(raw: str | None) -> str | None:
    """'public' (a government or public body), 'bank' (a bank or other lender of deposits,
    the mortgage agencies) or None. Public is tried first: COUNTY LAND BANK is public."""
    # a tax bill sent in care of a bank names the owner, not the bank: drop c/o and (...) parts
    s = re.sub(r"\(.*?(\)|$)", " ", (raw or "").upper().replace(".", ""))
    s = _CARE_OF.sub(" ", s)
    s = re.sub(r"[^A-Z0-9& ]+", " ", s)
    s = re.sub(r"\bCO (TRUSTEES?|TTEES?|TRS?)\b", r"CO\1", s)  # a co-trustee, no TRUST CO
    s = re.sub(r"\s+", " ", s).strip()
    pub = re.sub(r"\s+", " ", _PUBLIC_SELF.sub(" ", s)).strip()
    if PUBLIC.search(pub) and not NOT_PUBLIC.search(pub):
        return "public"
    if BANK.search(s) and not NOT_BANK.search(s) and not _bank_surname(s):
        return "bank"
    return None


def _bank_surname(s: str) -> bool:
    m = _BANK_SURNAME.match(s)
    if not m:
        return False
    from equity.matching.names import first_names

    given = m.group(5)
    return bool(m.group(2) or m.group(6)) or (given is not None and given in first_names())


_ALIAS = re.compile(
    r"\s+\b(?:D\s*/?\s*B\s*/?\s*A|A\s*/?\s*K\s*/?\s*A|F\s*/?\s*K\s*/?\s*A|"
    r"T\s*/\s*A|DOING BUSINESS AS|ALSO KNOWN AS|FORMERLY KNOWN AS)\b\s+"
)


def _matched_names(a_raw: str, b_raw: str) -> tuple[str, str]:
    """The two names that agreed, read out of strings that print aliases: the matcher keeps
    the whole string on an alias row (ZORVAN HERON LLC DBA QUELLIN TILE CO matched on ZORVAN
    HERON LLC), so the form and the weakness are read from the alias whose org_name is the
    other side's. A string is kept whole when no alias of it agrees."""
    a_parts = [p.strip() for p in _ALIAS.split(a_raw.upper()) if p.strip()] or [a_raw]
    b_parts = [p.strip() for p in _ALIAS.split(b_raw.upper()) if p.strip()] or [b_raw]
    if len(a_parts) == len(b_parts) == 1:
        return a_raw, b_raw
    for a in a_parts:
        for b in b_parts:
            base = read_org(a).org_name_norm
            if base and base == read_org(b).org_name_norm:
                return a, b
    return a_raw, b_raw


@dataclass(frozen=True)
class OrgCheck:
    decision: str  # the decision the pair may keep: the rule's own, or 'review'
    reasons: tuple[str, ...]  # why it fell: forms_conflict, weak_one_word, weak_no_words
    roles: tuple[str, ...]  # bank / public labels on either side (never a lead)


def org_pair_check(
    debtor_raw: str,
    owner_raw: str,
    decision: str,
    conversions: frozenset[tuple[str, frozenset[str]]] = frozenset(),
    corroborated: bool = False,
) -> OrgCheck:
    """The decision a company pair matched on its name may keep. An 'auto' pair falls to
    'review' when the forms conflict, or when the name is weak and nothing but the name and a
    place (ZIP, county, town) links them; corroborated: a second, independent link (the same
    street address, the lien recorded on the parcel) keeps a weak name's 'auto'. A conflict
    of forms is never corroborated away: two registrations can share an office."""
    debtor_raw, owner_raw = _matched_names(debtor_raw, owner_raw)
    reasons: list[str] = []
    if forms_conflict(debtor_raw, owner_raw, conversions):
        reasons.append("forms_conflict")
    weak = weak_org_name(read_org(debtor_raw).org_name_norm or debtor_raw)
    if weak and not corroborated:
        reasons.append(f"weak_{weak}")
    roles = tuple(sorted({r for r in (org_role(debtor_raw), org_role(owner_raw)) if r}))
    out = "review" if decision == "auto" and reasons else decision
    return OrgCheck(out, tuple(reasons), roles)
