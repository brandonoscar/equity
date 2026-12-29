"""Recorded mortgages tied to the one property their printed lot can mean: instrument_parcel rows
(method legal_desc_rule) written beside the recorder source's own tables, every one labeled
'linked by rule'. Exact comparisons, no AI.

    uv run python -m equity.deed_links run --source fl.hernando.or    # deeds teach the names
    uv run python -m equity.lot_links report                          # counts only
    uv run python -m equity.lot_links run --source fl.hernando.or     # writes the links

Rule lot_link.one_property, version 1, for the counties config/parcel_lots.yaml marks `tie`:
  * A mortgage is a current MORTGAGE or DEED_OF_TRUST of the county's recorder source that no
    other link file or build gives a parcel.
  * Its legal description is read as equity.legal_lots reads it, with subdivision names learned
    from the county's own deeds tied by book and page. Every part must be read in full, and
    exactly one parcel of the whole roll can be left.
  * Every part prints a known subdivision and a lot, with at most MAX_LOTS lots in all; the
    parcel's own number holds one of those lots; and it holds the block when one is printed. A
    property left only because its number is unreadable, or by its section, is not a tie.

The parcel is worked out, never printed on the record: evidence.label says so, with the words the
rule read. No link says nothing about a mortgage. A parcel missing from the roll (a new plat)
can leave a wrong one alone, which is why a county is marked only after it is measured
(docs/mortgage_search.md "Hernando: tied by lot").

Output: data/lake/<recorder source>/instrument_parcel/lot_links.parquet (rewritten each run; no
rows, no file). Its own rows are never read back in, and never teach a name.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import duckdb

from equity import deed_links
from equity.court_land import _files
from equity.deed_links import LAKE, PROVENANCE, TABLE, _absent, _current, write_rows
from equity.legal_lots import County, Layout, layouts, parse, parts
from equity.mortgage_search import MORTGAGES

FILE = "lot_links.parquet"
LABEL = "linked by rule"
METHOD = "legal_desc_rule"
RULE = "lot_link.one_property@1"
MAX_LOTS = 4


def tie(county: County, legal: str | None) -> tuple[str, dict[str, Any]] | None:
    """The one parcel a legal can mean, and what was read, or None (module docstring)."""
    places, read = county.places(legal)
    if not read or len(places) != 1:
        return None
    ((parcel, _),) = places.items()
    every = [parse(p) for p in parts(legal)]
    lots = sorted({n for g in every if g for n in g.lots})
    if not all(g and g.lots for g in every) or len(lots) > MAX_LOTS:
        return None
    blocks = sorted({int(g.block) for g in every if g and g.block.isdigit()})
    lay = county.layout
    if not lay.numbers(parcel, lay.lot) & set(lots):
        return None
    if blocks and not lay.numbers(parcel, lay.block) & set(blocks):
        return None
    return parcel, {"subdivisions": sorted({g.name for g in every if g}), "blocks": blocks,
                    "lots": lots}  # fmt: skip


def _roll(con: duckdb.DuckDBPyConnection, lake: Path, source: str, fips: str) -> list[str]:
    files = _files(lake, "parcel", [source])
    if not files:
        raise RuntimeError(f"{source}: no parcel parts in {lake}; pull them first")
    got = con.execute(f"SELECT DISTINCT parcel_uid FROM {_current(con, files)} "  # noqa: S608
                      "WHERE left(parcel_uid, 5) = ? ORDER BY 1", [fips]).fetchall()  # fmt: skip
    if not got:
        raise RuntimeError(f"{source}: no parcel of county {fips} in {lake}; pull its parts")
    return [str(p) for (p,) in got]


def links(lake: Path, lay: Layout) -> tuple[list[dict[str, Any]], int]:
    """(the instrument_parcel rows of one county, how many of its mortgages have no parcel).
    Raises when a stored part is not here, as equity.deed_links does."""
    src = lay.source_id
    docs = _files(lake, "instrument", [src])
    if not docs:
        raise RuntimeError(f"{src}: no instrument parts in {lake}")
    for table in ("instrument", TABLE):
        if absent := _absent(lake / src, table):
            raise RuntimeError(f"{src}: the {table} rows of {len(absent)} finished parts are not "
                               f"in {lake} ({absent[0]} first); pull them")  # fmt: skip
    # A mortgage's own link by another rule is kept, but only parcels a record or a roll prints
    # teach a name.
    known = [f for f in _files(lake, TABLE, [src]) if Path(f).name != FILE]
    teach = [f for f in known if Path(f).name != "mortgage_links.parquet"]
    if not teach:
        raise RuntimeError(f"{src}: no document here is tied to a parcel; run equity.deed_links")
    with duckdb.connect() as con:
        roll = _roll(con, lake, deed_links.load()[src].parcels, lay.fips)
        con.execute(f"""CREATE TEMP TABLE ll_docs AS
            SELECT instrument_uid, doc_type, legal_desc_raw, {", ".join(PROVENANCE)}
            FROM {_current(con, docs)} WHERE jurisdiction = '{lay.fips}'
            QUALIFY row_number() OVER (PARTITION BY instrument_uid ORDER BY retrieved_at DESC) = 1
            """)  # noqa: S608
        tied = con.execute(f"""
            SELECT any_value(d.legal_desc_raw), list(DISTINCT x.parcel_uid ORDER BY x.parcel_uid)
            FROM ll_docs d JOIN {_current(con, teach)} x USING (instrument_uid)
            WHERE left(x.parcel_uid, 5) = '{lay.fips}' AND d.legal_desc_raw IS NOT NULL
            GROUP BY d.instrument_uid ORDER BY d.instrument_uid""").fetchall()  # noqa: S608
        loose = con.execute(f"""
            SELECT instrument_uid, legal_desc_raw, {", ".join(PROVENANCE)} FROM ll_docs
            WHERE doc_type IN {MORTGAGES} AND instrument_uid NOT IN
                  (SELECT instrument_uid FROM {_current(con, known)})
            ORDER BY instrument_uid""").fetchall()  # noqa: S608
    county = County.learn(lay, roll, tied)
    rows = []
    for uid, legal, *own in loose:
        if got := tie(county, legal):
            rows.append({"instrument_uid": uid, "parcel_uid": got[0], "method": METHOD,
                         "evidence": {"label": LABEL, "rule": RULE, **got[1]},
                         **dict(zip(PROVENANCE, own, strict=True))})  # fmt: skip
    return rows, len(loose)


def run(lake: Path = LAKE, only: list[str] | None = None, log: Any = print, save: bool = True,
        config_dir: Path | None = None) -> dict[str, int]:  # fmt: skip
    marked = {x.source_id: x for x in layouts(config_dir) if x.tie}
    out: dict[str, int] = {}
    for source_id in sorted(only or marked):
        if source_id not in marked:
            raise SystemExit(f"{source_id}: not marked `tie` in config/parcel_lots.yaml")
        rows, loose = links(lake, marked[source_id])
        if save:
            write_rows(rows, lake / source_id, FILE)
        out[source_id] = len(rows)
        log(f"{source_id}: {len(rows):,} of {loose:,} mortgages with no parcel tied to "
            f"{len({r['parcel_uid'] for r in rows}):,} parcels ({LABEL})")  # fmt: skip
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="equity.lot_links")
    ap.add_argument("command", choices=("run", "report"),
                    help="run writes the links; report only prints the counts")  # fmt: skip
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument(
        "--source",
        action="append",
        default=None,
        help="a source config/parcel_lots.yaml marks `tie` (repeatable)",
    )
    args = ap.parse_args(argv)
    run(args.lake, args.source, save=args.command == "run")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
