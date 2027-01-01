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
        "PLC": "pllc",  # a US PLC is a professional LLC (Michigan, Tennessee, Virginia)
        "LP": "partnership", "LLP": "llp", "LLLP": "lllp",
        "CO": "company", "LTD": "limited",
        "NA": "bank",
}  # fmt: skip


NO_KIND = frozenset({"company", "limited"})


def form_family(form: str | None) -> str | None:
    return FAMILY.get(form or "")


# LTD CO is a limited liability company (TX, AL); "A TEXAS LIMITED PARTNERSHIP" after a name
# says its kind outright. The words between A and the kind are the state or the like, never
# OF: ", A SUBSIDIARY OF QUELLIN CORPORATION" is another company's kind, and is cut off.
_LTD_CO = re.compile(r"\bLTD\.?\s+CO\.?\s*$|\bLIMITED\s+COMPANY\s*$")
_KINDS = (r"PROFESSIONAL\s+LIMITED\s+LIABILITY\s+COMPANY|PROFESSIONAL\s+CORPORATION|"
          r"PROFESSIONAL\s+ASSOCIATION|LIMITED\s+LIABILITY\s+LIMITED\s+PARTNERSHIP|"
          r"LIMITED\s+LIABILITY\s+PARTNERSHIP|LIMITED\s+PARTNERSHIP|LIMITED\s+LIABILITY"
          r"\s+COMPANY|CORPORATION")  # fmt: skip
_STATED_KIND = re.compile(r",?\s+AN?\s+(?:(?!OF\b)[A-Z]+\s+)*?(" + _KINDS + r")\s*$")
_STATED = {"PROFESSIONAL LIMITED LIABILITY COMPANY": "pllc",
           "PROFESSIONAL CORPORATION": "professional_corp",
           "PROFESSIONAL ASSOCIATION": "professional_corp",
           "LIMITED LIABILITY LIMITED PARTNERSHIP": "lllp",
           "LIMITED LIABILITY PARTNERSHIP": "llp", "LIMITED PARTNERSHIP": "partnership",
           "LIMITED LIABILITY COMPANY": "llc", "CORPORATION": "corp"}  # fmt: skip
_PART_OF = re.compile(r",?\s+(?:AN?|THE)\s+(?:WHOLLY\s+OWNED\s+)?(?:SUBSIDIARY|DIVISION|"
                      r"AFFILIATE|UNIT|MEMBER|SERIES|PART)\s+OF\b.*$")  # fmt: skip


def base_and_family(raw: str | None) -> tuple[str | None, str | None]:
    """(org_name, form kind) of a raw name, read as at match time (orgs.read_org)."""
    text = _PART_OF.sub("", (raw or "").upper())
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
        if not registry or not sos_id:
            continue  # an id without its registry, or no id: no entity to pool by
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
        # the same words as registries shorten them (the second review of PR 390)
        "PROPS", "PROP", "PPTY", "PPTYS", "INVS", "INV", "INVT", "INVTS", "INVEST", "MGMT",
        "MGT", "MNGMT", "MANAGEMNT", "DEV", "DEVEL", "DEVELOP", "SVCS", "SVC", "SRVCS", "SERV",
        "SERVS", "ENTS", "ENT", "ENTERP", "ENTRP", "HLDGS", "HLDG", "HOLDG", "HOLDGS", "RLTY",
        "GRP", "ASSOC", "ASSOCS", "ASSN", "INTL", "NATL", "APTS", "APT", "APARTMENTS",
        "APARTMENT", "CONST", "CONSTR", "CONTR", "TRANSPORTATION", "TRANS", "LOGISTICS",
        "EXPRESS", "FREIGHT", "TECH", "MFG", "MANUFACTURING", "DIST", "DISTRIBUTION",
        "DISTRIBUTORS",
        # the trust words of a family's trust: ZORVAN REVOCABLE TRUST is ZORVAN FAMILY TRUST
        "REVOCABLE", "IRREVOCABLE", "REV", "IRREV", "LIVING", "LIV", "TRUSTS",
        # numbers in Roman numerals, as ZORVAN 2 (a digit of one or two is not distinctive)
        "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII",
    ]
)
# fmt: on
# A number in words of order (ZORVAN 1ST, ZORVAN 22ND) says as little as ZORVAN 2.
_ORDINAL = re.compile(r"^\d+(ST|ND|RD|TH)$")
_STATES = (
    "ALABAMA|ALASKA|ARIZONA|ARKANSAS|CALIFORNIA|COLORADO|CONNECTICUT|DELAWARE|FLORIDA|"
    "GEORGIA|HAWAII|IDAHO|ILLINOIS|INDIANA|IOWA|KANSAS|KENTUCKY|LOUISIANA|MAINE|MARYLAND|"
    "MASSACHUSETTS|MICHIGAN|MINNESOTA|MISSISSIPPI|MISSOURI|MONTANA|NEBRASKA|NEVADA|"
    "NEW HAMPSHIRE|NEW JERSEY|NEW MEXICO|NEW YORK|NORTH CAROLINA|NORTH DAKOTA|OHIO|OKLAHOMA|"
    "OREGON|PENNSYLVANIA|RHODE ISLAND|SOUTH CAROLINA|SOUTH DAKOTA|TENNESSEE|TEXAS|UTAH|"
    "VERMONT|VIRGINIA|WASHINGTON|WEST VIRGINIA|WISCONSIN|WYOMING|DISTRICT OF COLUMBIA"
)
# ZORVAN OF TEXAS is ZORVAN registered in one more state: the state after OF says where, not
# which company. A state named alone (TEXAS ZORVAN) is left as a word.
_OF_STATE = re.compile(r"\bOF (THE )?(STATE OF )?(" + _STATES + r")\b")


