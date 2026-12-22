"""US DOT National Address Database (NAD) address points as an offline, exact lookup: is this
street address a real address point, and what are its canonical parts?

    uv run python -m equity.address_points fetch --state OH
    uv run python -m equity.address_points build --state OH
    uv run python -m equity.address_points lookup "123 Main Street Apt 4" --zip 43215
    uv run python -m equity.address_points status
    uv run python -m equity.address_points match-rate --state OH --sample 20000

Source: the NAD's own public ArcGIS feature service (USDOT; layer
Address_Points_from_National_Address_Database, the same rows as the release files on
data.transportation.gov). The national files are one 8.5 GB Deflate64 text zip and a 10.9 GB
file geodatabase zip; neither fits this machine, so one state is read from the service
instead. In the service, a state's rows sit in one contiguous OBJECTID block (the release's
physical order, grouped by provider): fetch finds the block by probing OBJECTIDs, reads it in
pages of 2,000 by OBJECTID range (index-backed; a filter on State alone times out), keeps the
rows whose State is the state asked for, and checks the count against the service's own
per-window statistics. Pages are spaced by the polite client (robots.txt, 1 s minimum).
Docs: docs/address-points.md (release, terms, exceptions, coverage, disk).

Terms (recorded with every fetch): the NAD is a work of the federal government, not subject
to copyright (17 U.S.C. 105), re-usable without restriction; it is "not intended for use as a
mailing list and is subject to individual state statutes that prohibit its use as a mailing
list". So this module only answers lookups for an address already in hand: it has no export
or list command. Providers whose terms bar our use would be listed in EXCLUDED_SOURCES and
their rows dropped (none known for release 24).

Rule address_point.exact, version 1 (no model, no fuzzy step):
  * An NAD point's line is its full house number and full street name as the NAD gives them
    (AddNo_Full, StNam_Full), and its key is the matcher's own street_norm of that line
    (review.street_norm: USPS Publication 28 words, so STREET = ST, NORTH = N, 5TH = 5).
  * A queried line drops a trailing unit (resolve.unit_strip: APT 4, # 2B, STE 100) and then
    takes the same street_norm. The key is (state, ZIP, line key); points with sub-units
    share the key of their building, and every point at the key is returned.
  * verified = yes when at least one point has that key (and, with no ZIP, the city equals the
    point's postal city or municipality under street_norm); no when the state is built and
    none does; unknown_state when the state is not built (or cannot be told from the ZIP).
  * The same line in another ZIP of the state is reported as evidence (other_zips), never as
    a hit.

Outputs (git-ignored): data/address_points/parts/<ST>/*.parquet and manifest.json (fetch),
data/address_points/nad.duckdb (build: table points, keyed and sorted; table meta).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb

from equity.adapters.http import PoliteClient
from equity.geo import counties_in, norm_county_name
from equity.matching.resolve import UNIT_MACRO
from equity.matching.review import street_macro

RULE_ID = "address_point.exact"
RULE_VERSION = "1"
SERVICE = ("https://services.arcgis.com/xOi1kZaI0eWDREZv/ArcGIS/rest/services/"
           "Address_Points_from_National_Address_Database_view/FeatureServer/0")  # fmt: skip
# The release files' dataset pages (Socrata metadata: file name carries the release number).
RELEASE_VIEWS = {
    "gdb": "https://data.transportation.gov/api/views/yw36-suxr.json",
    "txt": "https://data.transportation.gov/api/views/fc2s-wawr.json",
}
TERMS = ("The NAD is a work of the federal government and as such is not subject to copyright "
         "protection in accordance with 17 U.S.C. 105. It is available for re-use without "
         "limitation or restriction. Although the NAD is open data, it is not intended for use "
         "as a mailing list and is subject to individual state statutes that prohibit its use "
         "as a mailing list. Provided 'as is'; acknowledgment of USDOT, the U.S. Census Bureau "
         "Geography Division and the data's partners.")  # fmt: skip
# NAD_Source -> reason: providers whose own terms bar this use. Rows are dropped and counted.
# None known for release 24 (USDOT's terms above cover every partner's rows in the service).
EXCLUDED_SOURCES: dict[str, str] = {}
ROOT = Path("data/address_points")
DB = ROOT / "nad.duckdb"
MIN_FREE_MB = 2100  # abort a fetch or build below this much free disk
PAGE = 2000  # the layer's maxRecordCount
PROBE_STEP = 1_000_000
STATS_WINDOW = 1_000_000  # a per-window statistics query takes ~35 s; 2M windows time out
PART_ROWS = 100_000
FIELDS = (
    "OBJECTID", "UUID", "AddNum_Pre", "Add_Number", "AddNum_Suf", "AddNo_Full", "St_PreMod",
    "St_PreDir", "St_PreTyp", "St_PreSep", "St_Name", "St_PosTyp", "St_PosDir", "St_PosMod",
    "StNam_Full", "Building", "Floor", "Unit", "Room", "SubAddress", "County", "Inc_Muni",
    "Post_City", "State", "Zip_Code", "Longitude", "Latitude", "Placement", "AddrClass",
    "DateUpdate", "Parcel_ID", "NAD_Source",
)  # fmt: skip
INT_FIELDS = frozenset({"OBJECTID", "Add_Number", "DateUpdate"})
FLOAT_FIELDS = frozenset({"Longitude", "Latitude"})


class DiskGuard(RuntimeError):
    """Free disk fell under the floor: the fetch or build stopped."""


def free_mb(path: Path = Path("/")) -> int:
    return shutil.disk_usage(path).free // (1024 * 1024)


def guard(min_free_mb: int, free: Callable[[], int] = free_mb) -> None:
    left = free()
    if left < min_free_mb:
        raise DiskGuard(f"free disk {left} MB is under the {min_free_mb} MB floor: stopped")


# ---------------------------------------------------------------------------------------------
# fetch


@dataclass
class Service:
    """The NAD layer's query endpoint through the polite client."""

    client: PoliteClient
    url: str = SERVICE

    def query(self, params: Mapping[str, str]) -> dict[str, Any]:
        resp = self.client.get(self.url + "/query", {"f": "json", **params})
        if resp.status != 200:
            raise RuntimeError(f"NAD service HTTP {resp.status}")
        data: dict[str, Any] = json.loads(resp.content)
        if "error" in data:
            raise RuntimeError(f"NAD service error: {data['error']}")
        return data

    def first_at(self, oid: int, window: int) -> tuple[int, str] | None:
        """(OBJECTID, State) of the first row with OBJECTID in [oid, oid + window)."""
        data = self.query({"where": f"OBJECTID>={oid} AND OBJECTID<{oid + window}",
                           "outFields": "OBJECTID,State", "returnGeometry": "false",
                           "orderByFields": "OBJECTID", "resultRecordCount": "1"})  # fmt: skip
        feats = data.get("features") or []
        if not feats:
            return None
        a = feats[0]["attributes"]
        return int(a["OBJECTID"]), str(a["State"])

    def page(self, lo: int, hi: int) -> list[dict[str, Any]]:
        """Every row with lo <= OBJECTID < hi (hi - lo <= PAGE)."""
        data = self.query({"where": f"OBJECTID>={lo} AND OBJECTID<{hi}",
                           "outFields": ",".join(FIELDS), "returnGeometry": "false",
                           "orderByFields": "OBJECTID"})  # fmt: skip
        if data.get("exceededTransferLimit"):
            raise RuntimeError(f"page {lo}-{hi} exceeded the transfer limit")
        return [f["attributes"] for f in data.get("features") or []]

    def state_rows(self, lo: int, hi: int, state: str) -> list[dict[str, Any]]:
        """Every row of the state with lo <= OBJECTID < hi, by OBJECTID cursor (for the few
        rows of a state that sit in another provider's block)."""
        out: list[dict[str, Any]] = []
        cur = lo
        while cur < hi:
            data = self.query({"where": f"OBJECTID>={cur} AND OBJECTID<{hi} AND State='{state}'",
                               "outFields": ",".join(FIELDS), "returnGeometry": "false",
                               "orderByFields": "OBJECTID",
                               "resultRecordCount": str(PAGE)})  # fmt: skip
            got = [f["attributes"] for f in data.get("features") or []]
            out.extend(got)
            if len(got) < PAGE and not data.get("exceededTransferLimit"):
                break
            cur = int(got[-1]["OBJECTID"]) + 1
        return out

    def count_in(self, lo: int, hi: int, state: str) -> int:
        """Rows of the state with lo <= OBJECTID < hi (the service's own statistics)."""
        stats = json.dumps([{"statisticType": "count", "onStatisticField": "OBJECTID",
                             "outStatisticFieldName": "n"}])  # fmt: skip
        data = self.query({"where": f"OBJECTID>={lo} AND OBJECTID<{hi} AND State='{state}'",
                           "outStatistics": stats})  # fmt: skip
        feats = data.get("features") or []
        return int(feats[0]["attributes"]["n"] or 0) if feats else 0


