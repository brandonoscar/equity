"""When each source was last read, so every fact in a claim package, title report or lead
export can carry the date of the data behind it. Exact rules, no AI.

The date of a source, best first:

  fetched   the newest fetch_log.retrieved_at of the source's lake build (data/lake/<id>/
            fetch_log/*.parquet), or of the saved file data/derived/freshness.json that
            `refresh` writes from a lake (so a machine with only the search index keeps it)
  indexed   the search index's sources.indexed_at: the source was read on or before that day
            (the index copies a build, it never reads the site itself)
  not known neither is present

An owner list whose own date is a year or more older than our read (equity.owner_dates) carries
that date too: "read 2026-12-23, owners as of 2023-07".

A debt source (the source of the judgment, lien or case a packet is about) read more than
STALE_DAYS days before the packet's date is flagged: a release, satisfaction or assignment
recorded since would not be in the packet. A debt source whose date is not known is flagged
too. Nothing is dropped for being stale.

    uv run python -m equity.freshness refresh            # writes data/derived/freshness.json
    uv run python -m equity.freshness show <source_id>...
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import duckdb

from equity import owner_dates

LAKE = Path("data/lake")
CACHE = Path("data/derived/freshness.json")
STALE_DAYS = 30
FRESHNESS_VERSION = "1"


@dataclass(frozen=True)
class Read:
    """The date a source was last read and how that date is known."""

    source_id: str
    read_on: date | None
    basis: str  # fetched | indexed | not known

    def label(self) -> str:
        dated = owner_dates.owners_as_of(self.source_id)
        return self._read() + (f", {dated.label(self.read_on)}" if dated else "")

    def _read(self) -> str:
        if self.read_on is None:
            return "read date not known"
        if self.basis == "indexed":
            return f"read on or before {self.read_on} (indexed)"
        return f"read {self.read_on}"

    def age_days(self, on: date) -> int | None:
        return None if self.read_on is None else (on - self.read_on).days

    def as_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "read_on": self.read_on,
            "basis": self.basis,
            "label": self.label(),
        }


def source_of(ref: str) -> str | None:
    """The source id of a ref written source_id:uid; None for a bare parcel_uid."""
    return ref.split(":", 1)[0] if ":" in ref else None


def from_lake(lake: Path = LAKE, ids: Iterable[str] | None = None) -> dict[str, date]:
    """The newest fetch_log.retrieved_at of each source built in a local lake."""
    want = set(ids) if ids is not None else None
    out: dict[str, date] = {}
    if not lake.is_dir():
        return out
    con = duckdb.connect()
    try:
        for d in sorted(p for p in lake.iterdir() if p.is_dir()):
            if want is not None and d.name not in want:
                continue
            files = sorted(str(f) for f in (d / "fetch_log").glob("*.parquet"))
            if not files:
                continue
            row = con.execute(
                "SELECT max(retrieved_at) FROM read_parquet(?, union_by_name = true)", [files]
            ).fetchone()
            v = row[0] if row else None
            if v is not None:
                out[d.name] = v.date() if isinstance(v, datetime) else v
    finally:
        con.close()
    return out


def from_cache(path: Path = CACHE) -> dict[str, date]:
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    return {k: date.fromisoformat(v) for k, v in data.get("fetched", {}).items() if v}


def from_index(con: duckdb.DuckDBPyConnection | None) -> dict[str, date]:
    """sources.indexed_at of each indexed source ({} without the table)."""
    if con is None:
        return {}
    try:
        rows = con.execute("SELECT source_id, max(indexed_at) FROM sources GROUP BY ALL").fetchall()
    except duckdb.Error:
        return {}
    return {str(s): (v.date() if isinstance(v, datetime) else v) for s, v in rows if v is not None}


def last_read(
    ids: Iterable[str],
    con: duckdb.DuckDBPyConnection | None = None,
    lake: Path = LAKE,
    cache: Path = CACHE,
) -> dict[str, Read]:
    """The Read of each source id (module docstring for the order)."""
    want = sorted({i for i in ids if i})
    fetched = from_cache(cache) | from_lake(lake, want)
    indexed = from_index(con)
    out: dict[str, Read] = {}
    for sid in want:
        if sid in fetched:
            out[sid] = Read(sid, fetched[sid], "fetched")
        elif sid in indexed:
            out[sid] = Read(sid, indexed[sid], "indexed")
        else:
            out[sid] = Read(sid, None, "not known")
    return out


def parcel_sources(
    con: duckdb.DuckDBPyConnection, parcel_uids: Iterable[str]
) -> dict[str, list[str]]:
    """The sources that hold each parcel (parcels and parcel_values tables)."""
    uids = sorted(set(parcel_uids))
    out: dict[str, list[str]] = {u: [] for u in uids}
    if not uids:
        return out
    for table in ("parcels", "parcel_values"):
        try:
            rows = con.execute(
                f"SELECT DISTINCT parcel_uid, source_id FROM {table} "  # noqa: S608
                "WHERE parcel_uid IN (SELECT unnest(?))",
                [uids],
            ).fetchall()
        except duckdb.Error:
            continue
        for u, s in rows:
            if s not in out[u]:
                out[u].append(s)
    return {u: sorted(v) for u, v in out.items()}


def ref_dates(
    refs: Iterable[str],
    con: duckdb.DuckDBPyConnection | None = None,
    lake: Path = LAKE,
    cache: Path = CACHE,
) -> dict[str, dict[str, Any]]:
    """For each ref: its sources and the date each was last read. A bare parcel_uid takes the
    sources that hold the parcel; its label is the oldest of them (the weakest date)."""
    refs = sorted(set(refs))
    psrc = parcel_sources(con, [r for r in refs if source_of(r) is None]) if con else {}
    srcs = {r: ([s] if (s := source_of(r)) else psrc.get(r, [])) for r in refs}
    reads = last_read({s for v in srcs.values() for s in v}, con, lake, cache)
    out: dict[str, dict[str, Any]] = {}
    for r in refs:
        rs = [reads[s] for s in srcs[r]]
        if not rs:
            out[r] = {
                "sources": [],
                "read_on": None,
                "basis": "not known",
                "label": "source not known",
            }
            continue
        unknown = [x for x in rs if x.read_on is None]
        weakest = unknown[0] if unknown else min(rs, key=lambda x: x.read_on or date.max)
        out[r] = {
            "sources": [x.as_dict() for x in rs],
            "read_on": weakest.read_on,
            "basis": weakest.basis,
            "label": weakest.label(),
        }
    return out


REF = re.compile(r"`([^`]+)`")


def cited(text: str) -> set[str]:
    """The refs a Markdown text cites in backticks."""
    return set(REF.findall(text))


def annotate(line: str, dates: dict[str, dict[str, Any]]) -> str:
    """A Markdown line with the read date of each ref it cites: inside a table row the date
    follows the ref in its cell; on any other line the dates (weakest first) close the line.
    A line citing nothing is left as it is."""
    if line.startswith("|"):
        return REF.sub(lambda m: f"{m.group(0)} [{dates[m.group(1)]['label']}]"
                       if m.group(1) in dates else m.group(0), line)  # fmt: skip
    labels = sorted({dates[r]["label"] for r in REF.findall(line) if r in dates})
    return f"{line} [{'; '.join(labels)}]" if labels else line


def section(dates: dict[str, dict[str, Any]], warns: list[str]) -> list[str]:
    """A "Data dates" Markdown section: stale-source warnings, then each source cited and
    when it was last read, then the own date of each owner list that has one (owner_dates)."""
    out = ["## Data dates"]
    out += ["", *[f"- WARNING: {w}" for w in warns]] if warns else []
    seen: dict[str, dict[str, Any]] = {}
    for d in dates.values():
        for s in d["sources"]:
            seen[s["source_id"]] = s
    if not seen:
        return [*out, "", "- No source dates found"]
    out += ["", "| Source | Last read | How the date is known |", "|---|---|---|"]
    out += [f"| {sid} | {s['read_on'] or 'not known'} | {s['basis']} |"
            for sid, s in sorted(seen.items())]  # fmt: skip
    own = [f"- {sid}: {o.label(s['read_on'])} ({o.basis})"
           for sid, s in sorted(seen.items()) if (o := owner_dates.owners_as_of(sid))]  # fmt: skip
    return [*out, "", *own] if own else out


def stale(read: Read, on: date, days: int = STALE_DAYS, kind: str = "debt source") -> str | None:
    """A warning when a debt source is older than `days` on the date, or its date is unknown."""
    if read.read_on is None:
        return (
            f"{kind} {read.source_id}: read date not known; a release, satisfaction "
            "or assignment recorded since the last read would not show"
        )
    age = (on - read.read_on).days
    if age > days:
        return (
            f"{kind} {read.source_id} was last read {read.read_on} ({age} days before "
            f"{on}, over {days}): a release, satisfaction or assignment recorded since "
            "would not show; re-read it before acting"
        )
    return None


def warnings(
    debt_sources: Iterable[str],
    on: date,
    con: duckdb.DuckDBPyConnection | None = None,
    lake: Path = LAKE,
    cache: Path = CACHE,
    days: int = STALE_DAYS,
    kind: str = "debt source",
) -> list[str]:
    reads = last_read(debt_sources, con, lake, cache)
    return [w for s in sorted(reads) if (w := stale(reads[s], on, days, kind))]


def refresh(lake: Path = LAKE, out: Path = CACHE) -> dict[str, Any]:
    """Save the lake's fetch dates so a machine with only the index still has them. Sources
    already saved and not in this lake keep their saved date."""
    old = from_cache(out)
    new = from_lake(lake)
    merged = old | new
    data = {
        "freshness_version": FRESHNESS_VERSION,
        "fetched": {k: merged[k].isoformat() for k in sorted(merged)},
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=1, sort_keys=True))
    return {"sources": len(merged), "from_this_lake": len(new)}


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("refresh", help="save the lake's fetch dates")
    r.add_argument("--lake", type=Path, default=LAKE)
    r.add_argument("--out", type=Path, default=CACHE)
    s = sub.add_parser("show", help="the last-read date of sources")
    s.add_argument("source_ids", nargs="+")
    s.add_argument("--lake", type=Path, default=LAKE)
    args = ap.parse_args(argv)
    if args.cmd == "refresh":
        print(json.dumps(refresh(args.lake, args.out)))
        return 0
    for read in last_read(args.source_ids, None, args.lake).values():
        print(f"{read.source_id}\t{read.label()}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