def distinctive_words(org_name: str | None) -> list[str]:
    """The words of an org_name that say which company it is: not GENERIC, two letters or
    more, not an ordinal (1ST), not a state after OF (ZORVAN OF TEXAS), and a number only of
    three digits or more (4821 ZORVAN is as distinctive as a name gets; the 2 of ZORVAN 2
    says little)."""
    words = re.findall(r"[A-Z0-9]+", _OF_STATE.sub(" ", (org_name or "").upper()))
    return [w for w in words if w not in GENERIC and len(w) >= 2 and not _ORDINAL.match(w)
            and (not w.isdigit() or len(w) >= 3)]  # fmt: skip


def weak_org_name(org_name: str | None) -> str | None:
    """Why a company name is too weak to match on alone: 'no_words' (only generic words:
    THE PROPERTIES GROUP), 'one_word' (SMITH, SMITH PROPERTIES), or None."""
    n = len(set(distinctive_words(org_name)))
    return "no_words" if n == 0 else "one_word" if n == 1 else None


# A bank or a public body: patterns on the upper-cased raw name, with dots and commas taken
# out. These are creditors, lenders and governments; a match to one is never a debtor's own
# property. Tuned on registry names (docs/org_conflict.md): a bare NA, SAVINGS or NATIONAL
# ASSOCIATION, a food bank, a law office or a veterans' post of a town is neither. The label
# keeps a name out of leads, so a doubtful name gets none: a creditor left unlabelled is the
# safer error than a debtor hidden.
BANK = re.compile(
    r"\b(BANK|BANCORP|BANCSHARES|BANCORPORATION|FSB|F S B|CREDIT UNION|"
    r"SAVINGS (BANK|AND LOAN|& LOAN|ASSOCIATION|INSTITUTION)|BUILDING (AND|&) LOAN|"
    r"BANKING (COMPANY|CORPORATION|CO)|TRUST (COMPANY|CO)|FANNIE MAE|FREDDIE MAC|"
    r"FEDERAL NATIONAL MORTGAGE|FEDERAL HOME LOAN)\b"
)
# Held for a private owner, read on the whole string: a custodian of someone's IRA, a bank as
# trustee of a family trust (the review of PR 390: about 1,400 IRA custodians), a family's own
# trust named for a surname Bank (ZORVAN BANK FAMILY TRUST).
_TRUST_KINDS = r"FAMILY|LIVING|REVOCABLE|IRREVOCABLE|REV|IRREV|LIV|MARITAL|BYPASS|SURVIVORS?"
PRIVATE_HOLDER = re.compile(
    r"\bCUSTODIAN\b|\bFBO\b|\bF B O\b|\bIRA\b|\b(TRUSTEE|TTEE|TR) (OF|FOR) (THE )?[A-Z ]*"
    r"\b(" + _TRUST_KINDS + r")\b|\b(" + _TRUST_KINDS + r"|GRANTOR) (TRUSTS?|TR)\b"
)
# Read on the bank's own name (the part before AS TRUSTEE FOR ..., SUCCESSOR BY MERGER TO ...):
# what a bank never calls itself.
NOT_BANK = re.compile(
    r"\b(FOOD|BLOOD|SPERM|DATA|SEED|TIME|PIGGY|EYE|MILK|TOY|DIAPER|CLOTHING|FURNITURE|BOOK) BANK\b|"
    r"\b(FOUNDATION|REPO|REPOS|STATUTORY TRUST)\b|"
    r"\bINSURANCE AGENCY\b|\bLAND TRUST\b|\b(LEFT|WEST|SHELL|RIVER|SAND|OUTER|CREEK) BANK\b|"
    r"\bBANK (STREET|ST|NOTE|CARD|TANK|GRILL|WINE|APARTMENTS?|ADVISORY|ADVISORS|POLICY|"
    r"PARENTS|YACHT|EQUITY|BRANCH|BUILDING|PLAZA|SQUARE)\b|"
    # a homeowners' association, condominium or subdivision named for a bank of a river
    r"\b(HOMEOWNERS?|HOA|POA|PROPERTY OWNERS|CONDOMINIUMS?|CONDO|ESTATES|SUBDIVISION|"
    r"TOWNHOMES|TOWNHOUSES|VILLAS)\b|"
    # banks register as banks, corporations or associations, not as LLCs or partnerships
    r"\b(LLC|L L C|LP|L P|LLP|LLLP|PLLC)\b"
)
# Where a bank's own name ends and the trust or the bank it acts for begins: ZORVAN BANK NA
# AS TRUSTEE FOR QUELLIN SECURITIES LLC ... is the bank; the LLC is the trust's.
_ACTS_FOR = re.compile(
    r" (AS |SOLELY AS )?(SUCCESSOR |INDENTURE |OWNER )?(TRUSTEE|TTEE)\b.*$|"
    r" AS (TR|SUCCESSOR|AGENT|SERVICER|CUSTODIAN)\b.*$|"
    r" (NOT IN ITS INDIVIDUAL CAPACITY|SUCCESSOR (BY MERGER |IN INTEREST )?TO)\b.*$"
)
_PLACE_OF = r"(CITY|TOWN|TOWNSHIP|VILLAGE|COUNTY|STATE|COMMONWEALTH|BOROUGH)"
PUBLIC = re.compile(
    r"^(THE )?(CITY|TOWN|TOWNSHIP|VILLAGE|COUNTY|STATE|COMMONWEALTH|PARISH|BOROUGH) OF\b|"
    r"\b(CITY|TOWN|TOWNSHIP|VILLAGE|COUNTY|BOROUGH) OF$|"
    r"^(THE )?(US |U S |UNITED STATES )?(DEPARTMENT|DEPT|DIVISION|BUREAU|COMMISSION) OF\b|"
    r"\bDEPT OF\b|\bBOARD OF (EDUCATION|COUNTY COMMISSIONERS|COMMISSIONERS|SUPERVISORS)\b|"
    r"\bDEPARTMENT OF\b|\bPOSTAL SERVICE\b|^[A-Z]+( [A-Z]+)? COUNTY$|"
    r"\b(HOUSING|PORT|TRANSIT|REDEVELOPMENT|AIRPORT|TURNPIKE|WATER|SEWER|PARKING|"
    r"SEWER AND WATER|WATER AND SEWER) AUTHORITY\b|"
    r"\b(HOUSING|REDEVELOPMENT) COMMISSION\b|\b(REDEVELOPMENT|URBAN RENEWAL) AGENCY$|"
    r"\b(SCHOOL|SANITARY|WATER|FIRE|FIRE PROTECTION|IRRIGATION|UTILITY|LIBRARY|HOSPITAL|PARK|"
    r"DRAINAGE|LEVEE|FLOOD CONTROL|CONSERVATION|COMMUNITY COLLEGE|COLLEGE|MUNICIPAL UTILITY|"
    r"PUBLIC UTILITY|CEMETERY|RECREATION) DISTRICT( NO \d+| \d+)?$|"
    r"\bC?ISD( NO \d+| \d+)?$|"  # a Texas (consolidated) independent school district
    r"\b(COUNTY|PARISH|CITY) SCHOOL BOARD\b|^(THE )?SCHOOL BOARD OF\b|"
    r"^(THE )?(BOARD OF )?REGENTS OF (THE )?UNIVERSITY OF\b|"
    r"^(THE )?UNITED STATES( OF AMERICA)?$|^(THE )?(UNITED STATES|US|U S) (OF AMERICA )?"
    r"(DEPARTMENT|DEPT|SECRETARY|SMALL BUSINESS|INTERNAL REVENUE)\b|"
    r"^(THE )?(UNITED STATES|USA|US|U S)( OF AMERICA)? (ACTING |BY AND |ACTING BY AND )?"
    r"(THROUGH|ON BEHALF OF)\b|\bRURAL HOUSING SERVICE\b|"
    r"^USDA( RURAL (DEVELOPMENT|HOUSING SERVICE)| FARM SERVICE AGENCY| FSA| RD| RHS)?$|"
    r"^(THE )?PEOPLE OF THE STATE OF\b|"
    r"\bINTERNAL REVENUE SERVICE\b|\bSMALL BUSINESS ADMINISTRATION\b|"
    r"\bSECRETARY OF (HOUSING|VETERANS|AGRICULTURE)\b|"
    r"^(THE )?(TREASURER|TAX COLLECTOR|SHERIFF|AUDITOR|ASSESSOR) OF (THE )?([A-Z]+ ){1,3}COUNTY$|"
    r"^(THE )?(TREASURER|TAX COLLECTOR|SHERIFF|AUDITOR|ASSESSOR) OF (THE )?" + _PLACE_OF + r" OF\b|"
    r"\bCOUNTY (TREASURER|COMMISSIONERS|COMMISSION|BOARD|SHERIFF)\b|"
    r"\bPARISH (SHERIFF|POLICE JURY)\b|\bTAX COLLECTOR\b|\bLAND BANK\b"
)
# A county's land bank or land reutilization corporation (Ohio's, Missouri's) is a public body
# though it registers as a corporation: public before NOT_PUBLIC, unless it is an LLC or LP.
_PUBLIC_CORP = re.compile(
    r"\b(COUNTY|PARISH|CITY) LAND (REUTILIZATION|BANK)\b|"
    r"\bLAND REUTILIZATION (CORPORATION|CORP|AUTHORITY|COMMISSION)\b"
)
# ZORVAN TOWNSHIP, ZORVAN BOROUGH (BOARD OF TRUSTEES): a place's name and its kind, one or two
# words of it, and not a given name (JOHN BOROUGH is a person) or THE (THE BOROUGH, a pub).
_PLACE_BODY = re.compile(
    r"^(?!THE )([A-Z]{2,})( [A-Z]{2,})? (TOWNSHIP|BOROUGH)( BOARD OF (TRUSTEES|SUPERVISORS|"
    r"COMMISSIONERS)| TRUSTEES| SUPERVISORS)?$"
)
_LLC_OR_LP = re.compile(r"\b(LLC|L L C|LP|L P|LLP|LLLP|PLLC)\b")
# Church and trade words that a city, town or state never puts after its own name: CITY OF
# ZORVAN TEMPLE is a church, TOWN OF ZORVAN PIZZA a restaurant. Right after OF the word is the
# place's own name (CITY OF TEMPLE, TOWN OF CHAPEL HILL, TOWN OF BAR HARBOR), not a kind.
_NOT_A_GOVERNMENT_WORD = (
    r"(?<!\bOF )\b(FELLOWSHIP|TEMPLE|TABERNACLE|WORSHIP|CATHEDRAL|CHAPEL|CONGREGATION|GOSPEL|"
    r"BAPTIST|METHODIST|PENTECOSTAL|APOSTOLIC|EVANGELICAL|OUTREACH|PRAISE|SANCTUARY|"
    r"PIZZA|PIZZERIA|LAWN|RESTAURANT|CAFE|GRILL|DINER|BAKERY|DELI|TAVERN|PUB|BAR|SALON|BARBER|"
    r"BOUTIQUE|PLUMBING|ROOFING|LANDSCAPING|CLEANERS|TOWING|TRUCKING|REALTY|CATERING|BREWING|"
    r"BREWERY|WINERY)\b"
)
# A name that registers as a club, church, post or company is not the public body it names.
NOT_PUBLIC = re.compile(
    r"\b(INC|INCORPORATED|LLC|CORP|CORPORATION|LTD|PC|PLLC|POST|LEGION|AUXILIARY|CLUB|CHURCH|"
    r"FOUNDATION|ASSOCIATION|SOCIETY|BOOSTER|FRIENDS|CHAMBER|FRATERNITY|LAW OFFICE|"
    r"BENEVOLENT|BENELOVENT|UNION|MINISTRY|MINISTRIES|FEST|FESTIVAL|LITERATURE|FUND|"
    r"LIMITED LIABILITY|HOMEOWNERS|HOMEOWNER|HOA|ASSN|CONDOMINIUMS?|CONDO|APARTMENTS|"
    r"LP|L P|L L C|LLP|PARTNERS|PARTNERSHIP|REALTORS)\b|"
    # a veterans' post or club, not the Department or Secretary of Veterans Affairs
    r"\bVETERANS\b(?! AFFAIRS\b| ADMINISTRATION\b)|" + _NOT_A_GOVERNMENT_WORD + r"|"
    r"^(THE )?PARISH OF (ST|SAINT|OUR|THE)\b|^(THE )?CITY OF REFUGE\b|\bSTATE OF THE ART\b|"
    r"^(THE )?STATE OF GRACE\b"
)
# What a public body's name says about itself, read out before NOT_PUBLIC: CITY OF X, A
# MUNICIPAL CORPORATION is the city; ET AL adds parties, not a kind.
_PUBLIC_SELF = re.compile(
    r"\b(A|AN) (MUNICIPAL|PUBLIC|POLITICAL|QUASI MUNICIPAL) (CORPORATION|SUBDIVISION|BODY)\b.*$|"
    r"\b(A )?BODY (POLITIC|CORPORATE)\b.*$|\bET AL\b|\bETAL\b"
)
# A person surnamed Bank: BANK opens the string and a given name or an initial follows
# (BANK QUILLAN J, BANK QUILLAN & MARVA, BANK JOHN, BANK JOHN QUINCY), or a given name and an
# initial or a second given name come before it (JOHN A BANK, JOHN AND MARY BANK). BANK OF X
# and BANK OZK do not; a bare given name before BANK (LIBERTY BANK, STAR BANK) is a bank.
_BANK_SURNAME = re.compile(r"^BANK (?!OF\b)([A-Z]+)( [A-Z])?( (&|AND) ([A-Z]+))?( [A-Z])?$")
_GIVEN_BANK = re.compile(r"^([A-Z]+)( [A-Z])?(?: (?:&|AND) ([A-Z]+)( [A-Z])?)? BANK$")
_BANK_FORM = re.compile(r"\b(NA|N A|FSB|F S B|NATIONAL ASSOCIATION|OF)\b")
# In care of: C/O, C/0, C O, %
_CARE_OF = re.compile(r"\bC\s*/\s*[O0]\b.*$|\bC O (?=[A-Z]).*$|%.*$")
# An alias: DBA, D/B/A, AKA, FKA, T/A and the words, with or without a colon after.
# The matcher's own markers (resolve.ALIAS_MARK): NKA and TRADING AS too, read with the
# periods dropped (A.K.A. is AKA).
_ALIAS = re.compile(
    r"\s+\b(?:D\s*/?\s*B\s*/?\s*A|[AFN]\s*/?\s*K\s*/?\s*A|"
    r"T\s*/\s*A|DOING BUSINESS AS|(?:ALSO|FORMERLY|NOW) KNOWN AS|TRADING AS)\b(?:\s*:\s*|\s+)"
)