def release_info(client: PoliteClient) -> dict[str, Any]:
    """Release number, compiled date and file sizes from the release files' dataset pages."""
    out: dict[str, Any] = {}
    for kind, url in RELEASE_VIEWS.items():
        resp = client.get(url)
        if resp.status != 200:
            out[kind] = {"url": url, "status": resp.status}
            continue
        view = json.loads(resp.content)
        name = str(view.get("blobFilename") or "")
        compiled = re.search(r"compiled on ([A-Z][a-z]+ \d{1,2}, \d{4})", view.get("description")
                             or "")  # fmt: skip
        rel = re.search(r"r(\d+)", name) or re.search(
            r"_v(\d+)_Release", json.dumps(view.get("metadata", {}))
        )
        out[kind] = {"url": url, "file": name, "bytes": view.get("blobFileSize"),
                     "release": f"r{rel.group(1)}" if rel else None,
                     "compiled": compiled.group(1) if compiled else None}  # fmt: skip
    files = [v for v in out.values() if isinstance(v, dict)]
    rels = {v["release"] for v in files if v.get("release")}
    compiled_on = {v["compiled"] for v in files if v.get("compiled")}
    out["release"] = rels.pop() if len(rels) == 1 else None
    out["compiled"] = compiled_on.pop() if len(compiled_on) == 1 else None
    return out


