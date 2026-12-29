"""How often a county's reading guide is right, measured on stored files with facts the guide's
rules did not use. Counts and shares of counts only: nothing here is a score of a person or a
debt, and nothing is written but the guide's own `measured` block (with --save).

    uv run python -m equity.county_guide_score pa.butler.recorder_index            # held-out half
    uv run python -m equity.county_guide_score pa.butler.recorder_index --half tune --show wrong
    uv run python -m equity.county_guide_score pa.butler.recorder_index --half all --show list-day
    uv run python -m equity.county_guide_score pa.butler.recorder_index --save

Files with an even number are for tuning a guide, files with an odd number for the numbers it
reports (--half). A document that taught a rule something is tested with its own lesson left out.
Checks use every loaded file of the half; --shares-from FILE (a JSON list of file names) counts
the shares tied on those files alone, for when extra days were loaded to have more to check.

Each check looks at documents one rule tied to exactly one parcel:

  owner        the owner side of the document against the names the owner list has for the
               parcel, on documents recorded in the 6 months before the list's date
               (owners_as_of, else the day it was read). right: one of its names is on it (on a
               deed, the buyer, or the seller when the list has not caught up), or they sold the
               parcel later: by a deed that the county's own list prints for it, or whose buyer
               is the owner on the list (or sold it on in the same way). A writ or a statutory
               lien may name the owner of the tax year, so there a sale since January 1 of the
               year before counts too. wrong: they are
               on another parcel of the county and not on this one. unknown: on no parcel (the
               land was sold, or the person moved away), or the list has the same surname with
               another first name, or alone (many indexes keep one name of a couple). A floor:
               someone who sold this parcel and bought another, or has a namesake, counts as
               wrong. Documents with companies alone are left out (builders
               and landlords sell quickly), and so are releases (a loan is often paid off
               because the land was sold)
  deed         the list prints this document as the last deed of some parcel (not for rules
               that read the assessor's own deed reference). right: it is the tied one
  <check id>   a key of the guide's `checks`, printed on the document and known for the parcel
  <rule id>    another rule that ties the same document to exactly one parcel by another fact.
               Rules that read the same fact (two spellings of one number) do not test each
               other (Rule.facts, or the rule's own `fact`), and a learned rule does not test
               the rules above it, which taught it

A citation (a release that prints the loan's book and page) is checked against the one paper it
found:

  same_name    the owner side of both (the borrower of the release is the borrower of the loan)
  any_name     any name of both, on either side: an assignment often names the two lenders
               alone. Names that more than one document in fifty has are left out
               Both: unknown when the two papers share a surname only (one of a couple on each)
  amount       the guide's `amount` pattern reads the same amount on both

`chance` is the share right after shuffling the parcels (or the papers found) among the same
documents. A rule is `links` for a document type with 150 or more checked documents and at least
98% right on one check, and no check of that size under 95%, after taking off what chance alone
would give. Otherwise `possible`. A rule that reads the county's own parcel number reads it the
same way on every type: once it passes on one type it is `links` for the others too
(`tested_on`), unless 20 or more of a type's own papers are right less than 95 times in 100.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from functools import cache
from itertools import product
from pathlib import Path
from typing import Any, NamedTuple

import duckdb
import yaml

from equity.county_guides import (
    LAKE,
    LEARNED,
    Citation,
    Doc,
    Guide,
    Result,
    Rule,
    Ties,
    _part_no,
    build,
    files,
    load,
    parse,
    path_of,
    tidy,
)
from equity.deed_links import _current
from equity.matching.orgs import classify
from equity.schema.clock import system_clock

MARK = "# --- written by equity.county_guide_score; do not edit below this line ---"
ENOUGH, RIGHT, NEVER_UNDER = 150, 0.98, 0.95
WINDOW_DAYS = 183  # the older the document, the more often the land was sold since
MANY = 30  # an owner of more parcels than this, a builder say, teaches no plat code
MIN_DOCS = 20  # a document type with fewer documents is not reported
# Words that are not part of a person's or a company's own name.
_NOT_NAME = frozenset({
    "JR", "SR", "II", "III", "IV", "ET", "AL", "UX", "VIR", "ETAL", "ETUX", "ETVIR", "AKA", "FKA",
    "NKA", "DBA", "THE", "OF", "AND", "TRUST", "TRUSTEE", "TRUSTEES", "TR", "TRS", "TTEE", "REV",
    "REVOCABLE", "LIVING", "FAMILY", "ESTATE", "EST", "LIFE", "HEIRS", "DECD", "DECEASED", "LLC",
    "INC", "CORP", "CORPORATION", "CO", "COMPANY", "LTD", "LP", "LLP", "PLLC", "NA", "FSB",
    "LIMITED", "LIABILITY", "PARTNERSHIP", "INCORPORATED", "ASSN", "ASSOCIATION", "DTD", "DATED",
    "HUSBAND", "WIFE", "CUSTODIAN",
})  # fmt: skip
# The borrower of a loan just paid off has often just sold the land, so the owner list cannot
# test a release. A deed is right when the list names its buyer, or still names its seller.
_NO_OWNER_CHECK = frozenset({"RELEASE", "PARTIAL_RELEASE"})

# A tax writ or lien names whoever owned the land in the tax year, often the year before.
_LAST_YEARS_OWNER = frozenset({"EXECUTION", "STATUTORY_LIEN"})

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


def _family(name: Name, listed: Name) -> bool:
    """The list prints one of the name's words alone (a family's trust), or both begin with the
    same surname: neither right nor wrong. Many indexes keep one of two borrowers."""
    if len(listed.words) == 1:
        return listed.words <= name.words
    a, b = name.text.split()[0], listed.text.split()[0]
    return a == b and a in name.words and not listed.org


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


@dataclass
class Tally:
    right: int = 0
    wrong: int = 0
    unknown: int = 0
    chance: float = 0.0
    wrong_docs: list[str] = field(default_factory=list)

    @property
    def n(self) -> int:
        return self.right + self.wrong

    def row(self) -> dict[str, Any]:
        out: dict[str, Any] = {"right": self.right, "of": self.n}
        if self.unknown:
            out["unknown"] = self.unknown
        return {**out, "chance": round(self.chance, 4)}


@dataclass
class Verdict:
    """`links` when one check of 150 or more says at least 98 in 100, and none under 95. What
    chance alone would give is taken off first: (share - chance) / (1 - chance)."""

    good: bool = False
    bad: bool = False

    def add(self, t: Tally) -> None:
        if t.n >= ENOUGH:
            share = (t.right / t.n - t.chance) / (1 - t.chance) if t.chance < 1 else 0.0
            self.good, self.bad = self.good or share >= RIGHT, self.bad or share < NEVER_UNDER

    def __str__(self) -> str:
        return "links" if self.good and not self.bad else "possible"


Judge = Callable[[Doc, str], bool | None]  # right, wrong, or None: the check says nothing


def tally(pairs: Sequence[tuple[Doc, str]], judge: Judge, rounds: int = 3) -> Tally:
    t = Tally()
    used = []
    for doc, parcel in pairs:
        ok = judge(doc, parcel)
        if ok is None:
            t.unknown += 1
            continue
        used.append((doc, parcel))
        t.right += ok
        if not ok:
            t.wrong += 1
            t.wrong_docs.append(doc.uid)
    rng = random.Random(7)  # noqa: S311 - the same shuffle every run
    hits = n = 0
    for _ in range(rounds if len(used) > 1 else 0):
        shuffled = [p for _, p in used]
        rng.shuffle(shuffled)
        for (doc, own), parcel in zip(used, shuffled, strict=True):
            if own != parcel:
                n += 1
                hits += judge(doc, parcel) is True
    t.chance = hits / n if n else 0.0
    return t


class Scorer:
    def __init__(self, con: duckdb.DuckDBPyConnection, lake: Path, guide: Guide, half: str,
                 shares_from: Iterable[str] | None = None) -> None:  # fmt: skip
        self.guide, self.half = guide, half
        self.spread = None if shares_from is None else {_part_no(n) for n in shares_from}
        self.names = self._parties(con, lake)
        self.owners = Owners(self._owner_names(con, lake))
        self.as_of = guide.owners_as_of or self._read_on(con, lake)
        self._sides: dict[str, list[Name]] = {}
        self._results: dict[tuple[str, str], Result] = {}
        self._common: set[Name] | None = None
        self.ties: Ties = build(con, lake, guide, owned=self.owned)
        self.docs = [d for d in self.ties.docs if self.scored(d)]
        self._find_sales()

    def scored(self, doc: Doc) -> bool:
        return self.half == "all" or (doc.part >= 0 and doc.part % 2 == (self.half == "held"))

    def in_spread(self, doc: Doc) -> bool:
        return self.spread is None or doc.part in self.spread

    def _parties(self, con: duckdb.DuckDBPyConnection,
                 lake: Path) -> dict[str, dict[str, list[str]]]:  # fmt: skip
        out: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
        src = self.guide.source_id
        have = {Path(f).name: f for f in files(lake, src, "party")}
        for f in files(lake, src, "instrument_party"):
            if Path(f).name not in have:
                continue
            for uid, role, raw in con.execute(f"""SELECT i.instrument_uid, i.role, p.raw_name
                    FROM {_current(con, [f])} i JOIN {_current(con, [have[Path(f).name]])} p
                    USING (party_id) ORDER BY i.instrument_uid, i.seq""").fetchall():  # noqa: S608
                for n in self.guide.split_names.split(raw) if self.guide.split_names else [raw]:
                    if n.strip() and not any(rx.search(n) for rx in self.guide.skip_names):
                        out[uid][role].append(n.strip())
        return out

    def _owner_names(self, con: duckdb.DuckDBPyConnection, lake: Path) -> dict[str, list[str]]:
        out: dict[str, list[str]] = defaultdict(list)
        have = {Path(f).name: f for f in files(lake, self.guide.roll, "party")}
        for f in files(lake, self.guide.roll, "owner_snapshot"):
            if Path(f).name in have:
                sql = f"""SELECT DISTINCT o.parcel_uid, p.raw_name FROM {_current(con, [f])} o
                    JOIN {_current(con, [have[Path(f).name]])} p USING (party_id)
                    WHERE left(o.parcel_uid, 5) = ? ORDER BY ALL"""  # noqa: S608
                for uid, raw in con.execute(sql, [self.guide.county]).fetchall():
                    out[uid].append(raw)
        return out

    def side(self, doc: Doc) -> list[Name]:
        """The owner-side names of a document: the first listed role that has any."""
        if doc.uid not in self._sides:
            got = self.names.get(doc.uid, {})
            role = next((r for r in self.guide.owner_roles(doc) if got.get(r)), None)
            self._sides[doc.uid] = [n for n in map(words, got[role]) if n.text] if role else []
        return self._sides[doc.uid]

    def result(self, rule: Rule, doc: Doc) -> Result:
        got = self._results.get((rule.id, doc.uid))
        if got is None:
            got = self._results[(rule.id, doc.uid)] = self.ties.result(rule, doc)
        return got

    def first(self, doc: Doc) -> tuple[Rule | None, Result]:
        """Ties.first, without working anything out twice."""
        for rule in self.guide.ties:
            got = self.result(rule, doc)
            if got.parcels:
                return rule, got
        return None, Result()

    def _find_sales(self) -> None:
        """Who sold each parcel, and when, by deeds that something besides the printed text puts
        on it: the county's own list prints the deed for the parcel, or the deed's buyer is the
        parcel's owner on the list, or is the seller of a later deed of this kind."""
        self.sold: dict[str, list[tuple[date, list[Name]]]] = defaultdict(list)
        lists = [r for r in self.guide.ties if r.kind == "same_paper"]
        deeds = [d for d in self.ties.docs if d.doc_type == "DEED"]
        for d in sorted(deeds, key=lambda d: (d.recorded_on, d.uid), reverse=True):
            place = self.ties.place_of(d)
            on = (
                set(self.ties.roll.deeds.get(place, ()))
                if self.ties.alone(place) and place
                else set()
            )
            on |= {p for r in lists for p in self.result(r, d).parcels}
            got = self.first(d)[1].parcels
            if len(got) == 1 and self.held(got[0], self.side(d), d.recorded_on):
                on.add(got[0])
            sellers = [words(n) for n in self.names.get(d.uid, {}).get("grantor", [])]
            for p in on if sellers else ():
                self.sold[p].append((d.recorded_on, sellers))

    def held(self, parcel: str, names: Sequence[Name], day: date) -> bool:
        """The list has one of these names on the parcel, or they sold it after that day."""
        return self.owners.has(parcel, names) or any(
            day < sold and any(same(n, o) for n in names for o in sellers)
            for sold, sellers in self.sold.get(parcel, ()))  # fmt: skip

    def owned(self, doc: Doc) -> set[str]:
        """The parcels of the owner side of a document of any age (owner_teaches: the lot and
        block must be equal too, so an old document teaches as well as a new one)."""
        names = self.side(doc) if self.as_of and doc.recorded_on <= self.as_of else []
        got = self.owners.parcels(names) if names else set()
        return got if len(got) <= MANY else set()

    def in_window(self, doc: Doc) -> bool:
        return self.as_of is not None and (
            0 <= (self.as_of - doc.recorded_on).days <= WINDOW_DAYS)  # fmt: skip

    def _read_on(self, con: duckdb.DuckDBPyConnection, lake: Path) -> date | None:
        paths = files(lake, self.guide.roll, "owner_snapshot")
        if not paths:
            return None
        got = con.execute(f"SELECT max(observed_on) FROM {_current(con, paths)}").fetchone()  # noqa: S608
        return got[0] if got else None

    # --- the checks

    def judge_owner(self, doc: Doc, parcel: str) -> bool | None:
        names = self.side(doc)
        listed = self.owners.of.get(parcel)
        if not listed or doc.doc_type in _NO_OWNER_CHECK:
            return None
        people = [n for n in names if not n.org and len(n.words) > 1]
        if not people:
            return None
        sellers = self.names[doc.uid].get("grantor", []) if doc.doc_type == "DEED" else []
        day = doc.recorded_on
        if doc.doc_type in _LAST_YEARS_OWNER:
            day = date(day.year - 2, 12, 31)  # sold on or after January 1 of the year before
        if self.held(parcel, names, day) or self.owners.has(parcel, map(words, sellers)):
            return True
        if any(_family(n, o) for n in people for o in listed):
            return None  # the husband on the paper, the wife on the list
        return False if self.owners.parcels(names) else None

    def judge_deed(self, doc: Doc, parcel: str) -> bool | None:
        place = self.ties.place_of(doc)
        on_list = self.ties.roll.deeds.get(place) if place else None
        if not on_list or doc.doc_type != "DEED" or not self.ties.alone(place):
            return None
        read_on = self.ties.roll.read_on
        return parcel in on_list if read_on is None or doc.recorded_on <= read_on else None

    def judge_key(self, check: Rule) -> Judge:
        reader, roll = check.document, check.roll
        if reader is None or roll is None:
            raise ValueError(f"check {check.id}: needs document and roll")

        @cache
        def keys(uid: str) -> set[str]:
            doc = self.ties.library.docs[uid]
            return {r.key for r in reader.read(doc.values(reader.source))}

        @cache
        def want(parcel: str) -> str | None:
            return roll.read(self.ties.roll.rows.get(parcel, {}))[0]

        def judge(doc: Doc, parcel: str) -> bool | None:
            got = keys(doc.uid) if check.takes(doc) else None
            return None if not got or want(parcel) is None else want(parcel) in got

        return judge

    def judge_rule(self, other: Rule) -> Judge:
        def judge(doc: Doc, parcel: str) -> bool | None:
            got = self.result(other, doc).parcels
            return got[0] == parcel if len(got) == 1 else None

        return judge

    def checks(self, rule: Rule) -> list[tuple[str, Judge]]:
        out: list[tuple[str, Judge]] = [("owner", self.judge_owner)]
        if "deed" not in rule.facts:
            out.append(("deed", self.judge_deed))
        out += [(c.id, self.judge_key(c)) for c in self.guide.checks]
        for i, other in enumerate(self.guide.ties):
            learned_here = other.kind in LEARNED and self.guide.ties.index(rule) < i
            if other.kind != "cited" and not learned_here and rule.facts.isdisjoint(other.facts):
                out.append((other.id, self.judge_rule(other)))
        return out

    # --- the report

    def report(self) -> dict[str, Any]:
        by_type: dict[str, list[Doc]] = defaultdict(list)
        for d in self.docs:
            by_type[d.doc_type].append(d)
        kinds = {t: ds for t, ds in sorted(by_type.items(), key=lambda x: -len(x[1]))
                 if len(ds) >= MIN_DOCS and t != "OTHER"}  # fmt: skip
        spread = [d for d in self.docs if self.in_spread(d)]
        days = [d.recorded_on for d in spread]
        out: dict[str, Any] = {
            "half": self.half, "files": len({d.part for d in spread}),
            "documents": len(spread), "first_day": min(days), "last_day": max(days),
            "files_checked": len({d.part for d in self.docs}),
            "owners_as_of": self.as_of, "ties": {}, "first_rule": {}, "citations": {},
        }  # fmt: skip
        self.wrong: dict[tuple[str, str, str], list[str]] = {}
        for rule in self.guide.ties:
            got = {t: row for t, ds in kinds.items() if (row := self._rule_row(rule, t, ds))}
            if rule.kind == "number" and rule.facts == {"number"}:
                _carry(got)
            if got:
                out["ties"][rule.id] = got
        for t, ds in kinds.items():
            firsts = [self.first(d)[0] for d in ds if self.in_spread(d)]
            tied = Counter(r.id for r in firsts if r)
            if tied:
                out["first_rule"][t] = {"documents": len(firsts), "tied": sum(tied.values()),
                                        **dict(sorted(tied.items()))}  # fmt: skip
        for c in self.guide.citations:
            rows = {t: row for t, ds in kinds.items() if (row := self._citation_row(c, ds))}
            if rows:
                out["citations"][c.id] = rows
        return out

    def _rule_row(self, rule: Rule, t: str, docs: Sequence[Doc]) -> dict[str, Any] | None:
        got: list[tuple[Doc, Result]] = [(d, self.result(rule, d)) for d in docs]
        spread = [r for d, r in got if self.in_spread(d)]
        if not any(r.read for r in spread):
            return None
        one = [(d, r.parcels[0]) for d, r in got if len(r.parcels) == 1]
        row: dict[str, Any] = {
            "documents": len(spread), "printed": sum(r.read > 0 for r in spread),
            "one_parcel": sum(len(r.parcels) == 1 for r in spread),
            "more_parcels": sum(len(r.parcels) > 1 for r in spread),
            "no_single_fit": sum(bool(r.several) and not r.parcels for r in spread),
        }  # fmt: skip
        checks: dict[str, Any] = {}
        verdict = Verdict()
        for name, judge in self.checks(rule):
            pairs = [p for p in one if self.in_window(p[0])] if name == "owner" else one
            result = tally(pairs, judge)
            if not result.n:
                continue
            checks[name] = result.row()
            self.wrong[(rule.id, t, name)] = result.wrong_docs
            verdict.add(result)
        row["checks"] = checks
        row["verdict"] = str(verdict)
        return row

    def _citation_row(self, c: Citation, docs: Sequence[Doc]) -> dict[str, Any] | None:
        lib = self.ties.library
        cited = [(d, x) for d in docs if (x := lib.cites(c, d))]
        if not cited:
            return None
        pairs = [(d, x.found[0]) for d, x in cited if len(x.found) == 1]
        near = [x for d, x in cited if self.in_spread(d)]
        checks: dict[str, Any] = {}
        verdict = Verdict()
        for name, judge in self.citation_checks(c):
            result = tally(pairs, judge)
            if result.n:
                checks[name] = result.row()
                verdict.add(result)
                self.wrong[(c.id, docs[0].doc_type, name)] = result.wrong_docs
        return {"documents": sum(map(self.in_spread, docs)), "printed": len(near),
                "found": sum(bool(x.found) for x in near),
                "several": sum(bool(x.several) and not x.found for x in near),
                "checks": checks, "verdict": str(verdict)}  # fmt: skip

    def citation_checks(self, c: Citation) -> list[tuple[str, Judge]]:
        lib = self.ties.library

        def shared(mine: Sequence[Name], theirs: Sequence[Name]) -> bool | None:
            if any(same(n, o) for n in mine for o in theirs):
                return True
            pairs = [(n, o) for n, o in product(mine, theirs) if not n.org and not o.org]
            if any(_family(n, o) for n, o in pairs):
                return None  # the husband on the release, the wife on the loan
            return False if mine and theirs else None

        def same_name(doc: Doc, target: str) -> bool | None:
            return shared(self.side(doc), self.side(lib.docs[target]))

        def any_name(doc: Doc, target: str) -> bool | None:
            return shared(self.rare(doc.uid), self.rare(target))

        def amount(doc: Doc, target: str) -> bool | None:
            assert c.amount is not None
            mine, theirs = (
                {a.replace(",", "") for a in c.amount.findall(tidy(d.legal or ""))}
                for d in (doc, lib.docs[target])
            )
            return bool(mine & theirs) if mine and theirs else None

        out: list[tuple[str, Judge]] = [("same_name", same_name), ("any_name", any_name)]
        return [*out, ("amount", amount)] if c.amount else out

    def rare(self, uid: str) -> list[Name]:
        """Every name of a document, without those that more than one document in fifty has."""
        if self._common is None:
            seen = Counter(n for d in self.ties.docs for n in {
                words(r) for rs in self.names.get(d.uid, {}).values() for r in rs})  # fmt: skip
            self._common = {n for n, k in seen.items() if k > max(5, len(self.ties.docs) / 50)}
        got = {words(r) for rs in self.names.get(uid, {}).values() for r in rs}
        return [n for n in got if n.text and n not in self._common]