def org_role(raw: str | None) -> str | None:
    """'public' (a government or public body), 'bank' (a bank or other lender of deposits,
    the mortgage agencies) or None. Public is tried first: COUNTY LAND BANK is public. A string
    that prints aliases is the entity its first name is (CITY OF ZORVAN DBA ZORVAN GOLF CO is
    the city; ZORVAN PIZZA LLC DBA ZORVAN BANK is no bank)."""
    s = (raw or "").upper()
    s = _ALIAS.split(s)[0] if s.strip() else s
    # a tax bill sent in care of a bank names the owner, not the bank: drop c/o and (...) parts
    s = re.sub(r"\(.*?(\)|$)", " ", s.replace(".", ""))
    s = _CARE_OF.sub(" ", s)
    s = re.sub(r"[^A-Z0-9& ]+", " ", s)
    s = re.sub(r"\bCO (TRUSTEES?|TTEES?|TRS?)\b", r"CO\1", s)  # a co-trustee, no TRUST CO
    s = re.sub(r"\s+", " ", s).strip()
    pub = re.sub(r"\s+", " ", _PUBLIC_SELF.sub(" ", s)).strip()
    if _PUBLIC_CORP.search(pub) and not _LLC_OR_LP.search(pub):
        return "public"
    if PUBLIC.search(pub) and not NOT_PUBLIC.search(pub):
        return "public"
    if (m := _PLACE_BODY.match(pub)) and not NOT_PUBLIC.search(pub):
        from equity.matching.names import first_names

        if m.group(1) not in first_names():
            return "public"
    if PRIVATE_HOLDER.search(s):
        return None
    head = _ACTS_FOR.sub("", s).strip()
    if BANK.search(head) and not NOT_BANK.search(head) and not _bank_surname(head):
        return "bank"
    return None


