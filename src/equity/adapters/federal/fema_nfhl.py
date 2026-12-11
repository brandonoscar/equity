"""FEMA National Flood Hazard Layer (NFHL): flood hazard area polygons and FIRM panels, one
county (or community) package per fetch.

FEMA publishes the NFHL as one zip of shapefiles per county-wide study (DFIRM id `SSCCCC`, e.g.
`05005C`) or per community (a 6-digit community id, e.g. `510183`), at
https://hazards.fema.gov/nfhlv2/output/County/<DFIRM>_<YYYYMMDD>.zip. The inventory page
https://hazards.fema.gov/femaportal/NFHL/searchResult lists every package with its current
file name (the date is the package's update date). Both are read without a query string:
hazards.fema.gov's robots.txt (read 2026-12-11) disallows `/arcgis` (the NFHL map services)
and every URL with a `?` (the inventory's own download servlet), so neither is used, and
`fetch` refuses any URL with a query string. msc.fema.gov's robots.txt disallows its product
download links the same way.

fetch(dfirm_id=05005C | county_fips=05005):
1. the inventory page (once per adapter instance) gives the package's file name;
2. HTTP Range requests read the zip's central directory and then only the members wanted
   (adapters/remote_zip.py): S_FLD_HAZ_AR (flood hazard areas) and S_FIRM_PAN (FIRM panels),
   each .shp, .dbf and .prj; about half of a package's bytes;
3. the shapefiles are read in plain Python (adapters/shapefile.py, adapters/dbf.py).
The fetched content is JSON: the package's file name, date, URL and inventory row, each
member's CRC-32 and sizes from the zip directory, and per layer its .prj text and features
(record index, every attribute as the .dbf gives it, rings in lon/lat rounded to 6 decimals,
about 0.1 m). A recorded fixture is the same JSON with fewer features.

normalize() writes one flood_hazard_area row per S_FLD_HAZ_AR polygon and one flood_map_panel
row per S_FIRM_PAN polygon, attributes as given, FEMA's null markers (-9999 and -8888 for
numbers, 9999-09-09 and 8888-08-08 for dates) as NULL. A layer whose .prj is not geographic
NAD83 or WGS84 coordinates is left out (no rows, never a reprojection by guess).
"""

from __future__ import annotations

import html
import json
import re
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, date, datetime
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.dbf import read_records
from equity.adapters.http import RangeClient
from equity.adapters.remote_zip import Fetcher, member_table, read_members
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.shapefile import read_polygons

HOST = "https://hazards.fema.gov"
INVENTORY = f"{HOST}/femaportal/NFHL/searchResult"
PACKAGES = f"{HOST}/nfhlv2/output/County/"
LAYERS = ("S_FLD_HAZ_AR", "S_FIRM_PAN")
MEMBERS = tuple(f"{layer}.{ext}" for layer in LAYERS for ext in ("shp", "dbf", "prj"))
DIGITS = 6  # ~0.1 m: far finer than the maps' own accuracy, and keeps rows small
NULL_NUMBERS = frozenset({-9999.0, -8888.0})
NULL_DATES = frozenset({"9999-09-09", "8888-08-08"})
INVENTORY_COLUMNS = ("item_id", "name", "state", "update_date", "size", "file")

_ROW = re.compile(r"<tr>(.*?)</tr>", re.S)
_CELL = re.compile(r"<center class=\"txt12\">(.*?)</center>", re.S)
_FILE = re.compile(r"fileName=([0-9A-Z]{6}_\d{8}\.zip)")
_HIDDEN = re.compile(r"<span[^>]*display:none[^>]*>.*?</span>", re.S)


class NfhlError(RuntimeError):
    pass


