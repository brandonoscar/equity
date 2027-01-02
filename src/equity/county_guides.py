"""Recorded documents tied to parcels the way each county prints them: one reading guide per
county index (config/county_guides/<source_id>.yaml, docs/county_guides.md), one shared reader.
Exact comparisons only: patterns, fixed steps and lookup tables. No AI, no scores.

    uv run python -m equity.county_guides check                     # every guide is well formed
    uv run python -m equity.county_guide_score pa.butler.recorder_index   # how often it is right
    uv run python -m equity.county_guides run --source pa.butler.recorder_index

A guide's `ties` are tried in order; a document takes the first rule that gives it a parcel:

  number         a key read from the document equals a key read from the owner list (a parcel
                 number; town, block and lot; a street address). A key two parcels share ties
                 nothing, and neither does a street whose two sides print different directions
  stored         the links already stored for the county (equity.deed_links and the like)
  list_deed      the list prints this document's book and page as a parcel's last deed. The
                 document must be the only one at that place, and recorded by the day the list
                 was read. A deed of several parcels ties to each
  same_paper     a second stored source of the county (an assessor's sales list) holds this very
                 paper with its parcels: by book and page, by our number, or by a number of its
                 own that our text prints (`document`). The document must be the only one of
                 this index at that place, or the only one that prints that number, and the
                 second source must date its paper within a year of ours (book numbers start
                 again); two such papers of different days tie nothing
  same_lot       the document prints the same lot as documents the rules above tied. Each
                 teacher prints one lot and has one parcel; a lot whose teachers disagree ties
                 nothing, however few they are
  lot_in_number  the parcel number holds the lot, and the plat only as a code. Documents tied
                 above teach which codes a plat name goes with; the document ties when exactly
                 one parcel has a taught code and the printed lot
  cited          the document takes the parcels of the earlier paper it cites (`citations`)

`run` writes what the guide's `measured` block calls `links` (right at least 98% of the time
over 150 or more held-out checks), and nothing else, on this machine only:

  data/lake/<source>/instrument_parcel/county_guides.parquet   the `number` rules (method
      index_parcel_id) and the `same_paper` rules (method assessor_deed_ref), for the document
      types that passed. Rules that read a lot out of legal text (the learned kinds, and a
      `number` rule marked `reads_lot: true`) are measured but not written until the owner
      approves it in config/lot_rule.yaml (method legal_desc_rule): docs/definitions.md asks
      for an approved rule. `list_deed` is equity.deed_links'. When the first rule that ties a
      document is not one that `run` writes, a later one that is, and gives the very same
      parcels, is written; one that gives others is not
  data/lake/<source>/instrument_ref/county_guides.parquet      (method notation) the papers a
      release, assignment and so on names by book and page or number. A pair the source already
      holds is not repeated. Left out (`_against`), because a loan that is wrongly paid off
      looks like equity:
        * a release that names less land than the loan: the loan is on a parcel, or prints a
          number or a lot, that the release does not; or the release speaks of a part of a parcel
        * a partial release without one whole parcel of its own, or whose parcel is not the
          loan's
        * any paper on other land than the cited one: no parcel in common or, where one of the
          two has none that is known, no number or lot
        * a pair whose owner sides have no name in common, where the held-out check by names
          passed for that kind of paper

What was measured is what runs: the figures carry the number of the rules they were measured
with (`rules_no`; the order of a guide's keys counts). A guide without figures, or whose rules
changed since, is not run: the county keeps the links it has until the guide is scored again.

No rows, no file. The rows of a finished build are counted in its _counts.json. A county whose
files are not all here (every table its rules read, of each source; lake_sync pull-state brings
the record of what there is) is not run: the links it has stay, and the command ends with 1.
--sample runs on part of a county, in a folder of its own, never in data/lake.

Order after a load: equity.deed_links, then this, then equity.mortgage_links (which ties only
documents that have no parcel yet), then lake_sync push. Storage keeps a file that a county no
longer has here; `run` says so, and removing it is the owner's step.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tempfile
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity.config import CONFIG_DIR
from equity.deed_links import (
    BY_DEED,
    PROVENANCE,
    _absent,
    _current,
    _rows,
    count_links,
    write_batches,
)
from equity.matching.review import WORDS
from equity.schema.enums import DOC_TYPES

FOLDER = "county_guides"
LAKE = Path("data/lake")
FILE = "county_guides.parquet"
METHODS = {"number": "index_parcel_id", "same_paper": "assessor_deed_ref"}  # kinds `run` writes
LABEL = "linked by rule"  # as in equity.mortgage_links: the paper does not print the number
LOT_METHOD = "legal_desc_rule"  # a lot read out of the legal text, once the owner approves it
LOT_RULE = "lot_rule.yaml"  # where the owner approves it
REF_METHOD = "notation"
NOT_SCORED = "no figures yet, or of other rules than it has now; score it"
READER = 4  # raised when guides are read or judged in another way: every one is scored again
ENOUGH, NEVER_UNDER = 150, 0.95  # papers in a check that decides; under this share it fails
YEAR = 366  # days between our date of a paper and the second source's
KINDS = ("number", "stored", "list_deed", "same_paper", "same_lot", "lot_in_number", "cited")
LEARNED = ("same_lot", "lot_in_number")
DOC_FROM = ("legal_desc_raw", "stored_parcel", "instrument_number", "book_page")
ROLL_FROM = ("parid_raw", "parcel_tail", "legal_desc_raw", "situs_line1", "situs_city",
             "situs_zip5", "deed")  # fmt: skip
STREETS = frozenset({"situs_line1", "situs_city", "situs_zip5"})
_FACT = {"parid_raw": "number", "parcel_tail": "number", "deed": "deed", "legal_desc_raw": "lot",
         "situs_line1": "street", "situs_city": "street", "situs_zip5": "street"}  # fmt: skip
REF_TYPES = ("releases", "partial_release", "assigns", "modifies", "extends", "subordinates",
             "substitutes_trustee")  # fmt: skip
# Which stored role is the owner of the land. A guide's `sides` replaces a line.
_LOAN = ("borrower", "grantor")
SIDES: dict[str, tuple[str, ...]] = {
    "DEED": ("grantee",),
    **{t: _LOAN for t in ("MORTGAGE", "DEED_OF_TRUST", "RELEASE", "PARTIAL_RELEASE",
                          "ASSIGNMENT", "MODIFICATION", "SUBSTITUTE_TRUSTEE",
                          "ASSIGNMENT_OF_RENTS")},
    **{t: ("debtor",) for t in ("STATUTORY_LIEN", "JUDGMENT_LIEN", "EXECUTION", "HOA_LIEN",
                                "TAX_LIEN_STATE", "TAX_LIEN_FEDERAL", "FIXTURE_FILING")},
}  # fmt: skip

Fields = dict[str, str | None]
Step = Callable[[str, Fields], str | None]


class GuideError(ValueError):
    """A guide that is not well formed. It fails loudly: a guide is never half read."""


# --- reading text -------------------------------------------------------------------------


def tidy(text: str) -> str:
    return " ".join(text.upper().split())


def street(text: str) -> str:
    """One spelling for street words and numbered streets, as the matcher's street_norm."""
    words = re.sub(r"[^A-Z0-9 ]+", " ", text.upper()).split()
    return " ".join(re.sub(r"^(\d+)(?:ST|ND|RD|TH)$", r"\1", WORDS.get(w, w)) for w in words)


_SIDES = {"NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W", "NORTHEAST": "NE",
          "NORTHWEST": "NW", "SOUTHEAST": "SE", "SOUTHWEST": "SW"}  # fmt: skip


def _directions(text: str) -> set[str]:
    words = re.findall(r"[A-Z0-9]+", text.upper())
    return {s for w in words if (s := _SIDES.get(w, w)) in _SIDES.values()}


def other_side(printed: str, listed: str | None) -> bool:
    """Both addresses print a direction and they differ (12 N MAIN ST, 12 S MAIN ST). A key may
    leave the direction out, because one side often does; it never means that they may differ."""
    ours, theirs = _directions(printed), _directions(listed or "")
    return bool(ours and theirs) and not (ours <= theirs or theirs <= ours)


_TOKEN = re.compile(r"\{(\w+)(\?)?\}")


def fill(template: str, fields: Mapping[str, str | None]) -> str | None:
    """The template with its {fields} put in; None when one of them is missing. {field?} may
    be missing: it becomes empty text."""
    out, at = [], 0
    for m in _TOKEN.finditer(template):
        value = fields.get(m[1])
        if value is None and not m[2]:
            return None
        out += [template[at : m.start()], value or ""]
        at = m.end()
    return "".join([*out, template[at:]])


def _rx(where: str, text: Any) -> re.Pattern[str]:
    if not isinstance(text, str) or not text:
        raise GuideError(f"{where}: must be a pattern")
    try:
        return re.compile(text)
    except re.error as e:
        raise GuideError(f"{where}: {e}") from None


