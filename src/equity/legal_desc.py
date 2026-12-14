"""Legal descriptions: a deterministic parser for recorded legal-description text.

No models and no guessing: every rule is a fixed pattern, and every value it returns is
literally present in the text (upper-cased, whitespace collapsed). The only rewrites are a
range of lot numbers written as one (`LOTS 7-9`, `LOTS 4 THRU 6`, expanded when both ends
are whole numbers and the range spans 20 lots or fewer; flag `lot_range_expanded`), and
the one-letter form of a township or range direction (`2 NORTH` is stored `2N`). The
subdivision_key is a normalized key built from literal parts by the fixed table below.

    uv run python -m equity.legal_desc parse "L 5 B 2 OAK HILLS UNIT 3"
    uv run python -m equity.legal_desc coverage            # per source, from the search index
    uv run python -m equity.legal_desc sample FILE.json    # {source_id: [text, ...]}

Pieces. A text holding several descriptions joined by " | " (recorder indexes) is split
there; each piece is parsed on its own and keeps its 1-based position (seq).

Grammar (upper-cased text; `ID` is a lot or block identifier: digits with an optional
letter, `2-A`, `C-102`, or a single letter after LOT/LT/BLOCK/BLK):

  template   L<lots> BLK<block> UN<unit> SUB<name> S<sec> T<twp> R<rng>, the labelled-field
             layout of some Florida clerk indexes; empty fields are allowed (flag template).
  lot clause (LOT | LOTS | LT | LTS | L) [#] ID-list, where L needs a digit after it and an
             ID-list is IDs joined by `,` `&` AND, or a range `a-b` / `a THRU b` / `a TO b`
             (digits may also be separated by spaces). An ID followed by FT, FEET, ', X<n>,
             AC or SF is a measurement, not a lot. Clauses separated only by connectors
             (& AND , PT PART OF, a direction, a fraction, a distance) form one lot region;
             a lot clause after a name or block is a second description (flag
             multiple_lot_clauses, kind unparsed).
  block      (BLOCK | BLKS | BLK | BL | BK | B) [NO] [#] ID directly after the lot region,
             or (BLOCK | BLK | BL) ID directly before it, or BLOCK/BLK ID alone. A list of
             blocks leaves block empty (flag multiple_blocks).
  name       After the lot/block clause: the words up to the first terminator (a plat,
             deed or official-records reference, an STR clause, LESS/EXC/LYING/BEG/...,
             another LOT or BLOCK label, a measurement, a fraction, `(` `;` `$`), with a
             leading OF/IN and trailing OF/TO/IN/AND/& dropped; it must start with a word
             or an ordinal (1ST). When nothing follows the clause, the run of plain words
             just before it (after a leading SUB label) is the name (flag name_before_lot).
             A trailing SUB/SUBD/SUBDIV/SUBDIVISION/S/D/SD becomes subdivision_type
             SUBDIVISION, ADD/ADDN/ADN/ADDITION becomes ADDITION, CONDO/CONDOMINIUM(S)
             becomes CONDOMINIUM; unit, phase and section words stay in the name.
  unit       UNIT/UNT/UN [NO] [#] ID inside the name (plat unit), the template's UN field,
             or for a condominium UNIT/UNT/APT/UN/# ID (the condominium unit).
  phase      PHASE/PHS/PH [NO] [#] ID inside the name (ID: digits, a roman numeral, a word
             ONE..TEN, or a letter). Two different units or phases leave the field empty.
  building   BLDG/BUILDING/BLD [#] ID, condominiums only.
  plat       (PB | P.B. | PLAT BOOK | PLAT BK | PL BK | MB | M.B. | MAP BOOK | MAP BK) n,
             then (PG | PGS | PAGE | PAGES | P | MP) n[-n] or /n. A bare BOOK/PAGE, OR BK
             and DB (deed book) are not plats and are not taken.
  str        SEC/SECT/SECTION/S n, TWP/TWSP/TOWNSHIP/T n [N|S|NORTH|SOUTH],
             RGE/RNG/RANGE/R n [E|W|EAST|WEST], in that order or township-range-section,
             adjacent (commas and periods between), or SEC s-t-r; the section is 1-36. Two
             different triples leave the fields empty (flag multiple_str).
  part       PT/PART/PTN/PORTION, LESS/EXC/EXCEPT, a fraction followed by OF, or a
             direction with a distance (E 54', N 50 FT): flag part_of_lot.

Kinds, first that applies:
  condo         a CONDO/CONDOMINIUM word, a unit, and no lot clause
  platted       (a lot or a block) and (a subdivision name or a plat reference, or both a
                lot and a block)
  metes_bounds  a metes-and-bounds marker (POB, POINT OF BEGINNING, BEG, COM, COMMENCING,
                THENCE, TH + a direction, a bearing like N 45 DEG); only the STR fields are
                kept (lot, block and name are not)
  str           a section-township-range triple
  unparsed      anything else; no fields are kept, only flags
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

# Bump when a rule changes: the search index re-parses every source's legal text.
VERSION = "1"
KINDS = ("platted", "str", "condo", "metes_bounds", "unparsed")
MAX_RANGE = 20  # a lot range spanning more lots than this is kept as written


@dataclass(frozen=True, slots=True)
class LegalDesc:
    """One parsed legal description. Every text field is literally in `text`."""

    text: str
    kind: str
    lots: tuple[str, ...] = ()
    block: str | None = None
    subdivision: str | None = None
    subdivision_type: str | None = None
    subdivision_key: str | None = None
    unit: str | None = None
    building: str | None = None
    phase: str | None = None
    plat_book: str | None = None
    plat_page: str | None = None
    section: str | None = None
    township: str | None = None
    range: str | None = None
    flags: tuple[str, ...] = field(default=())

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["lots"], d["flags"] = list(self.lots), list(self.flags)
        return d


def norm(text: str) -> str:
    """Upper case, whitespace collapsed: the text every value is literally found in."""
    return " ".join(text.upper().split())


# --- patterns ---------------------------------------------------------------------------
B = r"(?![A-Z0-9'])"  # end of an identifier
MEASURE = r"(?!\s*(?:FT\b|FEET\b|'|X\s*\d|AC\b|ACS?\b|ACRES?\b|SF\b|SQ\b))"
LOT_ID = (r"(?:\d+(?:-\d+){2,}" + B + r"|\d+[A-Z]?(?:-[A-Z])?" + B + r"|[A-Z]-?\d+[A-Z]?" + B
          + r"|[A-Z]" + B + r")")  # fmt: skip
# A label is followed by a space, '#' or a digit: never glued to letters (LTD, BLUE, UNION).
ID_SEP = r"(?:\s*#\s*|\s+(?:NO\.?\s+)?#?\s*|(?=\d))"
LOT_LABEL = re.compile(r"\b(?:LOTS|LOT|LTS|LT)" + ID_SEP + r"(?=[A-Z0-9])|\bL\s*#?\s*(?=\d)")
# A lone direction letter before a fraction or distance (W 1/2 OF, N 50 FT) is not a lot.
LOT_ITEM = re.compile(r"(?![NSEW]\s+\d+(?:/|(?:\.\d+)?\s*(?:FT\b|FEET\b|')))(?:" + LOT_ID + ")"
                      + MEASURE + r"(?![/.]\d)")  # fmt: skip
RANGE_ITEM = re.compile(r"(\d+)\s*(?:-|\bTHRU\b|\bTHROUGH\b|\bTO\b)\s*(\d+)" + B + MEASURE
                        + r"(?![/.]\d)")  # fmt: skip
LIST_SEP = re.compile(r"\s*(?:,|&|\+|\bAND\b)\s*")
SPACE_DIGIT = re.compile(r"\s+(?=\d)")
# Words that may sit between two lot clauses of one lot region (LOT 22 & NE 1/2 OF LOTS 23).
CONNECTOR = re.compile(
    r"(?:\s|,|&|\bAND\b|\bALL\b|\bOF\b|\bPTS?\b|\bPART\b|\bPTN\b|\b[NSEW]{1,2}\b|"
    r"\b(?:NORTH|SOUTH|EAST|WEST)(?:ERLY)?\b|\b[NSEW]LY\b|\bHALF\b|"
    r"\b\d+/\d+\b|\b\d+(?:\.\d+)?\s*(?:FT\b|FEET\b|')|\bLY\b|\bTHE\b)*"
)
BLOCK_ID = r"(?:\d+[A-Z]?(?:-[A-Z0-9]+)?|[A-Z]-?\d+[A-Z]?|[A-Z]{1,2})" + B
BLOCK_AFTER = re.compile(r"\s*,?\s*(?:(?:ALL\s+)?(?:OF|IN)\s+)?(?:BLOCK|BLKS|BLK|BL|BK|B)" + ID_SEP
                         + "(" + BLOCK_ID + ")")  # fmt: skip
BLOCK_BEFORE = re.compile(r"\b(?:BLOCK|BLK|BL)" + ID_SEP + "(" + BLOCK_ID + r")\s*,?\s*$")
BLOCK_ALONE = re.compile(r"\b(?:BLOCK|BLK)" + ID_SEP + "(" + BLOCK_ID + ")")
MORE_BLOCKS = re.compile(r"\s*(?:,|&|\bAND\b)\s*" + BLOCK_ID)

QUAL_ID = (r"(\d+[A-Z0-9]*(?:-[A-Z0-9]+)?|[IVX]{1,5}|ONE|TWO|THREE|FOUR|FIVE|SIX|SEVEN|EIGHT|"
           r"NINE|TEN|[A-Z]\d*)" + B)  # fmt: skip
QUAL_FULL = re.compile(QUAL_ID[: -len(B)])
UNIT_IN_NAME = re.compile(r"\b(?:UNIT|UNT|UN)" + ID_SEP + QUAL_ID)
PHASE_IN_NAME = re.compile(r"\b(?:PHASE|PHS|PH)" + ID_SEP + QUAL_ID)
CONDO_WORD = re.compile(r"\bCONDO(?:MINIUM)?S?\b")
CONDO_UNIT = re.compile(r"(?:\b(?:UNIT|UNT|APT|UN)\.?" + ID_SEP + r"|(?:^|(?<=\s))#\s*)("
                        r"\d+[A-Z]?(?:-[A-Z0-9]+)?|[A-Z]-?\d+[A-Z]?|[A-Z])" + B)  # fmt: skip
BUILDING = re.compile(r"\b(?:BLDG|BUILDING|BLD)\.?\s*#?\s*([A-Z0-9]+(?:-[A-Z0-9]+)?)" + B)

PLAT = re.compile(
    r"\b(?:P\.?\s?B\.?|PLAT\s+(?:BOOK|BK)|PL\s?BK|M\.?\s?B\.?|M\s?BK|MAP\s+(?:BOOK|BK))\s*(?:NO\.?\s*)?"
    r"(\d+[A-Z]?)"
    + B
    + r"(?:\s*,?\s*(?:PGS?\.?|PAGES?|P\.?|MP)\s*(\d+[A-Z]?(?:\s*-\s*\d+)?)"
    + B
    + r"|\s*/\s*(\d+[A-Z]?)"
    + B
    + r")?"
)
_S = r"(?:SECTION|SECT|SEC|S)\.?\s*(\d{1,2})" + B
_T = r"(?:TOWNSHIP|TWNSHP|TWSP|TWP|TP|T)\.?\s*(\d{1,3})\s*(NORTH|SOUTH|N|S)?\.?" + B
_R = r"(?:RANGE|RNG|RGE|R)\.?\s*(\d{1,3})\s*(EAST|WEST|E|W)?\.?" + B
_SEP = r"[\s,;]*"
STR_STR = re.compile(r"\b" + _S + _SEP + r"\b" + _T + _SEP + r"\b" + _R)
STR_TRS = re.compile(r"\b" + _T + _SEP + r"\b" + _R + _SEP + r"\b" + _S)
STR_DASH = re.compile(r"\b(?:SECTION|SECT|SEC)\.?\s*(\d{1,2})-(\d{1,3})(N|S)?-(\d{1,3})(E|W)?" + B)

METES = re.compile(
    r"\b(?:POB|P\s?O\s?B|POINT\s+OF\s+BEGINNING|BEG|COM|THENCE)\b|"
    r"\b(?:BEGIN|BEGINNING|COMMENCE|COMMENCING)\s+AT\b|"
    r"\bTH\s+(?:[NS][EW]?|[EW]|NORTH|SOUTH|EAST|WEST|[NSEW]LY|[NS][EW]LY)\b|"
    r"\b[NS]\s*\d{1,2}\s*(?:DEG\b|°)"
)
PART = re.compile(
    r"\b(?:PT|PTS|PART|PARTS|PTN|PORTION|LESS|EXC|EXCEPT)\b|\b\d+/\d+\s+OF\b|"
    r"\b(?:[NSEW]{1,2}|NORTH|SOUTH|EAST|WEST)(?:ERLY)?\s+(?:\d+(?:\.\d+)?\s*(?:FT\b|FEET\b|')|"
    r"\d+/\d+\b)"
)
ETAL = re.compile(r"\bET\s*AL\b\.?")
TEMPLATE = re.compile(
    r"^L(?P<lot>[^|]*?) BLK(?P<blk>\S*) UN(?P<un>[^|]*?) SUB(?P<sub>.*?) ?"
    r"S(?P<s>\d*) T(?P<t>\d*[NS]?) R(?P<r>\d*[EW]?)$"
)
# Where a subdivision name ends.
TERM = re.compile(
    r"\s\|\s|[;:()$]|"
    r"\b(?:P\.?\s?B|PLAT|PL\s?BK|M\s?BK|MAP\s+(?:BOOK|BK))\b|\bM\.?\s?B\.?\s*\d|"
    r"\bO\.?\s?R\.?\s*(?:BOOK\b|BK\b|B\b|\d)|\bD\.?\s?B\.?\s*\d|\b(?:DBK|DEED|BOOK|BK|INST|CLK|"
    r"CLERK|DOC|REC|RECORDED|DIM|LESS|EXC|EXCEPT|LYING|LY|BEING|AKA|SUBJ|SUBJECT|ALSO|BEG|BEGIN|"
    r"BEGINNING|COM|COMMENCING|POB|THENCE|LOTS?|LTS?|BLOCK|BLKS?)\b|\bL\s*\d|\bS\s+T\s+R\b|"
    r"\bS\d{1,2}\s+T\d|\b(?:SECTION|SECT|SEC|S)\.?\s*\d{1,2}[\s,;]*(?:TOWNSHIP|TWNSHP|TWSP|TWP|"
    r"TP|T)\.?\s*\d|\bSEC(?:TION|T)?\.?\s*\d{1,2}-\d|"
    r"\b\d+(?:\.\d+)?\s*(?:FT|FEET|AC|ACS|ACRES?|SF|SQ)\b|\d+(?:\.\d+)?'|\b\d+/\d+\b|"
    r"\b\d+(?:\.\d+)?\s*X\s*\d|\b\d+\.\d+"
)
# SUB <name> just before the lot clause: the name is labelled, so it wins over what follows.
SUB_LABEL = re.compile(r"(?:^|\s)SUB\s+[A-Z][A-Z0-9'& -]*$")
NAME_START = re.compile(r"[A-Z][A-Z'&-]*(?![A-Z0-9])|\d+(?:ST|ND|RD|TH)\b")
LEAD_DROP = re.compile(r"^(?:(?:OF|IN)\b|[,-])\s*")
TRAIL_DROP = re.compile(r"(?:\s*(?:\b(?:OF|TO|IN|AND)|&|,|-|#))+$")
TYPES = {
    "SUB": "SUBDIVISION", "SUBD": "SUBDIVISION", "SUBDIV": "SUBDIVISION",
    "SUBDIVISION": "SUBDIVISION", "S/D": "SUBDIVISION", "SD": "SUBDIVISION",
    "ADD": "ADDITION", "ADDN": "ADDITION", "ADN": "ADDITION", "ADDITION": "ADDITION",
    "CONDO": "CONDOMINIUM", "CONDOS": "CONDOMINIUM", "CONDOMINIUM": "CONDOMINIUM",
    "CONDOMINIUMS": "CONDOMINIUM",
}  # fmt: skip
# subdivision_key: these words are written one way.
CANON = {
    "UN": "UNIT", "UNT": "UNIT", "PH": "PHASE", "PHS": "PHASE", "SEC": "SECTION",
    "SECT": "SECTION", "EST": "ESTATES", "ESTS": "ESTATES", "HTS": "HEIGHTS", "HGTS": "HEIGHTS",
    "HGHTS": "HEIGHTS", "ADD": "ADDITION", "ADDN": "ADDITION", "ADN": "ADDITION",
    "SUB": "SUBDIVISION", "SUBD": "SUBDIVISION", "SUBDIV": "SUBDIVISION", "TR": "TRACT",
    "TRCT": "TRACT", "FIRST": "1ST", "SECOND": "2ND", "THIRD": "3RD", "FOURTH": "4TH",
    "FIFTH": "5TH", "SIXTH": "6TH", "SEVENTH": "7TH", "EIGHTH": "8TH", "NINTH": "9TH",
    "TENTH": "10TH",
}  # fmt: skip
QUALIFIERS = ("SECTION", "UNIT", "PHASE")
NUMBERS = {
    w: str(i)
    for i, w in enumerate(
        ("ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE", "TEN"), 1
    )
}
ROMAN = {"I": 1, "V": 5, "X": 10}


def _roman(s: str) -> str | None:
    if not s or any(c not in ROMAN for c in s) or len(s) > 5:
        return None
    total, prev = 0, 0
    for c in reversed(s):
        v = ROMAN[c]
        total, prev = (total - v, prev) if v < prev else (total + v, v)
    return str(total) if total > 0 else None


def _qual_value(tok: str) -> str:
    """A unit/phase/section number as the key writes it: digits without leading zeros,
    a roman numeral or number word as digits, anything else as written."""
    if tok.isdigit():
        return str(int(tok))
    return NUMBERS.get(tok) or _roman(tok) or tok


def subdivision_key(name: str | None, unit: str | None = None,
                    phase: str | None = None) -> str | None:  # fmt: skip
    """The normalized key of a subdivision: words with punctuation removed, the CANON
    spellings, NO before a number dropped, and SECTION/UNIT/PHASE n moved to the end in that
    order (unit and phase also from the fields, for a template whose unit is its own
    field). Two texts naming the same plat the same way get the same key."""
    if not name:
        return None
    text = re.sub(r"[^A-Z0-9 -]+", " ", name.upper().replace("'", ""))
    words = [CANON.get(w, w) for w in (x.strip("-") for x in text.split()) if w]
    base: list[str] = []
    quals: dict[str, str] = {}
    i = 0
    while i < len(words):
        w = words[i]
        nxt = words[i + 1] if i + 1 < len(words) else None
        if w in ("NO", "NUMBER") and nxt is not None and (nxt.isdigit() or nxt in NUMBERS):
            i += 1
            continue
        j = i + 2 if nxt in ("NO", "NUMBER") else i + 1
        if w in QUALIFIERS and j < len(words) and QUAL_FULL.fullmatch(words[j]):
            quals.setdefault(w, _qual_value(words[j]))
            i = j + 1
            continue
        base.append(w)
        i += 1
    if unit and "UNIT" not in quals:
        quals["UNIT"] = _qual_value(unit)
    if phase and "PHASE" not in quals:
        quals["PHASE"] = _qual_value(phase)
    if not base:
        return None
    return " ".join(base + [f"{q} {quals[q]}" for q in QUALIFIERS if q in quals])


def split_pieces(text: str) -> list[str]:
    """The descriptions in one text: split where an index joined several with ' | '."""
    return [p for p in (norm(x) for x in re.split(r"\s+\|\s+|^\|\s*|\s*\|$", text)) if p]


# --- clauses ----------------------------------------------------------------------------
def _lot_list(t: str, pos: int) -> tuple[list[str], int, set[str]]:
    """IDs from pos (just after a lot label): (lots, end, flags)."""
    lots: list[str] = []
    flags: set[str] = set()
    p = pos
    while True:
        r = RANGE_ITEM.match(t, p)
        m = LOT_ITEM.match(t, p)
        if r and (not m or r.end() > m.end()):
            lo, hi = int(r.group(1)), int(r.group(2))
            if lo < hi <= lo + MAX_RANGE and r.group(1) == str(lo) and r.group(2) == str(hi):
                lots.extend(str(n) for n in range(lo, hi + 1))
                flags.add("lot_range_expanded")
            elif "-" in r.group(0) and hi <= lo:
                lots.append(r.group(0).replace(" ", ""))  # 16-2: one lot's name, as written
            else:
                lots.append(r.group(0))
                flags.add("lot_range_not_expanded")
            p = r.end()
        elif m:
            lots.append(m.group(0))
            if re.fullmatch(r"\d+(?:-\d+){2,}", m.group(0)):
                flags.add("lot_range_not_expanded")
            p = m.end()
        else:
            break
        sep = LIST_SEP.match(t, p)
        if sep and (LOT_ITEM.match(t, sep.end()) or RANGE_ITEM.match(t, sep.end())):
            p = sep.end()
            continue
        sp = SPACE_DIGIT.match(t, p)  # LOTS 24 25: digits after digits, no separator
        nxt = LOT_ITEM.match(t, sp.end()) if sp and lots[-1][-1:].isdigit() else None
        if sp and nxt and nxt.group(0).isdigit():
            p = sp.end()
            continue
        break
    return lots, p, flags


def _lot_clauses(t: str) -> list[tuple[int, int, list[str], set[str]]]:
    """Every lot clause: (label start, end, lots, flags)."""
    out: list[tuple[int, int, list[str], set[str]]] = []
    for m in LOT_LABEL.finditer(t):
        if out and m.start() < out[-1][1]:
            continue
        lots, end, flags = _lot_list(t, m.end())
        if lots:
            out.append((m.start(), end, lots, flags))
    return out


def _name_after(t: str, pos: int) -> str | None:
    """The name starting at pos, up to a terminator, or None."""
    rest = t[pos:]
    stop = TERM.search(rest)
    raw = (rest[: stop.start()] if stop else rest).strip()
    while (lead := LEAD_DROP.match(raw)) and lead.end():
        raw = raw[lead.end() :]
    cand = TRAIL_DROP.sub("", raw).strip()
    if not cand or not NAME_START.match(cand) or not re.search(r"[A-Z]{2}", cand):
        return None
    return cand


# Words that say which part or interest of a lot, not whose plat it is.
NOT_NAME = frozenset(
    (
        "PT",
        "PTS",
        "PART",
        "PARTS",
        "PTN",
        "PORTION",
        "FEE",
        "SUR",
        "SURF",
        "SURFACE",
        "REAR",
        "FRONT",
        "ALL",
        "INT",
        "HALF",
        "FRAC",
        "BACK",
    )
)


def _name_before(t: str, pos: int) -> str | None:
    """The words before pos when they are all plain words and run from the start of the
    text or from a SUB label (the last SUB label first, then the first), a trailing PLAT
    dropped; else None."""
    words = t[:pos].split()
    heads = [words]
    if "SUB" in words:
        heads = [words[len(words) - words[::-1].index("SUB") :], words[words.index("SUB") + 1 :]]
    for head in heads:
        name = _plain_name(list(head))
        if name is not None:
            return name
    return None


def _plain_name(head: list[str]) -> str | None:
    while head and head[-1] in ("PLAT", "OF", "AND", "&"):
        head.pop()
    if not head or not all(re.fullmatch(r"[A-Z][A-Z'&]*|\d+[A-Z0-9]*", w) for w in head):
        return None
    if any(w in NOT_NAME or re.fullmatch(r"[NSEW]{1,2}", w) for w in head):
        return None
    name = " ".join(head)
    if TERM.search(name) or not re.search(r"[A-Z]{2}", name) or not NAME_START.match(name):
        return None
    return name


def _split_type(name: str | None) -> tuple[str | None, str | None]:
    """(name without a trailing SUB/ADD/CONDO word, that word's type)."""
    if not name:
        return None, None
    words = name.split()
    kind = TYPES.get(words[-1])
    if kind is None:
        return name, None
    rest = TRAIL_DROP.sub("", " ".join(words[:-1])).strip()
    return (rest or None), kind


def _sub(name: str | None) -> tuple[str | None, str | None]:
    """(subdivision, type) from a name: the type split off, and no subdivision when what is
    left has no word of two letters or only SECTION/UNIT/PHASE words."""
    sub, typ = _split_type(name)
    if sub is None or not re.search(r"[A-Z]{2}", sub) or subdivision_key(sub) is None:
        return None, None
    return sub, typ


def _one(pattern: re.Pattern[str], text: str) -> tuple[str | None, bool]:
    """The single value pattern finds in text: (value, False); two different values give
    (None, True)."""
    vals = {m.group(1) for m in pattern.finditer(text)}
    if len(vals) > 1:
        return None, True
    return (vals.pop() if vals else None), False


def _str_triples(t: str) -> list[tuple[str, str, str]]:
    found: list[tuple[str, str, str]] = []

    def d(num: str, word: str | None) -> str:
        return num + (word[0] if word else "")

    for m in STR_STR.finditer(t):
        found.append((m.group(1), d(m.group(2), m.group(3)), d(m.group(4), m.group(5))))
    for m in STR_TRS.finditer(t):
        found.append((m.group(5), d(m.group(1), m.group(2)), d(m.group(3), m.group(4))))
    for m in STR_DASH.finditer(t):
        found.append((m.group(1), d(m.group(2), m.group(3)), d(m.group(4), m.group(5))))
    return [f for f in dict.fromkeys(found) if 1 <= int(f[0]) <= 36]


def _plat(t: str) -> tuple[str | None, str | None, bool]:
    refs = {(m.group(1), m.group(2) or m.group(3)) for m in PLAT.finditer(t)}
    if len(refs) != 1:
        return None, None, len(refs) > 1
    book, page = refs.pop()
    return book, (page.replace(" ", "") if page else None), False


# Flags about a platted description's fields, dropped when the text is not kept as platted.
PLATTED_FLAGS = frozenset(
    (
        "part_of_lot",
        "lot_range_expanded",
        "lot_range_not_expanded",
        "multiple_blocks",
        "multiple_units",
        "multiple_phases",
        "name_before_lot",
        "metes_and_bounds",
    )
)


# --- parse ------------------------------------------------------------------------------
def _template(t: str) -> LegalDesc | None:
    m = TEMPLATE.match(t)
    if not m:
        return None
    flags = {"template"}
    lots: list[str] = []
    if m["lot"].strip():
        lots, end, lf = _lot_list(t, m.start("lot"))
        flags |= lf
        if end != m.end("lot"):
            return LegalDesc(t, "unparsed", flags=("template", "template_lot_unread"))
    block, blk_flag = m["blk"] or None, False
    if block and not re.fullmatch(BLOCK_ID, block):
        block, blk_flag = None, True
    unit = m["un"].strip() or None
    name, kind = _sub(m["sub"].strip() or None)
    phase, two = _one(PHASE_IN_NAME, name or "")
    if two:
        flags.add("multiple_phases")
    sec, twp, rng = m["s"] or None, m["t"] or None, m["r"] or None
    if not (sec and twp and rng and 1 <= int(sec) <= 36):
        sec = twp = rng = None
    if blk_flag:
        flags.add("multiple_blocks")
    if (lots or block) and (name or (lots and block)):
        out_kind = "platted"
    elif sec:
        out_kind = "str"
        lots, block, name, kind, unit, phase = [], None, None, None, None, None
    else:
        return LegalDesc(t, "unparsed", flags=tuple(sorted(flags)))
    return LegalDesc(t, out_kind, tuple(lots), block, name, kind,
                     subdivision_key(name, unit, phase), unit, None, phase, None, None,
                     sec, twp, rng, tuple(sorted(flags)))  # fmt: skip


def parse_piece(text: str) -> LegalDesc:
    """Parse one description (see the module docstring for the grammar)."""
    t = ETAL.sub(" ", norm(text))
    t = " ".join(t.split())
    literal = norm(text)
    if not t:
        return LegalDesc(literal, "unparsed")
    tpl = _template(t)
    if tpl is not None:
        return _checked(tpl, literal)
    flags: set[str] = set()
    triples = _str_triples(t)
    sec = twp = rng = None
    if len(triples) == 1:
        sec, twp, rng = triples[0]
    elif len(triples) > 1:
        flags.add("multiple_str")
    book, page, many_plats = _plat(t)
    if many_plats:
        flags.add("multiple_plats")
    clauses = _lot_clauses(t)
    part = bool(PART.search(t))

    # condominium: a CONDO word, a unit, no lot clause
    if CONDO_WORD.search(t) and not clauses:
        um = CONDO_UNIT.search(t)
        if um:
            unit = um.group(1)
            end = um.end()
            bm = BUILDING.search(t)
            building = bm.group(1) if bm else None
            if bm and bm.end() > end and not t[end : bm.start()].strip(" ,"):
                end = bm.end()
            name, typ = _sub(_name_after(t, end))
            if name is None:
                name, typ = _sub(_name_before(t, um.start()))
            return _checked(LegalDesc(t, "condo", (), None, name, typ, subdivision_key(name),
                                      unit, building, None, book, page, sec, twp, rng,
                                      tuple(sorted(flags))), literal)  # fmt: skip

    lots: list[str] = []
    block: str | None = None
    name = None
    end = 0
    if clauses:
        first = clauses[0]
        lots, end = list(first[2]), first[1]
        flags |= first[3]
        region_end = 1
        for c in clauses[1:]:
            gap = t[end : c[0]]
            if CONNECTOR.fullmatch(gap):
                lots.extend(c[2])
                flags |= c[3]
                end = c[1]
                region_end += 1
            else:
                break
        if region_end < len(clauses):
            flags.add("multiple_lot_clauses")
        bm = BLOCK_AFTER.match(t, end)
        before = BLOCK_BEFORE.search(t[: first[0]])
        if bm:
            block, end = bm.group(1), bm.end()
            if MORE_BLOCKS.match(t, end):
                block = None
                flags.add("multiple_blocks")
        elif before:
            block = before.group(1)
        start = before.start() if (before and not bm) else first[0]
        labelled = SUB_LABEL.search(t[:start])
        name = None if labelled else _name_after(t, end)
        if name is None:
            name = _name_before(t, start)
            if name is not None:
                flags.add("name_before_lot")
    else:
        bm = BLOCK_ALONE.search(t)
        if bm:
            block, end = bm.group(1), bm.end()
            if MORE_BLOCKS.match(t, end):
                block = None
                flags.add("multiple_blocks")
            name = _name_after(t, end)
    sub, typ = _sub(name)
    unit, two_units = _one(UNIT_IN_NAME, sub or "")
    phase, two_phases = _one(PHASE_IN_NAME, sub or "")
    if two_units:
        flags.add("multiple_units")
    if two_phases:
        flags.add("multiple_phases")
    if part and (lots or block):
        flags.add("part_of_lot")
    if METES.search(t) and (lots or block):
        flags.add("metes_and_bounds")
    platted = bool((lots or block) and (sub or book or (lots and block)))
    if platted and "multiple_lot_clauses" not in flags:
        return _checked(LegalDesc(t, "platted", tuple(lots), block, sub, typ,
                                  subdivision_key(sub), unit, None, phase, book, page, sec, twp,
                                  rng, tuple(sorted(flags))), literal)  # fmt: skip
    flags -= PLATTED_FLAGS
    if "multiple_lot_clauses" in flags:
        return LegalDesc(literal, "unparsed", flags=tuple(sorted(flags)))
    if METES.search(t):
        return LegalDesc(literal, "metes_bounds", section=sec, township=twp, range=rng,
                         flags=tuple(sorted(flags)))  # fmt: skip
    if sec:
        return LegalDesc(literal, "str", section=sec, township=twp, range=rng,
                         flags=tuple(sorted(flags)))  # fmt: skip
    return LegalDesc(literal, "unparsed", flags=tuple(sorted(flags)))


def _checked(d: LegalDesc, literal: str) -> LegalDesc:
    """The literal-presence guard: a text field not found in the text is dropped (flag
    not_literal), so no value can come from anywhere but the text."""
    vals = {"block": d.block, "subdivision": d.subdivision, "unit": d.unit,
            "building": d.building, "phase": d.phase, "plat_book": d.plat_book,
            "section": d.section}  # fmt: skip
    bad = {k for k, v in vals.items() if v is not None and v not in literal}
    lots = tuple(x for x in d.lots if x in literal) if "lot_range_expanded" not in d.flags \
        else d.lots  # fmt: skip
    if not bad and lots == d.lots:
        return LegalDesc(literal, *[getattr(d, f) for f in FIELDS[1:]])
    kw: dict[str, Any] = {k: (None if k in bad else getattr(d, k)) for k in FIELDS[1:]}
    kw["lots"] = lots
    if "subdivision" in bad:
        kw["subdivision_type"] = kw["subdivision_key"] = None
    kw["flags"] = tuple(sorted({*d.flags, "not_literal"}))
    return LegalDesc(literal, **kw)


FIELDS = tuple(LegalDesc.__dataclass_fields__)


@lru_cache(maxsize=200_000)
def parse(text: str) -> tuple[LegalDesc, ...]:
    """Every description in a text, in order (see split_pieces)."""
    return tuple(parse_piece(p) for p in split_pieces(text))


# --- index rows and coverage ------------------------------------------------------------
INDEX_COLUMNS = (
    ("source_id", "VARCHAR"), ("instrument_uid", "VARCHAR"), ("parcel_uid", "VARCHAR"),
    ("jurisdiction", "VARCHAR"), ("seq", "INTEGER"), ("legal_text", "VARCHAR"),
    ("kind", "VARCHAR"), ("lots", "VARCHAR[]"), ("block", "VARCHAR"),
    ("subdivision", "VARCHAR"), ("subdivision_type", "VARCHAR"),
    ("subdivision_key", "VARCHAR"), ("unit", "VARCHAR"), ("building", "VARCHAR"),
    ("phase", "VARCHAR"), ("plat_book", "VARCHAR"), ("plat_page", "VARCHAR"),
    ("str_section", "VARCHAR"), ("str_township", "VARCHAR"), ("str_range", "VARCHAR"),
    ("flags", "VARCHAR[]"), ("parser_version", "VARCHAR"),
)  # fmt: skip


def index_rows(source_id: str, instrument_uid: str | None, parcel_uid: str | None,
               jurisdiction: str | None, text: str) -> list[dict[str, Any]]:  # fmt: skip
    """legal_descriptions rows (search index) for one record's legal text: one per piece."""
    out = []
    for seq, d in enumerate(parse(text), 1):
        out.append({
            "source_id": source_id, "instrument_uid": instrument_uid, "parcel_uid": parcel_uid,
            "jurisdiction": jurisdiction, "seq": seq, "legal_text": d.text, "kind": d.kind,
            "lots": list(d.lots), "block": d.block, "subdivision": d.subdivision,
            "subdivision_type": d.subdivision_type, "subdivision_key": d.subdivision_key,
            "unit": d.unit, "building": d.building, "phase": d.phase,
            "plat_book": d.plat_book, "plat_page": d.plat_page, "str_section": d.section,
            "str_township": d.township, "str_range": d.range, "flags": list(d.flags),
            "parser_version": VERSION,
        })  # fmt: skip
    return out


def kind_counts(texts: Iterable[str]) -> Counter[str]:
    """Pieces per kind over many texts."""
    c: Counter[str] = Counter()
    for text in texts:
        c.update(d.kind for d in parse(text))
    return c


def shares(counts: Counter[str]) -> dict[str, float]:
    total = sum(counts.values())
    return {k: round(100.0 * counts[k] / total, 1) if total else 0.0 for k in KINDS}


def coverage(con: Any, source_id: str | None = None) -> list[tuple[str, int, dict[str, float]]]:
    """Per source in the search index's legal_descriptions: (source_id, pieces, % per
    kind)."""
    where, params = ("WHERE source_id = ?", [source_id]) if source_id else ("", [])
    rows = con.execute(f"SELECT source_id, kind, count(*) FROM legal_descriptions {where} "  # noqa: S608
                       "GROUP BY ALL ORDER BY ALL", params).fetchall()  # fmt: skip
    by: dict[str, Counter[str]] = {}
    for sid, kind, n in rows:
        by.setdefault(str(sid), Counter())[str(kind)] += int(n)
    return [(sid, sum(c.values()), shares(c)) for sid, c in sorted(by.items())]


def format_coverage(rows: list[tuple[str, int, dict[str, float]]]) -> str:
    head = f"{'source':44} {'pieces':>10} " + " ".join(f"{k:>12}" for k in KINDS)
    lines = [head]
    for sid, n, pct in rows:
        lines.append(f"{sid:44} {n:>10,} " + " ".join(f"{pct[k]:>11.1f}%" for k in KINDS))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser(prog="equity.legal_desc")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("parse", help="parse one text and print the fields as JSON")
    p.add_argument("text")
    c = sub.add_parser("coverage", help="share of each kind per source, from the index")
    c.add_argument("--db", type=Path, default=Path("data/search_index.duckdb"))
    c.add_argument("--source")
    s = sub.add_parser("sample", help="share of each kind per source in a JSON file of texts")
    s.add_argument("file", type=Path, help="{source_id: [text, ...]}")
    args = ap.parse_args(argv)
    if args.cmd == "parse":
        print(json.dumps([d.as_dict() for d in parse(args.text)], indent=1))
    elif args.cmd == "coverage":
        from equity.search_index import connect

        con = connect(args.db, read_only=True)
        print(format_coverage(coverage(con, args.source)))
    else:
        data = json.loads(args.file.read_text())
        rows = []
        for sid, texts in sorted(data.items()):
            counts = kind_counts(texts)
            rows.append((sid, sum(counts.values()), shares(counts)))
        print(format_coverage(rows))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
