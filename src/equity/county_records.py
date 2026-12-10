"""Every US county: what the search index holds for deeds, mortgages and civil judgments, and
where each county's free source for them is (researched one state at a time).

    uv run python -m equity.county_records --refresh        # count the index (1-2 minutes)
    uv run python -m equity.county_records --json OUT.json  # one row per county, for the page
    uv run python -m equity.county_records --next           # next state not yet researched

Index counts are cached in data/derived/county_records_index.json. Research lives in
config/county_record_sources/<ST>.yaml: objective facts about a source (its URL, what it
offers, how it is reached), checked on a date. A source a person must log in to, pay for or
pass a captcha to reach is recorded as such and never used (docs/county-records.md).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml

from equity.config import CONFIG_DIR
from equity.geo import counties, counties_in, county_by_name

ROOT = CONFIG_DIR.parent
SOURCES_DIR = CONFIG_DIR / "county_record_sources"
CACHE = ROOT / "data" / "derived" / "county_records_index.json"
DB = ROOT / "data" / "search_index.duckdb"

KINDS = ("deeds", "mortgages", "judgments")
DOC_KIND = {
    "DEED": "deeds",
    "MORTGAGE": "mortgages",
    "DEED_OF_TRUST": "mortgages",
    "JUDGMENT_LIEN": "judgments",
    "ABSTRACT_OF_JUDGMENT": "judgments",
    "EXECUTION": "judgments",
}
# How a researched source is reached. Phase 1 = free and usable now; 2 = needs a scrape of a
# search portal, a records request or a login; 3 = paid (docs: project memory on phases).
ACCESS = {
    "free_bulk": 1,  # a download or API with every record
    "free_search": 2,  # a public search page, one name or document at a time
    "request": 2,  # a public-records request
    "login": 2,  # free but needs an account
    "paid": 3,  # subscription or per-search fee
    "none_found": 0,  # nothing online found on the checked date
}
# Places whose source id names a city, not a county.
CITY_COUNTIES: dict[tuple[str, str], tuple[str, ...]] = {
    ("IL", "chicago"): ("17031",),
    ("MI", "detroit"): ("26163",),
    ("LA", "nola"): ("22071",),
    ("NY", "nyc"): ("36005", "36047", "36061", "36081", "36085"),
}
TERRITORIES = {"PR", "AS", "GU", "MP", "VI", "UM"}


def _squash(text: str) -> str:
    return re.sub(r"[^A-Z]", "", text.upper())


def source_counties(source_id: str) -> tuple[str, ...]:
    """FIPS codes a source id covers; () for a statewide or federal source."""
    parts = source_id.split(".")
    if len(parts) < 2 or parts[0] == "us":
        return ()
    state, place = parts[0].upper(), parts[1]
    if (state, place) in CITY_COUNTIES:
        return CITY_COUNTIES[(state, place)]
    words = place.replace("_", " ")
    for name in (words, words + " city"):
        try:
            return (county_by_name(state, name).fips5,)
        except KeyError:
            pass
    try:
        pool = counties_in(state)
    except KeyError:
        return ()
    for c in pool:
        if _squash(c.name.removesuffix(" County").removesuffix(" Parish")) == _squash(place):
            return (c.fips5,)
    return ()


def count_index(db: Path = DB) -> dict[str, Any]:
    """Deeds, mortgages and judgments per source in the search index (read-only)."""
    import duckdb

    con = duckdb.connect(str(db), read_only=True)
    con.execute("SET enable_progress_bar = false")
    types = ", ".join(f"'{t}'" for t in DOC_KIND)
    instr = con.execute(
        f"SELECT source_id, doc_type, count(*), min(recorded_on)::VARCHAR, "  # noqa: S608
        f"max(recorded_on)::VARCHAR FROM instruments WHERE doc_type IN ({types}) GROUP BY ALL"
    ).fetchall()
    cases = con.execute(
        "SELECT source_id, state, count(DISTINCT judgment_ref), min(recorded_on)::VARCHAR, "
        "max(recorded_on)::VARCHAR FROM court_judgments GROUP BY ALL"
    ).fetchall()
    con.close()
    return {
        "instruments": [list(r) for r in instr],
        "court_judgments": [list(r) for r in cases],
    }


def _blank() -> dict[str, Any]:
    return {"n": 0, "sources": [], "from": None, "to": None}


def _add(cell: dict[str, Any], source: str, n: int, lo: str | None, hi: str | None) -> None:
    cell["n"] += n
    if source not in cell["sources"]:
        cell["sources"].append(source)
    if lo and (cell["from"] is None or lo < cell["from"]):
        cell["from"] = lo
    if hi and (cell["to"] is None or hi > cell["to"]):
        cell["to"] = hi


def index_coverage(raw: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """(per-county cells by FIPS, statewide cells by state) from count_index output."""
    by_county: dict[str, dict[str, Any]] = defaultdict(lambda: {k: _blank() for k in KINDS})
    by_state: dict[str, dict[str, Any]] = defaultdict(lambda: {k: _blank() for k in KINDS})
    rows = [(s, DOC_KIND[d], n, lo, hi, s.split(".")[0].upper()) for s, d, n, lo, hi in
            raw["instruments"]]  # fmt: skip
    rows += [(s, "judgments", n, lo, hi, st) for s, st, n, lo, hi in raw["court_judgments"]]
    for source, kind, n, lo, hi, state in rows:
        fips = source_counties(source)
        for f in fips:
            _add(by_county[f][kind], source, n, lo, hi)
        if not fips:
            _add(by_state[state][kind], source, n, lo, hi)
    return dict(by_county), dict(by_state)


def load_research(
    directory: Path = SOURCES_DIR, errors: list[str] | None = None
) -> dict[str, dict[str, Any]]:
    """config/county_record_sources/<ST>.yaml by state. A file that does not parse (one still
    being written) is left out and reported in `errors`."""
    out: dict[str, dict[str, Any]] = {}
    for path in sorted(directory.glob("*.yaml")):
        try:
            doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            if errors is not None:
                errors.append(f"{path.stem.upper()}: does not parse: {str(exc).splitlines()[0]}")
            continue
        out[path.stem.upper()] = doc
    return out


def validate(state: str, doc: dict[str, Any]) -> list[str]:
    """Problems with one state's research file ([] when it is well formed)."""
    errs: list[str] = []
    if doc.get("state") != state:
        errs.append(f"{state}: state field is {doc.get('state')!r}")
    if not doc.get("checked_on"):
        errs.append(f"{state}: checked_on missing")
    known = {c.fips5 for c in counties_in(state)}
    entries: list[tuple[str, dict[str, Any]]] = [
        (f"statewide.{k}", v) for k, v in (doc.get("statewide") or {}).items()
    ]
    for fips, row in (doc.get("counties") or {}).items():
        if str(fips) not in known:
            errs.append(f"{state}: {fips} is not a county of {state}")
            continue
        entries += [(f"{fips}.{k}", v) for k, v in row.items() if k in KINDS]
        extra = set(row) - set(KINDS) - {"name", "note"}
        if extra:
            errs.append(f"{state}: {fips} has unknown keys {sorted(extra)}")
    for where, src in entries:
        if not isinstance(src, dict):
            errs.append(f"{state}: {where} is not a mapping")
            continue
        if src.get("access") not in ACCESS:
            errs.append(f"{state}: {where} access {src.get('access')!r} not in {sorted(ACCESS)}")
        if src.get("access") != "none_found" and not str(src.get("url", "")).startswith("http"):
            errs.append(f"{state}: {where} has no url")
    return errs


