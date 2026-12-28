"""Which properties a mortgage's printed lot could mean (exact rules, no AI).

A mortgage that names no parcel often prints a legal description: a subdivision, a block and a
lot. In a county whose parcel numbers hold the lot (config/parcel_lots.yaml), that is enough to
list the properties it could be on. Nothing here ties a mortgage to a parcel: the list says which
properties can not be ruled out (equity.mortgage_search).

The county's own records say which subdivision a printed name is: every document already tied to
a parcel prints the name beside a parcel number. For each part of a legal (parts are split by ;):

  lot          known subdivision name, a lot: the parcels of that subdivision with that lot, and
               that block when both print a number
  unit         known name, a condominium unit: the subdivision's parcels, less those whose own
               records print only other units or buildings
  subdivision  known name, neither: every parcel of it
  like_name    a name no tied record prints: the subdivisions whose names start with the same two
               words (else the same word), held to the lot or unit number and the block
  section      no usable name, but a section/township/range: that section's parcels, less those
               whose own records only ever print a lot
  (unread)     none of these. The mortgage is not fully read, and the lot says nothing of it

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

_LOT = re.compile(r"\b(LOTS?|BLKS?|BLOCKS?)\b")
_UNIT = re.compile(r"\b(UNITS?|APTS?|BLDGS?)\b")
_BLOCK_NO = re.compile(r"\b(?:BLKS?|BLOCKS?) ([A-Z0-9]+)")
_LOT_NOS = re.compile(r"\bLOTS? ((?:(?!BLK|BLOCK|UNIT|BLDG|APT|LOT)[A-Z0-9-]+ ?)+)")
_UNIT_NO = re.compile(r"\b(?:UNITS?|APTS?) ?([A-Z0-9]+(?:-[A-Z0-9]+)?)")
_BLDG_NO = re.compile(r"\bBLDGS? ?([A-Z0-9]+(?:-[A-Z0-9]+)?)")
_NO_NAME = re.compile(r"\bSEE INSTRUMENT|\bMETES\b")
_SECTION = re.compile(r"(\d{1,2})[/-](\d{1,2})[/-](\d{1,2})\s*$")  # 12/33/39
_NUMBER_ONLY = re.compile(r"\s*[\d.\- ]+\s*")  # the parcel number printed as a part of its own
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
    section: tuple[int, int]
    subdivision: tuple[int, int]
    block: tuple[int, int]
    lot: tuple[int, int]

    def cut(self, parcel_uid: str, part: str) -> str:
        start, length = getattr(self, part)
        digits = re.sub(r"[^A-Z0-9]", "", parcel_uid.split("-", 1)[1])
        return digits[start : start + length]


def layouts(config_dir: Path | None = None) -> list[Layout]:
    rows = _load("parcel_lots.yaml", config_dir).get("counties") or {}
    fields = ("section", "subdivision", "block", "lot")
    return [
        Layout(str(fips), r["source_id"], *(tuple(r[k]) for k in fields))
        for fips, r in rows.items()
    ]


def _key(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", s).lstrip("0")


def _number(word: str) -> int | None:
    m = re.fullmatch(r"(\d+)[A-Z]?", word.replace("-", ""))
    return int(m[1]) if m else None


def parts(legal: str | None) -> list[str]:
    return [p for p in (legal or "").split(";") if p.strip() and not _NUMBER_ONLY.fullmatch(p)]


def parse(part: str) -> Legal | None:
    """One part of a legal. The name is what comes before the lot or block; UNIT stays in the
    name when a lot follows (VERO LAKE ESTATES UNIT J LOT 5 is a subdivision's unit J)."""
    s = " ".join(re.sub(r"[^A-Z0-9 -]+", " ", part.upper()).split())
    if not s or _NO_NAME.search(s):
        return None
    platted = _LOT.search(s)
    m = platted or _UNIT.search(s)
    name = " ".join(re.split(r"[ -]+", s[: m.start()] if m else s)).strip()
    tail = s[m.start() :] if m else ""
    if not name:
        return None
    lots: set[int] = set()
    for g in _LOT_NOS.finditer(tail):
        for w in g[1].split():
            r = re.fullmatch(r"(\d+)-(\d+)", w)
            if r and int(r[1]) < int(r[2]) < int(r[1]) + MAX_LOT_RANGE:
                lots |= set(range(int(r[1]), int(r[2]) + 1))
            elif (n := _number(w)) is not None:
                lots.add(n)
    block, bldg = _BLOCK_NO.search(tail), _BLDG_NO.search(tail)
    units = frozenset() if platted else frozenset(_key(u) for u in _UNIT_NO.findall(tail))
    return Legal(name, block[1] if block else "", frozenset(lots), units,
                 _key(bldg[1]) if bldg else "")  # fmt: skip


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
    by_subdivision: dict[str, list[tuple[str, str, str]]] = field(
        default_factory=lambda: defaultdict(list))  # fmt: skip
    by_section: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))

    @classmethod
    def learn(
        cls, layout: Layout, parcels: Iterable[str], tied: Iterable[tuple[str | None, list[str]]]
    ) -> County:
        c = cls(layout)
        lot_only: set[str] = set()
        other: set[str] = set()
        for legal, uids in tied:
            every = parts(legal)
            if len(every) != 1:
                continue  # which parcel goes with which part is not printed
            g = parse(every[0])
            if len(uids) == 1:
                platted = g and (g.lots or g.units) and not _SECTION.search(every[0].strip())
                (lot_only if platted else other).add(uids[0])
            if g is None:
                continue
            words = g.name.split()
            for p in uids:
                sub = layout.cut(p, "subdivision")
                c.subdivisions[g.name].add(sub)
                c.starts[words[0]].add(sub)
                c.starts[" ".join(words[:2])].add(sub)
                c.printed[g].add(p)
                if len(uids) == 1 and g.units:
                    c.units[p].add((g.units, g.building))
        for p in parcels:
            c.by_subdivision[layout.cut(p, "subdivision")].append(
                (p, layout.cut(p, "block"), layout.cut(p, "lot")))  # fmt: skip
            if p not in lot_only or p in other:
                c.by_section[layout.cut(p, "section")].append(p)
        return c

    def _on(self, subs: set[str], lots: set[int], block: str) -> Iterable[str]:
        for sub in subs:
            for p, b, n in self.by_subdivision.get(sub, ()):
                if lots and n.isdigit() and int(n) not in lots:
                    continue
                if lots and block.isdigit() and b.isdigit() and int(b) != int(block):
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
            return found, "lot" if g.lots else "unit" if g.units else "subdivision"
        if m := _SECTION.search(text.strip()):
            section = "".join(f"{int(x):02d}" for x in m.groups())
            if section in self.by_section:
                return set(self.by_section[section]), "section"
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
        read = bool(every)
        for text in every:
            uids, how = self.part(text)
            read = read and bool(uids)
            for p in uids:
                found.setdefault(p, how)
        return found, read


def tied_sql(layout: Layout) -> str:
    """Every tied document of a county's source: (instrument_uid, legal, parcels), in order."""
    return f"""
        SELECT t.instrument_uid, any_value(t.legal_desc_raw), list(DISTINCT x.parcel_uid)
        FROM legal_texts t JOIN instrument_parcels x USING (source_id, instrument_uid)
        WHERE t.source_id = '{layout.source_id}' AND left(x.parcel_uid, 5) = '{layout.fips}'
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
