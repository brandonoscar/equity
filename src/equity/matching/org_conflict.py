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
# forms of two kinds are two kinds of entity. CO and LTD name no kind of their own (Texas
# LTDs are partnerships, elsewhere corporations or LLCs): each is a kind by itself, so SMITH
# CO and SMITH LLC conflict, as two registrations would.
FAMILY: dict[str, str] = {
        "LLC": "llc", "LC": "llc", "PLLC": "pllc",
        "INC": "corp", "CORP": "corp",
        "PC": "professional_corp", "PA": "professional_corp", "CHTD": "professional_corp",
        "PLC": "plc",
        "LP": "partnership", "LLP": "llp", "LLLP": "lllp",
        "CO": "company", "LTD": "limited",
        "NA": "bank",
}  # fmt: skip


def form_family(form: str | None) -> str | None:
    return FAMILY.get(form or "")


def base_and_family(raw: str) -> tuple[str | None, str | None]:
    """(org_name, form kind) of a raw name, read as at match time (orgs.read_org)."""
    c = read_org(raw)
    return c.org_name_norm, form_family(c.org_form)


def forms_conflict(
    a_raw: str, b_raw: str, conversions: frozenset[tuple[str, frozenset[str]]] = frozenset()
) -> bool:
    """Both names print a legal form and the forms are of different kinds, and no registry
    shows one entity that carried both (conversions: (org_name, {kind, kind}))."""
    a_base, a_fam = base_and_family(a_raw)
    b_base, b_fam = base_and_family(b_raw)
    if a_fam is None or b_fam is None or a_fam == b_fam:
        return False
    base = a_base if a_base == b_base else None
    return not (base and (base, frozenset({a_fam, b_fam})) in conversions)


def conversions_from_history(
    rows: Iterable[tuple[str, str]],
) -> frozenset[tuple[str, frozenset[str]]]:
    """(org_name, {kind, kind}) for each registered entity whose names over time (rows of
    (entity id, name), e.g. ny.sos.name_history) print one org_name with forms of two kinds:
    SMITH INC that became SMITH LLC."""
    seen: dict[tuple[str, str], set[str]] = {}
    for sos_id, name in rows:
        base, fam = base_and_family(name or "")
        if base and fam:
            seen.setdefault((sos_id, base), set()).add(fam)
    out: set[tuple[str, frozenset[str]]] = set()
    for (_sid, base), fams in seen.items():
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
    ]
)
# fmt: on


def distinctive_words(org_name: str | None) -> list[str]:
    """The words of an org_name that say which company it is: not GENERIC, not a number, two
    letters or more."""
    words = re.findall(r"[A-Z0-9]+", (org_name or "").upper())
    return [w for w in words if w not in GENERIC and len(w) >= 2 and not w.isdigit()]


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
    r"\b(HOUSING|PORT|TRANSIT|REDEVELOPMENT|AIRPORT|TURNPIKE|WATER|SEWER|PARKING|"
    r"SEWER AND WATER|WATER AND SEWER) AUTHORITY\b|"
    r"\b(SCHOOL|SANITARY|WATER|FIRE|IRRIGATION|UTILITY|LIBRARY|HOSPITAL|PARK) DISTRICT$|"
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
    r"LIMITED LIABILITY)\b|"
    r"^(THE )?PARISH OF (ST|SAINT|OUR|THE)\b"
)


def org_role(raw: str | None) -> str | None:
    """'public' (a government or public body), 'bank' (a bank or other lender of deposits,
    the mortgage agencies) or None. Public is tried first: COUNTY LAND BANK is public."""
    # a tax bill sent in care of a bank names the owner, not the bank: drop c/o and (...) parts
    s = re.sub(r"\(.*?(\)|$)|\bC\s*/\s*O\b.*$", " ", (raw or "").upper().replace(".", ""))
    s = re.sub(r"[^A-Z0-9& ]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    if PUBLIC.search(s) and not NOT_PUBLIC.search(s):
        return "public"
    if BANK.search(s) and not NOT_BANK.search(s):
        return "bank"
    return None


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
    reasons: list[str] = []
    if forms_conflict(debtor_raw, owner_raw, conversions):
        reasons.append("forms_conflict")
    weak = weak_org_name(read_org(debtor_raw).org_name_norm or debtor_raw)
    if weak and not corroborated:
        reasons.append(f"weak_{weak}")
    roles = tuple(sorted({r for r in (org_role(debtor_raw), org_role(owner_raw)) if r}))
    out = "review" if decision == "auto" and reasons else decision
    return OrgCheck(out, tuple(reasons), roles)