def _keys(where: str, d: Any, allowed: Iterable[str], need: Iterable[str] = ()) -> dict[str, Any]:
    if not isinstance(d, dict):
        raise GuideError(f"{where}: must be a mapping")
    extra = sorted(set(map(str, d)) - set(allowed))
    missing = sorted(set(need) - set(d))
    if extra or missing:
        what = f"unknown {', '.join(extra)}" if extra else f"needs {', '.join(missing)}"
        raise GuideError(f"{where}: {what}")
    return d


_PLAIN: dict[str, Step] = {
    "upper": lambda v, _: v.upper(),
    "keep_alnum": lambda v, _: re.sub(r"[^A-Z0-9]", "", v.upper()),
    "strip_zeros": lambda v, _: v.lstrip("0") or "0",
    "street": lambda v, _: street(v) or None,
    "words": lambda v, _: " ".join(sorted(set(v.split()))) or None,
}


def _look_up(table: Mapping[str, str], value: str) -> str | None:
    """A value 'A|B' the table does not hold is looked up as 'A'."""
    hit = table.get(value)
    return table.get(value.rsplit("|", 1)[0]) if hit is None and "|" in value else hit


def _number_step(where: str, name: str, n: Any) -> Step:
    if type(n) is not int or n < 1:
        raise GuideError(f"{where}: {name} needs a number of characters")
    if name == "drop_left":
        return lambda v, _: v[n:] or None
    if name == "drop_right":
        return lambda v, _: v[:-n] or None
    return lambda v, _: v.zfill(n)


def _step(where: str, s: Any, tables: Mapping[str, Mapping[str, str]]) -> Step:
    if isinstance(s, str):
        if s not in _PLAIN:
            raise GuideError(f"{where}: unknown step {s}")
        return _PLAIN[s]
    if not isinstance(s, dict) or len(s) != 1:
        raise GuideError(f"{where}: a step is a word or one 'name: setting' pair")
    ((name, arg),) = s.items()
    if name in ("drop_left", "drop_right", "pad_left"):
        return _number_step(where, name, arg)
    if name == "replace":
        _keys(f"{where}.replace", arg, ("pattern", "with"), ("pattern", "with"))
        rx, repl = _rx(f"{where}.replace", arg["pattern"]), str(arg["with"])
        return lambda v, _: rx.sub(repl, v).strip() or None
    if name == "insert":
        _keys(f"{where}.insert", arg, ("at", "text"), ("at", "text"))
        at, text = int(arg["at"]), str(arg["text"])
        return lambda v, _: v[:at] + text + v[at:] if len(v) > at else v
    if name in ("table", "table_or_same"):
        if arg not in tables:
            raise GuideError(f"{where}: no table {arg}")
        t, same = tables[arg], name == "table_or_same"
        return lambda v, _: _look_up(t, v) or (v if same else None)
    if name in ("prefix", "suffix"):
        _keys(f"{where}.{name}", arg, ("when", "with"), ("when", "with"))
        when, tpl, front = _rx(f"{where}.{name}", arg["when"]), str(arg["with"]), name == "prefix"

        def attach(v: str, fields: Fields) -> str | None:
            more = fill(tpl, fields) if when.fullmatch(v) else None
            return v if more is None else more + v if front else v + more

        return attach
    if name == "keep":
        ok = _rx(f"{where}.keep", arg)
        return lambda v, _: v if ok.fullmatch(v) else None
    raise GuideError(f"{where}: unknown step {name}")


Steps = tuple[tuple[str, tuple[Step, ...]], ...]


def _steps(where: str, d: Any, tables: Mapping[str, Mapping[str, str]]) -> Steps:
    if d is None:
        return ()
    if not isinstance(d, dict) or not all(isinstance(v, list) for v in d.values()):
        raise GuideError(f"{where}: must give each field a list of steps")
    return tuple((str(k), tuple(_step(f"{where}.{k}", s, tables) for s in v))
                 for k, v in d.items())  # fmt: skip


def _apply(steps: Steps, fields: Fields) -> None:
    for name, todo in steps:
        value = fields.get(name)
        for step in todo:
            if value is None:
                break
            value = step(value, fields)
        fields[name] = value


@dataclass(frozen=True)
class Reading:
    key: str
    fields: Fields
    part: bool  # the text says it is part of a parcel
    printed: str = ""  # what the pattern's groups took, before any step


_GOES_ON = re.compile(r"\s*(?:\b(?:THRU|THROUGH|TO|AND)\b|[-&])\s*\d+")


@dataclass(frozen=True)
class DocReader:
    """How a document is read into keys (docs/county_guides.md, "Reading a document")."""

    source: str
    pattern: re.Pattern[str]
    key: str
    split: re.Pattern[str] | None = None
    skip: re.Pattern[str] | None = None
    part: re.Pattern[str] | None = None
    carry: tuple[tuple[str, re.Pattern[str]], ...] = ()
    steps: Steps = ()

    def read(self, values: Sequence[str]) -> list[Reading]:
        """Every key the values print, in order, each once; part of a parcel where any of the
        times it is printed says so."""
        out: dict[str, Reading] = {}
        held: Fields = {name: None for name, _ in self.carry}
        for value in values:
            text = tidy(value)
            for piece in self.split.split(text) if self.split else (text,):
                if not piece or (self.skip and self.skip.search(piece)):
                    continue
                self._hold(piece, held)
                for m in self.pattern.finditer(piece):
                    fields: Fields = dict(held)
                    fields.update({k: v.strip() if v else None for k, v in m.groupdict().items()})
                    _apply(self.steps, fields)
                    key = fill(self.key, fields)
                    part = bool(self.part and self.part.search(m[0]))
                    if key and key not in out:
                        out[key] = Reading(key, fields, part, " ".join(filter(None, m.groups())))
                    elif key and part and not out[key].part:
                        out[key] = replace(out[key], part=True)
        return list(out.values())

    def spans(self, values: Sequence[str]) -> tuple[list[str], list[str], list[str]]:
        """(the text it read, the pieces of text it did not read, the lists it read only the
        start of: LOT 1 of "LOTS 1 THRU 40")."""
        read, unread, cut = [], [], []
        for value in values:
            text = tidy(value)
            for piece in self.split.split(text) if self.split else (text,):
                found = [] if self.skip and self.skip.search(piece) else [
                    m for m in self.pattern.finditer(piece) if m[0]]  # fmt: skip
                read += [m[0] for m in found]
                cut += [f"{m[0]}{more[0]}" for m in found
                        if (more := _GOES_ON.match(piece, m.end()))]  # fmt: skip
                if piece.strip() and not found:
                    unread.append(piece.strip())
        return read, unread, cut

    def _hold(self, piece: str, held: Fields) -> None:
        """A field printed again replaces its value and clears the fields written after it."""
        for i, (name, rx) in enumerate(self.carry):
            m = rx.search(piece)
            if m:
                held[name] = m[1].strip()
                for later, _ in self.carry[i + 1 :]:
                    held[later] = None


def _doc_reader(where: str, d: Any, tables: Mapping[str, Mapping[str, str]]) -> DocReader:
    _keys(where, d, ("from", "split", "skip", "carry", "pattern", "part", "steps", "key"))
    source = d.get("from", "legal_desc_raw")
    if source not in DOC_FROM:
        raise GuideError(f"{where}.from: must be one of {', '.join(DOC_FROM)}")
    pattern = _rx(f"{where}.pattern", d.get("pattern", r"(?P<n>.+)"))
    if not pattern.groupindex:
        raise GuideError(f"{where}.pattern: needs a named group, like (?P<n>...)")
    carry = d.get("carry") or {}
    held = tuple((str(k), _rx(f"{where}.carry.{k}", v)) for k, v in carry.items())
    if any(rx.groups != 1 for _, rx in held):
        raise GuideError(f"{where}.carry: each pattern needs one group")
    steps = _steps(f"{where}.steps", d.get("steps"), tables)
    names = list(pattern.groupindex) + [k for k, _ in held]
    key = str(d.get("key") or "|".join("{" + n + "}" for n in pattern.groupindex))
    unknown = {m[1] for m in _TOKEN.finditer(key)} | {k for k, _ in steps}
    if not unknown <= set(names):
        raise GuideError(f"{where}: no field {', '.join(sorted(unknown - set(names)))}")
    opt = {k: _rx(f"{where}.{k}", d[k]) for k in ("split", "skip", "part") if d.get(k) is not None}
    return DocReader(source, pattern, key, opt.get("split"), opt.get("skip"), opt.get("part"),
                     held, steps)  # fmt: skip


@dataclass(frozen=True)
class RollField:
    name: str
    source: str
    pattern: re.Pattern[str] | None
    steps: Steps


@dataclass(frozen=True)
class RollReader:
    """How the owner list is read into the same keys."""

    fields: tuple[RollField, ...]
    key: str

    def read(self, row: Mapping[str, str | None]) -> tuple[str | None, Fields]:
        got: Fields = {}
        for f in self.fields:
            value = row.get(f.source)
            text = tidy(value) if value else None
            if text and f.pattern:
                m = f.pattern.search(text)
                text = m[1].strip() if m and m[1] else None
            got[f.name] = text or None
            _apply(f.steps, got)
        return fill(self.key, got), got