def _bank_surname(s: str) -> bool:
    from equity.matching.names import first_names

    if _BANK_FORM.search(s):
        return False
    given = first_names()
    m = _BANK_SURNAME.match(s)
    if m and (m.group(2) or m.group(6) or m.group(1) in given or m.group(5) in given):
        return True
    words = s.split()
    if 2 <= len(words) <= 4 and words[0] == "BANK" and words[1] in given:
        return True  # BANK JOHN QUINCY
    g = _GIVEN_BANK.match(s)
    return bool(g and g.group(1) in given and (g.group(2) or (g.group(3) or "") in given))


def _matched_names(
    a_raw: str, b_raw: str, conversions: frozenset[tuple[str, frozenset[str]]] = frozenset()
) -> tuple[str, str]:
    """The two names that agreed, read out of strings that print aliases: the matcher keeps
    the whole string on an alias row (ZORVAN HERON LLC DBA QUELLIN TILE CO matched on ZORVAN
    HERON LLC), so the form and the weakness are read from the alias whose org_name is the
    other side's. Of aliases that agree, one that agrees in form too is read first (ZORVAN
    HERON INC AKA ZORVAN HERON LLC against ZORVAN HERON LLC is the LLC). A string is kept
    whole when no alias of it agrees."""
    a_parts = [p.strip() for p in _ALIAS.split(a_raw.upper().replace(".", "")) if p.strip()]
    b_parts = [p.strip() for p in _ALIAS.split(b_raw.upper().replace(".", "")) if p.strip()]
    a_parts, b_parts = a_parts or [a_raw], b_parts or [b_raw]
    if len(a_parts) == len(b_parts) == 1:
        return a_raw, b_raw
    agree = [
        (a, b)
        for a in a_parts
        for b in b_parts
        if (base := read_org(a).org_name_norm) and base == read_org(b).org_name_norm
    ]
    for a, b in agree:
        if not forms_conflict(a, b, conversions):
            return a, b
    return agree[0] if agree else (a_raw, b_raw)


def pair_forms_conflict(
    a_raw: str, b_raw: str, conversions: frozenset[tuple[str, frozenset[str]]] = frozenset()
) -> bool:
    """forms_conflict read on the two names that agreed (the alias whose org_name is the other
    side's), as org_pair_check reads it: what the matcher's company rules use."""
    return forms_conflict(*_matched_names(a_raw or "", b_raw or "", conversions), conversions)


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
    debtor_raw, owner_raw = debtor_raw or "", owner_raw or ""
    roles = tuple(sorted({r for r in (org_role(debtor_raw), org_role(owner_raw)) if r}))
    debtor_raw, owner_raw = _matched_names(debtor_raw, owner_raw, conversions)
    reasons: list[str] = []
    if forms_conflict(debtor_raw, owner_raw, conversions):
        reasons.append("forms_conflict")
    weak = weak_org_name(read_org(debtor_raw).org_name_norm or debtor_raw)
    if weak and not corroborated:
        reasons.append(f"weak_{weak}")
    out = "review" if decision == "auto" and reasons else decision
    return OrgCheck(out, tuple(reasons), roles)
