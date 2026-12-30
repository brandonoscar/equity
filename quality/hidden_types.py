"""Find recorded documents hidden under the OTHER bucket.

Counties use their own labels for a recorded document. A recorder config maps each raw label
to a canonical ``doc_type`` (DEED, MORTGAGE, JUDGMENT_LIEN, RELEASE, ...); any label the config
does not map falls to ``default``, which is ``OTHER``. A lien or judgment search reads the
canonical type, so a label that lands in OTHER is invisible to it even when its own words say
``LIEN`` or ``JUDGMENT``. In one earlier sample, 4,077 of 205,112 documents sat in OTHER while
their name said deed, lien, release or judgment.

This module recounts, from stored sample files, every raw label that lands in OTHER -- its
source, the label, and how many documents -- and flags the ones whose *name* says they are a
lien, judgment or release. The flag is the build guard: :func:`misfiled` returns the offenders
and the CLI ``--check`` exits non-zero when any exist.

Scope of this first version: the config-driven ``doc_type: {field, map, default}`` family (the
``liens`` adapter, ``src/equity/adapters/liens.py`` ``_doc_type``). The compiled-index family
(``compiled_idx``) maps labels through a shared lexicon and is counted by
``equity.adapters.compiled_idx_scaffold``; wiring its OTHER bucket in here is the next step
(see ``docs/hidden_types.md``). Nothing here changes a config or reaches a legal conclusion.

No AI, no network: it reads YAML configs and stored JSON samples only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
FIXTURES = ROOT / "tests" / "fixtures" / "adapters"

# A raw label whose *words* say the document is a lien, judgment, or the release/satisfaction of
# one. These are the kinds a lien/judgment search must not miss, so one of them in OTHER is a
# defect, not a judgement call. Word boundaries only: a bare short code (e.g. "JL") is never
# guessed from here.
#
# LIEN/JUDGMENT/RECONVEYANCE/SATISFACTION always count. "RELEASE" counts only with a lien object
# next to it, so a non-lien release such as the NY DOT "Release of Maintenance Jurisdiction" (a
# road record, not a lien release) is not falsely flagged -- the "never guess" rule in reverse.
EXCLUDE = re.compile(
    r"\b(WAIVER|SUBORDINAT\w*|GUARANT\w*|AGREEMENT|INFORMATION|RIGHTS|CHATTEL|WATER|"
    r"ASSIGNMENT|AMEND\w*)\b"
)
STRONG = re.compile(r"\b(LIEN|JUDGMENT|JUDGEMENT|RECONVEYANCE|SATISFACTION)\b")
LIEN_WORD = re.compile(r"\b(LIEN|JUDGMENT|JUDGEMENT)\b")
# The release/satisfaction of a lien. RECONVEYANCE and SATISFACTION are inherently lien payoffs;
# RELEASE/DISCHARGE/CANCELLATION/TERMINATION/REVOCATION count only beside a lien object, so the
# NY DOT "Release of Maintenance Jurisdiction" (a road record) stays "unclear".
INHERENT_RELEASE = re.compile(r"\b(RECONVEY\w*|SATISF\w*)\b")
RELEASE_TERMS = re.compile(r"\b(RELEAS\w*|DISCHARG\w*|CANCEL\w*|TERMINAT\w*|REVOC\w*|REVOK\w*)\b")
LIEN_OBJECT = re.compile(
    r"\b(LIEN|MORTGAGE|DEED|TRUST|TAX|MECHANIC|HOA|UCC|SECURITY|ENCUMBRANCE|JUDGMENT|JUDGEMENT)\b"
)
# Deeds and mortgages: also missed when left in OTHER, but reported (not failed) because a
# config may deliberately park blank master forms there ("MASTER FORM DEED OF TRUST").
DEED_LIKE = re.compile(r"\b(DEED|MORTGAGE|CONVEYANCE)\b")

OTHER = "OTHER"


def verdict(name: str) -> str:
    """What a label's words say it is: ``lien``, ``release`` (the release of a lien), ``deed``,
    or ``unclear``. ``lien`` and ``release`` are the misses a lien/judgment search makes.

    EXCLUDE wins first: words that look lien-ish but are not a real-property lien/judgment/
    release (a WAIVER/SUBORDINATION/GUARANTY is not a lien; CHATTEL is personal property; WATER
    is a water right; an ASSIGNMENT/AMENDMENT is a transfer/modification) stay ``unclear`` for a
    human, never flagged -- the "never guess" rule in reverse."""
    v = " ".join((name or "").upper().split())
    if EXCLUDE.search(v):
        return "unclear"
    if INHERENT_RELEASE.search(v) or (RELEASE_TERMS.search(v) and LIEN_OBJECT.search(v)):
        return "release"
    if LIEN_WORD.search(v):
        return "lien"
    if DEED_LIKE.search(v):
        return "deed"
    return "unclear"


@dataclass(frozen=True)
class Spec:
    """One recorder config's doc_type rule: which field holds the label, the UPPER label -> type
    map, and the default type for an unmapped label."""

    source_id: str
    field: str
    default: str
    mapping: Mapping[str, str]


@dataclass(frozen=True)
class OtherCode:
    """A raw label that lands in OTHER, with its sample count and what its name says."""

    source_id: str
    raw_value: str
    count: int
    name_says: str  # "misfiled" (lien/judgment/release), "deed-like", or "unclear"

    def as_row(self) -> dict[str, object]:
        return {
            "source_id": self.source_id,
            "raw_value": self.raw_value,
            "count": self.count,
            "name_says": self.name_says,
        }


def name_says(raw_value: str) -> str:
    vr = verdict(raw_value)
    if vr in ("lien", "release"):
        return "misfiled"
    if vr == "deed":
        return "deed-like"
    return "unclear"


def classify(raw_value: str, spec: Spec) -> str:
    """The canonical doc_type a label gets, mirroring liens.py ``_doc_type`` exactly."""
    return spec.mapping.get(raw_value.strip().upper(), spec.default)


def load_specs(config_dir: Path | None = None) -> dict[str, Spec]:
    """Every config that normalizes with a ``doc_type: {field, map, default}`` block, keyed by
    source_id. The map keys are upper-cased, as the adapter looks them up upper-cased."""
    base = config_dir or CONFIG_DIR
    out: dict[str, Spec] = {}
    for path in sorted(base.rglob("*.yaml")):
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError:
            continue
        if not isinstance(data, dict):
            continue
        dt = data.get("doc_type")
        if not (isinstance(dt, dict) and isinstance(dt.get("map"), dict) and dt.get("field")):
            continue
        sid = str(data.get("source_id") or path.stem)
        mapping = {str(k).strip().upper(): str(v) for k, v in dt["map"].items()}
        out[sid] = Spec(sid, str(dt["field"]), str(dt.get("default") or OTHER), mapping)
    return out


def _rows_of(fixture_dir: Path) -> Iterable[Mapping[str, object]]:
    """Every record in a source's stored sample files (adapter JSON with a ``rows`` list)."""
    for path in sorted(fixture_dir.glob("*.json")):
        try:
            blob = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        rows = blob.get("rows") if isinstance(blob, dict) else None
        if isinstance(rows, list):
            for r in rows:
                if isinstance(r, Mapping):
                    yield r