def _roll_reader(where: str, d: Any, tables: Mapping[str, Mapping[str, str]]) -> RollReader:
    d = _keys(where, d or {}, ("fields", "key"))
    raw = d.get("fields") or {"n": {"from": "parid_raw"}}
    fields = []
    for name, spec in _keys(f"{where}.fields", raw, map(str, raw)).items():
        at = f"{where}.fields.{name}"
        _keys(at, spec, ("from", "pattern", "steps"), ("from",))
        if spec["from"] not in ROLL_FROM:
            raise GuideError(f"{at}.from: must be one of {', '.join(ROLL_FROM)}")
        rx = _rx(f"{at}.pattern", spec["pattern"]) if spec.get("pattern") is not None else None
        if rx and rx.groups != 1:
            raise GuideError(f"{at}.pattern: needs one group")
        steps = _steps(at, {name: spec["steps"]} if spec.get("steps") else None, tables)
        fields.append(RollField(str(name), spec["from"], rx, steps))
    key = str(d.get("key") or "|".join("{" + f.name + "}" for f in fields))
    if not {m[1] for m in _TOKEN.finditer(key)} <= {f.name for f in fields}:
        raise GuideError(f"{where}.key: names a field that is not read")
    return RollReader(tuple(fields), key)


# --- a guide ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Paper:
    """A second source that stores the same recorded papers with their parcels."""

    source: str
    pattern: re.Pattern[str] | None  # its instrument_number holds our number, or book and page


@dataclass(frozen=True)
class Rule:
    id: str
    kind: str
    doc_types: frozenset[str] = frozenset()  # empty: every type
    raw: frozenset[str] = frozenset()  # recorder codes; empty: every code
    document: DocReader | None = None
    roll: RollReader | None = None
    min_teachers: int = 1
    owner_teaches: bool = False
    methods: frozenset[str] = frozenset()
    paper: Paper | None = None
    fact: str | None = None
    reads_lot: bool = False

    @property
    def by_lot(self) -> bool:
        """It reads a lot out of the legal text."""
        return self.kind in LEARNED or self.reads_lot

    def method(self, lots: bool) -> str | None:
        """How `run` writes its links; None: it does not. One that reads a lot out of the legal
        text is written only when the owner has approved that (`lots`)."""
        if self.by_lot:
            return LOT_METHOD if lots else None
        return METHODS.get(self.kind)

    @property
    def facts(self) -> frozenset[str]:
        """What the rule reads. Two rules that read the same fact do not test each other."""
        if self.fact:
            return frozenset({self.fact})
        if self.kind == "number" and self.roll:
            return frozenset(_FACT[f.source] for f in self.roll.fields)
        if self.kind == "stored" and not (self.methods and self.methods <= BY_DEED):
            return frozenset({"number", "deed"})  # links that nothing says were read otherwise
        return frozenset({"lot" if self.kind in LEARNED else "deed"})

    @property
    def by_street(self) -> bool:
        """Its key is a street address of the owner list."""
        return self.kind == "number" and self.roll is not None and (
            any(f.source == "situs_line1" for f in self.roll.fields))  # fmt: skip

    @property
    def by_place(self) -> bool:
        """It compares the document's own book and page, so the document must be the only one of
        its kind there."""
        return (self.kind == "number" and self.document is not None
                and self.document.source == "book_page")  # fmt: skip

    def takes(self, doc: Doc) -> bool:
        return (not self.doc_types or doc.doc_type in self.doc_types) and (
            not self.raw or doc.raw in self.raw)  # fmt: skip


@dataclass(frozen=True)
class Citation:
    id: str
    ref_types: dict[str, str]  # doc_type -> what the paper does to the one it cites
    document: DocReader | None  # None: the county's own cross-reference, instrument_ref
    finds: frozenset[str] = frozenset()
    book_type: str | None = None
    amount: re.Pattern[str] | None = None  # an amount both papers print, to test the citation
    tests_ties: bool = False  # a release's own parcel is checked against the paper it cites


@dataclass(frozen=True)
class Guide:
    source_id: str
    version: int
    roll: str
    county: str
    owners_as_of: date | None
    ties: tuple[Rule, ...]
    citations: tuple[Citation, ...] = ()
    checks: tuple[Rule, ...] = ()
    sides: dict[str, tuple[str, ...]] = field(default_factory=dict)
    split_names: re.Pattern[str] | None = None
    skip_names: tuple[re.Pattern[str], ...] = ()
    links: dict[str, frozenset[str]] = field(default_factory=dict)  # rule id -> doc_types
    ref_links: dict[str, frozenset[str]] = field(default_factory=dict)  # citation id -> same
    by_name: dict[str, frozenset[str]] = field(default_factory=dict)  # same: names were tested
    several: frozenset[str] = frozenset()  # rules whose documents on several parcels are written
    stale: bool = False  # it has no figures, or figures of other rules: nothing passes

    def owner_roles(self, doc: Doc) -> tuple[str, ...]:
        return (self.sides.get(doc.raw) or self.sides.get(doc.doc_type)
                or SIDES.get(doc.doc_type, ()))  # fmt: skip


def _types(where: str, d: Mapping[str, Any], key: str) -> frozenset[str]:
    got = d.get(key) or []
    if not isinstance(got, list) or (key != "raw" and not set(got) <= set(DOC_TYPES)):
        bad = "" if not isinstance(got, list) else ", ".join(sorted(set(got) - set(DOC_TYPES)))
        raise GuideError(f"{where}.{key}: must be a list of stored doc_types {bad}".rstrip())
    return frozenset(str(t) for t in got)


def _paper(where: str, d: Any) -> Paper | None:
    if d is None:
        return None
    _keys(where, d, ("source_id", "pattern"), ("source_id",))
    rx = _rx(f"{where}.pattern", d["pattern"]) if d.get("pattern") else None
    if rx and set(rx.groupindex) not in ({"number"}, {"book", "page"}):
        raise GuideError(f"{where}.pattern: needs the groups book and page, or number")
    return Paper(str(d["source_id"]), rx)


def _rule(where: str, d: Any, tables: Mapping[str, Mapping[str, str]], check: bool) -> Rule:
    _keys(where, d, ("id", "kind", "doc_types", "raw", "document", "roll", "min_teachers",
                     "owner_teaches", "methods", "paper", "fact", "reads_lot",
                     "why"), ("id",))  # fmt: skip
    kind = d.get("kind", "number")
    if kind not in KINDS or (check and kind != "number"):
        raise GuideError(f"{where}.kind: must be one of {', '.join(KINDS)}")
    if not re.fullmatch(r"[a-z][a-z0-9_]*", str(d["id"])):
        raise GuideError(f"{where}.id: small letters, digits and _ only")
    if "reads_lot" in d and (kind != "number" or d["reads_lot"] is not True):
        raise GuideError(f"{where}.reads_lot: true, on the kind number only")
    reads = kind in ("number", *LEARNED)
    if reads and "document" not in d:
        raise GuideError(f"{where}: {kind} needs document")
    if kind == "lot_in_number" and not {"plat"} <= set(
            _rx(where, (d["document"] or {}).get("pattern")).groupindex):  # fmt: skip
        raise GuideError(f"{where}.document.pattern: lot_in_number needs a group named plat")
    types = _types(where, d, "doc_types")
    if kind == "cited" and not types:
        raise GuideError(f"{where}: cited needs doc_types")
    doc = _doc_reader(f"{where}.document", d["document"], tables) if d.get("document") else None
    roll = None
    if kind in ("number", "lot_in_number") or d.get("roll"):
        roll = _roll_reader(f"{where}.roll", d.get("roll"), tables)
    legal = roll is not None and any(f.source == "legal_desc_raw" for f in roll.fields)
    if legal and kind != "lot_in_number" and d.get("reads_lot") is not True:
        raise GuideError(f"{where}: the list's legal text holds a lot, so say reads_lot: true")
    if (kind == "same_paper") != ("paper" in d):
        raise GuideError(f"{where}: paper goes with the kind same_paper")
    paper = _paper(f"{where}.paper", d.get("paper"))
    by_number = paper and paper.pattern and "number" in paper.pattern.groupindex
    if kind == "same_paper" and "document" in d and not by_number:
        raise GuideError(f"{where}.paper.pattern: a printed number needs the group number")
    if kind == "lot_in_number" and roll and "code" not in {f.name for f in roll.fields}:
        raise GuideError(f"{where}.roll.fields: lot_in_number needs a field named code")
    return Rule(str(d["id"]), kind, types, _types(where, d, "raw"), doc, roll,
                int(d.get("min_teachers", 1)), d.get("owner_teaches") is True,
                frozenset(d.get("methods") or ()), paper,
                str(d["fact"]) if d.get("fact") else None, d.get("reads_lot") is True)  # fmt: skip


