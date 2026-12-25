"""Parcel context: what loaded listings and parcel points say around one parcel (rule version 1).

Context only. Nothing here ranks a parcel, weighs it or labels it ("rental", "busy",
"risky"): a search chooses its own thresholds. Definitions: docs/definitions.md, "Parcel
context". Settings and the written list of which sources are which kind of listing:
config/parcel_context.yaml.

Listings (`listing_kinds`: rental_registry, short_term_rental, building_permit) are OTHER
instruments of the listed sources. A listing is on a parcel when

  parcel_link    the source ties it to the parcel (instrument_parcels: the source's own
                 parcel id), or
  situs_address  the source names no parcel, and its CITED PROPERTY party (the listed
                 property's address as the source prints it) has the street key and ZIP of
                 one of the parcel's situs addresses (stored table listing_sites, by store()).

Per parcel and kind: the number of listings, the sources searched (listed sources loaded in
the index whose config county is the parcel's county), the first and last date as printed
(the config's date_field; `fetch_day` when the source prints no date and the list is dated
the day it was fetched), listings per year of that date, and the sum and count of printed
job values (instrument consideration: what the config maps as the valuation, estimated cost
or job value; listings printing none are not counted). Each listing names its parties as
printed; `owner_name_key` marks a party whose name key (two or more words, no name flag) is
an owner of record's name key on the same parcel: a same-name lead, never identity.

`same_name_listings` lists the listings (any parcel, any listed source) naming a party with a
given name key: for a debtor's --show, a lead to read, never a match.

Nearest parcels (`nearest`): from the parcel points the index keeps (parcel_points, loaded
from parcel_geometry), for each point of the subject parcel the k other parcels whose nearest
point is closest by great-circle distance (equity.well_distance.haversine_m, sphere of radius
6,371,008.8 m), ties to the lower parcel_uid, searched out to max_m meters by growing a
latitude/longitude box (a box padded 1% so no point within the radius is missed; no search
across the antimeridian). Coordinates are compared as stored, with no datum shift. Owners are
the neighbours' owners of record as printed.

Not computed: adjacency (no parcel config keeps polygons, `keep_polygon`, and the index keeps
none) and a landlocked check (needs parcel polygons and a road layer; no road layer is
loaded). The output says so instead of guessing from points.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity.config import CONFIG_DIR
from equity.well_distance import EARTH_RADIUS_M, haversine_m

RULE_VERSION = "1"
CONFIG = CONFIG_DIR / "parcel_context.yaml"
KINDS = ("rental_registry", "short_term_rental", "building_permit")
SITE_PARTY = "CITED PROPERTY"  # the listed property as a party (config/liens: const name)
_M_PER_DEG = EARTH_RADIUS_M * math.pi / 180
_SOURCE_ID = re.compile(r"[a-z0-9_]+(\.[a-z0-9_]+)+")
ADJACENCY_NOTE = ("not computed: adjacency needs parcel polygons; no parcel source keeps them "
                  "(keep_polygon) and the index stores none")  # fmt: skip
LANDLOCKED_NOTE = ("not computed: needs parcel polygons and a road layer; neither is loaded "
                   "(no parcel polygons are kept and no road source exists)")  # fmt: skip


@dataclass(frozen=True)
class Settings:
    kinds: Mapping[str, str]  # source_id -> listing kind
    max_listed: int
    k: int
    max_m: float
    rental_name_lists: tuple[str, ...] = ()

    def sources(self, kind: str | None = None) -> list[str]:
        return sorted(s for s, k in self.kinds.items() if kind is None or k == kind)


def load(path: Path = CONFIG) -> Settings:
    """Read and check config/parcel_context.yaml."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    kinds: dict[str, str] = {}
    for kind, sources in (data.get("listing_kinds") or {}).items():
        if kind not in KINDS:
            raise ValueError(f"{path.name}: unknown listing kind {kind!r}")
        for sid in sources or []:
            if not isinstance(sid, str) or not _SOURCE_ID.fullmatch(sid):
                raise ValueError(f"{path.name}: bad source_id {sid!r}")
            if sid in kinds:
                raise ValueError(f"{path.name}: {sid} listed twice")
            kinds[sid] = kind
    near = data.get("nearest") or {}
    k, max_m, listed = int(near.get("k", 5)), float(near.get("max_m", 2000)), \
        int(data.get("max_listed", 50))  # fmt: skip
    if k < 1 or not max_m > 0 or listed < 1:
        raise ValueError(f"{path.name}: nearest.k, nearest.max_m and max_listed must be positive")
    lists = tuple(data.get("rental_name_lists") or ())
    for sid in lists:
        if not isinstance(sid, str) or not _SOURCE_ID.fullmatch(sid):
            raise ValueError(f"{path.name}: bad rental_name_lists source_id {sid!r}")
    return Settings(kinds, listed, k, max_m, lists)


