"""Building footprints from the Overture Maps buildings theme, one county per fetch.

Overture publishes every building it knows as cloud-hosted GeoParquet, one release a month
(s3://overturemaps-us-west-2/release/<release>/theme=buildings/type=building/, public HTTPS,
no login, no requester-pays). The theme merges OpenStreetMap, Microsoft's Global ML Building
Footprints, Esri Community Maps, Google Open Buildings and others, and names the dataset of
each building (and of its height, when that came from a different dataset) in `sources`.
Microsoft's and Google's footprints and Microsoft's heights were produced by a machine-learning
model at the publisher; this project only loads the published output as a dataset, and
`datasets` / `height_dataset` say which rows those are. Licence for the theme: ODbL
(OpenStreetMap contributors; Microsoft under ODbL); Esri Community Maps and Google Open
Buildings rows are CC BY 4.0 (docs.overturemaps.org/attribution, read 2026-12-10).

fetch(county_fips=SSCCC[, release=YYYY-MM-DD.N][, limit=N]):
1. the release (latest in stac.overturemaps.org/catalog.json unless given) and its STAC item
   index (collections.parquet: one row per GeoParquet file with its bbox);
2. the county boundary from Census TIGERweb (State_County layer, GEOID, EPSG:4326);
3. DuckDB (httpfs + spatial) reads only the building files whose bbox meets the county's, and
   within them only row groups whose `bbox` column meets it (Parquet statistics), and keeps
   buildings whose centroid lies inside the county polygon, so every building lands in exactly
   one county. Nothing is downloaded whole: a county reads a few MB to a few hundred MB.
The fetched content is that extract as zstd Parquet, one row per building: release,
county_fips, id, version, subtype, class, height, num_floors, num_floors_underground,
is_underground, sources (JSON, as given) and the footprint as WKB.

normalize() reads the extract and needs no extension: it parses the WKB and computes the
centroid (area-weighted, in longitude/latitude, the same planar centroid the county filter
used) and the footprint area in square metres (footprint_area_m2 below). Height, floors,
subtype and class are copied as given.
"""

from __future__ import annotations

import itertools
import json
import math
import struct
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, ClassVar

import duckdb

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext

STAC = "https://stac.overturemaps.org"
BUCKET = "https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com"
TIGERWEB = (
    "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/MapServer/1/query"
)
COLUMNS = (
    "release", "county_fips", "id", "version", "subtype", "class", "height", "num_floors",
    "num_floors_underground", "is_underground", "sources", "wkb",
)  # fmt: skip

# WGS84 ellipsoid.
WGS84_A = 6_378_137.0
WGS84_E2 = 0.006_694_379_990_14

Ring = list[tuple[float, float]]
Polygon = list[Ring]


class WkbError(ValueError):
    pass


def parse_wkb(data: bytes) -> list[Polygon]:
    """A WKB Polygon or MultiPolygon (2D; Z/M ordinates dropped) as a list of polygons, each a
    list of rings (exterior first) of (lon, lat) points."""
    polys, end = _read_geom(data, 0)
    if end != len(data):
        raise WkbError(f"{len(data) - end} trailing bytes")
    return polys


def _read_geom(data: bytes, at: int) -> tuple[list[Polygon], int]:
    if at + 5 > len(data):
        raise WkbError("truncated header")
    order = "<" if data[at] == 1 else ">"
    (gtype,) = struct.unpack_from(order + "I", data, at + 1)
    at += 5
    dims = 2
    if gtype & 0x80000000:  # EWKB Z flag
        dims += 1
    if gtype & 0x40000000:  # EWKB M flag
        dims += 1
    if gtype & 0x20000000:  # EWKB SRID
        at += 4
    base = gtype & 0x0FFFFFFF
    if base >= 3000:
        dims, base = 4, base - 3000
    elif base >= 2000:
        dims, base = 3, base - 2000
    elif base >= 1000:
        dims, base = 3, base - 1000
    if base == 3:
        poly, at = _read_polygon(data, at, order, dims)
        return [poly], at
    if base == 6:
        (n,) = struct.unpack_from(order + "I", data, at)
        at += 4
        out: list[Polygon] = []
        for _ in range(n):
            part, at = _read_geom(data, at)
            out.extend(part)
        return out, at
    raise WkbError(f"geometry type {base} is not a polygon")


def _read_polygon(data: bytes, at: int, order: str, dims: int) -> tuple[Polygon, int]:
    (nrings,) = struct.unpack_from(order + "I", data, at)
    at += 4
    rings: Polygon = []
    step = 8 * dims
    for _ in range(nrings):
        (npts,) = struct.unpack_from(order + "I", data, at)
        at += 4
        if at + npts * step > len(data):
            raise WkbError("truncated ring")
        ring = [struct.unpack_from(order + "dd", data, at + i * step) for i in range(npts)]
        rings.append(ring)
        at += npts * step
    return rings, at