def _carry(rows: Mapping[str, dict[str, Any]]) -> None:
    """The county's own parcel number is read in the same way on every type of document, so a
    type without a check of its own takes the verdict of the types that passed (`tested_on`),
    unless 20 or more of its own papers are right less than 95 times in 100."""
    passed = [t for t, row in rows.items() if row["verdict"] == "links"]
    for t, row in rows.items():
        low = any(c["of"] >= MIN_DOCS and c["right"] < NEVER_UNDER * c["of"]
                  for c in row["checks"].values())  # fmt: skip
        if passed and t not in passed and not low:
            row |= {"verdict": "links", "tested_on": passed}


def save(path: Path, report: Mapping[str, Any], on: date) -> Path:
    text = path.read_text().split(MARK)[0].rstrip()
    body = yaml.safe_dump({"measured": {"on": on, **report}}, sort_keys=False,
                          default_flow_style=None, width=150)  # fmt: skip
    path.write_text(f"{text}\n\n{MARK}\n{body}")
    return path


def list_day(s: Scorer) -> tuple[date | None, dict[date, list[int]]]:
    """The day the owner list's names run to, from the deeds themselves: the last day whose 14
    days up to it have the buyer on the tied parcel in at least 90 of 100 deeds (20 or more
    deeds) that have the buyer or still the seller there. And per recording day [buyer, seller].
    A list is often read weeks after the last sale it knows."""
    days: dict[date, list[int]] = defaultdict(lambda: [0, 0])
    for d in s.docs:
        parcels = s.first(d)[1].parcels if d.doc_type == "DEED" else ()
        if len(parcels) != 1:
            continue
        buyers = s.side(d)
        sellers = [words(n) for n in s.names.get(d.uid, {}).get("grantor", [])]
        on, off = (s.owners.has(parcels[0], names) for names in (buyers, sellers))
        if on != off:
            days[d.recorded_on][off] += 1
    for last in sorted(days, reverse=True):
        got = [n for day, n in days.items() if 0 <= (last - day).days < 14]
        buyers_on, both = sum(n[0] for n in got), sum(map(sum, got))
        if both >= 20 and buyers_on >= 0.9 * both and days[last][0]:
            return last, dict(sorted(days.items()))
    return None, dict(sorted(days.items()))


