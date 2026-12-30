"""Which properties a mortgage's printed lot could mean (exact rules, no AI).

A mortgage that names no parcel often prints a legal description: a subdivision, a block and a
lot. In a county whose parcel numbers hold the lot (config/parcel_lots.yaml), that is enough to
list the properties it could be on. Nothing here ties a mortgage to a parcel: the list says which
properties can not be ruled out (equity.mortgage_search). equity.lot_links ties the ones that
leave a single property, where that was measured.

The county's own records say which subdivision a printed name is: every document already tied to
a parcel prints the name beside a parcel number. For each part of a legal (parts are split by ;):

  lot          known subdivision name, a lot: the parcels of that subdivision with that lot, and
               that block when both print a number
  unit         known name, a condominium unit: the subdivision's parcels, less those whose own
               records print only other units or buildings
  subdivision  known name, neither: every parcel of it
  like_name    a name no tied record prints: the subdivisions whose names start with the same two
               words (else the same word), held to the lot or unit number and the block. Listed,
               but the part does not count as read: it is too often another plat
  section      no usable name, but a section/township/range: that section's parcels, less those
               whose own records only ever print a lot
  (unread)     none of these. The mortgage is not fully read, and the lot says nothing of it.
               A legal that ends in ETC, or says to see the document, is never fully read, and
               a part that fits more than MAX_PLACES properties counts as unread

A parcel that a tied record with the very same name, block, lot and unit is on is always listed.
A wide list is safe and a narrow one is not, so every doubt adds properties.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple

import duckdb

from equity.config import _load
from equity.mortgage_search import MORTGAGES

_NUM = r"(?=\d|[A-Z]\b|[A-Z]{1,2}-?\d)"
# The words a legal prints before a number, however short: L12, LT 12, L: 12, UN9, U: 9.
_TAGS = tuple((re.compile(rf"\b(?:{words})\s*[:#]?\s*{_NUM}"), f" {tag} ") for words, tag in (
    ("LOTS?|LTS?|L", "LOT"), ("BLOCKS?|BLKS?|BLK?|B", "BLK"),
    ("BUILDINGS?|BLDGS?|BLD", "BLDG"), ("UNITS?|UNTS?|UNS?|APTS?|U", "UNIT"),
    ("TRACTS?|TRCTS?|TRS?|PARCELS?|PRCLS?|PCLS?", "TRACT")))  # fmt: skip
# A plat book and page, and words that say how much of a lot or what the name is: not the name.
_PLAT = re.compile(r"\b(?:PLAT BOOK|PLAT BK|PB)\s*\d+\w*\s*(?:PAGE|PG|P)\s*\d+\w*")
_NOISE = re.compile(
    r"\b(?:S T R|LEGAL|SUB|SUBD|SUBDIVISION|THE|OF|PORTIONS?|PORT|PTNS?|PRTN|POR|PARTS?|PTS?|"
    r"LESS|EXC?|ETC|INC|LAND|NEAR|SEE|GOVT?|GOVERNMENT|COM|BEG|COR|FT|FEET|[NSEW]{1,2}\d*|C|"
    r"CONDOS?|CONDOMINIUMS?)\b")  # fmt: skip
_SAME = {
    "ESTATES": "EST", "ESTATE": "EST", "ESTS": "EST", "PHASE": "PH", "SECTION": "SEC",
    "ADDITION": "ADD", "ADDN": "ADD", "HEIGHTS": "HTS", "HGTS": "HTS", "VILLAGE": "VILL",
    "REPLAT": "REP", "REPL": "REP", "COUNTRY": "CTRY", "CNTRY": "CTRY", "NUMBER": "", "NO": "",
}  # fmt: skip
_RUN = r"(?:\d+[A-Z]?(?:-\d+[A-Z]?)?|[A-Z]{1,2}-?\d+|[A-Z])"
_LOT_NOS = re.compile(rf"\bLOT ((?:{_RUN}(?: |$))+)")
_BLOCK_NO = re.compile(r"\bBLK ([A-Z0-9-]+)")
_UNIT_NO = re.compile(r"\bUNIT ([A-Z0-9]+(?:-[A-Z0-9]+)?)")
_BLDG_NO = re.compile(r"\bBLDG ([A-Z0-9]+(?:-[A-Z0-9]+)?)")
_TRACT_NO = re.compile(r"\bTRACT ([A-Z0-9-]+)")
_NO_NAME = re.compile(r"\bSEE INSTRUMENT|\bMETES\b")
# 12/33/39, 12-3S-21W, SEC 12 33 39, S 12 T 33 R 39
_SECTION = re.compile(
    r"(?:\bS(?:EC(?:TION)?S?)?[.:]?\s*(\d{1,2})[\s/-]*T:?\s*(\d{1,2})\s*[NS]?[\s/-]*R:?\s*(\d{1,2})"
    r"|\bSECS?\s*(\d{1,2})[\s/-]+(\d{1,2})\s*[NS]?[\s/-]+(\d{1,2})"
    r"|(?<![\d/-])(\d{1,2})[/-](\d{1,2})[NS]?[/-](\d{1,2}))(?![\d/])\s*[EW]?\b")  # fmt: skip
_NUMBER_ONLY = re.compile(r"\s*[\d.\- ]+\s*")  # the parcel number printed as a part of its own
_MORE = re.compile(r"\bETC\b|\bSEE INSTRUMENT\b")  # the document covers more than is printed
MAX_PLACES = 2000  # a legal that fits more properties than this says nothing: not read
MAX_LOT_RANGE = 200  # LOTS 5-12 is eight lots; a wider span is not a range of lots


class Legal(NamedTuple):
    name: str
    block: str
    lots: frozenset[int]
    units: frozenset[str]
    building: str


@dataclass(frozen=True)
class Layout:
    fips: str
    source_id: str
    section: tuple[tuple[int, int], ...]
    subdivision: tuple[int, int]
    block: tuple[tuple[int, int], ...]
    lot: tuple[tuple[int, int], ...]
    tie: bool = False  # equity.lot_links may tie a mortgage here

    def subdivision_of(self, parcel_uid: str) -> str:
        start, length = self.subdivision
        return _compact(parcel_uid)[start : start + length]

    def numbers(self, parcel_uid: str, spans: tuple[tuple[int, int], ...]) -> frozenset[int]:
        """What a field's digits could mean: one number for each way to read it (a last digit
        that is a suffix or part of the number). Empty when it is not a number."""
        digits = _compact(parcel_uid)
        got = {digits[a : a + n] for a, n in spans}
        return frozenset(int(x) for x in got if x.isdigit())

    def section_of(self, parcel_uid: str) -> tuple[int, ...]:
        """(section, township, range), or () when the number does not print them."""
        digits = _compact(parcel_uid)
        got = [digits[a : a + n] for a, n in self.section]
        return tuple(int(x) for x in got) if all(x.isdigit() for x in got) else ()


def _compact(parcel_uid: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", parcel_uid.split("-", 1)[1])


def layouts(config_dir: Path | None = None) -> list[Layout]:
    rows = _load("parcel_lots.yaml", config_dir).get("counties") or {}
    fields = ("section", "block", "lot")
    return [
        Layout(
            str(fips),
            r["source_id"],
            subdivision=tuple(r["subdivision"]),
            tie=r.get("tie") is True,
            **{k: tuple((a, n) for a, n in r[k]) for k in fields},
        )
        for fips, r in rows.items()
    ]


def _key(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", s).lstrip("0")


def _number(word: str) -> int | None:
    m = re.fullmatch(r"(\d+)[A-Z]?", word.replace("-", ""))
    return int(m[1]) if m else None


def parts(legal: str | None) -> list[str]:
    """The separate properties a legal lists. A part with no name of its own (L: 4 SUB: OAKS; PT
    L5) goes with the one before it, or the one after it when it comes first."""
    out: list[str] = []
    loose = ""
    for p in re.split(r"[;|]", legal or ""):
        if not p.strip() or _NUMBER_ONLY.fullmatch(p) or not re.search(r"[A-Z0-9]", p.upper()):
            continue
        if parse(p) is None and not section(p) and not _NO_NAME.search(p.upper()):
            if out:
                out[-1] += " " + p
            else:
                loose += p + " "
            continue
        out.append(loose + p)
        loose = ""
    return [*out, loose] if loose else out


def section(part: str) -> tuple[int, ...]:
    """The section, township and range one part prints, or ()."""
    m = _SECTION.search(part.upper())
    return tuple(int(x) for x in m.groups() if x) if m else ()


def parse(part: str) -> Legal | None:
    """One part of a legal, its words in any order. The name is what is left once the lot, block
    and plat book are out; a UNIT stays in the name when a lot is printed (VERO LAKE ESTATES UNIT
    J LOT 5 is a subdivision's unit J) and is the condominium's own otherwise."""
    s = part.upper()
    if _NO_NAME.search(s):
        return None
    s = _PLAT.sub(" ", _SECTION.sub(" ", s))
    s = " ".join(re.sub(r"[^A-Z0-9:# -]+", " ", s.replace("&", " ").replace("SUB:", " ")).split())
    for pattern, tag in _TAGS:
        s = pattern.sub(tag, s)
    s = " ".join(re.sub(r"[:#]", " ", s).split())
    lots: set[int] = set()
    for g in _LOT_NOS.finditer(s):
        for w in g[1].split():
            r = re.fullmatch(r"(\d+)-(\d+)", w)
            if r and int(r[1]) < int(r[2]) < int(r[1]) + MAX_LOT_RANGE:
                lots |= set(range(int(r[1]), int(r[2]) + 1))
            elif (n := _number(w)) is not None:
                lots.add(n)
    platted = "LOT " in s or "BLK " in s
    block, bldg = _BLOCK_NO.search(s), _BLDG_NO.search(s)
    units: set[str] = set()
    if not platted:
        units = {_key(u) for u in _UNIT_NO.findall(s)} | {"T" + _key(u) for u in
                                                          _TRACT_NO.findall(s)}  # fmt: skip
        s = _TRACT_NO.sub(" ", _BLDG_NO.sub(" ", _UNIT_NO.sub(" ", s)))
    s = _NOISE.sub(" ", _BLOCK_NO.sub(" ", _LOT_NOS.sub(" ", s)))
    words = [_SAME.get(w, w) for w in re.split(r"[ -]+", s)]
    name = " ".join(w for w in words if w)
    if not re.search(r"[A-Z]{3}", name):
        return None
    return Legal(name, block[1] if block else "", frozenset(lots), frozenset(units),
                 _key(bldg[1]) if bldg and not platted else "")  # fmt: skip


@dataclass
class County:
    """What a county's tied documents say of its subdivision names. `tied` is (legal, parcels)
    of every document tied to a parcel; `parcels` is the county's roll."""

    layout: Layout
    subdivisions: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    starts: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    printed: dict[Legal, set[str]] = field(default_factory=lambda: defaultdict(set))
    units: dict[str, set[tuple[frozenset[str], str]]] = field(
        default_factory=lambda: defaultdict(set))  # fmt: skip
    by_subdivision: dict[str, list[tuple[str, frozenset[int], frozenset[int]]]] = field(
        default_factory=lambda: defaultdict(list))  # fmt: skip
    by_section: dict[tuple[int, ...], list[str]] = field(default_factory=lambda: defaultdict(list))

    @classmethod
    def learn(
        cls, layout: Layout, parcels: Iterable[str], tied: Iterable[tuple[str | None, list[str]]]
    ) -> County:
        c = cls(layout)
        lot_only: set[str] = set()
        other: set[str] = set()
        for legal, uids in tied:
            every = parts(legal)
            read = [parse(x) for x in every]
            names = {g.name if g else "" for g in read}
            if len(names) != 1:
                continue  # which parcel goes with which part is not printed
            if len(uids) == 1:
                platted = all(g and (g.lots or g.units) for g in read)
                (lot_only if platted and not any(map(section, every)) else other).add(uids[0])
            for g in read:
                if g is None:
                    continue
                words = g.name.split()
                for p in uids:
                    sub = layout.subdivision_of(p)
                    c.subdivisions[g.name].add(sub)
                    c.starts[words[0]].add(sub)
                    c.starts[" ".join(words[:2])].add(sub)
                    if len(read) == 1:
                        c.printed[g].add(p)
                        if len(uids) == 1 and g.units:
                            c.units[p].add((g.units, g.building))
        for p in parcels:
            c.by_subdivision[layout.subdivision_of(p)].append(
                (p, layout.numbers(p, layout.block), layout.numbers(p, layout.lot)))  # fmt: skip
            if p not in lot_only or p in other:
                c.by_section[layout.section_of(p)].append(p)
        return c

    def _on(self, subs: set[str], lots: set[int], block: str) -> Iterable[str]:
        for sub in subs:
            for p, b, n in self.by_subdivision.get(sub, ()):
                if lots and n and not n & lots:
                    continue
                if lots and b and block.isdigit() and int(block) not in b:
                    continue
                yield p

    def _unit_fits(self, p: str, g: Legal) -> bool:
        own = self.units.get(p)
        return not own or any((g.units & u or not u) and (not g.building or not b
                              or b == g.building) for u, b in own)  # fmt: skip

    def part(self, text: str) -> tuple[set[str], str]:
        """The parcels one part could mean, and how it was read ("" when it was not)."""
        g = parse(text)
        if g and g.name in self.subdivisions:
            found = set(self._on(self.subdivisions[g.name], set(g.lots), g.block))
            if g.units:
                found = {p for p in found if self._unit_fits(p, g)}
            found |= self.printed.get(g, set())
            if not g.lots and not g.units:  # a name alone beside a section: either could be it
                found |= set(self.by_section.get(section(text), ()))
            return found, "lot" if g.lots else "unit" if g.units else "subdivision"
        if (where := section(text)) and where in self.by_section:
            return set(self.by_section[where]), "section"
        if g:
            words = g.name.split()
            subs = self.starts.get(" ".join(words[:2])) or self.starts.get(words[0])
            numbers = set(g.lots) or {n for u in g.units if (n := _number(u)) is not None}
            if subs and numbers:
                return set(self._on(subs, numbers, g.block)), "like_name"
        return set(), ""

    def places(self, legal: str | None) -> tuple[dict[str, str], bool]:
        """{parcel: how} a legal could mean, and whether every part of it was read."""
        found: dict[str, str] = {}
        every = parts(legal)
        read = bool(every) and not _MORE.search((legal or "").upper())
        for text in every:
            uids, how = self.part(text)
            if len(uids) > MAX_PLACES:
                uids = set()
            read = read and bool(uids) and how != "like_name"  # too often another plat
            for p in uids:
                found.setdefault(p, how)
        return found, read


def tied_sql(layout: Layout) -> str:
    """Every tied document of a county's source: (instrument_uid, legal, parcels), in order. One
    tied by its lot (equity.lot_links) is left out: a reading can not teach itself."""
    return f"""
        SELECT t.instrument_uid, any_value(t.legal_desc_raw), list(DISTINCT x.parcel_uid)
        FROM legal_texts t JOIN instrument_parcels x USING (source_id, instrument_uid)
        WHERE t.source_id = '{layout.source_id}' AND left(x.parcel_uid, 5) = '{layout.fips}'
          AND coalesce(x.method, '') <> 'legal_desc_rule'
        GROUP BY 1 ORDER BY 1"""  # noqa: S608


def store(con: duckdb.DuckDBPyConnection, log: Any = lambda _m: None,
          config_dir: Path | None = None) -> int:  # fmt: skip
    """mortgage_lots: each mortgage with no parcel and each property its legal could mean, for
    the counties config/parcel_lots.yaml lists. fully_read is false when a part of the legal
    could not be read, so the mortgage could be on other properties too."""
    from equity.search_index import _sort_work

    work = _sort_work(con)
    work.mkdir(parents=True, exist_ok=True)
    path = work / "mortgage_lots.jsonl"
    n = 0
    with path.open("w") as out:
        for lay in layouts(config_dir):
            tied = [(legal, uids) for _, legal, uids in con.execute(tied_sql(lay)).fetchall()]
            if not tied:
                continue
            roll = [str(p) for (p,) in con.execute(
                "SELECT DISTINCT parcel_uid FROM parcels WHERE left(parcel_uid, 5) = ? "
                "ORDER BY 1", [lay.fips]).fetchall()]  # fmt: skip
            county = County.learn(lay, roll, tied)
            loose = con.execute(f"""
                SELECT t.instrument_uid, t.legal_desc_raw FROM legal_texts t
                JOIN instruments i USING (source_id, instrument_uid)
                ANTI JOIN (SELECT * FROM instrument_parcels WHERE parcel_uid IS NOT NULL) x
                  ON x.source_id = t.source_id AND x.instrument_uid = t.instrument_uid
                WHERE t.source_id = ? AND i.doc_type IN {MORTGAGES}
                ORDER BY 1""", [lay.source_id]).fetchall()  # noqa: S608  # fmt: skip
            for uid, legal in loose:
                found, read = county.places(legal)
                for p in sorted(found):
                    out.write(json.dumps({"source_id": lay.source_id, "instrument_uid": uid,
                                          "parcel_uid": p, "how": found[p],
                                          "fully_read": read}) + "\n")  # fmt: skip
                    n += 1
    con.execute("DELETE FROM mortgage_lots")
    if n:
        con.execute("INSERT INTO mortgage_lots SELECT source_id, instrument_uid, parcel_uid, how, "
                    "fully_read FROM read_json(?, format = 'newline_delimited', columns = "
                    "{source_id: 'VARCHAR', instrument_uid: 'VARCHAR', parcel_uid: 'VARCHAR', "
                    "how: 'VARCHAR', fully_read: 'BOOLEAN'}) ORDER BY parcel_uid, instrument_uid",
                    [str(path)])  # fmt: skip
    path.unlink(missing_ok=True)
    log(f"mortgage_lots {n:,}")
    return n