@lru_cache(maxsize=1)
def settings() -> Settings:
    return load()


@lru_cache(maxsize=512)
def source_config(source_id: str) -> dict[str, Any]:
    """What a listed source's config says about its dates and county (config/liens/)."""
    path = CONFIG_DIR / "liens" / f"{source_id}.yaml"
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    field = data.get("date_field")
    return {"date_field": field if isinstance(field, str) else None,
            "fetch_day": bool(field and field == data.get("listed_on")),
            "county_fips": str(data["county_fips"]) if data.get("county_fips") else None,
            }  # fmt: skip


def _q(values: Iterable[str]) -> str:
    vals = sorted({v for v in values if v is not None})
    return "(" + ", ".join("'" + v.replace("'", "''") + "'" for v in vals) + ")" if vals \
        else "(NULL)"  # fmt: skip


def _rows(con: duckdb.DuckDBPyConnection, sql: str,
          params: Sequence[Any] = ()) -> list[dict[str, Any]]:  # fmt: skip
    cur = con.execute(sql, list(params))
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def _has(con: duckdb.DuckDBPyConnection, table: str) -> bool:
    row = con.execute("SELECT count(*) FROM duckdb_tables() WHERE table_name = ?", [table])
    return bool(row.fetchone()[0])  # type: ignore[index]


# --- index side: what build and compact store ---------------------------------------------------


def numbered_source(source_id: str) -> bool:
    """Whether the listing_numbers supplement keeps this source's instrument numbers."""
    return source_id in settings().kinds


def store(con: duckdb.DuckDBPyConnection, log: Callable[[str], None] = lambda _m: None) -> int:
    """(Re)build listing_sites (compact and pull): for each listing of a listed source, the
    street key and ZIP of its CITED PROPERTY party, sorted by street key. Small (the listed
    sources' property parties only)."""
    sources = settings().sources()
    con.execute(f"""
        CREATE OR REPLACE TABLE listing_sites AS
        SELECT DISTINCT ip.source_id, ip.instrument_uid, a.street_key, a.zip5
        FROM names n
        JOIN instrument_parties ip ON ip.source_id = n.source_id AND ip.party_id = n.party_id
        JOIN addresses a ON a.address_id = n.address_id
        WHERE n.name_key = 'CITED PROPERTY' AND n.raw_name = '{SITE_PARTY}'
          AND n.source_id IN {_q(sources)}
          AND a.street_key IS NOT NULL AND a.zip5 IS NOT NULL
        ORDER BY a.street_key, a.zip5, ip.source_id, ip.instrument_uid
    """)  # noqa: S608  # fmt: skip
    row = con.execute("SELECT count(*) FROM listing_sites").fetchone()
    n = int(row[0]) if row else 0
    log(f"listing_sites {n:,}")
    return n


# --- listings on a parcel -----------------------------------------------------------------------