def _signed_moments(ring: Ring, x0: float, y0: float) -> tuple[float, float, float]:
    """Shoelace signed area and first moments of a ring in degrees, shifted by (x0, y0) so
    large longitudes keep their precision."""
    a = cx = cy = 0.0
    for (xa, ya), (xb, yb) in itertools.pairwise(ring):
        xa, ya, xb, yb = xa - x0, ya - y0, xb - x0, yb - y0
        cross = xa * yb - xb * ya
        a += cross
        cx += (xa + xb) * cross
        cy += (ya + yb) * cross
    return a / 2.0, cx / 6.0, cy / 6.0


def footprint_centroid(polys: Sequence[Polygon]) -> tuple[float, float]:
    """Area-weighted planar centroid in (lon, lat), holes subtracted (the OGC/GEOS centroid of a
    polygonal geometry). A footprint of zero area falls back to the mean of its vertices."""
    pts = [p for poly in polys for ring in poly for p in ring]
    if not pts:
        raise WkbError("empty geometry")
    x0, y0 = pts[0]
    area = mx = my = 0.0
    for poly in polys:
        for i, ring in enumerate(poly):
            a, cx, cy = _signed_moments(ring, x0, y0)
            sign = 1.0 if (a >= 0) == (i == 0) else -1.0  # exterior positive, holes negative
            area += sign * a
            mx += sign * cx
            my += sign * cy
    if area == 0.0:
        return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
    return (x0 + mx / area, y0 + my / area)


def footprint_area_m2(polys: Sequence[Polygon]) -> float:
    """Area in square metres on the WGS84 ellipsoid: each polygon is projected onto the plane
    tangent at its bounding-box mid-latitude (x = dlon * N * cos(lat0), y = dlat * M, with N and
    M the ellipsoid's prime-vertical and meridional radii of curvature there), and the shoelace
    area of its exterior ring minus its holes is taken. For footprints under a kilometre across
    this is within 0.1% of the geodesic area."""
    total = 0.0
    for poly in polys:
        if not poly or not poly[0]:
            continue
        lats = [p[1] for p in poly[0]]
        lat0 = math.radians((min(lats) + max(lats)) / 2.0)
        w = 1.0 - WGS84_E2 * math.sin(lat0) ** 2
        n = WGS84_A / math.sqrt(w)
        m = WGS84_A * (1.0 - WGS84_E2) / (w * math.sqrt(w))
        kx = math.radians(1.0) * n * math.cos(lat0)
        ky = math.radians(1.0) * m
        x0, y0 = poly[0][0]
        for i, ring in enumerate(poly):
            a, _, _ = _signed_moments(ring, x0, y0)
            a = abs(a) * kx * ky
            total += a if i == 0 else -a
    return max(total, 0.0)


def source_datasets(sources: Sequence[Mapping[str, Any]] | None) -> tuple[list[str], str | None]:
    """The datasets a feature's `sources` names for the whole feature (property '' or none), in
    order, and the dataset of its height: the entry for /properties/height when there is one,
    else the first feature-level dataset (Overture's rule: a feature-level entry covers every
    property no other entry names)."""
    feature: list[str] = []
    height: str | None = None
    for s in sources or ():
        ds = str(s.get("dataset") or "").strip()
        if not ds:
            continue
        prop = str(s.get("property") or "")
        if prop in ("", "/"):
            if ds not in feature:
                feature.append(ds)
        elif prop == "/properties/height" and height is None:
            height = ds
    return feature, height or (feature[0] if feature else None)


def _nonneg(v: Any) -> Any:
    return v if v is None or v >= 0 else None