def recount(
    records_by_source: Mapping[str, Iterable[Mapping[str, object]]],
    specs: Mapping[str, Spec],
) -> list[OtherCode]:
    """Every raw label that lands in OTHER, with its count, largest first."""
    tally: dict[tuple[str, str], int] = Counter()
    for sid, rows in records_by_source.items():
        spec = specs.get(sid)
        if spec is None:
            continue
        for row in rows:
            raw = str(row.get(spec.field) or "").strip()
            if not raw:
                continue
            if classify(raw, spec) == OTHER:
                tally[(sid, raw)] += 1
    codes = [OtherCode(sid, raw, n, name_says(raw)) for (sid, raw), n in tally.items()]
    codes.sort(key=lambda c: (-c.count, c.source_id, c.raw_value))
    return codes


def recount_fixtures(specs: Mapping[str, Spec], fixtures: Path | None = None) -> list[OtherCode]:
    """Recount over the stored adapter samples in ``tests/fixtures/adapters`` (no download)."""
    fx = fixtures or FIXTURES
    records = {sid: _rows_of(fx / sid) for sid in specs if (fx / sid).is_dir()}
    return recount(records, specs)


def misfiled(codes: Iterable[OtherCode]) -> list[OtherCode]:
    """The offenders: a name that says lien, judgment or release, sitting in OTHER."""
    return [c for c in codes if c.name_says == "misfiled"]


