"""Hold a match run's upload when its data is incomplete or its matches collapsed.

A run reads a source that is not in the lake as empty, so its matches vanish without an error, and
the upload then replaces last week's good result. After the match and before the upload:

    uv run python -m equity.matching.run_gate --run NH [--lake ...] [--derived ...]

compares the run with the one in storage (equity.matching.explain_changes) and exits 3 (held)
when any of these is true:

  - a source the run needs is not in the lake, its build never finished, or a table its build
    counted rows in has no file. A source that finished with no rows is not missing. A source its
    owner has paused (config: enabled: false) and that was never stored is not needed, and one
    listed in config/match_gate.yaml is a gap the owner has accepted.
  - the run used no owner lookup (equity.matching.crossstate), or one some source was never in
    (a source the run reads itself does not count)
  - a stored match was lost because its source is missing or now empty: its debt's source, or
    the owners' when its parcel has no owner at all this week and a source of owners (owners,
    deeds, record_owners, mortgages) is missing or finished with no rows; an owner list only for
    the parcels it held in the stored run (one empty every week, or a lot a whole list dropped,
    is no loss of its). A gap the owner has accepted counts too; a missing source of no owners
    (bankruptcy, registries, links) does not.
  - the open matches, the confirmed ones, or those of one source or one rule fell by more than half
    (from MIN_MATCHES or more); stored matches whose list the stored run never said, when a debt
    list is empty now or they are more than half of its matches

Everything else is reported and passes, including a run with nothing stored to compare. A person
who has read why can publish a held run with --accept (match_lanes run --accept STATE); the reasons
stay in the report. Results: run_gate.json (counts only) and match_changes.parquet, one row per
match gained or lost with its cause, both in the run's folder.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

from equity.config import CONFIG_DIR
from equity.lake_sync import DEFAULT_URL, Store
from equity.matching import explain_changes
from equity.matching.resolve import (
    DERIVED,
    LAKE,
    STATES,
    TABLES_READ,
    state_sources,
)

HELD = 3  # exit status
OWNER_KINDS = ("owners", "deeds", "record_owners", "mortgages")  # sources a run reads owners from
MIN_MATCHES = 10  # a drop from fewer is listed, not held
KEPT_SHARE = 0.5
REPORT = "run_gate.json"


def absent(
    lake: Path, sources: list[str], tables: Sequence[str] = TABLES_READ
) -> dict[str, str]:  # fmt: skip
    """{source: why} for the sources the lake does not hold whole."""
    found: dict[str, str] = {}
    for s in sources:
        marker = lake / s / "_counts.json"
        if not (lake / s).is_dir():
            found[s] = "not in the lake"
        elif not marker.exists():
            found[s] = "its build did not finish"
        else:
            counts = json.loads(marker.read_text())
            gone = [t for t in tables
                    if counts.get(t) and not any((lake / s / t).glob("*.parquet"))]  # fmt: skip
            if gone:
                found[s] = f"no file for {', '.join(gone)}"
    return found


def empty(lake: Path, sources: list[str]) -> list[str]:
    """The sources whose build finished with no rows at all."""
    return [s for s in sources if (lake / s / "_counts.json").exists()
            and not any(json.loads((lake / s / "_counts.json").read_text()).values())]  # fmt: skip


def paused(source: str) -> bool:
    """The owner has paused this source's adapter (enabled: false in its config)."""
    from equity.adapters.registry import REGISTRY

    return any(not getattr(getattr(c(), "config", None), "enabled", True)
               for c in REGISTRY if c.source_id == source)  # fmt: skip


def known_gaps() -> set[str]:
    """Sources the owner lets a run be published without (config/match_gate.yaml)."""
    data = yaml.safe_load((CONFIG_DIR / "match_gate.yaml").read_text()) or {}
    return set(data.get("known_gaps") or [])


def fetch_stored(store: Store, run: str, to: Path) -> bool:
    """Copy what the comparison reads of the stored run to `to`. False when nothing is stored.
    claims.parquet (70 MB) only for a run stored before run_debts.parquet existed."""
    files, _ = store.list_dir(f"derived/{run}/")
    if not {"summary.json", "matches.parquet"} <= set(files):
        return False
    debts = explain_changes.RUN_DEBTS
    for name in ("summary.json", "matches.parquet", explain_changes.RUN_OWNERS,
                 debts if debts in files else "claims.parquet"):  # fmt: skip
        if name in files:
            (to / name).write_bytes(store.download(f"derived/{run}/{name}"))
    return True


def _collapsed(what: str, counts: list[int]) -> list[str]:
    was, now = counts
    if was >= MIN_MATCHES and now < was * KEPT_SHARE:
        return [f"{what} fell from {was:,} to {now:,}"]
    return []


