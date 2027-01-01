"""The people inside an owner-name string, so a debtor's own name can meet it.

Owner rolls print several owners and trusts in one string. A name key is the set of a
name's words, so "SMITH JOHN A & JANE B" (words A B JANE JOHN SMITH) never equals the debtor
"JOHN A SMITH" (A JOHN SMITH). owner_name_variants splits such strings deterministically:

  joint   "SMITH JOHN A & JANE B"   -> "SMITH JOHN A", "SMITH JANE B"
          "JOHN A & JANE B SMITH"   -> "JOHN A SMITH", "JANE B SMITH"
          "SMITH JOHN & DOE JANE"   -> "SMITH JOHN", "DOE JANE"
          The shared surname is carried over only when one part is a bare first name (one
          or two words, the second a single letter: 'JANE', 'JANE B'). Rolls print either
          LAST FIRST ("SMITH JOHN A & JANE B": the surname is the first word) or FIRST LAST
          ("JOHN A & JANE B SMITH": the last word); which is told from which part is bare.
  trust   "JOHN A SMITH REVOCABLE TRUST", "SMITH JOHN A TR", "SMITH JOHN A TRUSTEE",
          "JOHN SMITH LIVING TRUST DTD 01/02/2003" -> "JOHN A SMITH" / "SMITH JOHN A" ...
          the settlor's (or trustee's) own name; "SMITH FAMILY TRUST" names no person.

Tenancy and marital tags (ET UX, ET VIR, ET AL, JTWROS, JT TEN, TEN COM, H/W, L/E, LIFE
ESTATE, C/O; Ohio rolls' closing SURV and S&T, Virginia rolls' R/S) are dropped from the
name first. They are kept, not lost: tenancy_tag reads the form of ownership a string states
(TENANCY, strongest first) and matches carry it as owner_tenancy, so entireties, survivorship
and life-estate parcels can be flagged.
A part keeps only if it has at least two words. Names that
split into nothing new give no variants. A business name (one that ends in an entity form
such as LLC or INC, or carries an organization word other than a trust's) is never split:
"SMITH & JONES LLC" names no person. Pure string rules, no lookup tables of people.

Debtor names (debtor_name_variants) also print aliases, each the same debtor:

  alias   "JOHN SMITH DBA SMITH PLUMBING"  -> "JOHN SMITH", "SMITH PLUMBING"
          "JOHN SMITH AKA JACK SMITH", "ACME INC FKA ACME LLC", "T/A", "D/B/A", "N/K/A"
          A sole proprietor's trade name is the person's own debt; each part is then split
          like an owner string ("JOHN & JANE SMITH DBA ..." -> both people, kind 'joint').
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from decimal import Decimal
from functools import cache, lru_cache
from multiprocessing import get_context
from pathlib import Path
from typing import Any

from equity.matching.name_order import PARTICLES, Order, surname
from equity.matching.orgs import _ORG_WORDS, classify, company_form

# How many recent strings the steps below remember. Reading one name asks for the same cleaned
# string several times (is it a company, is it an estate, who is in it), so a few are enough:
# this is about not repeating a step within a name, not about keeping every name.
REMEMBER = 256

TAGS = re.compile(
    r"\b(ET\s*UX|ETUX|ET\s*VIR|ETVIR|ET\s*AL|ETAL|JTWROS|JT\s*TEN|JTRS|TEN\s*COM|TEN\s*ENT|"
    r"H/W|W/H|L/E|LIFE\s+ESTATE|LIFE\s+EST|C/O|ATTN|DECD|DEC'D|DECEASED|HEIRS|"
    r"[AL]?SURV|SURVIVORSHIP|S&T|R/S)\b"
)
# Forms of ownership an owner string can state, strongest first: (tag, pattern). A string
# that states several gets the first. 'spouses' says the owners are married without naming
# the form (H/W, ET UX); entireties and community property depend on the state, so the tag is
# what the record says, not a conclusion.
TENANCY: tuple[tuple[str, str], ...] = (
    ("entireties", r"\b(TEN\s*ENT|TBE|T/E|TENANTS?\s+BY\s+(THE\s+)?ENTIRET(Y|IES))\b"),
    ("joint_survivorship", r"\b(JTWROS|JT\s*TEN|JTRS|JT\s*WROS|WROS|JOINT\s+TENANTS?|"
                           r"SURV|SURVIVORSHIP|R/S)\b"),
    ("in_common", r"\b(TEN\s*COM|TIC|TENANTS?\s+IN\s+COMMON)\b"),
    ("life_estate", r"\b(L/E|LIFE\s+ESTATE|LIFE\s+EST|LIFE\s+TENANT)\b"),
    ("community", r"\b(COMMUNITY\s+PROPERTY|COMM\s+PROP)\b"),
    ("spouses", r"\b(H/W|W/H|H&W|ET\s*UX|ETUX|ET\s*VIR|ETVIR|HUSBAND\s+(AND|&)\s+WIFE|"
                r"HUSB\s*(AND|&)\s*WIFE|HIS\s+WIFE|HER\s+HUSBAND|MARRIED)\b"),
)  # fmt: skip
_TENANCY = [(tag, re.compile(pat)) for tag, pat in TENANCY]


def tenancy_tag(raw: str | None) -> str | None:
    """The form of ownership an owner string states, or None when it states none."""
    s = (raw or "").upper()
    return next((tag for tag, pat in _TENANCY if pat.search(s)), None)


# A share of the title an owner string states: "50%", "1/2 INT", "UND 1/3", "UNDIV 25%".
# A fraction needs INT/INTEREST/SH/SHARE after it or UND/UNDIV/UNDIVIDED before it, so a date
# ("DTD 01/02/2003") is never a share.
_SHARE_PCT = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,4})?)\s*(?:%|PCT\b|PERCENT\b)")
_SHARE_FRAC = re.compile(
    r"(?:\bUND(?:IV(?:IDED)?)?\.?\s+(\d{1,3})\s*/\s*(\d{1,3})\b"
    r"|(?<![\d/])(\d{1,3})\s*/\s*(\d{1,3})\s*(?:INT|INTEREST|SH|SHARE)\b)"
)


def stated_share(raw: str | None) -> Decimal | None:
    """The percent of the title an owner string states (0 < share <= 100), or None."""
    s = (raw or "").upper()
    m = _SHARE_FRAC.search(s)
    if m:
        num, den = (int(g) for g in (m.group(1, 2) if m.group(1) else m.group(3, 4)))
        pct = (Decimal(100) * num / den).quantize(Decimal("0.0001")) if den else None
    else:
        p = _SHARE_PCT.search(s)
        pct = Decimal(p.group(1)) if p else None
    return pct if pct is not None and 0 < pct <= 100 else None


def vesting_form(raw: str | None) -> str:
    """How an owner string says title is held (VOCABULARIES[title_vesting.tenancy_form]): the
    tenancy it states (tenancy_tag), else company, estate or trust by its words, else
    'unknown'. A single plain name is 'unknown', not 'sole': rolls often print only the first
    owner."""
    tag = tenancy_tag(raw)
    if tag:
        return tag
    name = _clean_stored(raw or "")
    if not name:
        return "unknown"
    if _business(name):
        return "company"
    text = re.sub(r"\bLIFE\s+EST(ATE)?\b|\bREAL\s+ESTATE\b", " ", (raw or "").upper())
    if _STORED_ESTATE.search(text):  # the raw string: cleaning takes DECEASED and HEIRS out
        return "estate"
    if _STORED_TRUST.search(name):
        return "trust"
    return "unknown"


# The marks load time reads, kept as they were when tenancy_form was first stored: words added
# to ESTATE_MARK and TRUST_MARK for match time (HEIR, a misspelt TRSUT) must not change what a
# reload stores (the Westchester notices of pendency: 2,145 HEIR names would have moved from
# 'unknown' to 'estate').
_STORED_ESTATE = re.compile(r"\b(ESTATE|EST|DECEASED|DECD|DEC'D|HEIRS)\b")
_STORED_TRUST = re.compile(r"\b(TRUST|TR|TRS|TRUSTEE|TRUSTEES|TTEE|TTEES|TRST)\b")


# Words that make a string a trust and are not part of the person's name.
TRUST_WORDS = {
    "TRUST", "TR", "TRS", "TRST", "TRSUT", "TRUSTEE", "TRUSTEES", "TTEE", "TTEES", "TRSTE",
    "REVOCABLE", "IRREVOCABLE", "REV", "IRREV", "LIVING", "LIV", "FAMILY", "FAM",
    "DECLARATION", "DECL", "AGREEMENT", "AGMT", "DTD", "DATED", "UA", "UAD", "UTD", "UDT",
    "THE", "OF", "FBO", "SURVIVORS", "SURVIVOR", "SEPARATE", "PROPERTY", "JOINT",
    "MARITAL", "BYPASS", "EXEMPT", "QTIP", "GST", "ESTATE", "EST", "NO", "NUMBER", "1", "2",
}  # fmt: skip
# An estate (a deceased owner or debtor): "ESTATE OF JOHN SMITH", "SMITH JOHN EST", "JOHN SMITH
# DECEASED", "HEIRS OF JOHN SMITH". A life estate is a tenancy and REAL ESTATE a business word,
# neither an estate.
# HEIR and a closing DEC ("SMITH JOHN HEIR", "SMITH, JOHN (DEC)") mark one too; DEC elsewhere is
# left alone (a month: _clean has already taken out the dates it opens).
ESTATE_MARK = re.compile(r"\b(ESTATE|EST|DECEASED|DECD|DEC'D|HEIRS|HEIR)\b|\bDEC\W*$")
ESTATE_WORDS = {"ESTATE", "EST", "OF", "THE", "HEIRS", "HEIR", "UNKNOWN", "DECEASED", "DECD",
                "DEC"}  # fmt: skip
TRUST_MARK = re.compile(r"\b(TRUST|TR|TRS|TRUSTEE|TRUSTEES|TTEE|TTEES|TRST|TRSUT)\b")
SPLIT = re.compile(r"\s*(?:&|\bAND\b|/|;|\+)\s*")
SUFFIX = {"JR", "SR", "II", "III", "IV", "V", "2ND", "3RD"}
# Organization words that make a name a business; a trust's or an estate's words do not
# (they name the settlor or the deceased).
BUSINESS_WORDS = _ORG_WORDS - {"TRUST", "TRUSTEE", "TRUSTEES", "ESTATE", "ESTATES"}
# Alias markers between two names of one debtor (D.B.A. is read as DBA).
ALIAS = re.compile(
    r"\s*\b(?:D\s*/\s*B\s*/\s*A|DBA|A\s*/\s*K\s*/\s*A|AKA|F\s*/\s*K\s*/\s*A|FKA|"
    r"N\s*/\s*K\s*/\s*A|NKA|T\s*/\s*A|DOING\s+BUSINESS\s+AS|ALSO\s+KNOWN\s+AS|"
    r"FORMERLY\s+KNOWN\s+AS|NOW\s+KNOWN\s+AS|TRADING\s+AS)\b\s*"
)


def _clean_stored(raw: str) -> str:
    """The cleaning load time does (ingest's vesting_form), kept as it was: a stored
    tenancy_form must mean the same thing for every load."""
    s = TAGS.sub(" ", raw.upper())
    s = re.sub(r"\bU\s*/\s*[AD](\s*/\s*[AT])?\b", " ", s)  # U/A, U/D, U/D/T (under agreement)
    s = re.sub(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b", " ", s)  # trust dates
    s = re.sub(r"[^A-Z0-9&/;+ ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


# What a party signs as, not who it is: read out of the people a string names (match time
# only; load time keeps the string as it is). "SMITH JOHN, INDIVIDUALLY AND ATTORNEY IN FACT",
# "SMITH JOHN, ESTATE, DECEASED, BY INDEPENDENT EXECUTOR", "SMITH JOHN SUCCESSOR TRUSTEE".
ROLES = re.compile(
    # ITS / HIS / HER only after BY ('BY HIS POA'): elsewhere HER is a surname (ZORVAN MAI HER)
    r"\b(?:(?<=\bBY\s)(?:ITS|HIS|HER)\s+)?(?:AS\s+)?(?:ATTORNEY\s+IN\s+FACT|AIF|POA)\b|"
    r"\bNOT\s+INDIVIDUALLY(?:\s+BUT(?:\s+AS)?)?\b|\bINDIVIDUALLY\b|\bSUCCESSOR\b|"
    r"\b(?:BY\s+)?(?:AS\s+)?(?:INDEPENDENT\s+|INDEP\s+|CO\s+)?(?:EXECUTOR|EXECUTRIX|EXEC|"
    r"ADMINISTRATOR|ADMINISTRATRIX|ADMR|ADMX|ADM|PERSONAL\s+REPRESENTATIVE|PR)\b(?:\s+O[FD]\b)?|"
    r"\b(?:BY\s+)?SOLE\s+BENEFICIARY\b|\bA\s*/\s*F\s*/\s*A\b|\bAS\s+AMENDED\b|"
    # BY only before what a party signs as, or closing the string (SMITH JOHN, BY TRUSTEE);
    # elsewhere it is part of a name (FLOWERS BY JANE). TOD only closing it, and not right
    # after & or AND: TOD is a given name too (SMITH TOD A; ZORVAN MARY & TOD is Mary and Tod).
    r"\bBY\b(?=\s+(?:ITS\s+|HIS\s+|HER\s+)?(?:AS\s+)?(?:CO\s+)?(?:TRUSTEES?|TTEES?|TRS?|ATTORNEY|AGENT|"
    r"GUARDIAN|CONSERVATOR|AIF|POA)\b)|\bBY\W*$|(?<![&/+;])(?<![&/+;]\s)(?<!\bAND\s)\bTOD\W*$|"
    r"\b(?:AS\s+)?JT\s+TEN(?:ANTS?|A)?\b"
)
# A fiduciary capacity among ROLES: the party signs for someone else (an estate's executor,
# administrator or personal representative; an agent under a power of attorney), so it is not
# personally the debtor or owner. Unless the string also says INDIVIDUALLY, the name read out
# of it takes a kind the matcher caps at review (resolve.py caps 'estate' and 'trust'; there
# is no kind of its own for a fiduciary): 'estate' for an estate's representative, 'trust' for
# an attorney in fact (a fiduciary like a trustee).
_FOR_ESTATE = re.compile(r"\b(?:EXECUTOR|EXECUTRIX|EXEC|ADMINISTRATOR|ADMINISTRATRIX|ADMR|ADMX|"
                         r"ADM|PERSONAL\s+REPRESENTATIVE|PR)\b")  # fmt: skip
_FOR_AGENT = re.compile(r"\b(?:ATTORNEY\s+IN\s+FACT|AIF|POA)\b")
# BY before the agent ('SMITH JOHN BY AIF', 'SMITH JOHN BY HIS POA'): the name is the principal.
_BY_AGENT = re.compile(
    r"\bBY\s+(?:ITS\s+|HIS\s+|HER\s+)?(?:AS\s+)?(?:ATTORNEY\s+IN\s+FACT|AIF|POA)\b"
)


# The role words that should send a name to the reader at match time, beside resolve.py's
# VARIANT_MARK and ALIAS_MARK, which miss them: 'SMITH JOHN -HEIR', 'SMITH JOHN DEC', 'SMITH
# JOHN TOD', 'SMITH JOHN BY AIF', 'SMITH JOHN INDIVIDUALLY', 'SMITH JOHN SUCCESSOR TRUSTEE',
# 'SMITH JOHN EXEC', 'SMITH JOHN ATTORNEY-IN-FACT'. resolve.py does not read it yet (a line for
# its owner: NAME_MARK = VARIANT_MARK + "|" + ALIAS_MARK + "|" + names.ROLE_MARK). Some words
# are kept though they have a second sense, because the reader guards each: POA is also a
# property owners' association and EXEC, ADM, ADMINISTRATOR and SUCCESSOR open or close
# offices and trade names (QUELLIN RIDGE POA, ZORVAN TOWNSHIP EXEC, EXEC QUELLIN LIMO): a role
# read out of a name with no census given name gives nothing (_no_given_name). A closing TOD
# right after a full word may be a middle name (QUELLIN JOHN TOD): that name is capped at
# review (_MIDDLE_TOD); after a middle initial it is transfer on death.
ROLE_MARK = (r"\bHEIRS?\b|\bDEC\b|\bTOD\b|\bAIF\b|\bPOA\b|\bINDIVIDUALLY\b|\bSUCCESSOR\b"
             r"|\bEXEC(UTOR|UTRIX)?\b|\bADMINISTRAT(OR|RIX)\b|\bADM\b|\bPERSONAL REPRESENTATIVE\b"
             r"|\bATTORNEY[\s-]+IN[\s-]+FACT\b")  # fmt: skip

_OFFICE = re.compile(r"\s*ADMINISTRATOR\b")


@lru_cache(maxsize=REMEMBER)
def _role_spans(s: str) -> tuple[re.Match[str], ...]:
    """The ROLES in s, except an ADMINISTRATOR opening it ("ADMINISTRATOR OF VETERANS AFFAIRS"
    is the office itself; "EXEC OF ESTATE MARY SMITH" opens with a role)."""
    return tuple(m for m in ROLES.finditer(s) if not (m.start() == 0 and _OFFICE.match(m.group(0))))


def _roles(s: str) -> str:
    """s with ROLES read out (_role_spans)."""
    for m in reversed(_role_spans(s)):
        s = f"{s[: m.start()]} {s[m.end() :]}"
    return s


def _fiduciary(s: str) -> str | None:
    """The capped kind for a party s prints in a fiduciary capacity (_FOR_ESTATE, _FOR_AGENT,
    NOT INDIVIDUALLY), or None: no such role, or the party also signs INDIVIDUALLY. A closing
    TOD after a full word is capped too (_MIDDLE_TOD): it may be a middle name, and a name
    with a full middle name dropped is no surer than one with an extra middle initial."""
    roles = " ".join(m.group(0) for m in _role_spans(s))
    if _FOR_ESTATE.search(roles):
        return "estate" if not re.search(r"(?<!NOT )\bINDIVIDUALLY\b", roles) else None
    if re.search(r"\bNOT INDIVIDUALLY\b", roles):
        return "trust"  # signs only for someone else
    if re.search(r"\bINDIVIDUALLY\b", roles):
        return None
    if _FOR_AGENT.search(roles) or ("TOD" in roles.split() and _MIDDLE_TOD.search(s)):
        return "trust"  # an agent; or the principal, when only BY AIF is printed (_principal)
    return None


# A closing TOD right after a given name (QUELLIN JOHN TOD): Tod may be the middle name. After
# a middle initial (QUELLIN JOHN A TOD) it is read as transfer on death, as hand labels do.
_MIDDLE_TOD = re.compile(r"\b[A-Z]{2,}\s+TOD\W*$")


# What else a name can print beside the principal who signs BY AIF: a capacity of its own
# ('ZORVAN JOHN AS AGENT BY POA', 'ZORVAN JOHN GUARDIAN BY POA').
_CAPACITY = frozenset({
    "AS", "AGENT", "AGT", "GUARDIAN", "GDN", "CONSERVATOR", "ATTORNEY", "ATTY", "BY", "FOR",
    "NOT", "NOMINEE", "RECEIVER", "CUSTODIAN", "BEHALF", "OF",
})  # fmt: skip


def _principal(s: str, name: str) -> bool:
    """True when s signs BY AIF (BY POA, BY HIS ATTORNEY IN FACT) and the name read out of it
    is that one principal, the party itself: no other agent role, no & / AND ; + (a name after
    one may be the agent's), no capacity word (_CAPACITY) and not two people (_two_people)."""
    roles = " ".join(m.group(0) for m in _role_spans(s))
    if not _BY_AGENT.search(roles) or _FOR_AGENT.search(_BY_AGENT.sub(" ", roles)):
        return False
    if "TOD" in roles.split() or "NOT INDIVIDUALLY" in roles or SPLIT.search(name):
        return False
    words = name.split()
    return _enough(words) and not set(words) & _CAPACITY and not _two_people(words)


def _two_people(words: list[str]) -> bool:
    """Two people's names run together, as a role read out can leave them ('QUELLIN MARY
    ZORVAN JOHN BY AIF', 'QUELLIN MARY, ZORVAN JOHN, EXEC'): four words or more (initials,
    suffixes and particles aside), with two census first names (first_names) and a word
    between them that is no given name."""
    plain = [w for w in words if len(w) > 1 and w not in SUFFIX and w not in PARTICLES]
    if len(plain) < 4:
        return False
    fn, given = first_names(), given_names()
    at = [i for i, w in enumerate(plain) if w in fn]
    return any(plain[k] not in given for i in at for j in at if j > i for k in range(i + 1, j))


# The role words with a second sense: POA (not after BY) is also a property owners'
# association; EXEC, ADM, ADMINISTRATOR ... and SUCCESSOR open or close offices and firms.
_TWO_SENSES = re.compile(
    r"(?<!BY )(?<!BY HIS )(?<!BY HER )(?<!BY ITS )(?<!BY AS )\bPOA\b|\bSUCCESSOR\b|"
    + _FOR_ESTATE.pattern
)


def _no_given_name(s: str, name: str) -> bool:
    """True when a role word with a second sense (_TWO_SENSES) is read out of s and the name
    left holds no census given name (given_names): 'QUELLIN RIDGE POA' (an owners'
    association), 'ZORVAN TOWNSHIP EXEC', 'EXEC QUELLIN LIMO', 'SUCCESSOR AGENCY TO ...' are
    offices and firms, not people. There the word is no evidence of a person."""
    roles = " ".join(m.group(0) for m in _role_spans(s))
    if not _TWO_SENSES.search(roles):
        return False
    given = given_names()
    return not any(len(w) > 1 and w in given for w in name.split())


# Words that name nobody when deciding whether a role sits between two people (_glued).
_FILLER = re.compile(r"^(?:AS|BY|ITS|HIS|HER|FOR|\d+)$")
_SEPARATOR = re.compile(r"^(?:[&/;+]|AND)$")


def _glued(raw: str) -> bool:
    """True when a role (ROLES) or an estate's mark (ESTATE_MARK, HEIR OF) is printed between
    two people with no & / AND between them: 'SMITH JOHN EXECUTOR JONES MARY', 'JONES MARY BY
    SMITH JOHN AIF', 'SMITH JOHN, HEIR OF JONES MARY'. Reading the role out would glue the two
    into one made-up person; such a string gives no variant (the raw string matches as it is,
    as on main). A trustee's OF ('SMITH JOHN TRUSTEE OF THE JONES TRUST') parts two renderings
    and is no glue."""
    text = re.sub(r"\bLIFE\s+EST(ATE)?\b|\bREAL\s+ESTATE\b", " ", raw.upper())
    text = re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9&/;+' ]+", " ", text)).strip()
    text = re.sub(r"\s*([&/;+])\s*", r" \1 ", text)
    marks = [(m.start(), m.end()) for m in _role_spans(text)]
    marks += [(m.start(), m.end()) for m in ESTATE_MARK.finditer(text)]
    if marks and re.search(r"\bBY\b", text):  # BY between two people, when a role is printed
        marks += [(m.start(), m.end()) for m in re.finditer(r"\bBY\b", text)]
    if not marks:
        return False
    seps = [(m.start(), m.end()) for m in _TRUSTEE_OF.finditer(text)]
    # each word: 'n' a name word, 'm' in a mark, 's' a separator, 'f' a filler
    kinds = []
    for w in re.finditer(r"\S+", text):
        a = w.start()
        if any(x <= a < y for x, y in seps) or _SEPARATOR.match(w.group(0)):
            kinds.append("s")
        elif any(x <= a < y for x, y in marks):
            kinds.append("m")
        elif (_FILLER.match(w.group(0)) or w.group(0) in TRUST_WORDS
              or w.group(0) in ESTATE_WORDS or TAGS.fullmatch(w.group(0))):  # fmt: skip
            kinds.append("f")
        else:
            kinds.append("n")
    # a run of marks and fillers that holds a mark, with a name word on each side
    seq = re.sub(r"f", "", "".join(kinds))
    return bool(re.search(r"nm+n", seq))


# A trustee's own name, then the trust's ("SMITH JOHN TRUSTEE OF THE SMITH FAMILY TRUST",
# "SMITH JOHN TRUSTEE OF THE ROBERT & ANN JONES TRUST"): two renderings, read apart; a trust
# name that only repeats the trustee's words names nobody new.
_TRUSTEE_OF = re.compile(r"\b(?:AS\s+)?(TRUSTEES?|TTEES?|TRS?)\s+OF\s+(?:THE\s+)?")
_OF_TRUST = "0OFTRUST0"  # where _trust parts a trustee from the trust's name (no word prints it)
# Business words a company's name can print without a legal form (SMITH SAND & GRAVEL, J & W
# TRUCKING, ACME REAL ESTATE): match time only, so load-time readings stay as they are. Each
# was checked against the local stored person names (docs/name_reading.md): none is a
# surname or given name there often enough to matter.
MATCH_BUSINESS_WORDS = frozenset({
    "TRUCKING", "EXCAVATING", "EXCAVATION", "GRAVEL", "AGGREGATE", "AGGREGATES", "TIMBER",
    "MATERIAL", "MATERIALS", "RENTALS", "CONSTRUCTION", "ROOFING", "CLEANING", "WELDING",
    "REPAIR", "SERVICE", "VULCANIZING", "CEMENT", "PRODUCTS", "FARMS", "PTNS", "PTNRP", "PTNR",
    "PTNSHP", "BLDR", "BLDRS", "BUILDERS", "BUILDS", "RENOVATIONS", "LEASING", "TEXTILE",
    "APPAREL", "HOSPITAL", "CLINIC", "MINISTRY", "RAILROAD", "QUARRIES", "QUARRY", "MINING",
    "CAFE", "RESOURCES", "ROYALTIES", "PRESBYTERIAN", "METHODIST", "BAPTIST", "WESLEYAN",
    "LUTHERAN", "EPISCOPAL", "MASJID", "UNIV", "WILDLIFE", "PARTICIPATION", "CORPORATION",
    "TRIBES", "TRIBE",
})  # fmt: skip
_MATCH_BUSINESS = re.compile(
    r"(?<!LIFE )\bREAL\s+ESTATE\b|\bSECRETARY\s+OF\b|\bURBAN\s+DEVELOP|"
    r"\bFREDDIE\s+MAC\b|\bFANNIE\s+MAE\b|\bORDER\s+OF\b|"
    r"\bSERIES\s+[0-9IVX]+\b.*\bTRUST\b|\bREDI\s*MIX\b|\bREADY\s*MIX\b|"
    r"(?:&|\bAND\b)\s*SONS\b"  # ZORVAN MARK & SONS: a firm
)
# A closing L P: a limited partnership, or a person's two initials. After a census first name
# it is the initials (QUELLIN JOHN L P, as orgs.join_spaced_forms keeps 'JOHN L P' a person);
# elsewhere, like a MATCH_BUSINESS_WORDS word, it makes a company only where the string does
# not read as people (_reads_as_people).
_LP = re.compile(r"\bL\s+P\s*$")


def _lp(words: list[str]) -> bool:
    """words close in L P that are no person's two initials (_LP)."""
    if not _LP.search(" ".join(words)):
        return False
    return not (len(words) >= 3 and words[-3] in first_names())


def _trade(words: list[str]) -> bool:
    return bool(set(words) & MATCH_BUSINESS_WORDS) or _lp(words)


def _reads_as_people(text: str) -> bool:
    """A joint of people whose names hold a trade word or a closing L P ('QUARRY QUELLIN &
    MARY', 'ZORVAN JOHN BAPTIST & MARY', 'ZORVAN MARY & QUELLIN L P'): two parts or more, a
    census first name among them, and every trade word inside a full name (not a bare given
    name, with a word beside it that is no trade word) that is not the surname a FIRST LAST
    string shares ('JOHN & MARY ZORBEK FARMS': the trade word closes the last part after bare
    given names). 'ZORBEK SAND & GRAVEL', 'J & W TRUCKING', 'ZORBEK WELDING AND REPAIR
    SERVICE' and 'ZORBEK & PELLMOR RENTALS' are companies. In doubt, the people are read."""
    parts = [p.split() for p in SPLIT.split(text) if p.strip()]
    if len(parts) < 2:
        return False
    fn = first_names()
    if not any(len(w) > 1 and w in fn and w not in MATCH_BUSINESS_WORDS for p in parts for w in p):
        return False
    lp = {"L", "P"}
    for i, p in enumerate(parts):
        if not _trade(p):
            continue
        rest = [w for w in p if w not in MATCH_BUSINESS_WORDS and w not in lp]
        if len(p) < 2 or _bare(p) or not any(len(w) > 1 for w in rest):
            return False
        if _lp(p) and set(rest) & TRUST_WORDS:
            return False  # QUELLIN FAMILY L P: a family partnership, not initials
        if i == len(parts) - 1 and all(_bare(q) for q in parts[:-1]):
            # FIRST LAST: the trade word would be every person's surname. People only when
            # each given name before it is a census first name and the last part holds one
            # trade word ('JOHN & MARY QUARRY'; not 'JOHN & MARY ZORBEK FARMS PTNS')
            given = all(any(len(w) > 1 and w in fn for w in q) for q in parts[:-1])
            if not given or len(set(p) & MATCH_BUSINESS_WORDS) + _lp(p) > 1:
                return False
    return True


def _name_key(s: str) -> str:
    """The matcher's name_key (resolve.py's macro): distinct words, sorted, STOP left out."""
    from equity.matching.resolve import STOP

    words = re.sub(r"[^A-Z0-9]+", " ", s.upper()).split()
    return " ".join(sorted({w for w in words if w not in STOP}))


@lru_cache(maxsize=REMEMBER)
def _undouble(raw: str) -> str:
    """One copy of a name that a site printed twice: its sort form and its display form in
    one cell ("SMITH, JOHN A JOHN A SMITH", "SMITH JOHN TRUST SMITH JOHN TRUST"). Words are
    compared without punctuation; the string is returned as it is when no copy repeats."""
    toks = raw.split()
    bare = [re.sub(r"[^A-Z0-9&/;+]+", "", t.upper()) for t in toks]
    n = len(bare)
    if n >= 2 and n % 2 == 0 and bare[: n // 2] == bare[n // 2 :]:
        return " ".join(toks[: n // 2])
    for k in range(1, n // 2):  # SURNAME, REST REST SURNAME: the surname opens and closes it
        mid = bare[k : n - k]
        h = len(mid) // 2
        if bare[:k] == bare[n - k :] and h and len(mid) % 2 == 0 and mid[:h] == mid[h:]:
            return " ".join(toks[: k + h])
    return raw


@lru_cache(maxsize=REMEMBER)
def _clean(raw: str) -> str:
    s = TAGS.sub(" ", raw.upper())
    s = re.sub(r"\bU\s*/\s*[ADT](\s*/\s*[ADT]){0,2}\b", " ", s)  # U/A, U/D/T, U/T/A, U/A/D
    s = re.sub(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b", " ", s)  # trust dates
    s = re.sub(
        r"\b(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC)[A-Z]*\.?\s+\d{1,2}"
        r"(ST|ND|RD|TH)?,?\s+\d{4}\b",
        " ",
        s,
    )  # JAN 23, 2020
    # a share of the title (stated_share reads it from the raw string): 5/6 INT, UND 1/2
    s = re.sub(r"\b\d{1,3}\s*/\s*\d{1,3}\s*(INT|INTEREST)\b|\bUND(IV(IDED)?)?\b", " ", s)
    s = re.sub(r"[^A-Z0-9&/;+ ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


# A surname then a comma before the first given name: 'JAMES, MARY', 'VAN DYKE, JOHN'.
_COMMA_FIRST = re.compile(r"^\s*(?:(?:" + "|".join(sorted(PARTICLES)) + r")\s+){0,2}[A-Z'-]+\s*,")


def _enough(words: list[str]) -> bool:
    """A person's name needs two different words beside its suffix ('SMITH SMITH' is one)."""
    return len({w for w in words if w not in SUFFIX}) >= 2


def _bare(words: list[str]) -> bool:
    """A first name alone: 'JANE', 'JANE B', or 'B JANE' where JANE is a census first name.
    An initial and any other word is a full name: 'J ZORVAN' is J. Zorvan, and so is 'S KIM':
    a word that is as often a surname as a first name (common_surnames) reads as the surname."""
    core = [w for w in words if w not in SUFFIX]
    if len(core) == 1:
        return True
    if len(core) != 2:
        return False
    if len(core[1]) == 1:
        return True
    return len(core[0]) == 1 and core[1] in first_names() and core[1] not in common_surnames()


def _words(name: str) -> frozenset[str]:
    path = Path(__file__).parent / "data" / name
    return frozenset(w.strip() for w in path.read_text(encoding="utf-8").splitlines()
                     if w.strip() and not w.startswith("#"))  # fmt: skip


@cache
def first_names() -> frozenset[str]:
    """The first names in the 1990 Census lists (data/first_names_1990.txt) that are not
    more often a surname (data/surnames_1990.txt: JACKSON, WILLIAMS, TAYLOR): a word that
    tells which end of a name is the given name."""
    return _words("first_names_1990.txt") - _words("surnames_1990.txt")


@cache
def given_names() -> frozenset[str]:
    """Every first name in the 1990 Census lists (data/first_names_1990.txt), surnames too
    (JAMES): a word that may be a person's given name."""
    return _words("first_names_1990.txt")


@cache
def common_surnames() -> frozenset[str]:
    """Census first names that are also among the 300 most common surnames (JAMES, THOMAS,
    HENRY; data/first_and_surnames_1990.txt): an opening that shows no order by itself."""
    return _words("first_and_surnames_1990.txt")


def _printed_order(words: list[str]) -> Order | None:
    """The order one full name shows by itself: a first name at one end and not the other
    ('JOHN SMITH' first_last, 'SMITH JOHN A' last_first; initials and suffixes aside)."""
    plain = [w for w in words if w not in SUFFIX]
    if len(plain) >= 3 and len(plain[-1]) == 1 and len(plain[-2]) > 1:
        return "last_first"  # SMITH JOHN K: a middle initial closes only a LAST FIRST name
    if plain and plain[0] in PARTICLES:
        return "last_first"  # VAN ZORVAN PIETERS: a particle opens a surname, not a given name
    core = [w for w in plain if len(w) > 1]
    if len(core) < 2:
        return None
    fn = first_names()
    a, b = core[0] in fn, core[-1] in fn
    if b and not a:
        return "last_first"
    # FIRST LAST only on strong evidence: a first name opens it that is not also a common
    # surname. JAMES DEVONTELL is as often the surname JAMES and a given name the census
    # lists lack; JOHN ZORVAN is John Zorvan.
    return "first_last" if a and not b and core[0] not in common_surnames() else None


def _joint(name: str, order: Order | None = None) -> list[str]:
    """Split a joint owner string into full names. order: the source's word order
    (name_order.source_order), used only where the string itself leaves it open."""
    parts = [
        q for q in ([w for w in p.split() if not w.isdigit()] for p in SPLIT.split(name)) if q
    ]  # fmt: skip  (a share '5/6' or a house number names nobody)
    if len(parts) < 2:
        return []
    out: list[list[str]] = []
    first, last = parts[0], parts[-1]
    core_last = [w for w in last if w not in SUFFIX]
    # 'R & S SMITH': an initial and a surname close a FIRST LAST string ('JANE B' does not)
    initial_surname = len(core_last) == 2 and len(core_last[0]) == 1 < len(core_last[1])
    if not _bare(first) and all(_bare(p) for p in parts[1:]):
        # 'SMITH JOHN A & JANE B': LAST FIRST, the surname opens the first part (VAN DYKE
        # JOHN & MARY -> VAN DYKE MARY). 'JOHN SMITH & JANE': FIRST LAST -> JANE SMITH, when
        # the source prints FIRST LAST or, for a source whose order is not measured, when the
        # part shows it (a first name opens it and none closes it). A measured order wins over
        # the string: a LAST FIRST roll prints JAMES DEVONTE (surname JAMES, a given name
        # the census lists lack) as often as a FIRST LAST one prints JAMES SMITH.
        shown = order or _printed_order(first) or "last_first"
        sur = surname(first, shown)
        if all(len(w) == 1 for w in sur):
            out = [first]  # no surname of one letter ('V I P SMITH & JONES')
        elif shown == "last_first":
            out = [first] + [[*sur, *p] for p in parts[1:]]
        else:
            out = [first] + [[*p, *sur] for p in parts[1:]]
    elif ((not _bare(last) or initial_surname) and any(w not in SUFFIX for w in last)
          and all(_bare(p) for p in parts[:-1])):  # fmt: skip
        # FIRST LAST: 'JOHN A & JANE B SMITH' -> the surname closes the last part
        # (JOHN & MARY VAN DYKE -> JOHN VAN DYKE).
        sur = surname(last, "first_last")
        out = [[*p, *sur] for p in parts[:-1]] + [last]
    elif all(not _bare(p) for p in parts):
        out = parts  # every part a full name already
    names = [" ".join(p) for p in out if _enough(p)]
    return names


def _apart(name: str) -> list[str]:
    """A cleaned name's words, with & / ; + as words of their own ('SMITH/EST' -> SMITH / EST)."""
    return re.sub(r"\s*([&/;+])\s*", r" \1 ", name).split()


def _people(name: str, order: Order | None) -> list[str]:
    """The people a trust's or an estate's cleaned name prints. A slash between two full
    renderings of the same people ('SMITH JOHN & MARY TRUSTEES/JOHN & MARY SMITH REV TRUST')
    parts them; a slash between two first names ('SMITH JOHN/MARY') is an and."""
    if _OF_TRUST in name.split():  # the trust a trustee signs for (_trust)
        head, _, tail = name.partition(_OF_TRUST)
        # a trust's name that only repeats the trustee's words ('SMITH MARY ANN TRUSTEE OF THE
        # MARY ANN', a trust named for its trustee) or is one word ('SMITH JOHN TRUSTEE OF THE
        # JONES FAMILY TRUST': a family's name) adds nobody
        if set(tail.split()) <= set(head.split()) or len(tail.split()) < 2:
            return _people(head.strip(), order)
        name = f"{head.strip()} / {tail.strip()}"
    if ";" in name:  # 'X FAMILY TRUST;;;X PAUL J TRUSTEE': each rendering on its own
        segs = [x.strip() for x in name.split(";") if x.strip()]
        return list(dict.fromkeys(n for seg in segs for n in _people(seg, order)))
    segs = [x.strip() for x in name.split("/") if x.strip()]
    # a lone word that the other renderings already print is their surname again ('... /
    # TRUSTEES OF THE SMITH FAMILY TRUST' leaves SMITH): it adds nobody
    segs = [x for x in segs if not _bare(x.split())
            or not set(x.split()) <= {w for y in segs if y != x for w in y.split()}]  # fmt: skip
    # A later printed rendering is kept even when its words are a subset of an earlier one
    # ('SMITH JOHN A TR / SMITH JOHN'): it keys differently and may be another person.
    if (len(segs) > 1 and all(not _bare(x.split()) for x in segs)) or (
            len(segs) == 1 and segs[0] != name.strip()):  # fmt: skip
        found = [n for seg in segs for n in _people(seg, order)]
        return list(dict.fromkeys(found))
    joint = _joint(name, order)
    if joint:
        return joint
    parts = [p.split() for p in SPLIT.split(name) if p.strip()]
    if len(parts) > 1:  # never join several parts into one made-up name
        return [" ".join(p) for p in parts if _enough(p)]
    one = parts[0] if parts else []
    return [" ".join(one)] if _enough(one) else []


def _estate(raw: str, order: Order | None = None) -> list[str] | None:
    """The deceased named by an estate's string, or None when it is not an estate."""
    text = re.sub(r"\bLIFE\s+EST(ATE)?\b|\bREAL\s+ESTATE\b", " ", raw.upper())
    if not ESTATE_MARK.search(text):
        return None
    return _people(" ".join(w for w in _apart(_clean(text)) if w not in ESTATE_WORDS), order)


def _trust(name: str, order: Order | None = None) -> list[str] | None:
    """The person names inside a trust's name, or None when the string is not a trust."""
    if not TRUST_MARK.search(name):
        return None
    name = re.sub(r"\bCO\s*(TRS?|TRUSTEES?|TTEES?)\b", r"\1", name)  # CO TR: a co-trustee
    name = re.sub(r"\bREAL\s+ESTATE\b", " ", name)  # what the trust holds, not a name
    m = _TRUSTEE_OF.search(name)
    if m and _enough(name[: m.start()].split()):
        name = f"{name[: m.start()]} {m.group(1)} {_OF_TRUST} {name[m.end() :]}"
    kept = " ".join(w for w in _apart(name) if w not in TRUST_WORDS and not w.isdigit())
    return _people(kept, order)


def owner_name_variants(raw: str | None, order: Order | None = None) -> list[tuple[str, str]]:
    """(name, kind) for each person inside an owner string: kind 'joint' (one of several
    owners printed together), 'trust' (the settlor or trustee of a trust) or 'estate' (the
    deceased of an estate). Empty when the string is one plain name or names no person.
    order: the source's word order (name_order.source_order), where it is measured."""
    if not raw:
        return []
    if is_company(raw):
        return []
    plain = re.sub(r"\s+", " ", _clean(raw)).strip()
    raw = _undouble(raw)
    if _glued(raw):  # a role printed between two people: no variant (_glued)
        return []
    signed = _roles(_clean(raw))  # read out what the party signs as (ROLES)
    name = re.sub(
        r"\s+", " ", re.sub(r"^\s*(?:[&/;+]|AND\b)|(?:[&/;+]|\bAND)\s*$", " ", signed)
    ).strip()
    if not name:
        return []
    cleaned = _clean(raw)
    if _no_given_name(cleaned, name):  # a role word with no person beside it (_no_given_name)
        return []
    if _role_spans(cleaned) and any(_two_people(p.split()) for p in SPLIT.split(name)):
        return []  # reading the role out would glue two people into one (_two_people)
    if _COMMA_FIRST.match(raw.upper()):
        order = "last_first"  # 'JAMES, DEVONTELL & MARY': the comma closes the surname
    found: list[tuple[str, str]] = []
    deceased = _estate(_roles(raw.upper()), order)
    settlors = _trust(name, order)
    if deceased is not None:  # an estate: the deceased ('ESTATE OF JOHN SMITH')
        found += [(n, "estate") for n in deceased]
    elif settlors is not None:  # a trust: its settlors (both, for 'JOHN & JANE SMITH TRUST')
        found += [(n, "trust") for n in settlors]
    else:
        found += [(n, "joint") for n in _joint(name, order)]
    # One person, once role words or a second copy are out: an alias, when the matcher would
    # key it differently from the raw string (a plain name printed twice keys the same: it
    # stays as it is, with no variant).
    one = not SPLIT.search(name) and _enough(name.split())
    if not found and one and _name_key(name) != _name_key(raw):
        found = [(name, "alias")]
    capped = _fiduciary(cleaned)  # signs for someone else: never a plain alias or joint
    if capped == "trust" and _principal(cleaned, name):
        capped = None  # 'SMITH JOHN BY AIF': John signs through his agent, and is the party
    if capped:
        found = [(n, capped if kind in ("alias", "joint") else kind) for n, kind in found]
    seen: set[str] = set()
    out = []
    for n, kind in found:
        key = " ".join(sorted(set(n.split())))
        # An estate's deceased is kept even when the cleaned string is the bare name
        # ("JOHN SMITH DECEASED"): the printed string's own key carries the marker.
        if company_form(n) not in (None, "NA") or _business(n):
            continue  # a company printed beside people ('ZORVAN MARK LLC BY AIF/QUELLIN MARY')
        if n and (n != plain or kind == "estate") and key not in seen:
            seen.add(key)
            out.append((n, kind))
    return out


def _business(name: str) -> bool:
    """An entity-form name (LLC, INC, ...) or one with an organization word, unless that word
    is a trust's: a trust names its settlor. As at load time (ingest's vesting_form): keep it
    as it is, so a stored tenancy_form means the same thing for every load."""
    c = classify(name)
    return c.org_form is not None or bool(set(name.split()) & BUSINESS_WORDS)


@lru_cache(maxsize=REMEMBER)
def is_company(raw: str) -> bool:
    """_business, also reading the company forms load time misses (orgs.company_form):
    'SMITH L L C', 'SMITH L.L.C.', 'SMITH LTD LIABILITY CO', 'SMITH LLC A TEXAS LLC'. For
    reading stored raw names at match time: a company is never split into people."""
    form = company_form(raw)
    if form == "NA" and not _BANKISH.search(raw.upper()):
        form = None  # 'ZORVAN DAVID K AND QUEL NA TRUSTEE': NA a co-trustee's given name
    if form is not None or _business(_clean(raw)):
        return True
    text = _roles(_clean(_undouble(raw)))
    text = re.sub(r"\bCO\s*(TRS?|TRUSTEES?|TTEES?)\b", r"\1", text)  # CO TR: a co-trustee
    m = _TRUSTEE_OF.search(text)  # the trust a trustee signs for is not the trustee's name
    if m and _enough(text[: m.start()].split()):
        text = text[: m.start()]
    if company_form(text) not in (None, "NA"):  # SMITH JONES PC AIF
        return True
    # "QUARRY, JOHN Q": a surname that is a trade word, printed SURNAME, GIVEN NAME. The
    # word counts only elsewhere ("QUARRY, JOHN" stays a person).
    m = re.match(r"\s*([A-Z]+)\s*,\s*([A-Z]+)\b", raw.upper())
    if m and m.group(2) in first_names():
        text = text.split(" ", 1)[1] if " " in text else ""
    if _MATCH_BUSINESS.search(text):
        return True
    return _trade(text.split()) and not _reads_as_people(text)


# What a national association's name holds beside its N.A.
_BANKISH = re.compile(r"BANK|BANCORP|NATIONAL|\bASS(?:OCIATIO)?N\b|SAVINGS|\bFSB\b|\bTRUST\s+CO")


def debtor_name_variants(raw: str | None, order: Order | None = None) -> list[tuple[str, str]]:
    """(name, kind) for each name inside a debtor string: kind 'alias' (a DBA, AKA or FKA
    name of the same debtor, a person or a business) or, as for owners, 'joint' and 'trust'.
    Empty when the string is one plain name."""
    if not raw:
        return []
    # D.B.A. / A.K.A. -> DBA / AKA; any other period separates words ("J.SMITH").
    text = re.sub(r"\b([A-Z])\.\s?([A-Z])\.\s?([A-Z])\b\.?", r"\1\2\3", _undouble(raw).upper())
    text = text.replace(".", " ")
    parts = [p for p in (_clean(x) for x in ALIAS.split(text)) if p]
    if len(parts) < 2:
        return owner_name_variants(raw, order)
    found: list[tuple[str, str]] = []
    for part in parts:
        split = owner_name_variants(part, order)
        if split:
            found += split
        elif not SPLIT.search(part):
            found.append((part, "alias"))
    whole = _clean(text)
    seen: set[str] = set()
    out = []
    for n, kind in found:
        key = " ".join(sorted(set(n.split())))
        if n != whole and key not in seen:
            seen.add(key)
            out.append((n, kind))
    return out


def variant_rows(raws: Sequence[str]) -> list[tuple[str, str, str, str, str]]:
    """(raw name, variant, kind, party_kind, org_name_norm) for each name inside each raw
    string (debtor_name_variants), in the order given. A business alias keeps its org name
    (orgs.classify); every other name is a person's."""
    out = []
    for raw in raws:
        for variant, kind in debtor_name_variants(raw):
            c = classify(variant) if kind == "alias" else None
            org = c.org_name_norm if c is not None and c.party_kind == "org" else None
            out.append((raw, variant, kind, "org" if org else "person", org or ""))
    return out


# variant_rows_all: a list shorter than SHARE_FROM is read here, because starting the other
# processes takes about as long as reading it; a longer one is cut into pieces of SHARE.
SHARE_FROM = 20_000
SHARE = 5_000


def variant_rows_all(
    raws: Sequence[str], workers: int | None = None
) -> Iterator[tuple[str, str, str, str, str]]:
    """variant_rows for a long list, shared among the machine's cores (workers: how many). The
    rows and their order do not depend on how many there are. The other processes are started
    fresh, not forked: a fork of a process with DuckDB's threads running can hang."""
    n = workers if workers is not None else (os.cpu_count() or 1)
    if n < 2 or len(raws) < SHARE_FROM:
        yield from variant_rows(raws)
        return
    pieces = [raws[i : i + SHARE] for i in range(0, len(raws), SHARE)]
    with ProcessPoolExecutor(min(n, len(pieces)), mp_context=get_context("spawn")) as pool:
        for rows in pool.map(variant_rows, pieces):
            yield from rows


# Trust facts an owner string prints (docs/definitions.md "Trust facts"): what the string says
# about a trust, read only where it is printed, never inferred. Bump the version when a pattern
# changes (the search index's trust_facts table carries it).
TRUST_FACTS_VERSION = "1"
# Revocability, as printed. REV alone is also an abbreviation of Reverend, so it counts only
# right before a word of a trust's name (REV LIV TR, REV TRUST); the other forms are
# unambiguous. IRREVOCABLE is tried first (REVOCABLE never matches inside it: no word break).
TRUST_REVOCABILITY: tuple[tuple[str, str], ...] = (
    ("irrevocable", r"\b(IRREVOCABLE|IRREVOC|IRREV)\b"),
    ("revocable", r"\b(REVOCABLE|REVOC)\b|\bREV\b(?=\s+(LIV|LIVING|TR|TRS|TRST|TRUST|FAM|"
                  r"FAMILY)\b)"),
)  # fmt: skip
_REVOCABILITY = [(v, re.compile(p)) for v, p in TRUST_REVOCABILITY]
# Words that only a trust's own name carries before TR or TRST ("SMITH FAMILY REV TR"): there
# the abbreviation is the trust's name, elsewhere ("SMITH JOHN A TR") it may be the trustee.
_NAME_QUALIFIERS = {"REVOCABLE", "IRREVOCABLE", "REVOC", "IRREVOC", "REV", "IRREV", "LIVING",
                    "LIV", "FAMILY", "FAM"}  # fmt: skip
_TRUST_END = re.compile(r"\b(TRUST|TRST|TR)\b")
# A trust number printed right after the trust word ("LAND TRUST NO 1234", "TRUST #5").
_TRUST_NO = re.compile(r"(?:\s+(?:NO\.?|NUMBER)\s*|\s*#\s*)\d[0-9A-Z-]*\b")
# TRUST followed by one of these names a company (BANK & TRUST CO, WILMINGTON TRUST NA).
_COMPANY_AFTER = {"CO", "COMPANY", "CORP", "CORPORATION", "INC", "BANK", "NA", "N",
                  "NATIONAL", "LLC", "LTD", "ASSOCIATION", "ASSN", "FSB", "SERVICES", "SVCS",
                  "GROUP"}  # fmt: skip
# Where a trust's printed name can start: after a comma, semicolon or bracket, after "TRUSTEE
# OF" (and TTEE, TR, TRS ... OF, FOR, UNDER), after C/O, FBO, U/A, or a date marker.
_NAME_START = re.compile(
    r"[,;()]|\bC\s*/\s*O\b|\bFBO\b|\bU\s*/\s*[AD](\s*/\s*[ADT])?\b|\b(DTD|DATED)\b|"
    r"\b(AS\s+)?(TRUSTEES?|TTEES?|TRSTEES?|TRSTE|TRS|TR)\s+(OF|FOR|UNDER)\b"
)
_LEADING = re.compile(r"^(?:[\s&+/.-]|AND\b|\d{1,2}\s*[/-]\s*\d{1,2}\s*[/-]\s*\d{2,4}\b)+")
_MONTHS = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6, "JUL": 7, "AUG": 8,
           "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}  # fmt: skip
# A trust's date: a marker (DTD, DATED, U/A, U/A/D, UAD, UTD, UDT, U/D, U/D/T), optionally
# DTD or DATED again, then a date as month/day/year or "MONTH DAY, YEAR".
_TRUST_DATE = re.compile(
    r"\b(?:DTD|DATED|U\s*/\s*[AD](?:\s*/\s*[ADT])?|UAD|UTD|UDT|UA)\b\.?\s*(?:(?:DTD|DATED)\b\.?\s*)?"
    r"(?:(?P<m>\d{1,2})\s*[/-]\s*(?P<d>\d{1,2})\s*[/-]\s*(?P<y>\d{4}|\d{2})\b"
    r"|(?P<mon>JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]*\.?\s+(?P<md>\d{1,2})"
    r"(?:ST|ND|RD|TH)?,?\s+(?P<my>\d{4})\b)"
)


def _trust_date(m: re.Match[str]) -> tuple[str, date | None]:
    """The printed date and, when it prints a four-digit year and is a real day, that date.
    A two-digit year prints no century, so it gives no date (the text is kept)."""
    if m.group("mon"):
        y, mo, d = m.group("my"), _MONTHS[m.group("mon")], int(m.group("md"))
        text = m.group(0)[m.start("mon") - m.start(0) :]
    else:
        y, mo, d = m.group("y"), int(m.group("m")), int(m.group("d"))
        text = m.group(0)[m.start("m") - m.start(0) :]
    when = None
    if len(y) == 4:
        try:
            when = date(int(y), mo, d)
        except ValueError:
            when = None
    return text.strip(), when


def _trust_names(s: str) -> list[str]:
    """Each trust name the string prints, as printed: from where the name can start
    (_NAME_START, or after the previous name) to the trust word and any trust number."""
    out: list[str] = []
    floor = 0
    for m in _TRUST_END.finditer(s):
        before = s[: m.start()].split()
        prev = before[-1] if before else ""
        after = s[m.end() :].split()
        if m.group(1) != "TRUST" and prev not in _NAME_QUALIFIERS:
            continue  # TR, TRST: the trustee's mark unless a trust's name word comes first
        if prev in ("&", "AND") or (after and after[0].strip(".,") in _COMPANY_AFTER):
            continue  # BANK & TRUST, TRUST COMPANY: a company's name
        if prev == "OF" and len(before) >= 2 and before[-2] == "DEED":
            continue  # DEED OF TRUST: a document
        end = m.end()
        num = _TRUST_NO.match(s, end)
        if num:
            end = num.end()
        start = max([floor, *(x.end() for x in _NAME_START.finditer(s, floor, m.start()))])
        name = _LEADING.sub("", s[start:end]).strip()
        words = re.findall(r"[A-Z0-9]+", name)
        if any(w not in TRUST_WORDS for w in words):  # names something beyond trust words
            out.append(name)
        floor = end
    return out


def trust_facts(raw: str | None) -> list[dict[str, Any]]:
    """The trust facts an owner string prints, each {fact, value, value_date, printed}:
    trust_name (the trust's printed name), trust_revocability (revocable or irrevocable, as
    printed) and trust_date (the date after DTD, DATED, U/A ...; value_date only when the
    year has four digits). Upper case, spaces collapsed. Empty when the string is not a
    trust's (no TRUST, TR, TRUSTEE, TTEE ...) or prints none of them: nothing is inferred."""
    s = re.sub(r"\s+", " ", (raw or "").upper()).strip()
    if not s or not TRUST_MARK.search(s):
        return []
    out: list[dict[str, Any]] = []
    for name in _trust_names(s):
        out.append({"fact": "trust_name", "value": name, "value_date": None, "printed": name})
    for value, pat in _REVOCABILITY:
        hit = pat.search(s)
        if hit:
            out.append({"fact": "trust_revocability", "value": value, "value_date": None,
                        "printed": hit.group(0)})  # fmt: skip
    for m in _TRUST_DATE.finditer(s):
        text, when = _trust_date(m)
        out.append({"fact": "trust_date", "value": when.isoformat() if when else text,
                    "value_date": when, "printed": m.group(0).strip()})  # fmt: skip
    return out