def _citation(where: str, d: Any, tables: Mapping[str, Mapping[str, str]]) -> Citation:
    _keys(where, d, ("id", "stored", "document", "doc_types", "finds", "book_type", "amount",
                     "tests_ties", "why"), ("id",))  # fmt: skip
    if d.get("tests_ties") not in (None, True) or (d.get("tests_ties") and not d.get("stored")):
        raise GuideError(f"{where}.tests_ties: true, on a stored citation only")
    if (d.get("stored") is True) == ("document" in d):
        raise GuideError(f"{where}: give either stored: true or document")
    acts = d.get("doc_types") or {}
    if not isinstance(acts, dict) or not set(acts) <= set(DOC_TYPES) or not (
            set(acts.values()) <= set(REF_TYPES)) or ("document" in d and not acts):  # fmt: skip
        raise GuideError(f"{where}.doc_types: must map stored doc_types to {', '.join(REF_TYPES)}")
    reader = _doc_reader(f"{where}.document", d["document"], tables) if "document" in d else None
    if reader and not ({"number"} <= set(reader.pattern.groupindex)
                       or {"book", "page"} <= set(reader.pattern.groupindex)):  # fmt: skip
        raise GuideError(f"{where}.document.pattern: needs groups book and page, or number")
    amount = _rx(f"{where}.amount", d["amount"]) if d.get("amount") else None
    if amount and amount.groups != 1:
        raise GuideError(f"{where}.amount: needs one group")
    return Citation(str(d["id"]), {str(k): str(v) for k, v in acts.items()}, reader,
                    _types(where, d, "finds"), d.get("book_type"), amount,
                    d.get("tests_ties") is True)  # fmt: skip


def rules_no(data: Mapping[str, Any]) -> int:
    """A number for what the guide says about reading and tying: it changes when a rule does or
    moves (fields are read in the order they are written), not when a remark (`why`),
    `not_possible` or the figures do."""

    def said(x: Any) -> Any:
        if isinstance(x, dict):
            return {str(k): said(v) for k, v in x.items() if k != "why"}
        return [said(v) for v in x] if isinstance(x, list) else x

    rules = {k: v for k, v in data.items() if k not in ("measured", "not_possible")}
    text = json.dumps([READER, said(rules)], default=str)
    return int(hashlib.sha256(text.encode()).hexdigest()[:8], 16)


def _by_name(rows: Mapping[str, Any]) -> frozenset[str]:
    """The types whose papers were checked by the names on both, and passed."""
    seen = {t: (m.get("checks") or {}).get("same_name") for t, m in rows.items()}
    return frozenset(
        t
        for t, c in seen.items()
        if c and c["of"] >= ENOUGH and c["right"] >= NEVER_UNDER * c["of"]
    )


def parse(data: Any) -> Guide:
    """A guide from its YAML, or GuideError naming the line of the guide that is wrong."""
    _keys("guide", data, ("version", "source_id", "roll", "names", "sides", "tables", "ties",
                          "citations", "checks", "not_possible", "measured"),
          ("version", "source_id", "roll", "ties"))  # fmt: skip
    if data["version"] != 1:
        raise GuideError("version: only 1 is known")
    roll = _keys("roll", data["roll"], ("source_id", "county", "owners_as_of", "owners_as_of_how"),
                 ("source_id", "county"))  # fmt: skip
    as_of = roll.get("owners_as_of")
    if as_of is not None and type(as_of) is not date:
        raise GuideError("roll.owners_as_of: must be a date")
    if (as_of is None) != (roll.get("owners_as_of_how") is None):
        raise GuideError("roll: owners_as_of and owners_as_of_how go together")
    if not re.fullmatch(r"\d{5}", str(roll["county"])):
        raise GuideError("roll.county: five digits, in quotes")
    tables: dict[str, dict[str, str]] = {}
    for name, t in (data.get("tables") or {}).items():
        if not isinstance(t, dict) or not all(isinstance(v, str) for v in t.values()):
            raise GuideError(f"tables.{name}: every value must be text (put numbers in quotes)")
        tables[str(name)] = {tidy(str(k)): v for k, v in t.items()}
    ties, checks = (tuple(_rule(f"{part}[{i}]", d, tables, part == "checks")
                          for i, d in enumerate(data.get(part) or []))
                    for part in ("ties", "checks"))  # fmt: skip
    cites = tuple(_citation(f"citations[{i}]", d, tables)
                  for i, d in enumerate(data.get("citations") or []))  # fmt: skip
    ids = [r.id for r in (*ties, *checks)]
    if len(ids) != len(set(ids)):
        raise GuideError("ties: two rules have the same id")
    if any(r.kind == "cited" for r in ties) and not cites:
        raise GuideError("ties: cited needs citations")
    sides = {}
    for k, v in (data.get("sides") or {}).items():
        if not isinstance(v, list) or not v:
            raise GuideError(f"sides.{k}: must be a list of roles")
        sides[str(k)] = tuple(str(x) for x in v)
    names = _keys("names", data.get("names") or {}, ("split", "skip"))
    measured = data.get("measured") or {}
    stale = measured.get("rules") != rules_no(data)
    passed = [{str(rid): frozenset(t for t, m in types.items()
                                   if m.get("verdict") == "links" and not stale)
               for rid, types in (measured.get(part) or {}).items()}
              for part in ("ties", "citations")]  # fmt: skip
    named = {str(c): _by_name(types) for c, types in (measured.get("citations") or {}).items()}
    judged = {str(rid): m.get("verdict") for rid, m in (measured.get("several") or {}).items()}
    # without a figure: the county's own numbers are written, lots are not
    several = frozenset(
        r.id for r in ties if judged.get(r.id, None if r.by_lot else "links") == "links"
    )
    return Guide(
        str(data["source_id"]), 1, str(roll["source_id"]), str(roll["county"]), as_of, ties, cites,
        checks, sides, _rx("names.split", names["split"]) if names.get("split") else None,
        tuple(_rx("names.skip", s) for s in names.get("skip") or ()),
        links=passed[0], ref_links=passed[1], by_name=named, several=several,
        stale=stale)  # fmt: skip


def path_of(source_id: str, config_dir: Path | None = None) -> Path:
    return (config_dir or CONFIG_DIR) / FOLDER / f"{source_id}.yaml"


@cache
def load(source_id: str, config_dir: Path | None = None) -> Guide:
    path = path_of(source_id, config_dir)
    if not path.exists():
        raise GuideError(f"{source_id}: no guide in config/{FOLDER}/")
    try:
        guide = parse(yaml.safe_load(path.read_text()))
    except GuideError as e:
        raise GuideError(f"{path.name}: {e}") from None
    if guide.source_id != source_id:
        raise GuideError(f"{path.name}: source_id is {guide.source_id}")
    return guide


def all_guides(config_dir: Path | None = None) -> list[Guide]:
    folder = (config_dir or CONFIG_DIR) / FOLDER
    return [load(p.stem, config_dir) for p in sorted(folder.glob("*.yaml"))]


# --- stored rows --------------------------------------------------------------------------


@dataclass(slots=True)
class Doc:
    uid: str
    doc_type: str
    raw: str
    recorded_on: date
    number: str | None
    book_type: str | None
    book: str | None
    page: str | None
    legal: str | None
    part: int  # the stored file it is in; -1 when the file has no number
    stored: list[tuple[str, str]] = field(default_factory=list)  # (method, parcel_uid)

    def values(self, source: str) -> list[str]:
        if source == "legal_desc_raw":
            return [self.legal] if self.legal else []
        if source == "stored_parcel":
            return [uid.split("-", 1)[-1] for _, uid in self.stored]
        if source == "instrument_number":
            return [self.number] if self.number else []
        return [f"{self.book}/{self.page}"] if self.book and self.page else []


def bare(text: str | None) -> str:
    """A book, page or number as it is compared: no outer spaces, no leading zeros."""
    return (text or "").strip().upper().lstrip("0")


def files(lake: Path, source: str, table: str) -> list[str]:
    return sorted(str(p) for p in (lake / source / table).glob("*.parquet"))


def current(con: duckdb.DuckDBPyConnection, paths: list[str], cols: Iterable[str]) -> str:
    """The files' current rows. The lake leaves out a column that is empty in the whole file, so
    one that no file has is read as empty."""
    rows = _current(con, paths)
    have = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {rows}").fetchall()}  # noqa: S608
    empty = "".join(f", NULL AS {c}" for c in cols if c not in have)
    return f"(SELECT *{empty} FROM {rows})"  # noqa: S608


def _part_no(path: str) -> int:
    stem = Path(path).stem
    return int(stem) if stem.isdigit() else -1


_DOC = ("instrument_uid", "doc_type", "doc_type_raw", "recorded_on", "instrument_number",
        "book_type", "book", "page", "legal_desc_raw")  # fmt: skip


