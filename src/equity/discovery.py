"""Find new government layers and tables: ArcGIS Online, the Socrata catalog and data.gov,
searched by title for the record types in config/discovery.yaml (owner lists, deeds, mortgages,
liens, judgments, releases, tax sales, tax debts), minus what config/ already loads.

    uv run python -m equity.discovery --out data/derived/discovery    # writes <day>.json

Each candidate is {catalog, id, title, owner or domain, url, modified, term, record_type,
place, gap, confirmed}. A candidate is a lead for a person: the licence, publisher, robots.txt
and fields are checked before any config is written (as for every source). With an earlier day's
file in --out, the run also lists what is new since then.

A catalog that is down, or answers with an error or with nothing at all where it had candidates
before, does not erase that history: its earlier candidates are carried into the day's file, so
they are not listed as new when it is back. When no search worked, no file is written and the run
fails.

Ranking is by the gap a candidate fills, from the same source rows as the county coverage page
(equity.county_coverage): 3 its county has no source of that group, 2 its state has a county
without one, 1 the place is unknown, 0 the county already has one. The place is read from the
catalog's own words (title, tags, credit line, publisher), a county only with its state; an
ArcGIS layer without them is placed by the middle of its extent on the Census county map, and
dropped when that is in no US county.

The best-ranked new ArcGIS candidates are then opened (probe_top): the layer's own field names
say which record types it holds (`columns` in the config), so a layer titled 'GIS Layers' or a
'Parcel Owner' layer without an owner column is told apart. The names that came of it are in
`confirmed`; [] means read and nothing recognised; null means not read.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from equity.adapters.http import PoliteClient
from equity.config import CONFIG_DIR, _load
from equity.geo import counties, county_by_name

ARCGIS = "https://www.arcgis.com/sharing/rest/search"
SOCRATA = "https://api.us.socrata.com/api/catalog/v1"
DATA_GOV = "https://catalog.data.gov/search"
STATES = {
    "Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR", "California": "CA",
    "Colorado": "CO", "Connecticut": "CT", "Delaware": "DE", "Florida": "FL", "Georgia": "GA",
    "Hawaii": "HI", "Idaho": "ID", "Illinois": "IL", "Indiana": "IN", "Iowa": "IA",
    "Kansas": "KS", "Kentucky": "KY", "Louisiana": "LA", "Maine": "ME", "Maryland": "MD",
    "Massachusetts": "MA", "Michigan": "MI", "Minnesota": "MN", "Mississippi": "MS",
    "Missouri": "MO", "Montana": "MT", "Nebraska": "NE", "Nevada": "NV", "New Hampshire": "NH",
    "New Jersey": "NJ", "New Mexico": "NM", "New York": "NY", "North Carolina": "NC",
    "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK", "Oregon": "OR", "Pennsylvania": "PA",
    "Rhode Island": "RI", "South Carolina": "SC", "South Dakota": "SD", "Tennessee": "TN",
    "Texas": "TX", "Utah": "UT", "Vermont": "VT", "Virginia": "VA", "Washington": "WA",
    "West Virginia": "WV", "Wisconsin": "WI", "Wyoming": "WY",
}  # fmt: skip
# The Census Bureau's county map: which county a point is in.
COUNTY_MAP = (
    "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/MapServer/1/query"
)
STATE_SIZE, COUNTY_SIZE = 4.0, 1.5  # degrees: a wider extent names no state, or no county
MAX_LAYERS = 12  # of one service, when its fields are read
URL_RE = re.compile(r"https?://[^\s'\"\]]+")


def known_urls(config_dir: Path | None = None) -> set[str]:
    """Every layer/service URL and Socrata dataset id already in config/ (normalized)."""
    root = config_dir or CONFIG_DIR
    out: set[str] = set()
    for path in root.rglob("*.yaml"):
        if "private" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for url in URL_RE.findall(text):
            out.add(normalize(url))
        for ds in re.findall(r"^dataset:\s*([a-z0-9]{4}-[a-z0-9]{4})\s*$", text, re.M):
            out.add(f"socrata:{ds}")
    return out


def record_types(cfg: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """The record types to look for. A schema 1 file has one unnamed list of terms."""
    if "record_types" in cfg:
        return {str(k): dict(v) for k, v in cfg["record_types"].items()}
    return {"any": {"terms": list(cfg["terms"])}}


def normalize(url: str) -> str:
    """Service root, lower case, no scheme, no trailing layer number or query."""
    u = urllib.parse.urlsplit(url.strip().rstrip("/"))
    path = re.sub(r"/(FeatureServer|MapServer)(/\d+)?$", r"/\1", u.path, flags=re.I)
    return (u.netloc + path).lower()


def _results(content: bytes) -> list[dict[str, Any]]:
    """The `results` list of a catalog's answer. An answer without one is an error, whatever its
    HTTP status (ArcGIS sends {"error": ...} with status 200)."""
    data = json.loads(content)
    rows = data.get("results") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise ValueError(f"no results list in {str(data)[:200]}")
    return rows


def arcgis(client: PoliteClient, term: str, num: int) -> list[dict[str, Any]]:
    q = f'title:"{term}" AND (type:"Feature Service" OR type:"Map Service")'
    resp = client.get(ARCGIS, {"q": q, "f": "json", "num": str(num),
                               "sortField": "modified", "sortOrder": "desc"})  # fmt: skip
    rows = _results(resp.content)
    out = []
    for r in rows:
        day = datetime.fromtimestamp(int(r.get("modified") or 0) / 1000, tz=UTC).date()
        words = _words(r.get("title"), r.get("snippet"), r.get("tags"),
                       r.get("accessInformation"), r.get("owner"))  # fmt: skip
        if r.get("url"):
            out.append({"catalog": "arcgis", "id": r.get("id"), "title": r.get("title"),
                        "owner": r.get("owner"), "url": r.get("url"), "extent": r.get("extent"),
                        "modified": day.isoformat(), "term": term, "words": words})  # fmt: skip
    return out


def _words(*parts: Any) -> str:
    """The catalog's own words about a place, joined. 'Admin_GrantCoWA' reads 'Admin Grant Co
    WA', as a person would read it."""
    text = " | ".join(" | ".join(map(str, p)) if isinstance(p, list) else str(p or "")
                      for p in parts)  # fmt: skip
    text = re.sub(r"<[^>]*>", " ", text).replace("_", " ")
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)[:2000]