def parse_inventory(page: str) -> dict[str, dict[str, str]]:
    """{dfirm_id: inventory row} from the inventory page: item id, county or community name,
    state, update date and size as printed, and the package's file name."""
    out: dict[str, dict[str, str]] = {}
    for block in _ROW.findall(page):
        m = _FILE.search(block)
        if m is None:
            continue
        cells = [" ".join(html.unescape(_HIDDEN.sub("", c)).split()) for c in _CELL.findall(block)]
        file = m.group(1)
        row = dict(zip(INVENTORY_COLUMNS[:5], [*cells, "", "", "", "", ""][:5], strict=True))
        out[file[:6]] = {**row, "file": file}
    return out


def package_date(file: str) -> date:
    """05005C_20101203.zip -> 2010-12-03."""
    stamp = file.split("_", 1)[1][:8]
    return date(int(stamp[:4]), int(stamp[4:6]), int(stamp[6:8]))


def jurisdiction(dfirm_id: str) -> str:
    """County FIPS for a county-wide study (05005C -> 05005), else the state FIPS: for a
    community package (510183 -> 51) or a state-wide one (72000C, Puerto Rico -> 72)."""
    if len(dfirm_id) == 6 and dfirm_id[:5].isdigit() and dfirm_id[5] == "C" \
            and dfirm_id[2:5] != "000":  # fmt: skip
        return dfirm_id[:5]
    return dfirm_id[:2]


def datum_of(prj: str) -> str | None:
    """NAD83 or WGS84 for a geographic (unprojected) .prj; None for anything else."""
    text = prj.upper()
    if "PROJCS" in text or "GEOGCS" not in text:
        return None
    if "NORTH_AMERICAN_1983" in text or "NAD83" in text or "NAD_1983" in text:
        return "NAD83"
    if "WGS_1984" in text or "WGS84" in text or "WGS 84" in text:
        return "WGS84"
    return None


def layer_features(shp: bytes, dbf: bytes) -> list[dict[str, Any]]:
    """Features of one polygon layer: record index, attributes as the .dbf gives them, rings
    rounded to DIGITS. Records without a shape, or deleted in the .dbf, are left out."""
    import io

    attrs = dict(read_records(io.BytesIO(dbf)))
    feats: list[dict[str, Any]] = []
    for index, rings in read_polygons(shp):
        if rings is None or index not in attrs:
            continue
        feats.append({
            "record": index,
            "attributes": attrs[index],
            "rings": [[[round(x, DIGITS), round(y, DIGITS)] for x, y in r] for r in rings],
        })  # fmt: skip
    return feats


def _text(v: Any) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    return s or None


def _num(v: Any) -> float | None:
    s = _text(v)
    if s is None:
        return None
    try:
        x = float(s)
    except ValueError:
        return None
    return None if x in NULL_NUMBERS else x


def _date(v: Any) -> str | None:
    s = _text(v)
    return None if s is None or s in NULL_DATES else s


def _box(rings: Sequence[Sequence[Sequence[float]]]) -> tuple[float, float, float, float]:
    xs = [p[0] for r in rings for p in r]
    ys = [p[1] for r in rings for p in r]
    return min(xs), min(ys), max(xs), max(ys)


def _uids(feats: Sequence[Mapping[str, Any]], field: str, prefix: str) -> list[str]:
    """prefix-<field value>; a value used by two records (or none) gets -r<record> too."""
    vals = [_text((f.get("attributes") or {}).get(field)) for f in feats]
    seen = Counter(vals)
    return [
        f"{prefix}-{v}" if v is not None and seen[v] == 1 else f"{prefix}-{v or ''}-r{f['record']}"
        for v, f in zip(vals, feats, strict=True)
    ]