def documents(con: duckdb.DuckDBPyConnection, lake: Path, source: str,
              only: Iterable[str] | None = None) -> list[Doc]:  # fmt: skip
    """The current documents of a county index with the links already stored for them."""
    paths = [f for f in files(lake, source, "instrument") if only is None or Path(f).name in only]
    if not paths:
        raise RuntimeError(f"{source}: no instrument parts in {lake}")
    docs: dict[str, Doc] = {}
    for f in paths:
        rows = con.execute(f"""SELECT {", ".join(_DOC)} FROM {current(con, [f], _DOC)}
            ORDER BY instrument_uid""").fetchall()  # noqa: S608
        for r in rows:
            docs[r[0]] = Doc(r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], _part_no(f))
    own = [f for f in files(lake, source, "instrument_parcel") if Path(f).name != FILE]
    if own:
        sql = f"""SELECT DISTINCT instrument_uid, method, parcel_uid FROM {_current(con, own)}
            ORDER BY ALL"""  # noqa: S608
        for uid, method, parcel in con.execute(sql).fetchall():
            if uid in docs:
                docs[uid].stored.append((method, parcel))
    return list(docs.values())


@dataclass
class Roll:
    """One county of an owner list: its parcels' columns, and the deeds it prints."""

    rows: dict[str, dict[str, str | None]]  # parcel_uid -> column -> text
    deeds: dict[tuple[str, str], set[str]]  # (book, page) -> parcels
    read_on: date | None

    def keyed(self, reader: RollReader) -> dict[str, list[str]]:
        out: dict[str, list[str]] = defaultdict(list)
        for uid, row in self.rows.items():
            key, _ = reader.read(row)
            if key:
                out[key].append(uid)
        return out


def roll_of(con: duckdb.DuckDBPyConnection, lake: Path, guide: Guide) -> Roll:
    parcels = files(lake, guide.roll, "parcel")
    if not parcels:
        raise RuntimeError(f"{guide.roll}: no parcel parts in {lake}; pull them first")
    used = {f.source for r in (*guide.ties, *guide.checks) if r.roll for f in r.roll.fields}
    rows: dict[str, dict[str, str | None]] = {}
    want = "left(parcel_uid, 5) = ?"
    listed = current(con, parcels, ("parid_raw", "situs_address_id", "legal_desc_raw"))
    for uid, parid, address, legal in con.execute(f"""SELECT parcel_uid, any_value(parid_raw),
            any_value(situs_address_id),
            CASE WHEN min(legal_desc_raw) = max(legal_desc_raw) THEN min(legal_desc_raw) END
            FROM {listed} WHERE {want} GROUP BY 1 ORDER BY 1""", [guide.county]).fetchall():  # noqa: S608  # fmt: skip
        rows[uid] = {"parid_raw": parid, "parcel_tail": uid.split("-", 1)[-1],
                     "address": address, "legal_desc_raw": legal}  # fmt: skip
    if not rows:
        raise RuntimeError(f"{guide.roll}: no parcel of county {guide.county} in {lake}")
    if used & STREETS:
        _add_streets(con, lake, guide.roll, rows)
    deeds: dict[tuple[str, str], set[str]] = defaultdict(set)
    read_on = None
    owners = files(lake, guide.roll, "owner_snapshot")
    if not owners and "deed" in used:
        raise RuntimeError(f"{guide.roll}: no owner_snapshot parts in {lake}; pull them first")
    if owners:
        rolled = current(con, owners, ("deed_book", "deed_page"))
        for uid, book, page, seen in con.execute(f"""SELECT DISTINCT parcel_uid, deed_book,
                deed_page, observed_on FROM {rolled} WHERE {want}
                ORDER BY ALL""", [guide.county]).fetchall():  # noqa: S608  # fmt: skip
            read_on = max(read_on or seen, seen)
            if uid in rows and bare(book) and bare(page):
                deeds[(bare(book), bare(page))].add(uid)
                rows[uid].setdefault("deed", f"{book}/{page}")
    return Roll(rows, deeds, read_on)


Place = tuple[str, str]  # (book, page), or ("", number)
Listed = dict[Place, dict[date, set[str]]]  # what a second source has there: day -> parcels


def papers_of(con: duckdb.DuckDBPyConnection, lake: Path, county: str,
              paper: Paper) -> Listed:  # fmt: skip
    """The parcels a second source stores for the papers at each place, by the day it gives."""
    docs, links = (files(lake, paper.source, t) for t in ("instrument", "instrument_parcel"))
    if not docs or not links:
        raise RuntimeError(f"{paper.source}: no instrument and instrument_parcel in {lake}")
    out: Listed = defaultdict(lambda: defaultdict(set))
    sql = f"""SELECT DISTINCT i.instrument_number, i.book, i.page, p.parcel_uid, i.recorded_on
        FROM {current(con, docs, ("instrument_number", "book", "page"))} i
        JOIN {_current(con, links)} p USING (instrument_uid)
        WHERE left(p.parcel_uid, 5) = ? AND i.recorded_on IS NOT NULL"""  # noqa: S608
    for number, book, page, uid, day in con.execute(sql, [county]).fetchall():
        place = (bare(book), bare(page))
        if paper.pattern:
            m = paper.pattern.search(number or "")
            got = m.groupdict() if m else {}
            place = (bare(got.get("book")), bare(got.get("page") or got.get("number")))
        if place[1] and (place[0] or (paper.pattern and "number" in paper.pattern.groupindex)):
            out[place][day].add(uid)
    return out


def _add_streets(con: duckdb.DuckDBPyConnection, lake: Path, source: str,
                 rows: Mapping[str, dict[str, str | None]]) -> None:  # fmt: skip
    by_address: dict[str, list[dict[str, str | None]]] = defaultdict(list)
    for row in rows.values():
        if row["address"]:
            by_address[row["address"]].append(row)
    paths = files(lake, source, "address")
    if not paths:
        raise RuntimeError(f"{source}: no address parts in {lake}; pull them first")
    con.execute("CREATE OR REPLACE TEMP TABLE cg_wanted (id VARCHAR)")
    con.execute("INSERT INTO cg_wanted SELECT unnest(?)", [sorted(by_address)])
    for aid, line1, city, zip5 in con.execute(f"""SELECT address_id, any_value(line1),
            any_value(city), any_value(zip5) FROM {current(con, paths, ("line1", "city", "zip5"))}
            WHERE address_id IN (SELECT id FROM cg_wanted) GROUP BY 1""").fetchall():  # noqa: S608
        for row in by_address[aid]:
            row.update({"situs_line1": line1, "situs_city": city, "situs_zip5": zip5})


# --- citations ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Cited:
    """What one document's citation found: `places` printed, and the paper at each when exactly
    one of the wanted kind was recorded there by that day."""

    rule: str
    ref_type: str
    places: tuple[str, ...]
    found: tuple[str, ...]
    several: int


class Library:
    """The documents of a county by the place they are recorded at."""

    def __init__(self, docs: Iterable[Doc], refs: Mapping[str, list[tuple[str, str]]]) -> None:
        self.docs = {d.uid: d for d in docs}
        self.refs = refs
        self.pages: dict[tuple[str, str], list[Doc]] = defaultdict(list)
        self.numbers: dict[str, list[Doc]] = defaultdict(list)
        for d in self.docs.values():
            if bare(d.book) and bare(d.page):
                self.pages[(bare(d.book), bare(d.page))].append(d)
            if bare(d.number):
                self.numbers[bare(d.number)].append(d)

    def at(self, c: Citation, fields: Fields) -> list[Doc]:
        if fields.get("number"):
            return self.numbers.get(bare(fields["number"]), [])
        return self.pages.get((bare(fields.get("book")), bare(fields.get("page"))), [])

    def cites(self, c: Citation, doc: Doc) -> Cited | None:
        if c.document is None:
            rows = [(t, to) for t, to in self.refs.get(doc.uid, [])
                    if not c.ref_types or doc.doc_type in c.ref_types]  # fmt: skip
            if not rows:
                return None
            hits = tuple(to for _, to in rows if to in self.docs)
            return Cited(c.id, rows[0][0], tuple(to for _, to in rows), hits, 0)
        if doc.doc_type not in c.ref_types:
            return None
        readings = c.document.read(doc.values(c.document.source))
        if not readings:
            return None
        found, several = [], 0
        for r in readings:
            fits = [t for t in self.at(c, r.fields) if t.uid != doc.uid
                    and t.recorded_on <= doc.recorded_on
                    and (not c.finds or t.doc_type in c.finds)
                    and (c.book_type is None or t.book_type == c.book_type)]  # fmt: skip
            if len(fits) == 1:
                found.append(fits[0].uid)
            several += len(fits) > 1
        return Cited(c.id, c.ref_types[doc.doc_type], tuple(r.key for r in readings),
                     tuple(dict.fromkeys(found)), several)  # fmt: skip


