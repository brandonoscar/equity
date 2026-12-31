"""Other ways a searched name may be written, by fixed rules (no model): search tries each as
well as the name as typed, and says on the hit which one matched and how.

The index keeps names by the matcher's name_key, which splits a word at every character that
is not A-Z or 0-9: O'BRIEN is the two words O and BRIEN, L.L.C. the three letters L, L and C
(kept once: C L), MUÑOZ the words MU and OZ. A record written OBRIEN, LLC or MUNOZ then has a
different key. name_key stays as it is, because the matcher links records by it: these rules
work on the question instead, so they need no new column and no new index.

  rule          the record is written                                      score
  accent        without the accents (MUNOZ for MUÑOZ), or with them         0.97
  joined_word   as one word, or as two (OBRIEN, O'BRIEN; VAN DYKE)          0.96
  company_form  with the same legal form in other words (LLC, L.L.C.,       0.96
                LIMITED LIABILITY COMPANY)
  abbreviation  with a word cut short or in full (WM, PROPS, MGMT, 1ST)     0.93
  nickname      with an equivalent given name (BILL, WILLIAM)               0.90
  other_form    the same words under another legal form, which may well     0.80
                be another company (ACME LLC, ACME INC)
  fewer_words   without a middle word, of three or four typed               0.74

Each extra word in the record costs 0.05, at most two; an initial typed for a middle name costs
0.05; every change made to the name after the first costs 0.03; and several changes go by the
name of the least certain. No rule makes a record the same person: these are search results.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from itertools import combinations

ACCENT, JOINED, FORM, SHORT, NICK = (
    "accent", "joined_word", "company_form", "abbreviation", "nickname")  # fmt: skip
OTHER_FORM, FEWER = "other_form", "fewer_words"
SCORES = {ACCENT: 0.97, JOINED: 0.96, FORM: 0.96, SHORT: 0.93, NICK: 0.90,
          OTHER_FORM: 0.80, FEWER: 0.74}  # fmt: skip
EXTRA_WORD = 0.05
EXTRA_CHANGE = 0.03
MAX_ACCENTS = 64  # accented spellings looked up
MAX_WORDS = 12  # a longer name (a pasted paragraph) is searched as typed only

# Letters NFKD does not take apart.
LETTERS = str.maketrans({"Ø": "O", "Ł": "L", "Đ": "D", "Ð": "D", "Æ": "AE", "Œ": "OE",
                         "ß": "SS", "ẞ": "SS", "Þ": "TH"})  # fmt: skip
# Letters an accent can sit on in the names of the records (MUÑOZ, JOSÉ, GONÇALVES).
ACCENTED = "AEIOUNC"

# Starts of surnames written both joined and apart.
PREFIXES = ("DELLA", "DELA", "VANDER", "VANDEN", "FITZ", "MAC", "VAN", "VON", "DEL", "DER",
            "DES", "LOS", "LAS", "SAN", "MC", "DE", "DI", "DA", "DU", "LA", "LE", "LO", "EL",
            "AL", "ST", "O", "D", "L")  # fmt: skip
# Two such starts in a row: DE LA CRUZ, VAN DER BERG.
DOUBLE = ("DE LA", "DE LOS", "DE LAS", "VAN DER", "VAN DEN", "VAN DE", "VON DER")

# Words records cut short, each with its full forms.
_SHORT = {
    # given names, as clerks wrote them
    "WM": "WILLIAM", "CHAS": "CHARLES", "GEO": "GEORGE", "THOS": "THOMAS", "JAS": "JAMES",
    "ROBT": "ROBERT", "JOS": "JOSEPH", "EDW": "EDWARD", "BENJ": "BENJAMIN", "SAML": "SAMUEL",
    "DANL": "DANIEL", "RICHD": "RICHARD", "FREDK": "FREDERICK", "ALEX": "ALEXANDER",
    "MARGT": "MARGARET", "ELIZ": "ELIZABETH", "KATH": "KATHERINE", "PATK": "PATRICK",
    "ANDW": "ANDREW", "NATHL": "NATHANIEL", "STEPH": "STEPHEN", "MICHL": "MICHAEL",
    # companies
    "ASSOC": "ASSOCIATES ASSOCIATION", "ASSN": "ASSOCIATION", "BLDG": "BUILDING",
    "BLDRS": "BUILDERS", "BROS": "BROTHERS", "CONST": "CONSTRUCTION", "CTR": "CENTER",
    "DEPT": "DEPARTMENT", "DEV": "DEVELOPMENT", "DIST": "DISTRIBUTING DISTRICT",
    "ENT": "ENTERPRISES ENTERPRISE", "ENTPR": "ENTERPRISES", "EQUIP": "EQUIPMENT",
    "FIN": "FINANCIAL FINANCE", "FDN": "FOUNDATION", "GRP": "GROUP", "HLDG": "HOLDING",
    "HLDGS": "HOLDINGS", "HOSP": "HOSPITAL", "INS": "INSURANCE", "INTL": "INTERNATIONAL",
    "INV": "INVESTMENTS INVESTMENT", "INVS": "INVESTMENTS", "MFG": "MANUFACTURING",
    "MGMT": "MANAGEMENT", "MGT": "MANAGEMENT", "MTG": "MORTGAGE", "NATL": "NATIONAL",
    "PROP": "PROPERTY PROPERTIES", "PROPS": "PROPERTIES", "PTNRS": "PARTNERS",
    "PTRS": "PARTNERS", "RLTY": "REALTY", "SVC": "SERVICE", "SVCS": "SERVICES",
    "SVGS": "SAVINGS", "TECH": "TECHNOLOGIES TECHNOLOGY", "UNIV": "UNIVERSITY",
    # places and numbers
    "MT": "MOUNT", "FT": "FORT",
    "1ST": "FIRST", "2ND": "SECOND", "3RD": "THIRD", "4TH": "FOURTH", "5TH": "FIFTH",
}  # fmt: skip


def _both_ways() -> dict[str, tuple[str, ...]]:
    out: dict[str, set[str]] = {"SAINT": {"ST"}, "ST": {"SAINT"}}
    for short, longs in _SHORT.items():
        for long_ in longs.split():
            out.setdefault(short, set()).add(long_)
            out.setdefault(long_, set()).add(short)
    return {k: tuple(sorted(v)) for k, v in out.items()}


SHORTENED = _both_ways()

# Legal forms: the class of every way of writing them, as words of a name_key (which has
# dropped CO, a stop word, and repeated letters: L.L.C. is C L).
FORM_WORDS = frozenset(("LLC", "LIMITED", "LIABILITY", "COMPANY", "INC", "INCORPORATED",
                        "CORP", "CORPORATION", "LTD", "LP", "LLP", "PARTNERSHIP", "LC",
                        "INCORP", "PLLC", "PC", "PROFESSIONAL"))  # fmt: skip
_DOTTED = re.compile(r"\b(?:[A-Z]\s?\.\s?){1,4}[A-Z]\b(?!['-])\.?")
_SPACED_FORM = re.compile(r"\b(L L C|L L P|P L L C|L P|P C|L C)\s*$")
_FORMS = (
    ("PLLC", ({"PLLC"}, {"PROFESSIONAL", "LIMITED", "LIABILITY", "COMPANY"}, {"C", "L", "P"})),
    ("LLC", ({"LLC"}, {"LC"}, {"LIMITED", "LIABILITY", "COMPANY"}, {"LIMITED", "LIABILITY"},
             {"C", "L"})),
    ("LLP", ({"LLP"}, {"LIMITED", "LIABILITY", "PARTNERSHIP"})),
    ("LP", ({"LP"}, {"LIMITED", "PARTNERSHIP"}, {"L", "P"})),
    ("PC", ({"PC"}, {"PROFESSIONAL", "CORPORATION"}, {"PROFESSIONAL", "CORP"}, {"C", "P"})),
    ("CORP", ({"CORP"}, {"CORPORATION"})),
    ("INC", ({"INC"}, {"INCORPORATED"}, {"INCORP"})),
    ("LTD", ({"LTD"}, {"LIMITED"}, {"LIMITED", "COMPANY"}, {"COMPANY", "LTD"})),
    ("CO", ({"COMPANY"},)),
)  # fmt: skip


@dataclass(frozen=True)
class Reading:
    """One other way the name's words may stand in a record: the words, the rule that gave
    them ("" for the words as typed), and what was changed."""

    words: tuple[str, ...]
    rule: str = ""
    change: str = ""

    @property
    def key(self) -> str:
        return " ".join(sorted(set(self.words)))


def fold(name: str) -> str:
    """Upper case without accents: MUÑOZ -> MUNOZ. A curly apostrophe reads as a straight one."""
    s = unicodedata.normalize("NFKD", name.replace("\u2019", "'").replace("`", "'"))
    s = "".join(c for c in s if not unicodedata.combining(c)).upper()
    return s.translate(LETTERS)


def undot(name: str, stop: frozenset[str] = frozenset()) -> str:
    """Dotted initials as one word (L.L.C. -> LLC, N.A. -> NA), as company names print them,
    and a legal form spelled in letters at the end (ACME L L C). Initials that would spell a
    word name_key drops (`stop`: J.R. as JR) stay initials, or the name would lose them."""

    def close(m: re.Match[str]) -> str:
        word = re.sub(r"[^A-Z]", "", m[0])
        return m[0] if word in stop else word + " "

    s = _DOTTED.sub(close, name)
    return _SPACED_FORM.sub(lambda m: m[1].replace(" ", ""), s.strip())


def tokens(name: str, stop: frozenset[str]) -> list[str]:
    """The words name_key would keep, in the order printed."""
    return [w for w in re.split(r"[^A-Z0-9]+", name.upper()) if w and w not in stop]


def form_of(words: frozenset[str], letters: bool = False) -> tuple[frozenset[str], str]:
    """(the words without the legal form, the form's class or ""), the longest form first.
    `letters`: read single letters as a form too (C and L, as name_key keeps L.L.C.), which
    also fits initials, so the record as printed must bear it out."""
    best: tuple[int, frozenset[str], str] = (0, words, "")
    for name, ways in _FORMS:
        for way in ways:
            rest = words - way
            if way <= words and rest and len(way) > best[0] and (letters or max(map(len, way)) > 1):
                best = (len(way), rest, name)
    return best[1], best[2]


def with_forms(core: frozenset[str]) -> set[str]:
    """The name_keys of these words under every legal form, and under none."""
    ways = [frozenset[str](), *(frozenset(w) for _name, ws in _FORMS for w in ws)]
    return {" ".join(sorted(core | w)) for w in ways}


def _joins(toks: list[str], raw: str) -> list[tuple[list[str], str]]:
    """The name with two (or three) neighbouring words written as one: a surname's start and
    its rest (O BRIEN, DE LA CRUZ), or two words the name joins by a hyphen."""
    out = []
    for i in range(len(toks) - 1):
        a, b = toks[i], toks[i + 1]
        if len(b) < 3 and f"{a} {b}" not in DOUBLE:
            continue
        if a in PREFIXES or re.search(rf"\b{a}-{b}\b", raw):
            out.append(([*toks[:i], a + b, *toks[i + 2 :]], f"{a} {b} -> {a + b}"))
        if i + 2 < len(toks) and f"{a} {b}" in DOUBLE and len(toks[i + 2]) >= 3:
            c = toks[i + 2]
            out.append(([*toks[:i], a + b + c, *toks[i + 3 :]], f"{a} {b} {c} -> {a + b + c}"))
            out.append(([*toks[:i], a, b + c, *toks[i + 3 :]], f"{b} {c} -> {b + c}"))
    return out


def _splits(toks: list[str]) -> list[tuple[list[str], str]]:
    """The name with a surname's start written apart (OBRIEN -> O BRIEN, DELACRUZ -> DE LA
    CRUZ). Names that only look like one (DAVID, OLIVER) read as words no record has."""
    out = []
    for i, w in enumerate(toks):
        for p in PREFIXES:
            if w.startswith(p) and len(w) - len(p) >= 4:
                out.append(([*toks[:i], p, w[len(p) :], *toks[i + 1 :]],
                            f"{w} -> {p} {w[len(p) :]}"))  # fmt: skip
        for d in DOUBLE:
            j = d.replace(" ", "")
            if w.startswith(j) and len(w) - len(j) >= 3:
                rest = [*d.split(), w[len(j) :]]
                out.append(([*toks[:i], *rest, *toks[i + 1 :]], f"{w} -> {' '.join(rest)}"))
    return out


def accented(toks: list[str]) -> dict[str, str]:
    """How name_key keeps the name if the record prints one or two of its words with an accent
    (MUÑOZ -> MU OZ): {name_key: what was changed}, for looking up as they are."""
    spots = [(i, j) for i, w in enumerate(toks) if len(w) >= 3
             for j, c in enumerate(w) if c in ACCENTED]  # fmt: skip
    out: dict[str, str] = {}
    for n in (1, 2):
        for pick in combinations(spots, n):
            if len(out) >= MAX_ACCENTS:
                return out
            at = dict(pick)
            if len(at) == n:  # at most one accent a word
                words = [w if i not in at else f"{w[: at[i]]} {w[at[i] + 1 :]}"
                         for i, w in enumerate(toks)]  # fmt: skip
                key = " ".join(sorted({x for w in words for x in w.split()}))
                out[key] = ", ".join(f"{toks[i]} with an accent" for i in at)
    return out


def readings(name: str, key: str, stop: frozenset[str]) -> list[Reading]:
    """The name's words as typed (without accents, and with dotted initials closed), then with
    a word joined or split. `key` is the name's own name_key: words that differ from it carry
    the rule that made the difference."""
    has_accent = any(ord(c) > 127 for c in name.replace("\u2019", "'"))
    plain = undot(fold(name), stop)
    toks = tokens(plain, stop)
    if not toks or len(toks) > MAX_WORDS:
        return []
    rule, said = "", ""
    if " ".join(sorted(set(toks))) != key:
        rule = ACCENT if has_accent else FORM
        said = "read without accents" if has_accent else "dotted initials joined"
    out = {" ".join(sorted(set(toks))): Reading(tuple(dict.fromkeys(toks)), rule, said)}
    for t, change in [*_joins(toks, plain), *_splits(toks)]:
        r = Reading(tuple(dict.fromkeys(t)), JOINED, f"{said}, {change}" if said else change)
        out.setdefault(r.key, r)
    return list(out.values())


def lone_letters(name: str) -> set[str]:
    """The single letters typed as initials: not the O of O'BRIEN."""
    return set(re.findall(r"(?<![A-Z0-9'])[A-Z](?![A-Z0-9'])", fold(name)))


def fewer(toks: list[str], surname_first: bool = False) -> dict[str, str]:
    """The name without one of its middle words, when three or four are typed and two or more
    full ones are left: {name_key: what was left out}. The first and last words stay, one of
    them is the surname; `surname_first` ("SMITH, JOHN ALLEN") says it is the first, and the
    second is the given name. A company's name is left whole."""
    if not 3 <= len(set(toks)) <= 4 or FORM_WORDS & set(toks):
        return {}
    out = {}
    for i in range(2, len(toks)) if surname_first else range(1, len(toks) - 1):
        left = set(toks[:i] + toks[i + 1 :])
        if len(toks[i]) >= 2 and sum(len(w) >= 2 for w in left) >= 2:
            out[" ".join(sorted(left))] = f"without {toks[i]}"
    return out