class OvertureBuildings(Adapter):
    source_id: ClassVar[str] = "us.overture.buildings"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.client = client or PoliteClient(min_interval_s=1.0, timeout_s=300.0)
        self._latest: str | None = None
        self._index: dict[str, bytes] = {}

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "building",
            "jurisdiction": "US",
            "access_method": "bulk",
            "base_url": f"{BUCKET}/release/",
            "terms_url": "https://docs.overturemaps.org/attribution/",
            "terms_summary": (
                "Overture Maps Foundation buildings theme, public GeoParquet on AWS S3 / Azure, "
                "free, no login or requester-pays. Theme licence ODbL (OpenStreetMap "
                "contributors; Microsoft Global ML Building Footprints under ODbL); Esri "
                "Community Maps and Google Open Buildings rows CC BY 4.0. Attribution and "
                "share-alike apply to the database. Microsoft and Google footprints (and "
                "Microsoft heights) are machine-learning output of the publisher, named per "
                "row in datasets/height_dataset. County boundaries: U.S. Census Bureau "
                "TIGERweb (public domain). No robots.txt on the S3 or STAC hosts (404)."
            ),
            "terms_checked_on": "2026-12-10",
            "robots_checked_on": "2026-12-10",
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        from equity.geo import counties

        for c in counties():
            yield {"county_fips": c.fips5}

    # --- fetch ---------------------------------------------------------------------------

    def latest_release(self) -> str:
        if self._latest is None:
            resp = self.client.get(f"{STAC}/catalog.json")
            if resp.status != 200:
                raise RuntimeError(f"{self.source_id}: STAC catalog HTTP {resp.status}")
            latest = json.loads(resp.content).get("latest")
            if not isinstance(latest, str) or not latest:
                raise RuntimeError(f"{self.source_id}: STAC catalog names no latest release")
            self._latest = latest
        return self._latest

    def item_index(self, release: str) -> bytes:
        """The release's STAC item index (GeoParquet, one row per data file with its bbox)."""
        if release not in self._index:
            resp = self.client.get(f"{STAC}/{release}/collections.parquet")
            if resp.status != 200:
                raise RuntimeError(f"{self.source_id}: STAC index HTTP {resp.status}")
            self._index[release] = resp.content
        return self._index[release]

    def county_geojson(self, fips: str) -> str:
        resp = self.client.get(TIGERWEB, {
            "where": f"GEOID='{fips}'", "outFields": "GEOID", "returnGeometry": "true",
            "outSR": "4326", "f": "geojson",
        })  # fmt: skip
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: TIGERweb HTTP {resp.status} for {fips}")
        feats = json.loads(resp.content).get("features") or []
        if len(feats) != 1 or not feats[0].get("geometry"):
            raise RuntimeError(f"{self.source_id}: TIGERweb has no single county {fips}")
        return json.dumps(feats[0]["geometry"])

    def fetch(self, request: FetchRequest) -> Fetched:
        fips = request.params.get("county_fips", "")
        if not (len(fips) == 5 and fips.isdigit()):
            raise ValueError(f"{self.source_id}: county_fips must be 5 digits, got {fips!r}")
        release = request.params.get("release") or self.latest_release()
        limit = int(request.params.get("limit") or 0)
        county = self.county_geojson(fips)
        retrieved_at = datetime.now(UTC)
        with tempfile.TemporaryDirectory() as tmp:
            index_path = Path(tmp) / "index.parquet"
            index_path.write_bytes(self.item_index(release))
            out = Path(tmp) / "extract.parquet"
            extract(index_path, county, release, fips, out, limit)
            content = out.read_bytes()
        uri = f"{BUCKET}/release/{release}/theme=buildings/type=building/?county_fips={fips}"
        if limit:
            uri += f"&limit={limit}"
        return Fetched(self.source_id, uri, retrieved_at, 200, content,
                       "application/vnd.apache.parquet")  # fmt: skip

    # --- normalize -----------------------------------------------------------------------

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        for r in read_extract(fetched.content):
            uid, fips = str(r.get("id") or ""), str(r.get("county_fips") or "")
            if not uid or len(fips) != 5:
                continue
            try:
                polys = parse_wkb(bytes(r["wkb"]))
                lon, lat = footprint_centroid(polys)
            except (WkbError, struct.error, TypeError):
                continue
            sources = json.loads(r["sources"]) if r.get("sources") else []
            datasets, height_ds = source_datasets(sources)
            height = _nonneg(r.get("height"))
            raw = {k: v for k, v in r.items() if k != "wkb"} | {"wkb": bytes(r["wkb"]).hex()}
            ctx = RecordContext(fetched, fips, uid, "building", raw)
            yield ctx.source_record()
            yield ctx.fact(
                "building_footprint",
                building_uid=uid,
                county_fips=fips,
                release=r.get("release"),
                feature_version=r.get("version"),
                datasets=datasets,
                centroid_lon=round(lon, 7),
                centroid_lat=round(lat, 7),
                footprint_m2=round(footprint_area_m2(polys), 2),
                height_m=height,
                height_dataset=height_ds if height is not None else None,
                num_floors=_nonneg(r.get("num_floors")),
                num_floors_underground=_nonneg(r.get("num_floors_underground")),
                is_underground=r.get("is_underground"),
                subtype=r.get("subtype"),
                **{"class": r.get("class")},
            )

    # --- health --------------------------------------------------------------------------

    def health(self) -> HealthReport:
        release = self.latest_release()
        with tempfile.TemporaryDirectory() as tmp:
            index_path = Path(tmp) / "index.parquet"
            index_path.write_bytes(self.item_index(release))
            con = duckdb.connect()
            row = con.execute(
                "SELECT count(*), sum(num_rows) FROM read_parquet(?) WHERE collection = 'building'",
                [str(index_path)],
            ).fetchone()
            con.close()
        files, rows = (int(row[0]), int(row[1] or 0)) if row else (0, 0)
        return HealthReport(self.source_id, files > 0 and rows > 1_000_000, datetime.now(UTC),
                            f"release {release}: {files} building files, {rows} buildings",
                            shape=COLUMNS, rows=rows)  # fmt: skip