@dataclass(frozen=True)
class CodeEntry:
    """One row of a config's ``codes:`` table: the county's code, its printed name, and the
    canonical doc_type the config assigns it."""

    source_id: str
    code: str
    name: str
    doc_type: str

    @property
    def says(self) -> str:
        return verdict(self.name)

    def as_row(self) -> dict[str, object]:
        return {
            "source_id": self.source_id,
            "code": self.code,
            "name": self.name,
            "doc_type": self.doc_type,
            "says": self.says,
        }


def load_code_tables(config_dir: Path | None = None) -> list[CodeEntry]:
    """Every (source_id, code, name, doc_type) declared in a config's ``codes:`` table
    (CODE -> {name, doc_type, ...}) -- the compiled-index family's own mapping. This reads the
    config, not documents: it covers every such county with no download."""
    base = config_dir or CONFIG_DIR
    out: list[CodeEntry] = []
    for path in sorted(base.rglob("*.yaml")):
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError:
            continue
        if not isinstance(data, dict):
            continue
        codes = data.get("codes")
        if not isinstance(codes, dict):
            continue
        sid = str(data.get("source_id") or path.stem)
        for code, meta in codes.items():
            if not isinstance(meta, Mapping) or "doc_type" not in meta:
                continue
            name = str(meta.get("name") or code)
            out.append(CodeEntry(sid, str(code), name, str(meta["doc_type"])))
    return out


def audit_code_tables(entries: Iterable[CodeEntry]) -> list[CodeEntry]:
    """Codes a config files under OTHER whose name says lien/judgment/release/deed -- the config's
    own declared mapping misses them. Clear ``lien``/``release`` first, then ``deed``; the
    ``unclear`` lien-ish labels (waivers, subordinations, assignments, ...) are left out for a
    human to decide."""
    bad = [e for e in entries if e.doc_type == OTHER and e.says in ("lien", "release", "deed")]
    rank = {"lien": 0, "release": 1, "deed": 2}
    bad.sort(key=lambda e: (rank.get(e.says, 9), e.source_id, e.name))
    return bad


def clear_misses(entries: Iterable[CodeEntry]) -> list[CodeEntry]:
    """Only the unambiguous misses (a lien/judgment, or the release of one) -- what the build
    guard fails on."""
    return [e for e in audit_code_tables(entries) if e.says in ("lien", "release")]


# A canonical doc_type to propose for each verdict. "lien" stays deliberately open: the subtype
# (JUDGMENT_LIEN, TAX_LIEN_FEDERAL, MECHANICS_LIEN, ...) is read from the name by a human, never
# guessed here. None means "leave in OTHER / needs a human".
PROPOSED_TYPE: dict[str, str | None] = {
    "lien": "a lien type (subtype from the name)",
    "release": "RELEASE",
    "deed": "DEED or MORTGAGE (from the name)",
    "unclear": None,
}


@dataclass(frozen=True)
class UnreadName:
    """A document name that no config reads as a type (it sits in OTHER), with how widespread it
    is and the type its words suggest. ``counties`` is cross-county prevalence, countable from
    config with no download; document-level counts need a lake sample and are not included."""

    name: str
    counties: int
    codes: int
    says: str
    proposed: str | None
    examples: tuple[str, ...]

    def as_row(self) -> dict[str, object]:
        return {
            "name": self.name,
            "counties": self.counties,
            "codes": self.codes,
            "says": self.says,
            "proposed": self.proposed,
            "examples": list(self.examples),
        }


def common_unread_names(entries: Iterable[CodeEntry], top: int = 200) -> list[UnreadName]:
    """The most common document names filed under OTHER, by how many counties use each (then by
    how many code rows), largest first. Each carries the type its words suggest, for review."""
    agg: dict[str, dict[str, Any]] = {}
    for e in entries:
        if e.doc_type != OTHER:
            continue
        key = " ".join(e.name.upper().split())
        if not key:
            continue
        a = agg.setdefault(key, {"counties": set(), "codes": 0})
        a["counties"].add(e.source_id)
        a["codes"] += 1
    rows = [
        UnreadName(
            name=key,
            counties=len(a["counties"]),
            codes=int(a["codes"]),
            says=verdict(key),
            proposed=PROPOSED_TYPE[verdict(key)],
            examples=tuple(sorted(a["counties"])[:3]),
        )
        for key, a in agg.items()
    ]
    rows.sort(key=lambda r: (-r.counties, -r.codes, r.name))
    return rows[:top]