class FemaNfhl(Adapter):
    source_id: ClassVar[str] = "us.fema.nfhl"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = ()  # flood polygons and map panels name nobody

    def __init__(self, client: RangeClient | None = None) -> None:
        self.client = client or RangeClient(min_interval_s=1.0, timeout_s=300.0)
        self._inventory: dict[str, dict[str, str]] | None = None

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "flood",
            "jurisdiction": "US",
            "access_method": "bulk",
            "base_url": PACKAGES,
            "terms_url": "https://www.fema.gov/flood-maps/national-flood-hazard-layer",
            "terms_summary": (
                "FEMA National Flood Hazard Layer county and community packages (zipped "
                "shapefiles), free, no login. U.S. federal government work (17 U.S.C. 105, "
                "public domain); FEMA asks for acknowledgement. Package list from the NFHL "
                "inventory page. hazards.fema.gov robots.txt disallows /arcgis and every URL "
                "with '?': the map services and the download servlet are not used, only the "
                "inventory page and the package files' own paths (no query string), read with "
                "Range requests for the two layers loaded."
            ),
            "terms_checked_on": "2026-12-11",
            "robots_checked_on": "2026-12-11",
            "cost_model": "free",
        }

    # --- inventory -----------------------------------------------------------------------

    def inventory(self) -> dict[str, dict[str, str]]:
        if self._inventory is None:
            resp = self.client.get(INVENTORY)
            if resp.status != 200:
                raise NfhlError(f"{self.source_id}: inventory HTTP {resp.status}")
            self._inventory = parse_inventory(resp.content.decode("utf-8", errors="replace"))
            if not self._inventory:
                raise NfhlError(f"{self.source_id}: inventory lists no packages")
        return self._inventory

    def partitions(self) -> Iterator[dict[str, str]]:
        for dfirm in sorted(self.inventory()):
            yield {"dfirm_id": dfirm}

    # --- fetch ---------------------------------------------------------------------------

    def fetch(self, request: FetchRequest) -> Fetched:
        p = request.params
        dfirm = p.get("dfirm_id") or (p["county_fips"] + "C" if "county_fips" in p else "")
        if not re.fullmatch(r"[0-9A-Z]{6}", dfirm):
            raise ValueError(f"{self.source_id}: need dfirm_id (6 characters) or county_fips")
        row = self.inventory().get(dfirm)
        if row is None:
            raise NfhlError(f"{self.source_id}: no NFHL package for {dfirm} in the inventory")
        url = PACKAGES + row["file"]
        if "?" in url:  # robots.txt: no URL with a query string on this host
            raise NfhlError(f"{self.source_id}: refusing a URL with a query string: {url}")
        retrieved_at = datetime.now(UTC)
        directory, members = read_members(Fetcher(self.client, url), MEMBERS)
        layers: dict[str, Any] = {}
        for layer in LAYERS:
            shp, dbf = members.get(f"{layer}.shp"), members.get(f"{layer}.dbf")
            prj = members.get(f"{layer}.prj", b"").decode("latin-1").strip()
            if shp is None or dbf is None:
                continue  # the package has no such layer
            layers[layer] = {"prj": prj, "features": layer_features(shp, dbf)}
        body = {
            "dfirm_id": dfirm,
            "package": row["file"],
            "package_url": url,
            "inventory": row,
            "members": member_table(directory, members),
            "layers": layers,
        }
        return Fetched(self.source_id, url, retrieved_at, 200, canonical_json(body),
                       "application/json")  # fmt: skip

    # --- normalize -----------------------------------------------------------------------

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        dfirm, file = str(data["dfirm_id"]), str(data["package"])
        pkg = {"package_file": file, "package_date": package_date(file)}
        juris = jurisdiction(dfirm)
        layers = data.get("layers") or {}
        haz = layers.get("S_FLD_HAZ_AR") or {}
        yield from self._areas(fetched, haz, dfirm, juris, pkg)
        pan = layers.get("S_FIRM_PAN") or {}
        yield from self._panels(fetched, pan, dfirm, juris, pkg)

    def _shapes(self, layer: Mapping[str, Any]) -> tuple[str | None, list[Mapping[str, Any]]]:
        datum = datum_of(str(layer.get("prj") or ""))
        feats = [f for f in layer.get("features") or [] if f.get("rings")]
        return datum, sorted(feats, key=lambda f: int(f["record"]))

    def _geom(self, f: Mapping[str, Any], datum: str) -> dict[str, Any]:
        rings = [r for r in f["rings"] if r]
        xmin, ymin, xmax, ymax = _box(rings)
        return {
            "coord_datum": datum,
            "geom_rings": json.dumps(rings, separators=(",", ":")),
            "vertex_count": sum(len(r) for r in rings),
            "xmin": xmin, "ymin": ymin, "xmax": xmax, "ymax": ymax,
        }  # fmt: skip

    def _areas(
        self, fetched: Fetched, layer: Mapping[str, Any], dfirm: str, juris: str,
        pkg: Mapping[str, Any],
    ) -> Iterator[NormalizedRow]:  # fmt: skip
        datum, feats = self._shapes(layer)
        if datum is None:
            return
        for uid, f in zip(_uids(feats, "FLD_AR_ID", dfirm), feats, strict=True):
            geom = self._geom(f, datum)
            if geom["vertex_count"] < 3:
                continue
            a = f.get("attributes") or {}
            ctx = RecordContext(fetched, juris, uid, "flood_hazard_area", f)
            yield ctx.source_record()
            yield ctx.fact(
                "flood_hazard_area", area_uid=uid, **pkg,
                dfirm_id=_text(a.get("DFIRM_ID")), version_id=_text(a.get("VERSION_ID")),
                fld_ar_id=_text(a.get("FLD_AR_ID")), study_typ=_text(a.get("STUDY_TYP")),
                fld_zone=_text(a.get("FLD_ZONE")), zone_subty=_text(a.get("ZONE_SUBTY")),
                sfha_tf=_text(a.get("SFHA_TF")), static_bfe=_num(a.get("STATIC_BFE")),
                v_datum=_text(a.get("V_DATUM")), depth=_num(a.get("DEPTH")),
                len_unit=_text(a.get("LEN_UNIT")), velocity=_num(a.get("VELOCITY")),
                vel_unit=_text(a.get("VEL_UNIT")), ar_revert=_text(a.get("AR_REVERT")),
                ar_subtrv=_text(a.get("AR_SUBTRV")), bfe_revert=_num(a.get("BFE_REVERT")),
                dep_revert=_num(a.get("DEP_REVERT")), dual_zone=_text(a.get("DUAL_ZONE")),
                source_cit=_text(a.get("SOURCE_CIT")), **geom,
            )  # fmt: skip

    def _panels(
        self, fetched: Fetched, layer: Mapping[str, Any], dfirm: str, juris: str,
        pkg: Mapping[str, Any],
    ) -> Iterator[NormalizedRow]:  # fmt: skip
        datum, feats = self._shapes(layer)
        if datum is None:
            return
        for uid, f in zip(_uids(feats, "FIRM_PAN", dfirm), feats, strict=True):
            geom = self._geom(f, datum)
            if geom["vertex_count"] < 3:
                continue
            a = f.get("attributes") or {}
            ctx = RecordContext(fetched, juris, uid, "flood_map_panel", f)
            yield ctx.source_record()
            yield ctx.fact(
                "flood_map_panel", panel_uid=uid, **pkg,
                dfirm_id=_text(a.get("DFIRM_ID")), version_id=_text(a.get("VERSION_ID")),
                firm_pan=_text(a.get("FIRM_PAN")), panel_typ=_text(a.get("PANEL_TYP")),
                eff_date=_date(a.get("EFF_DATE")), pre_date=_date(a.get("PRE_DATE")),
                suffix=_text(a.get("SUFFIX")), scale=_text(a.get("SCALE")),
                pnp_reason=_text(a.get("PNP_REASON")), **geom,
            )  # fmt: skip

    # --- health --------------------------------------------------------------------------

    def health(self) -> HealthReport:
        self._inventory = None
        inv = self.inventory()
        n = len(inv)
        return HealthReport(self.source_id, n > 2000, datetime.now(UTC),
                            f"{n} NFHL packages in the inventory",
                            shape=INVENTORY_COLUMNS, rows=n)  # fmt: skip