def situs_keys(con: duckdb.DuckDBPyConnection,
               uids: Iterable[str]) -> dict[str, set[tuple[str, str]]]:  # fmt: skip
    """(street_key, zip5) of each parcel's situs addresses, by literal keys (sorted tables)."""
    want = set(uids)
    if not want:
        return {}
    sql = (
        "SELECT parcel_uid, situs_address_id FROM parcels "  # noqa: S608
        f"WHERE parcel_uid IN {_q(want)} AND situs_address_id IS NOT NULL"
    )
    rows = _rows(con, sql)
    ids = {r["situs_address_id"] for r in rows}
    sql = f"SELECT address_id, street_key, zip5 FROM addresses WHERE address_id IN {_q(ids)}"  # noqa: S608
    addr = {r["address_id"]: (r["street_key"], r["zip5"]) for r in _rows(con, sql)
            if r["street_key"] and r["zip5"]} if ids else {}  # fmt: skip
    out: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for r in rows:
        if r["situs_address_id"] in addr:
            out[r["parcel_uid"]].add(addr[r["situs_address_id"]])
    return dict(out)


def listing_links(con: duckdb.DuckDBPyConnection, uids: Iterable[str],
                  situs: Mapping[str, set[tuple[str, str]]] | None = None
                  ) -> list[dict[str, Any]]:  # fmt: skip
    """(parcel_uid, source_id, instrument_uid, basis) of every listing on the parcels."""
    want = set(uids)
    sources = settings().sources()
    if not want or not sources:
        return []
    links = _rows(con, f"""
        SELECT DISTINCT parcel_uid, source_id, instrument_uid, 'parcel_link' AS basis
        FROM instrument_parcels
        WHERE parcel_uid IN {_q(want)} AND source_id IN {_q(sources)}""")  # noqa: S608  # fmt: skip
    keys = {k for u in want for k in (situs or {}).get(u, ())}
    if keys and _has(con, "listing_sites"):
        streets = {s for s, _z in keys}
        sql = (
            "SELECT source_id, instrument_uid, street_key, zip5 FROM listing_sites "  # noqa: S608
            f"WHERE street_key IN {_q(streets)}"
        )
        for r in _rows(con, sql):
            for u in sorted(want):
                if (r["street_key"], r["zip5"]) in (situs or {}).get(u, set()):
                    links.append({"parcel_uid": u, "source_id": r["source_id"],
                                  "instrument_uid": r["instrument_uid"],
                                  "basis": "situs_address"})  # fmt: skip
    seen: set[tuple[str, str, str]] = set()
    out = []
    for x in sorted(links, key=lambda x: (x["basis"] != "parcel_link", x["parcel_uid"],
                                          x["source_id"], x["instrument_uid"])):  # fmt: skip
        key = (x["parcel_uid"], x["source_id"], x["instrument_uid"])
        if key not in seen:  # a listing tied both ways counts once, as parcel_link
            seen.add(key)
            out.append(x)
    return out


def listing_numbers(con: duckdb.DuckDBPyConnection,
                    iids: Iterable[str]) -> dict[tuple[str, str], str]:  # fmt: skip
    """The instrument number each listing prints (registration, licence or permit number)."""
    want = set(iids)
    if not want or not _has(con, "listing_numbers"):
        return {}
    sql = (
        "SELECT source_id, instrument_uid, instrument_number FROM listing_numbers "  # noqa: S608
        f"WHERE instrument_uid IN {_q(want)}"
    )
    return {(r["source_id"], r["instrument_uid"]): r["instrument_number"]
            for r in _rows(con, sql)}  # fmt: skip


def _key_ok(key: Any, flag: Any) -> bool:
    return bool(key) and len(str(key).split()) >= 2 and flag is None


