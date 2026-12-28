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
STRONG = re.compile(r"\b(LIEN|JUDGMENT|JUDGEMENT|RECONVEYANCE|SATISFACTION)\b")
RELEASE = re.compile(r"\bRELEASE\b")
LIEN_OBJECT = re.compile(
    r"\b(LIEN|MORTGAGE|DEED|TRUST|TAX|MECHANIC|HOA|UCC|SECURITY|ENCUMBRANCE|JUDGMENT)\b"
)
# Deeds and mortgages: also missed when left in OTHER, but reported (not failed) because a
# config may deliberately park blank master forms there ("MASTER FORM DEED OF TRUST").
DEED_LIKE = re.compile(r"\b(DEED|MORTGAGE|CONVEYANCE)\b")

OTHER = "OTHER"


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
    v = raw_value.upper()
    if STRONG.search(v) or (RELEASE.search(v) and LIEN_OBJECT.search(v)):
        return "misfiled"
    if DEED_LIKE.search(v):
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="List recorded-document labels hidden in OTHER.")
    ap.add_argument(
        "--check",
        action="store_true",
        help="exit non-zero if any label whose name says lien/judgment/release is in OTHER",
    )
    ap.add_argument("--limit", type=int, default=50, help="how many rows to print")
    ap.add_argument("--json", action="store_true", help="print rows as JSON")
    args = ap.parse_args(argv)

    specs = load_specs()
    codes = recount_fixtures(specs)
    shown = codes[: args.limit]

    if args.json:
        print(json.dumps([c.as_row() for c in shown], indent=2))
    else:
        print(
            f"{len(specs)} configs with a field/map/default doc_type; "
            f"{len({c.source_id for c in codes})} have OTHER labels in their sample."
        )
        print(f"{'count':>6}  {'name_says':<10}  source_id / raw_value")
        for c in shown:
            print(f"{c.count:>6}  {c.name_says:<10}  {c.source_id}  |  {c.raw_value}")

    bad = misfiled(codes)
    if bad:
        print(f"\n{len(bad)} label(s) say lien/judgment/release but sit in OTHER:", file=sys.stderr)
        for c in bad:
            print(f"  {c.source_id}: {c.raw_value!r} ({c.count})", file=sys.stderr)
        if args.check:
            return 1
    elif args.check:
        print("OK: no lien/judgment/release label is hidden in OTHER.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