def socrata(client: PoliteClient, term: str, num: int) -> list[dict[str, Any]]:
    resp = client.get(SOCRATA, {"q": term, "limit": str(num), "only": "dataset"})
    rows = _results(resp.content)
    out = []
    for r in rows:
        res, meta = r.get("resource") or {}, r.get("metadata") or {}
        tags = (r.get("classification") or {}).get("domain_tags")
        updated = str(res.get("data_updated_at") or res.get("updatedAt") or "")[:10]
        out.append({"catalog": "socrata", "id": res.get("id"), "title": res.get("name"),
                    "owner": meta.get("domain"),
                    "url": f"https://{meta.get('domain')}/d/{res.get('id')}",
                    "modified": updated, "term": term,
                    "words": _words(res.get("name"), res.get("attribution"),
                                    meta.get("domain"), tags)})  # fmt: skip
    return out


def data_gov(client: PoliteClient, term: str, num: int) -> list[dict[str, Any]]:
    """data.gov's catalog: what federal, state and local portals (CKAN, ArcGIS Hub, Socrata)
    are harvested into. A dataset that is itself an ArcGIS service carries the service's URL, so
    it is the same candidate as in ArcGIS Online."""
    resp = client.get(DATA_GOV, {"q": f'"{term}"', "per_page": str(num)})
    out = []
    for r in _results(resp.content):
        d = r.get("dcat") or {}
        links = [str(x.get("accessURL") or x.get("downloadURL") or "")
                 for x in d.get("distribution") or [] if isinstance(x, dict)]  # fmt: skip
        service = next((u for u in links if re.search(r"/(Feature|Map)Server\b", u)), "")
        url = service or str(d.get("landingPage") or next((u for u in links if u), ""))
        publisher = d.get("publisher") or {}
        name = str(publisher.get("name") if isinstance(publisher, dict) else publisher)
        if url:
            out.append({"catalog": "data.gov", "id": d.get("identifier"),
                        "title": d.get("title"), "owner": name, "url": url,
                        "modified": str(d.get("modified") or "")[:10], "term": term,
                        "words": _words(d.get("title"), d.get("keyword"), name)})  # fmt: skip
    return out


