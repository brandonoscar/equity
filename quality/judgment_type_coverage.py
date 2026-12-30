"""Coverage of recorded-judgment type rules: which judgment sources have a judgment_class rule
set, which do not, and -- for the ones that do not -- the exact printed types they carry.

A recorded judgment is labelled by `config/judgment_classes.yaml`: a rule set chosen by the
source_id's prefix reads the printed type and index text and assigns a `judgment_class`, or leaves
it `unclear`. Most judgment sources have no rule set yet, so every one of their judgments is
`unclear`. This tool, from config alone (no download), reports the gap and groups the untyped
sources by state family with their real printed judgment types -- the groundwork for writing the
rules. It writes nothing and assigns no class.

Why this does not just write the rules: the owner's rule is "label by the exact type the entry
prints; when it does not say, mark unclear, never guess" (see the wv./fl.walton/fl.gadsden sets).
A bare "ABSTRACT OF JUDGMENT" does not say which court or that it is for money, so the signal for
a money/criminal class is in the index TEXT (case numbers, court), which lives in the lake, not in
these configs or the pseudonymized fixtures. So this reports what is there and proposes only the
owner's demonstrated-safe filters; activating any rule needs the lake to validate and the owner's
sign-off.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
FILINGS = "judgment_filings.yaml"
CLASSES = "judgment_classes.yaml"


def _judgment_sources(config_dir: Path) -> dict[str, dict[str, str]]:
    """{source_id: {printed doc_type_raw: filing_kind}} -- every judgment source and the types it
    files as judgments."""
    data = yaml.safe_load((config_dir / FILINGS).read_text(encoding="utf-8"))
    src = data.get("sources", data) if isinstance(data, dict) else {}
    return {k: v for k, v in src.items() if k != "sources" and isinstance(v, dict)}


def _rule_prefixes(config_dir: Path) -> list[str]:
    data = yaml.safe_load((config_dir / CLASSES).read_text(encoding="utf-8"))
    return list((data.get("rule_sets") or {}).keys())


@dataclass(frozen=True)
class FamilyCoverage:
    """Untyped judgment sources of one state, with the printed judgment types they carry."""

    state: str
    sources: tuple[str, ...]
    printed_types: tuple[str, ...]


@dataclass(frozen=True)
class Coverage:
    total: int
    typed: tuple[str, ...]  # sources matched by a rule-set prefix
    untyped: tuple[str, ...]  # sources with no rule set
    prefixes: tuple[str, ...]
    families: tuple[FamilyCoverage, ...]


def coverage(config_dir: Path | None = None) -> Coverage:
    base = config_dir or CONFIG_DIR
    sources = _judgment_sources(base)
    prefixes = _rule_prefixes(base)
    typed = sorted(s for s in sources if any(s.startswith(p) for p in prefixes))
    untyped = sorted(s for s in sources if not any(s.startswith(p) for p in prefixes))

    by_state_src: dict[str, list[str]] = defaultdict(list)
    by_state_types: dict[str, set[str]] = defaultdict(set)
    for sid in untyped:
        state = sid.split(".")[0]
        by_state_src[state].append(sid)
        for raw in sources[sid]:
            by_state_types[state].add(" ".join(str(raw).upper().split()))

    families = tuple(
        FamilyCoverage(
            state, tuple(sorted(by_state_src[state])), tuple(sorted(by_state_types[state]))
        )
        for state in sorted(by_state_src)
    )
    return Coverage(len(sources), tuple(typed), tuple(untyped), tuple(prefixes), families)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Recorded-judgment type-rule coverage.")
    ap.add_argument("--json", action="store_true", help="print the full report as JSON")
    args = ap.parse_args(argv)
    cov = coverage()
    if args.json:
        print(
            json.dumps(
                {
                    "total": cov.total,
                    "typed": len(cov.typed),
                    "untyped": len(cov.untyped),
                    "prefixes": list(cov.prefixes),
                    "families": [
                        {
                            "state": f.state,
                            "sources": list(f.sources),
                            "printed_types": list(f.printed_types),
                        }
                        for f in cov.families
                    ],
                },
                indent=2,
            )
        )
        return 0
    print(
        f"judgment sources: {cov.total}; typed by a rule set: {len(cov.typed)} "
        f"(prefixes {', '.join(cov.prefixes)}); untyped: {len(cov.untyped)}."
    )
    for f in cov.families:
        print(
            f"\n{f.state}: {len(f.sources)} untyped source(s); printed types: "
            f"{', '.join(f.printed_types)}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