def find_block(svc: Service, state: str, top: int, step: int = PROBE_STEP) -> tuple[int, int]:
    """[first, last] OBJECTID of the state's block: probe every `step` ids, then bisect the
    two edges. Raises if the state shows in no probe or in two separate runs."""
    probes: list[tuple[int, tuple[int, str] | None]] = []
    for k in range(1, top + 1, step):
        probes.append((k, svc.first_at(k, step)))
    hits = [i for i, (_, p) in enumerate(probes) if p and p[1] == state]
    if not hits:
        raise LookupError(f"{state} is in no probe at step {step}: retry with a smaller --step")
    if hits != list(range(hits[0], hits[-1] + 1)):
        raise LookupError(f"{state} shows in separate runs of probes: not one block")

    # pred(x): the first row at or after OBJECTID x is the state's. In a contiguous block it
    # is false before the block, true from the row after the previous block up to the last
    # row, false after it; each edge is a bisection on it.
    def pred(x: int, stop: int) -> tuple[int, str] | None:
        p = svc.first_at(x, stop - x)
        return p if p is not None and p[1] == state else None

    found = probes[hits[0]][1]
    assert found is not None
    # lo: pred false (the previous probe, or 0); hi: pred true, with `first` the first row of
    # the state at or after hi.
    lo, hi, first = (probes[hits[0] - 1][0] if hits[0] else 0), found[0], found[0]
    while hi - lo > 1:
        mid = (lo + hi) // 2
        p = svc.first_at(mid, first + 1 - mid)  # never None: `first` is a row
        if p is None or p[1] == state:
            hi, first = mid, (p[0] if p is not None else first)
        else:
            lo = p[0]
    found = probes[hits[-1]][1]
    assert found is not None
    stop = probes[hits[-1] + 1][0] if hits[-1] + 1 < len(probes) else top + step
    lo, hi = found[0], stop  # lo a row of the state, pred(hi) false
    while hi - lo > 1:
        mid = (lo + hi) // 2
        p = pred(mid, stop)
        if p is not None:
            lo = p[0]
        else:
            hi = mid
    return first, lo


def _value(field: str, v: Any) -> Any:
    if v is None:
        return None
    if field in INT_FIELDS:
        return int(v)
    if field in FLOAT_FIELDS:
        return float(v)
    s = str(v).strip()
    return s or None


def _write_part(rows: list[dict[str, Any]], path: Path) -> None:
    tmp = path.with_suffix(".ndjson")
    with tmp.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    cols = ", ".join(f"'{f}': '{'BIGINT' if f in INT_FIELDS else 'DOUBLE' if f in FLOAT_FIELDS
                     else 'VARCHAR'}'" for f in FIELDS)  # fmt: skip
    con = duckdb.connect()
    try:
        sql = (f"COPY (SELECT * FROM read_json('{tmp}', format='newline_delimited', "  # noqa: S608
               f"columns={{{cols}}})) TO '{path}' (FORMAT parquet, COMPRESSION zstd)")  # fmt: skip
        con.execute(sql)
    finally:
        con.close()
        tmp.unlink()