def references(con: duckdb.DuckDBPyConnection, lake: Path,
               source: str) -> dict[str, list[tuple[str, str]]]:  # fmt: skip
    """The links between papers the source holds already; not this module's own."""
    paths = [f for f in files(lake, source, "instrument_ref") if Path(f).name != FILE]
    out: dict[str, list[tuple[str, str]]] = defaultdict(list)
    if paths:
        for a, t, b in con.execute(f"""SELECT DISTINCT from_uid, ref_type, to_uid
                FROM {_current(con, paths)} ORDER BY ALL""").fetchall():  # noqa: S608
            out[a].append((t, b))
    return out


# --- tying --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Result:
    """What one rule says about one document."""

    parcels: tuple[str, ...] = ()
    read: int = 0  # keys the document prints
    several: int = 0  # keys that fit more than one parcel, whose teachers disagree, or whose
    # street has another direction on the list
    parts: frozenset[str] = frozenset()  # the parcels it names a part of
    keys: tuple[str, ...] = ()  # the key of each parcel


@dataclass(frozen=True)
class Land:
    """What one document says about its own land."""

    parcels: frozenset[str]  # of the first rule that ties it, and the links it has
    printed: dict[str, frozenset[str]]  # a rule that reads the text -> its keys, listed or not
    part: bool  # a part of a parcel
    unlisted: bool = False  # it prints several keys and one is no parcel's: it is on more land
    unread: frozenset[str] = frozenset()  # text that may name land and that no rule could read


OwnerParcels = Callable[["Doc"], Iterable[str]]
SamePeople = Callable[["Doc", "Doc"], bool | None]


class Ties:
    """The rules of a guide over a set of documents. `result(rule, doc)` is what the rule alone
    says, with anything the document itself taught left out; `first(doc)` is what the document
    takes: the first rule, in the guide's order, that gives it a parcel."""

    def __init__(self, guide: Guide, docs: Sequence[Doc], roll: Roll, library: Library,
                 owned: OwnerParcels | None = None,
                 papers: Mapping[str, Listed] | None = None) -> None:  # fmt: skip
        self.guide, self.roll, self.library, self.owned = guide, roll, library, owned
        self.docs, self.papers = docs, papers or {}
        self._keyed: dict[str, dict[str, list[str]]] = {}
        self._fields: dict[str, dict[str, Fields]] = {}
        self._taught: dict[str, dict[str, Counter[str]]] = {}
        self._lessons: dict[str, dict[str, tuple[str, str]]] = {}
        self._at: dict[tuple[str, ...], dict[tuple[str, ...], list[str]]] = {}
        self._place = Counter((bare(d.book), bare(d.page)) for d in docs)
        self._own_place = {r.id: Counter(self.place_of(d) for d in docs if r.takes(d))
                           for r in guide.ties if r.by_place}  # fmt: skip
        self._prints = {r.id: Counter(x for d in docs for x in self._numbers_of(r, d))
                        for r in guide.ties if r.kind == "same_paper" and r.document}  # fmt: skip
        for rule in (*guide.ties, *guide.checks):
            if rule.kind == "number" and rule.roll:
                self._keyed[rule.id] = roll.keyed(rule.roll)
        for i, rule in enumerate(guide.ties):
            if rule.kind in LEARNED:  # never from another learned rule: its lessons would come back
                self._learn(rule, [r for r in guide.ties[:i] if r.kind not in LEARNED])

    # what one document says, before anything is learned
    def _above(self, rules: Iterable[Rule], doc: Doc) -> tuple[str, ...]:
        for rule in rules:
            if rule.kind != "cited" and rule.takes(doc):
                got = self.result(rule, doc).parcels
                if got:
                    return got
        return ()

    def _learn(self, rule: Rule, above: Sequence[Rule]) -> None:
        taught: dict[str, Counter[str]] = defaultdict(Counter)
        lessons: dict[str, tuple[str, str]] = {}
        self._taught[rule.id], self._lessons[rule.id] = taught, lessons
        if rule.kind == "lot_in_number":
            self._numbers(rule)
        assert rule.document is not None  # _rule() makes sure
        for doc in self.docs:
            readings = rule.document.read(doc.values(rule.document.source))
            if len(readings) != 1 or readings[0].part:
                continue
            lesson = self._lesson(rule, readings[0], self._above(above, doc), doc)
            if lesson:
                lessons[doc.uid] = lesson
                taught[lesson[0]][lesson[1]] += 1

    def _numbers(self, rule: Rule) -> None:
        assert rule.roll is not None
        lots = tuple(f.name for f in rule.roll.fields if f.name != "code")
        at: dict[tuple[str, ...], list[str]] = defaultdict(list)
        got: dict[str, Fields] = {}
        for uid, row in self.roll.rows.items():
            _, fields = rule.roll.read(row)
            if fields.get("code"):
                got[uid] = fields
                at[(str(fields["code"]), *(fields[n] or "" for n in lots))].append(uid)
        self._fields[rule.id], self._at[(rule.id,)] = got, at

    def _lesson(self, rule: Rule, r: Reading, parcels: tuple[str, ...],
                doc: Doc) -> tuple[str, str] | None:  # fmt: skip
        if rule.kind == "same_lot":
            return (r.key, parcels[0]) if len(parcels) == 1 else None
        fields = self._fields[rule.id]
        fits = [p for p in parcels if p in fields and self._same_lot(rule, r, fields[p])]
        if len(parcels) != 1 and rule.owner_teaches and self.owned:
            fits = [p for p in self.owned(doc) if p in fields
                    and self._same_lot(rule, r, fields[p])]  # fmt: skip
        plat = r.fields.get("plat")
        return (plat, str(fields[fits[0]]["code"])) if len(fits) == 1 and plat else None

    @staticmethod
    def _same_lot(rule: Rule, r: Reading, number: Fields) -> bool:
        names = [n for n in number if n != "code"]
        return all((r.fields.get(n) or "") == (number[n] or "") for n in names)

    def result(self, rule: Rule, doc: Doc) -> Result:
        if not rule.takes(doc):
            return Result()
        if rule.kind == "stored":
            got = [p for m, p in doc.stored if not rule.methods or m in rule.methods]
            on_list = tuple(p for p in got if p in self.roll.rows)
            return Result(on_list, len(got), 0, frozenset(), on_list)
        if rule.kind == "list_deed":
            return self._list_deed(rule, doc)
        if rule.kind == "same_paper":
            return self._same_paper(rule, doc)
        if rule.kind == "cited":
            return self._cited(rule, doc)
        assert rule.document is not None
        readings = rule.document.read(doc.values(rule.document.source))
        if rule.by_place and not (self._own_place[rule.id][self.place_of(doc)] == 1
                                  and self._in_time(doc)):  # fmt: skip
            return Result((), len(readings), len(readings))
        parcels: dict[str, str] = {}
        parts: set[str] = set()
        several = 0
        for r in readings:
            hits = self._look(rule, r, doc)
            if len(hits) == 1 and rule.by_street and (
                    other_side(r.printed, self.roll.rows[hits[0]].get("situs_line1"))):  # fmt: skip
                several += 1
            elif len(hits) == 1:
                parcels.setdefault(hits[0], r.key)
                parts.update(hits if r.part else ())
            several += len(hits) > 1
        return Result(tuple(parcels), len(readings), several, frozenset(parts),
                      tuple(parcels.values()))  # fmt: skip

    def _look(self, rule: Rule, r: Reading, doc: Doc) -> list[str]:
        if rule.kind == "number":
            return self._keyed[rule.id].get(r.key, [])
        lesson = self._lessons[rule.id].get(doc.uid)

        def known(key: str) -> dict[str, int]:
            seen = self._taught[rule.id].get(key)
            left = {v: n - (lesson == (key, v)) for v, n in (seen or {}).items()}
            return {v: n for v, n in left.items() if n > 0}

        if rule.kind == "same_lot":  # teachers that disagree tie nothing, however few they are
            said = known(r.key)
            return list(said) if len(said) > 1 or max(said.values(), default=0) >= (
                rule.min_teachers) else []  # fmt: skip
        assert rule.roll is not None
        lots = tuple(r.fields.get(f.name) or "" for f in rule.roll.fields if f.name != "code")
        at = self._at[(rule.id,)]
        codes = known(r.fields.get("plat") or "")
        return [p for code, n in codes.items() if n >= rule.min_teachers
                for p in at.get((code, *lots), [])]  # fmt: skip

    @staticmethod
    def place_of(doc: Doc) -> tuple[str, str] | None:
        place = (bare(doc.book), bare(doc.page))
        return place if all(place) else None

    def alone(self, place: tuple[str, str] | None) -> bool:
        return place is not None and self._place[place] == 1

    def _in_time(self, doc: Doc) -> bool:
        """The list can print this deed: it was recorded by the day the list was read."""
        return self.roll.read_on is None or doc.recorded_on <= self.roll.read_on

    def _listed(self, rule: Rule, place: Place, doc: Doc) -> tuple[list[str], bool]:
        """The parcels of the second source's paper at this place that is dated within a year of
        ours, and whether two papers of different days are."""
        days = {day: parcels for day, parcels in self.papers[rule.id].get(place, {}).items()
                if abs((day - doc.recorded_on).days) <= YEAR}  # fmt: skip
        on_list = {p for parcels in days.values() for p in parcels if p in self.roll.rows}
        return sorted(on_list), len(days) > 1

    @staticmethod
    def _numbers_of(rule: Rule, doc: Doc) -> list[str]:
        """The second list's own numbers, printed in our text (an auditor's transfer number)."""
        if rule.document is None or not rule.takes(doc):
            return []
        if not rule.doc_types and doc.doc_type != "DEED":
            return []
        read = rule.document.read(doc.values(rule.document.source))
        return list(dict.fromkeys(bare(r.key) for r in read if bare(r.key)))

    def _printed_paper(self, rule: Rule, doc: Doc) -> Result:
        numbers = self._numbers_of(rule, doc)
        parcels: dict[str, str] = {}
        several = 0
        for n in numbers:
            got, clash = self._listed(rule, ("", n), doc)
            if clash or self._prints[rule.id][n] > 1:  # which of two papers is it?
                several += bool(got)
                continue
            for p in got:
                parcels.setdefault(p, n)
        return Result(tuple(parcels), len(numbers), several, frozenset(),
                      tuple(parcels.values()))  # fmt: skip

    def _same_paper(self, rule: Rule, doc: Doc) -> Result:
        assert rule.paper is not None  # _rule() makes sure
        if rule.document:
            return self._printed_paper(rule, doc)
        rx = rule.paper.pattern
        if rx and "number" in rx.groupindex:
            place: Place | None = ("", bare(doc.number)) if bare(doc.number) else None
            alone = len(self.library.numbers.get(bare(doc.number), ())) == 1
        else:
            place = self.place_of(doc)
            alone = self.alone(place)
        if place is None:
            return Result()
        got, clash = self._listed(rule, place, doc)
        ok = got if alone and not clash and (rule.doc_types or doc.doc_type == "DEED") else ()
        return Result(tuple(ok), 1, int(bool(got) and not ok), frozenset(),
                      ("/".join(filter(None, place)),) * len(ok))  # fmt: skip

    def _list_deed(self, rule: Rule, doc: Doc) -> Result:
        place = self.place_of(doc)
        if place is None:
            return Result()
        got = tuple(sorted(self.roll.deeds.get(place, ())))
        kind = bool(rule.doc_types) or doc.doc_type == "DEED"
        ok = got if self.alone(place) and self._in_time(doc) and kind else ()
        return Result(ok, 1, int(bool(got) and not ok), frozenset(),
                      ("/".join(place),) * len(ok))  # fmt: skip

    def _cited(self, rule: Rule, doc: Doc) -> Result:
        for c in self.guide.citations:
            cited = self.library.cites(c, doc)
            if not cited:
                continue
            out: dict[str, str] = {}
            above = self.guide.ties[: self.guide.ties.index(rule)]
            for uid in cited.found:
                for p in self._above(above, self.library.docs[uid]):
                    out.setdefault(p, uid)
            return Result(tuple(out), len(cited.places), cited.several, frozenset(),
                          tuple(out.values()))  # fmt: skip
        return Result()

    def first(self, doc: Doc) -> tuple[Rule | None, Result]:
        for rule in self.guide.ties:
            got = self.result(rule, doc)
            if got.parcels:
                return rule, got
        return None, Result()

    def land(self, doc: Doc) -> Land:
        """What a document itself says about its land, by every rule but `cited`."""
        parcels = {p for _, p in doc.stored}
        tied: tuple[str, ...] = ()
        printed: dict[str, frozenset[str]] = {}
        part = unlisted = False
        read_text: list[str] = []
        left: set[str] = set()
        cut: set[str] = set()
        by_text = False  # its keys come from the legal text, not from a column of parcel numbers
        for rule in self.guide.ties:
            if rule.kind == "cited" or not rule.takes(doc):
                continue
            tied = tied or self.result(rule, doc).parcels
            if rule.kind in ("number", *LEARNED) and rule.document and not rule.by_place:
                read = rule.document.read(doc.values(rule.document.source))
                part = part or any(r.part for r in read)
                unlisted = unlisted or (
                    len(read) > 1 and not all(self._look(rule, r, doc) for r in read))  # fmt: skip
                if read:
                    printed[rule.id] = frozenset(r.key for r in read)
                if rule.document.source == "legal_desc_raw":
                    got, missed, lists = rule.document.spans(doc.values("legal_desc_raw"))
                    by_text = by_text or bool(read)
                    read_text += got
                    left.update(missed)
                    cut.update(lists)
        unread = {t for t in left if not any(m in t or t in m for m in read_text)}
        return Land(frozenset(parcels | set(tied)), printed, part, unlisted,
                    frozenset(unread | cut) if by_text else frozenset())  # fmt: skip