# ---------------------------------------------------------------------------
# Corrections: give each CLEAR lien/release code in OTHER its exact doc_type.
#
# A correction is only proposed when the exact type is READ, never guessed:
#   * learned  -- the same name is already mapped to one lien/release type by other counties
#     (>=90% agreement), so this OTHER row simply disagrees with the consensus; or
#   * name     -- the name itself names the exact kind (FEDERAL TAX LIEN -> TAX_LIEN_FEDERAL,
#     MECHANIC'S LIEN -> MECHANICS_LIEN, ABSTRACT OF JUDGMENT -> ABSTRACT_OF_JUDGMENT, ...).
# Everything else -- a bare "TAX LIEN" (state or federal?), a renewal/continuation/correction of
# a lien, a UCC or transfer-on-death-deed "release" (not a real-property lien), "SATISFACTION
# (OTHER)" -- goes to a review list, left in OTHER for a human. Turning any of this on (rewriting
# a config's codes table, or retyping stored rows) is the owner's call; this only proposes.
LIEN_SUBTYPES = frozenset(
    {
        "TAX_LIEN_FEDERAL",
        "TAX_LIEN_STATE",
        "MECHANICS_LIEN",
        "HOA_LIEN",
        "ABSTRACT_OF_JUDGMENT",
        "JUDGMENT_LIEN",
        "STATUTORY_LIEN",
    }
)
RELEASE_SUBTYPES = frozenset({"RELEASE", "PARTIAL_RELEASE"})

# A word that makes a filing a change to a lien/release rather than the lien/release itself: its
# exact type is not the base type, so leave it for review.
MODIFIER = re.compile(
    r"\b(RENEWAL|CONTINU\w*|CONT|CORRECT\w*|RERECORD\w*|RE-RECORD\w*|AMEND\w*|ASSIGN\w*|"
    r"SUBORDINAT\w*|EXTENSION|MODIF\w*|TRANSFER)\b"
)
# A "release" of one of these is not the release of a real-property lien: review, never RELEASE.
NOT_A_LIEN_RELEASE = re.compile(
    r"\bUCC\b|\bFINANC\w* (STATEMENT|STMNT|STMT)\b|FIXTURE FILING|TRANSFER ON DEATH|"
    r"DEATH DEED|\bTOD\b|REVOCATION OF TRUST|\bCONTRACT\b"
)

# Undoing a release puts the lien back in force ("REVOCATION OF RELEASE OF FED TAX LIEN"), and a
# bare "TAX LIEN REVOKED" does not say which of the two was undone: review, never RELEASE.
UNDOES_A_RELEASE = re.compile(r"\bREVO[CK]\w*|\bRESCI\w*|REINSTAT")


def _norm(name: str) -> str:
    return " ".join((name or "").upper().split())


def name_exact_type(name: str, says: str) -> str | None:
    """The exact doc_type a clear lien/release name states, or None when it does not say.

    Reads the name only; adds no judgement the words do not carry (the "never guess" rule)."""
    n = _norm(name)
    if says == "lien":
        if re.search(r"\bFED(ERAL)?\b.*\bTAX\b|\bTAX\b.*\bFED(ERAL)?\b|\bIRS\b", n):
            return "TAX_LIEN_FEDERAL"
        if re.search(r"\b(STATE|ST)\b.{0,6}\bTAX LIEN\b|\bSTATE TAX\b", n) and not MODIFIER.search(
            n
        ):
            return "TAX_LIEN_STATE"
        if re.search(r"\b(MECHANIC\w*|CONSTRUCTION|CONTRACTOR'?S?)\b", n) and "LIEN" in n:
            return "MECHANICS_LIEN"
        if re.search(r"\b(HOA|HOMEOWNER\w*|ASSOCIATION|CONDOMINIUM|CONDO)\b", n) and "LIEN" in n:
            return "HOA_LIEN"
        if "ASSESSMENT LIEN" in n:
            return "HOA_LIEN"
        if re.search(r"\bABSTRACT\b.*\bJUDG", n) or re.search(r"\bJUDG\w* ABSTRACT\b", n):
            return "ABSTRACT_OF_JUDGMENT"
        if re.search(r"\bJUDG\w*\b", n) and not MODIFIER.search(n):
            return "JUDGMENT_LIEN"
        return None
    if says == "release":
        if NOT_A_LIEN_RELEASE.search(n) or UNDOES_A_RELEASE.search(n):
            return None
        if not re.search(r"\b(LIEN|MORTGAGE|DEED OF TRUST|JUDG\w*|RECONVEY\w*)\b", n):
            return None
        if "PARTIAL" in n:
            return "PARTIAL_RELEASE"
        if re.search(
            r"\b(RELEAS\w*|SATISF\w*|RECONVEY\w*|DISCHARG\w*|TERMINAT\w*|CANCEL\w*|REVOC\w*|"
            r"REVOK\w*)\b",
            n,
        ):
            return "RELEASE"
    return None