def fetch(
    state: str,
    client: PoliteClient | None = None,
    root: Path = ROOT,
    *,
    page: int = PAGE,
    step: int = PROBE_STEP,
    min_free_mb: int = MIN_FREE_MB,
    excluded: Mapping[str, str] | None = None,
    verify: bool = True,
    stray_windows: Sequence[tuple[int, int]] = (),
    full_scan: bool = False,
    free: Callable[[], int] = free_mb,
    log: Callable[[str], None] = lambda m: print(m, file=sys.stderr),
) -> dict[str, Any]:
    """Read one state's NAD rows into Parquet parts and write manifest.json. Resumable: a
    part already on disk (named by its first OBJECTID) is not fetched again.

    A few rows of a state can sit in a neighbor provider's block (a county's file reaching
    over the line). stray_windows [lo, hi) are read for them by State; full_scan finds them
    with the service's per-window statistics over every id outside the block (~100 queries
    of ~35 s each)."""
    state = state.upper()
    client = client or PoliteClient(min_interval_s=1.0, timeout_s=120.0)
    excluded = EXCLUDED_SOURCES if excluded is None else excluded
    svc = Service(client)
    out_dir = root / "parts" / state
    out_dir.mkdir(parents=True, exist_ok=True)
    guard(min_free_mb, free)
    started = time.monotonic()
    release = release_info(client)
    total = int(svc.query({"where": "1=1", "returnCountOnly": "true"}).get("count") or 0)
    log(f"NAD {release.get('release')} ({release.get('compiled')}): {total:,} rows in service")
    first, last = find_block(svc, state, total + 2 * step, step)
    log(f"{state}: OBJECTID {first:,}..{last:,}")
    kept = other = dropped = 0
    sources: Counter[str] = Counter()
    excluded_rows: Counter[str] = Counter()

    def keep(attrs: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        nonlocal other, dropped
        rows: list[dict[str, Any]] = []
        for a in attrs:
            if a.get("State") != state:
                other += 1
                continue
            src = str(a.get("NAD_Source") or "")
            if src in excluded:
                excluded_rows[src] += 1
                dropped += 1
                continue
            sources[src] += 1
            rows.append({f: _value(f, a.get(f)) for f in FIELDS})
        return rows

    def on_disk(path: Path) -> bool:
        nonlocal kept
        if not path.exists():
            return False
        con = duckdb.connect()
        for src, n in con.execute(f"SELECT coalesce(NAD_Source, ''), count(*) "  # noqa: S608
                                  f"FROM '{path}' GROUP BY ALL").fetchall():  # fmt: skip
            sources[str(src)] += int(n)
            kept += int(n)
        con.close()
        return True

    span = page * (PART_ROWS // page)
    for part_lo in range(first, last + 1, span):
        part_hi = min(part_lo + span, last + 1)
        path = out_dir / f"{part_lo:09d}.parquet"
        if on_disk(path):
            continue
        guard(min_free_mb, free)
        rows: list[dict[str, Any]] = []
        for lo in range(part_lo, part_hi, page):
            rows.extend(keep(svc.page(lo, min(lo + page, part_hi))))
        if rows:
            _write_part(rows, path)
        kept += len(rows)
        log(f"{state}: {part_hi - first:,}/{last - first + 1:,} ids, {kept:,} rows kept")
    windows = list(stray_windows)
    if full_scan:
        top = total + 2 * step
        for lo in range(1, top + 1, STATS_WINDOW):
            for a, b in ((lo, min(lo + STATS_WINDOW, first)),
                         (max(lo, last + 1), lo + STATS_WINDOW)):  # fmt: skip
                if a < b and svc.count_in(a, b, state):
                    windows.append((a, b))
    stray = 0
    for a, b in windows:
        path = out_dir / f"s{a:09d}.parquet"
        if on_disk(path):
            continue
        guard(min_free_mb, free)
        rows = keep(svc.state_rows(a, b, state))
        if rows:
            _write_part(rows, path)
        kept += len(rows)
        stray += len(rows)
    service_count = None
    if verify:
        service_count = 0
        for lo in range(first - (first - 1) % STATS_WINDOW, last + 1, STATS_WINDOW):
            service_count += svc.count_in(max(lo, first), min(lo + STATS_WINDOW, last + 1), state)
    manifest = {
        "state": state, "rule_id": RULE_ID, "rule_version": RULE_VERSION,
        "release": release.get("release"), "compiled": release.get("compiled"),
        "release_files": {k: v for k, v in release.items() if isinstance(v, dict)},
        "service": SERVICE, "service_rows": total, "objectid_first": first,
        "objectid_last": last, "rows": kept, "other_state_rows_in_block": other,
        "stray_windows": windows, "stray_rows": stray, "full_scan": full_scan,
        "service_count_in_block": service_count,
        "complete": service_count is None or service_count == kept + dropped - stray,
        "sources": dict(sorted(sources.items())), "excluded_sources": dict(excluded),
        "excluded_rows": dict(sorted(excluded_rows.items())), "terms": TERMS,
        "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "seconds": round(time.monotonic() - started, 1),
    }  # fmt: skip
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


# ---------------------------------------------------------------------------------------------
# build

LINE_SQL = ("coalesce(AddNo_Full, concat_ws('', AddNum_Pre, CAST(Add_Number AS VARCHAR), "
            "AddNum_Suf)) || ' ' || coalesce(StNam_Full, concat_ws(' ', St_PreMod, St_PreDir, "
            "St_PreTyp, St_PreSep, St_Name, St_PosTyp, St_PosDir, St_PosMod))")  # fmt: skip
UNIT_SQL = "nullif(concat_ws(' ', Building, Floor, Unit, Room, SubAddress), '')"


def macros(con: duckdb.DuckDBPyConnection) -> None:
    """The matcher's own address macros (street_norm, unit_strip) on con."""
    street_macro(con)
    con.execute(UNIT_MACRO)


class _DiskWatch:
    """Interrupts a DuckDB connection when free disk falls under the floor (checked twice a
    second while a build runs), so a sort or insert spilling to disk cannot fill it."""

    def __init__(self, con: duckdb.DuckDBPyConnection, floor_mb: int,
                 free: Callable[[], int] = free_mb, every_s: float = 0.5) -> None:  # fmt: skip
        self.tripped = False
        self._done = threading.Event()

        def run() -> None:
            while not self._done.wait(every_s):
                if free() < floor_mb:
                    self.tripped = True
                    con.interrupt()
                    return

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._done.set()
        self._thread.join()


def build(states: Sequence[str], root: Path = ROOT, db: Path = DB,
          min_free_mb: int = MIN_FREE_MB, free: Callable[[], int] = free_mb,
          drop_parts: bool = False) -> dict[str, Any]:  # fmt: skip
    """(Re)build the states' rows of the lookup table from their fetched parts. drop_parts:
    delete a state's Parquet parts once its rows are in the table (manifest.json stays)."""
    guard(min_free_mb, free)
    db.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db))
    # Each state's rows go in sorted by (ZIP, line key) in one insert, so zone maps let a keyed
    # lookup read few row groups; no whole-table re-sort (it would double the file on disk).
    con.execute("SET memory_limit = '4GB'")
    con.execute("SET max_temp_directory_size = '300MB'")
    watch = _DiskWatch(con, min_free_mb, free)
    report: dict[str, Any] = {}
    try:
        macros(con)
        con.execute("""
            CREATE TABLE IF NOT EXISTS points (
                state VARCHAR, zip5 VARCHAR, line_key VARCHAR, line VARCHAR, unit VARCHAR,
                post_city VARCHAR, municipality VARCHAR, county VARCHAR, county_fips VARCHAR,
                lon DOUBLE, lat DOUBLE, uuid VARCHAR, objectid BIGINT, parcel_id VARCHAR,
                placement VARCHAR, addr_class VARCHAR, date_update DATE, nad_source VARCHAR);
            CREATE TABLE IF NOT EXISTS meta (state VARCHAR PRIMARY KEY, release VARCHAR,
                compiled VARCHAR, fetched_at VARCHAR, rows BIGINT, built_at VARCHAR,
                seconds DOUBLE, manifest JSON);
        """)
        for st in (s.upper() for s in states):
            started = time.monotonic()
            parts = root / "parts" / st
            manifest = json.loads((parts / "manifest.json").read_text())
            # County is a name in the NAD: its FIPS by the Census name table (geo.norm_county_name),
            # mapped once per distinct name; a name that is no county of the state gets none.
            by_name = {
                norm_county_name(c.name): c.state_fips + c.county_fips for c in counties_in(st)
            }
            names = con.execute(f"SELECT DISTINCT County FROM read_parquet('{parts}/*.parquet') "  # noqa: S608
                                "WHERE County IS NOT NULL").fetchall()  # fmt: skip
            con.execute("CREATE OR REPLACE TEMP TABLE fips (nad_county VARCHAR, fips VARCHAR)")
            pairs = [(n, by_name[norm_county_name(n)]) for (n,) in names
                     if norm_county_name(n) in by_name]  # fmt: skip
            if pairs:
                con.executemany("INSERT INTO fips VALUES (?, ?)", pairs)
            con.execute("DELETE FROM points WHERE state = ?", [st])
            con.execute(f"""
                INSERT INTO points
                SELECT State, left(Zip_Code, 5), street_norm({LINE_SQL}), {LINE_SQL}, {UNIT_SQL},
                       Post_City, Inc_Muni, County,
                       f.fips, Longitude, Latitude, lower(trim(UUID, '{{}}')), OBJECTID, Parcel_ID,
                       Placement, AddrClass,
                       CAST(to_timestamp(DateUpdate / 1000) AS DATE), NAD_Source
                FROM read_parquet('{parts}/*.parquet') r
                LEFT JOIN fips f ON f.nad_county = r.County
                WHERE r.State = ? AND Add_Number IS NOT NULL
                ORDER BY left(Zip_Code, 5), street_norm({LINE_SQL})
            """, [st])  # noqa: S608  # fmt: skip
            n = con.execute("SELECT count(*) FROM points WHERE state = ?", [st]).fetchone()
            rows = int(n[0]) if n else 0
            secs = round(time.monotonic() - started, 1)
            con.execute("INSERT OR REPLACE INTO meta VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        [st, manifest.get("release"), manifest.get("compiled"),
                         manifest.get("fetched_at"), rows,
                         datetime.now(UTC).isoformat(timespec="seconds"), secs,
                         json.dumps(manifest)])  # fmt: skip
            report[st] = {"rows": rows, "seconds": secs}
            if drop_parts:
                for part in parts.glob("*.parquet"):
                    part.unlink()
        con.execute("CHECKPOINT")
    except duckdb.InterruptException as e:
        if watch.tripped:
            raise DiskGuard(f"free disk fell under {min_free_mb} MB during the build") from e
        raise
    finally:
        watch.stop()
        con.close()
    report["bytes"] = db.stat().st_size
    return report