def place(words: str) -> tuple[str, str]:
    """(state, 5-digit county FIPS or '') named in the catalog's words, or ('', ''). A state is
    its full name, or its postal code in capitals after a comma, 'Co' or 'County', or alone
    between bars; two states named leave the place unknown."""
    found = {code for name, code in STATES.items() if re.search(rf"\b{name}\b", words)}
    if "WV" in found and not re.search(r"(?<!West )\bVirginia\b", words):
        found.discard("VA")
    codes = "|".join(STATES.values())
    if not found:
        found = set(re.findall(rf"(?:,\s*|\bCo(?:unty|\.)?\s+|\|\s*)({codes})\b(?!')", words))
    if len(found) != 1:
        return "", ""
    state = found.pop()
    hits = set()
    for m in re.finditer(r"((?:[A-Z][\w.']*\s+){1,3})(?:County|Parish|Borough|Co)\b", words):
        names = m.group(1).split()
        for k in range(len(names)):
            try:
                hits.add(county_by_name(state, " ".join(names[k:])).fips5)
                break
            except KeyError:
                continue
    return state, hits.pop() if len(hits) == 1 else ""


def state_of(fips: str) -> str:
    return next((c.state for c in counties() if c.fips5 == fips), "")


def center(extent: Any) -> tuple[float, float, float] | None:
    """(longitude, latitude, size in degrees) of a catalog extent [[west, south], [east, north]];
    None when there is none or it is not in degrees."""
    try:
        (west, south), (east, north) = ((float(x), float(y)) for x, y in extent)
    except (TypeError, ValueError):
        return None
    if not (-180 <= west <= east <= 180 and -90 <= south <= north <= 90) or west == east:
        return None
    size = max(east - west, north - south)
    return round((west + east) / 2, 2), round((south + north) / 2, 2), size


def locate(client: PoliteClient, lon: float, lat: float) -> tuple[str, str]:
    """(state, 5-digit county FIPS) of a point, from the Census county map; ('', '') when it is
    in no US county."""
    resp = client.get(COUNTY_MAP, {
        "geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects", "outFields": "GEOID",
        "returnGeometry": "false", "f": "json"})  # fmt: skip
    data = json.loads(resp.content)
    if "features" not in data:
        raise ValueError(f"county map: {data.get('error')}")
    for f in data["features"]:
        geoid = str(f["attributes"]["GEOID"])
        state = {c.state_fips: c.state for c in counties()}.get(geoid[:2], "")
        return state, geoid if any(c.fips5 == geoid for c in counties()) else ""
    return "", ""


def filled(infos: Iterable[Any]) -> tuple[set[tuple[str, str]], dict[str, set[str]]]:
    """From the county coverage rows: the (group, place) pairs that have a source, and per
    group the states where every county has one."""
    have = {(i.group, i.fips) for i in infos if i.scope in ("county", "state")}
    by_state: dict[str, list[str]] = {}
    for c in counties():
        by_state.setdefault(c.state, []).append(c.fips5)
    full: dict[str, set[str]] = {}
    for group in {g for g, _ in have}:
        full[group] = {
            st for st, fips in by_state.items()
            if (group, fips[0][:2]) in have or all((group, f) in have for f in fips)
        }  # fmt: skip
    return have, full


def gap(group: str, state: str, fips: str, have: set[tuple[str, str]],
        full: Mapping[str, set[str]]) -> int:  # fmt: skip
    """3 the county lacks the group, 2 the state has a county that does, 1 place unknown, 0 has
    it. A state-wide source counts for all its counties."""
    if not state:
        return 1
    if state in full.get(group, set()):
        return 0
    if fips:
        return 0 if (group, fips) in have else 3
    return 2


