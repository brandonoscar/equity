"""The names on a county's documents and on its owner list, compared word by word. Used by the
checks of equity.county_guide_score, by a plat code that an owner teaches (`owner_teaches`), and
by the writer of equity.county_guides, which leaves out a release whose people are not the
loan's. Exact words only: no likeness score, no AI."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from functools import cache
from itertools import product
from pathlib import Path
from typing import NamedTuple

import duckdb

from equity.county_guides import Doc, Guide, files
from equity.deed_links import _current
from equity.matching.orgs import classify

MANY = 30  # an owner of more parcels than this, a builder say, teaches no plat code
# Words that are not part of a person's or a company's own name.
_NOT_NAME = frozenset({
    "JR", "SR", "II", "III", "IV", "ET", "AL", "UX", "VIR", "ETAL", "ETUX", "ETVIR", "AKA", "FKA",
    "NKA", "DBA", "THE", "OF", "AND", "TRUST", "TRUSTEE", "TRUSTEES", "TR", "TRS", "TTEE", "REV",
    "REVOCABLE", "LIVING", "FAMILY", "ESTATE", "EST", "LIFE", "HEIRS", "DECD", "DECEASED", "LLC",
    "INC", "CORP", "CORPORATION", "CO", "COMPANY", "LTD", "LP", "LLP", "PLLC", "NA", "FSB",
    "LIMITED", "LIABILITY", "PARTNERSHIP", "INCORPORATED", "ASSN", "ASSOCIATION", "DTD", "DATED",
    "HUSBAND", "WIFE", "CUSTODIAN",
})  # fmt: skip

# A company's ending written letter by letter: 'L L C', 'P C', 'N A'.
_SPELLED = re.compile(r"\b(?:L L C|P L L C|L L P|L P|P C|N A|F S B|L T D|I N C)\b")


class Name(NamedTuple):
    words: frozenset[str]  # its own words, without suffixes, titles and single letters
    org: bool
    text: str  # the whole name in capitals, without punctuation or a trailing THE


@cache
def words(raw: str) -> Name:
    bare_text = " ".join(re.sub(r"[^A-Z0-9 ]+", " ", re.sub(r"[.']", "", raw.upper())).split())
    text = _SPELLED.sub(lambda m: m[0].replace(" ", ""), bare_text).removesuffix(" THE")
    got = frozenset(w for w in text.split() if len(w) > 1 and w not in _NOT_NAME)
    org = classify(raw).party_kind == "org" or (
        text != bare_text and classify(text).party_kind == "org")  # fmt: skip
    return Name(got, org, text)


def same(name: Name, other: Name) -> bool:
    """The same text; or, for a person, two of the name's words in the other; or, for a
    company, the same words, or two or more words that the other holds in full."""
    if name.text and name.text == other.text:
        return True
    if not name.org:
        return len(name.words & other.words) >= 2
    small, big = sorted((name.words, other.words), key=len)
    return bool(small) and (small == big or (len(small) >= 2 and small <= big))


def family(name: Name, listed: Name) -> bool:
    """The list prints one of the name's words alone (a family's trust), or both begin with the
    same surname: neither right nor wrong. Many indexes keep one of two borrowers."""
    if len(listed.words) == 1:
        return listed.words <= name.words
    a, b = name.text.split()[0], listed.text.split()[0]
    return a == b and a in name.words and not listed.org


def shared(mine: Sequence[Name], theirs: Sequence[Name]) -> bool | None:
    """Do two papers have a name in common? None: one of them has none, or they share a surname
    alone (the husband on the release, the wife on the loan)."""
    if any(same(n, o) for n in mine for o in theirs):
        return True
    pairs = [(n, o) for n, o in product(mine, theirs) if not n.org and not o.org]
    if any(family(n, o) for n, o in pairs):
        return None
    return False if mine and theirs else None


class Owners:
    """The names on one county's owner list."""

    def __init__(self, names: Mapping[str, Iterable[str]]) -> None:
        self.of: dict[str, tuple[Name, ...]] = {}
        self._by_word: dict[str, set[str]] = defaultdict(set)
        self._found: dict[Name, set[str]] = {}
        for uid, raw in names.items():
            self.of[uid] = tuple(n for n in map(words, raw) if n.text)  # '|' is no name
            for w in frozenset().union(*(n.words for n in self.of[uid])):
                self._by_word[w].add(uid)

    def has(self, parcel: str, names: Iterable[Name]) -> bool:
        return any(same(n, o) for n in names for o in self.of.get(parcel, ()))

    def parcels(self, names: Iterable[Name]) -> set[str]:
        """Every parcel one of these names is on."""
        out: set[str] = set()
        for name in names:
            if name not in self._found:
                self._found[name] = self._search(name)
            out |= self._found[name]
        return out

    def _search(self, name: Name) -> set[str]:
        """same() needs two shared words from a name of two or more, so a parcel must be on the
        lists of two of them: start from the rarer ones."""
        lists = sorted((self._by_word.get(w, set()) for w in name.words), key=len)
        near = set(lists[0]) if len(lists) == 1 else set()
        for i, some in enumerate(lists[:-1]):
            near |= {p for p in some if any(p in other for other in lists[i + 1 :])}
        return {p for p in near if any(same(name, o) for o in self.of[p])}