def summarize(
    uids: Iterable[str],
    links: Sequence[Mapping[str, Any]],
    inst: Mapping[tuple[str, str], Mapping[str, Any]],
    numbers: Mapping[tuple[str, str], str],
    facts: Mapping[tuple[str, str], Mapping[str, Any]],
    parties: Mapping[tuple[str, str], Sequence[Mapping[str, Any]]],
    owner_keys: Mapping[str, set[str]],
    loaded: Iterable[str],
) -> dict[str, dict[str, Any]]:
    """Per parcel, the listings by kind (pure: the definitions in the module docstring).

    inst: (source_id, instrument_uid) -> {doc_type_raw, recorded_on, consideration};
    parties: same key -> [{source_id, party_id, raw_name, role, name_key, name_flag}];
    owner_keys: parcel_uid -> its owners' usable name keys; loaded: listed sources in the
    index (for the sources searched in the parcel's county)."""
    cfg = settings()
    have = sorted(s for s in set(loaded) if s in cfg.kinds)
    out: dict[str, dict[str, Any]] = {}
    for uid in sorted(set(uids)):
        county = uid[:5]
        by_kind: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for x in links:
            if x["parcel_uid"] != uid:
                continue
            key = (x["source_id"], x["instrument_uid"])
            d = inst.get(key)
            kind = cfg.kinds.get(x["source_id"])
            if d is None or kind is None:
                continue
            sc = source_config(x["source_id"])
            mine = owner_keys.get(uid, set())
            names = [{"ref": f"{p['source_id']}:{p['party_id']}", "raw_name": p["raw_name"],
                      "role": p["role"],
                      "owner_name_key": _key_ok(p.get("name_key"), p.get("name_flag"))
                      and p.get("name_key") in mine}
                     for p in parties.get(key, []) if p.get("raw_name") != SITE_PARTY]  # fmt: skip
            names.sort(key=lambda p: (str(p["role"]), str(p["raw_name"]), p["ref"]))
            value = d.get("consideration")
            by_kind[kind].append({
                "ref": f"{x['source_id']}:{x['instrument_uid']}", "source_id": x["source_id"],
                "instrument_number": numbers.get(key), "doc_type_raw": d.get("doc_type_raw"),
                "dated_on": d.get("recorded_on"), "date_field": sc.get("date_field"),
                "fetch_day": sc.get("fetch_day", False),
                "job_value": float(value) if value is not None else None,
                "basis": x["basis"], "facts": dict(facts.get(key, {})), "parties": names,
            })  # fmt: skip
        kinds: dict[str, Any] = {}
        for kind in KINDS:
            rows = sorted(by_kind.get(kind, []), key=lambda r: (
                r["dated_on"] is None, -(r["dated_on"].toordinal()) if r["dated_on"] else 0,
                r["ref"]))  # fmt: skip
            searched = [s for s in have if cfg.kinds[s] == kind
                        and source_config(s).get("county_fips") == county]  # fmt: skip
            if not rows and not searched:
                continue
            dates = [r["dated_on"] for r in rows if r["dated_on"] is not None]
            years: dict[str, int] = defaultdict(int)
            for d in dates:
                years[str(d.year)] += 1
            values = [r["job_value"] for r in rows if r["job_value"] is not None]
            kinds[kind] = {
                "listings": len(rows),
                "sources_searched": searched,
                "sources_found": sorted({r["source_id"] for r in rows}),
                "first_dated_on": min(dates) if dates else None,
                "last_dated_on": max(dates) if dates else None,
                "by_year": dict(sorted(years.items())),
                "job_value_total": round(sum(values), 2) if values else None,
                "job_value_listings": len(values),
                "owner_name_key_listings": sum(
                    1 for r in rows if any(p["owner_name_key"] for p in r["parties"])),
                "rows": rows[: cfg.max_listed],
                "rows_left_out": max(0, len(rows) - cfg.max_listed),
            }  # fmt: skip
        out[uid] = kinds
    return out


def loaded_sources(con: duckdb.DuckDBPyConnection) -> list[str]:
    """Listed sources that are in the index."""
    sql = f"SELECT source_id FROM sources WHERE source_id IN {_q(settings().sources())}"  # noqa: S608
    return sorted(str(r[0]) for r in con.execute(sql).fetchall())