def types_of(fields: Iterable[str], types: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """The record types whose every column pattern matches one of the field names."""
    names = [f.upper() for f in fields]
    return [t for t, spec in types.items() if spec.get("columns") and all(
        any(re.search(p, n) for n in names) for p in spec["columns"].values())]  # fmt: skip


def probe(client: PoliteClient, url: str, types: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """The record types a service's layers and tables hold, by their field names. A service that
    asks for a token, or does not answer as one, holds none."""
    base = re.sub(r"/\d+/?$", "", url.rstrip("/"))
    root = json.loads(client.get(base, {"f": "json"}).content)
    found: list[str] = []
    for layer in [*(root.get("layers") or []), *(root.get("tables") or [])][:MAX_LAYERS]:
        d = json.loads(client.get(f"{base}/{layer['id']}", {"f": "json"}).content)
        found += types_of((str(f["name"]) for f in d.get("fields") or []), types)
    return sorted(set(found))


def candidates(found: Iterable[dict[str, Any]], known: set[str], today: datetime,
               max_age_days: int, exclude: Iterable[str]) -> list[dict[str, Any]]:  # fmt: skip
    cutoff = (today - timedelta(days=max_age_days)).date().isoformat()
    bad = [w.lower() for w in exclude]
    seen: dict[str, dict[str, Any]] = {}
    for c in found:
        title = str(c.get("title") or "").lower().replace("_", " ")
        key = f"socrata:{c['id']}" if c["catalog"] == "socrata" else normalize(str(c["url"]))
        if key in known or str(c.get("modified") or "") < cutoff:
            continue
        # Catalog search matches descriptions too: keep only titles that carry the term.
        if not re.search(rf"\b{re.escape(str(c['term']).lower())}", title):
            continue
        if any(re.search(rf"\b{re.escape(w)}\b", title) for w in bad):
            continue
        seen.setdefault(key, {**c, "key": key})
    return sorted(seen.values(), key=lambda c: (str(c["modified"]), str(c["key"])), reverse=True)


def coverage_rows() -> list[Any]:
    """The county coverage page's rows, from config alone."""
    from equity import county_coverage as cc
    from equity import refresh
    from equity.matching.resolve import debt_kinds

    rows = cc.registry_rows()
    ids = [str(r["source_id"]) for r in rows]
    return cc.build(rows, debt_kinds(), cc.recorder_ids(ids), refresh.rules(),
                    refresh.publisher_updates())  # fmt: skip


CATALOGS = {"arcgis": arcgis, "socrata": socrata, "data.gov": data_gov}


def carried(before: Mapping[str, dict[str, Any]], cands: Iterable[dict[str, Any]],
            lost: set[tuple[str, str]], known: set[str],
            cutoff: str) -> list[dict[str, Any]]:  # fmt: skip
    """The earlier candidates a failed (catalog, term) search would have found again, still
    recent and not configured since."""
    now = {c["key"] for c in cands}
    return [c for k, c in before.items() if k not in now and k not in known
            and (str(c.get("catalog")), str(c.get("term"))) in lost
            and str(c.get("modified") or "") >= cutoff]  # fmt: skip


def run(
    out: Path,
    client: PoliteClient | None = None,
    today: datetime | None = None,
    config_dir: Path | None = None,
    coverage: Iterable[Any] | None = None,
) -> dict[str, Any]:
    cfg = _load("discovery.yaml", config_dir)
    client = client or PoliteClient(min_interval_s=1.0)
    now = today or datetime.now(UTC)
    types = record_types(cfg)
    found: list[dict[str, Any]] = []
    failed: list[str] = []
    lost: set[tuple[str, str]] = set()  # (catalog, term) searches that did not work
    answers: Counter[str] = Counter()
    searched = {(name, str(t)) for name in CATALOGS for s in types.values() for t in s["terms"]}
    for kind, spec in types.items():
        for term in spec["terms"]:
            for name, search in CATALOGS.items():
                try:
                    rows = search(client, str(term), int(cfg["per_term"]))
                except Exception as e:  # one catalog down must not lose the others' results
                    failed.append(f"{name} {term!r}: {type(e).__name__}")
                    lost.add((name, str(term)))
                    continue
                answers[name] += len(rows)
                found += [{**c, "record_type": kind} for c in rows]
    if searched and lost >= searched:
        raise RuntimeError(f"no catalog could be searched: {'; '.join(failed[:3])}")
    known = known_urls(config_dir)
    cands = candidates(found, known, now, int(cfg["max_age_days"]),
                       [*(cfg.get("exclude_title_words") or []),
                        *(cfg.get("exclude_title_phrases") or [])])  # fmt: skip
    out.mkdir(parents=True, exist_ok=True)
    day = now.date().isoformat()
    earlier = sorted(p for p in out.glob("????-??-??.json") if p.stem < day)
    before: dict[str, dict[str, Any]] = {}
    if earlier:
        before = {c["key"]: c for c in json.loads(earlier[-1].read_text())["candidates"]}
    for name in CATALOGS:  # not one row for any term, from a catalog that had candidates
        if not answers[name] and any(c.get("catalog") == name for c in before.values()):
            if not any(n == name for n, _ in lost):
                failed.append(f"{name}: no rows for any term")
            lost |= {s for s in searched if s[0] == name}
    have, full = filled(coverage_rows() if coverage is None else coverage)
    points: dict[tuple[float, float], tuple[str, str]] = {}
    abroad: set[str] = set()
    for c in cands:
        state, fips = place(str(c.pop("words", "")))
        at = center(c.pop("extent", None))
        old = before.get(c["key"], {}).get("place")
        if old and not fips:  # placed by an earlier run
            state, fips = (old, "") if old.isalpha() else (state_of(old), old)
        elif at and at[2] <= STATE_SIZE and not fips:
            try:
                hit = points.setdefault(at[:2], ("?", ""))
                if hit == ("?", ""):
                    hit = points[at[:2]] = locate(client, at[0], at[1])
            except Exception:  # the map is down: the words' place stands
                hit = (state, "")
            if hit == ("", ""):
                abroad.add(c["key"])
            elif not state or state == hit[0]:  # the words' state wins over a stray extent
                state, fips = hit[0], hit[1] if at[2] <= COUNTY_SIZE else ""
        c["place"] = fips or state
        c["gap"] = gap(str(types[c["record_type"]].get("group") or ""), state, fips, have, full)
        c["confirmed"] = before.get(c["key"], {}).get("confirmed")
    cands = [c for c in cands if c["key"] not in abroad]
    cands.sort(key=lambda c: -int(c["gap"]))  # stable: newest first within a rank
    new = [c for c in cands if c["key"] not in before]
    services = [c for c in new if re.search(r"/(Feature|Map)Server\b", str(c["url"]))]
    for c in services[: int(cfg.get("probe_top") or 0)]:
        try:
            c["confirmed"] = probe(client, str(c["url"]), types)
        except Exception:  # a refusal (robots.txt, 403) or a dead host: left as not read
            c["confirmed"] = None
    cutoff = (now - timedelta(days=int(cfg["max_age_days"]))).date().isoformat()
    kept = [*cands, *carried(before, cands, lost, known, cutoff)]
    (out / f"{day}.json").write_text(json.dumps({"day": day, "candidates": kept}, indent=1))
    return {"day": day, "candidates": len(cands), "new": new, "failed": failed,
            "abroad": len(abroad),
            "compared_with": earlier[-1].stem if earlier else None}  # fmt: skip


GAPS = {3: "county has none", 2: "state has gaps", 1: "place unknown", 0: "county has one"}


def markdown(result: dict[str, Any], limit: int = 200) -> str:
    """The issue text: counts by record type, then the best-ranked new candidates (GitHub cuts
    an issue at 65,536 characters)."""
    new = result["new"]
    kinds = Counter(str(c["record_type"]) for c in new)
    lines = [f"New candidate layers since {result['compared_with'] or 'the first run'} "
             f"({len(new)} of {result['candidates']}):", "",
             ", ".join(f"{k} {n}" for k, n in kinds.most_common()) or "none", "",
             "| Fills | Place | Record type | Columns say | Modified | Catalog | Title | "
             "Publisher |",
             "|---|---|---|---|---|---|---|---|"]  # fmt: skip
    for c in new[:limit]:
        title, owner = (str(c[k]).replace("|", "/") for k in ("title", "owner"))
        says = "not read" if c["confirmed"] is None else ", ".join(c["confirmed"]) or "nothing"
        cells = [GAPS[c["gap"]], c["place"], c["record_type"], says, c["modified"], c["catalog"],
                 f"[{title}]({c['url']})", owner]  # fmt: skip
        lines.append(f"| {' | '.join(map(str, cells))} |")
    if len(new) > limit:
        lines.append(f"\n{len(new) - limit} more in the run's {result['day']}.json.")
    if result.get("abroad"):
        lines.append(f"\n{result['abroad']} left out: their maps are outside the US.")
    lines += [f"\nNot searched: {f}" for f in result.get("failed") or []]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.discovery")
    ap.add_argument("--out", type=Path, default=Path("data") / "derived" / "discovery")
    args = ap.parse_args(argv)
    sys.stdout.write(markdown(run(args.out)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