def learned_types(entries: Iterable[CodeEntry]) -> dict[str, str]:
    """{normalized name: the lien/release doc_type other counties agree it is}. Only names that
    at least one county maps to a single lien/release type with >=90% agreement are included."""
    tally: dict[str, Counter[str]] = {}
    for e in entries:
        if e.doc_type != OTHER and e.doc_type in (LIEN_SUBTYPES | RELEASE_SUBTYPES):
            tally.setdefault(_norm(e.name), Counter())[e.doc_type] += 1
    out: dict[str, str] = {}
    for name, cnts in tally.items():
        top, top_n = cnts.most_common(1)[0]
        if top_n / sum(cnts.values()) >= 0.9:
            out[name] = top
    return out


@dataclass(frozen=True)
class Correction:
    """A clear lien/release code sitting in OTHER, with the exact type it should be and how that
    type was read: ``learned`` (county consensus for the same name) or ``name`` (the name says)."""

    source_id: str
    code: str
    name: str
    to: str
    basis: str  # "learned" or "name"

    def as_row(self) -> dict[str, object]:
        return {"source_id": self.source_id, "code": self.code, "name": self.name,
                "from": OTHER, "to": self.to, "basis": self.basis}  # fmt: skip


def corrections(entries: Iterable[CodeEntry]) -> tuple[list[Correction], list[CodeEntry]]:
    """(confident corrections, review list) for every clear lien/release code in OTHER.

    A code already mapped to a non-OTHER type is never touched: corrections only ever move a row
    out of OTHER, never change an existing mapping."""
    entries = list(entries)
    learned = learned_types(entries)
    confident: list[Correction] = []
    review: list[CodeEntry] = []
    for e in clear_misses(entries):  # already restricted to OTHER, says in {lien, release}
        to = learned.get(_norm(e.name))
        basis = "learned" if to else None
        if to is None:
            to = name_exact_type(e.name, e.says)
            basis = "name" if to else None
        if to is not None and basis is not None:
            confident.append(Correction(e.source_id, e.code, e.name, to, basis))
        else:
            review.append(e)
    confident.sort(key=lambda c: (c.to, c.source_id, c.code))
    review.sort(key=lambda e: (e.says, e.source_id, e.name))
    return confident, review