def _source_cell(src: dict[str, Any] | None, via: str) -> dict[str, Any] | None:
    if not src:
        return None
    access = str(src.get("access"))
    return {
        "access": access,
        "phase": ACCESS.get(access),
        "url": src.get("url"),
        "name": src.get("name"),
        "note": src.get("note"),
        "via": via,
    }


def rows(raw: dict[str, Any], research: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """One row per county plus state rollups, for the page."""
    by_county, by_state = index_coverage(raw)
    out: list[dict[str, Any]] = []
    for c in counties():
        if c.state in TERRITORIES:
            continue
        doc = research.get(c.state) or {}
        mine = (doc.get("counties") or {}).get(c.fips5) or {}
        state_wide = doc.get("statewide") or {}
        cells = by_county.get(c.fips5) or {k: _blank() for k in KINDS}
        out.append({
            "fips": c.fips5,
            "state": c.state,
            "name": c.name,
            "index": cells,
            "source": {k: _source_cell(mine.get(k), "county") or
                          _source_cell(state_wide.get(k), "statewide") for k in KINDS},
            "note": mine.get("note"),
            "researched": bool(doc),
        })  # fmt: skip
    states = {
        st: {
            "index": by_state.get(st) or {k: _blank() for k in KINDS},
            "checked_on": str((research.get(st) or {}).get("checked_on") or "") or None,
            "researched": st in research,
            "note": (research.get(st) or {}).get("note"),
        }
        for st in sorted({c.state for c in counties()} - TERRITORIES)
    }
    return {"counties": out, "states": states}


def next_state(research: dict[str, dict[str, Any]]) -> str | None:
    for st in sorted({c.state for c in counties()} - TERRITORIES):
        if st not in research:
            return st
    return None


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="equity.county_records", description=__doc__)
    p.add_argument("--refresh", action="store_true", help="recount the index into the cache")
    p.add_argument("--json", metavar="OUT", help="write one row per county")
    p.add_argument("--next", action="store_true", help="print the next state to research")
    p.add_argument("--check", action="store_true", help="validate the research files")
    p.add_argument("--counties", metavar="ST", help="print one state's counties (FIPS, name)")
    p.add_argument("--db", default=str(DB))
    a = p.parse_args(argv)
    parse_errors: list[str] = []
    research = load_research(errors=parse_errors)
    if a.check:
        errs = parse_errors + [e for st, doc in research.items() for e in validate(st, doc)]
        print("\n".join(errs) or f"{len(research)} state files ok")
        return 1 if errs else 0
    if a.counties:
        for c in counties_in(a.counties):
            print(f"{c.fips5}\t{c.name}")
        return 0
    if a.next:
        st = next_state(research)
        print(st or "all states researched")
        if st:
            for c in counties_in(st):
                print(f"{c.fips5}\t{c.name}")
        return 0
    if a.refresh:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(count_index(Path(a.db))), encoding="utf-8")
    if a.json:
        if not CACHE.exists():
            print(f"no {CACHE}: run --refresh first", file=sys.stderr)
            return 2
        raw = json.loads(CACHE.read_text(encoding="utf-8"))
        Path(a.json).write_text(json.dumps(rows(raw, research), separators=(",", ":")),
                                encoding="utf-8")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
