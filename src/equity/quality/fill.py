"""How full each column of a build is, and which columns a new build lost.

A source that renames or drops a field still answers, and the build still has every row: only the
column that field fed is empty. equity.refresh compares the new build with the one it would
replace and keeps the old one when a column went blank or mostly blank.

The comparison is on what was stored, never on the field names a live answer shows: many sources
leave a field out of a record that has no value for it, so the names seen change from day to day
while nothing is wrong (tx.harris.jp.civil_judgments and oh.cincinnati.permit_owner_contacts,
December 2026).
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from equity.quality import footers
from equity.quality.footers import Footer, Tail
from equity.schema.catalog import FACT_TABLES, LOADER_COLUMNS, PROVENANCE_COLUMNS

# {table: {"rows": rows read, "filled": {column: values that are not blank}}}
Profile = dict[str, dict[str, Any]]

TABLES = frozenset({*FACT_TABLES, "address"} - {"data_issue"})
OWN = frozenset({*PROVENANCE_COLUMNS, *LOADER_COLUMNS})  # ours, not the source's
KEEP_SHARE = 0.5  # a column may fall to this part of the share of rows it filled, not lower
MIN_VALUES = 50  # with fewer values expected, only a column gone wholly blank counts...
MIN_GONE = 10  # ...and only from this many
STORED_FILES = 30  # per table, spread evenly, when the old build has to be read from storage


class DamagedBuild(RuntimeError):
    """A finished build whose files do not hold the rows it counted."""


@dataclass(frozen=True)
class Lost:
    table: str
    column: str
    before: float  # share of rows filled
    after: float

    def __str__(self) -> str:
        return (
            f"{self.table}.{self.column}: filled in {self.before:.0%} -> {self.after:.0%} of rows"
        )


def summarize(files: Iterable[tuple[str, Footer]]) -> Profile:
    """The profile of (table, footer) pairs. A column a file does not have is blank in it."""
    out: Profile = {}
    for table, footer in files:
        t = out.setdefault(table, {"rows": 0, "filled": {}})
        t["rows"] += footer.rows
        for name, col in footer.columns.items():
            if name not in OWN:
                t["filled"][name] = t["filled"].get(name, 0) + col.filled
    return out


def of_build(src: Path, counts: Mapping[str, int]) -> Profile:
    """The profile of a whole build on this machine. Raises DamagedBuild when its files are
    missing, unreadable, or hold other row counts than `counts`."""
    paths = {p: t for t in sorted(TABLES) for p in sorted((src / t).glob("*.parquet"))}
    try:
        read = footers.local(paths)
    except Exception as exc:
        raise DamagedBuild(f"a file cannot be read: {str(exc)[:200]}") from exc
    profile = summarize((t, read[p]) for p, t in paths.items())
    for table in sorted(TABLES):
        want, have = int(counts.get(table, 0)), profile.get(table, {"rows": 0})["rows"]
        if want != have:
            raise DamagedBuild(f"{table}: {want:,} rows built, {have:,} in its files")
    return profile


def of_stored(src: Path, tail: Tail) -> Profile:
    """The profile of the build that storage holds, from the ends of up to STORED_FILES of each
    table's files. `src` is its local folder, whose part markers name them."""
    parts: dict[str, list[str]] = {}
    markers = sorted((src / "_parts").glob("*.json"))
    for marker in markers:
        for table, n in json.loads(marker.read_text()).get("counts", {}).items():
            if n and table in TABLES:
                parts.setdefault(table, []).append(marker.stem)
    if not markers:  # built as one store, exported as part 00000
        counts = json.loads((src / "_counts.json").read_text())
        parts = {t: ["00000"] for t, n in counts.items() if n and t in TABLES}
    keys = {f"{src.name}/{t}/{p}.parquet": t
            for t, names in sorted(parts.items())
            for p in footers.spread(names, STORED_FILES)}  # fmt: skip
    good, _ = footers.stored(keys, tail)  # a file that is not there cannot be compared with
    return summarize((keys[k], f) for k, f in good.items())


def lost(before: Profile, after: Profile, kept_rows: Mapping[str, int]) -> list[Lost]:
    """Columns that `before` filled and `after` has blank, or filled under KEEP_SHARE as often,
    worst first. `kept_rows` is the rows of each table in the build before (`before` may be a
    sample of them). Tables left with no rows are judged by equity.refresh.refusal, except
    address, which is no fact table: with it gone, every one of its columns is."""
    found: list[Lost] = []
    for table, old in sorted(before.items()):
        new = after.get(table) or {"rows": 0, "filled": {}}
        if not old["rows"] or (not new["rows"] and table != "address"):
            continue
        rows = new["rows"] or kept_rows.get(table, old["rows"])
        for column, n in sorted(old["filled"].items()):
            share = n / old["rows"]
            has = new["filled"].get(column, 0)
            expected, had = share * rows, share * kept_rows.get(table, old["rows"])
            gone = not has and expected >= MIN_GONE
            thin = expected >= MIN_VALUES and has < expected * KEEP_SHARE
            # Many new rows of a kind that never had the value thin a column out without
            # losing anything: then as many values are there as before.
            if (gone or thin) and has < had:
                found.append(Lost(table, column, share, has / rows))
    return sorted(found, key=lambda x: (x.after / x.before, -x.before, x.table, x.column))