def rental_name_list_matches(con: duckdb.DuckDBPyConnection, key: str, state: str,
                             address_ids: set[str]) -> list[dict[str, Any]]:  # fmt: skip
    """Names in the rental registration name lists (rental_name_lists) of the state with this
    name key (two or more words), each with same_address: its address_id is one of
    address_ids (the owner's mailing and the parcel's situs). An objective name match, never
    identity, and never a parcel: the lists name owners, not which parcel is let."""
    from equity.search_index import not_restricted

    lists = settings().rental_name_lists
    if not key or len(key.split()) < 2 or not lists:
        return []
    rows = _rows(con, f"""
        SELECT n.source_id || ':' || n.party_id AS ref, n.source_id, n.raw_name, n.address_id
        FROM names n JOIN sources s USING (source_id)
        WHERE n.name_key = ? AND n.name_flag IS NULL AND s.state = ?
          AND n.source_id IN {_q(lists)} {not_restricted("n.source_id")}
        ORDER BY n.source_id, n.party_id LIMIT 50""", [key, state])  # noqa: S608  # fmt: skip
    for r in rows:
        r["same_address"] = r.pop("address_id") in address_ids
        r["match"] = "same_name_key_and_address" if r["same_address"] else "same_name_key"
    return rows


def same_name_listings(con: duckdb.DuckDBPyConnection, key: str,
                       limit: int = 50) -> list[dict[str, Any]]:  # fmt: skip
    """Listings of any listed source naming a party with this name key (two or more words):
    permits, rental registrations and short-term rental licences the name appears on, each a
    same-name lead to read, never a match. Newest first, at most limit."""
    from equity.search_index import by_key, not_restricted

    sources = settings().sources()
    if not key or len(key.split()) < 2 or not sources:
        return []
    named = _rows(con, f"""
        SELECT source_id, party_id, raw_name FROM names
        WHERE name_key = ? AND name_flag IS NULL AND source_id IN {_q(sources)}
        {not_restricted("source_id")}""", [key])  # noqa: S608  # fmt: skip
    if not named:
        return []
    by_party = {(r["source_id"], r["party_id"]): r["raw_name"] for r in named}
    sql = (
        "SELECT source_id, instrument_uid, party_id, role FROM instrument_parties "  # noqa: S608
        f"WHERE party_id IN {_q(p for _s, p in by_party)}"
    )
    roles = [r for r in _rows(con, sql) if (r["source_id"], r["party_id"]) in by_party]
    iids = {r["instrument_uid"] for r in roles}
    inst = {(r["source_id"], r["instrument_uid"]): r for r in _rows(con, f"""
        SELECT source_id, instrument_uid, doc_type_raw, recorded_on, consideration
        FROM instruments WHERE instrument_uid IN {_q(iids)}""")} if iids else {}  # noqa: S608  # fmt: skip
    lots: dict[tuple[str, str], list[str]] = defaultdict(list)
    for r in _rows(con, f"""
        SELECT DISTINCT source_id, instrument_uid, parcel_uid FROM instrument_parcels
        WHERE {by_key(con, "instrument_parcels", "instrument_uid", iids)}
          AND source_id IN {_q({s for s, _i in inst})}
        ORDER BY parcel_uid""") if inst else []:  # noqa: S608  # fmt: skip
        lots[(r["source_id"], r["instrument_uid"])].append(r["parcel_uid"])
    numbers = listing_numbers(con, iids)
    kinds = settings().kinds
    out = []
    for r in roles:
        key2 = (r["source_id"], r["instrument_uid"])
        d = inst.get(key2)
        if d is None:
            continue
        value = d.get("consideration")
        out.append({
            "kind": kinds[r["source_id"]], "ref": f"{key2[0]}:{key2[1]}",
            "party_ref": f"{r['source_id']}:{r['party_id']}",
            "raw_name": by_party[(r["source_id"], r["party_id"])], "role": r["role"],
            "instrument_number": numbers.get(key2), "doc_type_raw": d["doc_type_raw"],
            "dated_on": d["recorded_on"], "date_field": source_config(key2[0]).get("date_field"),
            "job_value": float(value) if value is not None else None,
            "parcel_uids": lots.get(key2, []), "basis": "same_name_key",
        })  # fmt: skip
    out.sort(key=lambda r: (r["dated_on"] is None,
                            -(r["dated_on"].toordinal()) if r["dated_on"] else 0, r["ref"],
                            r["party_ref"]))  # fmt: skip
    return out[:limit]