def show(s: Scorer, what: str, limit: int, log: Any = print) -> None:
    """Raw lines to read by eye. They hold names: for the screen only, never for a file."""
    lib = s.ties.library.docs
    if what == "list-day":
        day, days = list_day(s)
        for on, (buyer, seller) in list(days.items())[-10 * limit :]:
            log(f"  deeds of {on}: the list has the buyer on {buyer}, still the seller on {seller}")
        log(f"owners_as_of: {day}")
        return
    if what == "wrong":
        for (rule_id, t, check), uids in s.wrong.items():
            rule = next((r for r in s.guide.ties if r.id == rule_id), None)
            for uid in uids[:limit]:
                d = lib[uid]
                if rule is None:
                    log(f"WRONG {rule_id} {t} by {check}: {d.recorded_on}\n   text {d.legal}\n"
                        f"   side {dict(s.names.get(uid, {}))}")  # fmt: skip
                    continue
                got = s.ties.result(rule, d)
                log(
                    f"WRONG {rule_id} {t} by {check}: {d.recorded_on} {got.keys} {got.parcels}\n"
                    f"   text {d.legal}\n   side {dict(s.names.get(uid, {}))}\n"
                    f"   list {[o.text for p in got.parcels for o in s.owners.of.get(p, ())]}"
                )
        return
    seen: Counter[str] = Counter()
    for d in s.docs:
        rule, _ = s.first(d)
        if rule is None and d.doc_type != "OTHER" and seen[d.doc_type] < limit:
            seen[d.doc_type] += 1
            log(f"MISS {d.doc_type} <- {d.raw}: {d.recorded_on} {d.legal or d.stored}")


