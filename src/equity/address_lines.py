"""An address as someone types it, read by fixed rules (no model): the street line, and the
city, state and ZIP that follow it when the whole address is on one line.

equity.search.address_search looks a street up by street_key. Two things kept a typed address
from its record, and are settled here on the question's side, so no stored key changes:

- A whole line ("8 Main Street, Springfield, OH 12345") was read as a street name. `read`
  takes the ZIP, the state and the city off its end. Without commas the city can start at any
  word, so each split is one reading, and holds only where the record's city says the same.
- An index holds keys of the day each source was built, and the spelling rules have grown
  since (BRANCH was kept, and is now BR; FOURTH is 4TH, and 4 for the matcher). `keys` gives
  every way a street may be stored, and `canon` one form for telling whether a stored key is
  the street asked for.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from itertools import product

from equity.matching.review import WORDS, pub28_words

_STATES = (
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH "
    "NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY PR VI GU AS MP"
)
STATES = frozenset(_STATES.split())
MAX_KEYS = 256  # spellings of one street looked up

_ZIP = re.compile(r"[\s,]+(\d{5})(?:-?\d{4})?\s*$")
_COUNTRY = re.compile(
    r"(?<=\d)[\s,]+(?:U\.?\s?S\.?(?:\s?A\.?)?|UNITED STATES(?: OF AMERICA)?)$", re.I
)
_STATE = re.compile(r"(?:^|[\s,]+)([A-Za-z]{2})\.?\s*$")
_BOX = re.compile(r"^(P\s*O\s*B(?:OX)?|POST\s+OFFICE\s+BOX|BOX)\s+(?=\S)")
_ORDINAL = re.compile(r"^(\d+)(?:ST|ND|RD|TH)$")
# A unit at the end of a street line, as the matcher's UNIT_MACRO reads it.
_UNIT = re.compile(
    r"[\s,]*(?:#\s*([A-Z0-9-]+)|\b(APT|APARTMENT|UNIT|STE|SUITE|FL|FLOOR|RM|ROOM|SPC|SPACE|TRLR|LOT)"
    r"\b\.?\s*#?\s*([A-Z]?-?[0-9][A-Z0-9-]*|[A-Z]))\s*$"
)
_UNIT_WORD = re.compile(r"#|(APT|APARTMENT|UNIT|STE|SUITE|FL|FLOOR|RM|ROOM|SPC|SPACE|TRLR|LOT)\b")
_BOXES = ("PO BOX", "P O BOX", "POBOX", "POST OFFICE BOX", "BOX")
_SUFFIXES = frozenset(pub28_words().values()) | frozenset(pub28_words())


# Words every version of the rules shortened: no index holds them in full.
_ALWAYS = frozenset({"AVE", "BLVD", "CIR", "CT", "DR", "HWY", "LN", "PKWY", "PL", "RD", "SQ",
                     "TER", "TPKE", "APT", "FL", "STE"})  # fmt: skip


def _back() -> dict[str, tuple[str, ...]]:
    """The spellings an older index kept for a word that is now written one way: 4TH <- FOURTH,
    ST <- SAINT, and the longest of each other word, BR <- BRANCH."""
    out: dict[str, set[str]] = {}
    for word, std in WORDS.items():
        if word in ("SAINT", "MOUNT", "FORT") or std[0].isdigit():
            out.setdefault(std, set()).add(word)
    longest: dict[str, str] = {}
    for word, std in pub28_words().items():
        if std not in _ALWAYS | {"ST"} and len(word) > len(longest.get(std, std)):
            longest[std] = word
    for std, word in longest.items():
        out.setdefault(std, set()).add(word)
    return {k: tuple(sorted(v)) for k, v in out.items()}


_BACK = _back()


@dataclass(frozen=True)
class Reading:
    """One way to read a typed address. `sure`: the city was set off by a comma or follows the
    street's suffix, so a record in that ZIP under another post office city still answers."""

    street: str
    city: str | None = None
    state: str | None = None
    zip5: str | None = None
    sure: bool = True


def words(line: str) -> list[str]:
    return re.sub(r"[^A-Z0-9 ]+", " ", line.upper()).split()


def _ordinal(n: str) -> str:
    end = (
        "TH" if n[-2:] in ("11", "12", "13") else {"1": "ST", "2": "ND", "3": "RD"}.get(n[-1], "TH")
    )
    return n + end


def canon(line: str) -> str:
    """One form for every stored spelling of a street line."""
    text = _BOX.sub("PO BOX ", " ".join(words(line)).replace("POBOX ", "PO BOX "))
    return " ".join(_ORDINAL.sub(r"\1", WORDS.get(w, w)) for w in text.split())


