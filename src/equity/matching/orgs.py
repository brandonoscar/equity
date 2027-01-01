"""Deterministic first-pass classification of a raw party name: organization or unknown.

This never guesses that a name is a person. Anything without an organization marker is
'unknown' until Phase 3's parser decides with explicit rules.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

# Entity-form suffixes, longest first, normalized without punctuation.
_FORMS: tuple[tuple[str, str], ...] = (
    ("LIMITED LIABILITY COMPANY", "LLC"),
    ("LIMITED PARTNERSHIP", "LP"),
    ("PROFESSIONAL LIMITED LIABILITY COMPANY", "PLLC"),
    ("INCORPORATED", "INC"),
    ("CORPORATION", "CORP"),
    ("COMPANY", "CO"),
    ("LIMITED", "LTD"),
    ("PLLC", "PLLC"),
    ("LLLP", "LLLP"),
    ("LLC", "LLC"),
    ("LLP", "LLP"),
    ("INC", "INC"),
    ("CORP", "CORP"),
    ("LTD", "LTD"),
    ("LP", "LP"),
    ("PC", "PC"),
    ("PA", "PA"),
    ("NA", "NA"),
    ("CO", "CO"),
)
# Words that mark an organization anywhere in the name.
_ORG_WORDS = frozenset(
    {
        "BANK", "TRUST", "TRUSTEE", "TRUSTEES", "ASSOCIATION", "ASSN", "CHURCH", "UNIVERSITY",
        "COLLEGE", "BOARD", "COMMISSION", "COUNTY", "CITY", "TOWN", "STATE", "AUTHORITY",
        "DEPARTMENT", "DEPT", "HOLDINGS", "PROPERTIES", "PARTNERS", "PARTNERSHIP", "GROUP",
        "ENTERPRISES", "INVESTMENTS", "CREDIT", "UNION", "FOUNDATION", "MINISTRIES",
        "DEVELOPMENT", "REALTY", "ESTATE", "ESTATES", "FUND", "SERVICES", "MORTGAGE",
        "FINANCIAL", "CAPITAL", "LENDING", "HOMEOWNERS", "CONDOMINIUM", "UNITED", "AMERICA",
    }
)  # fmt: skip

_NONWORD = re.compile(r"[^A-Z0-9& ]+")
_SPACES = re.compile(r"\s+")


@dataclass(frozen=True)
class NameClass:
    party_kind: str  # 'org' | 'unknown'
    org_form: str | None
    org_name_norm: str | None


def clean(raw: str) -> str:
    """Uppercase, drop punctuation (so L.L.C. == LLC), collapse spaces."""
    text = raw.upper().replace(".", "")
    text = _NONWORD.sub(" ", text)
    return _SPACES.sub(" ", text).strip()


@lru_cache(maxsize=256)  # the matcher asks about one string several times in a row
def classify(raw: str) -> NameClass:
    text = clean(raw)
    if not text:
        return NameClass("unknown", None, None)
    for phrase, form in _FORMS:
        if text == phrase:
            continue
        if text.endswith(" " + phrase):
            base = text[: -len(phrase) - 1].strip()
            return NameClass("org", form, base or None)
    words = set(text.split())
    if words & _ORG_WORDS:
        return NameClass("org", None, text)
    return NameClass("unknown", None, None)


# How company forms are spelled in raw names beyond _FORMS, for reading stored raw names at
# match time (company_form). classify above stays as it is: adapters call it at load time,
# and a stored party_kind must mean the same thing for every load.
#   spaced letters  "X L L C", "X L.L.C.", "X I N C", "X P L L C" (the letters joined spell a
#                   form; three letters at least, so two initials "JOHN L P" stay a person)
#   other spellings LIMITED LIABILITY CO, LTD LIABILITY CO, LC, PLC, CHARTERED / CHTD,
#                   and a form followed by its state or a
#                   tag ("SMITH LLC A TEXAS LLC", "SMITH LLC ET AL", "SMITH & JONES PA TR": a
#                   firm as trustee is still a firm). Two spaced letters
#                   (L C, P C) are left out: SMITH JOHN L C may be a person's initials.
_SPACED = re.compile(r"(?<![A-Z0-9])((?:[A-Z] ){2,}[A-Z])(?![A-Z0-9])")
_SPACED_FORMS = frozenset({"LLC", "LLP", "LLLP", "PLLC", "INC", "PLC", "LTD", "CORP"})
_MORE_FORMS: tuple[tuple[str, str], ...] = (
    ("LIMITED LIABILITY CO", "LLC"),
    ("LTD LIABILITY COMPANY", "LLC"),
    ("LTD LIABILITY CO", "LLC"),
    ("LIMITED LIABILITY PARTNERSHIP", "LLP"),
    ("PROFESSIONAL CORPORATION", "PC"),
    ("PROFESSIONAL ASSOCIATION", "PA"),
    ("CHARTERED", "CHTD"),
    ("CHTD", "CHTD"),
    ("PLC", "PLC"),
    ("LC", "LC"),
)
# Words after a company form that do not end the company's name: "SMITH LLC A TEXAS LLC",
# "SMITH INC ET AL", "SMITH LLC DBA ..." (an alias is split before this is asked).
_AFTER_FORM = re.compile(
    r"\s+(?:(?:A|AN)\s+[A-Z]+(?:\s+[A-Z]+)?\s+(?:LLC|CORP|CORPORATION|LIMITED LIABILITY "
    r"COMPANY|COMPANY|LP|LTD|INC)|ET\s*AL|ETAL|TRS?|TRUSTEES?|TTEES?|AS\s+TRUSTEES?|COTRUSTEE)$"
)


def _join(run: str) -> str:
    """The run's last letters joined, where they spell a form: 'X L L C' -> 'X LLC'."""
    letters = run.split()
    for k in range(len(letters), 2, -1):
        if "".join(letters[-k:]) in _SPACED_FORMS:
            return " ".join([*letters[:-k], "".join(letters[-k:])])
    return run