# --- nearest parcels ----------------------------------------------------------------------------


def _box(lon: float, lat: float, r: float) -> tuple[float, float, float, float]:
    dlat = r / _M_PER_DEG * 1.01
    far = min(89.9, abs(lat) + dlat)
    dlon = min(180.0, dlat / math.cos(math.radians(far)))
    return lon - dlon, lon + dlon, lat - dlat, lat + dlat


def nearest(con: duckdb.DuckDBPyConnection, uids: Iterable[str], k: int | None = None,
            max_m: float | None = None) -> dict[str, Any] | None:  # fmt: skip
    """The k nearest other parcels of each point of the parcels (module docstring), without
    owners (add_owners fills them); None when the index has no parcel_points table."""
    want = set(uids)
    if not _has(con, "parcel_points"):
        return None
    cfg = settings()
    k = cfg.k if k is None else int(k)
    max_m = cfg.max_m if max_m is None else float(max_m)
    if k < 1 or not max_m > 0:
        raise ValueError("nearest: k and max_m must be positive")
    subjects = _rows(con, f"""
        SELECT parcel_uid, source_id, lon, lat, location_method FROM parcel_points
        WHERE parcel_uid IN {_q(want)} AND lon IS NOT NULL AND lat IS NOT NULL
        ORDER BY parcel_uid, source_id""") if want else []  # noqa: S608  # fmt: skip
    points = []
    for s in subjects:
        lon, lat = float(s["lon"]), float(s["lat"])
        r = min(100.0, max_m)
        while True:
            x0, x1, y0, y1 = _box(lon, lat, r)
            best: dict[str, tuple[float, str, str]] = {}
            for p in _rows(con, f"""
                SELECT parcel_uid, source_id, lon, lat, location_method FROM parcel_points
                WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?
                  AND parcel_uid NOT IN {_q(want)}""", [y0, y1, x0, x1]):  # noqa: S608  # fmt: skip
                d = haversine_m(lon, lat, float(p["lon"]), float(p["lat"]))
                if d <= r:
                    cur = best.get(p["parcel_uid"])
                    cand = (d, str(p["source_id"]), str(p["location_method"]))
                    if cur is None or cand < cur:
                        best[p["parcel_uid"]] = cand
            if len(best) >= k or r >= max_m:
                break
            r = min(r * 2, max_m)
        ranked = sorted(best.items(), key=lambda kv: (kv[1][0], kv[0]))[:k]
        points.append({
            "parcel_uid": s["parcel_uid"], "point_source_id": s["source_id"],
            "point_method": s["location_method"], "lon": lon, "lat": lat,
            "searched_m": r,
            "neighbors": [{"parcel_uid": u, "distance_m": round(d, 1), "point_source_id": src,
                           "point_method": m, "owners": []}
                          for u, (d, src, m) in ranked],
        })  # fmt: skip
    return {"rule_version": RULE_VERSION, "k": k, "max_m": max_m, "points": points}


def neighbor_uids(near: Mapping[str, Any] | None) -> set[str]:
    return {n["parcel_uid"] for p in (near or {}).get("points", []) for n in p["neighbors"]}


def add_owners(near: dict[str, Any] | None, owner_rows: Sequence[Mapping[str, Any]],
               names: Mapping[tuple[str, str], str]) -> None:  # fmt: skip
    """Fill each neighbour's owners of record (owners rows, printed names by party)."""
    if not near:
        return
    by: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for o in owner_rows:
        ref = (o["source_id"], o["party_id"])
        by[o["parcel_uid"]].append({"ref": f"{ref[0]}:{ref[1]}", "raw_name": names.get(ref)})
    for p in near["points"]:
        for n in p["neighbors"]:
            n["owners"] = sorted(by.get(n["parcel_uid"], []),
                                 key=lambda o: (str(o["raw_name"]), o["ref"]))  # fmt: skip


def context_notes() -> dict[str, str]:
    """What is not computed, and why (so an absent fact is not read as a no)."""
    return {"adjacent": ADJACENCY_NOTE, "landlocked": LANDLOCKED_NOTE}