def build(con: duckdb.DuckDBPyConnection, lake: Path, guide: Guide,
          only: Iterable[str] | None = None,
          owned: OwnerParcels | None = None) -> Ties:  # fmt: skip
    docs = documents(con, lake, guide.source_id, only)
    refs = references(con, lake, guide.source_id) if guide.citations else {}
    papers = {r.id: papers_of(con, lake, guide.county, r.paper) for r in guide.ties if r.paper}
    return Ties(guide, docs, roll_of(con, lake, guide), Library(docs, refs), owned, papers)


# --- writing ------------------------------------------------------------------------------


Row = dict[str, Any]


def lots_approved() -> bool:
    """config/lot_rule.yaml carries the day the owner approved links that read a lot out of the
    legal text. No file, no day: not approved."""
    path = CONFIG_DIR / LOT_RULE
    said = (yaml.safe_load(path.read_text()) or {}).get("approved") if path.exists() else None
    if said is not None and type(said) is not date:
        raise GuideError(f"{LOT_RULE}: approved must be a day (2027-01-04) or null")
    return said is not None


def _passed(ties: Ties, doc: Doc, lots: bool) -> tuple[Rule, Result] | None:
    """The document's parcels, when a stored link or a measured rule that `run` writes gives
    them: the first rule that ties it, or a later one that gives the very same parcels. A rule
    gives several parcels only where it was right on such documents (`Guide.several`)."""
    first, tied = ties.first(doc)
    guide = ties.guide
    for rule in guide.ties[guide.ties.index(first) :] if first else ():
        got = tied if rule is first else ties.result(rule, doc)
        measured = (rule.method(lots) and doc.doc_type in guide.links.get(rule.id, ())
                    and (len(got.parcels) == 1 or rule.id in guide.several))  # fmt: skip
        if set(got.parcels) == set(tied.parcels) and (rule.kind == "stored" or measured):
            return rule, got
    return None


def parcel_rows(ties: Ties, lots: bool) -> Iterator[Row]:
    guide = ties.guide
    for doc in ties.docs if any(guide.links.values()) else ():
        hit = _passed(ties, doc, lots)
        if hit is None or hit[0].kind == "stored":
            continue
        rule, got = hit
        have = {p for _, p in doc.stored}
        for parcel, key in zip(got.parcels, got.keys, strict=True):
            if parcel not in have:
                source = rule.paper.source if rule.paper else guide.roll
                evidence: dict[str, Any] = {
                    "rule": f"county_guide.{rule.id}@{guide.version}", "key": key,
                    "parcel_source_id": source, "part_of_parcel": parcel in got.parts}  # fmt: skip
                # a street, a deed's page, a lot: worked out
                if "number" not in rule.facts or "lot" in rule.facts:
                    evidence["label"] = LABEL
                yield {"instrument_uid": doc.uid, "parcel_uid": parcel,
                       "method": rule.method(lots), "evidence": evidence}  # fmt: skip


Pair = tuple[Citation, Doc, Doc, str]  # citation, paper, the paper it names, ref_type


def _pairs(ties: Ties) -> list[Pair]:
    """The papers that name an earlier one, of the types that passed, without the pairs the
    source holds already."""
    guide, library = ties.guide, ties.library
    printed = [c for c in guide.citations if c.document and guide.ref_links.get(c.id)]
    out: list[Pair] = []
    for doc in ties.docs if printed else ():
        have = {to for _, to in library.refs.get(doc.uid, [])}
        for c in printed:
            cited = library.cites(c, doc) if doc.doc_type in guide.ref_links[c.id] else None
            for to in cited.found if cited else ():
                if cited and to not in have:
                    have.add(to)
                    out.append((c, doc, library.docs[to], cited.ref_type))
    return out


def _against(mine: Land, theirs: Land, ref_type: str) -> str | None:
    """What the land that two papers name says against the link between them."""
    same = [(mine.printed[rule], keys) for rule, keys in theirs.printed.items()
            if rule in mine.printed]  # fmt: skip
    if mine.parcels and theirs.parcels:
        other = mine.parcels.isdisjoint(theirs.parcels)
    else:  # what both print is all there is to compare
        other = bool(same) and all(ours.isdisjoint(keys) for ours, keys in same)
    if other:
        return "on other land"
    if ref_type != "releases":
        return None
    less = bool(mine.parcels) and not theirs.parcels <= mine.parcels
    less = less or any(not keys <= ours for ours, keys in same)
    less = less or (theirs.unlisted and not same and bool(mine.parcels or mine.printed))
    # Land of the loan that the guide cannot read: the same words on the release are all of it.
    less = less or (bool(mine.parcels or mine.printed) and not theirs.unread <= mine.unread)
    return "for less land than the loan" if mine.part or less else None