# ---------------------------------------------------------------------------------------------
# lookup


class Lookup:
    """Exact lookups against a built nad.duckdb (opened read-only; macros in memory)."""

    def __init__(self, db: Path = DB) -> None:
        self.db = db
        self.con = duckdb.connect()
        macros(self.con)
        self.built: dict[str, dict[str, Any]] = {}
        if db.exists():
            self.con.execute(f"ATTACH '{db}' AS nad (READ_ONLY)")
            for st, rel, compiled, rows in self.con.execute(
                "SELECT state, release, compiled, rows FROM nad.meta"
            ).fetchall():
                self.built[st] = {"release": rel, "compiled": compiled, "rows": rows}

    def close(self) -> None:
        self.con.close()

    def key(self, line: str) -> str:
        row = self.con.execute("SELECT street_norm(unit_strip(?))", [line]).fetchone()
        return str(row[0]) if row and row[0] else ""

    def state_of(self, zip5: str) -> str | None:
        if not self.built:
            return None
        rows = self.con.execute("SELECT DISTINCT state FROM nad.points WHERE zip5 = ?",
                                [zip5]).fetchall()  # fmt: skip
        return str(rows[0][0]) if len(rows) == 1 else None

    def lookup(self, line: str, zip5: str | None = None, city: str | None = None,
               state: str | None = None) -> dict[str, Any]:  # fmt: skip
        zip5 = (zip5 or "").strip()[:5] or None
        st = (state or "").upper() or (self.state_of(zip5) if zip5 else None)
        key = self.key(line)
        out: dict[str, Any] = {"rule_id": RULE_ID, "rule_version": RULE_VERSION,
                               "query_key": key, "zip5": zip5, "state": st,
                               "built_states": sorted(self.built), "hits": []}  # fmt: skip
        if not st or st not in self.built:
            return out | {"verified": "unknown_state"}
        out["release"] = self.built[st]["release"]
        if not key or not (zip5 or city):
            return out | {"verified": "no", "note": "needs a street line and a ZIP or city"}
        cond, params = "state = ? AND line_key = ?", [st, key]
        if zip5:
            cond += " AND zip5 = ?"
            params.append(zip5)
        else:
            cond += " AND street_norm(?) IN (street_norm(post_city), street_norm(municipality))"
            params.append(city or "")
        cols = ("uuid, line, unit, post_city, municipality, zip5, county, county_fips, lon, lat, "
                "parcel_id, placement, nad_source, objectid")  # fmt: skip
        cur = self.con.execute(f"SELECT {cols} FROM nad.points WHERE {cond} "  # noqa: S608
                               "ORDER BY unit NULLS FIRST, uuid", params)  # fmt: skip
        names = [d[0] for d in cur.description]
        hits = [dict(zip(names, r, strict=True)) for r in cur.fetchall()]
        out["hits"] = hits
        out["verified"] = "yes" if hits else "no"
        if not hits and zip5:
            other = self.con.execute("SELECT DISTINCT zip5 FROM nad.points WHERE state = ? AND "
                                     "line_key = ? AND zip5 <> ? ORDER BY zip5",
                                     [st, key, zip5]).fetchall()  # fmt: skip
            out["other_zips"] = [r[0] for r in other]
        return out

    def canonical_key(self, line: str, zip5: str | None = None, city: str | None = None,
                      state: str | None = None) -> str | None:  # fmt: skip
        """The matcher's base_key form ('<street_norm(unit_strip(line))>|<zip5>') of the NAD
        point the address names, or None when it names none or points in several ZIPs."""
        res = self.lookup(line, zip5, city, state)
        zips = {h["zip5"] for h in res["hits"]}
        return f"{res['query_key']}|{zips.pop()}" if len(zips) == 1 else None

    def compare(self, a: Mapping[str, str | None], b: Mapping[str, str | None]) -> dict[str, Any]:
        """Evidence for a 'same address' comparison (each side {line, zip5, city, state}):
        both verified and sharing an NAD point. Reported only; no grade reads it."""
        ra = self.lookup(a.get("line") or "", a.get("zip5"), a.get("city"), a.get("state"))
        rb = self.lookup(b.get("line") or "", b.get("zip5"), b.get("city"), b.get("state"))
        same = None
        if ra["verified"] == "yes" and rb["verified"] == "yes":
            same = bool({h["uuid"] for h in ra["hits"]} & {h["uuid"] for h in rb["hits"]})
        return {"a": ra["verified"], "b": rb["verified"], "same_point": same,
                "a_key": ra["query_key"], "b_key": rb["query_key"]}  # fmt: skip