def check(
    state: str, lake: Path, derived: Path, stored: Path | None, accept: bool = False
) -> dict[str, Any]:
    """The gate's report on the run in derived/<state>, `held` true when it must not be uploaded.
    `stored` is a folder with the last run, None when there is none."""
    out = derived / state.lower()
    needed = state_sources(state)
    gone = absent(lake, needed)
    skipped = sorted(s for s in gone if gone[s] == "not in the lake" and paused(s))
    missing = {s: why for s, why in gone.items() if s not in skipped}
    known = known_gaps() & set(missing)
    reasons = [f"needed source {s}: {why}" for s, why in missing.items() if s not in known]
    # The owner lookup (equity.matching.crossstate): property outside the run's own lists.
    summary = json.loads((out / "summary.json").read_text())
    if "owner_lookup" in summary:
        lookup = summary["owner_lookup"]
        if lookup is None:
            reasons.append("matched without the owner lookup (--without-lookup)")
        # A source the run reads itself (just added to it, built after its match) misses nothing.
        elif lacking := [s for s in lookup["never_built"] if s not in STATES[state]["owners"]]:
            n = len(lacking)
            reasons.append(f"the owner lookup lacks {n} owner sources never built into it")
    report: dict[str, Any] = {"run": state, "missing": missing, "paused": skipped,
                              "known_gaps": sorted(known)}  # fmt: skip
    if stored is None:
        report["compared_with"] = None
    else:
        spec = STATES[state]
        owner_sources = sorted({s for k in OWNER_KINDS for s in spec.get(k) or []} & set(needed))
        owners_gone = sorted({*(set(missing) & set(owner_sources)), *empty(lake, owner_sources)})
        # An owner list takes only the parcels it held in the stored run; deeds and the like, any.
        lists_gone = [s for s in owners_gone if s in (spec.get("owners") or [])]
        found = explain_changes.compare(
            stored, out, sources=needed, missing=sorted(missing),
            owners_missing=bool(set(owners_gone) - set(lists_gone)), owners_gone=lists_gone,
        )  # fmt: skip
        report["compared_with"] = "the stored run"
        report |= found
        for source, n in found["lost_with_source"].items():
            if source not in missing or source in known:
                reasons.append(f"{n:,} matches lost with their source: {source}")
        # A gap not accepted is a reason already; one accepted, or a list now empty, is not.
        named = [s for s in owners_gone if s not in missing or s in known]
        if (n := found["lost_with_owners"]) and named:
            reasons.append(f"{n:,} matches lost with their owners' source: {', '.join(named)}")
        reasons += _collapsed("matches", found["matches"])
        reasons += _collapsed("confirmed matches", found["confirmed"])
        # A run stored with neither run_debts.parquet nor claims.parquet (Ohio's, 2026-11-23)
        # never said which list its debts came from: those this week still reads take their list
        # from it, the rest stay unknown. Always 0 this week, so not a list that collapsed; they
        # hold the run when a debt list is now empty, or when they are most of the stored matches.
        unknown = found["by_source"].get("unknown", [0, 0])[0]
        report["stored_without_source"] = unknown
        emptied = empty(lake, sorted(set(needed) - set(owner_sources)))
        if unknown and emptied:
            reasons.append(f"{unknown:,} stored matches are on debts no list has this week, "
                           f"and these lists are empty: {', '.join(emptied)}")  # fmt: skip
        elif unknown >= MIN_MATCHES and unknown > found["matches"][0] * KEPT_SHARE:
            reasons.append(f"{unknown:,} of {found['matches'][0]:,} stored matches are on debts "
                           "no list has this week")  # fmt: skip
        for kind in ("source", "rule"):
            for name, counts in found[f"by_{kind}"].items():
                if (kind, name) != ("source", "unknown"):
                    reasons += _collapsed(f"matches of {kind} {name}", counts)
    report["reasons"] = reasons
    report["accepted"] = bool(reasons) and accept
    report["held"] = bool(reasons) and not accept
    (out / REPORT).write_text(json.dumps(report, indent=2))
    return report


def text(report: dict[str, Any]) -> str:
    """The report in a few lines, counts only."""
    verdict = "HELD" if report["held"] else "ACCEPTED" if report["accepted"] else "passed"
    lines = [f"{report['run']}: {verdict}", *(f"  - {r}" for r in report["reasons"])]
    if report["compared_with"] is None:
        return "\n".join([*lines, "  no stored run to compare with"])
    was, now = report["matches"]
    lines.append(f"  open matches {was:,} -> {now:,}")
    if n := report["stored_without_source"]:
        lines.append(f"  {n:,} stored matches are on debts no list has this week; the stored run "
                     "does not say which list they came from")  # fmt: skip
    for change in ("lost", "gained"):
        causes = ", ".join(f"{c} {n:,}" for c, n in report[change].items() if n)
        lines.append(f"  {change}: {causes or 'none'}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.matching.run_gate")
    ap.add_argument("--run", required=True, choices=sorted(STATES))
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--derived", type=Path, default=DERIVED)
    ap.add_argument("--stored", type=Path, help="a folder with the last run, not storage's")
    ap.add_argument("--accept", action="store_true",
                    help="a person has read the reasons: publish anyway")  # fmt: skip
    args = ap.parse_args(argv)
    with tempfile.TemporaryDirectory() as d:
        stored: Path | None = args.stored
        if stored is None:
            store = Store(base_url=os.environ.get("SUPABASE_STORAGE_URL", DEFAULT_URL),
                          key=os.environ.get("SUPABASE_SECRET_KEY") or None)  # fmt: skip
            stored = Path(d) if fetch_stored(store, args.run.lower(), Path(d)) else None
        report = check(args.run, args.lake, args.derived, stored, args.accept)
    print(text(report))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with Path(summary).open("a") as fh:
            fh.write(f"```\n{text(report)}\n```\n")
    return HELD if report["held"] else 0


if __name__ == "__main__":
    sys.exit(main())
