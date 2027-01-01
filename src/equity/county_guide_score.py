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
               deed, the buyer), or they sold the parcel later, or the same day by another deed:
               one that the county's own list prints for it, or whose buyer is the owner on the
               list (or sold it on in the same way). For a rule on a second list
               (`same_paper`), not a deed that only such a list puts there. A writ or a statutory
               lien may name the owner of the tax year, so there a sale since January 1 of the
               year before counts too. wrong: they are
               on another parcel of the county and not on this one. unknown: on no parcel (the
               land was sold, or the person moved away), or the list still has the deed's seller
               (a builder is on his other lots too), or it has the same surname with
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
  <citation>   a stored citation with `tests_ties`, for a release (the owner check cannot test
               one): right when the rule ties the one paper it cites to the same parcel. Only
               a paper of a type the rule passed for by another check says anything

A citation (a release that prints the loan's book and page) is checked against the one paper it
found:

  same_name    the owner side of both (the borrower of the release is the borrower of the loan)
  any_name     any name of both, on either side: an assignment often names the two lenders
               alone. Names that more than one document in fifty has are left out
               Both: unknown when the two papers share a surname only (one of a couple on each)
  amount       the guide's `amount` pattern reads the same amount on both

`chance` is the share right after shuffling the parcels (or the papers found) among the same
documents; 1 when all are on one parcel. A rule is `links` for a document type with 150 or more
checked documents and at least 98% right on one check, no check of that size under 95% and none of
20 or more under 90%, after taking off what chance alone would give. Otherwise `possible`. A rule
that reads the county's own parcel number reads it the same way on every type: once it passes on
one type it is `links` for the others too (`tested_on`), but not for a type with a check of its
own: 150 or more papers, 20 or more that are right less than 95 times in 100, or 5 or more that are
mostly wrong. A learned rule is no better than its teacher: the check by a rule above it counts for
it only when that rule passed itself, for that type.

The documents that no rule above ties are the ones a rule adds, so they are checked by themselves
too (`alone`), for each type that passed and for those types together: with under 95% of 150 or
more right, or under 90% of 20 or more, the rule is `possible` there (`fails: alone`). After a rule
on the list's last deed the owner check leaves deeds out of this: a recent deed that is no parcel's
last deed is seldom a sale.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from functools import cache, partial
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity.county_guide_names import (
    MANY,
    Name,
    People,
    Taught,
    family,
    list_date,
    owner_list,
    same,
    shared,
    words,
)
from equity.county_guides import (
    ENOUGH,
    LAKE,
    LEARNED,
    NEVER_UNDER,
    Citation,
    Doc,
    Guide,
    Result,
    Rule,
    Ties,
    _part_no,
    build,
    load,
    parse,
    path_of,
    rules_no,
    tidy,
)
from equity.deed_links import BY_DEED
from equity.schema.clock import system_clock

__all__ = ["MANY", "Name", "Scorer", "list_day", "same", "save", "tally", "words"]

MARK = "# --- written by equity.county_guide_score; do not edit below this line ---"
RIGHT = 0.98
CLEARLY_LOW = 0.90  # a check too small to pass a rule still fails it when this few are right
WINDOW_DAYS = 183  # the older the document, the more often the land was sold since
FEW = 5  # a check this small still says no when most are wrong
MIN_DOCS = 20  # a document type with fewer documents is not reported
# The borrower of a loan just paid off has often just sold the land, so the owner list cannot
# test a release. A deed is right when the list names its buyer, or still names its seller.
_NO_OWNER_CHECK = frozenset({"RELEASE", "PARTIAL_RELEASE"})

# A tax writ or lien names whoever owned the land in the tax year, often the year before.
_LAST_YEARS_OWNER = frozenset({"EXECUTION", "STATUTORY_LIEN"})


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


def after_chance(right: int, of: int, chance: float) -> float:
    return (right / of - chance) / (1 - chance) if of and chance < 1 else 0.0


@dataclass
class Verdict:
    """`links` when one check of 150 or more says at least 98 in 100, none of that size says
    under 95, and none of 20 or more under 90. What chance alone would give is taken off first:
    (share - chance) / (1 - chance)."""

    good: bool = False
    bad: bool = False

    def add(self, t: Tally, proves: bool = True) -> None:
        """`proves` False: the check can fail the rule but not pass it."""
        share = after_chance(t.right, t.n, t.chance)
        if t.n >= ENOUGH:
            self.good = self.good or (proves and share >= RIGHT)
        if t.n >= MIN_DOCS:
            self.bad = self.bad or share < (NEVER_UNDER if t.n >= ENOUGH else CLEARLY_LOW)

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
    # all on one parcel: nothing tells them from chance
    t.chance = hits / n if n else float(len(used) > 1)
    return t


class Scorer:
    def __init__(self, con: duckdb.DuckDBPyConnection, lake: Path, guide: Guide, half: str,
                 shares_from: Iterable[str] | None = None) -> None:  # fmt: skip
        self.guide, self.half = guide, half
        self.spread = None if shares_from is None else {_part_no(n) for n in shares_from}
        self.people = People(con, lake, guide)
        self.names, self.side = self.people.names, self.people.side
        self.owners = owner_list(con, lake, guide)
        self.as_of = list_date(con, lake, guide)
        self._results: dict[tuple[str, str], Result] = {}
        self.tested: set[tuple[str, str]] = set()  # a rule and a type it passed for by itself
        self._common: set[Name] | None = None
        self.ties: Ties = build(con, lake, guide,
                                owned=Taught(self.people, self.owners, self.as_of))  # fmt: skip
        self.docs = [d for d in self.ties.docs if self.scored(d)]
        self._find_sales()

    def scored(self, doc: Doc) -> bool:
        return self.half == "all" or (doc.part >= 0 and doc.part % 2 == (self.half == "held"))

    def in_spread(self, doc: Doc) -> bool:
        return self.spread is None or doc.part in self.spread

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
        parcel's owner on the list, or is the seller of a later deed of this kind. The last field
        says that only a second list (`same_paper`) puts the deed there: no proof for that list."""
        self.sold: dict[str, list[tuple[date, list[Name], str, bool]]] = defaultdict(list)
        lists = [r for r in self.guide.ties if r.kind == "same_paper"]
        deeds = [d for d in self.ties.docs if d.doc_type == "DEED"]
        for d in sorted(deeds, key=lambda d: (d.recorded_on, d.uid), reverse=True):
            place = self.ties.place_of(d)
            on = (
                set(self.ties.roll.deeds.get(place, ()))
                if self.ties.alone(place) and place
                else set()
            )
            rule, tied = self.first(d)
            got, own = tied.parcels, rule is not None and rule.kind == "same_paper"
            if len(got) == 1 and self.held(got[0], self.side(d), d.recorded_on, d.uid, own):
                on.add(got[0])
            listed = {p for r in lists for p in self.result(r, d).parcels}
            sellers = [words(n) for n in self.names.get(d.uid, {}).get("grantor", [])]
            for p in on | listed if sellers else ():
                self.sold[p].append((d.recorded_on, sellers, d.uid, p not in on))

    def held(self, parcel: str, names: Sequence[Name], day: date, by: str,
             own: bool = False) -> bool:  # fmt: skip
        """The list has one of these names on the parcel, or they sold it after that day, or on
        that day by another deed than this one (`by`). `own`: for a rule on a second list, whose
        own word on a later deed does not count."""
        return self.owners.has(parcel, names) or any(
            (day < sold or (day == sold and by != deed)) and not (own and only_listed)
            and any(same(n, o) for n in names for o in sellers)
            for sold, sellers, deed, only_listed in self.sold.get(parcel, ()))  # fmt: skip

    def in_window(self, doc: Doc) -> bool:
        return self.as_of is not None and (
            0 <= (self.as_of - doc.recorded_on).days <= WINDOW_DAYS)  # fmt: skip

    # --- the checks

    def judge_owner(self, doc: Doc, parcel: str, own: bool = False) -> bool | None:
        names = self.side(doc)
        listed = self.owners.of.get(parcel)
        if not listed or doc.doc_type in _NO_OWNER_CHECK:
            return None
        people = [n for n in names if not n.org and len(n.words) > 1]
        if not people:
            return None
        day = doc.recorded_on
        if doc.doc_type in _LAST_YEARS_OWNER:
            day = date(day.year - 2, 12, 31)  # sold on or after January 1 of the year before
        if self.held(parcel, names, day, doc.uid, own):
            return True
        sellers = self.names[doc.uid].get("grantor", []) if doc.doc_type == "DEED" else []
        if self.owners.has(parcel, map(words, sellers)):
            return None  # the list has not caught up; a builder is on his other lots too
        if any(family(n, o) for n in people for o in listed):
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

    def judge_cited(self, rule: Rule, c: Citation) -> Judge:
        """The parcel printed on a release against the one printed on the paper it pays."""
        lib = self.ties.library

        def judge(doc: Doc, parcel: str) -> bool | None:
            cited = lib.cites(c, doc) if doc.doc_type in _NO_OWNER_CHECK else None
            if cited is None or len(cited.places) != 1 or len(cited.found) != 1:
                return None
            paper = lib.docs[cited.found[0]]
            if paper.recorded_on > doc.recorded_on:  # a misprint: it pays no later loan
                return None
            got = self.result(rule, paper).parcels
            tested = (rule.id, paper.doc_type) in self.tested
            return got[0] == parcel if tested and len(got) == 1 else None

        return judge

    def judge_rule(self, other: Rule) -> Judge:
        def judge(doc: Doc, parcel: str) -> bool | None:
            got = self.result(other, doc).parcels
            return got[0] == parcel if len(got) == 1 else None

        return judge

    def checks(self, rule: Rule) -> list[tuple[str, Judge]]:
        out: list[tuple[str, Judge]] = [
            ("owner", partial(self.judge_owner, own=rule.kind == "same_paper"))]  # fmt: skip
        if "deed" not in rule.facts:
            out.append(("deed", self.judge_deed))
        out += [(c.id, self.judge_key(c)) for c in self.guide.checks]
        out += [(c.id, self.judge_cited(rule, c)) for c in self.guide.citations if c.tests_ties]
        for i, other in enumerate(self.guide.ties):
            learned_here = other.kind in LEARNED and self.guide.ties.index(rule) < i
            same = not rule.facts.isdisjoint(other.facts) or (
                rule.reads_lot and other.reads_lot)  # one printed lot, read twice  # fmt: skip
            if other.kind != "cited" and not learned_here and not same:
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
        if not spread:
            raise ValueError(f"{self.guide.source_id}: no document in this half ({self.half})")
        days = [d.recorded_on for d in spread]
        out: dict[str, Any] = {
            "half": self.half, "files": len({d.part for d in spread}),
            "documents": len(spread), "first_day": min(days), "last_day": max(days),
            "files_checked": len({d.part for d in self.docs}),
            "owners_as_of": self.as_of, "ties": {}, "alone": {}, "several": {}, "first_rule": {},
            "citations": {},
        }  # fmt: skip
        self.wrong: dict[tuple[str, str, str], list[str]] = {}
        self.proven: set[tuple[str, str]] = set()  # a rule above and a type it passed for
        for rule in self.guide.ties:
            got = self._rule_rows(rule, kinds)
            if rule.kind == "number" and rule.facts == {"number"} and not rule.reads_lot:
                _carry(got)
            alone = self._alone(rule, got, kinds) if rule is not self.guide.ties[0] else {}
            if alone:
                out["alone"][rule.id] = alone
            fell = {(rule.id, t) for t, row in got.items() if "fails" in row} & self.tested
            if fell:  # those papers vouch for no release after all
                self.tested -= fell
                got = {t: row for t, ds in kinds.items() if (row := got.get(t) if (
                    t not in _NO_OWNER_CHECK) else self._rule_row(rule, t, ds))}  # fmt: skip
            _uncarry(got)
            passed = {(rule.id, t) for t, row in got.items() if row["verdict"] == "links"}
            self.proven |= passed
            if passed and rule.method(True):
                out["several"][rule.id] = self._several(rule, got, kinds)
            if got:
                out["ties"][rule.id] = got
        for t, ds in kinds.items():
            firsts = [self.first(d)[0] for d in ds if self.in_spread(d)]
            tied = Counter(r.id for r in firsts if r)
            if firsts:
                out["first_rule"][t] = {"documents": len(firsts), "tied": sum(tied.values()),
                                        **dict(sorted(tied.items()))}  # fmt: skip
        for c in self.guide.citations:
            rows = {t: row for t, ds in kinds.items() if (row := self._citation_row(c, ds))}
            if rows:
                out["citations"][c.id] = rows
        return out

    def _rule_rows(self, rule: Rule,
                   kinds: Mapping[str, Sequence[Doc]]) -> dict[str, dict[str, Any]]:  # fmt: skip
        """A row for each type the rule reads something on. Releases come after the loans that
        test them."""
        rows: dict[str, dict[str, Any] | None] = {}
        for t in sorted(kinds, key=_NO_OWNER_CHECK.__contains__):
            row = rows[t] = self._rule_row(rule, t, kinds[t])
            if row and row["verdict"] == "links" and t not in _NO_OWNER_CHECK:
                self.tested.add((rule.id, t))
        return {t: row for t in kinds if (row := rows[t])}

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
        above = self.guide.ties[: self.guide.ties.index(rule)] if rule.kind in LEARNED else ()
        # teachers that did not pass for this type: they repeat themselves
        taught = {r.id for r in above if (r.id, t) not in self.proven}
        for name, result in self._judged(rule, one):
            checks[name] = result.row()
            self.wrong[(rule.id, t, name)] = result.wrong_docs
            verdict.add(result, proves=name not in taught)
        row["checks"] = checks
        row["verdict"] = str(verdict)
        return row

    def _judged(self, rule: Rule, one: Sequence[tuple[Doc, str]],
                deeds: bool = True) -> Iterator[tuple[str, Tally]]:  # fmt: skip
        """Each check that says something about these documents and their one parcel. `deeds`
        False: the owner check leaves deeds out."""
        for name, judge in self.checks(rule):
            pairs = [p for p in one if name != "owner" or (
                self.in_window(p[0]) and (deeds or p[0].doc_type != "DEED"))]  # fmt: skip
            result = tally(pairs, judge)
            if result.n:
                yield name, result

    def _alone(self, rule: Rule, rows: Mapping[str, dict[str, Any]],
               kinds: Mapping[str, Sequence[Doc]]) -> dict[str, Any]:  # fmt: skip
        """The documents that no rule above ties are the ones a rule adds, and often the odd ones:
        checked by themselves, for each type that passed and for those types together. After a
        rule on the list's last deed the owner check leaves deeds out: a deed of the last months
        that is no parcel's last deed is seldom a sale, and older ones, which are, it cannot see."""
        above = self.guide.ties[: self.guide.ties.index(rule)]
        stored = {m for d in self.ties.docs for m, _ in d.stored} & BY_DEED
        deeds = not any(stored & (r.methods or stored) if r.kind == "stored" else "deed" in r.facts
                        for r in above)  # fmt: skip
        mine = {t: [(d, got.parcels[0]) for d in kinds[t] for r, got in (self.first(d),)
                    if r is rule and len(got.parcels) == 1]
                for t, row in rows.items() if row["verdict"] == "links"}  # fmt: skip
        out: dict[str, Any] = {}
        for group in (*([t] for t in mine), list(mine)):
            verdict = Verdict()
            for name, result in self._judged(rule, [p for t in group for p in mine[t]], deeds):
                verdict.add(result)
                if len(group) == len(mine):
                    out[name] = {"right": result.right, "of": result.n}
            for t in group if verdict.bad else ():
                rows[t] |= {"verdict": "possible", "fails": "alone"}
        return out

    def _several(self, rule: Rule, rows: Mapping[str, dict[str, Any]],
                 kinds: Mapping[str, Sequence[Doc]]) -> dict[str, Any]:  # fmt: skip
        """The documents of the passed types that the rule ties to several parcels, which the
        checks above leave out. One is right when the owner check finds a right parcel and no
        wrong one. An index prints two lots for a house on one lot and a strip of the next, whose
        parcel is the neighbor's: so a rule that reads a lot needs 95% of 20 or more right, and
        any other rule only must not fail."""
        t = Tally()
        for d in (d for kind, row in rows.items() if row["verdict"] == "links"
                  for d in kinds[kind] if self.in_window(d)):  # fmt: skip
            first, got = self.first(d)
            if first is rule and len(got.parcels) > 1:
                said = {self.judge_owner(d, p, rule.kind == "same_paper") for p in got.parcels}
                t.wrong += False in said
                t.right += True in said and False not in said
        verdict = Verdict()
        verdict.add(t)
        enough = t.n >= MIN_DOCS and t.right >= NEVER_UNDER * t.n
        ok = enough if rule.by_lot else not verdict.bad
        return {"right": t.right, "of": t.n, "verdict": "links" if ok else "possible"}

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


def _decides(c: Mapping[str, Any]) -> bool:
    """A check big enough, or bad enough, that a type must pass by itself."""
    share = after_chance(c["right"], c["of"], c["chance"])
    return (c["of"] >= ENOUGH or (c["of"] >= MIN_DOCS and share < NEVER_UNDER)
            or (c["of"] >= FEW and share < 0.5))  # fmt: skip


def _carry(rows: Mapping[str, dict[str, Any]]) -> None:
    """The county's own parcel number is read in the same way on every type of document, so a
    type without a check of its own takes the verdict of the types that passed (`tested_on`).
    Not one that was checked itself: on 150 or more papers, on 20 or more that are right less than
    95 times in 100, or on 5 or more that are wrong more often than right."""
    passed = [t for t, row in rows.items() if row["verdict"] == "links"]
    for t, row in rows.items():
        if passed and t not in passed and not any(map(_decides, row["checks"].values())):
            row |= {"verdict": "links", "tested_on": passed}


def _uncarry(rows: Mapping[str, dict[str, Any]]) -> None:
    """A type that a rule passed for on the word of others falls with the last of them."""
    for row in rows.values():
        if "tested_on" in row:
            row["tested_on"] = [t for t in row["tested_on"] if rows[t]["verdict"] == "links"]
            if not row["tested_on"]:
                row["verdict"] = "possible"
                del row["tested_on"]


def save(path: Path, report: Mapping[str, Any], on: date, rules: int | None = None) -> Path:
    """The figures under the guide, with the number of the rules they were measured with
    (rules_no): once a rule changes they are no longer its figures, and `run` writes nothing.
    `rules`: the number when the scoring began; a guide edited since then keeps its old figures."""
    text = path.read_text().split(MARK)[0].rstrip()
    now = rules_no(yaml.safe_load(path.read_text()))
    if rules is not None and rules != now:
        raise SystemExit(f"{path.name} was edited while it was scored: score it again")
    rules = now
    body = yaml.safe_dump({"measured": {"on": on, "rules": rules, **report}}, sort_keys=False,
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
                f"{' | fails on the papers that only it ties' if 'fails' in m else ''}"
            )
    for rule, checks in report["alone"].items():
        by = "; ".join(f"{k} {c['right']}/{c['of']}" for k, c in checks.items())
        yield f"  {rule:18} papers that no rule above ties: {by}"
    for rule, c in report["several"].items():
        said = "written" if c["verdict"] == "links" else "not written"
        yield f"  {rule:18} papers on several parcels: {c['right']}/{c['of']}, {said}"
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
    rules = rules_no(yaml.safe_load(path.read_text()))
    s = Scorer(con, args.lake, guide, args.half, spread)
    report = s.report()
    for line in lines(report):
        print(line)
    if args.show:
        show(s, args.show, args.limit)
    if args.save:
        print(f"saved in {save(path, report, system_clock().date(), rules)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