def keys(line: str) -> list[str]:
    """The street_keys this street line may be stored under, whichever version of the spelling
    rules wrote them: at most MAX_KEYS, the likeliest first."""
    said = " ".join(words(line)).replace("POBOX ", "PO BOX ")
    if m := _BOX.match(said):
        rest = said[m.end() :]
        return [f"{b} {rest}" for b in _BOXES]
    forms: list[list[str]] = []
    toks = said.split()
    for i, w in enumerate(toks):
        std = WORDS.get(w, w)
        ways = [std, w]
        if i and std.isdigit() and len(std) < 4:  # 200 W 88 ST: 88TH
            ways.append(_ordinal(std))
        for x in list(ways):
            ways += _BACK.get(x, ())
        if m := _ORDINAL.match(std):
            ways.append(m[1])
        forms.append(list(dict.fromkeys(ways)))
    out: dict[str, None] = {}
    for combo in product(*forms):
        out[" ".join(combo)] = None
        if len(out) >= MAX_KEYS:
            break
    return list(out)


def without_unit(line: str) -> str | None:
    """The building's street line when `line` ends in a unit (APT 3, #3, STE 200), else None."""
    cut = _UNIT.sub("", line.upper()).strip(" ,")
    return cut if cut != line.upper().strip(" ,") and len(words(cut)) > 1 else None


def unit_ways(line: str) -> list[str]:
    """`line` with its unit written the other ways records write it: APT 3, UNIT 3, # 3."""
    m = _UNIT.search(line.upper())
    street = without_unit(line)
    if not m or street is None or (m[2] or "APT") not in ("APT", "APARTMENT", "UNIT"):
        return []
    no = m[1] or m[3]
    return [f"{street} {w}".strip() for w in (f"APT {no}", f"UNIT {no}", f"{no}")]


# The street types 99% of the index's address lines end in, commonest first.
TYPES = ("ST", "DR", "RD", "AVE", "LN", "CT", "CIR", "PL", "WAY", "BLVD", "TER", "TRL", "LOOP",
         "PKWY", "HWY", "CV", "RUN", "PIKE", "PATH", "PT", "PARK", "SQ", "TPKE")  # fmt: skip
# Those that also end a street's name (12 DEER RUN RD, 12 STONY POINT RD): not taken as its type.
_NAMES_TOO = frozenset({"LOOP", "CV", "RUN", "PATH", "PT", "PARK"})


def with_types(line: str) -> list[str]:
    """`line` with each common street type, before its unit if it ends in one, when it is a house
    number and a street name that says no type of its own ("12 CLINTON": 12 CLINTON ST, 12
    CLINTON DR, ...); else []."""
    street = without_unit(line) or line
    unit = " ".join(words(line)[len(words(street)) :])
    toks = words(street)
    if len(toks) < 2 or not toks[0][:1].isdigit() or _BOX.match(" ".join(toks[1:])):
        return []
    if not any(c.isalpha() for w in toks[1:] for c in w):
        return []
    if len(toks) > 2 and canon(street).split()[-1] in set(TYPES) - _NAMES_TOO:  # 12 PARK: a name
        return []
    return [" ".join([*toks, w, unit]).strip() for w in TYPES]


def read(text: str) -> list[Reading]:
    """The ways to read a typed address besides as a bare street line; [] when nothing after
    the street can be told apart."""
    rest, zip5, state, whole = text.strip().rstrip(",. "), None, None, None
    if (m := _COUNTRY.search(rest)) and _ZIP.search(rest[: m.start()]):  # after a ZIP only
        rest = rest[: m.start()]
    if (m := _ZIP.search(rest)) and len(words(rest[: m.start()])) > 1:
        zip5, rest = m[1], rest[: m.start()].rstrip(", ")
    m = _STATE.search(rest)
    # CT is a court as often as Connecticut: a state needs a ZIP after it or a comma before it
    if m and m[1].upper() in STATES and (zip5 or "," in rest):
        state, whole, rest = m[1].upper(), rest, rest[: m.start()].rstrip(", ")
    parts = [p.strip() for p in rest.split(",") if p.strip()]
    if len(parts) > 1:
        street, tail = parts[0], parts[1:]
        while tail and _UNIT.fullmatch(tail[0].upper()):
            street = f"{street} {tail.pop(0)}"
        return [Reading(street, tail[-1] if tail else None, state, zip5)]
    if not zip5 and not state:
        return []
    out = [Reading(rest, None, state, zip5)]
    if whole and zip5:  # 31 ELM CT 45999: a court
        out.append(Reading(whole, None, None, zip5))
    toks = rest.upper().split()
    ends = [i for i in range(2, len(toks)) if toks[i - 1].strip(".") in _SUFFIXES]
    for i in range(2, len(toks)):
        if _UNIT_WORD.match(toks[i]):
            continue  # no city starts with a unit
        out.append(Reading(" ".join(toks[:i]), " ".join(toks[i:]), state, zip5,
                           sure=bool(ends) and i == ends[-1]))  # fmt: skip
    return out
