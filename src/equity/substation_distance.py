"""How far each parcel point of a county is from the nearest electrical substation mapped in
OpenStreetMap, and how many PJM interconnection-queue requests name the county: context for a
developer-sale screen, never a ranking signal, never a near / far label.

    uv run python -m equity.substation_distance --county 39111

Inputs (current rows from the lake, data/lake/*/<table>/*.parquet):
  parcel_geometry  every parcel location of the county (jurisdiction = the county FIPS);
  facility         facility_kind `substation` (us.osm.power_substations) and
                   `interconnection_request` (us.pjm.interconnection_queue).

Rule parcel_substation_distance, version 1 (one row per parcel point and substation source):
  * Searched: every current substation of the source with a point, deduplicated by
    facility_uid (its latest valid_from, then the lower row_id), from every state the source
    loaded, so a parcel by a state line finds a substation across it. Only parcels in a state
    the source loaded get a row (a parcel elsewhere would be measured to a far state).
  * nearest_distance_m: the great-circle (haversine) distance in meters on a sphere of radius
    6,371,008.8 m (the IUGG mean radius, as equity.well_distance) from the parcel point to the
    nearest substation point, rounded to 0.1 m; ties go to the lower facility row_id.
    Coordinates are compared as stored, with no datum shift. A way or relation's point is the
    centre of its bounding box as Overpass returns it, not an area-weighted centroid.
  * The row cites the substation: its facility row, facility_uid (`osm:<type>/<id>`, the OSM
    element), OSM `substation` tag, and extract_date (the date of the OSM data it came from).
  * No near / far label: a search chooses its own distance.

Rule pjm_queue_county_count, version 1 (one row per county and queue source, when at least one
request of the loaded file names the county): every request (deduplicated by facility_uid, its
latest valid_from) whose county_fips is the county, counted in total, with and without a PJM
withdrawal date, and the sum of the MW Energy of those without one. PJM's status words are not
in `facility` (see equity.adapters.pjm_queue), so this counts by the withdrawal date PJM prints.

Output: rule_output rows (V0007, no new table), written as
data/lake/<source>/rule_output/<rule>-<county_fips>.parquet (rewritten per run).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb

from equity.flood_zones import _globs, _read
from equity.schema.ids import stable_id
from equity.well_distance import NearestIndex, Parcel, parcels, write

RULE_ID = "parcel_substation_distance"
QUEUE_RULE_ID = "pjm_queue_county_count"
RULE_VERSION = "1"
TABLE = "rule_output"
LAKE = Path("data/lake")


@dataclass(frozen=True)
class Substation:
    row_id: str
    facility_uid: str
    state_fips: str
    substation: str | None  # the OSM `substation` tag (facility.sector)
    extract_date: date  # facility.valid_from: the date of the OSM data
    lon: float
    lat: float


@dataclass(frozen=True)
class QueueRequest:
    facility_uid: str
    fuel: str | None
    mw_energy: float | None
    withdrawn_on: date | None  # facility.valid_to: PJM's withdrawal date


def substations_by_source(con: duckdb.DuckDBPyConnection,
                          lake: Path) -> dict[str, list[Substation]]:  # fmt: skip
    rows = _read(con, _globs(lake, "facility"),
                 "SELECT source_id, row_id, facility_uid, jurisdiction, sector, valid_from, "
                 "longitude, latitude FROM {src} WHERE superseded_at IS NULL "
                 "AND valid_to IS NULL AND facility_kind = 'substation' "
                 "AND longitude IS NOT NULL AND latitude IS NOT NULL "
                 "QUALIFY row_number() OVER (PARTITION BY source_id, facility_uid "
                 "ORDER BY valid_from DESC, row_id) = 1 ORDER BY source_id, row_id",
                 [])  # fmt: skip
    out: dict[str, list[Substation]] = defaultdict(list)
    for r in rows:
        out[str(r["source_id"])].append(Substation(
            str(r["row_id"]), str(r["facility_uid"]), str(r["jurisdiction"])[:2], r["sector"],
            r["valid_from"], float(r["longitude"]), float(r["latitude"])))  # fmt: skip
    return dict(out)


def queue_by_source(con: duckdb.DuckDBPyConnection, lake: Path,
                    fips: str) -> dict[str, list[QueueRequest]]:  # fmt: skip
    rows = _read(con, _globs(lake, "facility"),
                 "SELECT source_id, facility_uid, sector, capacity_mw, valid_to FROM {src} "
                 "WHERE superseded_at IS NULL AND facility_kind = 'interconnection_request' "
                 "AND county_fips = ? "
                 "QUALIFY row_number() OVER (PARTITION BY source_id, facility_uid "
                 "ORDER BY valid_from DESC, row_id) = 1 ORDER BY source_id, facility_uid",
                 [fips])  # fmt: skip
    out: dict[str, list[QueueRequest]] = defaultdict(list)
    for r in rows:
        mw = r["capacity_mw"]
        out[str(r["source_id"])].append(QueueRequest(
            str(r["facility_uid"]), r["sector"], None if mw is None else float(mw),
            r["valid_to"]))  # fmt: skip
    return dict(out)


def link(points: Sequence[Parcel], subs: Sequence[Substation], source_id: str, fips: str,
         computed_on: date) -> list[dict[str, Any]]:  # fmt: skip
    """parcel_substation_distance rows for one substation source (pure: the rule above)."""
    states = {s.state_fips for s in subs}
    if not subs or not points or fips[:2] not in states:
        return []
    index = NearestIndex(subs)
    run_id = stable_id(RULE_ID, RULE_VERSION, source_id, fips, computed_on.isoformat())
    out: list[dict[str, Any]] = []
    for p in points:
        near, dist = index.nearest(p.lon, p.lat)
        result = {
            "computed_on": computed_on.isoformat(), "county_fips": fips,
            "subject_source_id": p.source_id, "subject_row_id": p.row_id,
            "point_method": p.method, "lon": p.lon, "lat": p.lat,
            "substation_source_id": source_id, "substations_searched": len(subs),
            "state_fips_searched": sorted(states),
            "nearest_facility_row_id": near.row_id, "nearest_facility_uid": near.facility_uid,
            "nearest_substation_tag": near.substation,
            "nearest_distance_m": round(dist, 1),
            "extract_date": near.extract_date.isoformat(),
        }  # fmt: skip
        out.append({
            "row_id": stable_id(RULE_ID, RULE_VERSION, p.row_id, source_id), "run_id": run_id,
            "rule_id": RULE_ID, "rule_version": RULE_VERSION, "subject_kind": "parcel",
            "subject_id": p.parcel_uid, "result": json.dumps(result, sort_keys=True),
            "citations": json.dumps([p.parcel_uid, p.row_id, near.facility_uid]),
        })  # fmt: skip
    return out


def county_count(requests: Sequence[QueueRequest], source_id: str, fips: str,
                 computed_on: date) -> list[dict[str, Any]]:  # fmt: skip
    """The pjm_queue_county_count row for one queue source (pure: the rule above)."""
    if not requests:
        return []
    open_ = [r for r in requests if r.withdrawn_on is None]
    result = {
        "computed_on": computed_on.isoformat(), "county_fips": fips,
        "queue_source_id": source_id, "requests": len(requests),
        "with_withdrawal_date": len(requests) - len(open_),
        "without_withdrawal_date": len(open_),
        "mw_energy_without_withdrawal_date": round(
            sum(r.mw_energy for r in open_ if r.mw_energy is not None), 3),
        "without_withdrawal_date_no_mw": sum(1 for r in open_ if r.mw_energy is None),
        "without_withdrawal_date_by_fuel": dict(sorted(Counter(
            r.fuel or "(none printed)" for r in open_).items())),
    }  # fmt: skip
    return [{
        "row_id": stable_id(QUEUE_RULE_ID, RULE_VERSION, fips, source_id),
        "run_id": stable_id(QUEUE_RULE_ID, RULE_VERSION, source_id, fips,
                            computed_on.isoformat()),
        "rule_id": QUEUE_RULE_ID, "rule_version": RULE_VERSION, "subject_kind": "county",
        "subject_id": fips, "result": json.dumps(result, sort_keys=True),
        "citations": json.dumps(sorted(r.facility_uid for r in requests)),
    }]  # fmt: skip


def _out(lake: Path, source_id: str, rule: str, fips: str) -> Path:
    return lake / source_id / TABLE / f"{rule}-{fips}.parquet"


def run(fips: str, lake: Path = LAKE) -> dict[str, Any]:
    t0 = time.monotonic()
    con = duckdb.connect()
    try:
        points = parcels(con, lake, fips)
        subs = substations_by_source(con, lake) if points else {}
        queue = queue_by_source(con, lake, fips)
    finally:
        con.close()
    today = datetime.now(UTC).date()
    report: dict[str, Any] = {"county_fips": fips, "points": len(points), "substations": {},
                              "queue": {}}  # fmt: skip
    for sid, found in sorted(subs.items()):
        rows = link(points, found, sid, fips, today)
        if not rows:
            report["substations"][sid] = {"searched": len(found), "rows": 0,
                                          "note": "county's state not in this source"}  # fmt: skip
            continue
        n = write(rows, _out(lake, sid, RULE_ID, fips), TABLE)
        dists = sorted(json.loads(r["result"])["nearest_distance_m"] for r in rows)
        report["substations"][sid] = {"searched": len(found), "rows": n,
                                      "median_m": dists[len(dists) // 2]}  # fmt: skip
    for sid, reqs in sorted(queue.items()):
        rows = county_count(reqs, sid, fips, today)
        report["queue"][sid] = {"requests": len(reqs),
                                "rows": write(rows, _out(lake, sid, QUEUE_RULE_ID, fips),
                                              TABLE)}  # fmt: skip
    report["seconds"] = round(time.monotonic() - t0, 1)
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    ap.add_argument("--county", action="append", required=True, help="5-digit county FIPS")
    ap.add_argument("--lake", type=Path, default=LAKE)
    args = ap.parse_args(argv)
    for fips in args.county:
        if not (len(fips) == 5 and fips.isdigit()):
            print(f"county must be 5 digits: {fips!r}", file=sys.stderr)
            return 2
        print(json.dumps(run(fips, args.lake), sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