def lookup(line: str, zip5: str | None = None, city: str | None = None,
           state: str | None = None, db: Path = DB) -> dict[str, Any]:  # fmt: skip
    lk = Lookup(db)
    try:
        return lk.lookup(line, zip5, city, state)
    finally:
        lk.close()


def evidence(line: str, zip5: str | None = None, city: str | None = None,
             state: str | None = None, db: Path = DB) -> dict[str, Any]:  # fmt: skip
    """The address_point field for search --address: verified plus the first hits."""
    res = lookup(line, zip5, city, state, db)
    keep = ("verified", "state", "release", "query_key", "other_zips", "rule_id")
    return {k: res[k] for k in keep if k in res} | {"hits": res["hits"][:10],
                                                    "hit_count": len(res["hits"])}  # fmt: skip


def status(root: Path = ROOT, db: Path = DB) -> dict[str, Any]:
    out: dict[str, Any] = {"db": str(db), "db_bytes": db.stat().st_size if db.exists() else None,
                           "free_mb": free_mb(), "states": {}, "fetched": {}}  # fmt: skip
    if db.exists():
        con = duckdb.connect(str(db), read_only=True)
        for st, rel, compiled, fetched, rows, built in con.execute(
                "SELECT state, release, compiled, fetched_at, rows, built_at FROM meta "
                "ORDER BY state").fetchall():  # fmt: skip
            out["states"][st] = {"release": rel, "compiled": compiled, "fetched_at": fetched,
                                 "rows": rows, "built_at": built}  # fmt: skip
        con.close()
    for m in sorted((root / "parts").glob("*/manifest.json")):
        man = json.loads(m.read_text())
        size = sum(p.stat().st_size for p in m.parent.glob("*.parquet"))
        out["fetched"][man["state"]] = {
            "release": man.get("release"),
            "rows": man.get("rows"),
            "complete": man.get("complete"),
            "parts_bytes": size,
        }
    return out