def wkb_from_polygons(polys: Sequence[Sequence[Sequence[Sequence[float]]]]) -> bytes:
    """Little-endian 2D WKB: a Polygon for one polygon, a MultiPolygon for several."""

    def polygon(rings: Sequence[Sequence[Sequence[float]]]) -> bytes:
        out = struct.pack("<BII", 1, 3, len(rings))
        for ring in rings:
            out += struct.pack("<I", len(ring))
            out += b"".join(struct.pack("<dd", float(x), float(y)) for x, y in ring)
        return out

    if len(polys) == 1:
        return polygon(polys[0])
    return struct.pack("<BII", 1, 6, len(polys)) + b"".join(polygon(p) for p in polys)


def read_extract(content: bytes) -> list[dict[str, Any]]:
    """The extract's rows, ordered by building id. The fetched extract is Parquet; a recorded
    test fixture is the same rows as JSON ({"rows": [...]}, the geometry as `polygons`: lists
    of rings of [lon, lat] points), because the repository keeps no binary data files
    (ci/check_repo_hygiene.py); the polygons are written back to WKB here."""
    if not content.startswith(b"PAR1"):
        rows = [dict(r) for r in json.loads(content)["rows"]]
        for r in rows:
            r["wkb"] = wkb_from_polygons(r.pop("polygons"))
        return sorted(rows, key=lambda r: str(r["id"]))
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "extract.parquet"
        path.write_bytes(content)
        con = duckdb.connect()
        cur = con.execute("SELECT * FROM read_parquet(?) ORDER BY id", [str(path)])
        names = [d[0] for d in cur.description or ()]
        rows = [dict(zip(names, rec, strict=True)) for rec in cur.fetchall()]
        con.close()
    return rows


def extract(
    index_path: Path, county_geojson: str, release: str, fips: str, out: Path, limit: int = 0
) -> None:
    """Write the county's buildings (centroid inside the county polygon) to `out` as Parquet.
    Reads remote GeoParquet over HTTPS range requests (DuckDB httpfs); needs the spatial
    extension for the polygon test."""
    con = duckdb.connect()
    try:
        for ext in ("httpfs", "spatial"):
            con.install_extension(ext)
            con.load_extension(ext)
        con.execute("SET geometry_always_xy = true")
        con.execute("CREATE TEMP TABLE county AS SELECT ST_GeomFromGeoJSON(?) AS g",
                    [county_geojson])  # fmt: skip
        bb = con.execute(
            "SELECT ST_XMin(g), ST_YMin(g), ST_XMax(g), ST_YMax(g) FROM county"
        ).fetchone()
        if bb is None:
            raise RuntimeError(f"county {fips}: empty boundary")
        xmin, ymin, xmax, ymax = bb
        hrefs = [
            str(r[0])
            for r in con.execute(
                "SELECT assets.aws.href FROM read_parquet(?) WHERE collection = 'building' "
                "AND bbox.xmin <= ? AND bbox.xmax >= ? AND bbox.ymin <= ? AND bbox.ymax >= ? "
                "ORDER BY 1",
                [str(index_path), xmax, xmin, ymax, ymin],
            ).fetchall()
        ]
        if not hrefs:
            raise RuntimeError(f"county {fips}: no building files cover it in {release}")
        files = ", ".join("'" + h.replace("'", "''") + "'" for h in hrefs)
        top = f"LIMIT {int(limit)}" if limit else ""
        sql = f"""
            COPY (
                SELECT ? AS release, ? AS county_fips, b.id, b.version, b.subtype, b.class,
                       b.height, b.num_floors, b.num_floors_underground, b.is_underground,
                       to_json(b.sources)::VARCHAR AS sources, ST_AsWKB(b.geometry) AS wkb
                FROM read_parquet([{files}]) b, county c
                WHERE b.bbox.xmin <= ? AND b.bbox.xmax >= ? AND b.bbox.ymin <= ?
                  AND b.bbox.ymax >= ?
                  AND ST_Contains(c.g, ST_Centroid(b.geometry))
                ORDER BY b.id {top}
            ) TO '{out.as_posix()}' (FORMAT parquet, COMPRESSION zstd)
        """  # noqa: S608 - file URLs come from the publisher's STAC index, quoted
        con.execute(sql, [release, fips, xmax, xmin, ymax, ymin])
    finally:
        con.close()