def by_part(lake: Path, source: str, *tables: str) -> list[tuple[list[str], ...]]:
    """The files of the tables, part by part: a build writes a part's rows under one number in
    every table, a large one in pieces (00001.parquet, 00001_1.parquet). Parts that lack one of
    the tables are left out."""
    parts: list[dict[str, list[str]]] = []
    for table in tables:
        at: dict[str, list[str]] = defaultdict(list)
        for f in files(lake, source, table):
            at[re.sub(r"_\d+$", "", Path(f).stem)].append(f)
        parts.append(at)
    return [tuple(at[part] for at in parts) for part in parts[0]
            if all(part in at for at in parts)]  # fmt: skip


def owner_list(con: duckdb.DuckDBPyConnection, lake: Path, guide: Guide) -> Owners:
    out: dict[str, list[str]] = defaultdict(list)
    for owned, named in by_part(lake, guide.roll, "owner_snapshot", "party"):
        sql = f"""SELECT DISTINCT o.parcel_uid, p.raw_name FROM {_current(con, owned)} o
            JOIN {_current(con, named)} p USING (party_id)
            WHERE left(o.parcel_uid, 5) = ? ORDER BY ALL"""  # noqa: S608
        for uid, raw in con.execute(sql, [guide.county]).fetchall():
            out[uid].append(raw)
    return Owners(out)


def list_date(con: duckdb.DuckDBPyConnection, lake: Path, guide: Guide) -> date | None:
    """The day the owner list's names run to: the guide's owners_as_of, else the day it was
    read."""
    paths = files(lake, guide.roll, "owner_snapshot")
    if guide.owners_as_of or not paths:
        return guide.owners_as_of
    got = con.execute(f"SELECT max(observed_on) FROM {_current(con, paths)}").fetchall()  # noqa: S608
    return got[0][0] if got else None


class People:
    """The names on the documents of a county, by document and role; `only`: these alone."""

    def __init__(self, con: duckdb.DuckDBPyConnection, lake: Path, guide: Guide,
                 only: Iterable[str] | None = None) -> None:  # fmt: skip
        self.guide = guide
        self.names: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
        self._sides: dict[str, list[Name]] = {}
        where = ""
        if only is not None:
            con.execute("CREATE OR REPLACE TEMP TABLE cg_people (uid VARCHAR)")
            con.execute("INSERT INTO cg_people SELECT unnest(?)", [sorted(only)])
            where = "WHERE i.instrument_uid IN (SELECT uid FROM cg_people)"
        for on_paper, named in by_part(lake, guide.source_id, "instrument_party", "party"):
            for uid, role, raw in con.execute(f"""SELECT i.instrument_uid, i.role, p.raw_name
                    FROM {_current(con, on_paper)} i JOIN {_current(con, named)} p
                    USING (party_id) {where} ORDER BY i.instrument_uid, i.seq""").fetchall():  # noqa: S608
                for n in guide.split_names.split(raw) if guide.split_names else [raw]:
                    if n.strip() and not any(rx.search(n) for rx in guide.skip_names):
                        self.names[uid][role].append(n.strip())

    def side(self, doc: Doc) -> list[Name]:
        """The owner-side names of a document: the first listed role that has any."""
        if doc.uid not in self._sides:
            got = self.names.get(doc.uid, {})
            role = next((r for r in self.guide.owner_roles(doc) if got.get(r)), None)
            self._sides[doc.uid] = [n for n in map(words, got[role]) if n.text] if role else []
        return self._sides[doc.uid]


class Taught:
    """The parcels of the owner side of a document of any age (`owner_teaches`: the lot and block
    must be equal too, so an old document teaches as well as a new one)."""

    def __init__(self, people: People, owners: Owners, as_of: date | None) -> None:
        self.people, self.owners, self.as_of = people, owners, as_of

    def __call__(self, doc: Doc) -> set[str]:
        names = self.people.side(doc) if self.as_of and doc.recorded_on <= self.as_of else []
        got = self.owners.parcels(names) if names else set()
        return got if len(got) <= MANY else set()
