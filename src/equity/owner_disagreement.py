"""Owner-layer disagreement counts: where two owner sources cover the same parcel, how often
their current owner name keys differ, per county and source pair.

    uv run python -m equity.owner_disagreement                       # IN and OH, data/lake
    uv run python -m equity.owner_disagreement --state OH --lake data/lake

Owner sources: every registered `<state>.*.parcels` and `<state>.*.owners` source. For each
source and parcel_uid, the current owners are the owner_snapshot rows (not superseded) with the
latest observed_on; their names (party.raw_name of the same source) become the matcher's name
key (equity.matching.resolve: upper-case words, sorted, distinct, stop words such as JR, ETAL
and TRUSTEE dropped). A parcel's key set is the sorted, distinct keys of its current owners.

Two sources cover the same parcel when they write the same parcel_uid (`<county FIPS>-<parcel
id>` for the config parcel adapters). Per county (the owner rows' jurisdiction) and source pair:

  parcels a / b   parcels each source holds a current owner key for
  both            parcels both sources hold
  same            both, with equal key sets
  differ, shared  both, key sets differ but have a key in common (an added or dropped owner)
  differ, none    both, no key in common

Counts only: no name, address or parcel id is printed, and nothing is stored (no labels).
Which source is right is not decided here.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import duckdb

from equity.geo import counties
from equity.matching.resolve import STOP

DEFAULT_STATES = ("IN", "OH")
LAKE = Path("data") / "lake"
OWNER_SUFFIXES = (".parcels", ".owners")


@dataclass(frozen=True)
class PairCount:
    county: str  # 5-digit FIPS
    source_a: str
    source_b: str
    parcels_a: int
    parcels_b: int
    both: int
    same: int
    differ_shared: int
    differ_none: int


def owner_sources(source_ids: Iterable[str], state: str) -> list[str]:
    prefix = state.lower() + "."
    return sorted({s for s in source_ids if s.startswith(prefix) and s.endswith(OWNER_SUFFIXES)})


def _files(lake: Path, source_id: str, table: str) -> list[str]:
    return [p.as_posix() for p in sorted((lake / source_id / table).glob("*.parquet"))]


def built(lake: Path, sources: Iterable[str]) -> list[str]:
    """The sources whose owner_snapshot and party tables are in the lake."""
    return [s for s in sources if _files(lake, s, "owner_snapshot") and _files(lake, s, "party")]


def _read(files: list[str]) -> str:
    return "read_parquet([" + ", ".join(f"'{f}'" for f in files) + "], union_by_name = true)"


def count(lake: Path, sources: list[str]) -> list[PairCount]:
    """Pair counts per county over the given sources (each must be `built`)."""
    if len(sources) < 2:
        return []
    con = duckdb.connect()
    stop = ", ".join(f"'{w}'" for w in STOP)
    con.execute(f"""
        CREATE MACRO name_key(n) AS array_to_string(list_sort(list_distinct(list_filter(
            string_split(trim(regexp_replace(upper(coalesce(n, '')), '[^A-Z0-9]+', ' ', 'g')), ' '),
            lambda w: length(w) >= 1 AND w NOT IN ({stop})))), ' ');
    """)  # fmt: skip
    snaps = " UNION ALL ".join(
        f"SELECT source_id, parcel_uid, party_id, observed_on, jurisdiction FROM "  # noqa: S608
        f"{_read(_files(lake, s, 'owner_snapshot'))} WHERE superseded_at IS NULL"
        for s in sources
    )
    parties = " UNION ALL ".join(
        f"SELECT source_id, party_id, raw_name FROM "  # noqa: S608
        f"{_read(_files(lake, s, 'party'))} WHERE superseded_at IS NULL"
        for s in sources
    )
    rows = con.execute(f"""
        WITH snap AS ({snaps}),
        cur AS (
            SELECT * FROM snap
            QUALIFY observed_on = max(observed_on) OVER (PARTITION BY source_id, parcel_uid)
        ),
        party AS (SELECT DISTINCT source_id, party_id, name_key(raw_name) AS k FROM ({parties})),
        keys AS (
            SELECT c.source_id, c.parcel_uid, min(c.jurisdiction) AS county,
                   list_sort(list_distinct(list(p.k))) AS ks
            FROM cur c JOIN party p ON p.source_id = c.source_id AND p.party_id = c.party_id
            WHERE p.k <> ''
            GROUP BY c.source_id, c.parcel_uid
        ),
        held AS (SELECT county, source_id, count(*) AS n FROM keys GROUP BY ALL),
        pairs AS (
            SELECT a.county, a.source_id AS source_a, b.source_id AS source_b,
                   count(*) AS both,
                   count(*) FILTER (WHERE a.ks = b.ks) AS same,
                   count(*) FILTER (WHERE a.ks <> b.ks
                                    AND len(list_intersect(a.ks, b.ks)) > 0) AS differ_shared,
                   count(*) FILTER (WHERE len(list_intersect(a.ks, b.ks)) = 0) AS differ_none
            FROM keys a JOIN keys b ON a.parcel_uid = b.parcel_uid AND a.source_id < b.source_id
            GROUP BY ALL
        ),
        grid AS (
            SELECT ha.county, ha.source_id AS source_a, hb.source_id AS source_b,
                   ha.n AS parcels_a, hb.n AS parcels_b
            FROM held ha JOIN held hb ON ha.county = hb.county AND ha.source_id < hb.source_id
        )
        SELECT g.county, g.source_a, g.source_b, g.parcels_a, g.parcels_b,
               coalesce(p.both, 0), coalesce(p.same, 0), coalesce(p.differ_shared, 0),
               coalesce(p.differ_none, 0)
        FROM grid g LEFT JOIN pairs p USING (county, source_a, source_b)
        ORDER BY ALL
    """).fetchall()  # noqa: S608
    return [PairCount(str(r[0]), str(r[1]), str(r[2]), *(int(x) for x in r[3:])) for r in rows]


def render(states: dict[str, tuple[list[str], list[str], list[PairCount]]]) -> str:
    """states: state -> (owner sources registered, of those built in the lake, pair counts)."""
    names = {c.fips5: c.name for c in counties()}
    lines = ["# Owner-layer disagreement", "",
             "Generated by `uv run python -m equity.owner_disagreement`. Per county and pair of "
             "owner sources: parcels each holds a current owner name key for, parcels both "
             "hold, and of those how many have the same key set, different sets sharing a key, "
             "or no key in common (definitions in the module docstring). Counts only.",
             ""]  # fmt: skip
    for st, (registered, present, rows) in states.items():
        missing = [s for s in registered if s not in present]
        lines += [f"## {st}", "",
                  f"Owner sources registered: {len(registered)}; in the lake with owner and "
                  f"party tables: {len(present)}"
                  + (" (" + ", ".join(f"`{s}`" for s in present) + ")" if present else "")
                  + "."]  # fmt: skip
        if missing:
            lines.append("Not in the lake: " + ", ".join(f"`{s}`" for s in missing) + ".")
        lines.append("")
        if not rows:
            lines += ["No county has two owner sources in the lake.", ""]
            continue
        lines += ["| County | FIPS | Source a | Source b | Parcels a | Parcels b | Both | Same | "
                  "Differ, shared key | Differ, no shared key |",
                  "|---|---|---|---|---|---|---|---|---|---|"]  # fmt: skip
        for r in rows:
            lines.append(
                f"| {names.get(r.county, '')} | {r.county} | `{r.source_a}` | `{r.source_b}` | "
                f"{r.parcels_a:,} | {r.parcels_b:,} | {r.both:,} | {r.same:,} | "
                f"{r.differ_shared:,} | {r.differ_none:,} |"
            )
        lines.append("")
    return "\n".join(lines)


def run(lake: Path, source_ids: Iterable[str], states: Iterable[str]) -> str:
    ids = list(source_ids)
    out: dict[str, tuple[list[str], list[str], list[PairCount]]] = {}
    for st in states:
        registered = owner_sources(ids, st)
        present = built(lake, registered)
        out[st.upper()] = (registered, present, count(lake, present))
    return render(out)


def main(argv: list[str] | None = None) -> int:
    from equity.adapters.registry import REGISTRY

    ap = argparse.ArgumentParser(prog="equity.owner_disagreement")
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--state", action="append", help="two-letter state (default: IN and OH)")
    args = ap.parse_args(argv)
    states = [s.upper() for s in args.state] if args.state else list(DEFAULT_STATES)
    sys.stdout.write(run(args.lake, [c.source_id for c in REGISTRY], states))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