def _scope(ties: Ties, doc: Doc, land: Land, lots: bool) -> str | None:
    """The one whole parcel a partial release frees, by a stored link or a rule that passed."""
    hit = _passed(ties, doc, lots)
    if hit is None or land.part or any(len(keys) > 1 for keys in land.printed.values()):
        return None
    return next(iter(land.parcels)) if len(land.parcels) == 1 else None


def paper_rows(ties: Ties, lots: bool, pairs: Iterable[Pair], agree: SamePeople,
               left_out: Counter[str]) -> Iterator[Row]:  # fmt: skip
    for c, doc, to, ref_type in pairs:
        land, scope = ties.land(doc), None
        why = _against(land, ties.land(to), ref_type)
        if why is None and ref_type == "partial_release":
            scope = _scope(ties, doc, land, lots)
            why = None if scope else "without one whole parcel"
        if why is None and doc.doc_type in ties.guide.by_name.get(c.id, ()) and (
                agree(doc, to) is False):  # fmt: skip
            why = "of other people"
        if why:
            left_out[why] += 1
            continue
        yield {"from_uid": doc.uid, "to_uid": to.uid, "ref_type": ref_type,
               "scope_parcel_uid": scope, "method": REF_METHOD}  # fmt: skip


def outputs(con: duckdb.DuckDBPyConnection, lake: Path, guide: Guide,
            left_out: Counter[str] | None = None) -> dict[str, list[Row]]:  # fmt: skip
    """{table: rows} for what the guide's measured block calls `links` (module docstring);
    `left_out` counts the links to an earlier paper that are not written, by the reason."""
    from equity.county_guide_names import People, Taught, list_date, owner_list, shared

    out: dict[str, list[Row]] = {"instrument_parcel": [], "instrument_ref": []}
    if not any((*guide.links.values(), *guide.ref_links.values())):
        return out
    lots, owned = lots_approved(), None
    if any(r.owner_teaches for r in guide.ties):  # as it was measured
        owned = Taught(People(con, lake, guide), owner_list(con, lake, guide),
                       list_date(con, lake, guide))  # fmt: skip
    ties = build(con, lake, guide, owned=owned)
    pairs = _pairs(ties)
    people = People(con, lake, guide, {d.uid for _, a, b, _ in pairs for d in (a, b)})
    papers = paper_rows(ties, lots, pairs, lambda a, b: shared(people.side(a), people.side(b)),
                        Counter() if left_out is None else left_out)  # fmt: skip
    out = {"instrument_parcel": list(parcel_rows(ties, lots)), "instrument_ref": list(papers)}
    key = {"instrument_parcel": "instrument_uid", "instrument_ref": "from_uid"}
    con.execute("CREATE OR REPLACE TEMP TABLE cg_tied (uid VARCHAR)")
    con.execute("INSERT INTO cg_tied SELECT unnest(?)",
                [sorted({r[key[t]] for t, rows in out.items() for r in rows})])  # fmt: skip
    cur = con.execute(f"""SELECT instrument_uid, {", ".join(PROVENANCE)}
        FROM {_current(con, files(lake, guide.source_id, "instrument"))}
        WHERE instrument_uid IN (SELECT uid FROM cg_tied)""")  # noqa: S608
    came = {uid: dict(zip(PROVENANCE, prov, strict=True)) for uid, *prov in cur.fetchall()}
    return {t: [{**r, **came[r[key[t]]]} for r in rows] for t, rows in out.items()}


def _needs(guide: Guide) -> dict[str, tuple[str, ...]]:
    """{source: the tables that the guide's rules and guards read}."""
    rules = (*guide.ties, *guide.checks)
    read = {f.source for r in rules if r.roll for f in r.roll.fields}
    taught = any(r.owner_teaches for r in rules)
    own, roll = ["instrument", "instrument_parcel", "instrument_ref"], ["parcel"]
    if taught or any(guide.by_name.values()):
        own += ["instrument_party", "party"]
    if read & STREETS:
        roll.append("address")
    if taught or "deed" in read or any(r.kind == "list_deed" for r in rules):
        roll.append("owner_snapshot")
    if taught:
        roll.append("party")
    needs = {guide.source_id: own, guide.roll: roll}
    for source in {r.paper.source for r in rules if r.paper}:
        needs[source] = [*needs.get(source, []), "instrument", "instrument_parcel"]
    return {source: tuple(dict.fromkeys(tables)) for source, tables in needs.items()}


def _missing(lake: Path, guide: Guide) -> str | None:
    """What a run on this machine would not see. Part of a county, or of its owner list, gives
    wrong links, not only fewer: a number that two parcels share looks like one parcel's."""
    for source, tables in _needs(guide).items():
        if not any((lake / source / "_parts").glob("*.json")):
            return f"{source}: no record in {lake} of its finished parts; pull its state first"
        absent = [f"{t}/{part}" for t in tables for part in _absent(lake / source, t)]
        if absent:
            return (f"{source}: {len(absent)} finished parts are not in {lake} "
                    f"({absent[0]} first); pull them first")  # fmt: skip
    return None


def _run_one(lake: Path, guide: Guide, sample: bool) -> tuple[dict[str, int], list[str]]:
    """(rows written per table, remarks)."""
    if guide.stale:
        raise RuntimeError(NOT_SCORED)
    missing = None if sample else _missing(lake, guide)
    if missing:
        raise RuntimeError(missing)
    left_out: Counter[str] = Counter()
    con = duckdb.connect()
    try:
        got = outputs(con, lake, guide, left_out)
    finally:
        con.close()
    src = lake / guide.source_id
    had = {t: _rows(src / t / FILE) for t in got if (src / t / FILE).exists()}
    with tempfile.TemporaryDirectory(prefix=".county-guides-", dir=lake) as tmp:
        written = {t: write_batches([rows], Path(tmp), t, FILE) for t, rows in got.items()}
        for t, n in written.items():  # both are ready: neither is replaced without the other
            (src / t).mkdir(parents=True, exist_ok=True)
            if n:
                (Path(tmp) / t / FILE).replace(src / t / FILE)
            else:
                (src / t / FILE).unlink(missing_ok=True)
            count_links(src, t)
    said = [f"{n} links to an earlier paper left out: {why}" for why, n in sorted(left_out.items())]
    said += [f"{t}: {had[t]} links before this run, {written[t]} now" for t in had if written[t]]
    said += [f"{t}/{FILE} is gone here; storage keeps its copy until it is removed there"
             for t in had if not written[t]]  # fmt: skip
    return written, said


def run(lake: Path, only: Sequence[str] | None = None, log: Any = print,
        sample: bool = False) -> dict[str, dict[str, int] | None]:  # fmt: skip
    """Rows written per county and table. None: a file it needs is not here or cannot be read,
    or its figures are of other rules, so nothing was changed and the links it already has stay;
    the other counties still run. `sample`: part of a county will do (never in data/lake)."""
    if sample and lake.resolve() == LAKE.resolve():
        raise ValueError(f"a sample is not run in {LAKE}: its links are not a county's")
    written: dict[str, dict[str, int] | None] = {}
    for guide in all_guides() if only is None else [load(s) for s in only]:
        try:
            n, said = _run_one(lake, guide, sample)
        except (RuntimeError, duckdb.Error) as e:
            written[guide.source_id] = None
            log(f"{guide.source_id}: NOT RUN, its stored links stay as they are: {e}")
            continue
        written[guide.source_id] = n
        log(f"{guide.source_id}: {n['instrument_parcel']} parcel links, "
            f"{n['instrument_ref']} links to an earlier paper")  # fmt: skip
        for remark in said:
            log(f"  {remark}")
    return written


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="equity.county_guides")
    ap.add_argument("command", choices=("check", "run"))
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--source", action="append", default=None,
                    help="a source_id with a guide (repeatable)")  # fmt: skip
    ap.add_argument("--sample", action="store_true",
                    help="run on part of a county, in another --lake than data/lake")  # fmt: skip
    args = ap.parse_args(argv)
    if args.command == "run":
        return int(None in run(args.lake, args.source, sample=args.sample).values())
    bad = 0
    for p in sorted((CONFIG_DIR / FOLDER).glob("*.yaml")):
        if args.source and p.stem not in args.source:
            continue
        try:
            g = load(p.stem)
            if g.stale:
                raise GuideError(NOT_SCORED)
            print(f"{p.stem}: {len(g.ties)} ties, {len(g.citations)} citations")
        except (GuideError, yaml.YAMLError) as e:
            bad += 1
            print(f"{p.stem}: {json.dumps(str(e))}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