def lines(report: Mapping[str, Any]) -> Iterable[str]:
    yield (
        f"{report['half']} half: {report['documents']:,} documents in {report['files']} files, "
        f"{report['first_day']} to {report['last_day']}; owners as of {report['owners_as_of']}"
    )
    for rule, types in report["ties"].items():
        for t, m in types.items():
            n = m["documents"]
            yield (
                f"  {rule:18} {t:20} {n:6,} printed {m['printed'] / n:6.1%} one parcel "
                f"{m['one_parcel'] / n:6.1%} more {m['more_parcels'] / n:5.1%} no single fit "
                f"{m['no_single_fit'] / n:5.1%} | {m['verdict']} | {_checks(m['checks'])}"
            )
    for t, m in report["first_rule"].items():
        by = ", ".join(f"{k} {v:,}" for k, v in m.items() if k not in ("documents", "tied"))
        yield f"  ALL RULES {t:22} {m['documents']:6,} tied {m['tied'] / m['documents']:.1%} ({by})"
    for cid, types in report["citations"].items():
        for t, m in types.items():
            # a rare type can have papers in the half and none in the --shares-from files
            yield (
                f"  cites {cid:14} {t:20} {m['documents']:6,} printed "
                f"{m['printed'] / max(m['documents'], 1):.1%} found {m['found']:,} several "
                f"{m['several']:,} | {m['verdict']} | {_checks(m['checks'])}"
            )