def join_spaced_forms(text: str) -> str:
    """'SMITH L L C' -> 'SMITH LLC'. Only runs of single letters that end in a company form."""
    return _SPACED.sub(lambda m: _join(m.group(1)), text)


# CO before a trustee's word is a co-trustee, a person: "SMITH JOHN L CO TR", "CO-TRUSTEES".
_CO_TRUSTEE = re.compile(r"\bCO\s*(?:TRS?|TRUSTEES?|TTEES?|TRSTEES?)\b")


@lru_cache(maxsize=256)
def company_form(raw: str) -> str | None:
    """The company form a raw name ends in (LLC, INC, PC ...), read as classify does plus the
    spellings above; None for a name with no form at its end."""
    text = _CO_TRUSTEE.sub("COTRUSTEE", join_spaced_forms(clean(raw)))
    text = _AFTER_FORM.sub("", text)
    for phrase, form in _MORE_FORMS:  # first: LTD LIABILITY CO is an LLC, not a CO
        if text != phrase and text.endswith(" " + phrase):
            return form
    return classify(text).org_form


def read_org(raw: str) -> NameClass:
    """classify for a stored raw name at match time, with the spellings company_form reads:
    'SMITH L L C' -> org, form LLC, org_name_norm SMITH (as classify gives for 'SMITH LLC').
    Anything company_form finds no form in is classified as before."""
    form = company_form(raw)
    if form is None:
        return classify(raw)
    text = _AFTER_FORM.sub("", _CO_TRUSTEE.sub("COTRUSTEE", join_spaced_forms(clean(raw))))
    for phrase, f in _MORE_FORMS:
        if text != phrase and text.endswith(" " + phrase):
            return NameClass("org", f, text[: -len(phrase) - 1].strip() or None)
    return classify(text)