# ---------------------------------------------------------------------------------------------
# match rate (counts only, never addresses)


def match_rate(state: str, index: Path, sample: int = 20_000, db: Path = DB,
               seed: int = 7, pool: int = 200_000) -> dict[str, Any]:  # fmt: skip
    """How many of the state's owner mailing and parcel situs addresses in the search index
    hit an NAD point, before normalization (line upper-cased, spaces collapsed, equal to the
    NAD's own house + street spelling, same ZIP) and after (address_point.exact keys). A
    fixed-seed sample of the state's addresses (pool), split by use; counts only."""
    con = duckdb.connect()
    for setting in ("threads = 2", "enable_progress_bar = false", "memory_limit = '2GB'",
                    "max_temp_directory_size = '200MB'"):  # fmt: skip
        con.execute(f"SET {setting}")
    macros(con)
    con.execute(f"ATTACH '{index}' AS si (READ_ONLY)")
    con.execute(f"ATTACH '{db}' AS nad (READ_ONLY)")
    st = state.upper()
    out: dict[str, Any] = {"state": st, "pool": pool, "sample": sample, "seed": seed}
    sql = ("CREATE TEMP TABLE pool AS SELECT * FROM (SELECT address_id, line1, zip5 "  # noqa: S608
           "FROM si.addresses WHERE state = ? AND zip5 IS NOT NULL AND line1 IS NOT NULL) "
           f"USING SAMPLE reservoir({int(pool)} ROWS) REPEATABLE ({int(seed)})")  # fmt: skip
    con.execute(sql, [st])
    kinds = {
        "situs": "SELECT address_id FROM pool WHERE address_id IN "
                 "(SELECT situs_address_id FROM si.parcels)",
        "owner_mailing": "SELECT n.address_id FROM si.names n JOIN si.owners o ON o.source_id "
                         "= n.source_id AND o.party_id = n.party_id WHERE n.address_id IN "
                         "(SELECT address_id FROM pool)",
    }  # fmt: skip
    for kind, ids in kinds.items():
        # the first `sample` distinct lines in a fixed hash order (not alphabetical)
        sql = ("CREATE OR REPLACE TEMP TABLE s AS SELECT DISTINCT line1, zip5 FROM pool "  # noqa: S608
               f"WHERE address_id IN ({ids}) ORDER BY hash(line1, zip5), line1, zip5 "
               f"LIMIT {int(sample)}")  # fmt: skip
        con.execute(sql)
        # The NAD points at any sampled key (raw equality implies key equality: a line with a
        # unit never equals an NAD line), so each test below joins two small tables.
        con.execute("""
            CREATE OR REPLACE TEMP TABLE s2 AS
            SELECT zip5, regexp_replace(upper(trim(line1)), '\\s+', ' ', 'g') AS raw,
                   street_norm(unit_strip(line1)) AS k FROM s
        """)
        con.execute("""
            CREATE OR REPLACE TEMP TABLE pk AS
            SELECT DISTINCT zip5, line_key, regexp_replace(upper(trim(line)), '\\s+', ' ', 'g')
                   AS raw
            FROM nad.points WHERE state = ? AND line_key IN (SELECT k FROM s2)
        """, [st])  # fmt: skip
        row = con.execute("""
            SELECT count(*),
                   count(*) FILTER (WHERE (zip5, raw) IN (SELECT (zip5, raw) FROM pk)),
                   count(*) FILTER (WHERE (zip5, k) IN (SELECT (zip5, line_key) FROM pk)),
                   count(*) FILTER (WHERE (zip5, k) NOT IN (SELECT (zip5, line_key) FROM pk)
                                    AND k IN (SELECT line_key FROM pk)),
                   count(*) FILTER (WHERE zip5 IN (SELECT DISTINCT zip5 FROM nad.points
                                                   WHERE state = ?))
            FROM s2
        """, [st]).fetchone()  # fmt: skip
        assert row is not None
        out[kind] = {"addresses": row[0], "raw_hits": row[1], "keyed_hits": row[2],
                     "keyed_other_zip_only": row[3], "zip_in_nad": row[4]}  # fmt: skip
    con.close()
    return out


