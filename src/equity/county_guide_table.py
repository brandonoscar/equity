"""The tables in docs/county_guides.md, from the figures each guide carries (`measured`, which
equity.county_guide_score writes). Nothing is measured here.

    uv run python -m equity.county_guide_table            # print them
    uv run python -m equity.county_guide_table --write    # put them in the page

A document counts once, under the first rule that ties it:

  stored      the loader's own link, or a deed equity.deed_links ties by book and page
  run         a rule that passed and that `equity.county_guides run` writes
  lot rule    a rule that passed but reads the lot out of the legal text, which is written only
              once such a rule is approved (docs/definitions.md)
  its loan    a release or assignment that takes the parcel of the loan it names (passed)
  unproven    a rule that did not pass, or had too few documents to check
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import yaml

from equity.config import CONFIG_DIR
from equity.county_guides import FOLDER, METHODS
from equity.deed_links import load as deed_links
from equity.geo import counties_in, norm_county_name

PAGE = Path("docs/county_guides.md")
START, END = "<!-- tables: equity.county_guide_table -->", "<!-- end of tables -->"
KINDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("deeds", ("DEED",)),
    ("loans", ("MORTGAGE", "DEED_OF_TRUST")),
    ("releases", ("RELEASE",)),
    ("assignments", ("ASSIGNMENT",)),
)
SHARES = ("stored", "run", "lot rule", "its loan", "unproven")
ENOUGH_TO_SHOW = 20  # documents of a kind; fewer say nothing


def county(source_id: str) -> str:
    """'de.newcastle.recorder_index' -> 'New Castle DE': the census name, or the source's own
    where it is not a county (a Rhode Island town)."""
    state, name = source_id.split(".")[:2]
    for c in counties_in(state):
        if norm_county_name(c.name).replace(" ", "").lower() == name.replace("_", ""):
            return f"{c.name.removesuffix(' County').removesuffix(' Parish')} {state.upper()}"
    return f"{name.replace('_', ' ').title()} {state.upper()}"


def group(rule: Mapping[str, Any], verdict: str | None) -> str:
    if rule["kind"] in ("stored", "list_deed"):
        return "stored"
    if verdict != "links":
        return "unproven"
    if rule["kind"] == "cited":
        return "its loan"
    return "run" if rule["kind"] in METHODS and not rule.get("reads_lot") else "lot rule"


def best_check(m: Mapping[str, Any]) -> str:
    """The check with the most documents, as 'right of checked (its name)'."""
    name, c = max(m.get("checks", {}).items(), key=lambda kv: kv[1]["of"], default=("", {"of": 0}))
    if c["of"] and not (m.get("tested_on") and c["of"] < ENOUGH_TO_SHOW):
        return f"{c['right']:,} of {c['of']:,} ({name})"
    on = [t.lower().replace("_", " ") for t in m.get("tested_on", ())]
    return "as on " + ", ".join(on) if on else "no check"


def shares(guide: Mapping[str, Any], types: tuple[str, ...]) -> tuple[int, Counter[str], str]:
    """(documents, documents per group, the check of the rule that ties the most)."""
    rules = {r["id"]: r for r in guide["ties"]}
    measured = guide["measured"]
    documents, groups, by_rule = 0, Counter[str](), Counter[tuple[str, str]]()
    for t in types:
        row = dict(measured["first_rule"].get(t) or {})
        documents += row.pop("documents", 0)
        row.pop("tied", None)
        for rule, n in row.items():
            got = measured["ties"].get(rule, {}).get(t, {})
            groups[group(rules[rule], got.get("verdict"))] += n
            by_rule[rule, t] += n
    if not by_rule:
        return documents, groups, ""
    (rule, t), _ = by_rule.most_common(1)[0]
    return documents, groups, best_check(measured["ties"].get(rule, {}).get(t, {}))


def _share(n: int, of: int) -> str:
    return f"{100 * n / of:.0f}%" if n else ""


def tie_rows(guides: Mapping[str, Mapping[str, Any]]) -> Iterator[str]:
    yield "| County | Kind | Documents | " + " | ".join(SHARES) + " | no parcel | main rule right |"
    yield "|---|---|---:|" + "---:|" * (len(SHARES) + 1) + "---|"
    for source, g in guides.items():
        for name, types in KINDS:
            n, groups, right = shares(g, types)
            if n < ENOUGH_TO_SHOW:
                continue
            cells = [_share(groups[s], n) for s in SHARES] + [_share(n - groups.total(), n)]
            yield f"| {county(source)} | {name} | {n:,} | {' | '.join(cells)} | {right} |"


def paper_rows(guides: Mapping[str, Mapping[str, Any]]) -> Iterator[str]:
    yield (
        "| County | Kind | Rule | Documents | name a paper | found | same person on both | result |"
    )
    yield "|---|---|---|---:|---:|---:|---|---|"
    for source, g in guides.items():
        for rule, types in (g["measured"].get("citations") or {}).items():
            for t, m in types.items():
                if t not in ("RELEASE", "PARTIAL_RELEASE", "ASSIGNMENT") or not m["printed"]:
                    continue
                n = m["documents"]
                if n < ENOUGH_TO_SHOW or 100 * m["found"] < n:
                    continue
                yield (
                    f"| {county(source)} | {t.lower().replace('_', ' ')} | {rule} | {n:,} | "
                    f"{_share(m['printed'], n)} | {_share(m['found'], n) or '0%'} | "
                    f"{best_check(m)} | {m['verdict']} |"
                )


def not_yet_linked(guides: Mapping[str, Mapping[str, Any]]) -> str:
    """The counties whose `stored` column has deeds that no run writes yet."""
    by_page = [s for s, g in guides.items() if any(r["kind"] == "list_deed" for r in g["ties"])]
    names = ", ".join(county(s) for s in by_page if s not in deed_links()) or "none"
    return (
        "`stored` counts the deeds `equity.deed_links` ties by the page the owner list prints. "
        f"Not in `config/deed_links.yaml` yet, so not written: {names}."
    )


def tables(config_dir: Path | None = None) -> str:
    folder = (config_dir or CONFIG_DIR) / FOLDER
    raw = {p.stem: yaml.safe_load(p.read_text()) for p in sorted(folder.glob("*.yaml"))}
    guides = {s: g for s, g in raw.items() if g.get("measured")}
    return "\n".join(
        [
            "### Documents tied to a parcel, held-out half",
            "",
            *tie_rows(guides),
            "",
            not_yet_linked(guides),
            "",
            "### Papers tied to the earlier paper they name, held-out half",
            "",
            *paper_rows(guides),
        ]
    )


def write(page: Path = PAGE, config_dir: Path | None = None) -> None:
    head, rest = page.read_text().split(START)
    page.write_text(f"{head}{START}\n\n{tables(config_dir)}\n\n{END}{rest.split(END)[1]}")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="equity.county_guide_table")
    ap.add_argument("--write", action="store_true", help=f"put the tables in {PAGE}")
    if ap.parse_args(argv).write:
        write()
    else:
        print(tables())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