def emit_corrections(entries: Iterable[CodeEntry]) -> str:
    """The correction table as YAML: a header, the confident corrections, and the review list.

    Deterministic, so the committed file can be regenerated and diffed. It is a PROPOSAL: no
    config or stored row is changed by writing it."""
    confident, review = corrections(entries)
    by_type: Counter[str] = Counter(c.to for c in confident)
    header = {
        "note": (
            "Clear lien/release codes a recorder config files under OTHER, with the exact "
            "doc_type each should be. PROPOSAL ONLY -- applying it (rewriting a codes table or "
            "retyping stored rows) needs the owner's sign-off. A correction only moves a code "
            "out of OTHER; it never changes a code already mapped to another type. Party roles "
            "(who owes / who is owed) are NOT changed here: the raw grantor/grantee -> debtor/"
            "creditor direction is county-specific and not in the code table, so it stays as the "
            "config has it ('other') and is flagged for review. Regenerate with: "
            "uv run python quality/hidden_types.py --corrections config/type_corrections.yaml"
        ),
        "clear_codes": len(confident) + len(review),
        "counties": len({c.source_id for c in confident} | {e.source_id for e in review}),
        "confident": len(confident),
        "review": len(review),
        "by_type": dict(sorted(by_type.items())),
    }
    body = {
        "summary": header,
        "corrections": [c.as_row() for c in confident],
        "review": [
            {
                "source_id": e.source_id,
                "code": e.code,
                "name": e.name,
                "says": e.says,
                "reason": "exact type not stated by the name",
            }
            for e in review
        ],
    }
    return yaml.safe_dump(body, sort_keys=False, allow_unicode=True, width=100)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="List recorded-document labels hidden in OTHER.")
    ap.add_argument(
        "--check",
        action="store_true",
        help="exit non-zero if any label whose name says lien/judgment/release is in OTHER",
    )
    ap.add_argument("--limit", type=int, default=50, help="how many rows to print")
    ap.add_argument("--json", action="store_true", help="print rows as JSON")
    ap.add_argument(
        "--names",
        type=int,
        metavar="N",
        help="instead, list the N most common document names filed under OTHER, by county, "
        "each with the type its words suggest (for review)",
    )
    ap.add_argument(
        "--corrections",
        metavar="PATH",
        help="instead, write the correction table (clear lien/release codes in OTHER with their "
        "exact doc_type, plus a review list) to PATH as YAML, and print a summary",
    )
    args = ap.parse_args(argv)

    if args.corrections is not None:
        entries = load_code_tables()
        text = emit_corrections(entries)
        Path(args.corrections).write_text(text, encoding="utf-8")
        confident, review = corrections(entries)
        print(
            f"wrote {args.corrections}: {len(confident)} confident correction(s) + "
            f"{len(review)} for review, across "
            f"{len({c.source_id for c in confident} | {e.source_id for e in review})} counties."
        )
        return 0

    if args.names is not None:
        names = common_unread_names(load_code_tables(), args.names)
        if args.json:
            print(json.dumps([n.as_row() for n in names], indent=2))
        else:
            print(f"{len(names)} most common document names filed under OTHER (by county):")
            print(f"{'counties':>8}  {'codes':>6}  {'says':<8}  name  ->  proposed")
            for n in names:
                print(
                    f"{n.counties:>8}  {n.codes:>6}  {n.says:<8}  "
                    f"{n.name}  ->  {n.proposed or 'review / leave OTHER'}"
                )
        return 0

    # Primary source: the code tables each config declares (covers every such county, no
    # download). Secondary: the field/map/default family recounted over stored samples.
    entries = load_code_tables()
    flagged = audit_code_tables(entries)
    clear = clear_misses(entries)
    fx_bad = misfiled(recount_fixtures(load_specs()))

    code_counties = {e.source_id for e in entries}
    flagged_counties = {e.source_id for e in flagged}

    if args.json:
        print(
            json.dumps(
                {
                    "code_table_counties": len(code_counties),
                    "flagged_counties": len(flagged_counties),
                    "clear_misses": len(clear),
                    "flagged": [e.as_row() for e in flagged[: args.limit]],
                    "fixture_misfiled": [c.as_row() for c in fx_bad],
                },
                indent=2,
            )
        )
    else:
        print(
            f"code tables: {len(code_counties)} counties; {len(flagged)} OTHER codes read as "
            f"lien/release/deed across {len(flagged_counties)} counties "
            f"({len(clear)} clear lien/release)."
        )
        print(f"{'says':<8}  source_id  |  code  ->  name")
        for e in flagged[: args.limit]:
            print(f"{e.says:<8}  {e.source_id}  |  {e.code}  ->  {e.name}")
        if fx_bad:
            print("\nsampled field/map/default labels in OTHER that say lien/judgment/release:")
            for c in fx_bad:
                print(f"  {c.source_id}: {c.raw_value!r} ({c.count})")

    if clear or fx_bad:
        print(
            f"\n{len(clear)} code(s) + {len(fx_bad)} sampled label(s) say "
            f"lien/judgment/release but sit in OTHER.",
            file=sys.stderr,
        )
        if args.check:
            return 1
    elif args.check:
        print("OK: no clear lien/judgment/release is hidden in OTHER.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