# ---------------------------------------------------------------------------------------------


def _timed_lookups(db: Path, lines: Iterable[tuple[str, str]]) -> float:
    lk = Lookup(db)
    t = time.perf_counter()
    n = 0
    for line, z in lines:
        lk.lookup(line, z)
        n += 1
    lk.close()
    return (time.perf_counter() - t) / max(n, 1) * 1000


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser(prog="equity.address_points", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="read one state's NAD rows from the NAD service")
    f.add_argument("--state", required=True)
    f.add_argument("--step", type=int, default=PROBE_STEP)
    f.add_argument("--min-free-mb", type=int, default=MIN_FREE_MB)
    f.add_argument("--no-verify", action="store_true")
    f.add_argument("--full-scan", action="store_true", help="also find rows outside the block")
    f.add_argument(
        "--stray-window",
        action="append",
        default=[],
        metavar="LO:HI",
        help="an OBJECTID window [LO, HI) outside the block to read by State",
    )
    b = sub.add_parser("build", help="build data/address_points/nad.duckdb from fetched parts")
    b.add_argument("--state", action="append", required=True)
    b.add_argument("--min-free-mb", type=int, default=MIN_FREE_MB)
    b.add_argument("--drop-parts", action="store_true", help="delete parts after the build")
    lk = sub.add_parser("lookup", help="exact NAD point(s) for one street address")
    lk.add_argument("line")
    lk.add_argument("--zip")
    lk.add_argument("--city")
    lk.add_argument("--state")
    sub.add_parser("status")
    mr = sub.add_parser("match-rate", help="counts of index addresses that hit an NAD point")
    mr.add_argument("--state", required=True)
    mr.add_argument("--index", type=Path, default=Path("data/search_index.duckdb"))
    mr.add_argument("--sample", type=int, default=20_000)
    mr.add_argument("--pool", type=int, default=200_000)
    lat = sub.add_parser("latency", help="mean ms per lookup over N built points")
    lat.add_argument("--n", type=int, default=1000)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "fetch":
            wins = [(int(w.split(":")[0]), int(w.split(":")[1])) for w in args.stray_window]
            out: Any = fetch(args.state, step=args.step, min_free_mb=args.min_free_mb,
                             verify=not args.no_verify, stray_windows=wins,
                             full_scan=args.full_scan)  # fmt: skip
            out = {k: v for k, v in out.items() if k != "terms"}
        elif args.cmd == "build":
            out = build(args.state, min_free_mb=args.min_free_mb, drop_parts=args.drop_parts)
        elif args.cmd == "lookup":
            out = lookup(args.line, args.zip, args.city, args.state)
        elif args.cmd == "status":
            out = status()
        elif args.cmd == "match-rate":
            out = match_rate(args.state, args.index, args.sample, pool=args.pool)
        else:
            con = duckdb.connect(str(DB), read_only=True)
            sample = f"SELECT line, zip5 FROM points USING SAMPLE {int(args.n)} ROWS"  # noqa: S608
            pts = con.execute(sample).fetchall()
            con.close()
            out = {"n": len(pts), "ms_per_lookup": round(_timed_lookups(DB, pts), 3)}
    except DiskGuard as e:
        print(e, file=sys.stderr)
        return 2
    print(json.dumps(out, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