def _checks(checks: Mapping[str, Any]) -> str:
    return "; ".join(
        f"{k} {c['right']}/{c['of']} ({c['right'] / c['of']:.1%}, chance {c['chance']:.1%})"
        for k, c in checks.items())  # fmt: skip


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="equity.county_guide_score")
    ap.add_argument("source")
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--guide", type=Path, default=None, help="a draft guide outside config/")
    ap.add_argument("--half", choices=("held", "tune", "all"), default="held")
    ap.add_argument("--show", choices=("wrong", "misses", "list-day"), default=None)
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--shares-from", type=Path, default=None)
    ap.add_argument("--save", action="store_true",
                    help="write the held-out result into the guide")  # fmt: skip
    args = ap.parse_args(argv)
    if args.save and args.half != "held":
        raise SystemExit("--save keeps only numbers of the held-out half")
    con = duckdb.connect()
    con.execute("SET threads = 1")
    spread = json.loads(args.shares_from.read_text()) if args.shares_from else None
    path = args.guide or path_of(args.source)
    guide = parse(yaml.safe_load(path.read_text())) if args.guide else load(args.source)
    s = Scorer(con, args.lake, guide, args.half, spread)
    report = s.report()
    for line in lines(report):
        print(line)
    if args.show:
        show(s, args.show, args.limit)
    if args.save:
        print(f"saved in {save(path, report, system_clock().date())}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
